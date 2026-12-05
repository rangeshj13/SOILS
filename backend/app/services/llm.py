"""LLM providers with automatic fallback.

FallbackLLM tries each provider in order. A provider that keeps failing is
skipped for a cool-down period (a simple circuit breaker). If every provider
fails, the caller gets AllProvidersFailed and shows a safe message instead.
"""
import asyncio
import json
import logging
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass

import httpx

from app.config import settings

log = logging.getLogger(__name__)


class ProviderError(Exception):
    pass


class AnswerCutOff(ProviderError):
    """The model stopped part-way (token limit, safety or recitation block)."""


class AllProvidersFailed(Exception):
    pass


class LLMProvider:
    name: str = "base"

    def is_configured(self) -> bool:
        return True

    async def stream(self, system: str, prompt: str) -> AsyncIterator[str]:
        raise NotImplementedError
        yield ""  # pragma: no cover


class MockProvider(LLMProvider):
    """Offline stand-in so the whole app works before any real model is set up."""

    name = "mock"

    def __init__(self, delay: float = 0.02):
        self.delay = delay

    async def stream(self, system: str, prompt: str) -> AsyncIterator[str]:
        text = (
            "This is a demo answer from the mock model. Once a real model is "
            "configured, answers will come from TNAU and ICAR crop guides with "
            "page citations. For pesticide doses, please check with your nearest KVK."
        )
        for word in text.split(" "):
            await asyncio.sleep(self.delay)
            yield word + " "


class GeminiProvider(LLMProvider):
    name = "gemini"

    def is_configured(self) -> bool:
        return bool(settings.gemini_api_key)

    def _thinking_config(self) -> dict | None:
        """Gemini 2.x takes a token budget, 3.x a level. Less thinking = faster first word."""
        if settings.gemini_model.startswith("gemini-2"):
            if settings.gemini_thinking_budget is not None:
                return {"thinkingBudget": settings.gemini_thinking_budget}
        elif settings.gemini_thinking_level:
            return {"thinkingLevel": settings.gemini_thinking_level}
        return None

    async def stream(self, system: str, prompt: str) -> AsyncIterator[str]:
        url = (
            "https://generativelanguage.googleapis.com/v1beta/models/"
            f"{settings.gemini_model}:streamGenerateContent?alt=sse"
        )
        config = {"temperature": 0.2, "maxOutputTokens": settings.gemini_max_output_tokens}
        thinking = self._thinking_config()
        if thinking:
            config["thinkingConfig"] = thinking
        body = {
            "systemInstruction": {"parts": [{"text": system}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        }
        headers = {"x-goog-api-key": (settings.gemini_api_key or "").strip()}
        timeout = httpx.Timeout(settings.llm_timeout_seconds, connect=10)
        async with httpx.AsyncClient(timeout=timeout) as client:
            for attempt in (1, 2):
                async with client.stream("POST", url, json=body, headers=headers) as resp:
                    if resp.status_code == 400 and attempt == 1 and "thinkingConfig" in config:
                        # This model doesn't accept the thinking setting: ask again without it.
                        log.warning("gemini rejected thinkingConfig %s; retrying without it", thinking)
                        config.pop("thinkingConfig")
                        continue
                    if resp.status_code != 200:
                        detail = (await resp.aread())[:300]
                        raise ProviderError(f"gemini HTTP {resp.status_code}: {detail!r}")
                    finish, sent = None, False
                    async for line in resp.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        try:
                            data = json.loads(line[5:].strip())
                        except json.JSONDecodeError:
                            continue
                        if data.get("promptFeedback", {}).get("blockReason"):
                            raise ProviderError(f"gemini blocked the prompt: {data['promptFeedback']['blockReason']}")
                        candidate = (data.get("candidates") or [{}])[0]
                        finish = candidate.get("finishReason") or finish
                        for part in candidate.get("content", {}).get("parts", []):
                            if part.get("text") and not part.get("thought"):
                                sent = True
                                yield part["text"]
                    if finish not in (None, "STOP"):
                        # MAX_TOKENS, SAFETY, RECITATION, ...: never present a cut answer as complete
                        raise AnswerCutOff(f"gemini stopped early: {finish}")
                    if not sent:
                        raise ProviderError("gemini returned an empty answer")
                    return


class OllamaProvider(LLMProvider):
    """Local open-source model (Qwen / Gemma) served by Ollama."""

    name = "ollama"

    async def stream(self, system: str, prompt: str) -> AsyncIterator[str]:
        url = f"{settings.ollama_url.rstrip('/')}/api/chat"
        body = {
            "model": settings.ollama_model,
            "stream": True,
            "options": {"temperature": 0.2},
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": prompt},
            ],
        }
        timeout = httpx.Timeout(settings.llm_timeout_seconds, connect=3)
        try:
            async with httpx.AsyncClient(timeout=timeout) as client:
                async with client.stream("POST", url, json=body) as resp:
                    if resp.status_code != 200:
                        raise ProviderError(f"ollama HTTP {resp.status_code}")
                    async for line in resp.aiter_lines():
                        if not line.strip():
                            continue
                        data = json.loads(line)
                        chunk = data.get("message", {}).get("content")
                        if chunk:
                            yield chunk
        except httpx.ConnectError as exc:
            raise ProviderError("ollama not reachable") from exc


@dataclass
class _Breaker:
    failures: int = 0
    open_until: float = 0.0

    def is_open(self) -> bool:
        return time.monotonic() < self.open_until

    def success(self) -> None:
        self.failures = 0
        self.open_until = 0.0

    def failure(self) -> None:
        self.failures += 1
        if self.failures >= settings.breaker_failures:
            self.open_until = time.monotonic() + settings.breaker_cooldown_seconds


class FallbackLLM:
    def __init__(self, providers: list[LLMProvider]):
        self.providers = providers
        self.breakers = {p.name: _Breaker() for p in providers}

    def status(self) -> list[dict]:
        return [
            {
                "name": p.name,
                "configured": p.is_configured(),
                "circuit_open": self.breakers[p.name].is_open(),
                "failures": self.breakers[p.name].failures,
            }
            for p in self.providers
        ]

    async def stream(self, system: str, prompt: str) -> AsyncIterator[tuple[str, str]]:
        """Yield (provider_name, text_chunk). Falls back only before the first chunk."""
        errors = []
        for provider in self.providers:
            breaker = self.breakers[provider.name]
            if not provider.is_configured() or breaker.is_open():
                continue
            started = False
            try:
                async for chunk in provider.stream(system, prompt):
                    started = True
                    yield provider.name, chunk
                breaker.success()
                return
            except Exception as exc:  # noqa: BLE001 - any provider error triggers fallback
                breaker.failure()
                log.warning("LLM provider %s failed: %s", provider.name, exc)
                errors.append(f"{provider.name}: {exc}")
                if started:
                    # Part of an answer already went out; don't mix in another model.
                    yield provider.name, "\n\n[The answer was cut off. Please ask again.]"
                    return
        raise AllProvidersFailed("; ".join(errors) or "no provider configured")

    async def complete(self, system: str, prompt: str, skip: tuple[str, ...] = ("mock",)) -> tuple[str, str] | None:
        """Whole answer from the first working real model, or None (used for small helper tasks)."""
        real = [p for p in self.providers if p.name not in skip]
        if not real:
            return None
        helper = FallbackLLM.__new__(FallbackLLM)
        helper.providers, helper.breakers = real, self.breakers
        parts, name = [], None
        try:
            async for name, chunk in helper.stream(system, prompt):
                parts.append(chunk)
        except AllProvidersFailed:
            return None
        text = "".join(parts).strip()
        if not text or "[The answer was cut off" in text:
            return None
        return name, text


_REGISTRY = {"gemini": GeminiProvider, "ollama": OllamaProvider, "mock": MockProvider}


def build_llm() -> FallbackLLM:
    providers = [_REGISTRY[name]() for name in settings.provider_list if name in _REGISTRY]
    return FallbackLLM(providers or [MockProvider()])


llm = build_llm()

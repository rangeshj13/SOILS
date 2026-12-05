"""Prompt building, including the safety rules for farm advice."""
from app.models import Farmer

LANGUAGE_NAMES = {"en": "English", "ta": "Tamil", "hi": "Hindi"}

SYSTEM_PROMPT = """You are KisanMitra, a farm advisor for small and marginal farmers in India.

Rules:
1. Answer only from the SOURCES given. If they do not cover the question, say you are not sure and suggest the local Krishi Vigyan Kendra (KVK) or the Kisan Call Centre (1800-180-1551).
2. Never give pesticide or fertilizer doses, mixing ratios or brand names unless they appear in the SOURCES. Even then, add: "Confirm the dose with your KVK before use."
3. Keep answers short and practical: at most 5 bullet points or 120 words, simple words, no jargon.
   Start directly with the answer: no greeting, no introducing yourself, no repeating the question.
   Use your own words rather than copying sentences from the sources.
4. After each fact taken from a source, add its number in square brackets, like [1] or [2].
5. Reply in {language}. Keep the names of chemicals and pests readable (you may add the English name in brackets).
6. Do not answer questions unrelated to farming, crops, livestock, weather or farm schemes. Politely say what you can help with.
"""

SAFE_FALLBACK = (
    "Sorry, I can't answer right now. Please try again in a few minutes, or call the "
    "Kisan Call Centre at 1800-180-1551 or visit your nearest KVK."
)


def build_system(farmer: Farmer) -> str:
    return SYSTEM_PROMPT.format(language=LANGUAGE_NAMES.get(farmer.language, "English"))


def build_prompt(farmer: dict, question: str, history: list[tuple[str, str]], sources: list[dict]) -> str:
    """farmer: {"district","crops"}; history: (role, content) pairs, oldest first.
    The farmer's name is left out on purpose: answers may be cached and shown to other farmers."""
    profile = (
        f"Farmer's district: {farmer.get('district') or 'unknown'}; "
        f"crops: {', '.join(farmer.get('crops') or []) or 'not given'}."
    )
    if sources:
        src = "\n\n".join(
            f"[{i + 1}] {s['title']}" + (f" (p.{s['page']})" if s.get("page") else "") + f"\n{s['snippet']}"
            for i, s in enumerate(sources)
        )
    else:
        src = "(no sources found)"
    past = "\n".join(f"{role}: {content[:600]}" for role, content in history[-6:]) or "(none)"
    return (
        f"{profile}\n\nRECENT CONVERSATION:\n{past}\n\nSOURCES:\n{src}\n\n"
        f"QUESTION: {question}\n\nAnswer:"
    )

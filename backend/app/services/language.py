"""Language helpers: script detection and question translation for search.

The crop guides are in English. e5 embeddings already match Tamil/Hindi questions to English
text reasonably well, but an English translation of the question matches better, so both are
searched. Translation uses the same Gemini -> Ollama chain as answers and is skipped (search
uses only the original) when no real model is available.
"""
import asyncio
import logging
import re
from collections import OrderedDict

from app.config import settings
from app.services.glossary import keywords
from app.services.llm import llm

log = logging.getLogger(__name__)

_TAMIL = re.compile(r"[஀-௿]")
_DEVANAGARI = re.compile(r"[ऀ-ॿ]")
_LATIN = re.compile(r"[A-Za-z]")

TRANSLATE_SYSTEM = (
    "You translate Indian farmers' questions from Tamil or Hindi into English for searching crop guides. "
    "Translate faithfully: keep the crop, pest and disease the farmer names, do not add or change them. "
    "Output only the English question on one line, nothing else.\n\n"
    "Examples:\n"
    "நெல்லில் புகையான் தாக்குதலை எப்படி கட்டுப்படுத்துவது? -> How to control brown planthopper attack in paddy?\n"
    "बैंगन में फल छेदक का प्रबंधन कैसे करें? -> How to manage fruit borer in brinjal?\n"
    "என் வாழை மரத்தில் இலைகள் மஞ்சளாக மாறுகிறது -> The leaves of my banana plant are turning yellow"
)
TRANSLATE_TIMEOUT = 8.0
_cache: "OrderedDict[str, str]" = OrderedDict()
_CACHE_MAX = 1000


def detect_script(text: str) -> str:
    """'ta', 'hi' or 'en' by the script most of the letters are in."""
    counts = {
        "ta": len(_TAMIL.findall(text)),
        "hi": len(_DEVANAGARI.findall(text)),
        "en": len(_LATIN.findall(text)),
    }
    return max(counts, key=counts.get) if any(counts.values()) else "en"


def needs_translation(text: str) -> bool:
    return detect_script(text) in ("ta", "hi")


def glossary_query(question: str) -> str | None:
    """English farm keywords found in a Tamil/Hindi question ("tomato whitefly control management")."""
    if not needs_translation(question):
        return None
    words = keywords(question)
    return " ".join(words) if words else None


async def to_english(question: str) -> str | None:
    """English version of a Tamil/Hindi question, or None when not needed or not possible."""
    if not settings.translate_queries or not needs_translation(question):
        return None
    key = " ".join(question.split())
    if key in _cache:
        _cache.move_to_end(key)
        return _cache[key]
    hint = glossary_query(key)
    prompt = f"{key} ->" if not hint else f"(Farm words in it: {hint})\n{key} ->"
    try:
        result = await asyncio.wait_for(llm.complete(TRANSLATE_SYSTEM, prompt), timeout=TRANSLATE_TIMEOUT)
    except asyncio.TimeoutError:
        log.warning("translation timed out")
        return None
    if not result:
        return None
    english = result[1].strip().splitlines()[0].split("->")[-1].strip().strip('"')[:500]
    if not english or needs_translation(english):
        return None
    _cache[key] = english
    if len(_cache) > _CACHE_MAX:
        _cache.popitem(last=False)
    return english


async def search_queries(question: str) -> list[str]:
    """Extra English phrasings to search with, besides the question itself."""
    extra = [await to_english(question), glossary_query(question)]
    return [q for q in extra if q]

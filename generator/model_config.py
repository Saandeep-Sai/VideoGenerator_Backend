"""
Centralized LLM model configuration for VideoGenerator_Backend.

Single source of truth for active free-tier model rosters across all pipeline
stages. Every list can be overridden via comma-separated environment variables
without touching code:
  - GEMINI_MODELS
  - GROQ_MODELS
  - OPENROUTER_MODELS
"""

import os
import re
from typing import List


def _parse_csv_env(name: str, default: List[str]) -> List[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items or list(default)


# Active Gemini models (pruned deprecated gemini-2.5-pro / gemini-2.5-flash).
# Fast Flash models come first so overloaded heavy models don't stall runs.
GEMINI_MODELS: List[str] = _parse_csv_env(
    "GEMINI_MODELS",
    [
        "gemini-3.8-flash",
        "gemini-3.5-flash-lite",
        "gemini-3.7-flash",
        "gemini-3.6-flash",
        "gemini-3.5-flash",
        "gemini-3.1-flash-lite",
        "gemini-3-flash-preview",
        "gemini-4-hydrogen",
    ],
)

# Gemini 3.8 TTS models (primary expressive -> fast lite fallback)
GEMINI_TTS_MODELS: List[str] = _parse_csv_env(
    "GEMINI_TTS_MODELS",
    [
        "gemini-3.8-flash-tts",
        "gemini-3.8-flash-lite-tts",
    ],
)

# Verified Gemini Extended Voice Library IDs (GET /v1beta/voices)
GEMINI_TTS_VOICE_ARSENAL: List[str] = _parse_csv_env(
    "GEMINI_TTS_VOICES",
    [
        # Male
        "en-us-cruz",   # Low, professional yet approachable
        "en-us-zeno",   # High, cool, confident
        "en-us-mako",   # Energetic, colorful, fast instructional host
        "en-us-varo",   # Low, laid-back, encouraging
        # Female
        "en-us-fola",   # Medium, clear, friendly
        "en-us-sola",   # High, relaxed teacher
    ],
)

GEMINI_TTS_TIMEOUT_S: int = int(os.getenv("GEMINI_TTS_TIMEOUT_S", "60"))

# faster-whisper model for word timestamps when Gemini TTS audio is used
WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small.en").strip() or "small.en"

# Vocal/expression tags used by expressive TTS — stripped before Edge TTS/gTTS
# and caption prompts without touching code syntax like Array<string> or arr[0].
_TTS_TAG_KEYWORDS = (
    r"pause|beat|silence|laugh(?:ter|ing)?|chuckle|giggle|snicker|sigh|gasp|"
    r"cough|whisper(?:ing)?|breath(?:e|ing)?|yawn|groan|cry(?:ing)?|sob|pant|"
    r"hum|scream|shout|yell|applause|music|clear(?:ing)?\s+throat|throat\s+clear|"
    r"excited|curious|dramatic|urgent|reflective|confident|happy|sad|angry|"
    r"nervous|calm|sarcastic|warm|cheerful|serious|surprised|surprise|soft(?:ly)?|"
    r"loud(?:ly)?|slow(?:ly)?|fast|tone|voice|emphasis|smile|smiling"
)
_TTS_ANGLE_TAG_RE = re.compile(
    rf"<\s*(?:(?:short|long|medium|brief|quick)\s+)?(?:{_TTS_TAG_KEYWORDS})\b[^>]*>",
    re.IGNORECASE,
)
_TTS_BRACKET_TAG_RE = re.compile(
    rf"\[\s*(?:(?:short|long|medium|brief|quick)\s+)?(?:{_TTS_TAG_KEYWORDS})\b[^\]]*\]",
    re.IGNORECASE,
)


def strip_tts_expression_tags(text: str) -> str:
    """Remove TTS vocal/expression cues so raw TTS (Edge TTS/gTTS) won't speak them."""
    if not text:
        return ""
    cleaned = _TTS_ANGLE_TAG_RE.sub(" ", text)
    cleaned = _TTS_BRACKET_TAG_RE.sub(" ", cleaned)
    cleaned = re.sub(r"[ \t]{2,}", " ", cleaned)
    cleaned = re.sub(r"\s+([,.;:!?])", r"\1", cleaned)
    return cleaned.strip()

# Active Groq models for fast Manim script correction.
# Note: llama-3.1-8b-instant was retired on August 16, 2026.
GROQ_CORRECTION_MODELS: List[str] = _parse_csv_env(
    "GROQ_MODELS",
    [
        "openai/gpt-oss-20b",
        "openai/gpt-oss-120b",
    ],
)

# OpenRouter free-tier auto-router (avoids dead hardcoded :free model IDs).
OPENROUTER_FREE_MODELS: List[str] = _parse_csv_env(
    "OPENROUTER_MODELS",
    [
        "openrouter/free",
    ],
)


def load_env_keys(prefix: str, max_numbered: int = 9) -> List[str]:
    """Load PREFIX plus PREFIX_2..PREFIX_<max_numbered> from env, deduplicated."""
    keys: List[str] = []
    for name in [prefix] + [f"{prefix}_{i}" for i in range(2, max_numbered + 1)]:
        value = os.getenv(name, "").strip().strip('"')
        if value and value not in keys:
            keys.append(value)
    return keys

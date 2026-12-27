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
from typing import List, Optional, Set, Tuple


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


GEMINI_TIMEOUT_MS: int = int(os.getenv("GEMINI_TIMEOUT_MS", "90000"))

_GEMINI_DEAD_MODEL_TOKENS = ("404", "not found", "deprecated")
_GEMINI_MODEL_WIDE_TOKENS = (
    "503", "504", "unavailable", "overloaded", "capacity",
    "high demand", "timeout", "timed out", "deadline",
)
_GEMINI_PER_KEY_TOKENS = ("quota", "429", "resource", "rate limit")


def classify_gemini_error(exc: Exception) -> str:
    """Classify a Gemini failure as 'dead_model', 'model_wide', 'per_key', or 'fatal'."""
    err = str(exc).lower()
    err_type = type(exc).__name__
    if any(tok in err for tok in _GEMINI_DEAD_MODEL_TOKENS):
        return "dead_model"
    if (
        any(tok in err for tok in _GEMINI_MODEL_WIDE_TOKENS)
        or err_type == "ServerError"
        or "none response" in err
        or "missing or none text" in err
    ):
        return "model_wide"
    if any(tok in err for tok in _GEMINI_PER_KEY_TOKENS):
        return "per_key"
    return "fatal"


def choose_next_gemini_target(
    num_models: int,
    num_keys: int,
    cur_model: int,
    cur_key: int,
    kind: str,
    attempted: Set[Tuple[int, int]],
    dead_models: Set[int],
    pass_blocked_models: Set[int],
    start_model: int = 0,
) -> Optional[Tuple[int, int, bool, str]]:
    """Select the next (model_idx, key_idx, reset_pass_blocked, reason) or None.

    Policy:
      - per_key (429/quota): rotate keys on the SAME model first, then advance model.
      - model_wide (503/timeout/504): skip remaining keys on this model and cycle
        through the other models first. In the worst case (every live model fails
        in this pass), switch to the next key and cycle through live models again.
      - dead_model (404/deprecated): skip permanently across all keys.
    """
    if num_models <= 0 or num_keys <= 0:
        return None

    attempted.add((cur_model, cur_key))

    if kind == "dead_model":
        dead_models.add(cur_model)
    elif kind == "model_wide":
        pass_blocked_models.add(cur_model)

    if kind == "per_key" and cur_model not in dead_models:
        for step in range(1, num_keys):
            nk = (cur_key + step) % num_keys
            if (cur_model, nk) not in attempted:
                return cur_model, nk, False, "next_key"

    for step in range(1, num_models):
        nm = (cur_model + step) % num_models
        if nm in dead_models or nm in pass_blocked_models:
            continue
        if (nm, cur_key) not in attempted:
            reason = "model_first" if kind in ("model_wide", "dead_model") else "next_model"
            return nm, cur_key, False, reason

    for k_step in range(1, num_keys):
        nk = (cur_key + k_step) % num_keys
        for m_step in range(num_models):
            nm = (start_model + m_step) % num_models
            if nm in dead_models:
                continue
            if (nm, nk) not in attempted:
                return nm, nk, True, "worst_case_key_cycle"

    return None


def load_env_keys(prefix: str, max_numbered: int = 9) -> List[str]:
    """Load PREFIX plus PREFIX_2..PREFIX_<max_numbered> from env, deduplicated."""
    keys: List[str] = []
    for name in [prefix] + [f"{prefix}_{i}" for i in range(2, max_numbered + 1)]:
        value = os.getenv(name, "").strip().strip('"')
        if value and value not in keys:
            keys.append(value)
    return keys

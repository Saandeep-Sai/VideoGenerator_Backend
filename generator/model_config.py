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

# High-intelligence Gemini models tried FIRST for Manim script generation
# (fewer syntax/layout bugs); falls back through GEMINI_MODELS if unavailable.
# Deduplicates the duplicate 'gemini-helium' alias to avoid burning two slow timeouts.
GEMINI_SCRIPT_MODELS: List[str] = _parse_csv_env(
    "GEMINI_SCRIPT_MODELS",
    [
        "gemini-4-hydrogen",
        "gemini-helium",
        *[m for m in GEMINI_MODELS if m not in ("gemini-4-hydrogen", "gemini-helium")],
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

# ── Option B: 2-voice "Junior vs Senior / Spot the Bug" dialogue mode ──
DIALOGUE_MODE_ENABLED: bool = os.getenv("DIALOGUE_MODE_ENABLED", "true").lower() == "true"

# Curated (JUNIOR, SENIOR) pairs strictly from the locked 6-voice arsenal
DIALOGUE_VOICE_PAIRS: List[Tuple[str, str]] = [
    ("en-us-mako", "en-us-cruz"),  # Energetic junior dev + low calm senior authority
    ("en-us-fola", "en-us-cruz"),  # Bright curious junior + steady senior mentor
    ("en-us-zeno", "en-us-sola"),  # Sharp confident junior + relaxed senior tech lead
    ("en-us-fola", "en-us-varo"),  # Expressive junior + laid-back reassuring senior
]

# Matching Edge TTS fallback pairs (used only if Gemini TTS fails for a turn)
EDGE_DIALOGUE_VOICE_PAIRS: List[Tuple[str, str]] = [
    ("en-US-AndrewNeural", "en-US-ChristopherNeural"),
    ("en-US-AvaNeural", "en-US-ChristopherNeural"),
    ("en-US-GuyNeural", "en-US-BrianNeural"),
    ("en-US-AriaNeural", "en-US-BrianNeural"),
]

# Sustained acting directions passed in speechMetadata.style (never spoken aloud)
DIALOGUE_PERSONA_STYLES = {
    "JUNIOR": (
        "natural young software developer, expressive, curious, conversational voice, "
        "authentic reactions and clear articulation, natural pitch variation without exaggerated childish excitement"
    ),
    "SENIOR": (
        "experienced software engineer, confident, composed, approachable voice, "
        "deliberate emphasis on key technical details, subtle warmth and humor, never condescending or artificially dramatic"
    ),
}

# Pacing silence budgets (milliseconds) so dialogue feels snappy, reactive, and never clipped
DIALOGUE_INTERRUPT_GAP_MS: int = int(os.getenv("DIALOGUE_INTERRUPT_GAP_MS", "90"))
DIALOGUE_TURN_GAP_MS: int = int(os.getenv("DIALOGUE_TURN_GAP_MS", "220"))
DIALOGUE_REVEAL_GAP_MS: int = int(os.getenv("DIALOGUE_REVEAL_GAP_MS", "450"))
DIALOGUE_SAME_SPEAKER_GAP_MS: int = int(os.getenv("DIALOGUE_SAME_SPEAKER_GAP_MS", "160"))
DIALOGUE_SCENE_TAIL_MS: int = int(os.getenv("DIALOGUE_SCENE_TAIL_MS", "450"))

# TTS-only phonetic replacements (captions, Whisper prompts, and metadata stay cleanly spelled)
# Live test showed raw "Code Tapasya" merged into "KotaFasya" and "Ta-pas-ya" became "Topazia".
TTS_PRONUNCIATION_REPLACEMENTS = [
    (re.compile(r"\bCode\s*Tapasya\b", re.IGNORECASE), os.getenv("TTS_BRAND_PRONUNCIATION", "Code, Tah-pahs-ya")),
]


def apply_tts_pronunciation_fixes(text: str) -> str:
    """Apply phonetic respellings strictly for TTS input without altering display text."""
    if not text:
        return ""
    out = text
    for pattern, repl in TTS_PRONUNCIATION_REPLACEMENTS:
        out = pattern.sub(repl, out)
    return out

# faster-whisper model for word timestamps when Gemini TTS audio is used
WHISPER_MODEL: str = os.getenv("WHISPER_MODEL", "small.en").strip() or "small.en"

# Full official Gemini 3.8 TTS vocal/expression tag palette (40 tags) — stripped before
# Edge TTS/gTTS and Whisper prompts without touching code syntax like Array<string> or arr[0].
_TTS_TAG_KEYWORDS = (
    r"argh|heavy\s+breath|breath(?:e|ing)?|cackle|cheer|chuckles?|cough|cry(?:ing)?|"
    r"exhales?|gasp|giggle|groan|growl|grr|grunt|hiss|laughter|laugh(?:ing)?|"
    r"(?:(?:short|long|medium|brief|quick)\s+)?pause|beat|silence|moan|pant|pff|phew|"
    r"scream|shout|shriek|sighs?|sneeze|snicker|snort|sob|throat[- ]clearing|"
    r"clear(?:ing)?\s+throat|tsk|whimper|whisper(?:s|ing)?|yawn|"
    r"applause|music|excited|curious|dramatic|urgent|reflective|confident|happy|sad|"
    r"angry|nervous|calm|sarcastic|warm|cheerful|serious|surprised|surprise|soft(?:ly)?|"
    r"loud(?:ly)?|slow(?:ly)?|fast|tone|voice|emphasis|smil(?:e|ing)"
)
_TTS_ANGLE_TAG_RE = re.compile(
    rf"<\s*(?:{_TTS_TAG_KEYWORDS})\s*>",
    re.IGNORECASE,
)
_TTS_BRACKET_TAG_RE = re.compile(
    rf"\[\s*(?:{_TTS_TAG_KEYWORDS})\s*\]",
    re.IGNORECASE,
)
# Also catch malformed hyphenated/non-ASCII hallucinated tags like <throat-クリア>
_TTS_MALFORMED_NONASCII_TAG_RE = re.compile(
    r"<\s*[a-z]+-[^>]*[^\x00-\x7F][^>]*>|<\s*[^\x00-\x7F]+[^>]{0,20}>",
    re.IGNORECASE,
)


def strip_tts_expression_tags(text: str) -> str:
    """Remove TTS vocal/expression cues so raw TTS (Edge TTS/gTTS) won't speak them."""
    if not text:
        return ""
    cleaned = _TTS_ANGLE_TAG_RE.sub(" ", text)
    cleaned = _TTS_BRACKET_TAG_RE.sub(" ", cleaned)
    cleaned = _TTS_MALFORMED_NONASCII_TAG_RE.sub(" ", cleaned)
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


GEMINI_TIMEOUT_MS: int = int(os.getenv("GEMINI_TIMEOUT_MS", "60000"))
# Scene-spec/lesson-design call needs extra room so heavy reasoning models don't drop to flash-lite.
GEMINI_SPEC_TIMEOUT_MS: int = int(os.getenv("GEMINI_SPEC_TIMEOUT_MS", "120000"))
# Longer budget strictly for the single bulk Manim script call (4 scripts in 1 call;
# heavy reasoning models like gemini-4-hydrogen / gemini-helium need extra room).
GEMINI_SCRIPT_TIMEOUT_MS: int = int(os.getenv("GEMINI_SCRIPT_TIMEOUT_MS", "420000"))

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
    status_code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    # Prefer explicit HTTP status codes first so '429 RESOURCE_EXHAUSTED' is never
    # misclassified as model_wide when the message body mentions words like 'capacity'.
    if status_code == 404 or any(tok in err for tok in _GEMINI_DEAD_MODEL_TOKENS):
        return "dead_model"
    if status_code == 429 or "429 resource_exhausted" in err or "resource_exhausted" in err:
        return "per_key"
    if (
        status_code in (503, 504)
        or any(tok in err for tok in _GEMINI_MODEL_WIDE_TOKENS)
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

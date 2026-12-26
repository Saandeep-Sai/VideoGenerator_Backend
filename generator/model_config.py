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
from typing import List


def _parse_csv_env(name: str, default: List[str]) -> List[str]:
    raw = os.getenv(name, "").strip()
    if not raw:
        return list(default)
    items = [item.strip() for item in raw.split(",") if item.strip()]
    return items or list(default)


# Active Gemini models (pruned deprecated gemini-2.5-pro / gemini-2.5-flash).
# gemini-4-hydrogen and gemini-3.x flash models are active on Google AI Studio.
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

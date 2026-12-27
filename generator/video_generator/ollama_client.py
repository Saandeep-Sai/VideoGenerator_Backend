"""
Free Multi-Provider Correction Client
=====================================

Replaces Ollama Cloud (which moved to pay-as-you-go) while keeping the
`OllamaCorrectionClient` class name and interface intact so existing callers
(ManimCorrectionEngine, worker processes) require zero structural changes.

Fallback chain:
  - primary:   Groq active free models (fast code repair)
  - secondary: Gemini rotation across all GEMINI_API_KEY* keys
               -> OpenRouter `openrouter/free` across all OPENROUTER_API_KEY* keys
"""

import logging
import os
import time
from typing import List, Optional

try:
    from ..model_config import (
        GEMINI_MODELS,
        GEMINI_TIMEOUT_MS,
        GROQ_CORRECTION_MODELS,
        OPENROUTER_FREE_MODELS,
        choose_next_gemini_target,
        classify_gemini_error,
        load_env_keys,
    )
except ImportError:
    try:
        from generator.model_config import (
            GEMINI_MODELS,
            GEMINI_TIMEOUT_MS,
            GROQ_CORRECTION_MODELS,
            OPENROUTER_FREE_MODELS,
            choose_next_gemini_target,
            classify_gemini_error,
            load_env_keys,
        )
    except ImportError:
        import sys
        _parent_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        if _parent_dir not in sys.path:
            sys.path.insert(0, _parent_dir)
        from model_config import (
            GEMINI_MODELS,
            GEMINI_TIMEOUT_MS,
            GROQ_CORRECTION_MODELS,
            OPENROUTER_FREE_MODELS,
            choose_next_gemini_target,
            classify_gemini_error,
            load_env_keys,
        )

logger = logging.getLogger(__name__)


class OllamaCorrectionClient:
    """
    Drop-in free-tier correction client replacing Ollama Cloud.

    Tier mapping kept compatible with ManimCorrectionEngine:
      - "primary"   -> Groq (active models, with auto-discovery on deprecation)
      - "secondary" -> Gemini (all keys/models) -> OpenRouter (openrouter/free)
    """

    MODELS = {
        "primary": f"groq:{GROQ_CORRECTION_MODELS[0]}",
        "secondary": f"gemini:{GEMINI_MODELS[0]}",
    }

    def __init__(self, api_key: Optional[str] = None):
        # Accept optional arg for backward compatibility; load real provider keys from env.
        self.groq_api_key = os.getenv("GROQ_API_KEY", "").strip().strip('"')
        self.gemini_api_keys: List[str] = load_env_keys("GEMINI_API_KEY")
        self.openrouter_api_keys: List[str] = load_env_keys("OPENROUTER_API_KEY")

        self._groq_client = None
        self._groq_models_cache: Optional[List[str]] = None
        self._gemini_clients = None
        self._gemini_key_idx = 0
        self._openrouter_clients = None

        providers = []
        if self.groq_api_key:
            providers.append("Groq")
        if self.gemini_api_keys:
            providers.append(f"Gemini({len(self.gemini_api_keys)} keys)")
        if self.openrouter_api_keys:
            providers.append(f"OpenRouter({len(self.openrouter_api_keys)} keys)")

        if providers:
            logger.info(f"✅ Free CorrectionClient initialized: {' → '.join(providers)}")
        else:
            logger.warning(
                "⚠️ No GROQ_API_KEY, GEMINI_API_KEY, or OPENROUTER_API_KEY set — "
                "LLM correction disabled"
            )

    @property
    def is_available(self) -> bool:
        """True if at least one free correction provider key is configured."""
        return bool(self.groq_api_key or self.gemini_api_keys or self.openrouter_api_keys)

    def _get_groq_client(self):
        if not self.groq_api_key:
            return None
        if self._groq_client is None:
            from groq import Groq
            self._groq_client = Groq(api_key=self.groq_api_key)
        return self._groq_client

    def _discover_groq_models(self, client) -> List[str]:
        """Fallback discovery if configured Groq models are deprecated/missing."""
        if self._groq_models_cache is not None:
            return self._groq_models_cache
        try:
            resp = client.models.list()
            skip = ("whisper", "tts", "guard", "embed", "playai", "distil-whisper")
            candidates = [
                m.id for m in resp.data
                if not any(tag in m.id.lower() for tag in skip)
            ]
            # Prefer gpt-oss / llama / qwen text models first
            preferred = [
                m for m in candidates
                if any(p in m.id.lower() for p in ("gpt-oss", "qwen", "llama"))
            ]
            self._groq_models_cache = (preferred + [m for m in candidates if m not in preferred])[:5]
            logger.info(f"🔎 Discovered active Groq models: {self._groq_models_cache}")
        except Exception as e:
            logger.warning(f"⚠️ Groq model discovery failed: {e}")
            self._groq_models_cache = []
        return self._groq_models_cache

    def _try_groq(self, prompt: str, temperature: float) -> Optional[str]:
        if not self.groq_api_key:
            return None
        try:
            client = self._get_groq_client()
        except Exception as e:
            logger.warning(f"⚠️ Groq init failed: {e}")
            return None

        tried = set()
        models_to_try = list(GROQ_CORRECTION_MODELS)
        discovered = False

        idx = 0
        while idx < len(models_to_try):
            model_name = models_to_try[idx]
            idx += 1
            if model_name in tried:
                continue
            tried.add(model_name)

            try:
                resp = client.chat.completions.create(
                    model=model_name,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=temperature,
                    max_tokens=4096,
                )
                content = (resp.choices[0].message.content or "").strip()
                if content:
                    self.MODELS["primary"] = f"groq:{model_name}"
                    logger.info(f"✅ Groq {model_name} correction: {len(content)} chars")
                    return content
                logger.warning(f"⚠️ Groq {model_name} returned empty response")
            except Exception as e:
                err = str(e).lower()
                logger.warning(f"⚠️ Groq {model_name} failed: {str(e)[:140]}")
                # If hardcoded model was deprecated/removed, query live models once.
                if not discovered and any(
                    k in err for k in ("decommissioned", "not found", "does not exist", "404")
                ):
                    discovered = True
                    for extra in self._discover_groq_models(client):
                        if extra not in tried:
                            models_to_try.append(extra)
                continue

        return None

    def _try_gemini(self, prompt: str, temperature: float) -> Optional[str]:
        if not self.gemini_api_keys:
            return None
        if self._gemini_clients is None:
            try:
                from google import genai
                self._gemini_clients = [genai.Client(api_key=k) for k in self.gemini_api_keys]
            except Exception as e:
                logger.warning(f"⚠️ Gemini init failed: {e}")
                self._gemini_clients = []

        if not self._gemini_clients:
            return None

        from google.genai import types
        timeout_ms = int(os.getenv("GEMINI_TIMEOUT_MS", str(GEMINI_TIMEOUT_MS)))
        num_models = len(GEMINI_MODELS)
        num_keys = len(self._gemini_clients)
        cur_model = 0
        cur_key = self._gemini_key_idx % max(num_keys, 1)
        attempted = set()
        dead_models = set()
        pass_blocked_models = set()

        while len(attempted) < num_models * num_keys:
            model_name = GEMINI_MODELS[cur_model]
            client = self._gemini_clients[cur_key]
            try:
                resp = client.models.generate_content(
                    model=model_name,
                    contents=prompt,
                    config=types.GenerateContentConfig(
                        temperature=temperature,
                        max_output_tokens=4096,
                        http_options=types.HttpOptions(timeout=timeout_ms),
                    ),
                )
                content = (resp.text or "").strip()
                if content:
                    self._gemini_key_idx = cur_key
                    self.MODELS["secondary"] = f"gemini:{model_name}"
                    logger.info(
                        f"✅ Gemini {model_name} (key {cur_key + 1}) correction: {len(content)} chars"
                    )
                    return content
                raise ValueError("Gemini returned None response")
            except Exception as e:
                kind = classify_gemini_error(e)
                logger.warning(
                    f"⚠️ Gemini {model_name} (key {cur_key + 1}/{num_keys}) "
                    f"failed [{kind}]: {str(e)[:120]}"
                )
                if kind == "fatal":
                    kind = "model_wide"
                nxt = choose_next_gemini_target(
                    num_models=num_models,
                    num_keys=num_keys,
                    cur_model=cur_model,
                    cur_key=cur_key,
                    kind=kind,
                    attempted=attempted,
                    dead_models=dead_models,
                    pass_blocked_models=pass_blocked_models,
                    start_model=0,
                )
                if nxt is None:
                    break
                cur_model, cur_key, reset_pass, reason = nxt
                if reset_pass:
                    pass_blocked_models.clear()
                logger.info(
                    f"🔄 Correction rotation ({reason}): → {GEMINI_MODELS[cur_model]} "
                    f"(key {cur_key + 1}/{num_keys})"
                )

        return None

    def _try_openrouter(self, prompt: str, temperature: float) -> Optional[str]:
        if not self.openrouter_api_keys:
            return None
        if self._openrouter_clients is None:
            try:
                from openai import OpenAI
                self._openrouter_clients = [
                    OpenAI(api_key=k, base_url="https://openrouter.ai/api/v1")
                    for k in self.openrouter_api_keys
                ]
            except Exception as e:
                logger.warning(f"⚠️ OpenRouter init failed: {e}")
                self._openrouter_clients = []

        if not self._openrouter_clients:
            return None

        for model_name in OPENROUTER_FREE_MODELS:
            for key_idx, client in enumerate(self._openrouter_clients):
                try:
                    resp = client.chat.completions.create(
                        model=model_name,
                        messages=[{"role": "user", "content": prompt}],
                        temperature=temperature,
                        max_tokens=4096,
                    )
                    content = (resp.choices[0].message.content or "").strip()
                    if content:
                        self.MODELS["secondary"] = f"openrouter:{model_name}"
                        logger.info(
                            f"✅ OpenRouter {model_name} (key {key_idx + 1}) correction: {len(content)} chars"
                        )
                        return content
                except Exception as e:
                    logger.warning(
                        f"⚠️ OpenRouter {model_name} (key {key_idx + 1}/{len(self._openrouter_clients)}) "
                        f"failed: {str(e)[:120]}"
                    )
                    if "429" in str(e) or "rate" in str(e).lower():
                        time.sleep(1)
                    continue

        return None

    def correct(
        self,
        prompt: str,
        model: str = "primary",
        temperature: float = 0.1,
        max_retries: int = 1,
    ) -> Optional[str]:
        """
        Send a correction prompt through the free provider chain.

        Args:
            prompt: The correction prompt.
            model: "primary" (Groq -> skip to secondary only via caller) or
                   "secondary" (Gemini -> OpenRouter free).
            temperature: Low for deterministic code repair.
            max_retries: Kept for backward compatibility.
        """
        if model == "primary":
            result = self._try_groq(prompt, temperature)
            if result:
                return result
            return None

        # secondary: Gemini across all keys/models, then OpenRouter free router
        result = self._try_gemini(prompt, temperature)
        if result:
            return result

        logger.info("🔄 Gemini correction failed, falling back to OpenRouter free router...")
        return self._try_openrouter(prompt, temperature)

    def correct_with_fallback(self, prompt: str) -> Optional[str]:
        """Try Groq first, then Gemini, then OpenRouter free."""
        result = self.correct(prompt, model="primary")
        if result:
            return result
        logger.info("🔄 Primary (Groq) failed, falling back to Gemini/OpenRouter...")
        return self.correct(prompt, model="secondary")

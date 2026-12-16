from __future__ import annotations

from functools import lru_cache

from ..config import get_settings
from .base import AIProvider, IntegrationMissing

OPENROUTER_URL = "https://openrouter.ai/api/v1"


class MisconfiguredProvider(AIProvider):
    """Returned when the selected provider cannot start (missing key/model, non-free model…).
    Every call reports the reason as a missing integration; secrets are never included."""
    mode = "none"

    def __init__(self, name: str, reason: str):
        self.name = name
        self.reason = reason

    def _raise(self, *_):
        raise IntegrationMissing("ai", f"AI provider '{self.name}' is not ready: {self.reason}",
                                 "Fix backend/.env (see docs/AI_INTEGRATION.md) and restart the backend.")

    translate = word_details = resolve_diacritics = check_input = _raise

    def health(self):
        return {"name": self.name, "mode": "none", "error": self.reason}


@lru_cache
def get_provider() -> AIProvider:
    s = get_settings()
    kind = (s.ai_provider or "none").lower()
    if kind == "http":
        from .providers.http_provider import HTTPProvider
        return HTTPProvider(s.ai_provider_url, s.ai_api_key, s.ai_timeout_seconds)
    if kind == "openrouter":
        from .providers.openai_compatible import OpenAICompatibleProvider
        try:
            return OpenAICompatibleProvider(
                name="openrouter", base_url=s.ai_provider_url or OPENROUTER_URL, api_key=s.ai_api_key, model=s.ai_model,
                timeout=s.ai_timeout_seconds, max_output_tokens=s.ai_max_output_tokens, temperature=s.ai_temperature,
                json_mode=s.ai_json_mode, require_free=s.ai_require_free_model, data_collection=s.ai_data_collection)
        except ValueError as exc:
            return MisconfiguredProvider("openrouter", str(exc))
    if kind == "anthropic":
        from .providers.anthropic_provider import AnthropicProvider
        try:
            return AnthropicProvider(api_key=s.anthropic_api_key, model=s.anthropic_model,
                                     timeout=s.ai_timeout_seconds, max_tokens=s.anthropic_max_tokens,
                                     effort=s.anthropic_effort)
        except ValueError as exc:
            return MisconfiguredProvider("anthropic", str(exc))
    if kind == "demo":
        from .providers.demo import DemoProvider
        return DemoProvider()
    from .providers.not_configured import NotConfiguredProvider
    return NotConfiguredProvider()

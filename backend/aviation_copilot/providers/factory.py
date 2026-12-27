"""Provider construction from settings."""

from __future__ import annotations

from aviation_copilot.config import Settings
from aviation_copilot.providers.anthropic_provider import AnthropicProvider
from aviation_copilot.providers.base import LLMProvider
from aviation_copilot.providers.openai_provider import OpenAIProvider


def create_provider(settings: Settings) -> LLMProvider | None:
    """Return the configured provider, or None in offline analytical mode."""
    if settings.llm_provider == "none" or not settings.llm_model:
        return None
    common = {
        "timeout": settings.llm_timeout_seconds,
        "max_retries": settings.llm_max_retries,
        "max_output_tokens": settings.llm_max_output_tokens,
        "effort": settings.llm_effort,
        "base_url": settings.llm_base_url,
    }
    if settings.llm_provider == "anthropic":
        assert settings.anthropic_api_key is not None
        key = settings.anthropic_api_key.get_secret_value()
        return AnthropicProvider(settings.llm_model, key, **common)  # type: ignore[arg-type]
    # Local servers often need no key, but the client requires a non-empty value.
    key = settings.openai_api_key.get_secret_value() if settings.openai_api_key else "not-needed"
    return OpenAIProvider(settings.llm_model, key, name=settings.llm_provider, **common)  # type: ignore[arg-type]

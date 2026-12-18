from functools import lru_cache

from ..core.config import settings

FALLBACK_MODELS = ("gemini-3.1-flash-lite", "gemini-3.5-flash-lite")


@lru_cache(maxsize=8)
def _build_llm(api_key: str, model: str):
    """Build and cache a ChatGoogleGenerativeAI client to reuse HTTP connections."""
    from langchain_google_genai import ChatGoogleGenerativeAI

    kwargs = {
        "model": model,
        "google_api_key": api_key,
        "max_retries": 1,
        "timeout": 12,
    }
    if model.startswith(("gemini-3.5", "gemini-4")):
        kwargs["thinking_level"] = "minimal"
    else:
        kwargs["temperature"] = 0.2
    return ChatGoogleGenerativeAI(**kwargs)


def get_llm():
    if not settings.llm_enabled:
        return None
    return _build_llm(settings.google_api_key, settings.gemini_model)


def get_fallback_llms() -> list:
    """Return fast fallback Flash-Lite models (built lazily only if the primary fails)."""
    if not settings.llm_enabled:
        return []
    return [
        _build_llm(settings.google_api_key, m)
        for m in FALLBACK_MODELS
        if m != settings.gemini_model
    ]

"""LLM and embedding model factories for the supported providers.

Supported providers: ``ollama``, ``ollama-cloud``, ``gemini``, ``claude``
(Anthropic), and ``openai``. Provider SDK imports are deferred into the
factory branches so unused providers add no import cost.
"""

import logging
from typing import Any

from ..config import PLACEHOLDER_API_KEY, settings

logger = logging.getLogger(__name__)

SUPPORTED_PROVIDERS = ("ollama", "ollama-cloud", "gemini", "claude", "openai")


def _require_api_key(value: str, env_var: str, provider: str) -> None:
    """Raise a helpful error when a provider API key is missing or a placeholder."""
    if not value or value == PLACEHOLDER_API_KEY:
        raise ValueError(f"{provider} API key is not configured. Set {env_var} in your .env file.")


def get_llm(provider: str | None = None) -> Any:
    """Return a LlamaIndex LLM instance for the selected provider.

    Args:
        provider: One of ``SUPPORTED_PROVIDERS``. Defaults to the configured provider.

    Returns:
        A LlamaIndex LLM instance.

    Raises:
        ValueError: If the provider is unknown or its API key is missing.
    """
    provider = provider or settings.default_provider

    if provider == "ollama":
        from llama_index.llms.ollama import Ollama

        logger.info("Creating Ollama LLM: %s @ %s", settings.ollama_model, settings.ollama_base_url)
        return Ollama(
            model=settings.ollama_model,
            base_url=settings.ollama_base_url,
            context_window=4096,
            request_timeout=300.0,
        )
    if provider == "ollama-cloud":
        from llama_index.llms.ollama import Ollama

        logger.info(
            "Creating Ollama Cloud LLM: %s @ %s",
            settings.ollama_cloud_model,
            settings.ollama_cloud_url,
        )
        return Ollama(
            model=settings.ollama_cloud_model,
            base_url=settings.ollama_cloud_url,
            context_window=4096,
            request_timeout=300.0,
        )
    if provider == "gemini":
        from llama_index.llms.google_genai import GoogleGenAI

        _require_api_key(settings.gemini_api_key, "GEMINI_API_KEY", "Gemini")
        logger.info("Creating Gemini LLM: %s", settings.gemini_model)
        return GoogleGenAI(
            model=settings.gemini_model,
            api_key=settings.gemini_api_key,
        )
    if provider == "claude":
        from llama_index.llms.anthropic import Anthropic

        _require_api_key(settings.anthropic_api_key, "ANTHROPIC_API_KEY", "Anthropic")
        logger.info("Creating Anthropic LLM: %s", settings.anthropic_model)
        return Anthropic(
            model=settings.anthropic_model,
            api_key=settings.anthropic_api_key,
        )
    if provider == "openai":
        from llama_index.llms.openai import OpenAI

        _require_api_key(settings.openai_api_key, "OPENAI_API_KEY", "OpenAI")
        logger.info("Creating OpenAI LLM: %s", settings.openai_model)
        return OpenAI(
            model=settings.openai_model,
            api_key=settings.openai_api_key,
        )
    raise ValueError(
        f"Unknown provider: {provider}. Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
    )


def get_embed_model(provider: str | None = None) -> Any:
    """Return a LlamaIndex embedding model for the selected provider.

    Claude and OpenAI have no dedicated embedding integration configured here,
    so they fall back to the local Ollama embedding model (logged as a warning
    because mixing embedding models in one collection degrades retrieval).

    Args:
        provider: One of ``SUPPORTED_PROVIDERS``. Defaults to the configured provider.

    Returns:
        A LlamaIndex embedding model instance.

    Raises:
        ValueError: If the provider is unknown or its API key is missing.
    """
    provider = provider or settings.default_provider

    if provider == "ollama":
        from llama_index.embeddings.ollama import OllamaEmbedding

        logger.info("Creating Ollama embedding model: %s", settings.ollama_embed_model)
        return OllamaEmbedding(
            model_name=settings.ollama_embed_model,
            base_url=settings.ollama_base_url,
        )
    if provider == "gemini":
        from llama_index.embeddings.google_genai import GoogleGenAIEmbedding

        _require_api_key(settings.gemini_api_key, "GEMINI_API_KEY", "Gemini")
        logger.info("Creating Gemini embedding model: %s", settings.gemini_embed_model)
        return GoogleGenAIEmbedding(
            model_name=settings.gemini_embed_model,
            api_key=settings.gemini_api_key,
        )
    if provider in ("claude", "openai"):
        from llama_index.embeddings.ollama import OllamaEmbedding

        logger.warning(
            "Provider '%s' has no embedding integration; falling back to local "
            "Ollama embeddings (%s).",
            provider,
            settings.ollama_embed_model,
        )
        return OllamaEmbedding(
            model_name=settings.ollama_embed_model,
            base_url=settings.ollama_base_url,
        )
    if provider == "ollama-cloud":
        from llama_index.embeddings.ollama import OllamaEmbedding

        logger.info("Creating Ollama Cloud embedding model: %s", settings.ollama_embed_model)
        return OllamaEmbedding(
            model_name=settings.ollama_embed_model,
            base_url=settings.ollama_cloud_url,
        )
    raise ValueError(
        f"Unknown provider: {provider}. Supported providers: {', '.join(SUPPORTED_PROVIDERS)}."
    )


def get_embed_model_name(provider: str | None = None) -> str:
    """Return the embedding model name the given provider would use."""
    provider = provider or settings.default_provider
    if provider == "gemini":
        return settings.gemini_embed_model
    # ollama, ollama-cloud, and the claude/openai fallbacks all use the Ollama model.
    return settings.ollama_embed_model


def _api_key_set(value: str) -> bool:
    """Return whether an API key is present and not the shipped placeholder."""
    return bool(value and value != PLACEHOLDER_API_KEY)


def get_provider_info(provider: str | None = None) -> dict:
    """Return display metadata for the selected provider."""
    provider = provider or settings.default_provider
    if provider == "ollama":
        return {
            "provider": "ollama",
            "llm_model": settings.ollama_model,
            "embed_model": settings.ollama_embed_model,
            "base_url": settings.ollama_base_url,
        }
    if provider == "gemini":
        return {
            "provider": "gemini",
            "llm_model": settings.gemini_model,
            "embed_model": settings.gemini_embed_model,
            "api_key_set": _api_key_set(settings.gemini_api_key),
        }
    if provider == "claude":
        return {
            "provider": "claude",
            "llm_model": settings.anthropic_model,
            "embed_model": settings.ollama_embed_model,
            "api_key_set": _api_key_set(settings.anthropic_api_key),
        }
    if provider == "openai":
        return {
            "provider": "openai",
            "llm_model": settings.openai_model,
            "embed_model": settings.ollama_embed_model,
            "api_key_set": _api_key_set(settings.openai_api_key),
        }
    if provider == "ollama-cloud":
        return {
            "provider": "ollama-cloud",
            "llm_model": settings.ollama_cloud_model,
            "embed_model": settings.ollama_embed_model,
            "base_url": settings.ollama_cloud_url,
        }
    return {"provider": provider, "error": "Unknown provider"}

"""Tests for the LLM/embedding provider factories."""

from unittest import mock

import pytest

from backend.config import settings
from backend.core.providers import (
    get_embed_model,
    get_embed_model_name,
    get_llm,
    get_provider_info,
)


class TestGetLLM:
    def test_ollama_llm(self):
        llm = get_llm("ollama")
        assert llm.model == settings.ollama_model
        assert llm.base_url == settings.ollama_base_url

    def test_ollama_cloud_llm(self, monkeypatch):
        monkeypatch.setattr(settings, "ollama_cloud_url", "http://cloud:11434")
        llm = get_llm("ollama-cloud")
        assert llm.base_url == "http://cloud:11434"

    def test_gemini_requires_api_key(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "")
        with pytest.raises(ValueError, match="GEMINI_API_KEY"):
            get_llm("gemini")

    def test_gemini_placeholder_key_rejected(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "your-api-key-here")
        with pytest.raises(ValueError, match="GEMINI_API_KEY"):
            get_llm("gemini")

    def test_gemini_constructs_with_key(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "test-key")
        with mock.patch("llama_index.llms.google_genai.GoogleGenAI") as cls:
            get_llm("gemini")
            cls.assert_called_once_with(model=settings.gemini_model, api_key="test-key")

    def test_claude_requires_api_key(self, monkeypatch):
        monkeypatch.setattr(settings, "anthropic_api_key", "")
        with pytest.raises(ValueError, match="ANTHROPIC_API_KEY"):
            get_llm("claude")

    def test_claude_constructs_with_key(self, monkeypatch):
        monkeypatch.setattr(settings, "anthropic_api_key", "sk-ant-test-000")
        with mock.patch("llama_index.llms.anthropic.Anthropic") as cls:
            get_llm("claude")
            cls.assert_called_once_with(model=settings.anthropic_model, api_key="sk-ant-test-000")

    def test_openai_requires_api_key(self, monkeypatch):
        monkeypatch.setattr(settings, "openai_api_key", "")
        with pytest.raises(ValueError, match="OPENAI_API_KEY"):
            get_llm("openai")

    def test_openai_constructs_with_key(self, monkeypatch):
        monkeypatch.setattr(settings, "openai_api_key", "sk-test-000")
        with mock.patch("llama_index.llms.openai.OpenAI") as cls:
            get_llm("openai")
            cls.assert_called_once_with(model=settings.openai_model, api_key="sk-test-000")

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            get_llm("skynet")

    def test_default_provider_used_when_none(self, monkeypatch):
        monkeypatch.setattr(settings, "default_provider", "ollama")
        llm = get_llm(None)
        assert llm.model == settings.ollama_model


class TestGetEmbedModel:
    def test_ollama_embedding(self):
        emb = get_embed_model("ollama")
        assert emb.model_name == settings.ollama_embed_model

    def test_gemini_embedding_requires_key(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "")
        with pytest.raises(ValueError, match="GEMINI_API_KEY"):
            get_embed_model("gemini")

    def test_gemini_embedding_constructs(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "test-key")
        with mock.patch("llama_index.embeddings.google_genai.GoogleGenAIEmbedding") as cls:
            get_embed_model("gemini")
            cls.assert_called_once()

    @pytest.mark.parametrize("provider", ["claude", "openai"])
    def test_cloud_providers_fall_back_to_ollama(self, provider, caplog):
        emb = get_embed_model(provider)
        assert emb.model_name == settings.ollama_embed_model
        assert "falling back" in caplog.text

    def test_ollama_cloud_embedding_uses_cloud_url(self, monkeypatch):
        monkeypatch.setattr(settings, "ollama_cloud_url", "http://cloud:11434")
        emb = get_embed_model("ollama-cloud")
        assert emb.base_url == "http://cloud:11434"

    def test_unknown_provider_raises(self):
        with pytest.raises(ValueError, match="Unknown provider"):
            get_embed_model("skynet")


class TestGetEmbedModelName:
    def test_gemini_name(self):
        assert get_embed_model_name("gemini") == settings.gemini_embed_model

    @pytest.mark.parametrize("provider", ["ollama", "ollama-cloud", "claude", "openai"])
    def test_others_use_ollama_name(self, provider):
        assert get_embed_model_name(provider) == settings.ollama_embed_model


class TestGetProviderInfo:
    @pytest.mark.parametrize("provider", ["ollama", "gemini", "claude", "openai", "ollama-cloud"])
    def test_known_providers_have_model(self, provider):
        info = get_provider_info(provider)
        assert info["provider"] == provider
        assert "llm_model" in info

    def test_api_key_set_flag(self, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "real-key")
        assert get_provider_info("gemini")["api_key_set"] is True
        monkeypatch.setattr(settings, "gemini_api_key", "your-api-key-here")
        assert get_provider_info("gemini")["api_key_set"] is False

    def test_unknown_provider_reports_error(self):
        info = get_provider_info("skynet")
        assert info["error"] == "Unknown provider"

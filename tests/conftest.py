"""Shared pytest fixtures for the KubeOwl test suite.

All tests are hermetic: LLM and embedding calls are replaced with LlamaIndex's
built-in mocks, data directories point at per-test temporary paths, and the
kubectl tool runs in mock mode. No network access is required.
"""

import os
import sys

import pytest

# Make the project root importable.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Baseline environment before backend.config is imported anywhere.
os.environ.setdefault("DEFAULT_PROVIDER", "ollama")
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434")
os.environ.setdefault("OLLAMA_MODEL", "qwen2.5:7b")
os.environ.setdefault("OLLAMA_EMBED_MODEL", "nomic-embed-text")


@pytest.fixture(autouse=True)
def _isolated_settings(tmp_path, monkeypatch):
    """Point every test at temporary data directories and safe defaults.

    Attributes are patched on the shared ``settings`` object because modules
    import it directly (``from ..config import settings``).
    """
    from backend.config import settings

    monkeypatch.setattr(settings, "upload_dir", str(tmp_path / "uploads"))
    monkeypatch.setattr(settings, "chroma_persist_dir", str(tmp_path / "chromadb"))
    monkeypatch.setattr(settings, "sessions_file", str(tmp_path / "sessions.json"))
    monkeypatch.setattr(settings, "enable_terminal", False)
    monkeypatch.setattr(settings, "api_key", "")
    monkeypatch.setattr(settings, "default_provider", "ollama")
    yield settings


@pytest.fixture(autouse=True)
def _mock_llama_models():
    """Replace the global LlamaIndex LLM and embedding model with offline mocks."""
    from llama_index.core import Settings as LlamaSettings
    from llama_index.core.embeddings.mock_embed_model import MockEmbedding
    from llama_index.core.llms.mock import MockLLM

    LlamaSettings.llm = MockLLM()
    LlamaSettings.embed_model = MockEmbedding(embed_dim=768)
    yield


@pytest.fixture(autouse=True)
def _reset_caches():
    """Clear process-global caches between tests."""
    from backend.core.agent import reset_agent_cache
    from backend.core.indexer import reset_bm25_cache
    from backend.core.memory import memory_manager

    reset_agent_cache()
    reset_bm25_cache()
    memory_manager._sessions.clear()
    yield
    reset_agent_cache()
    reset_bm25_cache()
    memory_manager._sessions.clear()


@pytest.fixture
def mock_embedding():
    """A deterministic offline embedding model."""
    from llama_index.core.embeddings.mock_embed_model import MockEmbedding

    return MockEmbedding(embed_dim=768)


@pytest.fixture
def memory_mgr():
    """A fresh conversation memory manager."""
    from backend.core.memory import SessionMemoryManager

    return SessionMemoryManager()


@pytest.fixture
def sample_runbook_text():
    """Sample runbook content used by indexing tests."""
    return """# CrashLoopBackOff Diagnosis Guide

## Symptoms
The pod keeps restarting; the RESTARTS count grows.
Exit code 137: OOMKilled (out of memory)
Exit code 1: application error

## Diagnosis Steps
1. Inspect the Events section with `kubectl describe pod <pod-name>`
2. Read the last logs with `kubectl logs <pod-name> --previous`
3. Check resource usage with `kubectl top pod <pod-name>`

## Fix
- Exit 137: increase the memory limit
- Exit 1: inspect the application logs
"""


@pytest.fixture
def app_client():
    """A FastAPI test client bound to the real application."""
    from fastapi.testclient import TestClient

    from backend.main import app

    with TestClient(app) as client:
        yield client

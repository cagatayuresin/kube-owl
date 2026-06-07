"""
KubeOwl v2 Test Fixtures
pytest + pytest-asyncio ile ortak fixture'lar.
"""

import os
import sys
import tempfile
import pytest

# Proje kökünü PYTHONPATH'e ekle
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Test ortamı için ortam değişkenlerini ayarla
os.environ.setdefault("DEFAULT_PROVIDER", "ollama")
os.environ.setdefault("OLLAMA_BASE_URL", "http://localhost:11434")
os.environ.setdefault("OLLAMA_MODEL", "qwen2.5:7b")
os.environ.setdefault("OLLAMA_EMBED_MODEL", "nomic-embed-text")
os.environ.setdefault("MOCK_KUBECTL", "true")


@pytest.fixture
def tmp_data_dir():
    """Geçici veri dizini — test sonrası temizlenir."""
    with tempfile.TemporaryDirectory() as d:
        yield d


@pytest.fixture
def mock_kubectl_tool():
    """Mock kubectl tool fixture."""
    from backend.tools.kubectl_mock import get_kubectl_mock_tool
    return get_kubectl_mock_tool()


@pytest.fixture
def security_validator():
    """Güvenlik doğrulayıcı fixture."""
    from backend.utils.security import validate_kubectl_command
    return validate_kubectl_command


@pytest.fixture
def memory_mgr():
    """Temiz konuşma hafızası yöneticisi."""
    from backend.core.memory import SessionMemoryManager
    return SessionMemoryManager()


@pytest.fixture
def sample_runbook_text():
    """Test için örnek runbook metni."""
    return """# CrashLoopBackOff Teşhis Rehberi

## Belirtiler
Pod sürekli restart atıyor, RESTARTS sayısı artıyor.
Exit code 137: OOMKilled (bellek yetersizliği)
Exit code 1: Uygulama hatası

## Teşhis Adımları
1. `kubectl describe pod <pod-name>` ile Events bölümünü incele
2. `kubectl logs <pod-name> --previous` ile son log'lara bak
3. `kubectl top pod <pod-name>` ile kaynak kullanımını kontrol et

## Çözüm
- Exit 137 ise: memory limit artır
- Exit 1 ise: uygulama log'larını incele
"""


@pytest.fixture
def app_client():
    """FastAPI test istemcisi."""
    from fastapi.testclient import TestClient
    from backend.main import app
    with TestClient(app) as client:
        yield client

"""
KubeOwl v2 — API Endpoint Testleri
FastAPI endpoint'leri için entegrasyon testleri.
Not: LLM çağrıları mock değil; test sadece yapısal doğruluk yapar.
"""

import pytest


class TestHealthEndpoint:
    """Sistem sağlık endpoint testleri."""

    def test_health_returns_200(self, app_client):
        """Health endpoint 200 dönmeli."""
        response = app_client.get("/api/health")
        assert response.status_code == 200

    def test_health_has_status_field(self, app_client):
        """Health endpoint status alanı içermeli."""
        response = app_client.get("/api/health")
        data = response.json()
        assert "status" in data

    def test_config_endpoint(self, app_client):
        """Config endpoint çalışmalı."""
        response = app_client.get("/api/config")
        assert response.status_code == 200
        data = response.json()
        assert "provider" in data or "default_provider" in data or len(data) > 0


class TestDocumentEndpoints:
    """Doküman yönetimi endpoint testleri."""

    def test_list_documents_empty(self, app_client):
        """Başlangıçta belge listesi boş veya geçerli dönmeli."""
        response = app_client.get("/api/documents")
        assert response.status_code == 200
        data = response.json()
        assert "documents" in data
        assert isinstance(data["documents"], list)

    def test_get_nonexistent_document(self, app_client):
        """Olmayan belge 404 dönmeli."""
        response = app_client.get("/api/documents/nonexistent-id-xyz")
        assert response.status_code == 404


class TestSessionEndpoints:
    """Session yönetimi endpoint testleri."""

    def test_list_sessions_empty(self, app_client):
        """Başlangıçta session listesi boş dönmeli."""
        response = app_client.get("/api/agent/sessions")
        assert response.status_code == 200
        data = response.json()
        assert "sessions" in data
        assert "total" in data

    def test_clear_nonexistent_session(self, app_client):
        """Olmayan session silme 200 dönmeli (idempotent)."""
        response = app_client.delete("/api/agent/sessions/ghost-session")
        assert response.status_code == 200


class TestAgentQueryValidation:
    """Agent query endpoint girdi doğrulama testleri."""

    def test_empty_query_returns_422(self, app_client):
        """Boş query 422 dönmeli."""
        response = app_client.post(
            "/api/agent/query",
            json={"query": ""},
        )
        assert response.status_code == 422

    def test_query_with_session_id_accepted(self, app_client):
        """session_id ile sorgu yapısı kabul edilmeli (LLM çağrısı başarısız olsa bile 4xx/5xx)."""
        response = app_client.post(
            "/api/agent/query",
            json={
                "query": "CrashLoopBackOff nedir?",
                "provider": "ollama",
                "session_id": "test-session-api",
            },
        )
        # 200 (başarı) veya 5xx (LLM bağlantı sorunu) beklenebilir
        # 422 olmamalı (yapısal hata değil)
        assert response.status_code != 422, "session_id ile sorgu 422 döndürmemeli"

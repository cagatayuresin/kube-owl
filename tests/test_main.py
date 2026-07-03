"""Tests for the FastAPI application shell: index page and API-key middleware."""

from backend.config import settings


class TestIndexPage:
    def test_serves_frontend(self, app_client):
        resp = app_client.get("/")
        assert resp.status_code == 200
        assert "KubeOwl" in resp.text

    def test_static_mounts(self, app_client):
        resp = app_client.get("/js/app.js")
        assert resp.status_code == 200


class TestApiKeyMiddleware:
    def test_disabled_by_default(self, app_client):
        resp = app_client.get("/api/config")
        assert resp.status_code == 200

    def test_requires_key_when_configured(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "api_key", "topsecret")
        resp = app_client.get("/api/config")
        assert resp.status_code == 401

    def test_accepts_valid_key(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "api_key", "topsecret")
        resp = app_client.get("/api/config", headers={"X-API-Key": "topsecret"})
        assert resp.status_code == 200

    def test_rejects_wrong_key(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "api_key", "topsecret")
        resp = app_client.get("/api/config", headers={"X-API-Key": "guess"})
        assert resp.status_code == 401

    def test_health_always_open(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "api_key", "topsecret")
        resp = app_client.get("/api/health")
        assert resp.status_code == 200

    def test_non_api_paths_unaffected(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "api_key", "topsecret")
        resp = app_client.get("/")
        assert resp.status_code == 200

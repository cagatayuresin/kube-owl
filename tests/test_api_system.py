"""Tests for the /api system endpoints: config, k8s status, SSH sessions, terminal."""

import json
import stat
import subprocess
from unittest import mock

from backend.config import settings


class TestHealth:
    def test_health(self, app_client):
        resp = app_client.get("/api/health")
        assert resp.status_code == 200
        assert resp.json()["status"] == "ok"


class TestConfig:
    def test_config_summary(self, app_client):
        resp = app_client.get("/api/config")
        body = resp.json()
        assert body["default_provider"] == "ollama"
        assert "openai" in body["available_providers"]
        assert body["enable_terminal"] is False
        assert "kubeconfig_found" in body

    def test_raw_config_masks_keys(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "gemini_api_key", "real-secret-key")
        monkeypatch.setattr(settings, "anthropic_api_key", "")
        resp = app_client.get("/api/config/raw")
        body = resp.json()
        assert body["gemini_api_key"] == "***"
        assert body["anthropic_api_key"] == ""
        assert "real-secret-key" not in resp.text

    def test_update_config_persists_and_resets_cache(self, app_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text("", encoding="utf-8")

        with mock.patch("backend.core.agent.reset_agent_cache") as reset_mock:
            resp = app_client.post("/api/config/update", json={"ollama_model": "llama3:8b"})

        assert resp.status_code == 200
        assert settings.ollama_model == "llama3:8b"
        assert "OLLAMA_MODEL" in (tmp_path / ".env").read_text()
        reset_mock.assert_called_once()

    def test_update_config_skips_masked_values(self, app_client, tmp_path, monkeypatch):
        monkeypatch.chdir(tmp_path)
        (tmp_path / ".env").write_text("", encoding="utf-8")
        monkeypatch.setattr(settings, "gemini_api_key", "keep-me")

        resp = app_client.post("/api/config/update", json={"gemini_api_key": "***"})

        assert resp.status_code == 200
        assert settings.gemini_api_key == "keep-me"

    def test_providers_list(self, app_client):
        resp = app_client.get("/api/config/providers")
        ids = {p["id"] for p in resp.json()["providers"]}
        assert ids == {"ollama", "gemini", "claude", "openai", "ollama-cloud"}

    def test_k8s_status_without_kubeconfig(self, app_client):
        from unittest import mock

        from backend.config import settings

        with mock.patch.object(type(settings), "has_kubeconfig", property(lambda self: False)):
            resp = app_client.get("/api/config/k8s-status")
        body = resp.json()
        assert body["kubeconfig_found"] is False
        assert body["cluster_reachable"] is False


class TestSshSessions:
    SESSION = {
        "id": "sess-1",
        "name": "Lab",
        "host": "10.0.0.9",
        "port": 22,
        "username": "ops",
        "auth_type": "password",
        "password": "hunter2",
    }

    def test_add_and_list_masks_password(self, app_client):
        resp = app_client.post("/api/k8s/sessions", json=self.SESSION)
        assert resp.json()["status"] == "created"

        listed = app_client.get("/api/k8s/sessions").json()
        assert listed["sessions"][0]["password"] == "***"
        assert "hunter2" not in json.dumps(listed)

    def test_sessions_file_is_owner_only(self, app_client):
        app_client.post("/api/k8s/sessions", json=self.SESSION)
        mode = stat.S_IMODE(__import__("os").stat(settings.sessions_file).st_mode)
        assert mode == 0o600

    def test_update_existing_session(self, app_client):
        app_client.post("/api/k8s/sessions", json=self.SESSION)
        resp = app_client.post("/api/k8s/sessions", json={**self.SESSION, "name": "Lab2"})
        assert resp.json()["status"] == "updated"

    def test_set_active_and_get_details(self, app_client):
        app_client.post("/api/k8s/sessions", json=self.SESSION)
        resp = app_client.post("/api/k8s/sessions/active", json={"session_id": "sess-1"})
        assert resp.json()["active_session_id"] == "sess-1"

        from backend.api.system import get_active_session_details

        details = get_active_session_details()
        assert details is not None and details["host"] == "10.0.0.9"

        # Switch back to local.
        app_client.post("/api/k8s/sessions/active", json={"session_id": None})
        assert get_active_session_details() is None

    def test_delete_session_clears_active(self, app_client):
        app_client.post("/api/k8s/sessions", json=self.SESSION)
        app_client.post("/api/k8s/sessions/active", json={"session_id": "sess-1"})

        resp = app_client.delete("/api/k8s/sessions/sess-1")
        assert resp.json()["status"] == "deleted"

        listed = app_client.get("/api/k8s/sessions").json()
        assert listed["sessions"] == []
        assert listed["active_session_id"] is None


class TestTerminal:
    def test_disabled_by_default(self, app_client):
        resp = app_client.post("/api/terminal/execute", json={"command": "kubectl get pods"})
        assert resp.status_code == 403

    def test_enabled_rejects_non_kubectl(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        resp = app_client.post("/api/terminal/execute", json={"command": "rm -rf /"})
        assert resp.status_code == 400

    def test_enabled_rejects_write_kubectl(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        resp = app_client.post("/api/terminal/execute", json={"command": "kubectl delete pod x"})
        assert resp.status_code == 400

    def test_empty_command_is_noop(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        resp = app_client.post("/api/terminal/execute", json={"command": "  "})
        assert resp.status_code == 200
        assert resp.json()["output"] == ""

    def test_valid_command_executes_locally(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        completed = subprocess.CompletedProcess(
            args=["kubectl"], returncode=0, stdout="NAME READY", stderr=""
        )
        with mock.patch("backend.api.system.subprocess.run", return_value=completed) as run_mock:
            resp = app_client.post(
                "/api/terminal/execute", json={"command": "kubectl get pods -n default"}
            )

        assert resp.status_code == 200
        assert resp.json() == {"output": "NAME READY", "exit_code": 0}
        # The kubectl prefix is stripped and re-added exactly once.
        assert run_mock.call_args.args[0][:2] == ["kubectl", "get"]

    def test_prefixless_command_accepted(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        completed = subprocess.CompletedProcess(
            args=["kubectl"], returncode=0, stdout="ok", stderr=""
        )
        with mock.patch("backend.api.system.subprocess.run", return_value=completed):
            resp = app_client.post("/api/terminal/execute", json={"command": "get pods"})
        assert resp.status_code == 200

    def test_kubectl_missing_returns_500(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "enable_terminal", True)
        with mock.patch("backend.api.system.subprocess.run", side_effect=FileNotFoundError()):
            resp = app_client.post("/api/terminal/execute", json={"command": "get pods"})
        assert resp.status_code == 500

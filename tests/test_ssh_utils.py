"""Tests for the shared SSH client construction helpers."""

from unittest import mock

from backend.config import settings
from backend.utils.ssh import build_ssh_client, connect_kwargs_for


class TestBuildSshClient:
    @mock.patch("paramiko.SSHClient")
    def test_rejects_unknown_hosts_by_default(self, client_cls, monkeypatch):
        import paramiko

        monkeypatch.setattr(settings, "ssh_auto_add_host_keys", False)
        client = client_cls.return_value

        build_ssh_client()

        client.load_system_host_keys.assert_called_once()
        policy = client.set_missing_host_key_policy.call_args.args[0]
        assert isinstance(policy, paramiko.RejectPolicy)

    @mock.patch("paramiko.SSHClient")
    def test_auto_add_opt_in(self, client_cls, monkeypatch, caplog):
        import paramiko

        monkeypatch.setattr(settings, "ssh_auto_add_host_keys", True)
        client = client_cls.return_value

        build_ssh_client()

        policy = client.set_missing_host_key_policy.call_args.args[0]
        assert isinstance(policy, paramiko.AutoAddPolicy)
        assert "Do not use this outside lab environments" in caplog.text


class TestConnectKwargs:
    def test_password_auth(self):
        kwargs = connect_kwargs_for(
            {
                "host": "10.0.0.5",
                "port": 2222,
                "username": "ops",
                "auth_type": "password",
                "password": "pw",
            }
        )
        assert kwargs == {
            "hostname": "10.0.0.5",
            "port": 2222,
            "username": "ops",
            "password": "pw",
        }

    def test_key_auth(self):
        kwargs = connect_kwargs_for(
            {
                "host": "10.0.0.5",
                "username": "ops",
                "auth_type": "key",
                "key_path": "/home/ops/.ssh/id_rsa",
            }
        )
        assert kwargs["key_filename"] == "/home/ops/.ssh/id_rsa"
        assert kwargs["port"] == 22
        assert "password" not in kwargs

    def test_key_auth_without_path_falls_back_to_password(self):
        kwargs = connect_kwargs_for(
            {"host": "h", "username": "u", "auth_type": "key", "password": "pw"}
        )
        assert kwargs["password"] == "pw"

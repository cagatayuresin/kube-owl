"""
KubeOwl v2 — Araç Testleri
kubectl_mock ve güvenlik doğrulama testleri.
"""

import pytest
from backend.tools.kubectl_mock import kubectl_mock
from backend.utils.security import validate_kubectl_command


class TestMockKubectl:
    """Mock kubectl aracı testleri — doğrudan fonksiyon çağrısı."""

    def test_get_pods_production(self):
        """Senaryo 1: production'da CrashLoopBackOff pod'ları görünür."""
        output = kubectl_mock("get pods -n production")
        assert "CrashLoopBackOff" in output, "CrashLoopBackOff pod'lar görünmeli"
        assert "api-server" in output, "api-server pod'u görünmeli"

    def test_get_pods_staging_imagepull(self):
        """Senaryo 2: staging'de ImagePullBackOff hatası."""
        output = kubectl_mock("get pods -n staging")
        assert "ImagePullBackOff" in output, "ImagePullBackOff görünmeli"

    def test_describe_pod_shows_events(self):
        """describe pod komutu Events veya OOMKilled içermeli."""
        output = kubectl_mock("describe pod api-server-7d9f8b6c4-x2k9l -n production")
        assert "Events" in output or "OOMKilled" in output, \
            "Events veya OOMKilled görünmeli"

    def test_get_nodes_shows_status(self):
        """Node listesi durum bilgisi içermeli."""
        output = kubectl_mock("get nodes")
        assert "Ready" in output or "NotReady" in output, "Node durumu görünmeli"

    def test_logs_command(self):
        """logs komutu log çıktısı döndürmeli."""
        output = kubectl_mock("logs api-server-7d9f8b6c4-x2k9l -n production")
        assert len(output) > 10, "Log çıktısı boş olmamalı"

    def test_top_pods_resource_usage(self):
        """top pods kaynak kullanımı bilgisi içermeli."""
        output = kubectl_mock("top pods -n production")
        assert "CPU" in output or "MEMORY" in output or "Mi" in output or "m" in output, \
            "Kaynak kullanımı görünmeli"

    def test_node_notready_senaryo(self):
        """worker-2 describe çıktısı dolu olmalı."""
        output = kubectl_mock("describe node worker-2")
        assert len(output) > 50, "describe node çıktısı dolu olmalı"

    def test_unknown_command_returns_message(self):
        """Bilinmeyen komut hata mesajı döndürmeli."""
        output = kubectl_mock("version")
        assert isinstance(output, str) and len(output) > 0


class TestSecurityValidator:
    """kubectl güvenlik doğrulama testleri.
    Validator 'kubectl' prefix'i OLMADAN sub-command alır.
    """

    def test_get_pods_allowed(self):
        """get komutu izinli."""
        valid, msg = validate_kubectl_command("get pods")
        assert valid, f"get pods izinli olmalı: {msg}"

    def test_describe_allowed(self):
        """describe komutu izinli."""
        valid, msg = validate_kubectl_command("describe pod my-pod")
        assert valid, f"describe izinli olmalı: {msg}"

    def test_logs_allowed(self):
        """logs komutu izinli."""
        valid, msg = validate_kubectl_command("logs my-pod --previous")
        assert valid, f"logs izinli olmalı: {msg}"

    def test_top_allowed(self):
        """top komutu izinli."""
        valid, msg = validate_kubectl_command("top pods")
        assert valid, f"top izinli olmalı: {msg}"

    def test_delete_blocked(self):
        """delete komutu engellenmeli."""
        valid, msg = validate_kubectl_command("delete pod my-pod")
        assert not valid, "delete komutu engellenmiş olmalı"

    def test_apply_blocked(self):
        """apply komutu engellenmeli."""
        valid, msg = validate_kubectl_command("apply -f deployment.yaml")
        assert not valid, "apply komutu engellenmiş olmalı"

    def test_exec_blocked(self):
        """exec komutu engellenmeli."""
        valid, msg = validate_kubectl_command("exec -it my-pod -- bash")
        assert not valid, "exec komutu engellenmiş olmalı"

    def test_pipe_blocked(self):
        """Pipe karakteri engellenmeli."""
        valid, msg = validate_kubectl_command("get pods | grep CrashLoop")
        assert not valid, "Pipe içeren komut engellenmiş olmalı"

    def test_semicolon_blocked(self):
        """Noktalı virgül engellenmeli."""
        valid, msg = validate_kubectl_command("get pods; ls -la")
        assert not valid, "Noktalı virgül içeren komut engellenmiş olmalı"

    def test_empty_command_blocked(self):
        """Boş komut engellenmeli."""
        valid, msg = validate_kubectl_command("")
        assert not valid, "Boş komut engellenmiş olmalı"

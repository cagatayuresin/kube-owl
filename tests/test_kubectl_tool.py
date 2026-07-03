"""Tests for the real kubectl tool (subprocess and SSH paths, fully mocked)."""

import subprocess
from unittest import mock

from backend.tools.kubectl_tool import _merge_streams, get_kubectl_tool, kubectl_exec


def _completed(stdout: str = "", stderr: str = "", returncode: int = 0):
    return subprocess.CompletedProcess(
        args=["kubectl"], returncode=returncode, stdout=stdout, stderr=stderr
    )


class TestMergeStreams:
    def test_stdout_only(self):
        assert _merge_streams("out", "") == "out"

    def test_stderr_only(self):
        assert _merge_streams("", "err") == "err"

    def test_both_merged(self):
        merged = _merge_streams("out", "err")
        assert "out" in merged and "err" in merged and "stderr" in merged

    def test_empty_placeholder(self):
        assert "no output" in _merge_streams("", "")


class TestKubectlExecLocal:
    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_successful_command(self, run_mock, _session):
        run_mock.return_value = _completed(stdout="NAME READY\napi 1/1")
        output = kubectl_exec("get pods -n default")
        assert "NAME READY" in output
        run_mock.assert_called_once()
        assert run_mock.call_args.args[0][:2] == ["kubectl", "get"]

    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_stderr_included(self, run_mock, _session):
        run_mock.return_value = _completed(stdout="", stderr="warning: x", returncode=1)
        output = kubectl_exec("get pods")
        assert "warning: x" in output

    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_timeout_reported(self, run_mock, _session):
        run_mock.side_effect = subprocess.TimeoutExpired(cmd="kubectl", timeout=30)
        output = kubectl_exec("get pods")
        assert output.startswith("ERROR:")
        assert "timed out" in output

    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_kubectl_missing_reported(self, run_mock, _session):
        run_mock.side_effect = FileNotFoundError()
        output = kubectl_exec("get pods")
        assert "kubectl not found" in output

    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_output_sanitized(self, run_mock, _session):
        run_mock.return_value = _completed(stdout="token: supersecretvalue123")
        output = kubectl_exec("get secrets")
        assert "supersecretvalue123" not in output

    def test_blocked_command_never_executes(self):
        with mock.patch("backend.tools.kubectl_tool.subprocess.run") as run_mock:
            output = kubectl_exec("delete pod x")
            assert output.startswith("ERROR:")
            run_mock.assert_not_called()

    @mock.patch("backend.tools.kubectl_tool.get_active_session_details", return_value=None)
    @mock.patch("backend.tools.kubectl_tool.subprocess.run")
    def test_unexpected_error_reported(self, run_mock, _session):
        run_mock.side_effect = RuntimeError("boom")
        output = kubectl_exec("get pods")
        assert output.startswith("ERROR:")
        assert "boom" in output


class TestKubectlExecSSH:
    def _fake_ssh_client(self, stdout_text: str, stderr_text: str = "", exit_code: int = 0):
        client = mock.MagicMock()
        stdout = mock.MagicMock()
        stdout.read.return_value = stdout_text.encode()
        stdout.channel.recv_exit_status.return_value = exit_code
        stderr = mock.MagicMock()
        stderr.read.return_value = stderr_text.encode()
        client.exec_command.return_value = (mock.MagicMock(), stdout, stderr)
        return client

    @mock.patch("backend.tools.kubectl_tool.build_ssh_client")
    @mock.patch("backend.tools.kubectl_tool.get_active_session_details")
    def test_ssh_execution(self, session_mock, build_mock):
        session_mock.return_value = {
            "host": "10.0.0.5",
            "port": 22,
            "username": "ops",
            "auth_type": "password",
            "password": "pw",
        }
        client = self._fake_ssh_client("pod-a Running")
        build_mock.return_value = client

        output = kubectl_exec("get pods")

        assert "pod-a Running" in output
        client.connect.assert_called_once()
        called_cmd = client.exec_command.call_args.args[0]
        assert called_cmd.startswith("kubectl get pods")
        client.close.assert_called_once()

    @mock.patch("backend.tools.kubectl_tool.build_ssh_client")
    @mock.patch("backend.tools.kubectl_tool.get_active_session_details")
    def test_ssh_client_closed_on_error(self, session_mock, build_mock):
        session_mock.return_value = {"host": "h", "username": "u", "auth_type": "password"}
        client = mock.MagicMock()
        client.connect.side_effect = RuntimeError("unreachable")
        build_mock.return_value = client

        output = kubectl_exec("get pods")

        assert output.startswith("ERROR:")
        client.close.assert_called_once()


def test_tool_wrapper_metadata():
    tool = get_kubectl_tool()
    assert tool.metadata.name == "kubectl_exec"
    assert "READ-ONLY" in tool.metadata.description

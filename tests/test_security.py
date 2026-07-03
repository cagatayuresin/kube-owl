"""Tests for the kubectl command validator and output sanitizer."""

from backend.utils.security import sanitize_kubectl_output, validate_kubectl_command


class TestValidateKubectlCommand:
    def test_get_pods_allowed(self):
        valid, msg = validate_kubectl_command("get pods")
        assert valid, msg

    def test_describe_allowed(self):
        valid, msg = validate_kubectl_command("describe pod my-pod")
        assert valid, msg

    def test_logs_allowed(self):
        valid, msg = validate_kubectl_command("logs my-pod --previous")
        assert valid, msg

    def test_top_allowed(self):
        valid, msg = validate_kubectl_command("top pods")
        assert valid, msg

    def test_delete_blocked(self):
        valid, _ = validate_kubectl_command("delete pod my-pod")
        assert not valid

    def test_apply_blocked(self):
        valid, _ = validate_kubectl_command("apply -f deployment.yaml")
        assert not valid

    def test_exec_blocked(self):
        valid, _ = validate_kubectl_command("exec -it my-pod -- bash")
        assert not valid

    def test_pipe_blocked(self):
        valid, _ = validate_kubectl_command("get pods | grep CrashLoop")
        assert not valid

    def test_semicolon_blocked(self):
        valid, _ = validate_kubectl_command("get pods; ls -la")
        assert not valid

    def test_command_substitution_blocked(self):
        valid, _ = validate_kubectl_command("get pods $(rm -rf /)")
        assert not valid

    def test_backtick_blocked(self):
        valid, _ = validate_kubectl_command("get pods `whoami`")
        assert not valid

    def test_redirect_blocked(self):
        valid, _ = validate_kubectl_command("get pods > /tmp/out")
        assert not valid

    def test_empty_command_blocked(self):
        valid, _ = validate_kubectl_command("")
        assert not valid

    def test_whitespace_only_blocked(self):
        valid, _ = validate_kubectl_command("   ")
        assert not valid

    def test_unknown_subcommand_blocked(self):
        valid, msg = validate_kubectl_command("version")
        assert not valid
        assert "not allowed" in msg

    def test_resource_name_containing_blocked_word_is_allowed(self):
        # Token-based matching: a pod NAMED after a blocked word is fine.
        valid, msg = validate_kubectl_command("get pods my-delete-job -n default")
        assert valid, msg

    def test_label_value_containing_run_is_allowed(self):
        valid, msg = validate_kubectl_command("get pods -l app=running-service")
        assert valid, msg


class TestSanitizeKubectlOutput:
    def test_empty_output_passthrough(self):
        assert sanitize_kubectl_output("") == ""

    def test_token_redacted(self):
        output = "token: abc123secret"
        assert "abc123secret" not in sanitize_kubectl_output(output)
        assert "[REDACTED]" in sanitize_kubectl_output(output)

    def test_password_redacted(self):
        output = "password=SuperSecret99"
        sanitized = sanitize_kubectl_output(output)
        assert "SuperSecret99" not in sanitized

    def test_api_key_redacted(self):
        output = "api_key: sk-verysecretvalue"
        sanitized = sanitize_kubectl_output(output)
        assert "sk-verysecretvalue" not in sanitized

    def test_long_base64_redacted(self):
        blob = "A" * 60 + "=="
        sanitized = sanitize_kubectl_output(f"data: {blob}")
        assert blob not in sanitized
        assert "[BASE64_REDACTED]" in sanitized

    def test_normal_output_untouched(self):
        output = "NAME   READY   STATUS    RESTARTS\napi-server  1/1  Running  0"
        assert sanitize_kubectl_output(output) == output

"""Command security: kubectl allowlist validation and output sanitization."""

import logging
import re

logger = logging.getLogger(__name__)

# Allowed (read-only) kubectl subcommands. This allowlist is the primary guard.
ALLOWED_COMMANDS = frozenset({"get", "describe", "logs", "top"})

# Blocked write/exec subcommands. Matched token-by-token (not by substring) so a
# resource named e.g. "my-delete-job" is not falsely rejected.
BLOCKED_SUBCOMMANDS = frozenset(
    {
        "exec",
        "delete",
        "apply",
        "edit",
        "patch",
        "scale",
        "cordon",
        "drain",
        "taint",
        "label",
        "annotate",
        "port-forward",
        "cp",
        "attach",
        "run",
        "create",
        "replace",
        "rollout",
        "autoscale",
        "expose",
        "set",
        "proxy",
    }
)

# Shell metacharacters that must never appear in a validated command.
SHELL_METACHARACTERS = ("|", ">", "<", "&", ";", "`", "$(", "${", "\n", "\r")


def validate_kubectl_command(command: str) -> tuple[bool, str]:
    """Validate a kubectl command against the read-only allowlist.

    Args:
        command: The arguments that follow ``kubectl`` (e.g. ``"get pods -n default"``).

    Returns:
        A ``(is_valid, error_message)`` tuple. ``error_message`` is empty when valid.
    """
    if not command or not command.strip():
        return False, "Command must not be empty."

    command = command.strip()

    # Reject shell metacharacters outright (defends the SSH exec path).
    for meta in SHELL_METACHARACTERS:
        if meta in command:
            logger.warning("Blocked kubectl command (metacharacter %r): %s", meta, command)
            return False, f"Command blocked for security reasons (forbidden character: '{meta}')."

    parts = command.split()
    if not parts:
        return False, "Invalid command format."

    sub_command = parts[0].lower()

    # Token-based blocked-subcommand check.
    if sub_command in BLOCKED_SUBCOMMANDS:
        logger.warning("Blocked write/exec kubectl subcommand: %s", sub_command)
        return False, f"The '{sub_command}' subcommand is not allowed (read-only access only)."

    if sub_command not in ALLOWED_COMMANDS:
        logger.warning("Disallowed kubectl subcommand: %s", sub_command)
        return False, (
            f"The '{sub_command}' subcommand is not allowed. "
            f"Allowed subcommands: {', '.join(sorted(ALLOWED_COMMANDS))}."
        )

    logger.info("kubectl command validated: %s", command)
    return True, ""


def sanitize_kubectl_output(output: str) -> str:
    """Redact sensitive values (tokens, secrets, long base64 blobs) from output.

    Args:
        output: Raw kubectl output.

    Returns:
        The output with sensitive values replaced by redaction markers.
    """
    if not output:
        return output

    # Redact token/secret/password/api-key assignments.
    sanitized = re.sub(
        r"(token|secret|password|api[_-]?key)\s*[:=]\s*\S+",
        r"\1: [REDACTED]",
        output,
        flags=re.IGNORECASE,
    )

    # Redact long base64-encoded blobs (e.g. secret data).
    sanitized = re.sub(r"[A-Za-z0-9+/]{50,}={0,2}", "[BASE64_REDACTED]", sanitized)

    return sanitized

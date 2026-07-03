"""Real kubectl tool: executes read-only kubectl commands locally or over SSH."""

import logging
import subprocess

from llama_index.core.tools import FunctionTool

from ..api.system import get_active_session_details
from ..utils.security import sanitize_kubectl_output, validate_kubectl_command
from ..utils.ssh import build_ssh_client, connect_kwargs_for

logger = logging.getLogger(__name__)

KUBECTL_TIMEOUT_SECONDS = 30


def _merge_streams(stdout: str, stderr: str) -> str:
    """Combine stdout and stderr into a single display string."""
    output = stdout or ""
    if stderr:
        output = f"{output}\n--- stderr ---\n{stderr}" if output else stderr
    return output or "(command produced no output)"


def kubectl_exec(command: str) -> str:
    """Run a read-only kubectl command against the Kubernetes cluster.

    Allowed subcommands: get, describe, logs, top.
    Example inputs: ``"get pods -n default"``, ``"describe pod my-pod -n production"``,
    ``"logs my-pod --tail=50"``.

    Args:
        command: The arguments that follow ``kubectl`` (do not include the word
            ``kubectl`` itself).

    Returns:
        The command output, or an ``ERROR: ...`` string describing the failure.
    """
    logger.info("Running kubectl command: kubectl %s", command)

    is_valid, error_msg = validate_kubectl_command(command)
    if not is_valid:
        logger.warning("kubectl command blocked: %s — %s", command, error_msg)
        return f"ERROR: {error_msg}"

    try:
        session = get_active_session_details()

        if session:
            # Execute remotely over SSH.
            client = build_ssh_client()
            try:
                client.connect(**connect_kwargs_for(session))
                full_command = f"kubectl {command}"
                _stdin, stdout, stderr = client.exec_command(
                    full_command, timeout=KUBECTL_TIMEOUT_SECONDS
                )
                out = stdout.read().decode("utf-8")
                err = stderr.read().decode("utf-8")
                output = _merge_streams(out, err)
                exit_code = stdout.channel.recv_exit_status()
                logger.info("SSH kubectl command finished (exit code: %d)", exit_code)
            finally:
                client.close()
        else:
            # Execute locally.
            cmd_parts = ["kubectl", *command.split()]
            result = subprocess.run(
                cmd_parts,
                capture_output=True,
                text=True,
                timeout=KUBECTL_TIMEOUT_SECONDS,
            )
            output = _merge_streams(result.stdout, result.stderr)
            logger.info("Local kubectl command finished (exit code: %d)", result.returncode)

        # Redact sensitive values before handing output to the LLM.
        return sanitize_kubectl_output(output)

    except subprocess.TimeoutExpired:
        error_msg = f"kubectl command timed out ({KUBECTL_TIMEOUT_SECONDS} seconds)"
        logger.error(error_msg)
        return f"ERROR: {error_msg}"
    except FileNotFoundError:
        error_msg = "kubectl not found. Make sure kubectl is installed and on PATH."
        logger.error(error_msg)
        return f"ERROR: {error_msg}"
    except Exception as e:
        error_msg = f"kubectl execution error: {e!s}"
        logger.error(error_msg)
        return f"ERROR: {error_msg}"


def get_kubectl_tool() -> FunctionTool:
    """Return the real kubectl executor wrapped as a LlamaIndex FunctionTool."""
    return FunctionTool.from_defaults(
        fn=kubectl_exec,
        name="kubectl_exec",
        description=(
            "Run a READ-ONLY kubectl command against the Kubernetes cluster. "
            "Use it to inspect pods, services, deployments, and nodes. "
            "Allowed subcommands: get, describe, logs, top. "
            "Example: kubectl_exec('get pods -n default') or "
            "kubectl_exec('describe pod my-pod -n production'). "
            "Do not prefix the command with 'kubectl'; pass only the subcommand."
        ),
    )

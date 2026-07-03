"""System endpoints: health, config, k8s status, SSH sessions, and the terminal."""

import asyncio
import json
import logging
import os
import stat
import subprocess
from datetime import UTC, datetime
from typing import Any

from dotenv import set_key
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from ..config import PLACEHOLDER_API_KEY, settings
from ..core.indexer import get_all_documents, get_collection_count
from ..utils.security import validate_kubectl_command
from ..utils.ssh import build_ssh_client, connect_kwargs_for

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["System"])

TERMINAL_TIMEOUT_SECONDS = 60


class SystemConfigRequest(BaseModel):
    """Partial settings update; only the provided fields are changed."""

    default_provider: str | None = None
    ollama_base_url: str | None = None
    ollama_model: str | None = None
    ollama_embed_model: str | None = None
    gemini_api_key: str | None = None
    gemini_model: str | None = None
    gemini_embed_model: str | None = None
    anthropic_api_key: str | None = None
    anthropic_model: str | None = None
    openai_api_key: str | None = None
    openai_model: str | None = None
    ollama_cloud_url: str | None = None
    ollama_cloud_model: str | None = None


class SSHSession(BaseModel):
    """A saved SSH connection used to run kubectl on a remote host."""

    id: str
    name: str
    host: str
    port: int = 22
    username: str
    auth_type: str = "password"  # "password" or "key"
    password: str | None = None
    key_path: str | None = None


class SessionActiveRequest(BaseModel):
    """Selects the active SSH session (``None`` means local execution)."""

    session_id: str | None


class TerminalCommandRequest(BaseModel):
    """A kubectl command submitted from the terminal UI."""

    command: str


# ID of the SSH session the agent/terminal currently targets (process-local).
_active_session_id: str | None = None


@router.get("/health")
async def health_check() -> dict[str, str]:
    """Report service liveness."""
    return {
        "status": "ok",
        "timestamp": datetime.now(UTC).isoformat(),
    }


@router.get("/config")
async def get_config() -> dict[str, Any]:
    """Return the current system configuration summary."""
    documents = get_all_documents()
    collection_count = get_collection_count()

    return {
        "default_provider": settings.default_provider,
        "available_providers": ["ollama", "gemini", "claude", "openai", "ollama-cloud"],
        "kubeconfig_found": settings.has_kubeconfig,
        "enable_terminal": settings.enable_terminal,
        "indexed_documents": len(documents),
        "chroma_collection_count": collection_count,
    }


def _mask_key(value: str) -> str:
    """Mask a configured API key for display; empty when unset/placeholder."""
    return "***" if value and value != PLACEHOLDER_API_KEY else ""


@router.get("/config/raw")
async def get_raw_config() -> dict[str, Any]:
    """Return raw configuration for the settings form (API keys masked)."""
    return {
        "default_provider": settings.default_provider,
        "ollama_base_url": settings.ollama_base_url,
        "ollama_model": settings.ollama_model,
        "ollama_embed_model": settings.ollama_embed_model,
        "gemini_api_key": _mask_key(settings.gemini_api_key),
        "gemini_model": settings.gemini_model,
        "gemini_embed_model": settings.gemini_embed_model,
        "anthropic_api_key": _mask_key(settings.anthropic_api_key),
        "anthropic_model": settings.anthropic_model,
        "openai_api_key": _mask_key(settings.openai_api_key),
        "openai_model": settings.openai_model,
        "ollama_cloud_url": settings.ollama_cloud_url,
        "ollama_cloud_model": settings.ollama_cloud_model,
    }


def _apply_config_updates(updates: dict[str, Any]) -> None:
    """Apply settings updates in memory and persist them to ``.env``."""
    env_path = os.path.join(os.getcwd(), ".env")
    if not os.path.exists(env_path):
        example_path = os.path.join(os.getcwd(), ".env.example")
        if os.path.exists(example_path):
            import shutil

            shutil.copy(example_path, env_path)

    for k, v in updates.items():
        # Masked values mean "unchanged" and are skipped.
        if v is not None and v != "***" and v != "":
            setattr(settings, k, v)  # update the live settings object
            set_key(env_path, k.upper(), v)  # persist to .env


@router.post("/config/update")
async def update_config(req: SystemConfigRequest) -> dict[str, str]:
    """Update settings and persist them to the ``.env`` file."""
    updates = req.model_dump(exclude_unset=True)
    await asyncio.to_thread(_apply_config_updates, updates)

    # Cached agents may hold stale provider/model configuration.
    from ..core.agent import reset_agent_cache

    reset_agent_cache()

    return {"status": "success", "message": "Settings updated successfully."}


@router.get("/config/providers")
async def get_providers() -> dict[str, Any]:
    """List the available LLM providers with their display metadata."""

    def _key_set(value: str) -> bool:
        return bool(value and value != PLACEHOLDER_API_KEY)

    providers = [
        {
            "id": "ollama",
            "name": "Ollama (Local)",
            "model": settings.ollama_model,
            "embed_model": settings.ollama_embed_model,
            "base_url": settings.ollama_base_url,
            "description": "Local LLM — data never leaves your machine, free",
        },
        {
            "id": "gemini",
            "name": "Google Gemini (Cloud)",
            "model": settings.gemini_model,
            "embed_model": settings.gemini_embed_model,
            "api_key_set": _key_set(settings.gemini_api_key),
            "description": "Cloud LLM — faster and more capable, requires an API key",
        },
        {
            "id": "claude",
            "name": "Anthropic Claude",
            "model": settings.anthropic_model,
            "embed_model": "Fallback to Ollama",
            "api_key_set": _key_set(settings.anthropic_api_key),
            "description": "Claude models with strong analytical capabilities",
        },
        {
            "id": "openai",
            "name": "OpenAI",
            "model": settings.openai_model,
            "embed_model": "Fallback to Ollama",
            "api_key_set": _key_set(settings.openai_api_key),
            "description": "OpenAI GPT models",
        },
        {
            "id": "ollama-cloud",
            "name": "Ollama (Cloud)",
            "model": settings.ollama_cloud_model,
            "embed_model": settings.ollama_embed_model,
            "base_url": settings.ollama_cloud_url,
            "description": "A remote Ollama instance",
        },
    ]

    return {
        "default_provider": settings.default_provider,
        "providers": providers,
    }


@router.get("/config/k8s-status")
async def get_k8s_status() -> dict[str, Any]:
    """Report kubectl connectivity status."""
    result: dict[str, Any] = {
        "kubeconfig_found": settings.has_kubeconfig,
        "cluster_reachable": False,
        "context": "",
    }

    if settings.has_kubeconfig:
        try:
            # Fetch the current context (off the event loop).
            context_result = await asyncio.to_thread(
                subprocess.run,
                ["kubectl", "config", "current-context"],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if context_result.returncode == 0:
                result["context"] = context_result.stdout.strip()

            # Probe cluster reachability.
            cluster_result = await asyncio.to_thread(
                subprocess.run,
                ["kubectl", "cluster-info"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            result["cluster_reachable"] = cluster_result.returncode == 0

        except (subprocess.TimeoutExpired, FileNotFoundError) as e:
            logger.warning("kubectl reachability check failed: %s", e)
        except Exception as e:
            logger.error("kubectl status check error: %s", e)

    return result


# --- SSH session management ---


def _load_sessions() -> list[dict]:
    """Load saved SSH sessions from disk (empty list on error)."""
    if not os.path.exists(settings.sessions_file):
        return []
    try:
        with open(settings.sessions_file) as f:
            return json.load(f)
    except Exception as e:
        logger.error("Could not read the sessions file: %s", e)
        return []


def _save_sessions(sessions: list[dict]) -> None:
    """Persist SSH sessions to disk with owner-only permissions.

    The file may contain plaintext SSH passwords, so it is chmod'ed to 0600.
    """
    try:
        os.makedirs(os.path.dirname(settings.sessions_file), exist_ok=True)
        with open(settings.sessions_file, "w") as f:
            json.dump(sessions, f, indent=4)
        os.chmod(settings.sessions_file, stat.S_IRUSR | stat.S_IWUSR)
    except Exception as e:
        logger.error("Could not write the sessions file: %s", e)


@router.get("/k8s/sessions")
async def list_ssh_sessions() -> dict[str, Any]:
    """List saved SSH sessions (passwords masked)."""
    sessions = _load_sessions()
    for s in sessions:
        if "password" in s:
            # Masking placeholder, not a credential.
            s["password"] = "***"  # nosec B105
    return {"sessions": sessions, "active_session_id": _active_session_id}


@router.post("/k8s/sessions")
async def add_ssh_session(session: SSHSession) -> dict[str, str]:
    """Create or update a saved SSH session."""
    sessions = _load_sessions()

    for s in sessions:
        if s["id"] == session.id:
            s.update(session.model_dump())
            _save_sessions(sessions)
            return {"status": "updated", "id": session.id}

    sessions.append(session.model_dump())
    _save_sessions(sessions)
    return {"status": "created", "id": session.id}


@router.delete("/k8s/sessions/{session_id}")
async def delete_ssh_session(session_id: str) -> dict[str, str]:
    """Delete a saved SSH session."""
    sessions = _load_sessions()
    sessions = [s for s in sessions if s["id"] != session_id]
    _save_sessions(sessions)

    global _active_session_id
    if _active_session_id == session_id:
        _active_session_id = None

    return {"status": "deleted"}


@router.post("/k8s/sessions/active")
async def set_active_session(req: SessionActiveRequest) -> dict[str, Any]:
    """Select the SSH session the agent should target (``null`` for local)."""
    global _active_session_id
    _active_session_id = req.session_id

    # The kubectl mode may have changed; cached agents hold the old tool.
    from ..core.agent import reset_agent_cache

    reset_agent_cache()

    return {"status": "success", "active_session_id": _active_session_id}


def get_active_session_details() -> dict | None:
    """Return the active SSH session's saved details, or ``None`` for local mode."""
    if not _active_session_id:
        return None
    sessions = _load_sessions()
    for s in sessions:
        if s["id"] == _active_session_id:
            return s
    return None


# --- Terminal ---


def _run_terminal_locally(command: str) -> tuple[str, int]:
    """Run a validated kubectl command locally and return (output, exit code)."""
    cmd_parts = ["kubectl", *command.split()]
    result = subprocess.run(
        cmd_parts, capture_output=True, text=True, timeout=TERMINAL_TIMEOUT_SECONDS
    )
    output = result.stdout or ""
    if result.stderr:
        output = f"{output}\n{result.stderr}" if output else result.stderr
    return output, result.returncode


def _run_terminal_over_ssh(session: dict, command: str) -> tuple[str, int]:
    """Run a validated kubectl command on the active SSH session."""
    client = build_ssh_client()
    try:
        client.connect(**connect_kwargs_for(session))
        _stdin, stdout, stderr = client.exec_command(
            f"kubectl {command}", timeout=TERMINAL_TIMEOUT_SECONDS
        )
        out = stdout.read().decode("utf-8", errors="replace")
        err = stderr.read().decode("utf-8", errors="replace")
        output = out
        if err:
            output = f"{output}\n{err}" if output else err
        return output, stdout.channel.recv_exit_status()
    finally:
        client.close()


@router.post("/terminal/execute")
async def execute_terminal_command(req: TerminalCommandRequest) -> dict[str, Any]:
    """Run a kubectl command from the terminal UI.

    Disabled unless ``ENABLE_TERMINAL=true``. Commands must be kubectl
    invocations and must pass the read-only allowlist validator; they run
    locally or on the active SSH session.
    """
    if not settings.enable_terminal:
        raise HTTPException(
            status_code=403,
            detail="The terminal is disabled. Set ENABLE_TERMINAL=true to enable it.",
        )

    command = req.command.strip()
    if not command:
        return {"output": "", "exit_code": 0}

    # Only kubectl commands are accepted; the 'kubectl' prefix is optional.
    if command.split()[0] == "kubectl":
        command = command[len("kubectl") :].strip()

    is_valid, error_msg = validate_kubectl_command(command)
    if not is_valid:
        raise HTTPException(status_code=400, detail=error_msg)

    session = get_active_session_details()

    try:
        if session:
            output, exit_code = await asyncio.to_thread(_run_terminal_over_ssh, session, command)
        else:
            output, exit_code = await asyncio.to_thread(_run_terminal_locally, command)

        return {"output": output, "exit_code": exit_code}

    except subprocess.TimeoutExpired:
        raise HTTPException(status_code=504, detail="The command timed out.") from None
    except FileNotFoundError:
        raise HTTPException(status_code=500, detail="kubectl not found on the server.") from None
    except Exception as e:
        logger.error("Terminal command error: %s", e)
        return {"output": f"ERROR: {e!s}", "exit_code": -1}

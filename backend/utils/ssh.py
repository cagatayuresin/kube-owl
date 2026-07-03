"""Shared SSH client construction with host-key verification."""

import logging
from typing import TYPE_CHECKING

from ..config import settings

if TYPE_CHECKING:
    import paramiko

logger = logging.getLogger(__name__)


def build_ssh_client() -> "paramiko.SSHClient":
    """Create an SSH client with host-key verification.

    System host keys are loaded and unknown hosts are rejected by default.
    Setting ``SSH_AUTO_ADD_HOST_KEYS=true`` opts into auto-accepting unknown
    host keys, which is insecure (MITM) and logged loudly.

    Returns:
        A configured ``paramiko.SSHClient`` (not yet connected).
    """
    import paramiko

    client = paramiko.SSHClient()
    client.load_system_host_keys()
    if settings.ssh_auto_add_host_keys:
        logger.warning(
            "SSH_AUTO_ADD_HOST_KEYS is enabled: unknown host keys will be "
            "accepted automatically. Do not use this outside lab environments."
        )
        client.set_missing_host_key_policy(paramiko.AutoAddPolicy())  # nosec B507
    else:
        client.set_missing_host_key_policy(paramiko.RejectPolicy())
    return client


def connect_kwargs_for(session: dict) -> dict:
    """Build ``paramiko.SSHClient.connect`` kwargs from a saved session dict.

    Args:
        session: A saved SSH session (host, port, username, auth details).

    Returns:
        Keyword arguments for ``SSHClient.connect``.
    """
    connect_kwargs = {
        "hostname": session["host"],
        "port": session.get("port", 22),
        "username": session["username"],
    }
    if session.get("auth_type") == "key" and session.get("key_path"):
        connect_kwargs["key_filename"] = session["key_path"]
    else:
        connect_kwargs["password"] = session.get("password")
    return connect_kwargs

"""Upload file handling: validation, safe filename sanitization, and storage."""

import asyncio
import logging
import re
from pathlib import Path

from fastapi import UploadFile

from ..config import settings

logger = logging.getLogger(__name__)

# Allowed upload file extensions.
ALLOWED_EXTENSIONS = {".pdf", ".md", ".txt"}

# Characters kept in a sanitized filename; everything else is stripped.
_SAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]")

# Read uploads in fixed-size chunks so oversized files are rejected before being
# fully buffered in memory.
_CHUNK_SIZE = 1024 * 1024  # 1 MiB


def sanitize_filename(filename: str) -> str:
    """Reduce an arbitrary filename to a safe basename.

    Strips any directory components and replaces unsafe characters, preventing
    path traversal (e.g. ``../../etc/passwd``) and absolute-path escapes.

    Args:
        filename: The client-supplied filename.

    Returns:
        A safe filename containing only ``[A-Za-z0-9._-]``.

    Raises:
        ValueError: If the filename is empty or sanitizes to an empty/dot-only value.
    """
    if not filename or not filename.strip():
        raise ValueError("Filename must not be empty.")

    # Drop any directory components (handles both / and \ separators).
    base = Path(filename.replace("\\", "/")).name
    safe = _SAFE_FILENAME_RE.sub("_", base).lstrip(".")

    if not safe or set(safe) <= {".", "_"}:
        raise ValueError(f"Invalid filename: {filename!r}")

    return safe


def resolve_within(directory: Path, filename: str) -> Path:
    """Resolve ``filename`` under ``directory`` and assert it stays inside it.

    Args:
        directory: The directory that must contain the resolved path.
        filename: A (already sanitized) filename.

    Returns:
        The resolved absolute path inside ``directory``.

    Raises:
        ValueError: If the resolved path escapes ``directory``.
    """
    directory = directory.resolve()
    candidate = (directory / filename).resolve()
    if not candidate.is_relative_to(directory):
        raise ValueError(f"Resolved path escapes the target directory: {filename!r}")
    return candidate


def validate_file(file: UploadFile) -> tuple[bool, str]:
    """Validate an uploaded file's name and extension.

    Args:
        file: The FastAPI ``UploadFile``.

    Returns:
        A ``(is_valid, error_message)`` tuple. ``error_message`` is empty when valid.
    """
    if not file.filename:
        return False, "Filename must not be empty."

    ext = Path(file.filename).suffix.lower()
    if ext not in ALLOWED_EXTENSIONS:
        return False, (
            f"Unsupported file format: {ext}. "
            f"Allowed formats: {', '.join(sorted(ALLOWED_EXTENSIONS))}."
        )

    return True, ""


async def save_uploaded_file(file: UploadFile) -> str:
    """Persist an uploaded file to the upload directory, enforcing the size limit.

    The file is streamed in chunks and rejected as soon as the running total
    exceeds the configured maximum, so oversized uploads are never fully
    buffered in memory.

    Args:
        file: The FastAPI ``UploadFile``.

    Returns:
        The absolute path of the saved file.

    Raises:
        ValueError: If the filename is invalid or the file exceeds the size limit.
    """
    upload_dir = settings.upload_path
    await asyncio.to_thread(upload_dir.mkdir, parents=True, exist_ok=True)

    safe_name = sanitize_filename(file.filename or "")
    file_path = resolve_within(upload_dir, safe_name)

    max_bytes = settings.max_file_size_bytes
    chunks: list[bytes] = []
    total = 0

    while chunk := await file.read(_CHUNK_SIZE):
        total += len(chunk)
        if total > max_bytes:
            raise ValueError(f"File too large: exceeds the {settings.max_file_size_mb}MB limit.")
        chunks.append(chunk)

    # Write in one go off the event loop (bounded by the size limit above).
    await asyncio.to_thread(file_path.write_bytes, b"".join(chunks))

    logger.info("File saved: %s (%d bytes)", file_path, total)
    return str(file_path)

"""Tests for upload file handling: sanitization, containment, and size limits."""

import io
from pathlib import Path

import pytest
from fastapi import UploadFile

from backend.config import settings
from backend.utils.file_handler import (
    resolve_within,
    sanitize_filename,
    save_uploaded_file,
    validate_file,
)


def _upload(name: str, content: bytes = b"hello") -> UploadFile:
    return UploadFile(filename=name, file=io.BytesIO(content))


class TestSanitizeFilename:
    def test_plain_name_kept(self):
        assert sanitize_filename("runbook.md") == "runbook.md"

    def test_traversal_stripped(self):
        assert sanitize_filename("../../etc/passwd") == "passwd"

    def test_absolute_path_stripped(self):
        assert sanitize_filename("/etc/shadow") == "shadow"

    def test_windows_separators_stripped(self):
        assert sanitize_filename("..\\..\\boot.ini") == "boot.ini"

    def test_unsafe_characters_replaced(self):
        safe = sanitize_filename("my file (v2)!.txt")
        assert " " not in safe
        assert "(" not in safe
        assert safe.endswith(".txt")

    def test_leading_dots_stripped(self):
        assert not sanitize_filename("...hidden.md").startswith(".")

    def test_empty_rejected(self):
        with pytest.raises(ValueError):
            sanitize_filename("")

    def test_whitespace_only_rejected(self):
        with pytest.raises(ValueError):
            sanitize_filename("   ")

    def test_dots_only_rejected(self):
        with pytest.raises(ValueError):
            sanitize_filename("....")


class TestResolveWithin:
    def test_normal_file_resolves(self, tmp_path):
        result = resolve_within(tmp_path, "notes.txt")
        assert result == (tmp_path / "notes.txt").resolve()

    def test_escape_rejected(self, tmp_path):
        with pytest.raises(ValueError):
            resolve_within(tmp_path, "../outside.txt")


class TestValidateFile:
    def test_md_allowed(self):
        valid, msg = validate_file(_upload("guide.md"))
        assert valid, msg

    def test_pdf_allowed(self):
        valid, _ = validate_file(_upload("doc.PDF"))
        assert valid

    def test_exe_rejected(self):
        valid, msg = validate_file(_upload("malware.exe"))
        assert not valid
        assert "Unsupported" in msg

    def test_missing_name_rejected(self):
        f = UploadFile(filename=None, file=io.BytesIO(b""))
        valid, _ = validate_file(f)
        assert not valid


class TestSaveUploadedFile:
    async def test_saves_to_upload_dir(self):
        path = await save_uploaded_file(_upload("runbook.md", b"# Title\ncontent"))
        saved = Path(path)
        assert saved.exists()
        assert saved.parent == settings.upload_path
        assert saved.read_bytes() == b"# Title\ncontent"

    async def test_traversal_name_lands_inside_upload_dir(self):
        path = await save_uploaded_file(_upload("../../escape.txt", b"x"))
        assert Path(path).parent == settings.upload_path

    async def test_oversize_rejected_and_not_persisted(self, monkeypatch):
        monkeypatch.setattr(settings, "max_file_size_mb", 1)
        big = b"x" * (settings.max_file_size_bytes + 1)
        with pytest.raises(ValueError, match="too large"):
            await save_uploaded_file(_upload("big.txt", big))
        assert not (settings.upload_path / "big.txt").exists()

    async def test_exact_limit_allowed(self, monkeypatch):
        monkeypatch.setattr(settings, "max_file_size_mb", 1)
        exact = b"x" * settings.max_file_size_bytes
        path = await save_uploaded_file(_upload("exact.txt", exact))
        assert Path(path).stat().st_size == len(exact)

"""Tests for the /api/documents endpoints."""

import json
from unittest import mock

from backend.config import settings

FAKE_DOC = {
    "id": "doc_test123",
    "filename": "guide.md",
    "file_path": "/tmp/guide.md",
    "file_size": 10,
    "file_type": "md",
    "chunks": 2,
    "provider": "ollama",
    "status": "indexed",
    "indexed_at": "2026-01-01T00:00:00+00:00",
}


def _write_catalog(entries: list[dict]) -> None:
    """Write the documents.json catalog the API reads."""
    from backend.core.indexer import _get_documents_db_path

    path = _get_documents_db_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"documents": entries}), encoding="utf-8")


class TestUpload:
    def test_upload_and_index(self, app_client):
        with mock.patch(
            "backend.api.documents.index_document", return_value=FAKE_DOC
        ) as index_mock:
            resp = app_client.post(
                "/api/documents/upload",
                files={"file": ("guide.md", b"# Guide\ncontent", "text/markdown")},
            )

        assert resp.status_code == 200
        assert resp.json()["id"] == "doc_test123"
        index_mock.assert_called_once()
        # The file itself must land in the upload directory.
        assert (settings.upload_path / "guide.md").exists()

    def test_unsupported_extension_rejected(self, app_client):
        resp = app_client.post(
            "/api/documents/upload",
            files={"file": ("virus.exe", b"MZ", "application/octet-stream")},
        )
        assert resp.status_code == 400

    def test_oversize_rejected(self, app_client, monkeypatch):
        monkeypatch.setattr(settings, "max_file_size_mb", 1)
        big = b"x" * (settings.max_file_size_bytes + 1)
        resp = app_client.post(
            "/api/documents/upload",
            files={"file": ("big.txt", big, "text/plain")},
        )
        assert resp.status_code == 400
        assert "too large" in resp.json()["detail"]

    def test_indexing_failure_returns_500(self, app_client):
        with mock.patch(
            "backend.api.documents.index_document", side_effect=RuntimeError("chroma down")
        ):
            resp = app_client.post(
                "/api/documents/upload",
                files={"file": ("guide.md", b"# Guide", "text/markdown")},
            )
        assert resp.status_code == 500


class TestListAndDetail:
    def test_list_empty(self, app_client):
        resp = app_client.get("/api/documents")
        assert resp.status_code == 200
        assert resp.json() == {"documents": [], "total": 0}

    def test_list_with_entries(self, app_client):
        _write_catalog([FAKE_DOC])
        resp = app_client.get("/api/documents")
        assert resp.json()["total"] == 1

    def test_detail_found(self, app_client):
        _write_catalog([FAKE_DOC])
        resp = app_client.get("/api/documents/doc_test123")
        assert resp.status_code == 200
        assert resp.json()["filename"] == "guide.md"

    def test_detail_missing(self, app_client):
        resp = app_client.get("/api/documents/doc_ghost")
        assert resp.status_code == 404


class TestContent:
    def _catalog_with_file(self, filename: str, content: str = "hello") -> None:
        settings.upload_path.mkdir(parents=True, exist_ok=True)
        (settings.upload_path / filename).write_text(content, encoding="utf-8")
        _write_catalog([{**FAKE_DOC, "filename": filename}])

    def test_get_content(self, app_client):
        self._catalog_with_file("guide.md", "# Title")
        resp = app_client.get("/api/documents/content/doc_test123")
        assert resp.status_code == 200
        assert resp.json()["content"] == "# Title"

    def test_get_content_missing_doc(self, app_client):
        resp = app_client.get("/api/documents/content/doc_ghost")
        assert resp.status_code == 404

    def test_get_content_pdf_not_editable(self, app_client):
        _write_catalog([{**FAKE_DOC, "filename": "doc.pdf"}])
        resp = app_client.get("/api/documents/content/doc_test123")
        assert resp.status_code == 400

    def test_get_content_traversal_blocked(self, app_client):
        # A poisoned catalog entry must not escape the upload directory.
        _write_catalog([{**FAKE_DOC, "filename": "../../etc/passwd"}])
        resp = app_client.get("/api/documents/content/doc_test123")
        assert resp.status_code == 400

    def test_get_content_file_missing_on_disk(self, app_client):
        _write_catalog([FAKE_DOC])  # catalog entry without a real file
        resp = app_client.get("/api/documents/content/doc_test123")
        assert resp.status_code == 404

    def test_update_content_reindexes(self, app_client):
        self._catalog_with_file("guide.md", "old")
        with (
            mock.patch("backend.api.documents.delete_document", return_value=True),
            mock.patch("backend.api.documents.index_document", return_value=FAKE_DOC),
        ):
            resp = app_client.put(
                "/api/documents/content/doc_test123", json={"content": "new text"}
            )
        assert resp.status_code == 200
        assert (settings.upload_path / "guide.md").read_text(encoding="utf-8") == "new text"

    def test_update_content_missing_doc(self, app_client):
        resp = app_client.put("/api/documents/content/doc_ghost", json={"content": "x"})
        assert resp.status_code == 404


class TestDelete:
    def test_delete_document(self, app_client):
        _write_catalog([FAKE_DOC])
        with mock.patch("backend.api.documents.delete_document", return_value=True):
            resp = app_client.delete("/api/documents/doc_test123")
        assert resp.status_code == 200
        assert resp.json()["status"] == "deleted"

    def test_delete_missing_doc(self, app_client):
        resp = app_client.delete("/api/documents/doc_ghost")
        assert resp.status_code == 404

    def test_delete_failure_returns_500(self, app_client):
        _write_catalog([FAKE_DOC])
        with mock.patch("backend.api.documents.delete_document", return_value=False):
            resp = app_client.delete("/api/documents/doc_test123")
        assert resp.status_code == 500

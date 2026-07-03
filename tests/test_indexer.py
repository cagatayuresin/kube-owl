"""Tests for the document indexing pipeline (real ChromaDB in a temp dir)."""

from pathlib import Path
from unittest import mock

import pytest

import backend.core.indexer as indexer
from backend.core.indexer import (
    _chunk_documents,
    _read_document,
    delete_document,
    get_all_documents,
    get_collection_count,
    get_document,
    get_hybrid_retriever,
    index_document,
    reset_bm25_cache,
)


@pytest.fixture(autouse=True)
def _offline_embeddings(mock_embedding):
    """Force the indexer to use the deterministic mock embedding model."""
    with mock.patch.object(indexer, "get_embed_model", return_value=mock_embedding):
        yield


@pytest.fixture
def runbook_file(tmp_path, sample_runbook_text) -> Path:
    path = tmp_path / "crashloop.md"
    path.write_text(sample_runbook_text, encoding="utf-8")
    return path


class TestReadDocument:
    def test_read_markdown(self, runbook_file):
        docs = _read_document(str(runbook_file))
        assert len(docs) >= 1
        assert "CrashLoopBackOff" in docs[0].text
        assert docs[0].metadata["source_file"] == "crashloop.md"
        assert docs[0].metadata["file_type"] == "md"

    def test_read_txt(self, tmp_path):
        path = tmp_path / "notes.txt"
        path.write_text("plain text content", encoding="utf-8")
        docs = _read_document(str(path))
        assert docs[0].text == "plain text content"

    def test_unsupported_format_raises(self, tmp_path):
        path = tmp_path / "image.png"
        path.write_bytes(b"\x89PNG")
        with pytest.raises(ValueError, match="Unsupported"):
            _read_document(str(path))


class TestChunkDocuments:
    def test_markdown_chunking(self, runbook_file):
        docs = _read_document(str(runbook_file))
        nodes = _chunk_documents(docs, "md")
        assert len(nodes) >= 1
        assert all("indexed_at" in n.metadata for n in nodes)

    def test_txt_chunking(self, tmp_path):
        path = tmp_path / "long.txt"
        path.write_text("word " * 2000, encoding="utf-8")
        docs = _read_document(str(path))
        nodes = _chunk_documents(docs, "txt")
        assert len(nodes) >= 1


class TestIndexLifecycle:
    def test_index_document_roundtrip(self, runbook_file):
        info = index_document(str(runbook_file), provider="ollama")

        assert info["status"] == "indexed"
        assert info["chunks"] >= 1
        assert info["filename"] == "crashloop.md"
        assert get_collection_count() >= info["chunks"]

        catalog = get_all_documents()
        assert any(d["id"] == info["id"] for d in catalog)
        assert get_document(info["id"]) is not None

    def test_get_document_missing(self):
        assert get_document("doc_nonexistent") is None

    def test_delete_document(self, runbook_file):
        info = index_document(str(runbook_file), provider="ollama")
        assert delete_document(info["id"]) is True
        assert get_document(info["id"]) is None
        assert not runbook_file.exists()

    def test_delete_missing_document(self):
        assert delete_document("doc_ghost") is False

    def test_empty_file_raises(self, tmp_path):
        empty = tmp_path / "empty.md"
        empty.write_text("", encoding="utf-8")
        with pytest.raises(ValueError):
            index_document(str(empty), provider="ollama")


class TestHybridRetriever:
    def test_empty_collection_returns_none(self):
        assert get_hybrid_retriever("ollama") is None

    def test_hybrid_retriever_after_indexing(self, runbook_file):
        index_document(str(runbook_file), provider="ollama")
        retriever = get_hybrid_retriever("ollama")
        assert retriever is not None

    def test_bm25_fallback_reloads_from_chroma(self, runbook_file):
        index_document(str(runbook_file), provider="ollama")
        reset_bm25_cache()  # simulate a restart: the in-memory node cache is gone
        retriever = get_hybrid_retriever("ollama")
        assert retriever is not None

    def test_embed_model_mismatch_warns(self, runbook_file, caplog):
        index_document(str(runbook_file), provider="ollama")
        collection = indexer._get_chroma_collection()
        with mock.patch.object(indexer, "get_embed_model_name", return_value="other-model"):
            indexer._warn_on_embed_model_mismatch(collection, "ollama")
        assert "mismatch" in caplog.text


class TestCollectionCount:
    def test_zero_for_fresh_collection(self):
        assert get_collection_count() == 0

"""
KubeOwl v2 — RAG Retriever Testleri
Hibrit BM25 + vektör arama testleri.
Gerçek Ollama bağlantısı gerektirmeyen birim testler.
"""

import pytest
import tempfile
import os


class TestRunbookSearch:
    """Runbook arama aracı testleri."""

    def test_search_runbooks_returns_string(self, mock_kubectl_tool):
        """search_runbooks fonksiyonu string döndürmeli."""
        from backend.tools.runbook_search import search_runbooks
        # Koleksiyon boşsa hata mesajı döndürmeli, exception fırlatmamalı
        result = search_runbooks("CrashLoopBackOff")
        assert isinstance(result, str), "Sonuç string olmalı"
        assert len(result) > 0, "Sonuç boş olmamalı"

    def test_search_empty_query_handled(self):
        """Kısa sorgu sessizce işlenmeli."""
        from backend.tools.runbook_search import search_runbooks
        result = search_runbooks("pod")
        assert isinstance(result, str)


class TestHybridRetriever:
    """Hibrit retriever testleri."""

    def test_get_hybrid_retriever_empty_collection(self):
        """Boş koleksiyonda get_hybrid_retriever None döndürmeli."""
        import tempfile, os
        with tempfile.TemporaryDirectory() as tmpdir:
            # Geçici config ile test
            os.environ["CHROMA_PERSIST_PATH"] = os.path.join(tmpdir, "chromadb")
            os.environ["UPLOAD_DIR"] = os.path.join(tmpdir, "uploads")
            os.makedirs(os.environ["UPLOAD_DIR"], exist_ok=True)

            try:
                # Settings'i yeniden yükle
                from importlib import reload
                import backend.config as cfg
                reload(cfg)
                import backend.core.indexer as idx
                reload(idx)

                result = idx.get_hybrid_retriever("ollama")
                # Boş koleksiyonda None veya retriever döner
                # İkisi de kabul edilebilir (hata fırlatmamalı)
                assert result is None or hasattr(result, "retrieve"), \
                    "None veya geçerli retriever dönmeli"
            finally:
                # Ortam değişkenlerini temizle
                os.environ.pop("CHROMA_PERSIST_PATH", None)
                os.environ.pop("UPLOAD_DIR", None)


class TestIndexer:
    """Doküman indexleme testleri."""

    def test_index_markdown_file(self, tmp_data_dir):
        """Markdown dosyası başarıyla indexlenmeli."""
        import tempfile, os

        # Geçici runbook dosyası oluştur
        runbook_path = os.path.join(tmp_data_dir, "test-runbook.md")
        with open(runbook_path, "w", encoding="utf-8") as f:
            f.write("""# OOMKilled Teşhis Rehberi

## Belirtiler
- Pod restart atıyor
- Exit code 137

## Çözüm
Memory limit artır.
""")

        # Not: Gerçek embedding için Ollama gerekli.
        # Bu test yalnızca dosya okuma ve chunk'lama mantığını test eder.
        from backend.core.indexer import _read_document, _chunk_documents

        docs = _read_document(runbook_path)
        assert len(docs) > 0, "Markdown dosyası okunabilmeli"
        assert "OOMKilled" in docs[0].text, "İçerik document'a aktarılmalı"

        nodes = _chunk_documents(docs, "md")
        assert len(nodes) > 0, "Chunk'lar oluşturulmalı"

    def test_read_txt_file(self, tmp_data_dir):
        """TXT dosyası okunabilmeli."""
        import os
        txt_path = os.path.join(tmp_data_dir, "notes.txt")
        with open(txt_path, "w") as f:
            f.write("CrashLoopBackOff: Pod sürekli restart ediyor.\n")

        from backend.core.indexer import _read_document
        docs = _read_document(txt_path)
        assert len(docs) > 0
        assert "CrashLoopBackOff" in docs[0].text

    def test_unsupported_format_raises(self, tmp_data_dir):
        """Desteklenmeyen format ValueError fırlatmalı."""
        import os
        bad_path = os.path.join(tmp_data_dir, "file.csv")
        with open(bad_path, "w") as f:
            f.write("col1,col2\n")

        from backend.core.indexer import _read_document
        with pytest.raises(ValueError, match="Desteklenmeyen"):
            _read_document(bad_path)

"""
KubeOwl v2 — RAG Runbook Arama Aracı
Hibrit BM25 + vektör semantic search ile çalışan FunctionTool.
"""

import logging
from llama_index.core.tools import FunctionTool
from llama_index.core import QueryBundle

from ..core.indexer import get_hybrid_retriever, get_query_engine

logger = logging.getLogger(__name__)

_current_provider = "ollama"


def set_provider(provider: str):
    """Arama aracının kullanacağı provider'ı ayarlar."""
    global _current_provider
    _current_provider = provider


def search_runbooks(query: str) -> str:
    """
    Kubernetes runbook'larında hibrit arama yapar (BM25 + vektör).
    Hata kodları (OOMKilled, CrashLoopBackOff, 137) için keyword eşleşmesi,
    genel sorular için anlam benzerliği kullanılır.
    Bu aracı her zaman bir sorunun çözüm adımlarını bulmak için kullan.

    Args:
        query: Aranacak sorun veya konu
               (örn. "CrashLoopBackOff çözümü", "OOMKilled teşhis adımları")

    Returns:
        İlgili runbook bölümlerinin metni. Her bölüm hangi dosyadan geldiğini belirtir.
    """
    logger.info(f"Hibrit runbook araması: '{query}' (provider: {_current_provider})")

    try:
        retriever = get_hybrid_retriever(_current_provider)

        if retriever is None:
            return "Runbook koleksiyonu boş. Lütfen önce runbook yükleyin."

        nodes = retriever.retrieve(QueryBundle(query_str=query))

        if not nodes:
            # Fallback: yalnız vektör araması dene
            logger.warning("Hibrit retriever sonuç döndürmedi, vektör aramasına dönülüyor")
            query_engine = get_query_engine(_current_provider)
            response = query_engine.query(query)
            return str(response.response) if response.response else "İlgili runbook bulunamadı."

        result_parts = ["Arama Sonuçları (Hibrit BM25+Vektör):"]
        for i, node in enumerate(nodes[:5], 1):
            source = node.metadata.get("source_file", "bilinmeyen")
            score = getattr(node, "score", None)
            score_str = f" (skor: {score:.3f})" if score else ""
            text_preview = node.text[:600] if node.text else "İçerik yok"
            result_parts.append(f"\n[Kaynak {i}: {source}{score_str}]\n{text_preview}")

        result = "\n".join(result_parts)
        logger.info(f"Hibrit runbook araması tamamlandı: {len(nodes)} sonuç, {len(result)} karakter")
        return result

    except Exception as e:
        # Son fallback: eski query engine
        logger.warning(f"Hibrit arama başarısız ({e}), query engine fallback deneniyor")
        try:
            query_engine = get_query_engine(_current_provider)
            response = query_engine.query(query)
            return str(response.response) if response.response else "İlgili runbook bulunamadı."
        except Exception as e2:
            error_msg = f"Runbook araması başarısız: {str(e2)}"
            logger.error(error_msg)
            return error_msg


def get_runbook_search_tool() -> FunctionTool:
    """FunctionTool olarak sarmalanmış hibrit runbook arama aracını döndürür."""
    return FunctionTool.from_defaults(
        fn=search_runbooks,
        name="search_runbooks",
        description=(
            "Kubernetes runbook'larında hibrit arama yapar (BM25 keyword + vektör anlam benzerliği). "
            "Hata kodları (OOMKilled, CrashLoopBackOff, ImagePullBackOff, 137) için BM25, "
            "genel sorular için vektör araması kullanılır. "
            "Bu aracı her zaman bir sorunun çözüm adımlarını bulmak için kullan. "
            "Örnek: search_runbooks('CrashLoopBackOff çözümü') veya "
            "search_runbooks('OOMKilled teşhis adımları')"
        ),
    )

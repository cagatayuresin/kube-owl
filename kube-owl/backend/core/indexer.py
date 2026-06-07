"""
KubeOwl v2 — Doküman İndeksleme Pipeline
Hibrit arama: BM25 keyword + vektör semantic search.
"""

import logging
import json
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

import chromadb
from llama_index.core import (
    Document,
    StorageContext,
    VectorStoreIndex,
    Settings as LlamaSettings,
)
from llama_index.core.node_parser import (
    MarkdownNodeParser,
    SentenceSplitter,
)
from llama_index.core.schema import BaseNode
from llama_index.vector_stores.chroma import ChromaVectorStore

from ..config import settings
from .providers import get_embed_model

logger = logging.getLogger(__name__)

DOCUMENTS_JSON = Path(settings.upload_dir).resolve() / ".." / "documents.json"

# Indexlenmiş node'ları BM25 için bellekte tut
_indexed_nodes: list[BaseNode] = []


def _get_documents_db_path() -> Path:
    return Path(settings.upload_dir).resolve().parent / "documents.json"


def _load_documents_db() -> dict:
    db_path = _get_documents_db_path()
    if db_path.exists():
        try:
            with open(db_path, "r", encoding="utf-8") as f:
                return json.load(f)
        except (json.JSONDecodeError, IOError):
            logger.warning("documents.json okunamadı, yeni oluşturulacak.")
    return {"documents": []}


def _save_documents_db(db: dict):
    db_path = _get_documents_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open(db_path, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2, default=str)


def _get_chroma_client():
    persist_dir = str(settings.chroma_persist_path)
    Path(persist_dir).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=persist_dir)


def _get_chroma_collection(client=None):
    if client is None:
        client = _get_chroma_client()
    return client.get_or_create_collection("kubeops_runbooks")


def _read_document(file_path: str) -> list[Document]:
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        try:
            from llama_index.readers.file import PDFReader
            reader = PDFReader()
            documents = reader.load_data(file=path)
        except ImportError:
            logger.warning("PDFReader bulunamadı, metin olarak okumaya çalışılıyor.")
            with open(path, "r", encoding="utf-8", errors="ignore") as f:
                text = f.read()
            documents = [Document(text=text, metadata={"source": path.name})]
    elif suffix in (".md", ".txt"):
        with open(path, "r", encoding="utf-8") as f:
            text = f.read()
        documents = [Document(text=text, metadata={"source": path.name})]
    else:
        raise ValueError(f"Desteklenmeyen dosya formatı: {suffix}")

    for doc in documents:
        doc.metadata["source_file"] = path.name
        doc.metadata["file_type"] = suffix.lstrip(".")

    return documents


def _chunk_documents(documents: list[Document], file_type: str) -> list:
    if file_type == "md":
        parser = MarkdownNodeParser()
    else:
        parser = SentenceSplitter(chunk_size=1024, chunk_overlap=200)

    nodes = parser.get_nodes_from_documents(documents)

    for node in nodes:
        node.metadata["indexed_at"] = datetime.now(timezone.utc).isoformat()

    logger.info(f"{len(documents)} doküman → {len(nodes)} chunk'a ayrıldı")
    return nodes


def index_document(file_path: str, provider: str = None) -> dict:
    """
    Dosyayı okur, chunk'lar, embedding yapar, ChromaDB'ye yazar.
    BM25 için node'ları bellekte de saklar.
    """
    global _indexed_nodes

    provider = provider or settings.default_provider
    path = Path(file_path)

    logger.info(f"Doküman indexleniyor: {path.name} (provider: {provider})")

    documents = _read_document(file_path)
    file_type = path.suffix.lower().lstrip(".")
    nodes = _chunk_documents(documents, file_type)

    if not nodes:
        raise ValueError(f"Dosyadan chunk oluşturulamadı: {path.name}")

    doc_id = f"doc_{uuid.uuid4().hex[:12]}"

    for node in nodes:
        node.metadata["doc_id"] = doc_id
        node.metadata["provider"] = provider

    embed_model = get_embed_model(provider)
    LlamaSettings.embed_model = embed_model

    chroma_client = _get_chroma_client()
    chroma_collection = _get_chroma_collection(chroma_client)
    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)
    storage_context = StorageContext.from_defaults(vector_store=vector_store)

    VectorStoreIndex(
        nodes=nodes,
        storage_context=storage_context,
        embed_model=embed_model,
    )

    # BM25 için bellekte sakla
    _indexed_nodes.extend(nodes)

    doc_info = {
        "id": doc_id,
        "filename": path.name,
        "file_path": str(path),
        "file_size": path.stat().st_size,
        "file_type": file_type,
        "chunks": len(nodes),
        "provider": provider,
        "status": "indexed",
        "indexed_at": datetime.now(timezone.utc).isoformat(),
    }

    db = _load_documents_db()
    db["documents"].append(doc_info)
    _save_documents_db(db)

    logger.info(f"Doküman indexlendi: {path.name} → {len(nodes)} chunk")
    return doc_info


def delete_document(doc_id: str) -> bool:
    global _indexed_nodes

    logger.info(f"Doküman siliniyor: {doc_id}")

    db = _load_documents_db()
    doc_info = None
    for doc in db["documents"]:
        if doc["id"] == doc_id:
            doc_info = doc
            break

    if not doc_info:
        logger.warning(f"Doküman bulunamadı: {doc_id}")
        return False

    try:
        chroma_client = _get_chroma_client()
        chroma_collection = _get_chroma_collection(chroma_client)
        results = chroma_collection.get(where={"doc_id": doc_id})
        if results and results["ids"]:
            chroma_collection.delete(ids=results["ids"])
            logger.info(f"ChromaDB'den {len(results['ids'])} chunk silindi")
    except Exception as e:
        logger.error(f"ChromaDB'den silme hatası: {e}")

    # Bellekten de temizle
    _indexed_nodes = [n for n in _indexed_nodes if n.metadata.get("doc_id") != doc_id]

    try:
        file_path = Path(doc_info.get("file_path", ""))
        if file_path.exists():
            file_path.unlink()
    except Exception as e:
        logger.error(f"Dosya silme hatası: {e}")

    db["documents"] = [d for d in db["documents"] if d["id"] != doc_id]
    _save_documents_db(db)

    logger.info(f"Doküman silindi: {doc_id}")
    return True


def get_all_documents() -> list[dict]:
    db = _load_documents_db()
    return db.get("documents", [])


def get_document(doc_id: str) -> Optional[dict]:
    db = _load_documents_db()
    for doc in db.get("documents", []):
        if doc["id"] == doc_id:
            return doc
    return None


def get_query_engine(provider: str = None):
    """Geriye dönük uyumluluk için yalnız vektör arama motoru döndürür."""
    provider = provider or settings.default_provider
    embed_model = get_embed_model(provider)

    chroma_client = _get_chroma_client()
    chroma_collection = _get_chroma_collection(chroma_client)
    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)

    index = VectorStoreIndex.from_vector_store(
        vector_store=vector_store,
        embed_model=embed_model,
    )

    return index.as_query_engine(
        similarity_top_k=5,
        embed_model=embed_model,
    )


def get_hybrid_retriever(provider: str = None):
    """
    BM25 keyword + vektör semantic aramasını birleştiren hibrit retriever döndürür.
    Keyword eşleşmesi (OOMKilled, 137, CrashLoopBackOff gibi hata kodları) için BM25,
    anlam benzerliği için vektör araması kullanılır.
    Koleksiyon boşsa veya BM25 başarısız olursa yalnız vektör aramasına döner.
    """
    provider = provider or settings.default_provider
    embed_model = get_embed_model(provider)

    chroma_client = _get_chroma_client()
    chroma_collection = _get_chroma_collection(chroma_client)

    if chroma_collection.count() == 0:
        logger.warning("ChromaDB koleksiyonu boş, retriever döndürülemiyor")
        return None

    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)
    index = VectorStoreIndex.from_vector_store(
        vector_store=vector_store,
        embed_model=embed_model,
    )
    vector_retriever = index.as_retriever(similarity_top_k=5)

    # BM25 için bellekteki node'ları kullan; yoksa ChromaDB'den yükle
    nodes_for_bm25 = _indexed_nodes if _indexed_nodes else _load_all_nodes_from_chroma(
        chroma_collection
    )

    if not nodes_for_bm25:
        logger.warning("BM25 için node bulunamadı, yalnız vektör retriever kullanılıyor")
        return vector_retriever

    try:
        from llama_index.retrievers.bm25 import BM25Retriever
        from llama_index.core.retrievers import QueryFusionRetriever

        bm25_retriever = BM25Retriever.from_defaults(
            nodes=nodes_for_bm25,
            similarity_top_k=5,
        )

        hybrid_retriever = QueryFusionRetriever(
            retrievers=[vector_retriever, bm25_retriever],
            similarity_top_k=5,
            mode="reciprocal_rerank",
            num_queries=1,
        )
        logger.info(
            f"Hibrit retriever hazır: {len(nodes_for_bm25)} node, BM25+vektör"
        )
        return hybrid_retriever

    except ImportError:
        logger.warning("llama-index-retrievers-bm25 bulunamadı, yalnız vektör kullanılıyor")
        return vector_retriever
    except Exception as e:
        logger.warning(f"Hibrit retriever oluşturulamadı ({e}), yalnız vektör kullanılıyor")
        return vector_retriever


def _load_all_nodes_from_chroma(collection) -> list:
    """ChromaDB koleksiyonundaki tüm node'ları Document olarak yükler (BM25 fallback)."""
    try:
        results = collection.get(include=["documents", "metadatas"])
        nodes = []
        for i, text in enumerate(results.get("documents") or []):
            if text:
                meta = (results.get("metadatas") or [{}])[i] or {}
                doc = Document(text=text, metadata=meta)
                nodes.append(doc)
        return nodes
    except Exception as e:
        logger.error(f"ChromaDB'den node yükleme hatası: {e}")
        return []


def get_collection_count() -> int:
    try:
        chroma_client = _get_chroma_client()
        chroma_collection = _get_chroma_collection(chroma_client)
        return chroma_collection.count()
    except Exception:
        return 0

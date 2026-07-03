"""Document indexing pipeline with hybrid retrieval (BM25 keyword + vector search)."""

import json
import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import chromadb
from llama_index.core import (
    Document,
    StorageContext,
    VectorStoreIndex,
)
from llama_index.core import (
    Settings as LlamaSettings,
)
from llama_index.core.node_parser import (
    MarkdownNodeParser,
    SentenceSplitter,
)
from llama_index.core.schema import BaseNode
from llama_index.vector_stores.chroma import ChromaVectorStore

from ..config import settings
from .providers import get_embed_model, get_embed_model_name

logger = logging.getLogger(__name__)

COLLECTION_NAME = "kubeops_runbooks"

# In-memory node cache used to build the BM25 retriever.
_indexed_nodes: list[BaseNode] = []


def reset_bm25_cache() -> None:
    """Clear the in-memory BM25 node cache (used by tests and re-index flows)."""
    _indexed_nodes.clear()


def _get_documents_db_path() -> Path:
    """Return the path of the JSON catalog that tracks indexed documents."""
    return Path(settings.upload_dir).resolve().parent / "documents.json"


def _load_documents_db() -> dict:
    """Load the document catalog, returning an empty catalog on error."""
    db_path = _get_documents_db_path()
    if db_path.exists():
        try:
            with open(db_path, encoding="utf-8") as f:
                return json.load(f)
        except (OSError, json.JSONDecodeError):
            logger.warning("Could not read documents.json; a new catalog will be created.")
    return {"documents": []}


def _save_documents_db(db: dict) -> None:
    """Persist the document catalog to disk."""
    db_path = _get_documents_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)
    with open(db_path, "w", encoding="utf-8") as f:
        json.dump(db, f, ensure_ascii=False, indent=2, default=str)


def _get_chroma_client() -> chromadb.ClientAPI:
    """Return a persistent ChromaDB client rooted at the configured directory."""
    persist_dir = str(settings.chroma_persist_path)
    Path(persist_dir).mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=persist_dir)


def _get_chroma_collection(client: chromadb.ClientAPI | None = None) -> Any:
    """Return (creating if needed) the runbook collection.

    On creation the collection is stamped with the current embedding model name
    so later queries can detect an embedding-model mismatch.
    """
    if client is None:
        client = _get_chroma_client()
    return client.get_or_create_collection(
        COLLECTION_NAME,
        metadata={"embed_model": get_embed_model_name()},
    )


def _warn_on_embed_model_mismatch(collection: Any, provider: str | None) -> None:
    """Log a warning when the query-time embedding model differs from index-time."""
    indexed_with = (collection.metadata or {}).get("embed_model")
    querying_with = get_embed_model_name(provider)
    if indexed_with and indexed_with != querying_with:
        logger.warning(
            "Embedding model mismatch: collection was indexed with '%s' but is being "
            "queried with '%s'. Retrieval quality will degrade; re-index the documents "
            "or switch back to the original provider.",
            indexed_with,
            querying_with,
        )


def _read_document(file_path: str) -> list[Document]:
    """Read a file from disk into LlamaIndex ``Document`` objects.

    Args:
        file_path: Path to a ``.pdf``, ``.md`` or ``.txt`` file.

    Returns:
        The parsed documents with source metadata attached.

    Raises:
        ValueError: If the file extension is not supported.
    """
    path = Path(file_path)
    suffix = path.suffix.lower()

    if suffix == ".pdf":
        try:
            from llama_index.readers.file import PDFReader

            reader = PDFReader()
            documents = reader.load_data(file=path)
        except ImportError:
            logger.warning("PDFReader not available; attempting to read as plain text.")
            with open(path, encoding="utf-8", errors="ignore") as f:
                text = f.read()
            documents = [Document(text=text, metadata={"source": path.name})]
    elif suffix in (".md", ".txt"):
        with open(path, encoding="utf-8") as f:
            text = f.read()
        documents = [Document(text=text, metadata={"source": path.name})]
    else:
        raise ValueError(f"Unsupported file format: {suffix}")

    for doc in documents:
        doc.metadata["source_file"] = path.name
        doc.metadata["file_type"] = suffix.lstrip(".")

    return documents


def _chunk_documents(documents: list[Document], file_type: str) -> list[BaseNode]:
    """Split documents into nodes: Markdown-aware for ``.md``, sentences otherwise."""
    if file_type == "md":
        parser: MarkdownNodeParser | SentenceSplitter = MarkdownNodeParser()
    else:
        parser = SentenceSplitter(chunk_size=1024, chunk_overlap=200)

    nodes = parser.get_nodes_from_documents(documents)

    for node in nodes:
        node.metadata["indexed_at"] = datetime.now(UTC).isoformat()

    logger.info("%d document(s) split into %d chunk(s)", len(documents), len(nodes))
    return nodes


def index_document(file_path: str, provider: str | None = None) -> dict:
    """Read, chunk, embed and store a document in ChromaDB.

    Nodes are also kept in memory to serve the BM25 keyword retriever.

    Args:
        file_path: Path to the file to index.
        provider: Embedding provider. Defaults to the configured provider.

    Returns:
        The catalog entry created for the document.

    Raises:
        ValueError: If the file cannot be chunked (empty/unsupported content).
    """
    provider = provider or settings.default_provider
    path = Path(file_path)

    logger.info("Indexing document: %s (provider: %s)", path.name, provider)

    documents = _read_document(file_path)
    file_type = path.suffix.lower().lstrip(".")
    nodes = _chunk_documents(documents, file_type)

    if not nodes:
        raise ValueError(f"No chunks could be created from file: {path.name}")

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

    # Keep nodes in memory for BM25.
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
        "indexed_at": datetime.now(UTC).isoformat(),
    }

    db = _load_documents_db()
    db["documents"].append(doc_info)
    _save_documents_db(db)

    logger.info("Document indexed: %s -> %d chunk(s)", path.name, len(nodes))
    return doc_info


def delete_document(doc_id: str) -> bool:
    """Remove a document from ChromaDB, the BM25 cache, disk, and the catalog.

    Args:
        doc_id: The catalog ID of the document.

    Returns:
        ``True`` if the document existed and was removed, ``False`` otherwise.
    """
    global _indexed_nodes

    logger.info("Deleting document: %s", doc_id)

    db = _load_documents_db()
    doc_info = None
    for doc in db["documents"]:
        if doc["id"] == doc_id:
            doc_info = doc
            break

    if not doc_info:
        logger.warning("Document not found: %s", doc_id)
        return False

    try:
        chroma_client = _get_chroma_client()
        chroma_collection = _get_chroma_collection(chroma_client)
        results = chroma_collection.get(where={"doc_id": doc_id})
        if results and results["ids"]:
            chroma_collection.delete(ids=results["ids"])
            logger.info("Deleted %d chunk(s) from ChromaDB", len(results["ids"]))
    except Exception as e:
        logger.error("Error deleting from ChromaDB: %s", e)

    # Drop the document's nodes from the in-memory BM25 cache as well.
    _indexed_nodes = [n for n in _indexed_nodes if n.metadata.get("doc_id") != doc_id]

    try:
        file_path = Path(doc_info.get("file_path", ""))
        if file_path.exists():
            file_path.unlink()
    except Exception as e:
        logger.error("Error deleting file: %s", e)

    db["documents"] = [d for d in db["documents"] if d["id"] != doc_id]
    _save_documents_db(db)

    logger.info("Document deleted: %s", doc_id)
    return True


def get_all_documents() -> list[dict]:
    """Return every entry in the document catalog."""
    db = _load_documents_db()
    return db.get("documents", [])


def get_document(doc_id: str) -> dict | None:
    """Return a single catalog entry by ID, or ``None`` if absent."""
    db = _load_documents_db()
    for doc in db.get("documents", []):
        if doc["id"] == doc_id:
            return doc
    return None


def get_query_engine(provider: str | None = None) -> Any:
    """Return a plain vector-search query engine (fallback path)."""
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


def get_hybrid_retriever(provider: str | None = None) -> Any:
    """Return a hybrid retriever combining BM25 keyword and vector search.

    BM25 catches exact error tokens (``OOMKilled``, ``137``, ``CrashLoopBackOff``)
    while vector search covers semantic similarity; results are fused with
    reciprocal-rank reranking. Falls back to vector-only retrieval when BM25 is
    unavailable, and returns ``None`` when the collection is empty.

    Args:
        provider: Embedding provider. Defaults to the configured provider.

    Returns:
        A retriever instance, or ``None`` when there is nothing to search.
    """
    provider = provider or settings.default_provider
    embed_model = get_embed_model(provider)

    chroma_client = _get_chroma_client()
    chroma_collection = _get_chroma_collection(chroma_client)

    if chroma_collection.count() == 0:
        logger.warning("ChromaDB collection is empty; no retriever available")
        return None

    _warn_on_embed_model_mismatch(chroma_collection, provider)

    vector_store = ChromaVectorStore(chroma_collection=chroma_collection)
    index = VectorStoreIndex.from_vector_store(
        vector_store=vector_store,
        embed_model=embed_model,
    )
    vector_retriever = index.as_retriever(similarity_top_k=5)

    # Use in-memory nodes for BM25; fall back to reloading them from ChromaDB.
    nodes_for_bm25 = (
        _indexed_nodes if _indexed_nodes else _load_all_nodes_from_chroma(chroma_collection)
    )

    if not nodes_for_bm25:
        logger.warning("No nodes available for BM25; using vector retriever only")
        return vector_retriever

    try:
        from llama_index.core.retrievers import QueryFusionRetriever
        from llama_index.core.retrievers.fusion_retriever import FUSION_MODES
        from llama_index.retrievers.bm25 import BM25Retriever

        bm25_retriever = BM25Retriever.from_defaults(
            nodes=nodes_for_bm25,
            similarity_top_k=5,
        )

        hybrid_retriever = QueryFusionRetriever(
            retrievers=[vector_retriever, bm25_retriever],
            similarity_top_k=5,
            mode=FUSION_MODES.RECIPROCAL_RANK,
            num_queries=1,
        )
        logger.info("Hybrid retriever ready: %d node(s), BM25+vector", len(nodes_for_bm25))
        return hybrid_retriever

    except ImportError:
        logger.warning("llama-index-retrievers-bm25 not installed; using vector only")
        return vector_retriever
    except Exception as e:
        logger.warning("Could not build hybrid retriever (%s); using vector only", e)
        return vector_retriever


def _load_all_nodes_from_chroma(collection: Any) -> list[BaseNode]:
    """Load every stored chunk from ChromaDB as ``Document`` objects (BM25 fallback)."""
    try:
        results = collection.get(include=["documents", "metadatas"])
        nodes: list[BaseNode] = []
        for i, text in enumerate(results.get("documents") or []):
            if text:
                meta = (results.get("metadatas") or [{}])[i] or {}
                doc = Document(text=text, metadata=meta)
                nodes.append(doc)
        return nodes
    except Exception as e:
        logger.error("Error loading nodes from ChromaDB: %s", e)
        return []


def get_collection_count() -> int:
    """Return the number of chunks stored in the collection (0 on error)."""
    try:
        chroma_client = _get_chroma_client()
        chroma_collection = _get_chroma_collection(chroma_client)
        return chroma_collection.count()
    except Exception:
        return 0

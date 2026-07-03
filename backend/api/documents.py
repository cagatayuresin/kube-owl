"""Document CRUD endpoints: upload, list, detail, content edit, and delete."""

import asyncio
import logging
from pathlib import Path

from fastapi import APIRouter, File, HTTPException, Query, UploadFile
from pydantic import BaseModel

from ..config import settings
from ..core.indexer import (
    delete_document,
    get_all_documents,
    get_document,
    index_document,
)
from ..utils.file_handler import resolve_within, save_uploaded_file, validate_file

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents"])

EDITABLE_EXTENSIONS = ("txt", "md")


class DocumentContentUpdate(BaseModel):
    """New text content for an editable document."""

    content: str


def _safe_document_path(doc: dict) -> Path:
    """Resolve a catalog entry's file path safely inside the upload directory.

    Raises:
        HTTPException: 400 when the stored filename escapes the upload directory,
            404 when the file does not exist on disk.
    """
    filename = doc.get("filename", "")
    try:
        filepath = resolve_within(Path(settings.upload_path), filename)
    except ValueError as e:
        raise HTTPException(status_code=400, detail="Invalid document path.") from e
    if not filepath.exists():
        raise HTTPException(status_code=404, detail="File not found on disk.")
    return filepath


@router.post("/upload")
async def upload_document(
    file: UploadFile = File(...),
    provider: str | None = Query(default=None, description="Embedding provider"),
) -> dict:
    """Upload a runbook file and index it.

    Supported formats: ``.pdf``, ``.md``, ``.txt``. The configured size limit
    applies. Falls back to the default provider when none is given.
    """
    is_valid, error_msg = validate_file(file)
    if not is_valid:
        raise HTTPException(status_code=400, detail=error_msg)

    provider = provider or settings.default_provider

    try:
        file_path = await save_uploaded_file(file)

        # Embedding + ChromaDB writes are blocking; keep them off the event loop.
        doc_info = await asyncio.to_thread(index_document, file_path, provider)

        logger.info("Document uploaded and indexed: %s", file.filename)
        return doc_info

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except Exception as e:
        logger.error("Document upload error: %s", e)
        raise HTTPException(
            status_code=500, detail=f"Document upload/indexing failed: {e!s}"
        ) from e


@router.get("")
async def list_documents() -> dict:
    """Return every uploaded document."""
    try:
        documents = get_all_documents()
        return {"documents": documents, "total": len(documents)}
    except Exception as e:
        logger.error("Document list error: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e


@router.get("/{doc_id}")
async def get_document_detail(doc_id: str) -> dict:
    """Return a single document's catalog entry."""
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")
    return doc


@router.get("/content/{doc_id}")
async def get_document_content(doc_id: str) -> dict:
    """Return the source text of a document (md/txt only)."""
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")

    filename = doc.get("filename", "")
    ext = filename.split(".")[-1].lower()
    if ext not in EDITABLE_EXTENSIONS:
        raise HTTPException(status_code=400, detail="Only txt and md files can be edited.")

    filepath = _safe_document_path(doc)

    try:
        content = await asyncio.to_thread(filepath.read_text, "utf-8")
        return {"content": content}
    except Exception as e:
        logger.error("Document content read error: %s", e)
        raise HTTPException(status_code=500, detail="Could not read the file.") from e


@router.put("/content/{doc_id}")
async def update_document_content(doc_id: str, payload: DocumentContentUpdate) -> dict:
    """Overwrite a document's text and re-index it."""
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")

    filepath = _safe_document_path(doc)

    try:
        await asyncio.to_thread(filepath.write_text, payload.content, "utf-8")

        # Remove the stale chunks, then re-index the updated file.
        await asyncio.to_thread(delete_document, doc_id)
        doc_info = await asyncio.to_thread(index_document, str(filepath), settings.default_provider)

        logger.info("Document updated and re-indexed: %s", filepath.name)
        return doc_info
    except Exception as e:
        logger.error("Document update error: %s", e)
        raise HTTPException(status_code=500, detail="Could not update or re-index the file.") from e


@router.delete("/{doc_id}")
async def delete_document_endpoint(doc_id: str) -> dict:
    """Delete a document and its indexed chunks."""
    doc = get_document(doc_id)
    if not doc:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")

    try:
        success = await asyncio.to_thread(delete_document, doc_id)
        if success:
            return {"status": "deleted", "id": doc_id, "filename": doc.get("filename")}
        raise HTTPException(status_code=500, detail="Delete operation failed.")
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Document delete error: %s", e)
        raise HTTPException(status_code=500, detail=str(e)) from e

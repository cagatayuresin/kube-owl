"""RAG runbook search tool backed by the hybrid BM25 + vector retriever."""

import logging

from llama_index.core import QueryBundle
from llama_index.core.tools import FunctionTool

from ..core.indexer import get_hybrid_retriever, get_query_engine

logger = logging.getLogger(__name__)

_current_provider = "ollama"


def set_provider(provider: str) -> None:
    """Set the embedding provider the search tool should use."""
    global _current_provider
    _current_provider = provider


def search_runbooks(query: str) -> str:
    """Search the Kubernetes runbooks with hybrid retrieval (BM25 + vector).

    Exact error tokens (``OOMKilled``, ``CrashLoopBackOff``, ``137``) hit via
    keyword match while general questions are answered via semantic similarity.
    Always use this tool to find remediation steps for a problem.

    Args:
        query: The problem or topic to search for (e.g. ``"CrashLoopBackOff fix"``,
            ``"OOMKilled diagnosis steps"``).

    Returns:
        The text of the matching runbook sections, each labelled with its source file.
    """
    logger.info("Hybrid runbook search: '%s' (provider: %s)", query, _current_provider)

    try:
        retriever = get_hybrid_retriever(_current_provider)

        if retriever is None:
            return "The runbook collection is empty. Please upload runbooks first."

        nodes = retriever.retrieve(QueryBundle(query_str=query))

        if not nodes:
            # Fallback: try plain vector search.
            logger.warning("Hybrid retriever returned nothing; falling back to vector search")
            query_engine = get_query_engine(_current_provider)
            response = query_engine.query(query)
            return str(response.response) if response.response else "No matching runbook found."

        result_parts = ["Search results (hybrid BM25+vector):"]
        for i, node in enumerate(nodes[:5], 1):
            source = node.metadata.get("source_file", "unknown")
            score = getattr(node, "score", None)
            score_str = f" (score: {score:.3f})" if score else ""
            text_preview = node.text[:600] if node.text else "No content"
            result_parts.append(f"\n[Source {i}: {source}{score_str}]\n{text_preview}")

        result = "\n".join(result_parts)
        logger.info(
            "Hybrid runbook search finished: %d result(s), %d characters", len(nodes), len(result)
        )
        return result

    except Exception as e:
        # Last-resort fallback: the plain query engine.
        logger.warning("Hybrid search failed (%s); trying the query-engine fallback", e)
        try:
            query_engine = get_query_engine(_current_provider)
            response = query_engine.query(query)
            return str(response.response) if response.response else "No matching runbook found."
        except Exception as e2:
            error_msg = f"Runbook search failed: {e2!s}"
            logger.error(error_msg)
            return error_msg


def get_runbook_search_tool() -> FunctionTool:
    """Return the hybrid runbook search wrapped as a LlamaIndex FunctionTool."""
    return FunctionTool.from_defaults(
        fn=search_runbooks,
        name="search_runbooks",
        description=(
            "Search the Kubernetes runbooks with hybrid retrieval (BM25 keyword + "
            "vector semantic similarity). Error tokens (OOMKilled, CrashLoopBackOff, "
            "ImagePullBackOff, 137) hit via BM25; general questions via vector search. "
            "Always use this tool to find remediation steps for a problem. "
            "Example: search_runbooks('CrashLoopBackOff fix') or "
            "search_runbooks('OOMKilled diagnosis steps')."
        ),
    )

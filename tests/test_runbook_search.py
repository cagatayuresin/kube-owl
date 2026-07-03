"""Tests for the hybrid runbook search tool."""

from unittest import mock

import backend.tools.runbook_search as runbook_search
from backend.tools.runbook_search import get_runbook_search_tool, search_runbooks, set_provider


class FakeNode:
    def __init__(self, text: str, source: str, score: float | None = 0.9):
        self.text = text
        self.metadata = {"source_file": source}
        self.score = score


class TestSearchRunbooks:
    def test_empty_collection_message(self):
        with mock.patch.object(runbook_search, "get_hybrid_retriever", return_value=None):
            result = search_runbooks("CrashLoopBackOff")
        assert "empty" in result

    def test_results_formatted_with_sources(self):
        retriever = mock.MagicMock()
        retriever.retrieve.return_value = [
            FakeNode("Increase the memory limit.", "oomkilled.md"),
            FakeNode("Check kubelet logs.", "node-notready.md", score=None),
        ]
        with mock.patch.object(runbook_search, "get_hybrid_retriever", return_value=retriever):
            result = search_runbooks("OOMKilled fix")

        assert "[Source 1: oomkilled.md" in result
        assert "[Source 2: node-notready.md" in result
        assert "Increase the memory limit." in result

    def test_no_results_falls_back_to_query_engine(self):
        retriever = mock.MagicMock()
        retriever.retrieve.return_value = []
        engine = mock.MagicMock()
        engine.query.return_value = mock.MagicMock(response="fallback answer")
        with (
            mock.patch.object(runbook_search, "get_hybrid_retriever", return_value=retriever),
            mock.patch.object(runbook_search, "get_query_engine", return_value=engine),
        ):
            result = search_runbooks("anything")
        assert result == "fallback answer"

    def test_retriever_error_falls_back_to_query_engine(self):
        engine = mock.MagicMock()
        engine.query.return_value = mock.MagicMock(response="rescued")
        with (
            mock.patch.object(
                runbook_search, "get_hybrid_retriever", side_effect=RuntimeError("boom")
            ),
            mock.patch.object(runbook_search, "get_query_engine", return_value=engine),
        ):
            result = search_runbooks("anything")
        assert result == "rescued"

    def test_total_failure_returns_error_string(self):
        with (
            mock.patch.object(
                runbook_search, "get_hybrid_retriever", side_effect=RuntimeError("a")
            ),
            mock.patch.object(runbook_search, "get_query_engine", side_effect=RuntimeError("b")),
        ):
            result = search_runbooks("anything")
        assert "failed" in result

    def test_set_provider(self):
        set_provider("gemini")
        assert runbook_search._current_provider == "gemini"
        set_provider("ollama")


def test_tool_wrapper_metadata():
    tool = get_runbook_search_tool()
    assert tool.metadata.name == "search_runbooks"

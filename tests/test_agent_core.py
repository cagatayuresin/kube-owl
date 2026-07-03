"""Tests for the supervisor agent module: parsing, caching, and querying."""

from types import SimpleNamespace
from unittest import mock

import pytest

import backend.core.agent as agent_mod
from backend.core.agent import (
    _extract_sources,
    _parse_agent_steps,
    build_query_with_history,
    get_supervisor_agent,
    query_agent,
    reset_agent_cache,
)
from backend.core.memory import memory_manager


class FakeAgentOutput:
    """Mimics the LlamaIndex 0.14 AgentOutput surface used by the parser."""

    def __init__(self, answer: str, tool_calls=None, content: str = ""):
        self._answer = answer
        self.tool_calls = tool_calls or []
        self.response = SimpleNamespace(content=content)

    def __str__(self) -> str:
        return self._answer


def _tool_call(name: str, kwargs=None):
    return SimpleNamespace(tool_name=name, tool_kwargs=kwargs or {})


class TestParseAgentSteps:
    def test_tool_calls_become_actions(self):
        output = FakeAgentOutput(
            "done",
            tool_calls=[_tool_call("search_runbooks", {"query": "oom"})],
        )
        steps = _parse_agent_steps(output)
        actions = [s for s in steps if s["type"] == "action"]
        assert len(actions) == 1
        assert actions[0]["tool"] == "search_runbooks"

    def test_thoughts_extracted_from_content(self):
        output = FakeAgentOutput(
            "done", content="Thought: I should check the runbooks\nAction: search"
        )
        steps = _parse_agent_steps(output)
        thoughts = [s for s in steps if s["type"] == "thought"]
        assert thoughts and "runbooks" in thoughts[0]["content"]

    def test_malformed_response_yields_empty(self):
        assert _parse_agent_steps(object()) == []


class TestExtractSources:
    def test_filenames_found(self):
        output = FakeAgentOutput("According to oomkilled.md you should raise limits")
        assert "oomkilled.md" in _extract_sources(output)

    def test_source_markers_found(self):
        output = FakeAgentOutput("[Source 1: crashloopbackoff.md (score: 0.9)]")
        sources = _extract_sources(output)
        assert any("crashloopbackoff.md" in s for s in sources)

    def test_no_sources(self):
        assert _extract_sources(FakeAgentOutput("plain answer")) == []


class TestBuildQueryWithHistory:
    def test_no_session_returns_query(self):
        assert build_query_with_history("q", None) == "q"

    def test_empty_history_returns_query(self):
        assert build_query_with_history("q", "empty-session") == "q"

    def test_history_prepended(self):
        memory_manager.add_user_message("s1", "earlier question")
        memory_manager.add_assistant_message("s1", "earlier answer")
        combined = build_query_with_history("new question", "s1")
        assert "[Conversation history]" in combined
        assert "earlier question" in combined
        assert combined.endswith("new question")


class TestAgentCache:
    def test_agent_cached_per_key(self):
        with mock.patch.object(
            agent_mod, "create_supervisor_agent", side_effect=lambda *a, **k: object()
        ) as factory:
            a1 = get_supervisor_agent("ollama")
            a2 = get_supervisor_agent("ollama")
            assert a1 is a2
            assert factory.call_count == 1

    def test_different_provider_new_agent(self):
        with mock.patch.object(
            agent_mod, "create_supervisor_agent", side_effect=lambda *a, **k: object()
        ) as factory:
            a1 = get_supervisor_agent("ollama")
            a2 = get_supervisor_agent("ollama-cloud")
            assert a1 is not a2
            assert factory.call_count == 2

    def test_reset_clears_cache(self):
        with mock.patch.object(
            agent_mod, "create_supervisor_agent", side_effect=lambda *a, **k: object()
        ) as factory:
            get_supervisor_agent("ollama")
            reset_agent_cache()
            get_supervisor_agent("ollama")
            assert factory.call_count == 2


class TestCreateSupervisorAgent:
    def test_supervisor_built_with_specialists(self):
        agent = agent_mod.create_supervisor_agent("ollama")
        tool_names = {t.metadata.name for t in agent.tools}
        assert {
            "query_compute_agent",
            "query_network_agent",
            "query_storage_agent",
            "search_runbooks",
            "kubectl_exec",
        } <= tool_names

    def test_specialist_failure_falls_back_to_single_agent(self):
        with mock.patch(
            "backend.core.specialist_agents.get_compute_agent_tool",
            side_effect=RuntimeError("no specialists"),
        ):
            agent = agent_mod.create_supervisor_agent("ollama")
        tool_names = {t.metadata.name for t in agent.tools}
        assert tool_names == {"search_runbooks", "kubectl_exec"}


class TestQueryAgent:
    @pytest.fixture
    def fake_agent(self):
        agent = mock.MagicMock()
        agent.run = mock.AsyncMock(
            return_value=FakeAgentOutput(
                "The pod was OOMKilled per oomkilled.md",
                tool_calls=[_tool_call("query_compute_agent")],
            )
        )
        return agent

    async def test_successful_query(self, fake_agent):
        with mock.patch.object(agent_mod, "get_supervisor_agent", return_value=fake_agent):
            result = await query_agent("why did my pod die?", provider="ollama")

        assert "OOMKilled" in result["answer"]
        assert result["provider"] == "ollama"
        assert result["agent_mode"] == "multi-agent"
        assert "oomkilled.md" in result["sources"]
        assert result["duration_ms"] >= 0

    async def test_single_agent_mode_detected(self, fake_agent):
        fake_agent.run = mock.AsyncMock(return_value=FakeAgentOutput("plain answer"))
        with mock.patch.object(agent_mod, "get_supervisor_agent", return_value=fake_agent):
            result = await query_agent("hello", provider="ollama")
        assert result["agent_mode"] == "single-agent"

    async def test_session_history_recorded(self, fake_agent):
        with mock.patch.object(agent_mod, "get_supervisor_agent", return_value=fake_agent):
            await query_agent("q1", provider="ollama", session_id="conv")
        history = memory_manager.get_history_as_str("conv")
        assert "q1" in history

    async def test_agent_error_propagates(self):
        broken = mock.MagicMock()
        broken.run = mock.AsyncMock(side_effect=RuntimeError("llm down"))
        with (
            mock.patch.object(agent_mod, "get_supervisor_agent", return_value=broken),
            pytest.raises(RuntimeError, match="llm down"),
        ):
            await query_agent("q", provider="ollama")

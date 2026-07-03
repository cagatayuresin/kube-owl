"""Tests for the specialist agents and the shared sync bridge."""

from unittest import mock

import pytest

from backend.core.specialist_agents import (
    get_compute_agent_tool,
    get_network_agent_tool,
    get_storage_agent_tool,
    run_agent_sync,
)


class FakeAsyncAgent:
    def __init__(self, answer: str = "specialist answer", error: Exception | None = None):
        self._answer = answer
        self._error = error

    async def run(self, question: str):
        if self._error:
            raise self._error
        return self._answer


class TestRunAgentSync:
    def test_returns_agent_answer(self):
        assert run_agent_sync(FakeAsyncAgent("diagnosis"), "q") == "diagnosis"

    def test_propagates_agent_error(self):
        with pytest.raises(RuntimeError, match="broken"):
            run_agent_sync(FakeAsyncAgent(error=RuntimeError("broken")), "q")

    def test_works_inside_running_event_loop(self):
        # The bridge must not collide with an already-running loop.
        import asyncio

        async def caller():
            return run_agent_sync(FakeAsyncAgent("nested"), "q")

        assert asyncio.run(caller()) == "nested"


@pytest.mark.parametrize(
    ("factory", "tool_name"),
    [
        (get_compute_agent_tool, "query_compute_agent"),
        (get_network_agent_tool, "query_network_agent"),
        (get_storage_agent_tool, "query_storage_agent"),
    ],
)
class TestSpecialistTools:
    def test_tool_metadata(self, factory, tool_name):
        from llama_index.core.llms.mock import MockLLM

        tool = factory(MockLLM())
        assert tool.metadata.name == tool_name
        assert tool.metadata.description

    def test_tool_answers_via_bridge(self, factory, tool_name):
        from llama_index.core.llms.mock import MockLLM

        tool = factory(MockLLM())
        with mock.patch(f"{factory.__module__}.run_agent_sync", return_value="expert says hi"):
            result = tool.fn("what is wrong?")
        assert result == "expert says hi"

    def test_tool_reports_bridge_errors(self, factory, tool_name):
        from llama_index.core.llms.mock import MockLLM

        tool = factory(MockLLM())
        with mock.patch(
            f"{factory.__module__}.run_agent_sync",
            side_effect=TimeoutError("too slow"),
        ):
            result = tool.fn("what is wrong?")
        assert "could not produce an answer" in result

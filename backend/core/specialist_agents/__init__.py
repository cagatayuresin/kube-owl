"""Specialist agent modules: compute, network, and storage domain experts.

Also hosts the shared sync bridge that lets the async supervisor call the
async specialist agents from synchronous FunctionTool callbacks.
"""

import asyncio
import concurrent.futures

from llama_index.core.agent import ReActAgent

SPECIALIST_TIMEOUT_SECONDS = 120


def run_agent_sync(agent: ReActAgent, question: str) -> str:
    """Run an async agent to completion from a synchronous context.

    The supervisor's FunctionTool callbacks are synchronous, but they execute
    inside the supervisor's running event loop. Spawning a dedicated thread with
    its own ``asyncio.run`` avoids nested-event-loop errors.

    Args:
        agent: The specialist agent to run.
        question: The question to ask the specialist.

    Returns:
        The specialist's final answer as a string.
    """

    async def _query() -> str:
        result = await agent.run(question)
        return str(result)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, _query())
        return future.result(timeout=SPECIALIST_TIMEOUT_SECONDS)


from .compute import create_compute_agent, get_compute_agent_tool  # noqa: E402
from .network import create_network_agent, get_network_agent_tool  # noqa: E402
from .storage import create_storage_agent, get_storage_agent_tool  # noqa: E402

__all__ = [
    "create_compute_agent",
    "create_network_agent",
    "create_storage_agent",
    "get_compute_agent_tool",
    "get_network_agent_tool",
    "get_storage_agent_tool",
    "run_agent_sync",
]

"""Multi-agent system: a supervisor ReActAgent orchestrating three specialists.

The supervisor delegates to compute/network/storage specialist agents (exposed
as FunctionTools) and can also search runbooks and run kubectl directly.
Constructed agents are cached per provider so repeated queries do not rebuild
the whole agent tree.
"""

import logging
import re
import time
from collections.abc import Callable
from typing import Any

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import BaseTool

from ..config import settings
from ..tools.kubectl_tool import get_kubectl_tool
from ..tools.runbook_search import get_runbook_search_tool
from ..tools.runbook_search import set_provider as set_search_provider
from .memory import memory_manager
from .prompts import SYSTEM_PROMPT
from .providers import get_llm, get_provider_info

logger = logging.getLogger(__name__)


SUPERVISOR_SYSTEM_PROMPT = """You are the KubeOwl Supervisor Agent — the lead coordinator \
for Kubernetes operations.

Your mission: analyze the user's problem, decide which domain it belongs to, and
route it to the right specialist agent. Involve multiple specialists when needed.

Your specialist agents:
- query_compute_agent: Pod, Deployment, Node problems (CrashLoopBackOff, OOMKilled, Pending)
- query_network_agent: Service, Ingress, DNS problems (missing endpoints, connection refused)
- query_storage_agent: PV, PVC, StorageClass problems (disk pressure, volume mount errors)
- search_runbooks: General runbook search

How you work:
1. Read and categorize the user's problem
2. Route it to the appropriate specialist agent(s)
3. Combine the specialist answers into a summary for the user
4. Take the conversation history into account (remember earlier questions)

Rules:
- When the domain is unclear, search the runbooks first, then call a specialist
- Summarize what the specialists report and give the user concrete action steps
"""

# Cache of constructed supervisors keyed by provider.
_agent_cache: dict[str, ReActAgent] = {}


def reset_agent_cache() -> None:
    """Drop all cached agents (call after provider/config/SSH-session changes)."""
    _agent_cache.clear()
    logger.info("Agent cache cleared")


def create_supervisor_agent(provider: str | None = None) -> ReActAgent:
    """Build the supervisor agent with its three specialists as tools.

    Falls back to a single-agent setup (runbooks + kubectl only) when the
    specialists cannot be constructed.

    Args:
        provider: LLM provider name. Defaults to the configured provider.

    Returns:
        The configured supervisor ReActAgent.
    """
    provider = provider or settings.default_provider
    logger.info("Building multi-agent system (provider: %s)", provider)

    llm = get_llm(provider)
    set_search_provider(provider)

    try:
        from .specialist_agents import (
            get_compute_agent_tool,
            get_network_agent_tool,
            get_storage_agent_tool,
        )

        specialist_tools = [
            get_compute_agent_tool(llm),
            get_network_agent_tool(llm),
            get_storage_agent_tool(llm),
        ]
        logger.info("3 specialist agent tools ready: compute, network, storage")
    except Exception as e:
        logger.warning("Could not build specialists (%s); using runbook+kubectl only", e)
        specialist_tools = []

    all_tools: list[BaseTool | Callable[..., Any]] = [
        *specialist_tools,
        get_runbook_search_tool(),
        get_kubectl_tool(),
    ]
    system_prompt = SUPERVISOR_SYSTEM_PROMPT if specialist_tools else SYSTEM_PROMPT

    supervisor = ReActAgent(
        tools=all_tools,
        llm=llm,
        verbose=True,
        system_prompt=system_prompt,
    )

    logger.info("Supervisor agent ready — %d tool(s)", len(all_tools))
    return supervisor


def get_supervisor_agent(provider: str | None = None) -> ReActAgent:
    """Return a cached supervisor agent, building it on first use.

    The kubectl tool resolves the active SSH session per call, so the cache
    only needs to key on the provider.
    """
    provider = provider or settings.default_provider
    if provider not in _agent_cache:
        _agent_cache[provider] = create_supervisor_agent(provider)
    return _agent_cache[provider]


def _parse_agent_steps(response: Any) -> list[dict]:
    """Extract thought and action steps from an AgentOutput.

    Args:
        response: The AgentOutput returned by ``ReActAgent.run``.

    Returns:
        A list of step dicts (``{"type": "thought"|"action", ...}``).
    """
    steps: list[dict] = []
    try:
        # LlamaIndex 0.14 AgentOutput exposes a tool_calls list.
        tool_calls = getattr(response, "tool_calls", [])
        for tc in tool_calls:
            tool_name = getattr(tc, "tool_name", "unknown")
            tool_kwargs = str(getattr(tc, "tool_kwargs", {}))
            if tool_name and tool_name != "unknown":
                steps.append(
                    {
                        "type": "action",
                        "tool": tool_name,
                        "input": tool_kwargs,
                        "output": "",
                    }
                )

        # response.response is a ChatMessage — extract Thought lines from it.
        chat_msg = getattr(response, "response", None)
        content = getattr(chat_msg, "content", "") or ""
        thoughts = re.findall(r"Thought:\s*(.*?)(?=Action:|Observation:|$)", content, re.DOTALL)
        for t in thoughts:
            t = t.strip()
            if t:
                steps.insert(0, {"type": "thought", "content": t})

    except Exception as e:
        logger.warning("Step parsing error: %s", e)

    return steps


def _extract_sources(response: Any) -> list[str]:
    """Extract source file names referenced anywhere in the agent output."""
    sources: set[str] = set()
    try:
        combined = str(response)
        matches = re.findall(r"([a-zA-Z0-9_-]+\.(?:md|pdf|txt))", combined)
        sources.update(matches)
        matches = re.findall(r"\[Source \d+: ([^\]]+)\]", combined)
        sources.update(matches)
    except Exception as e:
        logger.warning("Source extraction error: %s", e)
    return list(sources)


def build_query_with_history(query: str, session_id: str | None) -> str:
    """Prepend the session's conversation history to the query, if any."""
    if not session_id:
        return query
    history_str = memory_manager.get_history_as_str(session_id)
    if not history_str:
        return query
    logger.info("Session %s: %d characters of history", session_id, len(history_str))
    return f"[Conversation history]\n{history_str}\n\n[New question]\n{query}"


async def query_agent(
    query: str,
    provider: str | None = None,
    session_id: str | None = None,
) -> dict:
    """Ask the multi-agent system a question, honoring conversation history.

    Args:
        query: The user's question.
        provider: LLM provider name. Defaults to the configured provider.
        session_id: Session ID for multi-turn conversations (optional).

    Returns:
        A dict with ``answer``, ``steps``, ``sources``, ``provider``, ``model``,
        ``duration_ms``, ``session_id`` and ``agent_mode`` keys.
    """
    provider = provider or settings.default_provider
    provider_info = get_provider_info(provider)

    logger.info(
        "Multi-agent query: '%s' (provider: %s, session: %s)", query[:80], provider, session_id
    )

    start_time = time.time()
    full_query = build_query_with_history(query, session_id)

    try:
        agent = get_supervisor_agent(provider)
        response = await agent.run(full_query)

        duration_ms = int((time.time() - start_time) * 1000)

        answer = str(response) if response else "The agent could not produce an answer."
        steps = _parse_agent_steps(response)
        sources = _extract_sources(response)

        if session_id:
            memory_manager.add_user_message(session_id, query)
            memory_manager.add_assistant_message(session_id, answer)

        used_tools = {s.get("tool", "") for s in steps if s.get("type") == "action"}
        agent_mode = (
            "multi-agent"
            if any(
                t in used_tools
                for t in ["query_compute_agent", "query_network_agent", "query_storage_agent"]
            )
            else "single-agent"
        )

        result = {
            "answer": answer,
            "steps": steps,
            "sources": sources,
            "provider": provider,
            "model": provider_info.get("llm_model", "unknown"),
            "duration_ms": duration_ms,
            "session_id": session_id,
            "agent_mode": agent_mode,
        }

        logger.info(
            "Query finished — %dms, %d step(s), mode: %s", duration_ms, len(steps), agent_mode
        )
        return result

    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)
        logger.error("Agent query error: %s", e)
        raise

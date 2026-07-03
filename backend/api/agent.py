"""Agent query endpoints: synchronous query, SSE streaming, and session management."""

import json
import logging
from collections.abc import AsyncGenerator
from typing import Any

from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ..config import settings
from ..core.agent import (
    _extract_sources,
    build_query_with_history,
    get_supervisor_agent,
    query_agent,
)
from ..core.memory import memory_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent", tags=["Agent"])


class QueryRequest(BaseModel):
    """A question for the agent."""

    query: str = Field(..., description="The question to ask the agent", min_length=1)
    provider: str | None = Field(
        default=None,
        description=(
            "LLM provider: 'ollama', 'ollama-cloud', 'gemini', 'claude', 'openai'. "
            "Falls back to the configured default when omitted."
        ),
    )
    session_id: str | None = Field(
        default=None,
        description="Session ID for multi-turn conversations. Omit for a one-shot query.",
    )


class QueryResponse(BaseModel):
    """The agent's structured answer."""

    answer: str
    steps: list[dict] = []
    sources: list[str] = []
    provider: str
    model: str
    duration_ms: int
    session_id: str | None = None
    agent_mode: str = "single-agent"


@router.post("/query", response_model=QueryResponse)
async def agent_query(request: QueryRequest) -> QueryResponse:
    """Ask the agent a question and return a structured answer.

    When ``session_id`` is provided, the conversation becomes multi-turn and
    earlier exchanges are passed to the agent as context.
    """
    provider = request.provider or settings.default_provider

    logger.info(
        "Agent query: '%s' (provider: %s, session: %s)",
        request.query[:80],
        provider,
        request.session_id,
    )

    try:
        result = await query_agent(request.query, provider, request.session_id)
        return QueryResponse(**result)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e)) from e
    except ConnectionError as e:
        raise HTTPException(
            status_code=503, detail=f"Could not reach the LLM service ({provider}): {e!s}"
        ) from e
    except TimeoutError as e:
        raise HTTPException(status_code=504, detail="The agent timed out. Please retry.") from e
    except Exception as e:
        logger.error("Agent query error: %s", e, exc_info=True)
        raise HTTPException(status_code=500, detail=f"Agent query failed: {e!s}") from e


def _sse_event(data: dict) -> str:
    """Serialize a dict as a Server-Sent-Events data frame."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


async def _stream_agent_events(
    query: str, provider: str, session_id: str | None
) -> AsyncGenerator[str, None]:
    """Yield SSE frames while the agent works.

    Streams live workflow events (tool calls and their results) as they happen,
    then emits the final answer. Falls back to a run-then-replay strategy when
    the workflow event stream is unavailable.
    """
    try:
        yield _sse_event({"type": "start", "message": "Starting the agent..."})

        full_query = build_query_with_history(query, session_id)
        agent = get_supervisor_agent(provider)

        answer = ""
        step_count = 0

        try:
            from llama_index.core.agent.workflow import ToolCall, ToolCallResult

            handler = agent.run(full_query)

            async for event in handler.stream_events():
                if isinstance(event, ToolCall):
                    step_count += 1
                    yield _sse_event(
                        {
                            "type": "action",
                            "step": step_count,
                            "tool": getattr(event, "tool_name", ""),
                            "input": str(getattr(event, "tool_kwargs", {})),
                        }
                    )
                elif isinstance(event, ToolCallResult):
                    output = str(getattr(event, "tool_output", ""))
                    yield _sse_event(
                        {
                            "type": "observation",
                            "step": step_count,
                            "content": output[:300],
                        }
                    )

            response = await handler
            answer = str(response) if response else "The agent could not produce an answer."

        except (ImportError, AttributeError, TypeError) as stream_err:
            # Fallback: run to completion, then emit the reconstructed steps.
            logger.warning("Event streaming unavailable (%s); falling back to replay", stream_err)
            response = await agent.run(full_query)
            answer = str(response) if response else "The agent could not produce an answer."
            for source in _extract_sources(response):
                yield _sse_event({"type": "observation", "step": 0, "content": source})

        yield _sse_event({"type": "answer", "content": answer})

        # Persist the exchange in the conversation history.
        if session_id and answer:
            memory_manager.add_user_message(session_id, query)
            memory_manager.add_assistant_message(session_id, answer)

        yield _sse_event({"type": "done", "session_id": session_id})

    except Exception as e:
        logger.error("SSE streaming error: %s", e)
        yield _sse_event({"type": "error", "message": str(e)})


@router.post("/query/stream")
async def stream_agent_query(request: QueryRequest) -> StreamingResponse:
    """Stream the agent's progress over Server-Sent Events.

    Tool calls and observations are emitted as separate events, followed by the
    final answer.

    JavaScript usage::

        const ev = new EventSource(url);
        ev.onmessage = (e) => { const data = JSON.parse(e.data); ... };
    """
    provider = request.provider or settings.default_provider

    return StreamingResponse(
        _stream_agent_events(request.query, provider, request.session_id),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


@router.get("/sessions")
async def list_sessions() -> dict[str, Any]:
    """List the active conversation sessions."""
    sessions = memory_manager.list_sessions()
    return {
        "sessions": [memory_manager.get_session_info(sid) for sid in sessions],
        "total": memory_manager.session_count(),
    }


@router.delete("/sessions/{session_id}")
async def clear_session(session_id: str) -> dict[str, str]:
    """Clear a session's conversation history."""
    memory_manager.clear(session_id)
    return {"status": "cleared", "session_id": session_id}

"""
KubeOwl v2 — Ajan Sorgulama API Endpoint'leri
Senkron sorgu, SSE streaming ve session yönetimi.
"""

import json
import logging
from typing import Optional, AsyncGenerator

from pydantic import BaseModel, Field
from fastapi import APIRouter, HTTPException
from fastapi.responses import StreamingResponse

from ..config import settings
from ..core.agent import query_agent, create_supervisor_agent
from ..core.memory import memory_manager

logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api/agent", tags=["Ajan"])


class QueryRequest(BaseModel):
    """Ajan sorgu isteği."""
    query: str = Field(..., description="Ajana sorulacak soru", min_length=1)
    provider: Optional[str] = Field(
        default=None,
        description="LLM provider: 'ollama', 'ollama-cloud', 'gemini'. Boş bırakılırsa varsayılan kullanılır."
    )
    ollama_model: Optional[str] = Field(
        default=None,
        description="Ollama model adı. Belirtilirse .env'deki varsayılan modeli ezer (promptfoo eval için)."
    )
    session_id: Optional[str] = Field(
        default=None,
        description="Çok turlu konuşma için session kimliği. Boş bırakılırsa tek turlu sorgu."
    )


class QueryResponse(BaseModel):
    """Ajan sorgu yanıtı."""
    answer: str
    steps: list[dict] = []
    sources: list[str] = []
    provider: str
    model: str
    duration_ms: int
    session_id: Optional[str] = None
    agent_mode: str = "single-agent"


@router.post("/query", response_model=QueryResponse)
async def agent_query(request: QueryRequest):
    """
    Ajana soru sorar ve yapılandırılmış yanıt döndürür.

    session_id belirtilirse çok turlu konuşma aktif olur;
    önceki sorular bağlam olarak ajana aktarılır.
    """
    provider = request.provider or settings.default_provider

    logger.info(
        f"Ajan sorgusu: '{request.query[:80]}' "
        f"(provider: {provider}, session: {request.session_id})"
    )

    try:
        result = await query_agent(request.query, provider, request.session_id, request.ollama_model)
        return QueryResponse(**result)

    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except ConnectionError as e:
        raise HTTPException(
            status_code=503,
            detail=f"LLM servisine bağlanılamadı ({provider}): {str(e)}"
        )
    except TimeoutError:
        raise HTTPException(
            status_code=504,
            detail="Ajan zaman aşımına uğradı. Lütfen tekrar deneyin."
        )
    except Exception as e:
        logger.error(f"Ajan sorgu hatası: {e}", exc_info=True)
        raise HTTPException(
            status_code=500,
            detail=f"Ajan sorgusu sırasında hata oluştu: {str(e)}"
        )


async def _stream_agent_events(
    query: str, provider: str, session_id: Optional[str]
) -> AsyncGenerator[str, None]:
    """
    Ajan çalışırken SSE event'leri üretir.
    Önce sorgu çalıştırır, adımları gerçek zamanlı iletir.
    """
    import asyncio

    try:
        # Başlangıç event'i
        yield _sse_event({"type": "start", "message": "Ajan başlatılıyor..."})

        # history_str
        history_str = ""
        if session_id:
            history_str = memory_manager.get_history_as_str(session_id)

        full_query = query
        if history_str:
            full_query = f"[Konuşma Geçmişi]\n{history_str}\n\n[Yeni Soru]\n{query}"

        agent = create_supervisor_agent(provider)

        # LlamaIndex ReActAgent async streaming — adım adım event gönder
        # astream_query ile her token/step'de yield ediyoruz
        collected_response = ""
        step_count = 0

        async for event in await _run_agent_streaming(agent, full_query):
            event_type = event.get("type", "chunk")

            if event_type == "thought":
                step_count += 1
                yield _sse_event({
                    "type": "thought",
                    "step": step_count,
                    "content": event.get("content", ""),
                })

            elif event_type == "action":
                yield _sse_event({
                    "type": "action",
                    "step": step_count,
                    "tool": event.get("tool", ""),
                    "input": event.get("input", ""),
                })

            elif event_type == "observation":
                yield _sse_event({
                    "type": "observation",
                    "step": step_count,
                    "content": event.get("content", "")[:300],
                })

            elif event_type == "answer":
                collected_response = event.get("content", "")
                yield _sse_event({
                    "type": "answer",
                    "content": collected_response,
                })

            elif event_type == "error":
                yield _sse_event({"type": "error", "message": event.get("message", "")})
                return

        # Konuşma geçmişini güncelle
        if session_id and collected_response:
            memory_manager.add_user_message(session_id, query)
            memory_manager.add_assistant_message(session_id, collected_response)

        yield _sse_event({"type": "done", "session_id": session_id})

    except Exception as e:
        logger.error(f"SSE streaming hatası: {e}")
        yield _sse_event({"type": "error", "message": str(e)})


async def _run_agent_streaming(agent, full_query: str):
    """
    ReActAgent'ı çalıştırır (LlamaIndex 0.14 API) ve adım adım event listesi döndürür.
    """
    import re

    events = []

    response = await agent.run(full_query)

    # AgentOutput.tool_calls → action eventleri
    tool_calls = getattr(response, "tool_calls", [])
    for tc in tool_calls:
        tool_name = getattr(tc, "tool_name", "")
        tool_kwargs = str(getattr(tc, "tool_kwargs", {}))
        if tool_name:
            events.append({"type": "action", "tool": tool_name, "input": tool_kwargs})

    # ChatMessage içeriğinden Thought satırlarını çıkar
    chat_msg = getattr(response, "response", None)
    content = getattr(chat_msg, "content", "") or ""
    thoughts = re.findall(r"Thought:\s*(.*?)(?=Action:|Observation:|$)", content, re.DOTALL)
    for t in thoughts:
        t = t.strip()
        if t:
            events.insert(0, {"type": "thought", "content": t})

    answer = str(response) if response else "Yanıt üretilemedi."
    events.append({"type": "answer", "content": answer})

    async def _gen():
        for e in events:
            yield e

    return _gen()


def _sse_event(data: dict) -> str:
    """SSE event formatında string döndürür."""
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


@router.post("/query/stream")
async def stream_agent_query(request: QueryRequest):
    """
    SSE (Server-Sent Events) ile gerçek zamanlı ajan yanıtı.
    Her düşünce, aksiyon ve gözlem adımı ayrı event olarak iletilir.

    Kullanım (JavaScript):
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
async def list_sessions():
    """Aktif konuşma session'larını listeler."""
    sessions = memory_manager.list_sessions()
    return {
        "sessions": [
            memory_manager.get_session_info(sid) for sid in sessions
        ],
        "total": memory_manager.session_count(),
    }


@router.delete("/sessions/{session_id}")
async def clear_session(session_id: str):
    """Bir session'ın konuşma geçmişini temizler."""
    memory_manager.clear(session_id)
    return {"status": "cleared", "session_id": session_id}

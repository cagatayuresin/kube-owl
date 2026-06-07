"""
KubeOwl v2 — Çok Ajanlı Sistem
Süpervizör ReActAgent, 3 uzman ajan (compute/network/storage) ve konuşma hafızası.
"""

import logging
import re
import time

from llama_index.core.agent import ReActAgent

from ..config import settings
from .providers import get_llm, get_provider_info
from .prompts import SYSTEM_PROMPT
from .memory import memory_manager
from ..tools.runbook_search import get_runbook_search_tool, set_provider as set_search_provider
from ..tools.kubectl_tool import get_kubectl_tool
from ..tools.kubectl_mock import get_kubectl_mock_tool

logger = logging.getLogger(__name__)


SUPERVISOR_SYSTEM_PROMPT = """Sen KubeOwl Süpervizör Ajanısın — Kubernetes operasyonları için baş koordinatör.

Görevin: Kullanıcının sorununu analiz et, hangi uzmanlık alanına girdiğini belirle ve
uygun uzman ajanı yönlendir. Gerektiğinde birden fazla uzmanla çalış.

Uzman ajanların:
- query_compute_agent: Pod, Deployment, Node sorunları (CrashLoopBackOff, OOMKilled, Pending)
- query_network_agent: Service, Ingress, DNS sorunları (endpoint yok, bağlantı reddedildi)
- query_storage_agent: PV, PVC, StorageClass sorunları (disk baskısı, volume mount hatası)
- search_runbooks: Genel runbook araması

Çalışma şekin:
1. Kullanıcının sorununu oku ve kategorize et
2. Uygun uzman ajana(lara) yönlendir
3. Uzman yanıtlarını birleştir ve kullanıcıya özet sun
4. Konuşma geçmişini dikkate al (önceki soruları hatırla)

Kurallar:
- Belirsiz durumlarda önce genel runbook araması yap, sonra uzman çağır
- Türkçe yanıt ver
- Uzman ajanların verdiği bilgileri özetle ve kullanıcıya aksiyon adımları sun
"""


def _get_kubectl_tool():
    """Config'e veya SSH session'a göre gerçek veya mock kubectl tool'unu seçer."""
    from ..api.system import get_active_session_details
    if settings.has_kubeconfig or get_active_session_details() is not None:
        logger.info("Gerçek kubectl tool kullanılıyor")
        return get_kubectl_tool()
    else:
        logger.info("Mock kubectl tool kullanılıyor")
        return get_kubectl_mock_tool()


def create_supervisor_agent(provider: str = None, ollama_model: str = None) -> ReActAgent:
    """
    Süpervizör + 3 uzman ajanlı çok ajanlı sistem oluşturur.
    Süpervizör, uzman ajanları tool olarak çağırır.
    """
    provider = provider or settings.default_provider
    logger.info(f"Çok ajanlı sistem oluşturuluyor (provider: {provider}, model: {ollama_model or 'default'})")

    llm = get_llm(provider, ollama_model=ollama_model)
    set_search_provider(provider)

    try:
        from .specialist_agents import (
            get_compute_agent_tool,
            get_network_agent_tool,
            get_storage_agent_tool,
        )
        compute_tool = get_compute_agent_tool(llm)
        network_tool = get_network_agent_tool(llm)
        storage_tool = get_storage_agent_tool(llm)
        specialist_tools = [compute_tool, network_tool, storage_tool]
        logger.info("3 uzman ajan tool hazır: compute, network, storage")
    except Exception as e:
        logger.warning(f"Uzman ajanlar oluşturulamadı ({e}), yalnız runbook+kubectl kullanılıyor")
        specialist_tools = []

    runbook_tool = get_runbook_search_tool()
    kubectl_tool = _get_kubectl_tool()
    all_tools = specialist_tools + [runbook_tool, kubectl_tool]

    system_prompt = SUPERVISOR_SYSTEM_PROMPT if specialist_tools else SYSTEM_PROMPT

    supervisor = ReActAgent(
        tools=all_tools,
        llm=llm,
        verbose=True,
        system_prompt=system_prompt,
    )

    logger.info(f"Süpervizör ajanı hazır — {len(all_tools)} tool")
    return supervisor


def create_agent(provider: str = None) -> ReActAgent:
    """Geriye dönük uyumluluk için — süpervizör ajanı döndürür."""
    return create_supervisor_agent(provider)


def _parse_agent_steps(response) -> list:
    """AgentOutput'dan düşünce ve aksiyon adımlarını parse eder."""
    steps = []
    try:
        # 0.14 AgentOutput: tool_calls listesi
        tool_calls = getattr(response, "tool_calls", [])
        for tc in tool_calls:
            tool_name = getattr(tc, "tool_name", "unknown")
            tool_kwargs = str(getattr(tc, "tool_kwargs", {}))
            if tool_name and tool_name != "unknown":
                steps.append({
                    "type": "action",
                    "tool": tool_name,
                    "input": tool_kwargs,
                    "output": "",
                })

        # response.response ChatMessage — içeriğinden Thought satırlarını çıkar
        chat_msg = getattr(response, "response", None)
        content = getattr(chat_msg, "content", "") or ""
        thoughts = re.findall(r"Thought:\s*(.*?)(?=Action:|Observation:|$)", content, re.DOTALL)
        for t in thoughts:
            t = t.strip()
            if t:
                steps.insert(0, {"type": "thought", "content": t})

    except Exception as e:
        logger.warning(f"Adım parse hatası: {e}")

    return steps


def _extract_sources(response) -> list:
    """AgentOutput içinden kaynak dosya isimlerini çıkarır."""
    sources = set()
    try:
        combined = str(response)
        matches = re.findall(r"([a-zA-Z0-9_-]+\.(?:md|pdf|txt))", combined)
        sources.update(matches)
        matches = re.findall(r"\[Kaynak \d+: ([^\]]+)\]", combined)
        sources.update(matches)
    except Exception as e:
        logger.warning(f"Kaynak çıkarma hatası: {e}")
    return list(sources)


async def query_agent(query: str, provider: str = None, session_id: str = None, ollama_model: str = None) -> dict:
    """
    Çok ajanlı sisteme soru sorar, konuşma geçmişini dikkate alır.

    Args:
        query: Kullanıcının sorusu
        provider: LLM provider ('ollama' veya 'gemini')
        session_id: Çok turlu konuşma için session kimliği

    Returns:
        dict: {
            "answer": str,
            "steps": list[dict],
            "sources": list[str],
            "provider": str,
            "model": str,
            "duration_ms": int,
            "session_id": str | None,
            "agent_mode": "multi-agent" | "single-agent"
        }
    """
    provider = provider or settings.default_provider
    provider_info = get_provider_info(provider)

    logger.info(
        f"Çok ajanlı sorgu: '{query[:80]}' (provider: {provider}, session: {session_id})"
    )

    start_time = time.time()

    history_str = ""
    if session_id:
        history_str = memory_manager.get_history_as_str(session_id)
        if history_str:
            logger.info(f"Session {session_id}: {len(history_str)} karakter geçmiş")

    full_query = query
    if history_str:
        full_query = (
            f"[Konuşma Geçmişi]\n{history_str}\n\n"
            f"[Yeni Soru]\n{query}"
        )

    try:
        agent = create_supervisor_agent(provider, ollama_model=ollama_model)
        response = await agent.run(full_query)

        duration_ms = int((time.time() - start_time) * 1000)

        answer = str(response) if response else "Ajan bir yanıt üretemedi."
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
            f"Sorgu tamamlandı — {duration_ms}ms, {len(steps)} adım, mod: {agent_mode}"
        )
        return result

    except Exception as e:
        duration_ms = int((time.time() - start_time) * 1000)
        logger.error(f"Ajan sorgu hatası: {e}")
        raise

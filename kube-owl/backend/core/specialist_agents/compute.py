"""
KubeOwl v2 — Compute Uzman Ajanı
Pod, Deployment, DaemonSet, StatefulSet ve Node sorunları için uzman.
"""

import asyncio
import concurrent.futures
import logging

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool

logger = logging.getLogger(__name__)


def _run_agent_sync(agent: ReActAgent, question: str) -> str:
    """Async agent'ı ayrı bir thread'de çalıştırır (event loop çakışmasını önler)."""
    async def _query():
        result = await agent.run(question)
        return str(result)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, _query())
        return future.result(timeout=120)

COMPUTE_SYSTEM_PROMPT = """Sen KubeOwl Compute Uzmanısın.

Uzmanlık alanın: Pod'lar, Deployment'lar, DaemonSet'ler, StatefulSet'ler ve Node'lar.

Teşhis ettiğin sorunlar:
- CrashLoopBackOff (exit code 137/1/127/126)
- OOMKilled (bellek tükenmesi)
- ImagePullBackOff (imaj çekme hatası)
- Pending pod'lar (kaynak yetersizliği, scheduling hatası)
- Node NotReady (PLEG, kubelet hatası)
- Yüksek CPU/bellek kullanımı

Çalışma şekin:
1. Önce runbook'larda ilgili bilgiyi ara
2. kubectl ile pod/node durumunu kontrol et (get, describe, logs, top)
3. Runbook bilgisi ve cluster verilerini birleştirerek teşhis koy
4. Somut çözüm adımları öner

Kurallar:
- SADECE read-only kubectl komutları (get, describe, logs, top)
- Türkçe yanıt ver
- Kısa ve öz ol, bulguları ve önerilen adımları listele
"""


def create_compute_agent(llm) -> ReActAgent:
    """Compute domain için uzman ReAct ajanı oluşturur."""
    from ...tools.runbook_search import get_runbook_search_tool
    from ...tools.kubectl_tool import get_kubectl_tool
    from ...tools.kubectl_mock import get_kubectl_mock_tool
    from ...config import settings
    from ...api.system import get_active_session_details

    runbook_tool = get_runbook_search_tool()

    if settings.has_kubeconfig or get_active_session_details() is not None:
        kubectl_tool = get_kubectl_tool()
    else:
        kubectl_tool = get_kubectl_mock_tool()

    agent = ReActAgent(
        tools=[runbook_tool, kubectl_tool],
        llm=llm,
        verbose=True,
        system_prompt=COMPUTE_SYSTEM_PROMPT,
    )
    logger.info("Compute uzman ajanı oluşturuldu")
    return agent


def get_compute_agent_tool(llm) -> FunctionTool:
    """Compute ajanını süpervizöre sunmak için FunctionTool döndürür."""
    agent = create_compute_agent(llm)

    def query_compute_agent(question: str) -> str:
        """
        Compute (Pod/Deployment/Node) sorunları için uzman ajana sor.
        CrashLoopBackOff, OOMKilled, ImagePullBackOff, Pending pod,
        Node NotReady gibi compute kaynaklarına ait sorunlarda kullan.

        Args:
            question: Compute sorunuyla ilgili soru

        Returns:
            Uzman ajanın teşhis ve çözüm önerisi
        """
        try:
            return _run_agent_sync(agent, question)
        except Exception as e:
            logger.error(f"Compute ajanı hatası: {e}")
            return f"Compute ajanı yanıt üretemedi: {str(e)}"

    return FunctionTool.from_defaults(
        fn=query_compute_agent,
        name="query_compute_agent",
        description=(
            "Compute kaynaklarına ait Kubernetes sorunları için uzman ajan. "
            "Pod, Deployment, DaemonSet, StatefulSet ve Node sorunlarında kullan. "
            "CrashLoopBackOff, OOMKilled, ImagePullBackOff, Pending pod, "
            "Node NotReady gibi durumlar bu ajanın uzmanlık alanıdır."
        ),
    )

"""
KubeOwl v2 — Network Uzman Ajanı
Service, Ingress, DNS ve NetworkPolicy sorunları için uzman.
"""

import asyncio
import concurrent.futures
import logging

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool

logger = logging.getLogger(__name__)


def _run_agent_sync(agent: ReActAgent, question: str) -> str:
    async def _query():
        result = await agent.run(question)
        return str(result)

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as executor:
        future = executor.submit(asyncio.run, _query())
        return future.result(timeout=120)

NETWORK_SYSTEM_PROMPT = """Sen KubeOwl Network Uzmanısın.

Uzmanlık alanın: Service'ler, Ingress'ler, DNS çözümleme ve NetworkPolicy'ler.

Teşhis ettiğin sorunlar:
- Service endpoint bulunamıyor (Endpoints: <none>)
- DNS çözümleme hatası (nslookup başarısız)
- Ingress yönlendirme sorunu (404/502/503)
- NetworkPolicy engellemesi (bağlantı reddediliyor)
- LoadBalancer pending durumu
- ClusterIP erişim sorunu

Çalışma şekin:
1. Önce runbook'larda ilgili ağ sorununu ara
2. kubectl ile service/endpoints/ingress durumunu kontrol et
3. DNS ve bağlantı sorunlarını adım adım teşhis et
4. Çözüm öner

Kubectl komutları örnekleri:
- kubectl get svc -A
- kubectl get endpoints <svc-name>
- kubectl describe ingress <name>
- kubectl get networkpolicies -A

Kurallar:
- SADECE read-only kubectl komutları
- Türkçe yanıt ver
- Ağ sorunlarını katman katman (DNS→Service→Endpoint→Pod) teşhis et
"""


def create_network_agent(llm) -> ReActAgent:
    """Network domain için uzman ReAct ajanı oluşturur."""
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
        system_prompt=NETWORK_SYSTEM_PROMPT,
    )
    logger.info("Network uzman ajanı oluşturuldu")
    return agent


def get_network_agent_tool(llm) -> FunctionTool:
    """Network ajanını süpervizöre sunmak için FunctionTool döndürür."""
    agent = create_network_agent(llm)

    def query_network_agent(question: str) -> str:
        """
        Network (Service/Ingress/DNS) sorunları için uzman ajana sor.
        Service endpoint hatası, DNS çözümleme sorunu, Ingress yönlendirme,
        NetworkPolicy engellemesi gibi ağ sorunlarında kullan.

        Args:
            question: Network sorunuyla ilgili soru

        Returns:
            Uzman ajanın teşhis ve çözüm önerisi
        """
        try:
            return _run_agent_sync(agent, question)
        except Exception as e:
            logger.error(f"Network ajanı hatası: {e}")
            return f"Network ajanı yanıt üretemedi: {str(e)}"

    return FunctionTool.from_defaults(
        fn=query_network_agent,
        name="query_network_agent",
        description=(
            "Ağ kaynaklarına ait Kubernetes sorunları için uzman ajan. "
            "Service, Ingress, DNS ve NetworkPolicy sorunlarında kullan. "
            "Service endpoint bulunamıyor, DNS çözümleme hatası, "
            "Ingress 502/503, bağlantı reddedildi gibi durumlar bu ajanın alanıdır."
        ),
    )

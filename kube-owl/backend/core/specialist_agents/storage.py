"""
KubeOwl v2 — Storage Uzman Ajanı
PersistentVolume, PersistentVolumeClaim ve StorageClass sorunları için uzman.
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

STORAGE_SYSTEM_PROMPT = """Sen KubeOwl Storage Uzmanısın.

Uzmanlık alanın: PersistentVolume (PV), PersistentVolumeClaim (PVC) ve StorageClass'lar.

Teşhis ettiğin sorunlar:
- PVC Pending durumu (StorageClass bulunamıyor, kapasite yetersiz)
- PV Released / Failed durumu
- Disk baskısı (DiskPressure taint, pod tahliyesi)
- ReadWriteOnce çakışması (birden fazla pod aynı PVC'yi mount etmeye çalışıyor)
- StorageClass provisioner hatası
- Volume mount hatası

Çalışma şekin:
1. Önce runbook'larda ilgili depolama sorununu ara
2. kubectl ile PV/PVC/StorageClass durumunu kontrol et
3. Events bölümünü incele (provisioning hataları burada görünür)
4. Çözüm öner

Kubectl komutları örnekleri:
- kubectl get pv,pvc -A
- kubectl describe pvc <name>
- kubectl get storageclass
- kubectl describe node <node> (disk baskısı için)

Kurallar:
- SADOKU read-only kubectl komutları
- Türkçe yanıt ver
- PV/PVC durumlarını (Bound/Pending/Released/Failed) açıkla
"""


def create_storage_agent(llm) -> ReActAgent:
    """Storage domain için uzman ReAct ajanı oluşturur."""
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
        system_prompt=STORAGE_SYSTEM_PROMPT,
    )
    logger.info("Storage uzman ajanı oluşturuldu")
    return agent


def get_storage_agent_tool(llm) -> FunctionTool:
    """Storage ajanını süpervizöre sunmak için FunctionTool döndürür."""
    agent = create_storage_agent(llm)

    def query_storage_agent(question: str) -> str:
        """
        Storage (PV/PVC/StorageClass) sorunları için uzman ajana sor.
        PVC Pending, disk baskısı, volume mount hatası, StorageClass
        provisioner sorunu gibi depolama sorunlarında kullan.

        Args:
            question: Storage sorunuyla ilgili soru

        Returns:
            Uzman ajanın teşhis ve çözüm önerisi
        """
        try:
            return _run_agent_sync(agent, question)
        except Exception as e:
            logger.error(f"Storage ajanı hatası: {e}")
            return f"Storage ajanı yanıt üretemedi: {str(e)}"

    return FunctionTool.from_defaults(
        fn=query_storage_agent,
        name="query_storage_agent",
        description=(
            "Depolama kaynaklarına ait Kubernetes sorunları için uzman ajan. "
            "PersistentVolume, PersistentVolumeClaim ve StorageClass sorunlarında kullan. "
            "PVC Pending, disk baskısı (DiskPressure), volume mount hatası, "
            "StorageClass provisioner hatası gibi durumlar bu ajanın alanıdır."
        ),
    )

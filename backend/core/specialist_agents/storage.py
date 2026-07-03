"""Storage specialist agent: PersistentVolume, PVC, and StorageClass issues."""

import logging
from typing import Any

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool

from . import run_agent_sync

logger = logging.getLogger(__name__)

STORAGE_SYSTEM_PROMPT = """You are the KubeOwl Storage Specialist.

Your domain: PersistentVolumes (PV), PersistentVolumeClaims (PVC), and StorageClasses.

Problems you diagnose:
- PVC stuck in Pending (missing StorageClass, insufficient capacity)
- PV in Released / Failed state
- Disk pressure (DiskPressure taint, pod eviction)
- ReadWriteOnce conflicts (multiple pods mounting the same PVC)
- StorageClass provisioner failures
- Volume mount errors

How you work:
1. Search the runbooks for the relevant storage issue first
2. Check PV/PVC/StorageClass state with kubectl
3. Inspect the Events section (provisioning errors show up there)
4. Recommend a fix

Example kubectl commands:
- kubectl get pv,pvc -A
- kubectl describe pvc <name>
- kubectl get storageclass
- kubectl describe node <node> (for disk pressure)

Rules:
- ONLY read-only kubectl commands
- Explain PV/PVC phases (Bound/Pending/Released/Failed)
"""


def create_storage_agent(llm: Any) -> ReActAgent:
    """Create the storage-domain specialist ReAct agent.

    Args:
        llm: The LlamaIndex LLM instance shared with the supervisor.

    Returns:
        A configured ReActAgent with runbook-search and kubectl tools.
    """
    from ...tools.kubectl_tool import get_kubectl_tool
    from ...tools.runbook_search import get_runbook_search_tool

    agent = ReActAgent(
        tools=[get_runbook_search_tool(), get_kubectl_tool()],
        llm=llm,
        verbose=True,
        system_prompt=STORAGE_SYSTEM_PROMPT,
    )
    logger.info("Storage specialist agent created")
    return agent


def get_storage_agent_tool(llm: Any) -> FunctionTool:
    """Wrap the storage agent as a FunctionTool for the supervisor.

    Args:
        llm: The LlamaIndex LLM instance shared with the supervisor.

    Returns:
        A FunctionTool that forwards questions to the storage specialist.
    """
    agent = create_storage_agent(llm)

    def query_storage_agent(question: str) -> str:
        """Ask the storage specialist about PV/PVC/StorageClass problems.

        Use for storage issues such as PVC Pending, disk pressure, volume
        mount errors, and StorageClass provisioner failures.

        Args:
            question: The storage-related question.

        Returns:
            The specialist's diagnosis and recommended fix.
        """
        try:
            return run_agent_sync(agent, question)
        except Exception as e:
            logger.error("Storage agent error: %s", e)
            return f"The storage agent could not produce an answer: {e!s}"

    return FunctionTool.from_defaults(
        fn=query_storage_agent,
        name="query_storage_agent",
        description=(
            "Specialist agent for storage-related Kubernetes problems. "
            "Use for PersistentVolume, PersistentVolumeClaim, and StorageClass issues. "
            "PVC Pending, disk pressure (DiskPressure), volume mount errors, and "
            "StorageClass provisioner failures are this agent's domain."
        ),
    )

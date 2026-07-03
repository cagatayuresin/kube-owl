"""Compute specialist agent: Pod, Deployment, DaemonSet, StatefulSet, and Node issues."""

import logging
from typing import Any

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool

from . import run_agent_sync

logger = logging.getLogger(__name__)

COMPUTE_SYSTEM_PROMPT = """You are the KubeOwl Compute Specialist.

Your domain: Pods, Deployments, DaemonSets, StatefulSets, and Nodes.

Problems you diagnose:
- CrashLoopBackOff (exit codes 137/1/127/126)
- OOMKilled (out-of-memory kills)
- ImagePullBackOff (image pull failures)
- Pending pods (insufficient resources, scheduling failures)
- Node NotReady (PLEG, kubelet failures)
- High CPU/memory usage

How you work:
1. Search the runbooks for relevant guidance first
2. Check pod/node state with kubectl (get, describe, logs, top)
3. Combine runbook guidance with cluster data to form a diagnosis
4. Recommend concrete remediation steps

Rules:
- ONLY read-only kubectl commands (get, describe, logs, top)
- Be concise: list your findings and the recommended steps
"""


def create_compute_agent(llm: Any) -> ReActAgent:
    """Create the compute-domain specialist ReAct agent.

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
        system_prompt=COMPUTE_SYSTEM_PROMPT,
    )
    logger.info("Compute specialist agent created")
    return agent


def get_compute_agent_tool(llm: Any) -> FunctionTool:
    """Wrap the compute agent as a FunctionTool for the supervisor.

    Args:
        llm: The LlamaIndex LLM instance shared with the supervisor.

    Returns:
        A FunctionTool that forwards questions to the compute specialist.
    """
    agent = create_compute_agent(llm)

    def query_compute_agent(question: str) -> str:
        """Ask the compute specialist about Pod/Deployment/Node problems.

        Use for compute-resource issues such as CrashLoopBackOff, OOMKilled,
        ImagePullBackOff, Pending pods, and Node NotReady.

        Args:
            question: The compute-related question.

        Returns:
            The specialist's diagnosis and recommended fix.
        """
        try:
            return run_agent_sync(agent, question)
        except Exception as e:
            logger.error("Compute agent error: %s", e)
            return f"The compute agent could not produce an answer: {e!s}"

    return FunctionTool.from_defaults(
        fn=query_compute_agent,
        name="query_compute_agent",
        description=(
            "Specialist agent for compute-resource Kubernetes problems. "
            "Use for Pod, Deployment, DaemonSet, StatefulSet, and Node issues. "
            "CrashLoopBackOff, OOMKilled, ImagePullBackOff, Pending pods, and "
            "Node NotReady are this agent's domain."
        ),
    )

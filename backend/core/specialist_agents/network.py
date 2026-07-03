"""Network specialist agent: Service, Ingress, DNS, and NetworkPolicy issues."""

import logging
from typing import Any

from llama_index.core.agent import ReActAgent
from llama_index.core.tools import FunctionTool

from . import run_agent_sync

logger = logging.getLogger(__name__)

NETWORK_SYSTEM_PROMPT = """You are the KubeOwl Network Specialist.

Your domain: Services, Ingresses, DNS resolution, and NetworkPolicies.

Problems you diagnose:
- Missing Service endpoints (Endpoints: <none>)
- DNS resolution failures (nslookup fails)
- Ingress routing problems (404/502/503)
- NetworkPolicy blocks (connection refused)
- LoadBalancer stuck in pending
- ClusterIP reachability issues

How you work:
1. Search the runbooks for the relevant network issue first
2. Check service/endpoints/ingress state with kubectl
3. Diagnose DNS and connectivity issues step by step
4. Recommend a fix

Example kubectl commands:
- kubectl get svc -A
- kubectl get endpoints <svc-name>
- kubectl describe ingress <name>
- kubectl get networkpolicies -A

Rules:
- ONLY read-only kubectl commands
- Diagnose network issues layer by layer (DNS -> Service -> Endpoint -> Pod)
"""


def create_network_agent(llm: Any) -> ReActAgent:
    """Create the network-domain specialist ReAct agent.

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
        system_prompt=NETWORK_SYSTEM_PROMPT,
    )
    logger.info("Network specialist agent created")
    return agent


def get_network_agent_tool(llm: Any) -> FunctionTool:
    """Wrap the network agent as a FunctionTool for the supervisor.

    Args:
        llm: The LlamaIndex LLM instance shared with the supervisor.

    Returns:
        A FunctionTool that forwards questions to the network specialist.
    """
    agent = create_network_agent(llm)

    def query_network_agent(question: str) -> str:
        """Ask the network specialist about Service/Ingress/DNS problems.

        Use for network issues such as missing Service endpoints, DNS
        resolution failures, Ingress routing errors, and NetworkPolicy blocks.

        Args:
            question: The network-related question.

        Returns:
            The specialist's diagnosis and recommended fix.
        """
        try:
            return run_agent_sync(agent, question)
        except Exception as e:
            logger.error("Network agent error: %s", e)
            return f"The network agent could not produce an answer: {e!s}"

    return FunctionTool.from_defaults(
        fn=query_network_agent,
        name="query_network_agent",
        description=(
            "Specialist agent for network-related Kubernetes problems. "
            "Use for Service, Ingress, DNS, and NetworkPolicy issues. "
            "Missing endpoints, DNS resolution failures, Ingress 502/503, and "
            "connection-refused errors are this agent's domain."
        ),
    )

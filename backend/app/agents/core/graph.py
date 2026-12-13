from langgraph.graph import StateGraph, START, END

from app.agents.core.state import KakarotState

from app.agents.core.nodes import (
    create_discovery_node,
    planning_node,
    approval_node,
    safety_node,
    execution_node,
    validation_node,
    analysis_node,
)


def discovery_router(state: KakarotState) -> str:
    """
    Only allow campaigns with usable discovery results
    to proceed to planning.
    """

    if (
        state.get("discovery_status") in ("completed", "partial")
        and state.get("application_map") is not None
    ):
        return "planning"

    return "end"


def safety_router(state: KakarotState) -> str:
    return "execution" if state["safety_approved"] else "end"


def build_kakarot_graph(
    checkpointer=None,
    llm_gateway=None,
    discovery_node_fn=None,
    execution_enabled: bool = False,
):
    """
    Build the Kakarot campaign graph.

    execution_enabled:
        Explicitly enables the safety and execution pipeline.
        Defaults to False to prevent placeholder execution.

    llm_gateway:
        Shared application-level LLMGateway.

    discovery_node_fn:
        Optional injected Discovery node for isolated testing.
    """

    if discovery_node_fn is not None:
        discovery = discovery_node_fn

    elif llm_gateway is not None:
        discovery = create_discovery_node(llm_gateway)

    else:
        raise ValueError(
            "An LLM gateway or Discovery node must be provided."
        )

    builder = StateGraph(KakarotState)

    # Register nodes
    builder.add_node("discovery", discovery)
    builder.add_node("planning", planning_node)
    builder.add_node("approval", approval_node)
    builder.add_node("safety", safety_node)
    builder.add_node("execution", execution_node)
    builder.add_node("validation", validation_node)
    builder.add_node("analysis", analysis_node)

    # Discovery
    builder.add_edge(START, "discovery")

    builder.add_conditional_edges(
        "discovery",
        discovery_router,
        {
            "planning": "planning",
            "end": END,
        },
    )

    # Planning and human approval
    builder.add_edge("planning", "approval")

    # Approval routing
    if execution_enabled:

        builder.add_conditional_edges(
            "approval",
            lambda state: (
                "safety" if state["approved"] else "end"
            ),
            {
                "safety": "safety",
                "end": END,
            },
        )

        # Safety gate
        builder.add_conditional_edges(
            "safety",
            safety_router,
            {
                "execution": "execution",
                "end": END,
            },
        )

        # Execution pipeline
        builder.add_edge("execution", "validation")
        builder.add_edge("validation", "analysis")
        builder.add_edge("analysis", END)

    else:

        # Safe mode: stop after human approval.
        builder.add_edge("approval", END)

    return builder.compile(checkpointer=checkpointer)
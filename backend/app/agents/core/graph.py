from langgraph.graph import END, START, StateGraph

from app.agents.core.nodes import (
    analysis_node,
    approval_node,
    create_analysis_node,
    create_discovery_node,
    create_execution_node,
    create_planning_node,
    create_safety_node,
    create_validation_node,
    execution_node,
    planning_node,
    safety_node,
    validation_node,
)
from app.agents.core.state import KakarotState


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


def planning_router(state: KakarotState) -> str:
    """Stop the campaign cleanly if planning failed instead of asking for approval."""
    if state.get("stage_status", {}).get("planning") == "failed":
        return "end"
    return "approval"


def safety_router(state: KakarotState) -> str:
    return "execution" if state["safety_approved"] else "end"


def execution_router(state: KakarotState) -> str:
    if state.get("stage_status", {}).get("execution") == "failed":
        return "end"
    return "validation"


def build_kakarot_graph(
    checkpointer=None,
    llm_gateway=None,
    discovery_node_fn=None,
    planning_node_fn=None,
    safety_node_fn=None,
    execution_node_fn=None,
    validation_node_fn=None,
    analysis_node_fn=None,
    execution_enabled: bool = False,
):
    """
    Build the Kakarot campaign graph.

    execution_enabled:
        Explicitly enables the safety, execution, validation, and analysis pipeline.
        Defaults to False to prevent placeholder execution.

    llm_gateway:
        Shared application-level LLMGateway.

    *_node_fn:
        Optional injected nodes for isolated testing.
    """

    if discovery_node_fn is not None:
        discovery = discovery_node_fn
    elif llm_gateway is not None:
        discovery = create_discovery_node(llm_gateway)
    else:
        raise ValueError(
            "An LLM gateway or Discovery node must be provided."
        )

    if planning_node_fn is not None:
        planning = planning_node_fn
    elif llm_gateway is not None:
        planning = create_planning_node(llm_gateway)
    else:
        planning = planning_node

    if safety_node_fn is not None:
        safety = safety_node_fn
    elif execution_enabled and llm_gateway is not None:
        safety = create_safety_node()
    else:
        safety = safety_node

    if execution_node_fn is not None:
        execution = execution_node_fn
    elif execution_enabled and llm_gateway is not None:
        execution = create_execution_node()
    else:
        execution = execution_node

    if validation_node_fn is not None:
        validation = validation_node_fn
    elif execution_enabled and llm_gateway is not None:
        validation = create_validation_node()
    else:
        validation = validation_node

    if analysis_node_fn is not None:
        analysis = analysis_node_fn
    elif execution_enabled and llm_gateway is not None:
        analysis = create_analysis_node(llm_gateway)
    else:
        analysis = analysis_node

    builder = StateGraph(KakarotState)

    # Register nodes
    builder.add_node("discovery", discovery)
    builder.add_node("planning", planning)
    builder.add_node("approval", approval_node)
    builder.add_node("safety", safety)
    builder.add_node("execution", execution)
    builder.add_node("validation", validation)
    builder.add_node("analysis", analysis)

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
    builder.add_conditional_edges(
        "planning",
        planning_router,
        {
            "approval": "approval",
            "end": END,
        },
    )

    # Approval routing
    if execution_enabled:
        builder.add_conditional_edges(
            "approval",
            lambda state: "safety" if state["approved"] else "end",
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
        builder.add_conditional_edges(
            "execution",
            execution_router,
            {
                "validation": "validation",
                "end": END,
            },
        )
        builder.add_edge("validation", "analysis")
        builder.add_edge("analysis", END)
    else:
        # Safe mode: stop after human approval.
        builder.add_edge("approval", END)

    return builder.compile(checkpointer=checkpointer)

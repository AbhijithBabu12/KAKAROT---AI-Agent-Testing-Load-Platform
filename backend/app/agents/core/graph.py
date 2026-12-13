from langgraph.graph import StateGraph, START, END

from app.agents.core.state import KakarotState

from app.agents.core.nodes import (
    discovery_node,
    planning_node,
    approval_node,
    safety_node,
    execution_node,
    validation_node,
    analysis_node,
)


def approval_router(state: KakarotState) -> str:
    if state["approved"]:
        return "safety"

    return "end"


def safety_router(state: KakarotState) -> str:
    if state["safety_approved"]:
        return "execution"

    return "end"


def build_kakarot_graph(checkpointer=None):

    builder = StateGraph(KakarotState)

    # Register nodes
    builder.add_node("discovery", discovery_node)
    builder.add_node("planning", planning_node)
    builder.add_node("approval", approval_node)
    builder.add_node("safety", safety_node)
    builder.add_node("execution", execution_node)
    builder.add_node("validation", validation_node)
    builder.add_node("analysis", analysis_node)

    # Define workflow
    builder.add_edge(START, "discovery")

    builder.add_edge("discovery", "planning")
    builder.add_edge("planning", "approval")

    # Human approval routing
    builder.add_conditional_edges(
        "approval",
        approval_router,
        {
            "safety": "safety",
            "end": END,
        },
    )

    # Safety routing
    builder.add_conditional_edges(
        "safety",
        safety_router,
        {
            "execution": "execution",
            "end": END,
        },
    )

    builder.add_edge("execution", "validation")
    builder.add_edge("validation", "analysis")
    builder.add_edge("analysis", END)

    return builder.compile(checkpointer=checkpointer)
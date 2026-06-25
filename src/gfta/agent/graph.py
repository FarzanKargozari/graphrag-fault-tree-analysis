"""Phase 5 LangGraph agent — graph assembly and compilation.

Public API:
    from gfta.agent.graph import build_graph, GRAPH

    # For new session:
    from langchain_core.messages import HumanMessage
    from gfta.agent.state import initial_state

    cfg = {"configurable": {"thread_id": "my-session-id"}}
    state = graph.invoke({**initial_state(), "messages": [HumanMessage(content=query)]}, cfg)

    # For subsequent turns (same thread_id):
    state = graph.invoke({"messages": [HumanMessage(content=user_text)]}, cfg)
"""
from __future__ import annotations

from langgraph.checkpoint.memory import MemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from gfta.agent.nodes import (
    format_options_node,
    generate_auto_answer_node,
    handle_fork_node,
    handle_selection_node,
    present_solution_node,
    retrieve_nodes_node,
    route_after_intent,
    route_after_retrieve,
    route_after_selection,
    route_intent_node,
)
from gfta.agent.state import SessionState


def build_graph() -> CompiledStateGraph:
    """Assemble and compile the fault diagnosis agent graph.

    Graph topology:
        START → route_intent
            ├── new_query  → retrieve_nodes → [mode?]
            │                                   ├── B → generate_auto_answer → END
            │                                   └── A → format_options       → END
            ├── selection  → handle_selection → [leaf?]
            │                                   ├── leaf → present_solution  → END
            │                                   └── more → format_options    → END
            └── fork       → handle_fork → retrieve_nodes → [mode?] → ...
    """
    g = StateGraph(SessionState)

    # ── Nodes ────────────────────────────────────────────────────────────────
    g.add_node("route_intent", route_intent_node)
    g.add_node("retrieve_nodes", retrieve_nodes_node)
    g.add_node("handle_selection", handle_selection_node)
    g.add_node("handle_fork", handle_fork_node)
    g.add_node("generate_auto_answer", generate_auto_answer_node)
    g.add_node("format_options", format_options_node)
    g.add_node("present_solution", present_solution_node)

    # ── Edges ────────────────────────────────────────────────────────────────
    g.add_edge(START, "route_intent")

    g.add_conditional_edges(
        "route_intent",
        route_after_intent,
        {
            "retrieve_nodes": "retrieve_nodes",
            "handle_selection": "handle_selection",
            "handle_fork": "handle_fork",
        },
    )

    g.add_conditional_edges(
        "retrieve_nodes",
        route_after_retrieve,
        {
            "generate_auto_answer": "generate_auto_answer",
            "format_options": "format_options",
        },
    )

    g.add_conditional_edges(
        "handle_selection",
        route_after_selection,
        {
            "present_solution": "present_solution",
            "format_options": "format_options",
        },
    )

    # Fork always re-retrieves (sets pending_query to fork node's title)
    g.add_edge("handle_fork", "retrieve_nodes")

    # Terminal nodes
    g.add_edge("generate_auto_answer", END)
    g.add_edge("format_options", END)
    g.add_edge("present_solution", END)

    return g.compile(checkpointer=MemorySaver())


# Module-level singleton — re-used across all CLI turns in one process.
GRAPH = build_graph()

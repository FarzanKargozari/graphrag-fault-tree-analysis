"""Session state for the Phase 5 LangGraph agent.

SessionState is the single TypedDict flowing through every node.
All fields must be present in the initial state dict passed on the first invoke.
Subsequent invokes only need to supply {"messages": [HumanMessage(...)]}; the
MemorySaver checkpointer restores all other fields from the previous turn.
"""
from __future__ import annotations

from typing import Annotated, TypedDict

from langgraph.graph.message import add_messages


class OptionItem(TypedDict):
    """One entry in the interactive-tree options list."""
    node_id: str
    title: str
    probability: float       # normalized 0–1 across siblings
    node_type: str           # "problem" | "sub_problem" | "solution_leaf"
    vendor: str
    machine: str
    description: str
    has_children: bool       # True → expanding this node yields more options
    n_evidence: int          # count of evidence items backing this node


class PathEntry(TypedDict):
    """One step in a navigation path through the fault graph."""
    node_id: str
    title: str


class SessionState(TypedDict):
    # ── Conversation ──────────────────────────────────────────────────────────
    # Append-only: LangGraph's add_messages reducer accumulates across turns.
    messages: Annotated[list, add_messages]

    # ── Session DAG (immutable graph + navigation decisions on top) ──────────
    main_path: list[PathEntry]             # chosen nodes in main branch
    branches: dict[str, list[PathEntry]]   # fork_id → chosen path
    active_branch: str                     # "main" or uuid fork id

    # ── Interactive tree state ────────────────────────────────────────────────
    current_options: list[OptionItem]      # options currently presented to user
    vendor_filter: str | None             # optional AXIOM/HELIOS/Nova/VERTEX/ORION filter

    # ── Per-turn intent (set by route_intent_node each turn) ─────────────────
    intent: str                            # "new_query" | "selection" | "fork"
    pending_query: str                     # cleaned query text for retrieval
    selected_node_id: str | None          # resolved node_id when intent=selection
    fork_from_node_id: str | None         # node_id to fork from when intent=fork

    # ── Agent decision (set by retrieve_nodes_node) ───────────────────────────
    mode: str                              # "A" (interactive) | "B" (auto-answer)
    top_confidence: float                  # top node rerank_score after retrieval

    # ── Short-term memory (mem0) ──────────────────────────────────────────────
    recalled_memories: list                # [{"memory": str, "score": float}] for this turn
    answer_node_id: str | None            # node_id the latest answer/solution is about


def initial_state(vendor_filter: str | None = None) -> dict:
    """Return the initial state dict for a brand-new session.

    Pass this on the FIRST graph.invoke() of a new thread_id.
    All subsequent invokes only need {"messages": [HumanMessage(...)]}.
    """
    return {
        "messages": [],
        "main_path": [],
        "branches": {},
        "active_branch": "main",
        "current_options": [],
        "vendor_filter": vendor_filter,
        "intent": "new_query",
        "pending_query": "",
        "selected_node_id": None,
        "fork_from_node_id": None,
        "mode": "A",
        "top_confidence": 0.0,
        "recalled_memories": [],
        "answer_node_id": None,
    }

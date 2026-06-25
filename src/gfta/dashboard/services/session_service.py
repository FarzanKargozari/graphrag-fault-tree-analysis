"""Agent chat sessions — thin wrapper over the Phase 5 LangGraph agent.

The compiled graph uses a MemorySaver checkpointer keyed by ``thread_id``, so a
session is just a thread_id: the first message seeds ``initial_state`` and every
subsequent message only supplies the new HumanMessage.
"""
from __future__ import annotations

import uuid

from langchain_core.messages import AIMessage, HumanMessage

from gfta.agent.state import initial_state
from gfta.dashboard import deps
from gfta.memory import recall, remember


def new_session() -> str:
    return uuid.uuid4().hex[:12]


def _serialize_messages(msgs: list) -> list[dict]:
    out = []
    for m in msgs:
        if isinstance(m, AIMessage):
            role = "assistant"
        elif isinstance(m, HumanMessage):
            role = "user"
        else:
            role = "system"
        out.append({"role": role, "content": m.content})
    return out


def _serialize_state(state: dict) -> dict:
    return {
        "messages": _serialize_messages(state.get("messages", [])),
        "current_options": state.get("current_options", []),
        "main_path": state.get("main_path", []),
        "branches": state.get("branches", {}),
        "active_branch": state.get("active_branch", "main"),
        "mode": state.get("mode", "A"),
        "top_confidence": state.get("top_confidence", 0.0),
        "vendor_filter": state.get("vendor_filter"),
        "recalled": state.get("recalled_memories", []),
        "answer_node_id": state.get("answer_node_id"),
    }


def _latest_assistant_text(result: dict) -> str:
    """Safely extract the newest assistant message content from a graph result."""
    for m in reversed(result.get("messages", []) or []):
        if isinstance(m, AIMessage):
            content = m.content
            return content if isinstance(content, str) else str(content)
    return ""


def send_message(thread_id: str, text: str, vendor: str | None = None) -> dict:
    graph = deps.get_graph_app()
    cfg = {"configurable": {"thread_id": thread_id}}
    snap = graph.get_state(cfg)
    initialized = bool(snap and snap.values)

    # Short-term memory: recall relevant context before this turn runs so the
    # agent's retrieval + answer nodes can use it. recall() never raises.
    mems = recall(text, deps.MEM0_USER_ID, run_id=thread_id)

    human = HumanMessage(content=text)
    if initialized:
        payload = {"messages": [human], "recalled_memories": mems}
    else:
        payload = {
            **initial_state(vendor_filter=vendor),
            "messages": [human],
            "recalled_memories": mems,
        }

    result = graph.invoke(payload, cfg)

    # Persist this turn for future recall. remember() never raises.
    assistant_text = _latest_assistant_text(result)
    remember(
        [
            {"role": "user", "content": text},
            {"role": "assistant", "content": assistant_text},
        ],
        deps.MEM0_USER_ID,
        run_id=thread_id,
    )

    return _serialize_state(result)


def get_session(thread_id: str) -> dict | None:
    graph = deps.get_graph_app()
    snap = graph.get_state({"configurable": {"thread_id": thread_id}})
    if not (snap and snap.values):
        return None
    return _serialize_state(snap.values)

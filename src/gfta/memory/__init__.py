"""gfta.memory — short-term memory layer backed by mem0 + Qdrant.

Public API
----------
get_memory()
    Return (or lazily construct) the shared ``mem0.Memory`` singleton.
    Returns ``None`` if mem0 is unavailable.

recall(query, user_id, run_id=None, limit=5)
    Search stored memories; returns ``[{"memory": str, "score": float}]``.
    Always safe — returns ``[]`` on any error.

remember(messages, user_id, run_id=None, metadata=None)
    Persist a conversation turn to memory.  Always safe — no-op on error.
"""
from .store import get_memory, recall, remember

__all__ = ["get_memory", "recall", "remember"]

"""LangGraph node functions and routing functions for the Phase 5 agent.

Each node takes SessionState and returns a dict of partial state updates.
Each routing function takes SessionState and returns a Literal string that
matches one of the edges registered in graph.py.

Shared resources (CohereKeyPool, QdrantClient, fault graph) are singletons
cached with lru_cache — identical pattern to retrieval/pipeline.py.
"""
from __future__ import annotations

import json
import logging
import os
import re
import uuid
from functools import lru_cache
from pathlib import Path
from typing import Literal

from langchain_core.messages import AIMessage
from qdrant_client import QdrantClient

from gfta.agent.probability import detect_mode, normalize_probs
from gfta.agent.state import OptionItem, PathEntry, SessionState
from gfta.ocr.cohere_pool import CohereExhaustedError, CohereKeyPool
from gfta.retrieval.pipeline import retrieve
from gfta.schemas.node import FaultGraph, FaultNode, NodeType

log = logging.getLogger(__name__)

_PROCESSED = Path(__file__).resolve().parents[3] / "data" / "processed"
_UNIFIED_GRAPH = _PROCESSED / "unified_fault_graph.json"

_COHERE_MODEL = "command-a-03-2025"

# ── Shared singletons ─────────────────────────────────────────────────────────

@lru_cache(maxsize=1)
def _pool() -> CohereKeyPool:
    return CohereKeyPool()


@lru_cache(maxsize=1)
def _client() -> QdrantClient:
    return QdrantClient(
        host=os.getenv("QDRANT_HOST", "localhost"),
        port=int(os.getenv("QDRANT_PORT", "6333")),
        check_compatibility=False,
    )


@lru_cache(maxsize=1)
def _fault_nodes() -> dict[str, FaultNode]:
    data = json.loads(_UNIFIED_GRAPH.read_text())
    graph = FaultGraph.model_validate(data)
    log.info("Agent loaded %d fault nodes", len(graph.nodes))
    return {n.node_id: n for n in graph.nodes}


# ── Intent parsing ─────────────────────────────────────────────────────────────

_NUM_RE = re.compile(r"^\s*(\d+)\.?\s*$")
_SELECT_RE = re.compile(
    r"^\s*(?:select|choose|option|pick|go with|no\.?|#)\s*(\d+)\s*$", re.IGNORECASE
)
_FORK_RE = re.compile(
    r"^\s*(?:fork|what if|explore|try)\s*(\d+)?\b", re.IGNORECASE
)


def _parse_intent(
    text: str,
    current_options: list[OptionItem],
) -> tuple[str, str, str | None, str | None]:
    """Parse user text into (intent, pending_query, selected_node_id, fork_from_node_id).

    intent is one of: "new_query" | "selection" | "fork"
    Falls through to "new_query" if a pattern matches but the index is out of range.
    """
    stripped = text.strip()

    # ── Fork: "fork 2", "what if 1", "explore 3", "fork" ────────────────────
    m = _FORK_RE.match(stripped)
    if m:
        num_str = m.group(1)
        if num_str and current_options:
            idx = int(num_str) - 1
            if 0 <= idx < len(current_options):
                return "fork", stripped, None, current_options[idx]["node_id"]
        elif current_options:
            # No number → fork from top option
            return "fork", stripped, None, current_options[0]["node_id"]
        # Fork with no options yet → treat as new_query
        return "new_query", stripped, None, None

    # ── Selection: "1", "2.", "select 3", "option 4" ─────────────────────────
    m = _NUM_RE.match(stripped) or _SELECT_RE.match(stripped)
    if m and current_options:
        idx = int(m.group(1)) - 1
        if 0 <= idx < len(current_options):
            return "selection", stripped, current_options[idx]["node_id"], None
        # Out of range → treat as new_query

    return "new_query", stripped, None, None


def _node_to_option(node: FaultNode, probability: float) -> OptionItem:
    return OptionItem(
        node_id=node.node_id,
        title=node.title,
        probability=probability,
        node_type=node.node_type.value,
        vendor=node.machine_context.vendor,
        machine=node.machine_context.machine,
        description=node.description,
        has_children=bool(node.children_ids),
        n_evidence=len(node.evidence),
    )


def _memory_context(state: SessionState, limit: int = 3) -> str:
    """Render recalled mem0 memories as a short block for an LLM prompt.

    Returns "" when there is nothing to inject so callers can concatenate freely.
    """
    mems = state.get("recalled_memories", [])
    snippets = [m["memory"] for m in mems[:limit] if m.get("memory")]
    if not snippets:
        return ""
    bullets = "\n".join(f"- {s}" for s in snippets)
    return (
        "\nRelevant context from earlier in this session:\n"
        f"{bullets}\n"
    )


# ── Node: route_intent ────────────────────────────────────────────────────────

def route_intent_node(state: SessionState) -> dict:
    """Parse the latest HumanMessage into intent + fields.

    Always overwrites intent, pending_query, selected_node_id, fork_from_node_id.
    """
    messages = state.get("messages", [])
    current_options = state.get("current_options", [])

    if not messages:
        return {
            "intent": "new_query",
            "pending_query": "",
            "selected_node_id": None,
            "fork_from_node_id": None,
        }

    last = messages[-1]
    text = last.content if hasattr(last, "content") else str(last)

    intent, query, sel_id, fork_id = _parse_intent(text, current_options)
    log.info("Intent='%s' query='%s...'", intent, query[:60])

    return {
        "intent": intent,
        "pending_query": query,
        "selected_node_id": sel_id,
        "fork_from_node_id": fork_id,
    }


# ── Node: retrieve_nodes ──────────────────────────────────────────────────────

def retrieve_nodes_node(state: SessionState) -> dict:
    """Call Phase 4 retrieve(), convert results to OptionItem list, detect mode.

    A genuine ``new_query`` (vs. a fork re-retrieve) resets the navigation
    breadcrumb so a fresh fault does not inherit the previous diagnosis path.
    Recalled mem0 memories lightly augment the retrieval query when present.
    """
    query = state.get("pending_query", "")
    vendor = state.get("vendor_filter")
    is_new_query = state.get("intent") == "new_query"

    # ── BUG FIX: a new free-text fault must start from a clean slate. ─────────
    # Selections and forks intentionally preserve the existing path/branches.
    reset: dict = (
        {"main_path": [], "branches": {}, "active_branch": "main"}
        if is_new_query
        else {}
    )

    if not query:
        return {
            **reset,
            "current_options": [],
            "mode": "A",
            "top_confidence": 0.0,
        }

    # ── MEMORY AUGMENT: bias retrieval with relevant remembered context. ─────
    # pending_query is left untouched; only the retrieval string is enriched.
    mems = state.get("recalled_memories", [])
    retrieval_query = query
    if mems:
        ctx = "; ".join(m["memory"] for m in mems[:3] if m.get("memory"))
        if ctx:
            retrieval_query = f"{query}\n\n[Relevant context: {ctx}]"

    result = retrieve(
        retrieval_query,
        pool=_pool(),
        client=_client(),
        vendor=vendor,
        top_k=20,
        rerank_top_n=7,
    )

    options: list[OptionItem] = []
    for rn in result.top_nodes:
        score = rn.rerank_score if rn.rerank_score is not None else rn.ann_score
        options.append(_node_to_option(rn.node, float(score)))

    options = normalize_probs(options)
    mode, top_conf = detect_mode(result.top_nodes)

    log.info("Retrieved %d options, mode=%s, top_conf=%.3f", len(options), mode, top_conf)
    return {
        **reset,
        "current_options": options,
        "mode": mode,
        "top_confidence": top_conf,
    }


# ── Node: generate_auto_answer ────────────────────────────────────────────────

def generate_auto_answer_node(state: SessionState) -> dict:
    """Mode B: auto-answer when confidence is dominant. Calls Cohere chat."""
    options = state.get("current_options", [])
    if not options:
        return {
            "messages": [AIMessage(
                content="No fault data found. Please describe the problem in more detail."
            )],
            "answer_node_id": None,
        }

    top_opt = options[0]
    nodes = _fault_nodes()
    node = nodes.get(top_opt["node_id"])

    solutions_text = ""
    evidence_text = ""
    if node:
        sol_nodes = [nodes[s] for s in node.solution_ids if s in nodes]
        if sol_nodes:
            solutions_text = "\n".join(
                f"- **{s.title}**: {s.description}" for s in sol_nodes
            )
        child_nodes = [nodes[c] for c in node.children_ids if c in nodes]
        if child_nodes and not sol_nodes:
            solutions_text = "\n".join(f"- {c.title}" for c in child_nodes)

        if node.evidence:
            e = node.evidence[0]
            evidence_text = f"\n\n*Source: {node.source_document_id}, page {e.page}*"

    desc_line = f"Description: {node.description}" if (node and node.description) else ""
    memory_block = _memory_context(state)
    prompt = (
        "You are an industrial fault diagnosis assistant.\n\n"
        f"Most likely fault: {top_opt['title']}\n"
        f"Confidence: {top_opt['probability']:.0%}\n"
        f"Machine: {top_opt['vendor']} {top_opt['machine']}\n"
        f"{desc_line}\n\n"
        f"Recommended actions:\n{solutions_text or '(See manual for corrective steps)'}"
        f"{evidence_text}\n"
        f"{memory_block}\n"
        "Provide a concise, direct diagnosis and the recommended corrective steps. "
        "Be specific and actionable. Do not speculate beyond the fault data above. "
        "Use the session context only to stay consistent with what the user already told you."
    )

    try:
        answer = _pool().chat(
            model=_COHERE_MODEL,
            messages=[{"role": "user", "content": prompt}],
            temperature=0.1,
        )
    except CohereExhaustedError:
        answer = None

    if not answer:
        # Fallback: format the data directly without LLM
        lines = [
            f"**Most likely fault:** {top_opt['title']} ({top_opt['probability']:.0%} confidence)",
            f"**Machine:** {top_opt['vendor']} {top_opt['machine']}",
        ]
        if solutions_text:
            lines.append("\n**Recommended actions:**")
            lines.append(solutions_text)
        if evidence_text:
            lines.append(evidence_text)
        answer = "\n".join(lines)

    return {
        "messages": [AIMessage(content=answer)],
        "answer_node_id": top_opt["node_id"],
    }


# ── Node: format_options ──────────────────────────────────────────────────────

def format_options_node(state: SessionState) -> dict:
    """Mode A: format the numbered options list as an AIMessage."""
    options = state.get("current_options", [])
    path = state.get("main_path", [])
    active_branch = state.get("active_branch", "main")

    # The options shown describe the node we last navigated into (if any). For
    # a fresh top-level retrieval the path is empty, so there is no source node.
    branch_path = (
        path if active_branch == "main"
        else state.get("branches", {}).get(active_branch, [])
    )
    answer_node_id = branch_path[-1]["node_id"] if branch_path else None

    if not options:
        return {
            "messages": [AIMessage(
                content="No matching fault nodes found. Please describe the problem differently."
            )],
            "answer_node_id": answer_node_id,
        }

    lines: list[str] = []

    # Breadcrumb
    if path:
        crumb = " > ".join(p["title"] for p in path)
        lines.append(f"**Path:** {crumb}")
        lines.append("")

    # Branch indicator
    if active_branch != "main":
        lines.append(f"*Fork branch: `{active_branch}`*")
        lines.append("")

    # Options table (max 7 per PROJECT_MEMORY.md spec)
    display = options[:7]
    lines.append("**Probable causes** — select one to investigate:")
    lines.append("")
    for i, opt in enumerate(display, 1):
        pct = f"{opt['probability']:.0%}"
        vendor_tag = f"[{opt['vendor']}]"
        chevron = " ▶" if opt["has_children"] else " ●"
        lines.append(f"  {i}. {opt['title']} {vendor_tag} — {pct}{chevron}")

    lines.append("")
    lines.append(
        "*Reply with a number to investigate · `fork N` to explore an alternative"
        " · or rephrase your query*"
    )

    return {
        "messages": [AIMessage(content="\n".join(lines))],
        "answer_node_id": answer_node_id,
    }


# ── Node: handle_selection ────────────────────────────────────────────────────

def handle_selection_node(state: SessionState) -> dict:
    """Expand the selected node into its children/solutions, update session path."""
    node_id = state.get("selected_node_id")
    active_branch = state.get("active_branch", "main")
    nodes = _fault_nodes()

    if not node_id or node_id not in nodes:
        return {
            "messages": [AIMessage(
                content=f"Cannot find node `{node_id}`. Please select a valid option."
            )],
            "current_options": [],
        }

    node = nodes[node_id]
    entry: PathEntry = {"node_id": node_id, "title": node.title}

    # Append to the active branch's path
    if active_branch == "main":
        new_path = state.get("main_path", []) + [entry]
        path_update: dict = {"main_path": new_path}
    else:
        branch_path = state.get("branches", {}).get(active_branch, []) + [entry]
        path_update = {"branches": {**state.get("branches", {}), active_branch: branch_path}}

    # SOLUTION_LEAF → signal to route to present_solution
    if node.node_type == NodeType.SOLUTION_LEAF:
        log.info("Reached SOLUTION_LEAF: %s", node_id)
        return {**path_update, "current_options": []}

    # Expand children (SUB_PROBLEM) + solutions (SOLUTION_LEAF) as next options
    children = [nodes[c] for c in node.children_ids if c in nodes]
    solutions = [nodes[s] for s in node.solution_ids if s in nodes]
    all_next = children + solutions

    if not all_next:
        # Orphan node (shouldn't happen post-validation) — present as leaf
        log.warning("Node %s has no children/solutions — treating as terminal", node_id)
        return {**path_update, "current_options": []}

    options: list[OptionItem] = [
        _node_to_option(n, n.prior_probability) for n in all_next
    ]
    options = normalize_probs(options)

    log.info("Expanded %s → %d children, %d solutions", node_id, len(children), len(solutions))
    return {**path_update, "current_options": options}


# ── Node: present_solution ────────────────────────────────────────────────────

def present_solution_node(state: SessionState) -> dict:
    """Format the final solution when a SOLUTION_LEAF is reached."""
    active_branch = state.get("active_branch", "main")
    if active_branch == "main":
        path = state.get("main_path", [])
    else:
        path = state.get("branches", {}).get(active_branch, [])

    nodes = _fault_nodes()

    if not path:
        return {
            "messages": [AIMessage(
                content="Solution path is empty. Please start a new query."
            )],
            "answer_node_id": None,
        }

    leaf_id = path[-1]["node_id"]
    node = nodes.get(leaf_id)

    if not node:
        return {
            "messages": [AIMessage(content=f"Solution node `{leaf_id}` not found.")],
            "answer_node_id": leaf_id,
        }

    lines: list[str] = ["## Solution Found", ""]
    lines.append(f"**{node.title}**")
    lines.append("")

    if node.description:
        lines.append(node.description)
        lines.append("")

    if node.symptoms:
        lines.append("**Symptoms addressed:**")
        for s in node.symptoms:
            lines.append(f"- {s}")
        lines.append("")

    if node.evidence:
        e = node.evidence[0]
        lines.append(f"*Source: {node.source_document_id}, page {e.page}*")
        if e.text_snippet:
            snippet = e.text_snippet[:300] + ("…" if len(e.text_snippet) > 300 else "")
            lines.append(f"> {snippet}")
        lines.append("")

    # Surface remembered session context so the solution stays consistent with
    # what the user told us earlier in the conversation.
    mems = state.get("recalled_memories", [])
    ctx_snippets = [m["memory"] for m in mems[:3] if m.get("memory")]
    if ctx_snippets:
        lines.append("**Considering your earlier context:**")
        for s in ctx_snippets:
            lines.append(f"- {s}")
        lines.append("")

    crumb = " > ".join(p["title"] for p in path)
    lines.append(f"*Diagnosis path: {crumb}*")
    lines.append("")
    lines.append("---")
    lines.append("*Type a new problem to start over · `fork N` to revisit an earlier choice*")

    return {
        "messages": [AIMessage(content="\n".join(lines))],
        "current_options": [],
        "answer_node_id": leaf_id,
    }


# ── Node: handle_fork ─────────────────────────────────────────────────────────

def handle_fork_node(state: SessionState) -> dict:
    """Create a new branch and set it active; set pending_query for re-retrieve."""
    fork_id = f"fork_{uuid.uuid4().hex[:8]}"
    branches = dict(state.get("branches", {}))
    branches[fork_id] = []

    fork_from = state.get("fork_from_node_id")
    nodes = _fault_nodes()

    if fork_from and fork_from in nodes:
        fork_node = nodes[fork_from]
        query = fork_node.title
        label = fork_node.title
    else:
        query = state.get("pending_query", "")
        label = "alternative path"

    log.info("Fork created: %s, query='%s'", fork_id, query[:60])
    return {
        "branches": branches,
        "active_branch": fork_id,
        "pending_query": query,
        "messages": [AIMessage(content=f"*Exploring fork: **{label}** (branch `{fork_id}`)*")],
    }


# ── Routing functions ──────────────────────────────────────────────────────────

def route_after_intent(
    state: SessionState,
) -> Literal["retrieve_nodes", "handle_selection", "handle_fork"]:
    mapping = {
        "new_query": "retrieve_nodes",
        "selection": "handle_selection",
        "fork": "handle_fork",
    }
    intent = state.get("intent", "new_query")
    return mapping.get(intent, "retrieve_nodes")  # type: ignore[return-value]


def route_after_retrieve(
    state: SessionState,
) -> Literal["generate_auto_answer", "format_options"]:
    if state.get("mode") == "B":
        return "generate_auto_answer"
    return "format_options"


def route_after_selection(
    state: SessionState,
) -> Literal["present_solution", "format_options"]:
    if not state.get("current_options"):
        return "present_solution"
    return "format_options"

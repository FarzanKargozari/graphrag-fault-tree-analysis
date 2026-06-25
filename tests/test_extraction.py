"""Unit tests for Phase 2 extraction: prompts, assembler, freq_cues."""
import json
from pathlib import Path
from unittest.mock import patch

import pytest
from pydantic import ValidationError

from gfta.extraction.assembler import (
    _build_digraph,
    _detect_and_break_cycles,
    _derive_context_paths,
    _normalize_sibling_probabilities,
    _repair_links,
    _to_fault_node,
)
from gfta.extraction.extractor import NodeDraft, SectionExtraction
from gfta.extraction.freq_cues import aggregate_freq_cues
from gfta.extraction.prompt import (
    EXTRACTION_SYSTEM,
    EXTRACTION_USER,
    build_freq_cues_block,
)
from gfta.schemas.node import FaultGraph, FaultNode, MachineContext, NodeType


# ============================================================================
# Fixtures
# ============================================================================

DOC_META = {
    "clean_id": "test_manual",
    "vendor": "AXIOM",
    "machine": "AR-500/20",
}


def _draft(node_id, node_type="problem", parent_id=None, children_ids=None,
           solution_ids=None, prior_probability=0.5, confidence=0.8):
    return NodeDraft(
        node_id=node_id,
        title=node_id.replace("_", " ").title(),
        node_type=node_type,
        depth=1 if node_type == "problem" else 2,
        parent_id=parent_id,
        children_ids=children_ids or [],
        solution_ids=solution_ids or [],
        prior_probability=prior_probability,
        confidence=confidence,
        evidence_pages=[1],
        evidence_snippet="test snippet",
    )


# ============================================================================
# Prompt tests
# ============================================================================

def test_extraction_system_contains_node_types():
    assert "problem" in EXTRACTION_SYSTEM
    assert "sub_problem" in EXTRACTION_SYSTEM
    assert "solution_leaf" in EXTRACTION_SYSTEM


def test_extraction_system_mentions_sibling_rule():
    assert "sibling" in EXTRACTION_SYSTEM.lower()
    assert "1.0" in EXTRACTION_SYSTEM


def test_extraction_system_forbids_flat_lists():
    assert "flat" in EXTRACTION_SYSTEM.lower() or "DO NOT" in EXTRACTION_SYSTEM


def test_freq_cues_block_empty():
    assert build_freq_cues_block([]) == ""


def test_freq_cues_block_populated():
    cues = [{"page": 4, "text_span": "most often", "weight": 0.9, "cue_type": "high"}]
    block = build_freq_cues_block(cues)
    assert "most often" in block
    assert "page 4" in block


def test_extraction_user_formats_correctly():
    msg = EXTRACTION_USER.format(
        manual_id="test_manual",
        vendor="AXIOM",
        machine="AR-500/20",
        section_title="Servo Alarms",
        pages=[4, 5],
        markdown="# Servo Alarms\n\nCheck power supply.",
        freq_cues_block="",
    )
    assert "test_manual" in msg
    assert "AXIOM" in msg
    assert "Servo Alarms" in msg


# ============================================================================
# SectionExtraction schema
# ============================================================================

def test_section_extraction_empty():
    se = SectionExtraction(has_fault_content=False, nodes=[])
    assert se.nodes == []


def test_section_extraction_with_nodes():
    se = SectionExtraction(nodes=[_draft("servo_overheat")])
    assert len(se.nodes) == 1
    assert se.nodes[0].node_id == "servo_overheat"


def test_node_draft_extra_fields_ignored():
    nd = NodeDraft.model_validate({
        "node_id": "test_node",
        "title": "Test Node Title",
        "node_type": "problem",
        "unknown_field": "should_be_ignored",
    })
    assert nd.node_id == "test_node"
    assert not hasattr(nd, "unknown_field")


def test_node_draft_rejects_short_node_id():
    with pytest.raises(ValidationError):
        NodeDraft(node_id="ab", title="Too short id", node_type="problem")


def test_node_draft_rejects_empty_title():
    with pytest.raises(ValidationError):
        NodeDraft(node_id="valid_node_id", title="ab", node_type="problem")


def test_node_draft_solution_leaf_requires_parent():
    with pytest.raises(ValidationError, match="parent_id"):
        NodeDraft(
            node_id="fix_the_fuse",
            title="Replace the fuse",
            node_type="solution_leaf",
            parent_id=None,
        )


def test_node_draft_solution_leaf_no_children():
    with pytest.raises(ValidationError):
        NodeDraft(
            node_id="fix_the_fuse",
            title="Replace the fuse",
            node_type="solution_leaf",
            parent_id="servo_fault",
            children_ids=["sub_node"],
        )


def test_section_extraction_sibling_prob_sum_validated():
    with pytest.raises(ValidationError, match="sum to 1.0"):
        SectionExtraction(nodes=[
            _draft("cause_aaa", "sub_problem", parent_id="servo_fault", prior_probability=0.5),
            _draft("cause_bbb", "sub_problem", parent_id="servo_fault", prior_probability=0.5),
            _draft("cause_ccc", "sub_problem", parent_id="servo_fault", prior_probability=0.5),
        ])


# ============================================================================
# Link repair
# ============================================================================

def test_repair_links_fills_missing_parent():
    parent = _draft("servo_fault", "problem", children_ids=["low_voltage"])
    child = _draft("low_voltage", "sub_problem")  # no parent_id yet

    repaired = _repair_links([parent, child])
    by_id = {n.node_id: n for n in repaired}

    assert by_id["low_voltage"].parent_id == "servo_fault"


def test_repair_links_fills_missing_child_entry():
    parent = _draft("servo_fault", "problem")  # no children_ids yet
    child = _draft("low_voltage", "sub_problem", parent_id="servo_fault")

    repaired = _repair_links([parent, child])
    by_id = {n.node_id: n for n in repaired}

    assert "low_voltage" in by_id["servo_fault"].children_ids


def test_repair_links_prunes_dangling_refs():
    parent = _draft("servo_fault", "problem", children_ids=["ghost_node"])
    repaired = _repair_links([parent])
    assert "ghost_node" not in repaired[0].children_ids


def test_repair_links_solution_goes_to_solution_ids():
    parent = _draft("servo_fault", "problem")
    leaf = _draft("replace_fuse", "solution_leaf", parent_id="servo_fault")

    repaired = _repair_links([parent, leaf])
    by_id = {n.node_id: n for n in repaired}

    assert "replace_fuse" in by_id["servo_fault"].solution_ids


# ============================================================================
# Probability normalization
# ============================================================================

def test_sibling_probabilities_sum_to_1():
    mc = MachineContext(vendor="AXIOM", machine="AR-500/20")

    def _fn(nid, prob, parent=None):
        return FaultNode(
            node_id=nid, title=nid, node_type=NodeType.SUB_PROBLEM,
            is_matchable=True, depth=2, parent_id=parent or "root_node",
            source_document_id="test_manual", machine_context=mc,
            prior_probability=prob,
        )

    nodes = [
        _fn("cause_a", 0.3, "root_node"),
        _fn("cause_b", 0.5, "root_node"),
        _fn("cause_c", 0.2, "root_node"),
    ]
    normalized = _normalize_sibling_probabilities(nodes)
    total = round(sum(n.prior_probability for n in normalized), 4)
    assert total == 1.0


def test_zero_probability_siblings_get_equal_share():
    mc = MachineContext(vendor="AXIOM", machine="AR-500/20")

    def _fn(nid):
        return FaultNode(
            node_id=nid, title=nid.replace("_", " ").title(),
            node_type=NodeType.PROBLEM,
            is_matchable=True, depth=1, parent_id=None,
            source_document_id="test_manual", machine_context=mc,
            prior_probability=0.0,
        )

    nodes = [_fn("cause_aaa"), _fn("cause_bbb"), _fn("cause_ccc")]
    normalized = _normalize_sibling_probabilities(nodes)
    assert all(abs(n.prior_probability - round(1.0 / 3, 4)) < 0.001 for n in normalized)


# ============================================================================
# FaultNode conversion
# ============================================================================

def test_to_fault_node_problem():
    draft = _draft("servo_overheat", "problem")
    node = _to_fault_node(draft, DOC_META, context_path=[])
    assert node.node_type == NodeType.PROBLEM
    assert node.is_matchable is True
    assert node.source_document_id == "test_manual"
    assert node.machine_context.vendor == "AXIOM"


def test_to_fault_node_with_context_path():
    draft = _draft("servo_overheat", "sub_problem", parent_id="machine_root")
    node = _to_fault_node(draft, DOC_META, context_path=["AXIOM AR-500", "Servo System"])
    assert node.context_path == ["AXIOM AR-500", "Servo System"]


def test_to_fault_node_solution_leaf():
    draft = _draft("replace_fuse", "solution_leaf", parent_id="servo_fault")
    node = _to_fault_node(draft, DOC_META, context_path=[])
    assert node.node_type == NodeType.SOLUTION_LEAF
    assert node.is_matchable is False


# ============================================================================
# NetworkX: cycle detection + context_path
# ============================================================================

def test_cycle_detection_breaks_back_edge():
    # A → B → A (cycle)
    parent = _draft("node_aaa", "problem", children_ids=["node_bbb"])
    child = _draft("node_bbb", "sub_problem", parent_id="node_aaa", children_ids=["node_aaa"])
    drafts = [parent, child]

    import networkx as nx
    G = _build_digraph(drafts)
    assert not nx.is_directed_acyclic_graph(G)

    repaired = _detect_and_break_cycles(G, drafts)
    G2 = _build_digraph(repaired)
    assert nx.is_directed_acyclic_graph(G2)


def test_context_path_derived_from_ancestors():
    grandparent = _draft("machine_root", "problem")
    parent = _draft("servo_fault", "sub_problem", parent_id="machine_root")
    child = _draft("low_voltage", "sub_problem", parent_id="servo_fault")

    drafts = _repair_links([grandparent, parent, child])
    G = _build_digraph(drafts)
    by_id = {nd.node_id: nd for nd in drafts}
    paths = _derive_context_paths(G, by_id)

    assert paths["low_voltage"] == [grandparent.title, parent.title]
    assert paths["servo_fault"] == [grandparent.title]
    assert paths["machine_root"] == []


# ============================================================================
# freq_cues aggregation
# ============================================================================

def test_aggregate_freq_cues_empty_manual(tmp_path):
    pages_dir = tmp_path / "ocr_pages" / "empty_manual"
    pages_dir.mkdir(parents=True)
    cues_dir = tmp_path / "frequency_cues"

    with (
        patch("gfta.extraction.freq_cues.PAGES_DIR", pages_dir.parent),
        patch("gfta.extraction.freq_cues.CUES_DIR", cues_dir),
    ):
        result = aggregate_freq_cues("empty_manual")

    assert result["n_cues"] == 0
    assert result["pages_read"] == 0


# ============================================================================
# prior_probability field on FaultNode schema
# ============================================================================

def test_fault_node_has_prior_probability():
    mc = MachineContext(vendor="AXIOM", machine="AR-500/20")
    node = FaultNode(
        node_id="test_prob",
        title="test",
        node_type=NodeType.PROBLEM,
        is_matchable=True,
        depth=1,
        children_ids=["leaf_1"],
        source_document_id="test_manual",
        machine_context=mc,
        prior_probability=0.75,
    )
    assert node.prior_probability == 0.75
    assert "prior_probability" in node.to_qdrant_payload()


def test_prior_probability_bounds():
    mc = MachineContext(vendor="AXIOM", machine="AR-500/20")
    with pytest.raises(ValidationError):
        FaultNode(
            node_id="bad_prob", title="bad", node_type=NodeType.PROBLEM,
            is_matchable=True, depth=1, source_document_id="x",
            machine_context=mc, prior_probability=1.5,
        )

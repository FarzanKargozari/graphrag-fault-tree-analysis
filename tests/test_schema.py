"""Unit tests for the fault-graph schema — proves the invariants hold."""
import pytest
from pydantic import ValidationError
from gfta.schemas import (
    FaultNode, FaultGraph, NodeType, MachineContext,
)


def _mc(vendor="AXIOM", machine="AR-500/20"):
    return MachineContext(vendor=vendor, machine=machine, subsystem="servo")


def _problem(nid="servo_overheat", **kwargs):
    defaults = dict(
        node_id=nid, title="Servo overheat", node_type=NodeType.PROBLEM,
        is_matchable=True, depth=1, source_document_id="axiom_ar500_operator_manual",
        machine_context=_mc(), children_ids=["check_fan"],
    )
    defaults.update(kwargs)
    return FaultNode(**defaults)


def _leaf(nid="check_fan", parent="servo_overheat"):
    return FaultNode(
        node_id=nid, title="Check servo cooling fan", node_type=NodeType.SOLUTION_LEAF,
        is_matchable=False, depth=2, parent_id=parent,
        source_document_id="axiom_ar500_operator_manual", machine_context=_mc(),
    )


# ---- Invariant 1: is_matchable vs node_type ----
def test_problem_must_be_matchable():
    with pytest.raises(ValidationError, match="is_matchable"):
        _problem(is_matchable=False)


def test_leaf_must_not_be_matchable():
    with pytest.raises(ValidationError, match="is_matchable"):
        FaultNode(
            node_id="bad", title="bad leaf", node_type=NodeType.SOLUTION_LEAF,
            is_matchable=True, depth=2, parent_id="x",
            source_document_id="axiom_ar500_operator_manual", machine_context=_mc(),
        )


# ---- Invariant 2: leaf needs parent ----
def test_leaf_without_parent_fails():
    with pytest.raises(ValidationError, match="parent_id"):
        FaultNode(
            node_id="orphan", title="orphan", node_type=NodeType.SOLUTION_LEAF,
            is_matchable=False, depth=2,
            source_document_id="axiom_ar500_operator_manual", machine_context=_mc(),
        )


# ---- Invariant 3: no self-reference ----
def test_self_parent_fails():
    with pytest.raises(ValidationError, match="own parent"):
        _problem(parent_id="servo_overheat")


def test_self_child_fails():
    with pytest.raises(ValidationError, match="children_ids"):
        _problem(children_ids=["servo_overheat", "check_fan"])


# ---- Invariant 4: leaves cannot have children ----
def test_leaf_with_children_fails():
    with pytest.raises(ValidationError, match="must not have children"):
        FaultNode(
            node_id="bad_leaf", title="bad", node_type=NodeType.SOLUTION_LEAF,
            is_matchable=False, depth=2, parent_id="p", children_ids=["c"],
            source_document_id="axiom_ar500_operator_manual", machine_context=_mc(),
        )


# ---- Graph-level: every problem must reach a leaf ----
def test_dead_end_problem_fails():
    with pytest.raises(ValidationError, match="does not reach"):
        FaultGraph(nodes=[_problem(children_ids=[])])


def test_valid_graph_passes():
    g = FaultGraph(nodes=[_problem(), _leaf()])
    report = g.leaf_leak_check()
    assert report["passes_hard_gate"] is True
    assert report["leaf_leak_rate"] == 0.0


def test_duplicate_ids_rejected():
    with pytest.raises(ValidationError, match="Duplicate"):
        FaultGraph(nodes=[_problem(), _problem()])


def test_missing_child_ref_rejected():
    with pytest.raises(ValidationError, match="not found"):
        FaultGraph(nodes=[_problem(children_ids=["ghost_node"])])


# ---- Derived helpers ----
def test_embedding_doc_format():
    n = _problem(
        symptoms=["high temp alarm", "motor stalls"],
        keywords=["servo", "cooling"],
        context_path=["AXIOM AR-500", "Servo System"],
    )
    doc = n.to_embedding_doc()
    assert "Title: Servo overheat" in doc
    assert "Path: AXIOM AR-500 > Servo System" in doc
    assert "Symptoms: high temp alarm; motor stalls" in doc
    assert "Machine: AXIOM AR-500/20" in doc


def test_qdrant_payload_shape():
    n = _problem()
    payload = n.to_qdrant_payload()
    for key in ("node_id", "node_type", "is_matchable", "depth", "vendor", "machine"):
        assert key in payload
    assert payload["is_matchable"] is True
    assert payload["vendor"] == "AXIOM"


def test_graph_summary():
    g = FaultGraph(nodes=[_problem(), _leaf()])
    s = g.summary()
    assert s["total_nodes"] == 2
    assert s["by_vendor"] == {"AXIOM": 2}
    assert s["by_type"]["problem"] == 1
    assert s["by_type"]["solution_leaf"] == 1

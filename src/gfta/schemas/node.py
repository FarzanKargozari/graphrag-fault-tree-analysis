"""Typed fault-graph node schema — the contract for the entire system.

Core invariants (non-negotiable):
  1. is_matchable=True  iff  node_type in {PROBLEM, SUB_PROBLEM}
  2. is_matchable=False iff  node_type in {ROOT, SOLUTION_LEAF}
  3. Every PROBLEM/SUB_PROBLEM must reach >=1 SOLUTION_LEAF (no dead ends)
  4. Every SOLUTION_LEAF must have a parent_id
  5. No self-reference (self-parent / self-child)
  6. node_id is globally unique across ALL source manuals

Multi-document aware: each node carries source_document_id + machine_context,
so a single fault graph can span multiple vendor manuals (AXIOM, Nova, HELIOS, VERTEX, ORION).
"""
from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


# ============================================================================
# Enums
# ============================================================================

class NodeType(str, Enum):
    ROOT = "root"                     # Machine/system top-level (NOT matchable)
    PROBLEM = "problem"               # Top-level fault (matchable)
    SUB_PROBLEM = "sub_problem"       # Intermediate cause (matchable)
    SOLUTION_LEAF = "solution_leaf"   # Concrete action (NEVER matchable)


class EdgeType(str, Enum):
    CAUSES = "CAUSES"
    SUB_FAULT_OF = "SUB_FAULT_OF"
    RESOLVED_BY = "RESOLVED_BY"
    RELATED_TO = "RELATED_TO"
    MANIFESTS_AS = "MANIFESTS_AS"
    AFFECTS = "AFFECTS"


class Severity(str, Enum):
    INFO = "info"
    LOW = "low"
    MEDIUM = "medium"
    HIGH = "high"
    CRITICAL = "critical"


class Specificity(str, Enum):
    """For Phase 4.7 query specificity classifier -> depth window."""
    VAGUE = "vague"                # -> shallow depth (1-2)
    SYMPTOMATIC = "symptomatic"    # -> mid depth (2-3)
    SPECIFIC = "specific"          # -> deepest matchable (3+)


# ============================================================================
# Sub-models
# ============================================================================

class EvidenceSpan(BaseModel):
    """Traceability back to the source PDF (Phase 1 OCR output)."""
    model_config = ConfigDict(extra="forbid")

    source_document_id: str
    page: int = Field(..., ge=1)
    section: Optional[str] = None
    text_snippet: str = Field(..., min_length=1, max_length=2000)


class MachineContext(BaseModel):
    """Which machine/vendor this node belongs to."""
    model_config = ConfigDict(extra="forbid")

    vendor: str                              # "AXIOM", "Nova", "HELIOS", "VERTEX", "ORION"
    machine: str                             # "AR-500/20", "Mill-200", etc.
    subsystem: Optional[str] = None          # "electrical", "hydraulic", "servo"


# ============================================================================
# Core node
# ============================================================================

class FaultNode(BaseModel):
    model_config = ConfigDict(extra="forbid", validate_assignment=True)

    # Identity
    node_id: str = Field(..., pattern=r"^[a-z0-9][a-z0-9_\-]{2,128}$")
    title: str = Field(..., min_length=3, max_length=300)
    description: str = Field(default="", max_length=4000)

    # Typing (core of the whole system)
    node_type: NodeType
    is_matchable: bool
    depth: int = Field(..., ge=0, le=10)

    # Topology
    parent_id: Optional[str] = None
    children_ids: list[str] = Field(default_factory=list)
    solution_ids: list[str] = Field(default_factory=list)
    related_ids: list[str] = Field(default_factory=list)

    # Semantic payload (feeds embedding doc in Phase 4.1)
    symptoms: list[str] = Field(default_factory=list)
    context_path: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)

    # Source attribution (multi-manual support)
    source_document_id: str
    machine_context: MachineContext

    # Quality metadata
    severity: Severity = Severity.MEDIUM
    confidence: float = Field(0.8, ge=0.0, le=1.0)
    prior_probability: float = Field(0.5, ge=0.0, le=1.0)
    evidence: list[EvidenceSpan] = Field(default_factory=list)

    # ---------------- Validators ----------------

    @field_validator("children_ids", "solution_ids", "related_ids")
    @classmethod
    def _dedupe_ids(cls, v: list[str]) -> list[str]:
        seen, out = set(), []
        for x in v:
            if x not in seen:
                seen.add(x); out.append(x)
        return out

    @model_validator(mode="after")
    def _enforce_matchability_rule(self) -> "FaultNode":
        """HARD GATE: is_matchable MUST align with node_type."""
        matchable_types = {NodeType.PROBLEM, NodeType.SUB_PROBLEM}
        expected = self.node_type in matchable_types
        if self.is_matchable != expected:
            raise ValueError(
                f"[{self.node_id}] is_matchable={self.is_matchable} inconsistent "
                f"with node_type={self.node_type.value}. Must be {expected}."
            )
        return self

    @model_validator(mode="after")
    def _no_self_reference(self) -> "FaultNode":
        if self.parent_id == self.node_id:
            raise ValueError(f"[{self.node_id}] cannot be its own parent")
        for field, lst in [("children_ids", self.children_ids),
                           ("solution_ids", self.solution_ids),
                           ("related_ids", self.related_ids)]:
            if self.node_id in lst:
                raise ValueError(f"[{self.node_id}] cannot appear in its own {field}")
        return self

    @model_validator(mode="after")
    def _leaf_has_parent(self) -> "FaultNode":
        if self.node_type == NodeType.SOLUTION_LEAF and not self.parent_id:
            raise ValueError(f"[{self.node_id}] SOLUTION_LEAF must have a parent_id")
        return self

    @model_validator(mode="after")
    def _root_has_no_parent(self) -> "FaultNode":
        if self.node_type == NodeType.ROOT and self.parent_id:
            raise ValueError(f"[{self.node_id}] ROOT must not have a parent_id")
        return self

    @model_validator(mode="after")
    def _leaf_has_no_children(self) -> "FaultNode":
        if self.node_type == NodeType.SOLUTION_LEAF:
            if self.children_ids or self.solution_ids:
                raise ValueError(
                    f"[{self.node_id}] SOLUTION_LEAF must not have children or solutions"
                )
        return self

    # ---------------- Derived helpers ----------------

    def to_embedding_doc(self) -> str:
        """Composite embedding document (Phase 4.1)."""
        parts: list[str] = [f"Title: {self.title}"]
        if self.context_path:
            parts.append(f"Path: {' > '.join(self.context_path)}")
        parts.append(
            f"Machine: {self.machine_context.vendor} {self.machine_context.machine}"
        )
        if self.description:
            parts.append(f"Description: {self.description}")
        if self.symptoms:
            parts.append(f"Symptoms: {'; '.join(self.symptoms)}")
        if self.keywords:
            parts.append(f"Keywords: {', '.join(self.keywords)}")
        if self.evidence:
            parts.append(f"Evidence: {self.evidence[0].text_snippet[:300]}")
        return "\n".join(parts)

    def to_qdrant_payload(self) -> dict:
        """Qdrant point payload (Phase 4.3) - only filterable/displayable fields."""
        return {
            "node_id": self.node_id,
            "node_type": self.node_type.value,
            "is_matchable": self.is_matchable,
            "depth": self.depth,
            "parent_id": self.parent_id,
            "title": self.title,
            "severity": self.severity.value,
            "prior_probability": self.prior_probability,
            "source_document_id": self.source_document_id,
            "vendor": self.machine_context.vendor,
            "machine": self.machine_context.machine,
            "subsystem": self.machine_context.subsystem,
        }


# ============================================================================
# Graph container with structural validation
# ============================================================================

class FaultGraph(BaseModel):
    model_config = ConfigDict(extra="forbid")

    nodes: list[FaultNode]

    @model_validator(mode="after")
    def _structural_checks(self) -> "FaultGraph":
        ids = [n.node_id for n in self.nodes]
        if len(set(ids)) != len(ids):
            dupes = [x for x in set(ids) if ids.count(x) > 1]
            raise ValueError(f"Duplicate node_ids: {dupes}")

        by_id = {n.node_id: n for n in self.nodes}
        errors: list[str] = []

        for n in self.nodes:
            if n.parent_id and n.parent_id not in by_id:
                errors.append(f"[{n.node_id}] parent_id '{n.parent_id}' not found")
            for c in n.children_ids:
                if c not in by_id:
                    errors.append(f"[{n.node_id}] child '{c}' not found")
            for s in n.solution_ids:
                if s not in by_id:
                    errors.append(f"[{n.node_id}] solution '{s}' not found")
            for r in n.related_ids:
                if r not in by_id:
                    errors.append(f"[{n.node_id}] related '{r}' not found")

            if n.node_type in {NodeType.PROBLEM, NodeType.SUB_PROBLEM}:
                if not self._reaches_leaf(n.node_id, by_id, set()):
                    errors.append(
                        f"[{n.node_id}] {n.node_type.value} does not reach any SOLUTION_LEAF"
                    )

            if n.parent_id:
                parent = by_id.get(n.parent_id)
                if parent and n.node_id not in (parent.children_ids + parent.solution_ids):
                    errors.append(
                        f"[{n.node_id}] parent '{n.parent_id}' does not list this node as child/solution"
                    )

        if errors:
            raise ValueError(
                "Structural validation failed:\n  - " + "\n  - ".join(errors)
            )
        return self

    @staticmethod
    def _reaches_leaf(nid: str, by_id: dict, seen: set) -> bool:
        if nid in seen:
            return False
        seen.add(nid)
        node = by_id.get(nid)
        if not node:
            return False
        if node.node_type == NodeType.SOLUTION_LEAF:
            return True
        for c in node.children_ids + node.solution_ids:
            if FaultGraph._reaches_leaf(c, by_id, seen):
                return True
        return False

    # ---------------- Diagnostics ----------------

    def leaf_leak_check(self) -> dict:
        """Hard-gate metric: must be 0% for M2 milestone."""
        leaves = [n for n in self.nodes if n.node_type == NodeType.SOLUTION_LEAF]
        leaky = [n for n in leaves if n.is_matchable]
        return {
            "total_nodes": len(self.nodes),
            "matchable_nodes": sum(1 for n in self.nodes if n.is_matchable),
            "solution_leaves": len(leaves),
            "leaky_leaves": len(leaky),
            "leaf_leak_rate": (len(leaky) / len(leaves)) if leaves else 0.0,
            "passes_hard_gate": len(leaky) == 0,
        }

    def summary(self) -> dict:
        """High-level stats for Phase 3 viz + Phase 6 eval."""
        by_type: dict[str, int] = {}
        by_vendor: dict[str, int] = {}
        depths: list[int] = []
        for n in self.nodes:
            by_type[n.node_type.value] = by_type.get(n.node_type.value, 0) + 1
            v = n.machine_context.vendor
            by_vendor[v] = by_vendor.get(v, 0) + 1
            depths.append(n.depth)
        return {
            "total_nodes": len(self.nodes),
            "by_type": by_type,
            "by_vendor": by_vendor,
            "max_depth": max(depths) if depths else 0,
            "mean_depth": round(sum(depths) / len(depths), 2) if depths else 0,
            **self.leaf_leak_check(),
        }

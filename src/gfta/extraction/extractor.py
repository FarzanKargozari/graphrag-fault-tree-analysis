"""Per-section fault node extraction using Instructor + Cohere."""
from __future__ import annotations

import logging
from typing import Literal, Optional

from pydantic import BaseModel, ConfigDict, Field, model_validator

from gfta.extraction.freq_cues import load_freq_cues
from gfta.extraction.instructor_pool import StructuredPool
from gfta.extraction.prompt import EXTRACTION_SYSTEM, EXTRACTION_USER, build_freq_cues_block
from gfta.ocr.schemas import SectionArtifact

log = logging.getLogger(__name__)

EXTRACTION_MODEL = "command-a-03-2025"
MARKDOWN_CAP = 6000  # chars; keeps prompt within safe token budget
PROB_SUM_TOLERANCE = 0.05  # allow small LLM rounding error before rejecting


class NodeDraft(BaseModel):
    """Intermediate node extracted from one section.

    Stricter than the final FaultNode — validation errors here trigger
    instructor's retry loop, giving the model a chance to self-correct.
    """
    model_config = ConfigDict(extra="ignore")

    node_id: str = Field(..., min_length=3, max_length=128,
                         pattern=r"^[a-z0-9][a-z0-9_\-]{2,127}$")
    title: str = Field(..., min_length=3, max_length=300)
    description: str = Field(default="", max_length=800)
    node_type: Literal["problem", "sub_problem", "solution_leaf"]
    depth: int = Field(1, ge=0, le=10)
    parent_id: Optional[str] = None
    children_ids: list[str] = Field(default_factory=list)
    solution_ids: list[str] = Field(default_factory=list)
    symptoms: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    severity: Literal["info", "low", "medium", "high", "critical"] = "medium"
    confidence: float = Field(0.8, ge=0.0, le=1.0)
    prior_probability: float = Field(0.5, ge=0.0, le=1.0)
    evidence_pages: list[int] = Field(default_factory=list)
    evidence_snippet: str = Field(default="", max_length=400)

    @model_validator(mode="after")
    def _leaf_constraints(self) -> "NodeDraft":
        if self.node_type == "solution_leaf":
            if not self.parent_id:
                raise ValueError(
                    f"[{self.node_id}] solution_leaf must have parent_id set"
                )
            if self.children_ids or self.solution_ids:
                raise ValueError(
                    f"[{self.node_id}] solution_leaf must not have children_ids or solution_ids"
                )
        return self


class SectionExtraction(BaseModel):
    """Result of extracting one section.

    Sibling probability groups must sum to 1.0 (within tolerance).
    Validation errors here are surfaced to instructor's retry loop.
    """
    model_config = ConfigDict(extra="ignore")

    has_fault_content: bool = True
    nodes: list[NodeDraft] = Field(default_factory=list)

    @model_validator(mode="after")
    def _sibling_probs_sum_to_one(self) -> "SectionExtraction":
        if not self.nodes:
            return self

        # Group by parent_id; check each sibling group
        by_parent: dict[Optional[str], list[NodeDraft]] = {}
        for nd in self.nodes:
            if nd.node_type != "solution_leaf":
                by_parent.setdefault(nd.parent_id, []).append(nd)

        errors: list[str] = []
        for parent_id, siblings in by_parent.items():
            if len(siblings) < 2:
                continue
            total = sum(s.prior_probability for s in siblings)
            if abs(total - 1.0) > PROB_SUM_TOLERANCE:
                ids = [s.node_id for s in siblings]
                errors.append(
                    f"Siblings under parent '{parent_id}' sum to {total:.3f} "
                    f"(must be 1.0 ± {PROB_SUM_TOLERANCE}): {ids}"
                )

        if errors:
            raise ValueError(
                "prior_probability sibling groups must sum to 1.0:\n  "
                + "\n  ".join(errors)
            )
        return self


def extract_section(
    section: SectionArtifact,
    doc_meta: dict,
    pool: StructuredPool,
) -> SectionExtraction:
    """Extract fault nodes from a single section artifact.

    doc_meta keys required: vendor, machine, clean_id
    Frequency cues are loaded from disk and injected into the prompt when available.
    """
    cues = load_freq_cues(doc_meta["clean_id"])
    freq_block = build_freq_cues_block(cues)

    user_msg = EXTRACTION_USER.format(
        manual_id=section.manual_id,
        vendor=doc_meta["vendor"],
        machine=doc_meta["machine"],
        section_title=section.title,
        pages=section.pages,
        markdown=section.markdown[:MARKDOWN_CAP],
        freq_cues_block=freq_block,
    )

    result: SectionExtraction = pool.extract(
        model=EXTRACTION_MODEL,
        messages=[
            {"role": "system", "content": EXTRACTION_SYSTEM},
            {"role": "user", "content": user_msg},
        ],
        response_model=SectionExtraction,
    )

    if result.has_fault_content:
        log.info("Section %s → %d nodes", section.section_id, len(result.nodes))
    else:
        log.debug("Section %s: no fault content", section.section_id)

    return result

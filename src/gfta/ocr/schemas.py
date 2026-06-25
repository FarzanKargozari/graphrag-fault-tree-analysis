"""Typed artifacts produced by the OCR pipeline (v2 — bbox-grounded)."""
from __future__ import annotations

from enum import Enum
from typing import Optional
from pydantic import BaseModel, ConfigDict, Field


class ImageType(str, Enum):
    DEVICE_PHOTO   = "device_photo"
    SCHEMATIC      = "schematic"
    WIRING_DIAGRAM = "wiring_diagram"
    HYDRAULIC      = "hydraulic_diagram"
    PNEUMATIC      = "pneumatic_diagram"
    TABLE_IMAGE    = "table_image"
    CHART          = "chart"
    FLOWCHART      = "flowchart"
    SCREENSHOT     = "screenshot_hmi"
    ERROR_CODE     = "error_code_list"
    ICON           = "icon_or_warning"
    DIMENSIONAL    = "dimensional_drawing"
    ASSEMBLY       = "assembly_drawing"
    EXPLODED       = "exploded_view"
    LOGO           = "logo"
    UNKNOWN        = "unknown"


class LayoutBox(BaseModel):
    model_config = ConfigDict(extra="forbid")
    bbox: tuple[float, float, float, float]
    kind: str
    content: str = ""


class TextBlock(BaseModel):
    model_config = ConfigDict(extra="forbid")
    block_id: str
    page: int
    bbox: tuple[float, float, float, float]
    text: str
    role: str = "body"
    source: str = "merged"
    confidence: float = Field(1.0, ge=0.0, le=1.0)


class FigureContentInline(BaseModel):
    """Structured content extracted from inside a figure by recursive OCR."""
    model_config = ConfigDict(extra="forbid")
    figure_type: str = "unknown"
    title_or_caption: str = ""
    summary: str = ""
    labels: list[dict] = Field(default_factory=list)
    inner_tables: list[dict] = Field(default_factory=list)
    key_values: list[dict] = Field(default_factory=list)

    def to_markdown(self) -> str:
        out: list[str] = []
        if self.title_or_caption:
            out.append(f"**{self.title_or_caption}**")
        if self.summary:
            out.append(self.summary)
        if self.key_values:
            out.append("")
            out.append("**Key values:**")
            for kv in self.key_values:
                name = kv.get("name", "")
                value = kv.get("value", "")
                out.append(f"- **{name}:** {value}")

        # Render labels NOT already represented in key_values (so part numbers,
        # callouts, dimension annotations always reach retrieval)
        if self.labels:
            kv_texts = set()
            for kv in self.key_values:
                kv_texts.add((kv.get("name", "") + " " + kv.get("value", "")).strip().lower())
                kv_texts.add(kv.get("value", "").strip().lower())
                kv_texts.add(kv.get("name", "").strip().lower())
            unrepresented = []
            for lbl in self.labels:
                t = (lbl.get("text", "") if isinstance(lbl, dict) else "").strip()
                if not t:
                    continue
                if t.lower() in kv_texts:
                    continue
                unrepresented.append(t)
            if unrepresented:
                out.append("")
                out.append("**Other labels in figure:**")
                for t in unrepresented:
                    out.append(f"- {t}")

        for tbl in self.inner_tables:
            headers = tbl.get("headers") or []
            rows = tbl.get("rows") or []
            if not headers and not rows:
                continue
            out.append("")
            cap = tbl.get("caption")
            if cap:
                out.append(f"**{cap}**")
            if headers:
                out.append("| " + " | ".join(headers) + " |")
                out.append("|" + "|".join(["---"] * len(headers)) + "|")
            for row in rows:
                out.append("| " + " | ".join(row) + " |")
        return "\n".join(out).strip()


class ImageArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    image_id: str
    page: int = Field(..., ge=1)
    bbox: tuple[float, float, float, float]
    path: str
    sha1: str
    width: int
    height: int
    image_type: ImageType = ImageType.UNKNOWN
    caption: str = ""
    context_aware_caption: str = ""
    ocr_text_in_image: str = ""
    relevance_score: float = Field(0.5, ge=0.0, le=1.0)
    sub_regions: list[dict] = Field(default_factory=list)
    figure_content: Optional[FigureContentInline] = None
    metadata: dict = Field(default_factory=dict)


class TableCell(BaseModel):
    model_config = ConfigDict(extra="forbid")
    row: int
    col: int
    text: str
    bbox: Optional[tuple[float, float, float, float]] = None


class TableArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    table_id: str
    page: int = Field(..., ge=1)
    bbox: Optional[tuple[float, float, float, float]] = None
    caption: str = ""
    headers: list[str] = Field(default_factory=list)
    rows: list[list[str]] = Field(default_factory=list)
    cells: list[TableCell] = Field(default_factory=list)
    markdown: str = ""
    n_rows: int = 0
    n_cols: int = 0


class FrequencyCue(BaseModel):
    model_config = ConfigDict(extra="forbid")
    cue_id: str
    page: int
    bbox: Optional[tuple[float, float, float, float]] = None
    text_span: str
    cue_type: str
    weight: float = Field(0.5, ge=0.0, le=1.0)
    context: str = ""


class PageArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")

    manual_id: str
    page: int = Field(..., ge=1)

    pymupdf_text: str = ""
    pymupdf_word_count: int = 0
    dots_mocr_markdown: str = ""
    dots_mocr_layout: list[LayoutBox] = Field(default_factory=list)

    text_blocks: list[TextBlock] = Field(default_factory=list)
    images: list[ImageArtifact] = Field(default_factory=list)
    tables: list[TableArtifact] = Field(default_factory=list)
    frequency_cues: list[FrequencyCue] = Field(default_factory=list)

    reconciled_markdown: str = ""

    reconciliation_trace: dict = Field(default_factory=dict)
    page_image_path: str = ""
    processing_time_s: float = 0.0
    errors: list[str] = Field(default_factory=list)

    def to_markdown_with_frontmatter(self) -> str:
        fm_lines = [
            "---",
            f"manual: {self.manual_id}",
            f"page: {self.page}",
            f"n_text_blocks: {len(self.text_blocks)}",
            f"n_images: {len(self.images)}",
            f"n_tables: {len(self.tables)}",
            f"n_frequency_cues: {len(self.frequency_cues)}",
            "---",
            "",
            "",
        ]
        return "\n".join(fm_lines) + self.reconciled_markdown


class SectionArtifact(BaseModel):
    model_config = ConfigDict(extra="forbid")
    section_id: str
    manual_id: str
    title: str
    level: int = 1
    pages: list[int] = Field(default_factory=list)
    markdown: str = ""
    n_text_blocks: int = 0
    n_images: int = 0
    n_tables: int = 0

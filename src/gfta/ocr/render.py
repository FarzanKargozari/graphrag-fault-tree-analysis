"""Page rendering + raw text extraction (PyMuPDF / fitz)."""
from __future__ import annotations

from pathlib import Path
import fitz


def render_page_png(page: fitz.Page, out_path: Path, dpi: int = 300) -> Path:
    """Render a page as PNG at given DPI; idempotent."""
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        return out_path
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    pix.save(out_path)
    return out_path


def extract_text_layer(page: fitz.Page) -> tuple[str, int]:
    """Return (text, word_count) from the page's text layer (no OCR)."""
    text = page.get_text("text") or ""
    return text, len(text.split())


def page_size(page: fitz.Page) -> tuple[float, float]:
    return float(page.rect.width), float(page.rect.height)

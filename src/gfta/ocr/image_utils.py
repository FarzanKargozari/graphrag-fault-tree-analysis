"""Image sizing helpers for vLLM token-budget management.

The dots.mocr vision encoder uses roughly 1 token per ~28×28 pixel patch.
For a 300 DPI A4 page (~2480×3508 px) that's ~10–14k visual tokens, which
combined with output budget can exceed our --max-model-len.

We provide two strategies:
  - render_at_dpi(): primary render at chosen DPI (default 200 for OCR call,
    300 for persisted PNG)
  - shrink_for_retry(): proportional downscale on retry, used when the model
    returns a context-length 400.
"""
from __future__ import annotations

import io
import math
from pathlib import Path

import fitz
from PIL import Image


# Empirically calibrated: dots.mocr ~1 vision token per 784 px²  (28×28 patch)
PIXELS_PER_VISION_TOKEN = 784
# Safety budget: input image alone should not exceed ~75% of total context
DEFAULT_MAX_VISION_TOKENS = 12000


def estimate_vision_tokens(width: int, height: int) -> int:
    return int((width * height) / PIXELS_PER_VISION_TOKEN)


def render_page_for_ocr(page: fitz.Page, dpi: int = 200) -> bytes:
    """Render a fitz page directly to PNG bytes at given DPI (no disk write)."""
    pix = page.get_pixmap(dpi=dpi, alpha=False)
    return pix.tobytes("png")


def fit_to_token_budget(
    image_bytes: bytes,
    max_vision_tokens: int = DEFAULT_MAX_VISION_TOKENS,
) -> bytes:
    """Resize PNG bytes if estimated vision tokens exceed budget.

    Preserves aspect ratio. Returns bytes (re-encoded PNG).
    """
    img = Image.open(io.BytesIO(image_bytes))
    w, h = img.size
    est = estimate_vision_tokens(w, h)
    if est <= max_vision_tokens:
        return image_bytes

    # Scale factor to hit the budget (with 5% safety margin)
    target_tokens = int(max_vision_tokens * 0.95)
    scale = math.sqrt(target_tokens / est)
    new_w, new_h = max(1, int(w * scale)), max(1, int(h * scale))
    img = img.resize((new_w, new_h), Image.LANCZOS)
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def shrink_for_retry(image_bytes: bytes, factor: float = 0.75) -> bytes:
    """Proportionally downscale by `factor` (used after a 400 response)."""
    img = Image.open(io.BytesIO(image_bytes))
    w, h = img.size
    new_w, new_h = max(1, int(w * factor)), max(1, int(h * factor))
    img = img.resize((new_w, new_h), Image.LANCZOS)
    if img.mode != "RGB":
        img = img.convert("RGB")
    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()

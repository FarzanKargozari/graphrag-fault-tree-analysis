"""CLI: estimate vision-token cost for a page, with current image-sizing strategy."""
import argparse, json
from pathlib import Path
import fitz
from PIL import Image
import io

from gfta.ocr.image_utils import (
    render_page_for_ocr, estimate_vision_tokens, fit_to_token_budget,
)

ROOT = Path(__file__).resolve().parents[3]
MANIFEST_PATH = ROOT / "data/processed/manifest.json"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--manual", required=True)
    ap.add_argument("--page",   type=int, required=True)
    ap.add_argument("--dpi",    type=int, default=200)
    args = ap.parse_args()

    manifest = json.loads(MANIFEST_PATH.read_text())
    doc_entry = next(d for d in manifest["documents"] if d["clean_id"] == args.manual)
    pdf = fitz.open(ROOT / doc_entry["source_path"])
    page = pdf[args.page - 1]

    raw = render_page_for_ocr(page, dpi=args.dpi)
    img = Image.open(io.BytesIO(raw))
    tok_raw = estimate_vision_tokens(*img.size)

    fitted = fit_to_token_budget(raw)
    img_f = Image.open(io.BytesIO(fitted))
    tok_fit = estimate_vision_tokens(*img_f.size)

    print(f"Manual: {args.manual}  Page: {args.page}  DPI: {args.dpi}")
    print(f"Raw:    {img.size}  ~{tok_raw:,} vision tokens")
    print(f"Fitted: {img_f.size}  ~{tok_fit:,} vision tokens (after fit_to_token_budget)")
    print(f"Available output budget at 24576 ctx: ~{24576 - tok_fit - 200:,} tokens")
    pdf.close()


if __name__ == "__main__":
    main()

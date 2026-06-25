"""Smoke test for Milestone M0.
Run: uv run python -m gfta.pipeline.smoke
"""
from __future__ import annotations
import os
import sys
from pathlib import Path
from dotenv import load_dotenv

load_dotenv()


def check(label: str, ok: bool, detail: str = "") -> bool:
    mark = "OK " if ok else "XX "
    print(f"{mark} {label}" + (f" - {detail}" if detail else ""))
    return ok


def main() -> int:
    print("=== GraphRAG Smoke Test (M0) ===\n")
    ok = True
    ok &= check("Python >= 3.11", sys.version_info >= (3, 11), sys.version.split()[0])

    for key in ("COHERE_API_KEY", "QDRANT_URL"):
        ok &= check(f"env: {key}", bool(os.getenv(key)))

    raw = Path(os.getenv("DATA_RAW_DIR", "./data/raw"))
    pdfs = list(raw.glob("*.pdf"))
    ok &= check("PDFs in data/raw", len(pdfs) > 0, f"{len(pdfs)} file(s)")

    for mod in ("fitz", "cv2", "qdrant_client", "networkx", "plotly",
                "pydantic", "cohere", "langgraph", "datasets", "huggingface_hub"):
        try:
            __import__(mod)
            check(f"import {mod}", True)
        except ImportError as e:
            ok &= check(f"import {mod}", False, str(e))

    # Project rule: matplotlib is BANNED (use plotly)
    try:
        import matplotlib  # noqa: F401
        ok &= check("matplotlib NOT installed (project rule)", False,
                    "matplotlib found - remove it, use plotly only")
    except ImportError:
        check("matplotlib NOT installed (project rule)", True)

    try:
        from qdrant_client import QdrantClient
        client = QdrantClient(url=os.getenv("QDRANT_URL", "http://localhost:6333"))
        cols = client.get_collections()
        check("Qdrant reachable", True, f"{len(cols.collections)} collection(s)")
    except Exception as e:
        ok &= check("Qdrant reachable", False, str(e))

    print("\n" + ("M0 PASSED - env OK" if ok else "M0 FAILED - fix XX above"))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())

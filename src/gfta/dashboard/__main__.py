"""Run the dashboard server.

    uv run python -m gfta.dashboard            # default :8050
    uv run python -m gfta.dashboard --port 9000
"""
from __future__ import annotations

import argparse
import logging

import uvicorn


def main() -> None:
    ap = argparse.ArgumentParser(description="GraphRAG Fault Tree Analysis dashboard server")
    ap.add_argument("--host", default="0.0.0.0")
    ap.add_argument("--port", type=int, default=8050)
    ap.add_argument("--reload", action="store_true", help="auto-reload (dev)")
    args = ap.parse_args()

    logging.basicConfig(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )

    if args.reload:
        uvicorn.run("gfta.dashboard.app:app", host=args.host, port=args.port, reload=True)
    else:
        uvicorn.run("gfta.dashboard.app:app", host=args.host, port=args.port)


if __name__ == "__main__":
    main()

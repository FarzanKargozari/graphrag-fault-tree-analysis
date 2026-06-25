"""Phase 7 — Interactive dashboard.

FastAPI backend that wraps the existing agent / retrieval / fault-graph pipeline
in-process and serves the React frontend (built into ``frontend/dist``).

Run:
    uv run python -m gfta.dashboard        # serve built frontend + API
    make dashboard-api                         # API only, with --reload (dev)
"""

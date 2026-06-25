"""FastAPI application: /api/* routes + static React build (SPA fallback)."""
from __future__ import annotations

import logging

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from gfta.dashboard import deps
from gfta.dashboard.routers import graph, overview, pdf, playground, session

log = logging.getLogger(__name__)


def create_app() -> FastAPI:
    app = FastAPI(title="GraphRAG Fault Tree Analysis", version="0.7.0",
                  description="GraphRAG Fault Tree Analysis — interactive fault-graph dashboard")

    # Permissive CORS so `vite dev` (port 5173) can call the API in development.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    for r in (overview.router, graph.router, pdf.router, session.router, playground.router):
        app.include_router(r, prefix="/api")

    @app.get("/api/health")
    def health():
        return {"status": "ok", "service": "graphrag-fault-tree-analysis-dashboard"}

    # ── Static frontend (only if built) ──────────────────────────────────────
    dist = deps.FRONTEND_DIST
    if dist.exists():
        assets = dist / "assets"
        if assets.exists():
            app.mount("/assets", StaticFiles(directory=str(assets)), name="assets")
        index = dist / "index.html"

        @app.get("/{full_path:path}")
        def spa(full_path: str):
            if full_path.startswith("api/"):
                raise HTTPException(status_code=404, detail="unknown API route")
            target = dist / full_path
            if target.is_file():
                return FileResponse(str(target))
            return FileResponse(str(index))
    else:
        log.warning("frontend build not found at %s — API-only mode", dist)

    return app


app = create_app()

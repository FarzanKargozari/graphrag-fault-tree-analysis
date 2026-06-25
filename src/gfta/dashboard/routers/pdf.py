"""PDF grounding routes: node → evidence regions, and raw page renders."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse

from gfta.dashboard.services import pdf_service

router = APIRouter(tags=["pdf"])


@router.get("/nodes/{node_id}/pdf")
def node_pdf(node_id: str):
    result = pdf_service.node_pdf(node_id)
    if result is None:
        raise HTTPException(status_code=404, detail=f"node '{node_id}' not found")
    return result


@router.get("/pdf/{doc}/page/{page}.png")
def page_png(doc: str, page: int):
    path = pdf_service.page_image_path(doc, page)
    if path is None:
        raise HTTPException(status_code=404, detail="page render not found")
    return FileResponse(str(path), media_type="image/png")

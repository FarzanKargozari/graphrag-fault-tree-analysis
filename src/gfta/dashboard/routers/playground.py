"""Raw retrieval inspector route (tunable params for the playground)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from gfta.dashboard.services import retrieval_service

router = APIRouter(tags=["playground"])


class RetrieveReq(BaseModel):
    query: str = Field(..., min_length=1)
    vendor: str | None = None
    top_k: int = Field(40, ge=1, le=200)
    rerank_top_n: int = Field(5, ge=1, le=50)
    hyde: bool = False


def _cohere_exhausted():
    from gfta.ocr.cohere_pool import CohereExhaustedError

    return CohereExhaustedError


@router.post("/retrieve")
def retrieve_endpoint(req: RetrieveReq):
    try:
        return retrieval_service.run_retrieval(
            req.query, req.vendor, req.top_k, req.rerank_top_n, req.hyde
        )
    except _cohere_exhausted() as exc:
        raise HTTPException(status_code=503, detail=f"Cohere keys exhausted: {exc}") from exc

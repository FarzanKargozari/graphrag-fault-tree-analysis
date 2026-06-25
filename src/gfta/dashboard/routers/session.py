"""Agent chat session routes (Mode A / Mode B fault diagnosis)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from gfta.dashboard.services import session_service

router = APIRouter(tags=["session"])


class NewSessionReq(BaseModel):
    vendor: str | None = None


class MessageReq(BaseModel):
    text: str
    vendor: str | None = None


def _cohere_exhausted():
    # Imported lazily so the router loads even if ocr deps shift.
    from gfta.ocr.cohere_pool import CohereExhaustedError

    return CohereExhaustedError


@router.post("/session")
def create_session(req: NewSessionReq):
    return {"thread_id": session_service.new_session(), "vendor": req.vendor}


@router.post("/session/{thread_id}/message")
def post_message(thread_id: str, req: MessageReq):
    try:
        return session_service.send_message(thread_id, req.text, req.vendor)
    except _cohere_exhausted() as exc:
        raise HTTPException(status_code=503, detail=f"Cohere keys exhausted: {exc}") from exc


@router.get("/session/{thread_id}")
def get_session(thread_id: str):
    state = session_service.get_session(thread_id)
    if state is None:
        raise HTTPException(status_code=404, detail="session not found")
    return state

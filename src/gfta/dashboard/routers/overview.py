"""Overview / management home route."""
from __future__ import annotations

from fastapi import APIRouter

from gfta.dashboard.services import eval_service

router = APIRouter(tags=["overview"])


@router.get("/overview")
def get_overview():
    return eval_service.overview()

"""Fault-graph data routes."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from gfta.dashboard.services import graph_service

router = APIRouter(tags=["graph"])


@router.get("/graphs")
def list_graphs():
    return graph_service.list_graphs()


@router.get("/graphs/{graph_id}/search")
def search(graph_id: str, q: str = Query(..., min_length=1)):
    try:
        return graph_service.search_nodes(graph_id, q)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"graph '{graph_id}' not found") from exc


@router.get("/graphs/{graph_id}")
def get_graph(graph_id: str):
    try:
        return graph_service.get_graph_data(graph_id)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=f"graph '{graph_id}' not found") from exc


@router.get("/nodes/{node_id}")
def get_node(node_id: str):
    node = graph_service.get_node(node_id)
    if node is None:
        raise HTTPException(status_code=404, detail=f"node '{node_id}' not found")
    return node

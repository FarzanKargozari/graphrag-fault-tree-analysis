"""ANN search: embed query → Qdrant vector search → list[SearchHit]."""
from __future__ import annotations

import logging
from typing import Optional

from qdrant_client import QdrantClient
from qdrant_client.http.models import FieldCondition, Filter, MatchValue, Range

from gfta.indexing.collection import COLLECTION_NAME
from gfta.ocr.cohere_pool import CohereKeyPool
from gfta.retrieval.schemas import SearchHit

log = logging.getLogger(__name__)

_EMBED_MODEL = "embed-v4.0"


def search(
    query: str,
    pool: CohereKeyPool,
    client: QdrantClient,
    *,
    top_k: int = 20,
    vendor: Optional[str] = None,
    min_depth: Optional[int] = None,
    max_depth: Optional[int] = None,
    collection: str = COLLECTION_NAME,
) -> list[SearchHit]:
    """Embed query with search_query input type + ANN search. Always filters is_matchable=True."""
    vectors = pool.embed(texts=[query], model=_EMBED_MODEL, input_type="search_query")
    q_vec = vectors[0]

    must: list = [FieldCondition(key="is_matchable", match=MatchValue(value=True))]
    if vendor:
        must.append(FieldCondition(key="vendor", match=MatchValue(value=vendor)))
    if min_depth is not None or max_depth is not None:
        range_kwargs: dict = {}
        if min_depth is not None:
            range_kwargs["gte"] = min_depth
        if max_depth is not None:
            range_kwargs["lte"] = max_depth
        must.append(FieldCondition(key="depth", range=Range(**range_kwargs)))

    response = client.query_points(
        collection_name=collection,
        query=q_vec,
        query_filter=Filter(must=must),
        limit=top_k,
        with_payload=True,
    )

    hits = [
        SearchHit(node_id=r.payload["node_id"], payload=r.payload, ann_score=r.score)
        for r in response.points
    ]
    top = hits[0].ann_score if hits else 0.0
    log.info("ANN → %d hits, top score=%.3f", len(hits), top)
    return hits

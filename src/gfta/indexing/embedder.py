"""Embed FaultNode objects using Cohere Embed v4 via the key pool."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from gfta.schemas.node import FaultNode
    from gfta.ocr.cohere_pool import CohereKeyPool

log = logging.getLogger(__name__)

_EMBED_BATCH_SIZE = 96  # Cohere embed API limit per call


def embed_nodes(
    nodes: list["FaultNode"],
    pool: "CohereKeyPool",
    model: str = "embed-v4.0",
    input_type: str = "search_document",
) -> list[list[float]]:
    """Return one embedding vector per node, in the same order as `nodes`."""
    texts = [n.to_embedding_doc() for n in nodes]
    all_vectors: list[list[float]] = []

    for batch_start in range(0, len(texts), _EMBED_BATCH_SIZE):
        batch = texts[batch_start : batch_start + _EMBED_BATCH_SIZE]
        log.info(
            "Embedding batch %d–%d / %d",
            batch_start + 1,
            batch_start + len(batch),
            len(texts),
        )
        vectors = pool.embed(texts=batch, model=model, input_type=input_type)
        all_vectors.extend(vectors)

    return all_vectors

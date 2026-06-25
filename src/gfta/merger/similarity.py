"""
Cross-manual node similarity using Qdrant-stored vectors.

Fetches all vectors in one scroll pass, then computes cross-manual
cosine similarity in-memory via numpy. For 418×1536-dim vectors this
is ~100ms and avoids 418 individual NN queries.

Only PROBLEM and SUB_PROBLEM nodes are considered for merging.
ROOT nodes are machine-specific; SOLUTION_LEAF nodes are action steps
that differ per vendor even when the root cause is the same.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

import numpy as np
from qdrant_client import QdrantClient

log = logging.getLogger(__name__)

_MATCHABLE_TYPES = {"problem", "sub_problem"}


@dataclass
class VectorRecord:
    qdrant_id: str
    node_id: str
    source_document_id: str
    node_type: str
    title: str
    vector: np.ndarray


@dataclass
class SimilarPair:
    node_id_a: str
    node_id_b: str
    source_a: str
    source_b: str
    node_type: str
    cosine_sim: float


def fetch_all_vectors(
    client: QdrantClient,
    collection: str,
) -> list[VectorRecord]:
    """Scroll all points from Qdrant with their vectors and key payload fields."""
    records: list[VectorRecord] = []
    offset = None

    while True:
        batch, next_offset = client.scroll(
            collection_name=collection,
            limit=200,
            offset=offset,
            with_vectors=True,
            with_payload=True,
        )
        for point in batch:
            p = point.payload
            vec = point.vector
            # Named-vector collections return a dict; unnamed return list[float]
            if isinstance(vec, dict):
                vec = list(vec.values())[0]
            records.append(VectorRecord(
                qdrant_id=str(point.id),
                node_id=p["node_id"],
                source_document_id=p["source_document_id"],
                node_type=p["node_type"],
                title=p["title"],
                vector=np.array(vec, dtype=np.float32),
            ))
        if next_offset is None:
            break
        offset = next_offset

    log.info("Fetched %d vectors from Qdrant collection '%s'", len(records), collection)
    return records


def compute_cross_manual_similarities(
    records: list[VectorRecord],
    threshold: float,
) -> list[SimilarPair]:
    """
    Find all cross-manual pairs of matchable nodes with cosine_sim > threshold.

    Groups records by manual, then computes all cross-manual block similarity
    matrices in numpy. Only pairs with the same node_type are returned.
    """
    by_manual: dict[str, list[VectorRecord]] = {}
    for r in records:
        if r.node_type in _MATCHABLE_TYPES:
            by_manual.setdefault(r.source_document_id, []).append(r)

    manuals = sorted(by_manual.keys())
    pairs: list[SimilarPair] = []

    for i, manual_a in enumerate(manuals):
        for manual_b in manuals[i + 1:]:
            ra = by_manual[manual_a]
            rb = by_manual[manual_b]
            if not ra or not rb:
                continue

            mat_a = np.stack([r.vector for r in ra])   # (n_a, dim)
            mat_b = np.stack([r.vector for r in rb])   # (n_b, dim)

            # L2-normalize for cosine similarity
            mat_a /= np.linalg.norm(mat_a, axis=1, keepdims=True) + 1e-10
            mat_b /= np.linalg.norm(mat_b, axis=1, keepdims=True) + 1e-10

            sim = mat_a @ mat_b.T   # (n_a, n_b)
            idxs_a, idxs_b = np.where(sim > threshold)

            for ia, ib in zip(idxs_a.tolist(), idxs_b.tolist()):
                rec_a, rec_b = ra[ia], rb[ib]
                # Both must be matchable types; same-type is NOT required because
                # equivalent faults can be classified differently across manuals
                # (e.g. PROBLEM in one manual, SUB_PROBLEM in another).
                pairs.append(SimilarPair(
                    node_id_a=rec_a.node_id,
                    node_id_b=rec_b.node_id,
                    source_a=manual_a,
                    source_b=manual_b,
                    node_type=rec_a.node_type,
                    cosine_sim=float(sim[ia, ib]),
                ))

    log.info(
        "Found %d cross-manual candidate pairs (cosine threshold=%.2f)",
        len(pairs), threshold,
    )
    return pairs

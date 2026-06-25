"""Qdrant collection setup for fault_nodes."""
from __future__ import annotations

import logging

from qdrant_client import QdrantClient
from qdrant_client.http.models import (
    Distance,
    PayloadSchemaType,
    VectorParams,
)

log = logging.getLogger(__name__)

COLLECTION_NAME = "fault_nodes"
VECTOR_SIZE = 1536  # Cohere embed-v4.0 output dimension
DISTANCE = Distance.COSINE

# Payload fields to index for fast filtering
_PAYLOAD_INDEXES: list[tuple[str, PayloadSchemaType]] = [
    ("node_type",           PayloadSchemaType.KEYWORD),
    ("source_document_id",  PayloadSchemaType.KEYWORD),
    ("vendor",              PayloadSchemaType.KEYWORD),
    ("machine",             PayloadSchemaType.KEYWORD),
    ("is_matchable",        PayloadSchemaType.BOOL),
    ("depth",               PayloadSchemaType.INTEGER),
]


def ensure_collection(client: QdrantClient, collection_name: str = COLLECTION_NAME) -> None:
    """Create collection + payload indexes if they don't exist. No-op if already present."""
    existing = {c.name for c in client.get_collections().collections}
    if collection_name not in existing:
        client.create_collection(
            collection_name=collection_name,
            vectors_config=VectorParams(size=VECTOR_SIZE, distance=DISTANCE),
        )
        log.info("Created Qdrant collection '%s' (dim=%d, %s)", collection_name, VECTOR_SIZE, DISTANCE)
    else:
        log.info("Collection '%s' already exists — skipping creation", collection_name)

    for field_name, schema_type in _PAYLOAD_INDEXES:
        client.create_payload_index(
            collection_name=collection_name,
            field_name=field_name,
            field_schema=schema_type,
        )

    log.info("Payload indexes ensured on '%s'", collection_name)

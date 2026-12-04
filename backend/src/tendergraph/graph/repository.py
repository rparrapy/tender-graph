"""Enrichment batches: the one write path for document knowledge after the historical import (PRD 5.1).

Batches may add document sections, requirements and the entities they need, and may add embeddings to tenders.
They can never change official OCDS fields.
"""

from __future__ import annotations

from pydantic import BaseModel, Field

from tendergraph.graph.client import GraphClient
from tendergraph.graph.schema import LABELS, label_of

ENRICHMENT_LABELS = {"Document", "DocumentSection", "Requirement", "Capability", "Certification", "Brand", "Tender"}
ALLOWED_REL_TYPES = {"HAS_SECTION", "STATES", "REQUIRES_CAPABILITY", "REQUIRES_CERTIFICATION", "REQUIRES_BRAND"}
DOCUMENT_FIELDS = {"processed", "processing_error", "content_hash", "parsed_kind", "section_count", "processed_at",
                   "updated_at", "is_pliego"}


class BatchNode(BaseModel):
    label: str
    id: str
    props: dict = Field(default_factory=dict)
    embedding: list[float] | None = None


class BatchRel(BaseModel):
    type: str
    start: str
    end: str
    props: dict = Field(default_factory=dict)


class IngestionBatch(BaseModel):
    nodes: list[BatchNode] = Field(default_factory=list)
    relationships: list[BatchRel] = Field(default_factory=list)
    replace_children_of: list[str] = Field(default_factory=list)


def validate_batch(batch: IngestionBatch) -> None:
    for n in batch.nodes:
        if n.label not in ENRICHMENT_LABELS or n.label not in LABELS:
            raise ValueError(f"Label {n.label} cannot be written by an ingestion batch")
        if label_of(n.id) != n.label:
            raise ValueError(f"Id {n.id} does not belong to label {n.label}")
        if n.label == "Tender" and set(n.props) - {"embedding_model"}:
            raise ValueError("Batches may only add embeddings to Tender nodes, never change official fields")
        if n.label == "Document" and set(n.props) - DOCUMENT_FIELDS:
            raise ValueError("Batches may only set processing fields on Document nodes")
    for r in batch.relationships:
        if r.type not in ALLOWED_REL_TYPES:
            raise ValueError(f"Relationship type {r.type} cannot be written by an ingestion batch")


def apply_batch(db: GraphClient, batch: IngestionBatch, dims: int) -> dict:
    validate_batch(batch)
    stmts: list[tuple[str, dict]] = []
    for doc_id in batch.replace_children_of:
        stmts.append(("MATCH (:Document {id: $id})-[:HAS_SECTION]->(s:DocumentSection) "
                      "OPTIONAL MATCH (s)-[:STATES]->(r:Requirement) DETACH DELETE s, r", {"id": doc_id}))
    for n in batch.nodes:
        if n.label in ("Tender", "Document"):  # existing official nodes: update only, never create
            stmts.append((f"MATCH (x:{n.label} {{id: $id}}) SET x += $props", {"id": n.id, "props": n.props}))
        else:
            stmts.append((f"MERGE (x:{n.label} {{id: $id}}) SET x += $props", {"id": n.id, "props": n.props}))
        if n.embedding is not None:
            if len(n.embedding) != dims:
                raise ValueError(f"Embedding for {n.id} has {len(n.embedding)} dimensions, expected {dims}")
            stmts.append((f"MATCH (x:{n.label} {{id: $id}}) SET x.embedding = vector($v, {dims}, FLOAT32)",
                          {"id": n.id, "v": n.embedding}))
    for r in batch.relationships:
        stmts.append((f"MATCH (a:{label_of(r.start)} {{id: $s}}), (b:{label_of(r.end)} {{id: $e}}) "
                      f"MERGE (a)-[x:{r.type}]->(b) SET x += $props", {"s": r.start, "e": r.end, "props": r.props}))
    db.write(stmts)
    return {"nodes": len(batch.nodes), "relationships": len(batch.relationships),
            "replaced_documents": len(batch.replace_children_of)}

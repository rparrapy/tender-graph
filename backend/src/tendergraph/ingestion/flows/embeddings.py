"""`embedding_enrichment` flow (PRD 8.3): bring every vector up to date with the configured embedding model.

The historical and document flows embed what they write. This flow recomputes the embeddings whose source text or
model changed since: each node stores `embedding_hash` = sha1(model|text) and `embedding_model`, and a node is
re-embedded when its stored hash differs from the current one. Tender embeddings cover the title, description and
item descriptions. Vectors are cached by the same hash, so unchanged text is never sent to the provider again.

    uv run python -m tendergraph.ingestion.flows.embeddings [--label Tender] [--force]

Stop the API first: a file store allows one writer.
"""

from __future__ import annotations

import argparse

from prefect import flow, task
from prefect.cache_policies import NO_CACHE

from tendergraph.config import get_settings
from tendergraph.extraction.embeddings import (
    EmbeddingCache,
    get_embedder,
    requirement_text,
    section_text,
    tender_text,
)
from tendergraph.graph.client import GraphClient

SOURCES = {
    "Tender": ("n.title AS a, n.description AS b, n.item_text AS c", lambda r: tender_text(r["a"], r["b"], r["c"])),
    "DocumentSection": ("n.title AS a, n.text AS b", lambda r: section_text(r["a"], r["b"])),
    "Requirement": ("n.description AS a, n.source_text AS b", lambda r: requirement_text(r["a"], r["b"])),
}
BATCH = 256


@task(cache_policy=NO_CACHE)
def enrich_label(db: GraphClient, label: str, force: bool) -> dict:
    emb = get_embedder()
    cache = EmbeddingCache(get_settings().data_dir / "staging" / "embedding_cache.jsonl")
    fields, text_of = SOURCES[label]
    rows = db.query(f"MATCH (n:{label}) RETURN n.id AS id, n.embedding_hash AS h, n.embedding IS NULL AS missing, {fields}")
    stale = []
    for r in rows:
        text = text_of(r)
        key = EmbeddingCache.key(emb.model, text)
        if force or r["missing"] or r["h"] != key:
            stale.append((r["id"], text, key))
    for i in range(0, len(stale), BATCH):
        chunk = stale[i:i + BATCH]
        vecs = emb.embed([t for _, t, _ in chunk], cache)
        db.write([(f"MATCH (n:{label} {{id: $id}}) SET n.embedding = vector($v, {emb.dims}, FLOAT32), "
                   "n.embedding_hash = $h, n.embedding_model = $m", {"id": nid, "v": v, "h": key, "m": emb.model})
                  for (nid, _, key), v in zip(chunk, vecs, strict=True)])
    return {"label": label, "nodes": len(rows), "re_embedded": len(stale)}


@flow(name="embedding_enrichment", log_prints=True)
def embedding_enrichment(labels: list[str] | None = None, force: bool = False) -> list[dict]:
    s = get_settings()
    db = GraphClient(s.relate_db_path)
    try:
        out = [enrich_label(db, label, force) for label in labels or list(SOURCES)]
    finally:
        db.close()
    print(out)
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", action="append", choices=list(SOURCES))
    ap.add_argument("--force", action="store_true", help="re-embed every node, not only stale ones")
    a = ap.parse_args()
    embedding_enrichment(a.label, a.force)

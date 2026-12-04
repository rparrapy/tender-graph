"""`document_ingestion` flow (PRD 8.2): pliegos -> sections -> requirements -> embeddings -> graph.

Writes go through one supported mechanism: directly to the store when no API holds it (`--direct`), otherwise as
token-protected batches to the API's internal endpoint (PRD 5.1). One failing document never fails the flow; its
error is recorded on the Document node.
"""

from __future__ import annotations

import argparse
import asyncio
from datetime import UTC, datetime

import httpx
from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE

from tendergraph.config import get_settings
from tendergraph.extraction.documents import DocumentError, Section, content_hash, fetch, parse
from tendergraph.extraction.embeddings import (
    EmbeddingCache,
    get_embedder,
    requirement_text,
    section_text,
)
from tendergraph.extraction.requirements import RequirementExtractor
from tendergraph.graph.repository import BatchNode, BatchRel, IngestionBatch, apply_batch
from tendergraph.llm import build_model, model_name
from tendergraph.services.company import entity_id

KIND = {"capability": ("Capability", "REQUIRES_CAPABILITY"), "certification": ("Certification", "REQUIRES_CERTIFICATION"),
        "brand": ("Brand", "REQUIRES_BRAND")}
DISCOVER = """
MATCH (t:Tender)-[:HAS_DOCUMENT]->(d:Document)
WHERE d.is_pliego AND d.format = 'application/json' AND ($ocids IS NULL OR t.ocid IN $ocids)
  AND ($force OR NOT coalesce(d.processed, false))
RETURN d.id AS id, d.url AS url, d.content_hash AS content_hash, t.ocid AS ocid, t.title AS title
ORDER BY CASE t.status WHEN 'active' THEN 0 ELSE 1 END, t.date_published DESC LIMIT $n
"""


def _now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


@task(cache_policy=NO_CACHE)
def discover(n: int, ocids: list[str] | None, force: bool) -> list[dict]:
    """Electronic pliego JSON documents, open tenders first. The PDF rendering of the same pliego is skipped."""
    from tendergraph.graph.client import GraphClient

    db = GraphClient(get_settings().relate_db_path, read_only=True)
    try:
        return db.query(DISCOVER, {"n": n, "ocids": ocids, "force": force})
    finally:
        db.close()


def build_batch(doc: dict, kind: str, digest: str, sections: list[Section], extracted: dict[int, list[dict]],
                section_vecs: list[list[float]], req_vecs: dict[tuple[int, int], list[float]], method: str) -> IngestionBatch:
    ocid, did = doc["ocid"], doc["id"]
    suffix = did.removeprefix(f"document:{ocid}:")
    nodes = [BatchNode(label="Document", id=did, props={
        "processed": True, "processing_error": None, "content_hash": digest, "parsed_kind": kind,
        "section_count": len(sections), "processed_at": _now(), "updated_at": _now()})]
    rels: list[BatchRel] = []
    code = 0
    for s, vec in zip(sections, section_vecs, strict=True):
        sid = f"section:{ocid}:{suffix}:{s.position}"
        nodes.append(BatchNode(label="DocumentSection", id=sid, embedding=vec, props={
            "ocid": ocid, "title": s.title, "group": s.group, "position": s.position, "anchor": s.anchor, "page": s.page,
            "text": s.text, "source_url": doc["url"], "source_type": "document_extraction", "created_at": _now()}))
        rels.append(BatchRel(type="HAS_SECTION", start=did, end=sid))
        for j, r in enumerate(extracted.get(s.position, [])):
            code += 1
            rid = f"requirement:{ocid}:{suffix}:{code}"
            props = {k: r[k] for k in ("category", "description", "source_text", "obligation", "threshold", "unit",
                                       "lot_or_item", "confidence")}
            nodes.append(BatchNode(label="Requirement", id=rid, embedding=req_vecs[(s.position, j)], props={
                **props, "ocid": ocid, "requirement_code": f"R{code}", "verification_status": "extracted",
                "extraction_method": method, "source_url": doc["url"], "source_type": "document_extraction",
                "created_at": _now()}))
            rels.append(BatchRel(type="STATES", start=sid, end=rid))
            for e in r["entities"]:
                label, rtype = KIND[e["kind"]]
                eid = entity_id(e["kind"], e["name"])
                nodes.append(BatchNode(label=label, id=eid, props={"name": e["name"], "kind": e["kind"]}))
                rels.append(BatchRel(type=rtype, start=rid, end=eid))
    return IngestionBatch(nodes=nodes, relationships=rels, replace_children_of=[did])


def failure_batch(doc: dict, error: str) -> IngestionBatch:
    return IngestionBatch(nodes=[BatchNode(label="Document", id=doc["id"], props={
        "processed": False, "processing_error": error[:300], "updated_at": _now()})])


class Writer:
    """Persists batches directly (store not held by the API) or through the internal API endpoint."""

    def __init__(self, direct: bool):
        s = get_settings()
        self.dims = s.embedding_dimensions
        self.db = None
        if direct:
            from tendergraph.graph.client import GraphClient

            self.db = GraphClient(s.relate_db_path)
        elif not s.internal_ingestion_token:
            raise RuntimeError("Set INTERNAL_INGESTION_TOKEN to write through the API, or pass --direct")
        self.url = f"{s.api_internal_url.rstrip('/')}/internal/ingestion/batches"
        self.headers = {"Authorization": f"Bearer {s.internal_ingestion_token}"}

    async def write(self, batch: IngestionBatch) -> None:
        if self.db is not None:
            await asyncio.to_thread(apply_batch, self.db, batch, self.dims)
            return
        async with httpx.AsyncClient(timeout=120) as c:
            r = await c.post(self.url, json=batch.model_dump(), headers=self.headers)
            r.raise_for_status()

    def close(self) -> None:
        if self.db is not None:
            self.db.close()


@task(cache_policy=NO_CACHE)
async def process_documents(docs: list[dict], direct: bool, force: bool) -> dict:
    log = get_run_logger()
    s = get_settings()
    model = build_model(s)
    if model is None:
        raise RuntimeError("Requirement extraction needs an LLM: set XAI_API_KEY or LLM_PROVIDER")
    extractor, method = RequirementExtractor(model), f"llm:{model_name(s)}"
    emb, cache = get_embedder(), EmbeddingCache(s.data_dir / "staging" / "embedding_cache.jsonl")
    writer = Writer(direct)
    downloads, llm_calls = asyncio.Semaphore(s.document_download_concurrency), asyncio.Semaphore(6)
    stats = {"processed": 0, "skipped_unchanged": 0, "failed": 0, "sections": 0, "requirements": 0,
             "unverified_quotes_dropped": 0, "section_errors": 0}

    async def one(client: httpx.AsyncClient, doc: dict) -> None:
        try:
            async with downloads:
                data, ctype = await fetch(client, doc["url"], s.document_max_bytes)
            digest = content_hash(data)
            if digest == doc.get("content_hash") and not force:
                stats["skipped_unchanged"] += 1
                return
            kind, sections = await asyncio.to_thread(parse, data, ctype, doc["url"])
            if not sections:
                raise DocumentError("No text sections found")

            async def extract(sec: Section) -> list[dict]:
                async with llm_calls:
                    try:
                        reqs, dropped = await extractor.extract(doc["title"] or doc["ocid"], sec)
                    except Exception as e:  # noqa: BLE001 - one section failing keeps the rest
                        log.warning(f"{doc['id']} section {sec.anchor}: {type(e).__name__}: {e}")
                        stats["section_errors"] += 1
                        return []
                stats["unverified_quotes_dropped"] += dropped
                return reqs

            targets = [x for x in sections if x.extract]
            results = await asyncio.gather(*(extract(x) for x in targets))
            extracted = {sec.position: r for sec, r in zip(targets, results, strict=True)}
            sec_vecs = await asyncio.to_thread(emb.embed, [section_text(x.title, x.text) for x in sections], cache)
            keys = [(p, j) for p, rs in extracted.items() for j in range(len(rs))]
            vecs = await asyncio.to_thread(emb.embed, [requirement_text(extracted[p][j]["description"],
                                                                        extracted[p][j]["source_text"]) for p, j in keys], cache) if keys else []
            batch = build_batch(doc, kind, digest, sections, extracted, sec_vecs, dict(zip(keys, vecs, strict=True)),
                                method)
            await writer.write(batch)
            stats["processed"] += 1
            stats["sections"] += len(sections)
            stats["requirements"] += len(keys)
            log.info(f"{doc['ocid']}: {len(sections)} sections, {len(keys)} requirements")
        except Exception as e:  # noqa: BLE001 - recorded on the Document, never fatal
            stats["failed"] += 1
            log.warning(f"{doc['id']} failed: {type(e).__name__}: {e}")
            try:
                await writer.write(failure_batch(doc, f"{type(e).__name__}: {e}"))
            except Exception as w:  # noqa: BLE001
                log.error(f"Could not record failure for {doc['id']}: {w}")

    try:
        async with httpx.AsyncClient(timeout=60, headers={"User-Agent": "TenderGraph/0.1 (research)"}) as client:
            await asyncio.gather(*(one(client, d) for d in docs))
    finally:
        writer.close()
    return stats


@flow(name="document_ingestion", log_prints=True)
async def document_ingestion(limit: int = 30, ocids: list[str] | None = None, direct: bool = True,
                             force: bool = False) -> dict:
    docs = discover(limit, ocids, force)
    print(f"Processing {len(docs)} pliegos")
    stats = await process_documents(docs, direct, force)
    print(stats)
    return stats


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("limit", type=int, nargs="?", default=30)
    ap.add_argument("--ocid", action="append")
    ap.add_argument("--via-api", action="store_true", help="write through the running API instead of the store")
    ap.add_argument("--force", action="store_true")
    a = ap.parse_args()
    asyncio.run(document_ingestion(a.limit, a.ocid, not a.via_api, a.force))

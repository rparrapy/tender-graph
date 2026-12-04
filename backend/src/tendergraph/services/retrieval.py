"""Hybrid retrieval (FR-09): RelateDB full-text and vector indexes, Reciprocal Rank Fusion in the backend, then
graph expansion that adds structured context to each hit."""

from __future__ import annotations

import time

from tendergraph.extraction.embeddings import get_embedder
from tendergraph.graph.client import GraphClient

TARGETS = {
    # label, fulltext index, vector index, fields returned
    "tenders": ("Tender", "tender_text", "tender_embedding",
                "n.id AS id, n.ocid AS ocid, n.title AS title, n.buyer_name AS buyer_name, n.status AS status,"
                " n.date_published AS date_published, n.amount AS amount, n.currency AS currency"),
    "sections": ("DocumentSection", "section_text", "section_embedding",
                 "n.id AS id, n.ocid AS ocid, n.title AS title, substring(n.text, 0, 600) AS text,"
                 " n.source_url AS source_url, n.anchor AS anchor, n.page AS page"),
    "requirements": ("Requirement", "requirement_text", "requirement_embedding",
                     "n.id AS id, n.ocid AS ocid, n.description AS title, n.source_text AS text, n.category AS category,"
                     " n.obligation AS obligation, n.source_url AS source_url"),
}
RRF_K = 60


def rrf(*rankings: list[str], k: int = RRF_K) -> dict[str, float]:
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, rid in enumerate(ranking):
            scores[rid] = scores.get(rid, 0.0) + 1.0 / (k + rank + 1)
    return scores


class RetrievalService:
    def __init__(self, db: GraphClient):
        self.db = db

    def _fulltext(self, label: str, index: str, fields: str, q: str, n: int, ocid: str | None) -> list[dict]:
        cond = "WHERE n.ocid = $ocid" if ocid else ""
        return self.db.query(f"MATCH (n:{label}) SEARCH n IN (FULLTEXT INDEX {index} FOR $q LIMIT {n}) SCORE AS score "
                             f"WITH n, score {cond} RETURN {fields}, score ORDER BY score DESC", {"q": q, "ocid": ocid})

    def _vector(self, label: str, index: str, fields: str, vec: list[float], n: int, ocid: str | None) -> list[dict]:
        cond = "WHERE n.ocid = $ocid" if ocid else ""
        # A tender filter needs a wider candidate pool, since the index ranks across every tender.
        pool = n * 20 if ocid else n
        return self.db.query(f"MATCH (n:{label}) SEARCH n IN (VECTOR INDEX {index} FOR $v LIMIT {pool}) SCORE AS score "
                             f"WITH n, score {cond} RETURN {fields}, score ORDER BY score DESC LIMIT {n}",
                             {"v": vec, "ocid": ocid})

    def search(self, q: str, target: str = "tenders", strategy: str = "hybrid", limit: int = 10,
               ocid: str | None = None, expand: bool = True) -> dict:
        label, ft_index, vec_index, fields = TARGETS[target]
        timings, cand = {}, {}
        ft, vec = [], []
        n = max(limit * 3, 20)
        if strategy in ("hybrid", "fulltext"):
            t = time.perf_counter()
            try:
                ft = self._fulltext(label, ft_index, fields, q, n, ocid)
            except Exception:  # an unparseable query string still allows vector retrieval
                ft = []
            timings["fulltext_ms"] = round((time.perf_counter() - t) * 1000, 1)
            cand["fulltext"] = len(ft)
        if strategy in ("hybrid", "vector"):
            t = time.perf_counter()
            v = get_embedder().embed_one(q)
            timings["embed_ms"] = round((time.perf_counter() - t) * 1000, 1)
            t = time.perf_counter()
            vec = self._vector(label, vec_index, fields, v, n, ocid)
            timings["vector_ms"] = round((time.perf_counter() - t) * 1000, 1)
            cand["vector"] = len(vec)
        rows = {r["id"]: r for r in vec + ft}
        if strategy == "hybrid":
            fused = rrf([r["id"] for r in ft], [r["id"] for r in vec])
            ranked = sorted(fused, key=lambda i: -fused[i])
            for rid in ranked:
                rows[rid]["score"] = round(fused[rid], 5)
                rows[rid]["matched_by"] = [s for s, lst in (("fulltext", ft), ("vector", vec)) if any(x["id"] == rid for x in lst)]
        else:
            ranked = [r["id"] for r in (ft or vec)]
            for rid in ranked:
                rows[rid]["matched_by"] = [strategy]
        items = [rows[i] for i in ranked[:limit]]
        if expand and items:
            t = time.perf_counter()
            self._expand(target, items)
            timings["expand_ms"] = round((time.perf_counter() - t) * 1000, 1)
        return {"items": items, "strategy": strategy, "target": target, "timings": timings, "candidates": cand}

    def _expand(self, target: str, items: list[dict]) -> None:
        """Graph expansion: attach the connected tender, buyer, bidders and winners to each hit."""
        ocids = list({i["ocid"] for i in items if i.get("ocid")})
        ctx = {r["ocid"]: r for r in self.db.query(
            "MATCH (t:Tender) WHERE t.ocid IN $ocids "
            "OPTIONAL MATCH (t)-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) "
            "WITH t, collect(DISTINCT {id: o.id, name: o.name, outcome: b.outcome}) AS bidders "
            "RETURN t.ocid AS ocid, t.title AS tender_title, t.buyer_id AS buyer_id, t.buyer_name AS buyer_name,"
            " t.status AS tender_status, [x IN bidders WHERE x.id IS NOT NULL][0..12] AS bidders", {"ocids": ocids})}
        for i in items:
            c = ctx.get(i.get("ocid"))
            if c:
                i["context"] = {**c, "winners": [b["name"] for b in c["bidders"]
                                                 if b["outcome"] in ("awarded", "partially_awarded")]}

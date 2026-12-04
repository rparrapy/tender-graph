"""Dataset statistics and coverage for the Overview and Data Status pages (12.3, 12.8)."""

from __future__ import annotations

import json

from tendergraph.graph.client import GraphClient

KNOWN_LIMITATIONS = [
    "Scope is IT equipment and services (UNSPSC 43, 8111, 8116) published 2024-2026 by DNCP Paraguay.",
    "Most processes publish bidders only as tenderer parties without offer amounts; priced bids are a minority.",
    "DNCP rarely publishes which lots a bidder offered on, so partial awards are judged against the lots that were "
    "awarded.",
    "Organizations without an RUC or SICP code stay unresolved and are never merged by name.",
    "Requirements are extracted by an LLM from a sample of electronic pliegos, not every tender document.",
    "Embeddings come from a local multilingual MiniLM model; semantic similarity is approximate.",
]


class StatsService:
    def __init__(self, db: GraphClient):
        self.db = db

    def counts(self) -> dict:
        rows = self.db.query("MATCH (n) UNWIND labels(n) AS l RETURN l AS label, count(*) AS n")
        return {r["label"]: r["n"] for r in rows}

    def overview(self) -> dict:
        c = self.counts()
        participating = self.db.query(
            "MATCH (o:Organization)<-[:SUBMITTED_BY]-(:Bid) RETURN count(DISTINCT o) AS n")[0]["n"]
        activity = self.db.query(
            "MATCH (t:Tender) WHERE t.date_published >= '2023-01' "
            "RETURN substring(t.date_published, 0, 7) AS month, count(*) AS tenders ORDER BY month")
        buyers = self.db.query(
            "MATCH (o:Organization)-[:PUBLISHES]->(t:Tender) WITH o, count(t) AS tenders "
            "RETURN o.id AS id, o.name AS name, tenders ORDER BY tenders DESC, name LIMIT 8")
        categories = self.db.query(
            "MATCH (t:Tender)-[:CLASSIFIED_AS]->(c:Category) WITH c, count(DISTINCT t) AS tenders "
            "RETURN c.code AS code, c.name AS name, tenders ORDER BY tenders DESC, code LIMIT 8")
        open_tenders = self.db.query(
            "MATCH (t:Tender {status: 'active'}) RETURN t.ocid AS ocid, t.title AS title, t.buyer_name AS buyer_name,"
            " t.amount AS amount, t.currency AS currency, t.submission_deadline AS submission_deadline,"
            " t.status_details AS status_details ORDER BY t.amount DESC LIMIT 6")
        return {
            "tenders": c.get("Tender", 0), "organizations": c.get("Organization", 0),
            "participating_organizations": participating, "bids": c.get("Bid", 0), "awards": c.get("Award", 0),
            "documents": c.get("Document", 0), "activity": activity, "top_buyers": buyers,
            "top_categories": categories, "opportunities": open_tenders, "coverage": self.last_run(),
        }

    def last_run(self) -> dict | None:
        rows = self.db.query("MATCH (r:IngestionRun) RETURN r ORDER BY r.finished_at DESC LIMIT 1")
        if not rows:
            return None
        run = rows[0]["r"]
        run.pop("labels", None)
        for k, v in list(run.items()):
            if isinstance(v, str) and v[:1] in "{[":
                try:
                    run[k] = json.loads(v)
                except ValueError:
                    pass
        return run

    def data_status(self) -> dict:
        c = self.counts()
        q = {
            "tenders_with_embeddings": "MATCH (t:Tender) WHERE t.embedding IS NOT NULL RETURN count(t) AS n",
            "sections_with_embeddings":
                "MATCH (s:DocumentSection) WHERE s.embedding IS NOT NULL RETURN count(s) AS n",
            "documents_processed": "MATCH (d:Document) WHERE d.processed RETURN count(d) AS n",
            "documents_failed": "MATCH (d:Document) WHERE d.processing_error IS NOT NULL RETURN count(d) AS n",
            "pliegos": "MATCH (d:Document) WHERE d.is_pliego RETURN count(d) AS n",
            "tenders_with_requirements":
                "MATCH (t:Tender) WHERE EXISTS { MATCH (t)-[:HAS_DOCUMENT]->()-[:HAS_SECTION]->()-[:STATES]->() } "
                "RETURN count(t) AS n",
        }
        cov = {k: self.db.query(v)[0]["n"] for k, v in q.items()}
        return {"counts": c, "coverage": cov, "last_run": self.last_run()}

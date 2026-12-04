"""Tender search, detail, bidders, similar tenders and the tender evidence graph (FR-01, FR-02, 13.1)."""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date

from tendergraph.graph.client import GraphClient
from tendergraph.graph.schema import fulltext_query
from tendergraph.graph.serialization import GraphBuilder

SUMMARY = """t.id AS id, t.ocid AS ocid, t.title AS title, t.status AS status, t.status_details AS status_details,
  t.buyer_id AS buyer_id, t.buyer_name AS buyer_name, t.amount AS amount, t.currency AS currency,
  t.date_published AS date_published, t.submission_deadline AS submission_deadline,
  t.procurement_method AS procurement_method, t.main_category AS main_category, t.source_url AS source_url"""

SORTS = {"date": "t.date_published DESC", "amount": "t.amount DESC", "deadline": "t.submission_deadline DESC",
         "relevance": "score DESC"}


@dataclass
class SimilarityWeights:
    """PRD 13.1: configurable weights of the similar-tender score."""
    category: float = 0.35
    semantic: float = 0.35
    buyer: float = 0.15
    value: float = 0.1
    recency: float = 0.05


def _recency(d: str | None) -> float:
    if not d:
        return 0.0
    try:
        days = (date.today() - date.fromisoformat(d[:10])).days
    except ValueError:
        return 0.0
    return round(max(0.0, 1 - days / (365 * 3)), 3)


class TenderService:
    def __init__(self, db: GraphClient, weights: SimilarityWeights | None = None):
        self.db = db
        self.weights = weights or SimilarityWeights()

    # ------------------------------------------------------------------------------- search
    def search(self, q: str | None = None, status: str | None = None, buyer_id: str | None = None,
               category: str | None = None, currency: str | None = None, min_amount: float | None = None,
               max_amount: float | None = None, date_from: str | None = None, date_to: str | None = None,
               page: int = 1, page_size: int = 20, sort: str = "date") -> dict:
        where, params = [], {}
        for field, val in (("status", status), ("buyer_id", buyer_id), ("currency", currency)):
            if val:
                where.append(f"t.{field} = ${field}")
                params[field] = val
        if min_amount is not None:
            where.append("t.amount >= $min_amount")
            params["min_amount"] = min_amount
        if max_amount is not None:
            where.append("t.amount <= $max_amount")
            params["max_amount"] = max_amount
        if date_from:
            where.append("t.date_published >= $date_from")
            params["date_from"] = date_from
        if date_to:
            where.append("t.date_published <= $date_to")
            params["date_to"] = date_to + ("-31" if len(date_to) == 7 else "")
        if category:
            where.append("EXISTS { MATCH (t)-[:CLASSIFIED_AS]->(c:Category) WHERE toString(c.code) STARTS WITH $category }")
            params["category"] = category
        cond = ("WHERE " + " AND ".join(where)) if where else ""
        q = fulltext_query(q)
        if q:
            params["q"] = q
            head = ("MATCH (t:Tender) SEARCH t IN (FULLTEXT INDEX tender_text FOR $q LIMIT 1000) SCORE AS score "
                    f"WITH t, score {cond}")
            order = SORTS.get(sort, SORTS["relevance"])
        else:
            head = f"MATCH (t:Tender) {cond} WITH t, null AS score"
            order = SORTS.get(sort if sort != "relevance" else "date")
        total = self.db.query(f"{head} RETURN count(t) AS n", params)[0]["n"]
        params.update(skip=(page - 1) * page_size, lim=page_size)
        items = self.db.query(f"{head} RETURN {SUMMARY}, score ORDER BY {order}, t.ocid SKIP $skip LIMIT $lim", params)
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    # ------------------------------------------------------------------------------- detail
    def get(self, ocid: str) -> dict | None:
        rows = self.db.query(f"MATCH (t:Tender {{ocid: $ocid}}) RETURN {SUMMARY}, t.description AS description,"
                             " t.award_criteria AS award_criteria, t.number_of_tenderers AS number_of_tenderers,"
                             " t.tender_start AS tender_start, t.item_count AS item_count, t.lot_count AS lot_count,"
                             " t.source_type AS source_type", {"ocid": ocid})
        if not rows:
            return None
        t = rows[0]
        t["categories"] = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:CLASSIFIED_AS]->(c:Category) RETURN c.id AS id, c.code AS code,"
            " c.name AS name ORDER BY code", {"ocid": ocid})
        t["lots"] = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_LOT]->(l:Lot) RETURN l.id AS id, l.lot_id AS lot_id, l.title AS title,"
            " l.amount AS amount, l.currency AS currency, l.status AS status ORDER BY title", {"ocid": ocid})
        t["items"] = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_ITEM]->(i:Item) RETURN i.id AS id, i.description AS description,"
            " i.quantity AS quantity, i.unit AS unit, i.unit_amount AS unit_amount, i.currency AS currency,"
            " i.classification AS classification, i.unspsc AS unspsc, i.lot AS lot ORDER BY lot, description LIMIT 300",
            {"ocid": ocid})
        b = self.db.query("MATCH (o:Organization {id: $id}) RETURN o.id AS id, o.name AS name, o.ruc AS ruc,"
                          " o.identifier AS identifier", {"id": t["buyer_id"]}) if t["buyer_id"] else []
        t["buyer"] = b[0] if b else None
        return t

    def bidders(self, ocid: str) -> dict:
        rows = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_BID]->(b:Bid) OPTIONAL MATCH (b)-[:SUBMITTED_BY]->(o:Organization) "
            "WITH b, collect({id: o.id, name: o.name, ruc: o.ruc}) AS orgs "
            "RETURN b.id AS id, b.bid_kind AS bid_kind, b.status AS status, b.outcome AS outcome,"
            " b.outcome_reason AS outcome_reason, b.amount AS amount, b.currency AS currency,"
            " b.amount_basis AS amount_basis, b.awarded_lots AS awarded_lots, b.applicable_lots AS applicable_lots,"
            " b.consortium AS consortium, orgs, b.source_field AS source_field, b.source_url AS source_url "
            "ORDER BY CASE b.outcome WHEN 'awarded' THEN 0 WHEN 'partially_awarded' THEN 1 ELSE 2 END, b.amount",
            {"ocid": ocid})
        awards = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_AWARD]->(a:Award) OPTIONAL MATCH (a)-[:AWARDED_TO]->(o:Organization) "
            "OPTIONAL MATCH (a)-[:FOR_LOT]->(l:Lot) WITH a, collect(DISTINCT {id: o.id, name: o.name, ruc: o.ruc}) AS suppliers,"
            " collect(DISTINCT l.title) AS lots RETURN a.id AS id, a.status AS status, a.status_details AS status_details,"
            " a.date AS date, a.amount AS amount, a.currency AS currency, suppliers, lots ORDER BY a.amount DESC",
            {"ocid": ocid})
        for r in rows:
            r["orgs"] = [o for o in r["orgs"] if o.get("id")]
        for a in awards:
            a["suppliers"] = [o for o in a["suppliers"] if o.get("id")]
        counts: dict[str, int] = {}
        for r in rows:
            counts[r["outcome"]] = counts.get(r["outcome"], 0) + 1
        return {"bids": rows, "awards": awards, "outcome_counts": counts, "methodology": (
            "Bidders come from published bid records and from parties listed as tenderers or awarded suppliers "
            "without a bid record. Outcomes are derived deterministically: an active award for all applicable lots "
            "is awarded, for some lots partially awarded; a known bidder without an award in a finalized, awarded "
            "process is unsuccessful; open or evaluating processes are pending; anything else is unknown, never "
            "counted as a loss. Disqualification is shown only when the source says so.")}

    def documents(self, ocid: str) -> list[dict]:
        return self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_DOCUMENT]->(d:Document) "
            "RETURN d.id AS id, d.title AS title, d.url AS url, d.format AS format, d.document_type AS document_type,"
            " d.document_type_details AS document_type_details, d.date_published AS date_published,"
            " d.is_pliego AS is_pliego, d.processed AS processed, d.processing_error AS processing_error,"
            " COUNT { (d)-[:HAS_SECTION]->() } AS sections "
            "ORDER BY d.is_pliego DESC, d.processed DESC, d.date_published", {"ocid": ocid})

    def requirements(self, ocid: str, category: str | None = None) -> list[dict]:
        return self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_DOCUMENT]->(d:Document)-[:HAS_SECTION]->(s:DocumentSection)"
            "-[:STATES]->(r:Requirement) WHERE $cat IS NULL OR r.category = $cat "
            "OPTIONAL MATCH (r)-[:REQUIRES_CAPABILITY|REQUIRES_CERTIFICATION|REQUIRES_BRAND]->(e) "
            "WITH d, s, r, collect(CASE WHEN e IS NULL THEN null ELSE {id: e.id, kind: e.kind, name: e.name} END) AS needs "
            "RETURN r.id AS id, r.requirement_code AS requirement_code, r.category AS category,"
            " r.description AS description, r.source_text AS source_text, r.obligation AS obligation,"
            " r.threshold AS threshold, r.unit AS unit, r.lot_or_item AS lot_or_item, r.confidence AS confidence,"
            " r.verification_status AS verification_status, r.extraction_method AS extraction_method,"
            " s.id AS section_id, s.title AS section_title, s.anchor AS anchor, s.page AS page,"
            " d.id AS document_id, d.title AS document_title, d.url AS document_url, needs "
            "ORDER BY s.position, r.requirement_code", {"ocid": ocid, "cat": category})

    # ------------------------------------------------------------------------------ similar
    def embedding(self, ocid: str) -> list[float] | None:
        r = self.db.query("MATCH (t:Tender {ocid: $ocid}) RETURN t.embedding AS e", {"ocid": ocid})
        return r[0]["e"] if r and r[0]["e"] else None

    def similar(self, ocid: str, limit: int = 15) -> dict:
        base = self.db.query("MATCH (t:Tender {ocid: $ocid}) RETURN t.buyer_id AS buyer, t.amount AS amount,"
                             " t.currency AS currency", {"ocid": ocid})
        if not base:
            return {"items": [], "weights": asdict(self.weights), "methodology": ""}
        base = base[0]
        n_cats = self.db.query("MATCH (:Tender {ocid: $ocid})-[:CLASSIFIED_AS]->(c) RETURN count(c) AS n",
                               {"ocid": ocid})[0]["n"]
        cand: dict[str, dict] = {}

        def entry(o: str) -> dict:
            return cand.setdefault(o, {"signals": {}, "reasons": []})

        for r in self.db.query(
                "MATCH (t:Tender {ocid: $ocid})-[:CLASSIFIED_AS]->(c:Category)<-[:CLASSIFIED_AS]-(o:Tender) "
                "WHERE o.ocid <> $ocid WITH o, collect(c.name) AS names RETURN o.ocid AS ocid, size(names) AS shared,"
                " names[0..2] AS names ORDER BY shared DESC, o.date_published DESC LIMIT 80", {"ocid": ocid}):
            e = entry(r["ocid"])
            e["signals"]["category"] = round(min(1.0, r["shared"] / max(1, min(n_cats, 5))), 3)
            e["reasons"].append(f"Shares {r['shared']} item categor{'y' if r['shared'] == 1 else 'ies'}: "
                                + ", ".join(n for n in r["names"] if n))
        vec = self.embedding(ocid)
        if vec:
            for r in self.db.query(
                    "MATCH (o:Tender) SEARCH o IN (VECTOR INDEX tender_embedding FOR $v LIMIT 41) SCORE AS s "
                    "WHERE o.ocid <> $ocid RETURN o.ocid AS ocid, s", {"v": vec, "ocid": ocid}):
                e = entry(r["ocid"])
                e["signals"]["semantic"] = round(float(r["s"]), 3)
                if r["s"] >= 0.6:
                    e["reasons"].append(f"Similar title and item descriptions (semantic {r['s']:.2f})")
        if base["buyer"]:
            for r in self.db.query(
                    "MATCH (b:Organization {id: $buyer})-[:PUBLISHES]->(o:Tender) WHERE o.ocid <> $ocid "
                    "RETURN o.ocid AS ocid ORDER BY o.date_published DESC LIMIT 30", {"buyer": base["buyer"], "ocid": ocid}):
                entry(r["ocid"])
        if not cand:
            return {"items": [], "weights": asdict(self.weights), "methodology": self._similar_method()}
        info = {r["ocid"]: r for r in self.db.query(
            f"MATCH (t:Tender) WHERE t.ocid IN $ids RETURN {SUMMARY}", {"ids": list(cand)})}
        w = self.weights
        out = []
        for oc, e in cand.items():
            t = info.get(oc)
            if not t:
                continue
            s = e["signals"]
            s.setdefault("category", 0.0)
            s.setdefault("semantic", 0.0)
            s["buyer"] = 1.0 if base["buyer"] and t["buyer_id"] == base["buyer"] else 0.0
            if s["buyer"]:
                e["reasons"].append("Same government buyer")
            if base["amount"] and t["amount"] and base["currency"] == t["currency"]:
                s["value"] = round(max(0.0, 1 - abs(math.log10(t["amount"] / base["amount"])) / 2), 3)
            else:
                s["value"] = 0.0
            s["recency"] = _recency(t["date_published"])
            score = (w.category * s["category"] + w.semantic * s["semantic"] + w.buyer * s["buyer"]
                     + w.value * s["value"] + w.recency * s["recency"])
            if s["category"] == 0 and s["semantic"] < 0.6:  # a shared buyer alone is not similarity
                continue
            out.append({**t, "score": round(score, 4), "signals": s, "reasons": e["reasons"]})
        out.sort(key=lambda x: -x["score"])
        return {"items": out[:limit], "weights": asdict(w), "methodology": self._similar_method()}

    def _similar_method(self) -> str:
        w = self.weights
        return (f"Candidates share a UNSPSC item category, are semantically close in the tender vector index, or "
                f"share the buyer. Score = weighted sum of category overlap ({w.category}), semantic similarity "
                f"({w.semantic}), same buyer ({w.buyer}), value closeness in the same currency ({w.value}) and "
                f"recency ({w.recency}). A shared buyer alone does not make a tender similar.")

    # -------------------------------------------------------------------------------- graph
    def graph(self, ocid: str, max_nodes: int = 150, max_edges: int = 300) -> dict:
        g = GraphBuilder(max_nodes, max_edges)
        rows = self.db.query("MATCH (t:Tender {ocid: $ocid}) OPTIONAL MATCH (b:Organization)-[:PUBLISHES]->(t) "
                             "RETURN t, b", {"ocid": ocid})
        if not rows:
            return g.build()
        t = rows[0]["t"]
        g.add_node(t, 1.0)
        if rows[0]["b"]:
            g.add_node(rows[0]["b"], 0.8)
            g.add_edge(rows[0]["b"]["id"], "PUBLISHES", t["id"])
        for r in self.db.query("MATCH (t:Tender {ocid: $ocid})-[:CLASSIFIED_AS]->(c) RETURN c LIMIT 8", {"ocid": ocid}):
            g.add_node(r["c"], 0.4)
            g.add_edge(t["id"], "CLASSIFIED_AS", r["c"]["id"])
        for r in self.db.query(
                "MATCH (t:Tender {ocid: $ocid})-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) RETURN b, o LIMIT 40",
                {"ocid": ocid}):
            g.add_node(r["b"], 0.7)
            g.add_node(r["o"], 0.8)
            g.add_edge(t["id"], "HAS_BID", r["b"]["id"])
            g.add_edge(r["b"]["id"], "SUBMITTED_BY", r["o"]["id"])
        for r in self.db.query(
                "MATCH (t:Tender {ocid: $ocid})-[:HAS_AWARD]->(a:Award) OPTIONAL MATCH (a)-[:AWARDED_TO]->(o) "
                "RETURN a, o LIMIT 30", {"ocid": ocid}):
            g.add_node(r["a"], 0.7)
            g.add_edge(t["id"], "HAS_AWARD", r["a"]["id"])
            if r["o"]:
                g.add_node(r["o"], 0.8)
                g.add_edge(r["a"]["id"], "AWARDED_TO", r["o"]["id"])
        for r in self.db.query(
                "MATCH (t:Tender {ocid: $ocid})-[:HAS_DOCUMENT]->(d:Document) WHERE d.is_pliego OR d.processed "
                "OPTIONAL MATCH (d)-[:HAS_SECTION]->(s)-[:STATES]->(q:Requirement) WHERE q.obligation = 'mandatory' "
                "RETURN d, s, q LIMIT 20", {"ocid": ocid}):
            g.add_node(r["d"], 0.5)
            g.add_edge(t["id"], "HAS_DOCUMENT", r["d"]["id"])
            if r["s"] and r["q"]:
                g.add_node(r["s"], 0.4)
                g.add_node(r["q"], 0.6)
                g.add_edge(r["d"]["id"], "HAS_SECTION", r["s"]["id"])
                g.add_edge(r["s"]["id"], "STATES", r["q"]["id"])
        g.enrich(self.db)
        return g.build()

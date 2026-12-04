"""Organization search, competitor intelligence and likely competitors (FR-03, 13.2)."""

from __future__ import annotations

from tendergraph.graph.client import GraphClient
from tendergraph.graph.schema import fulltext_query
from tendergraph.graph.serialization import GraphBuilder
from tendergraph.services.outcomes import WIN, win_rate
from tendergraph.services.tenders import TenderService, _recency

ORG = ("o.id AS id, o.name AS name, o.ruc AS ruc, o.identifier AS identifier, o.id_scheme AS id_scheme,"
       " o.roles AS roles, o.entity_type AS entity_type")
ROLE_FLAG = {"buyer": "o.is_buyer", "tenderer": "o.is_tenderer", "supplier": "o.is_supplier"}


class CompetitorService:
    def __init__(self, db: GraphClient, tenders: TenderService):
        self.db, self.tenders = db, tenders

    def search(self, q: str | None = None, role: str | None = None, page: int = 1, page_size: int = 20) -> dict:
        cond = f"WHERE {ROLE_FLAG[role]}" if role else ""
        q = fulltext_query(q)
        if q:
            head = ("MATCH (o:Organization) SEARCH o IN (FULLTEXT INDEX organization_text FOR $q LIMIT 500) "
                    f"SCORE AS score WITH o, score {cond}")
            order = "score DESC, participations DESC"
        else:
            head = f"MATCH (o:Organization) {cond} WITH o, 0 AS score"
            order = "participations DESC, published DESC, o.name"
        params = {"q": (q or "").strip(), "skip": (page - 1) * page_size, "lim": page_size}
        total = self.db.query(f"{head} RETURN count(o) AS n", params)[0]["n"]
        items = self.db.query(
            f"{head} WITH o, score, COUNT {{ (o)<-[:SUBMITTED_BY]-(:Bid) }} AS participations,"
            f" COUNT {{ (o)-[:PUBLISHES]->(:Tender) }} AS published RETURN {ORG}, participations, published "
            f"ORDER BY {order} SKIP $skip LIMIT $lim", params)
        return {"items": items, "total": total, "page": page, "page_size": page_size}

    def get(self, org_id: str) -> dict | None:
        r = self.db.query(f"MATCH (o:Organization {{id: $id}}) RETURN {ORG}, o.legal_name AS legal_name,"
                          " o.region AS region, o.resolved AS resolved, o.source_url AS source_url", {"id": org_id})
        return r[0] if r else None

    def _participation(self, org_id: str) -> list[dict]:
        return self.db.query(
            "MATCH (o:Organization {id: $id})<-[:SUBMITTED_BY]-(b:Bid)<-[:HAS_BID]-(t:Tender) "
            "RETURN t.ocid AS ocid, t.title AS title, t.buyer_id AS buyer_id, t.buyer_name AS buyer_name,"
            " t.date_published AS date_published, t.status AS status, b.id AS bid_id, b.outcome AS outcome,"
            " b.amount AS bid_amount, b.currency AS bid_currency ORDER BY t.date_published DESC", {"id": org_id})

    def intelligence(self, org_id: str) -> dict:
        part = self._participation(org_id)
        per: dict[str, list[str]] = {}
        for p in part:
            per.setdefault(p["ocid"], []).append(p["outcome"])
        wr = win_rate(per)
        outcome_counts: dict[str, int] = {}
        for p in part:
            outcome_counts[p["outcome"]] = outcome_counts.get(p["outcome"], 0) + 1
        value = self.db.query(
            "MATCH (o:Organization {id: $id})<-[:AWARDED_TO]-(a:Award)<-[:HAS_AWARD]-(t:Tender) "
            "WHERE NOT coalesce(a.status, '') IN ['cancelled', 'unsuccessful', 'pending'] "
            "RETURN coalesce(a.currency, 'Unknown') AS currency, sum(a.amount) AS total, count(a) AS awards,"
            " count(DISTINCT t) AS processes, count(a.amount) AS priced ORDER BY total DESC", {"id": org_id})
        buyers: dict[str, dict] = {}
        seen: dict[str, str] = {}
        for p in part:
            if p["ocid"] in seen:
                continue
            seen[p["ocid"]] = wr.by_process[p["ocid"]]
            if p["buyer_id"]:
                b = buyers.setdefault(p["buyer_id"], {"id": p["buyer_id"], "name": p["buyer_name"], "processes": 0, "wins": 0})
                b["processes"] += 1
                b["wins"] += seen[p["ocid"]] in WIN
        cats = self.db.query(
            "MATCH (o:Organization {id: $id})<-[:SUBMITTED_BY]-(:Bid)<-[:HAS_BID]-(t:Tender)-[:CLASSIFIED_AS]->(c:Category) "
            "RETURN c.code AS code, c.name AS name, count(DISTINCT t) AS processes ORDER BY processes DESC LIMIT 8",
            {"id": org_id})
        pub = self.db.query("MATCH (o:Organization {id: $id})-[:PUBLISHES]->(t:Tender) RETURN count(t) AS tenders,"
                            " min(t.date_published) AS first, max(t.date_published) AS last", {"id": org_id})[0]
        activity: dict[str, dict] = {}
        for oc, o in seen.items():
            p = next(x for x in part if x["ocid"] == oc)
            m = (p["date_published"] or "")[:7]
            if m:
                a = activity.setdefault(m, {"month": m, "participations": 0, "wins": 0})
                a["participations"] += 1
                a["wins"] += o in WIN
        history, done = [], set()
        for p in part:
            if p["ocid"] in done:
                continue
            done.add(p["ocid"])
            history.append({k: p[k] for k in ("ocid", "title", "buyer_name", "date_published", "status", "bid_amount",
                                              "bid_currency")} | {"outcome": wr.by_process[p["ocid"]]})
        return {
            "participations": wr.processes, "outcome_counts": outcome_counts,
            "awarded_processes": wr.wins - wr.partial, "partially_awarded_processes": wr.partial,
            "unsuccessful_processes": sum(o == "unsuccessful" for o in wr.by_process.values()),
            "disqualified_processes": sum(o == "disqualified" for o in wr.by_process.values()),
            "pending_or_unknown_processes": wr.unknown_or_pending, "win_rate": wr.win_rate,
            "win_rate_basis": wr.wins + wr.losses, "awarded_value_by_currency": value,
            "main_customers": sorted(buyers.values(), key=lambda b: (-b["processes"], -b["wins"]))[:8],
            "main_categories": cats, "published_as_buyer": pub,
            "activity": sorted(activity.values(), key=lambda a: a["month"]), "history": history[:100],
            "frequent_competitors": self.frequent_competitors(org_id),
            "methodology": (
                "Participation counts distinct procurement processes in which the organization bid or was listed as "
                "a tenderer, so repeated awards in one process count once. Each process takes the organization's "
                "best outcome. Win rate = (awarded + partially awarded) / (awarded + partially awarded + "
                "unsuccessful + disqualified); pending and unknown outcomes are excluded. Awarded value sums active "
                "awards per currency and never mixes currencies."),
        }

    def frequent_competitors(self, org_id: str, limit: int = 10) -> list[dict]:
        return self.db.query(
            "MATCH (o:Organization {id: $id})<-[:SUBMITTED_BY]-(:Bid)<-[:HAS_BID]-(t:Tender)-[:HAS_BID]->(b:Bid)"
            "-[:SUBMITTED_BY]->(c:Organization) WHERE c.id <> $id "
            "WITH c, count(DISTINCT t) AS shared, count(DISTINCT CASE WHEN b.outcome IN ['awarded', 'partially_awarded'] "
            "THEN t END) AS wins RETURN c.id AS id, c.name AS name, c.ruc AS ruc, shared AS shared_processes,"
            " wins AS their_wins ORDER BY shared DESC, wins DESC LIMIT $n", {"id": org_id, "n": limit})

    # -------------------------------------------------------------------- likely competitors
    def likely_competitors(self, ocid: str, limit: int = 15) -> dict:
        similar = self.tenders.similar(ocid, limit=40)["items"]
        base = self.db.query("MATCH (t:Tender {ocid: $ocid}) RETURN t.buyer_id AS buyer", {"ocid": ocid})
        buyer = base[0]["buyer"] if base else None
        if not similar:
            return {"items": [], "similar_considered": 0, "methodology": self._method()}
        sim = {s["ocid"]: s for s in similar}
        rows = self.db.query(
            "MATCH (t:Tender)-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) WHERE t.ocid IN $ids "
            "RETURN t.ocid AS ocid, o.id AS id, o.name AS name, o.ruc AS ruc, b.id AS bid_id, b.outcome AS outcome",
            {"ids": list(sim)})
        orgs: dict[str, dict] = {}
        for r in rows:
            o = orgs.setdefault(r["id"], {"id": r["id"], "name": r["name"], "ruc": r["ruc"], "tenders": {}, "bids": []})
            s = sim[r["ocid"]]
            t = o["tenders"].setdefault(r["ocid"], {"ocid": r["ocid"], "title": s["title"],
                                                    "date_published": s["date_published"],
                                                    "same_buyer": bool(buyer and s["buyer_id"] == buyer),
                                                    "similarity": s["score"], "outcomes": []})
            t["outcomes"].append(r["outcome"])
            o["bids"].append(r["bid_id"])
        out = []
        for o in orgs.values():
            ts = list(o["tenders"].values())
            wr = win_rate({t["ocid"]: t["outcomes"] for t in ts})
            signals = {
                "participation": len(ts),
                "avg_similarity": round(sum(t["similarity"] for t in ts) / len(ts), 3),
                "recency": round(max(_recency(t["date_published"]) for t in ts), 3),
                "same_buyer_processes": sum(t["same_buyer"] for t in ts),
                "wins_in_similar": wr.wins,
                "win_rate_in_similar": wr.win_rate,
            }
            rank = (min(len(ts), 5) / 5 * 0.4 + signals["avg_similarity"] * 0.25 + signals["recency"] * 0.15
                    + min(signals["same_buyer_processes"], 3) / 3 * 0.1 + (wr.win_rate or 0) * 0.1)
            evidence = [{k: t[k] for k in ("ocid", "title", "date_published", "same_buyer", "similarity")}
                        | {"outcome": wr.by_process[t["ocid"]]} for t in ts]
            out.append({"id": o["id"], "name": o["name"], "ruc": o["ruc"], "ranking_score": round(rank, 4),
                        "signals": signals, "evidence_tenders": sorted(evidence, key=lambda t: -t["similarity"])[:6],
                        "evidence_bid_ids": o["bids"][:20]})
        out.sort(key=lambda x: -x["ranking_score"])
        return {"items": out[:limit], "similar_considered": len(similar), "methodology": self._method()}

    @staticmethod
    def _method() -> str:
        return ("Organizations that bid on the most similar historical tenders, ranked by a transparent score: "
                "participation count (0.4, capped at 5), average similarity of those tenders (0.25), recency (0.15), "
                "experience with the same buyer (0.1) and win rate in them (0.1). It ranks who tends to show up; it "
                "is not a probability of participating or winning.")

    # -------------------------------------------------------------------------------- graph
    def graph(self, org_id: str, max_nodes: int = 150, max_edges: int = 300) -> dict:
        g = GraphBuilder(max_nodes, max_edges)
        o = self.db.query("MATCH (o:Organization {id: $id}) RETURN o", {"id": org_id})
        if not o:
            return g.build()
        g.add_node(o[0]["o"], 1.0)
        for r in self.db.query(
                "MATCH (o:Organization {id: $id})<-[:SUBMITTED_BY]-(b:Bid)<-[:HAS_BID]-(t:Tender) "
                "OPTIONAL MATCH (t)-[:HAS_AWARD]->(a:Award)-[:AWARDED_TO]->(w:Organization) "
                "RETURN b, t, a, w ORDER BY t.date_published DESC LIMIT 60", {"id": org_id}):
            g.add_node(r["t"], 0.7)
            g.add_node(r["b"], 0.6)
            g.add_edge(r["t"]["id"], "HAS_BID", r["b"]["id"])
            g.add_edge(r["b"]["id"], "SUBMITTED_BY", org_id)
            if r["a"] and r["w"] and len(g.nodes) < 60:
                g.add_node(r["a"], 0.5)
                g.add_node(r["w"], 0.6)
                g.add_edge(r["t"]["id"], "HAS_AWARD", r["a"]["id"])
                g.add_edge(r["a"]["id"], "AWARDED_TO", r["w"]["id"])
        for r in self.db.query("MATCH (o:Organization {id: $id})-[:PUBLISHES]->(t:Tender) RETURN t "
                               "ORDER BY t.date_published DESC LIMIT 10", {"id": org_id}):
            g.add_node(r["t"], 0.6)
            g.add_edge(org_id, "PUBLISHES", r["t"]["id"])
        g.enrich(self.db)
        return g.build()

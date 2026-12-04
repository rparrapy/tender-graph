"""Serialize graph records into the Reagraph-friendly contract (PRD 11.7), bounded and deduplicated."""

from __future__ import annotations

import re

from tendergraph.fx import to_pyg
from tendergraph.graph.schema import LABELS

SKIP = {"embedding", "labels", "item_text", "text", "source_text"}


def node_type(n: dict) -> str:
    labels = n.get("labels") or []
    return next((l for l in labels if l in LABELS), labels[0] if labels else "Node")


def node_label(t: str, p: dict) -> str:
    if t == "Tender":
        return p.get("title") or p.get("ocid") or p["id"]
    if t == "Bid":
        return f"Bid {(p.get('outcome') or '').replace('_', ' ')}".strip()
    if t == "Award":
        return f"Award {p.get('status') or ''}".strip()
    if t == "Contract":
        return f"Contract {p.get('status') or ''}".strip()
    if t == "Requirement":
        return (p.get("description") or "Requirement")[:90]
    if t == "Item":
        return (p.get("description") or "Item")[:90]
    for k in ("name", "title", "description"):
        if p.get(k):
            return str(p[k])[:90]
    return p["id"]


# A procurement code such as "LPN Nº 02/2026 -" or "MCN N°04/2026 -" says nothing about what is bought.
CODE_PREFIX = re.compile(r"^\s*(?:LPN|LPI|LCO|MCN|CD|CO|SBEN?|CVE)\.?\s*(?:N[º°o]?\.?\s*)?\d[\d/-]*\s*[-–:]?\s*", re.I)
TENDER_FAMILY = ("Tender", "Bid", "Award", "Contract")
# The date whose exchange rate converts a USD amount; a bid has no date of its own, so it uses its tender's.
AMOUNT_DATE = {"Tender": "date_published", "Award": "date", "Contract": "date_signed"}
BUYER_LINK = {"Bid": "BID_TO", "Award": "AWARDED_BY", "Contract": "CONTRACTED_BY"}


def short_title(title: str | None, n: int = 40) -> str:
    t = CODE_PREFIX.sub("", (title or "").strip(' "“”')).strip(' -–:."“”')
    return t if len(t) <= n else t[:n + 1].rsplit(" ", 1)[0].rstrip(",;:-–") + "…"


class GraphBuilder:
    def __init__(self, max_nodes: int = 150, max_edges: int = 300):
        self.max_nodes, self.max_edges = max_nodes, max_edges
        self.nodes: dict[str, dict] = {}
        self.edges: dict[str, dict] = {}
        self.truncated = False

    def add_node(self, n: dict | None, relevance: float = 0.5) -> bool:
        if not n or not n.get("id"):
            return False
        nid = n["id"]
        if nid in self.nodes:
            self.nodes[nid]["relevance"] = max(self.nodes[nid]["relevance"], relevance)
            return True
        if len(self.nodes) >= self.max_nodes:
            self.truncated = True
            return False
        t = node_type(n)
        props = {k: (v[:300] if isinstance(v, str) else v) for k, v in n.items()
                 if k not in SKIP and k != "id" and not isinstance(v, (list, dict))}
        self.nodes[nid] = {"id": nid, "label": node_label(t, n), "type": t, "properties": props,
                           "sourceUrl": n.get("source_url") or n.get("url"), "relevance": relevance}
        return True

    def add_edge(self, source: str, rtype: str, target: str, props: dict | None = None, derived: bool = False) -> None:
        if source not in self.nodes or target not in self.nodes:
            return
        eid = f"{source}|{rtype}|{target}"
        if eid in self.edges:
            return
        if len(self.edges) >= self.max_edges:
            self.truncated = True
            return
        self.edges[eid] = {"id": eid, "source": source, "target": target, "label": rtype, "derived": derived,
                           "properties": {k: v for k, v in (props or {}).items() if k not in SKIP}}

    def enrich(self, db, buyers: bool = False) -> None:
        """Give bids, awards and contracts their tender's short title as label, add the buyer to every tender-family
        node, and convert amounts to guaraníes at the rate of the node's own date. With `buyers`, also add each
        tender's buyer as a node, linked to bids, awards and contracts by dashed derived edges."""
        fam = [n for n in self.nodes.values() if n["type"] in TENDER_FAMILY and n["properties"].get("ocid")]
        if not fam:
            return
        tenders = {r["ocid"]: r for r in db.query(
            "MATCH (t:Tender) WHERE t.ocid IN $o RETURN t.ocid AS ocid, t.title AS title, t.buyer_id AS buyer_id, "
            "t.buyer_name AS buyer_name, t.date_published AS date", {"o": sorted({n["properties"]["ocid"] for n in fam})})}
        for n in fam:
            p, t = n["properties"], tenders.get(n["properties"]["ocid"])
            if not t:
                continue
            if n["type"] != "Tender":
                p["tender_title"] = t["title"]
                n["label"] = short_title(t["title"]) or n["label"]
            p["buyer_name"], p["buyer_id"] = t["buyer_name"], t["buyer_id"]
            conv = to_pyg(p.get("amount"), p.get("currency"), p.get(AMOUNT_DATE.get(n["type"], "")) or t["date"])
            if conv:
                p.update(conv)
        if not buyers:
            return
        ids = sorted({t["buyer_id"] for t in tenders.values() if t["buyer_id"]} - set(self.nodes))
        for r in db.query("MATCH (b:Organization) WHERE b.id IN $ids RETURN b", {"ids": ids}) if ids else []:
            self.add_node(r["b"], 0.6)
        for n in fam:
            bid = n["properties"].get("buyer_id")
            if n["type"] == "Tender":
                self.add_edge(bid, "PUBLISHES", n["id"])
            else:
                self.add_edge(n["id"], BUYER_LINK[n["type"]], bid, derived=True)

    def build(self) -> dict:
        return {"nodes": list(self.nodes.values()), "edges": list(self.edges.values()), "truncated": self.truncated}

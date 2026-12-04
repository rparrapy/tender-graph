"""Serialize graph records into the Reagraph-friendly contract (PRD 11.7), bounded and deduplicated."""

from __future__ import annotations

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

    def build(self) -> dict:
        return {"nodes": list(self.nodes.values()), "edges": list(self.edges.values()), "truncated": self.truncated}

"""Evidence collection (PRD 10.4, 13.4).

Every tool registers what it read as an evidence record with a stable ID (E1, E2, ...). The agent cites those IDs;
the evidence graph is built from the node IDs the records name, never from the answer text.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Literal

from tendergraph.graph.client import GraphClient
from tendergraph.graph.schema import label_of
from tendergraph.graph.serialization import GraphBuilder

Kind = Literal["record", "document", "calculation", "knowledge", "query"]
CITE = re.compile(r"\[(E\d+(?:\s*,\s*E\d+)*)\]")
MAX_GRAPH_NODES = 80


@dataclass
class Evidence:
    id: str
    kind: Kind
    title: str
    tool: str
    node_ids: list[str] = field(default_factory=list)
    source_url: str | None = None
    methodology: str | None = None
    data: Any = None
    links: list[tuple[str, str, str]] = field(default_factory=list)  # derived (source, label, target) from calculations

    def public(self) -> dict:
        return {"id": self.id, "kind": self.kind, "title": self.title, "tool": self.tool, "node_ids": self.node_ids,
                "source_url": self.source_url, "methodology": self.methodology}


class EvidenceCollector:
    def __init__(self) -> None:
        self.items: dict[str, Evidence] = {}
        self.limitations: list[str] = []

    def add(self, kind: Kind, title: str, tool: str, node_ids: list[str | None] | None = None,
            source_url: str | None = None, methodology: str | None = None, data: Any = None,
            links: list[tuple[str, str, str]] | None = None) -> str:
        eid = f"E{len(self.items) + 1}"
        ids = list(dict.fromkeys(i for i in (node_ids or []) if i))
        self.items[eid] = Evidence(eid, kind, title, tool, ids, source_url, methodology, data,
                                   [lk for lk in links or [] if lk[0] and lk[2]])
        return eid

    def limit(self, text: str) -> None:
        if text not in self.limitations:
            self.limitations.append(text)

    def cited(self, answer: str) -> list[str]:
        ids = [i.strip() for m in CITE.findall(answer) for i in m.split(",")]
        return [i for i in dict.fromkeys(ids) if i in self.items]

    def claims(self, answer: str) -> list[dict]:
        """Split the answer into sentences and keep the ones that cite evidence."""
        out = []
        for sentence in re.split(r"(?<=[.!?])\s+(?=[A-ZÁÉÍÓÚÑ¿¡*\[-])|\n+", answer):
            ids = [i for i in self.cited(sentence)]
            text = re.sub(r"\s*" + CITE.pattern, "", sentence).strip(" -*#")
            if ids and text:
                out.append({"text": text, "evidence_ids": ids})
        return out

    def graph(self, db: GraphClient, evidence_ids: list[str] | None = None) -> dict:
        """Nodes named by the evidence plus the stored relationships among them."""
        chosen = [self.items[i] for i in (evidence_ids or list(self.items))]
        ids: list[str] = []
        for e in chosen:
            ids.extend(e.node_ids)
        ids = list(dict.fromkeys(ids))[:MAX_GRAPH_NODES]
        by_label: dict[str, list[str]] = {}
        for i in ids:
            try:
                by_label.setdefault(label_of(i), []).append(i)
            except ValueError:
                continue
        g = GraphBuilder(MAX_GRAPH_NODES, MAX_GRAPH_NODES * 3)
        for label, group in by_label.items():
            for r in db.query(f"MATCH (n:{label}) WHERE n.id IN $ids RETURN n", {"ids": group}):
                g.add_node(r["n"], 1.0)
        present = list(g.nodes)
        for label, group in by_label.items():
            for r in db.query(f"MATCH (a:{label})-[r]->(b) WHERE a.id IN $ids AND b.id IN $all "
                              "RETURN a.id AS a, type(r) AS t, b.id AS b", {"ids": group, "all": present}):
                g.add_edge(r["a"], r["t"], r["b"])
        for e in chosen:  # calculated relationships, shown dashed so they are never mistaken for official records
            for a, label, b in e.links:
                g.add_edge(a, label, b, derived=True)
        g.enrich(db)
        out = g.build()
        out["highlightedNodeIds"] = []
        out["evidence_nodes"] = {e.id: [n for n in e.node_ids if n in g.nodes] for e in chosen}
        return out

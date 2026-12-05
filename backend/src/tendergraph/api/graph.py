from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, not_found, run
from tendergraph.graph.schema import COLORS, LABELS, RELATIONSHIPS, label_of
from tendergraph.graph.serialization import GraphBuilder

router = APIRouter(prefix="/graph", tags=["graph"])
MAX_RIVALS = 25  # bids on the award's lots shown when an award is expanded
MAX_BUYERS = 20  # an expansion adds at most `limit` neighbours, whose tenders have at most this many buyers in view


def _label(node_id: str) -> str:
    try:
        return label_of(node_id)
    except ValueError:
        raise not_found("Node") from None


@router.get("/schema", response_model=s.GraphSchemaResponse)
async def schema():
    return {"labels": list(LABELS), "colors": COLORS,
            "relationships": [{"type": t, "from": a, "to": b, "description": d} for t, a, b, d in RELATIONSHIPS]}


@router.get("/search")
async def search_nodes(q: str = Query(min_length=2, max_length=100), st: AppState = Depends(get_state)):
    """Find starting nodes for the graph explorer: tenders and organizations by full text."""
    t = await run(st.services.tenders.search, q=q, page_size=8, sort="relevance")
    o = await run(st.services.competitors.search, q, None, 1, 8)
    return [{"id": x["id"], "label": x["title"], "type": "Tender"} for x in t["items"]] + \
           [{"id": x["id"], "label": x["name"], "type": "Organization"} for x in o["items"]]


def _round_robin(rows: list[dict], limit: int) -> list[dict]:
    """Take neighbours alternately from each relationship type so one busy type (e.g. awards) cannot hide the rest."""
    by_type: dict[str, list[dict]] = {}
    for r in rows:
        by_type.setdefault(r["t"], []).append(r)
    queues, out = list(by_type.values()), []
    while len(out) < limit and any(queues):
        for q in queues:
            if q and len(out) < limit:
                out.append(q.pop(0))
    return out


def bid_label(p: dict) -> str:
    """Within its own tender every bid has the same title, so name it by its outcome instead."""
    o, won, of = p.get("outcome"), p.get("awarded_lots"), p.get("applicable_lots")
    if o == "partially_awarded" and won and of:
        return f"Won {won} of {of} lots"
    return {"awarded": "Won", "unsuccessful": "Lost", "pending": "Pending"}.get(o, (o or "unknown").capitalize())


async def _add_rivals(db, g: GraphBuilder, award: dict) -> None:
    """Bids are linked to lots, not awards, so an award's own neighbours never show who it beat. Add the award's lots, the
    bids on them and their bidders, along the real FOR_LOT and SUBMITTED_BY edges; for an award without lots, the
    bids on its tender."""
    rows = await db.aquery("MATCH (a:Award {id: $id})-[:FOR_LOT]->(l:Lot)<-[:FOR_LOT]-(b:Bid) RETURN l, b", {"id": award["id"]})
    if not rows and award.get("ocid"):
        rows = await db.aquery("MATCH (l:Tender {ocid: $o})-[:HAS_BID]->(b:Bid) RETURN l, b", {"o": award["ocid"]})
    bids: dict[str, dict] = {}
    for r in rows:
        if r["b"]["id"] not in bids and len(bids) >= MAX_RIVALS:
            continue
        bids[r["b"]["id"]] = r["b"]
        g.add_node(r["l"], 0.5)
        g.add_node(r["b"], 0.5)
        if r["l"]["id"].startswith("tender:"):
            g.add_edge(r["l"]["id"], "HAS_BID", r["b"]["id"])
        else:
            g.add_edge(r["b"]["id"], "FOR_LOT", r["l"]["id"])
    if bids:
        for r in await db.aquery("MATCH (b:Bid)-[:SUBMITTED_BY]->(o:Organization) WHERE b.id IN $ids RETURN b.id AS bid, o",
                                 {"ids": list(bids)}):
            g.add_node(r["o"], 0.5)
            g.add_edge(r["bid"], "SUBMITTED_BY", r["o"]["id"])


@router.get("/nodes/{node_id:path}/neighbors", response_model=s.GraphResponse)
async def neighbors(node_id: str, st: AppState = Depends(get_state), limit: int = Query(25, ge=1, le=100),
                    rel_type: str | None = Query(None, pattern=r"^[A-Z_]+$"),
                    direction: Literal["any", "out", "in"] = "any"):
    """Declared before /nodes/{id}: document-derived ids can contain '/'. Incremental expansion: the node plus at most `limit` neighbors, low-value Item/BidItem nodes last."""
    label = _label(node_id)
    db = st.services.db
    pattern = {"any": "-[r]-", "out": "-[r]->", "in": "<-[r]-"}[direction]
    where = "WHERE type(r) = $rel" if rel_type else ""
    rows = await db.aquery(
        f"MATCH (n:{label} {{id: $id}}){pattern}(m) {where} "
        "RETURN n, m, type(r) AS t, startNode(r) = n AS outgoing "
        "ORDER BY CASE WHEN m:Item OR m:BidItem OR m:Document THEN 1 ELSE 0 END, coalesce(m.date_published, m.date, '') DESC "
        "LIMIT $lim", {"id": node_id, "rel": rel_type, "lim": limit * 10})
    rows = _round_robin(rows, limit)
    g = GraphBuilder(limit + 1 + MAX_BUYERS + 3 * MAX_RIVALS, limit * 3 + 4 * MAX_RIVALS)  # a bid, its lot, its bidders
    if not rows:
        base = await db.aquery(f"MATCH (n:{label} {{id: $id}}) RETURN n", {"id": node_id})
        if not base:
            raise not_found("Node")
        g.add_node(base[0]["n"], 1.0)
        await asyncio.to_thread(g.enrich, db, True)
        return g.build()
    g.add_node(rows[0]["n"], 1.0)
    for r in rows:
        g.add_node(r["m"], 0.5)
        a, b = (node_id, r["m"]["id"]) if r["outgoing"] else (r["m"]["id"], node_id)
        g.add_edge(a, r["t"], b)
    if label == "Award":
        await _add_rivals(db, g, rows[0]["n"])
    await asyncio.to_thread(g.enrich, db, True)
    if label in ("Tender", "Award"):
        for n in g.nodes.values():
            if n["type"] == "Bid" and n["properties"].get("ocid") == rows[0]["n"].get("ocid"):
                n["label"] = bid_label(n["properties"])
    return g.build()


@router.get("/nodes/{node_id:path}", response_model=s.NodeDetail)
async def node(node_id: str, st: AppState = Depends(get_state)):
    label = _label(node_id)
    rows = await st.services.db.aquery(f"MATCH (n:{label} {{id: $id}}) RETURN n", {"id": node_id})
    if not rows:
        raise not_found("Node")
    conn = await st.services.db.aquery(f"MATCH (n:{label} {{id: $id}})-[r]-() RETURN type(r) AS t, count(*) AS c",
                                       {"id": node_id})
    g = GraphBuilder(1, 0)
    g.add_node(rows[0]["n"], 1.0)
    await asyncio.to_thread(g.enrich, st.services.db)
    return {"node": g.build()["nodes"][0], "connections": {r["t"]: r["c"] for r in conn}}

from __future__ import annotations

import asyncio
from typing import Literal

from fastapi import APIRouter, Depends, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, not_found, run
from tendergraph.graph.schema import COLORS, LABELS, RELATIONSHIPS, label_of
from tendergraph.graph.serialization import GraphBuilder

router = APIRouter(prefix="/graph", tags=["graph"])
MAX_RIVALS = 30  # other bidders shown when an award is expanded
WON = ("awarded", "partially_awarded")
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


_BID_RANK = {"awarded": 0, "partially_awarded": 1, "pending": 2, "unsuccessful": 3}


def _one_per_tender(rows: list[dict]) -> list[dict]:
    """A vendor reaches a tender it won through both its bid and its award, and DNCP often lists several bids or awards
    per tender. Keep one node per tender: its first award if the vendor won, otherwise its most telling bid."""
    keep: dict[str, dict] = {}
    for r in rows:
        kind, ocid = r["m"]["id"].split(":", 1)[0], r["m"].get("ocid")
        if kind not in ("bid", "award") or not ocid:
            continue
        cur = keep.get(ocid)
        if cur is None or (kind == "award" and cur["m"]["id"].startswith("bid:")) or (
                kind == "bid" and cur["m"]["id"].startswith("bid:")
                and _BID_RANK.get(r["m"].get("outcome"), 9) < _BID_RANK.get(cur["m"].get("outcome"), 9)):
            keep[ocid] = r
    chosen = {id(r) for r in keep.values()}
    return [r for r in rows if id(r) in chosen or r["m"]["id"].split(":", 1)[0] not in ("bid", "award")
            or not r["m"].get("ocid")]


def bid_label(p: dict) -> str:
    """Within its own tender every bid has the same title, so name it by its outcome instead."""
    o, won, of = p.get("outcome"), p.get("awarded_lots"), p.get("applicable_lots")
    if o == "partially_awarded" and won and of:
        return f"Won {won} of {of} lots"
    return {"awarded": "Won", "unsuccessful": "Lost", "pending": "Pending"}.get(o, (o or "unknown").capitalize())


async def _add_rivals(db, g: GraphBuilder, award: dict) -> None:
    """Bids are linked to lots, not awards, so an award's own neighbours never show who it beat. Link every bidder on the
    award's lots (DNCP publishes no bid lots, so in practice on its tender) straight to the award with a derived
    COMPETED_FOR edge carrying the bid's outcome. The winner is already linked by AWARDED_TO."""
    rows = await db.aquery("MATCH (a:Award {id: $id})-[:FOR_LOT]->(:Lot)<-[:FOR_LOT]-(b:Bid)-[:SUBMITTED_BY]->(o:Organization) "
                           "RETURN o, b.outcome AS outcome", {"id": award["id"]})
    if not rows and award.get("ocid"):
        rows = await db.aquery("MATCH (t:Tender {ocid: $o})-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) "
                               "RETURN o, b.outcome AS outcome", {"o": award["ocid"]})
    best: dict[str, dict] = {}  # one edge per bidder; a bidder that won any lot shows as such
    for r in rows:
        if r["o"]["id"] not in best or r["outcome"] in WON:
            best[r["o"]["id"]] = r
    for oid, r in [x for x in best.items() if x[0] not in g.nodes][:MAX_RIVALS]:
        g.add_node(r["o"], 0.5)
        g.add_edge(oid, "COMPETED_FOR", award["id"], {"outcome": r["outcome"]}, derived=True)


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
    if label == "Organization":
        rows = _one_per_tender(rows)
    rows = _round_robin(rows, limit)
    g = GraphBuilder(limit + 1 + MAX_BUYERS + MAX_RIVALS, limit * 3 + MAX_RIVALS)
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
    if label == "Award" and not rel_type:
        await _add_rivals(db, g, rows[0]["n"])
    await asyncio.to_thread(g.enrich, db, True)
    for n in g.nodes.values():
        if n["type"] != "Bid":
            continue
        if label == "Tender" and n["properties"].get("ocid") == rows[0]["n"].get("ocid"):
            n["label"] = bid_label(n["properties"])  # every bid here is for this tender
        elif label == "Organization":
            n["label"] = f"{bid_label(n['properties'])} · {n['label']}"  # each node is a different tender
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

"""Historical pricing (FR-05): comparable unit prices by UNSPSC code, unit and currency. Never a recommended price."""

from __future__ import annotations

from statistics import median

from tendergraph.graph.client import GraphClient


def stats(values: list[float | None]) -> dict:
    v = sorted(x for x in values if x is not None)
    if not v:
        return {"n": 0, "min": None, "median": None, "max": None}
    return {"n": len(v), "min": v[0], "median": median(v), "max": v[-1]}


class PricingService:
    def __init__(self, db: GraphClient):
        self.db = db

    def for_tender(self, ocid: str, max_items: int = 25) -> dict:
        items = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_ITEM]->(i:Item) WHERE i.unspsc IS NOT NULL "
            "RETURN i.id AS id, i.description AS description, i.unspsc AS unspsc, i.unit AS unit,"
            " i.quantity AS quantity, i.unit_amount AS estimated_unit_price, i.currency AS currency "
            "ORDER BY i.unit_amount DESC LIMIT $n",
            {"ocid": ocid, "n": max_items},
        )
        comparisons = []
        for it in items:
            obs = self.db.query(
                "MATCH (t:Tender)-[:HAS_ITEM]->(i:Item) "
                "WHERE i.unspsc = $code AND i.id <> $id AND t.ocid <> $ocid "
                "OPTIONAL MATCH (bi:BidItem)-[:OFFERS]->(i) OPTIONAL MATCH (b:Bid)-[:HAS_BID_ITEM]->(bi) "
                "RETURN t.ocid AS ocid, t.title AS title, t.date_published AS date, i.unit AS unit,"
                " i.currency AS currency, i.quantity AS quantity, i.unit_amount AS estimated_unit_price,"
                " i.description AS description, bi.unit_amount AS offered_unit_price, bi.currency AS offered_currency,"
                " b.outcome AS outcome, b.id AS bid_id ORDER BY t.date_published DESC LIMIT 300",
                {"code": it["unspsc"], "id": it["id"], "ocid": ocid},
            )
            same = [o for o in obs if o["unit"] == it["unit"] and o["currency"] == it["currency"]]
            offered = [o for o in same if o["offered_unit_price"] is not None
                       and (o["offered_currency"] or o["currency"]) == it["currency"]]
            winning = [o["offered_unit_price"] for o in offered if o["outcome"] in ("awarded", "partially_awarded")]
            losing = [o["offered_unit_price"] for o in offered if o["outcome"] in ("unsuccessful", "disqualified")]
            estimates = {(o["ocid"], o["description"]): o["estimated_unit_price"] for o in same}
            excluded = len({(o["ocid"], o["description"]) for o in obs}) - len(estimates)
            comparisons.append({
                "item": it,
                "comparable_basis": f"UNSPSC {it['unspsc']}, unit '{it['unit']}', currency {it['currency']}",
                "estimated_unit_price": stats(list(estimates.values())),
                "offered_unit_price": stats([o["offered_unit_price"] for o in offered]),
                "winning_offer_unit_price": stats(winning),
                "unsuccessful_offer_unit_price": stats(losing),
                "excluded_incomparable": excluded,
                "observations": offered[:40] or same[:15],
            })
        bids = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) "
            "WHERE b.amount IS NOT NULL RETURN b.id AS bid_id, o.name AS organization, b.amount AS amount,"
            " b.currency AS currency, b.outcome AS outcome, b.amount_basis AS amount_basis ORDER BY b.amount",
            {"ocid": ocid},
        )
        awards = self.db.query(
            "MATCH (:Tender {ocid: $ocid})-[:HAS_AWARD]->(a:Award) WHERE a.amount IS NOT NULL "
            "OPTIONAL MATCH (a)-[:AWARDED_TO]->(o:Organization) RETURN a.id AS award_id, o.name AS supplier,"
            " a.amount AS amount, a.currency AS currency, a.status AS status ORDER BY a.amount DESC",
            {"ocid": ocid},
        )
        return {
            "items": comparisons,
            "tender_bids": bids,
            "tender_awards": awards,
            "methodology": (
                "Items are compared only with items of the same UNSPSC code, unit of measure and currency; other "
                "observations are counted as excluded, never converted. Estimated unit prices (buyer), offered unit "
                "prices (bidders, matched to items by exact description) and winning or unsuccessful offers stay "
                "separate. Quantities differ between tenders. These are historical observations, not a recommended "
                "price."),
        }

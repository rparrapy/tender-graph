"""Normalize OCDS compiled releases into graph rows (PRD 7 and 8.1, tasks 5-9).

Identifiers are deterministic (``tender:<ocid>``, ``org:PY-RUC-…``, ``bid:<ocid>:<bid id>``), so re-running the
flow produces the same graph. Organizations are resolved only through trusted identifier schemes; a party without
one gets an id scoped to its process and is reported as unresolved, never merged by name.
"""

from __future__ import annotations

import hashlib
import re
from datetime import UTC, datetime

from tendergraph.ingestion.publishers.base import Publisher
from tendergraph.services.outcomes import AwardFact, bid_outcome, tender_phase


def short_hash(*parts: object, n: int = 12) -> str:
    return hashlib.sha1("|".join(str(p) for p in parts).encode()).hexdigest()[:n]


def _day(s: str | None) -> str | None:
    return s[:10] if s else None


def _money(v: dict | None) -> tuple[float | None, str | None]:
    if not v or v.get("amount") is None:
        return None, (v or {}).get("currency")
    return float(v["amount"]), v.get("currency")


def _norm(s: str | None) -> str:
    return re.sub(r"\s+", " ", (s or "").strip().lower())


class Rows:
    """Accumulated nodes and relationships. A plain class: Prefect walks dataclass inputs field by field."""

    def __init__(self) -> None:
        self.nodes: dict[str, dict[str, dict]] = {}
        self.rels: dict[str, dict[tuple[str, str], dict]] = {}
        self.rejected: list[dict] = []

    def node(self, label: str, nid: str, props: dict) -> dict:
        bucket = self.nodes.setdefault(label, {})
        if nid in bucket:
            existing = bucket[nid]
            for k, v in props.items():
                if existing.get(k) is None and v is not None:
                    existing[k] = v
            return existing
        bucket[nid] = {"id": nid, **props}
        return bucket[nid]

    def rel(self, rtype: str, start: str, end: str, props: dict | None = None) -> None:
        self.rels.setdefault(rtype, {}).setdefault((start, end), props or {})

    def counts(self) -> dict:
        return {"nodes": {k: len(v) for k, v in self.nodes.items()}, "relationships": {k: len(v) for k, v in self.rels.items()}}


def normalize_record(record: dict, rows: Rows, pub: Publisher, now: str | None = None) -> None:
    now = now or datetime.now(UTC).isoformat(timespec="seconds")
    ocid = record.get("ocid")
    t = record.get("tender") or {}
    if not ocid or not t:
        rows.rejected.append({"ocid": ocid, "reason": "missing ocid or tender"})
        return
    src = pub.source_url(record)
    prov = {"source_type": "official_ocds", "source_url": src, "source_record_id": record.get("id"),
            "verification_status": "official", "created_at": now, "updated_at": now}
    tid = f"tender:{ocid}"

    # ---- organizations
    party_org: dict[str, str] = {}
    for p in record.get("parties") or []:
        pid = p.get("id")
        oid = pub.org_id(pid)
        resolved = oid is not None
        oid = oid or f"org:UNRESOLVED-{short_hash(ocid, pid or p.get('name'))}"
        party_org[pid] = oid
        ident = p.get("identifier") or {}
        roles = set(p.get("roles") or [])
        o = rows.node("Organization", oid, {
            "name": p.get("name"), "legal_name": ident.get("legalName"),
            "ruc": ident.get("id") if ident.get("scheme") == "PY-RUC" else None,
            "identifier": ident.get("id"), "id_scheme": ident.get("scheme"),
            "entity_type": ((p.get("details") or {}).get("legalEntityTypeDetail")),
            "region": ((p.get("address") or {}).get("region")), "resolved": resolved,
            "roles": set(), **{**prov, "source_field": "parties", "source_url": None},
        })
        o["roles"] |= roles

    def org_for(ref: dict | None) -> str | None:
        if not ref:
            return None
        if ref.get("id") in party_org:
            return party_org[ref["id"]]
        oid = pub.org_id(ref.get("id")) or f"org:UNRESOLVED-{short_hash(ocid, ref.get('id') or ref.get('name'))}"
        rows.node("Organization", oid, {"name": ref.get("name"), "resolved": not oid.startswith("org:UNRESOLVED"),
                                        "roles": set(), **{**prov, "source_field": "reference", "source_url": None}})
        party_org[ref.get("id")] = oid
        return oid

    buyer_id = org_for(record.get("buyer") or t.get("procuringEntity"))
    buyer_name = (record.get("buyer") or t.get("procuringEntity") or {}).get("name")
    if buyer_id:
        rows.nodes["Organization"][buyer_id]["roles"].add("buyer")
        rows.rel("PUBLISHES", buyer_id, tid, {"source_type": "official_ocds"})

    # ---- tender, lots, items, categories
    amount, currency = _money(t.get("value"))
    items = t.get("items") or []
    lots = t.get("lots") or []
    rows.node("Tender", tid, {
        "ocid": ocid, "title": t.get("title"), "description": t.get("description"), "status": t.get("status"),
        "status_details": t.get("statusDetails"), "procurement_method": t.get("procurementMethodDetails"),
        "main_category": t.get("mainProcurementCategoryDetails") or t.get("mainProcurementCategory"),
        "award_criteria": t.get("awardCriteriaDetails"), "amount": amount, "currency": currency,
        "date_published": _day(t.get("datePublished") or record.get("date")),
        "submission_deadline": _day((t.get("tenderPeriod") or {}).get("endDate")),
        "tender_start": _day((t.get("tenderPeriod") or {}).get("startDate")),
        "number_of_tenderers": t.get("numberOfTenderers"), "buyer_id": buyer_id, "buyer_name": buyer_name,
        "item_text": " | ".join(dict.fromkeys(i.get("description") or "" for i in items))[:4000] or None,
        "item_count": len(items), "lot_count": len(lots), "publisher": pub.key, **prov, "source_field": "tender",
    })
    lot_title = {}
    for lot in lots:
        lid = f"lot:{ocid}:{lot.get('id')}"
        lot_title[lot.get("id")] = lot.get("title")
        la, lc = _money(lot.get("value"))
        rows.node("Lot", lid, {"ocid": ocid, "lot_id": lot.get("id"), "title": lot.get("title"), "amount": la,
                               "currency": lc, "status": lot.get("status"), **prov, "source_field": "tender.lots"})
        rows.rel("HAS_LOT", tid, lid)
    item_by_desc: dict[str, list[str]] = {}
    for idx, it in enumerate(items):
        iid = f"item:{ocid}:{it.get('id') or idx}"
        unspsc = next((str(c["id"]) for c in it.get("additionalClassifications") or []
                       if c.get("scheme") == "UNSPSC" and c.get("id")), None)
        unit = it.get("unit") or {}
        ua, uc = _money(unit.get("value"))
        rows.node("Item", iid, {
            "ocid": ocid, "description": it.get("description"), "quantity": it.get("quantity"),
            "unit": unit.get("name"), "unit_amount": ua, "currency": uc,
            "classification": (it.get("classification") or {}).get("id"), "unspsc": unspsc,
            "lot": lot_title.get(it.get("relatedLot")) or it.get("relatedLot"), **prov, "source_field": "tender.items",
        })
        rows.rel("HAS_ITEM", tid, iid)
        if it.get("relatedLot") and it["relatedLot"] in lot_title:
            rows.rel("CONTAINS", f"lot:{ocid}:{it['relatedLot']}", iid)
        item_by_desc.setdefault(_norm(it.get("description")), []).append(iid)
        if unspsc:
            name = next((c.get("description") for c in it.get("additionalClassifications") or []
                         if c.get("scheme") == "UNSPSC"), None)
            cid = f"category:UNSPSC-{unspsc}"
            rows.node("Category", cid, {"code": unspsc, "name": name, "scheme": "UNSPSC",
                                        "source_type": "official_ocds"})
            rows.rel("CLASSIFIED_AS", tid, cid)

    # ---- awards and contracts
    award_facts: list[AwardFact] = []
    for idx, a in enumerate(record.get("awards") or []):
        aid = f"award:{ocid}:{a.get('id') or idx}"
        aa, ac = _money(a.get("value"))
        a_lots = sorted({i.get("relatedLot") for i in a.get("items") or [] if i.get("relatedLot")})
        suppliers = [org_for(s) for s in a.get("suppliers") or []]
        rows.node("Award", aid, {"ocid": ocid, "status": a.get("status"), "status_details": a.get("statusDetails"),
                                 "date": _day(a.get("date")), "amount": aa, "currency": ac,
                                 "lot_ids": ";".join(a_lots) or None, **prov, "source_field": "awards"})
        rows.rel("HAS_AWARD", tid, aid)
        for s in suppliers:
            rows.nodes["Organization"][s]["roles"].add("supplier")
            rows.rel("AWARDED_TO", aid, s, {"source_type": "official_ocds"})
        for lot in a_lots:
            if lot in lot_title:
                rows.rel("FOR_LOT", aid, f"lot:{ocid}:{lot}")
        if a_lots:
            for lot in a_lots:
                award_facts.append(AwardFact(set(suppliers), a.get("status"), lot))
        else:
            award_facts.append(AwardFact(set(suppliers), a.get("status"), None))
    award_ids = {a.get("id"): f"award:{ocid}:{a.get('id') or i}" for i, a in enumerate(record.get("awards") or [])}
    for idx, c in enumerate(record.get("contracts") or []):
        cid = f"contract:{ocid}:{c.get('id') or idx}"
        ca, cc = _money(c.get("value"))
        rows.node("Contract", cid, {"ocid": ocid, "status": c.get("status"), "amount": ca, "currency": cc,
                                    "date_signed": _day(c.get("dateSigned") or (c.get("period") or {}).get("startDate")),
                                    **prov, "source_field": "contracts"})
        if c.get("awardID") in award_ids:
            rows.rel("RESULTS_IN", award_ids[c["awardID"]], cid)

    # ---- bids: bid records, then tenderers and suppliers without one
    phase = tender_phase(t.get("status"), t.get("statusDetails"))
    covered: set[str] = set()

    def add_bid(bid_id: str, orgs: list[str], kind: str, status: str | None, lot: str | None,
                value: dict | None, field: str) -> str:
        orgs = list(dict.fromkeys(o for o in orgs if o))
        oc = bid_outcome(set(orgs), status, lot, phase, award_facts)
        ba, bc = _money(value)
        rows.node("Bid", bid_id, {
            "ocid": ocid, "bid_kind": kind, "status": status, "outcome": oc.outcome, "outcome_reason": oc.reason,
            "awarded_lots": oc.awarded_lots, "applicable_lots": oc.applicable_lots, "amount": ba, "currency": bc,
            "amount_basis": "bid_value" if ba is not None else None, "consortium": len(orgs) > 1,
            **prov, "source_field": field,
        })
        rows.rel("HAS_BID", tid, bid_id)
        for o in orgs:
            rows.nodes["Organization"][o]["roles"].add("tenderer")
            rows.rel("SUBMITTED_BY", bid_id, o, {"source_type": "official_ocds"})
            covered.add(o)
        if lot and lot in lot_title:
            rows.rel("FOR_LOT", bid_id, f"lot:{ocid}:{lot}")
        return bid_id

    for idx, b in enumerate((record.get("bids") or {}).get("details") or []):
        orgs = [org_for(x) for x in b.get("tenderers") or []]
        bid_id = add_bid(f"bid:{ocid}:{b.get('id') or idx}", orgs, "bid_record", b.get("status"),
                         b.get("relatedLot"), b.get("value"), "bids.details")
        total, complete, currencies = 0.0, bool(b.get("items")), set()
        for j, bi in enumerate(b.get("items") or []):
            unit = bi.get("unit") or {}
            ua, uc = _money(unit.get("value"))
            biid = f"biditem:{ocid}:{b.get('id') or idx}:{j}"
            rows.node("BidItem", biid, {"ocid": ocid, "description": bi.get("description"), "unit": unit.get("name"),
                                        "unit_amount": ua, "currency": uc, "source_type": "official_ocds",
                                        "source_field": "bids.details.items"})
            rows.rel("HAS_BID_ITEM", bid_id, biid)
            match = item_by_desc.get(_norm(bi.get("description")), [])
            if len(match) == 1:  # only an unambiguous description match links an offered price to an item
                rows.rel("OFFERS", biid, match[0], {"match": "description"})
                qty = rows.nodes["Item"][match[0]].get("quantity")
                if ua is not None and qty is not None:
                    total += ua * qty
                    currencies.add(uc)
                    continue
            complete = False
        bid = rows.nodes["Bid"][bid_id]
        # Bid records publish item prices, not totals; derive a total only when every item is priced and matched.
        if bid["amount"] is None and complete and len(currencies) == 1:
            bid.update(amount=round(total, 2), currency=currencies.pop(), amount_basis="sum_of_item_offers")
    others = [party_org[p["id"]] for p in record.get("parties") or [] if "tenderer" in (p.get("roles") or [])]
    others += [org_for(x) for x in t.get("tenderers") or []]
    others += [s for a in record.get("awards") or [] for s in (org_for(x) for x in a.get("suppliers") or [])]
    for o in dict.fromkeys(others):
        if o and o not in covered:
            add_bid(f"bid:{ocid}:tenderer:{o.removeprefix('org:')}", [o], "tenderer_record", None, None, None,
                    "parties[roles=tenderer]")

    # ---- documents
    for idx, d in enumerate(t.get("documents") or []):
        did = f"document:{ocid}:{d.get('id') or idx}"
        details = d.get("documentTypeDetails") or ""
        is_pliego = d.get("documentType") == "biddingDocuments" and any(m in details.lower() for m in pub.pliego_markers)
        rows.node("Document", did, {
            "ocid": ocid, "title": d.get("title"), "url": d.get("url"), "format": d.get("format"),
            "document_type": d.get("documentType"), "document_type_details": details or None,
            "date_published": _day(d.get("datePublished")), "is_pliego": is_pliego, "processed": False,
            **prov, "source_url": d.get("url"), "source_field": "tender.documents",
        })
        rows.rel("HAS_DOCUMENT", tid, did)

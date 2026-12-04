"""A small, fully known procurement world for tests: OCDS records go through the real normalizer, then into a fresh
RelateDB store with the production indexes. Embeddings are 4-dimensional keyword vectors so similarity is predictable.

World:
- MITIC (buyer) publishes T1 "switches y routers" (complete, NetCorp awarded over SecuSoft) and
  T2 "firewall perimetral" (complete, SecuSoft awarded over NetCorp).
- MOPC (buyer) publishes T3 "switches de acceso LAN" (active, has a processed pliego with requirements) and
  T4 "cableado estructurado" (complete, CableMax awarded, NetCorp unsuccessful).
"""

from __future__ import annotations

import math
from pathlib import Path

from tendergraph.graph.client import GraphClient
from tendergraph.graph.repository import BatchNode, BatchRel, IngestionBatch, apply_batch
from tendergraph.graph.schema import all_index_statements
from tendergraph.ingestion.publishers.paraguay import get_publisher
from tendergraph.ingestion.tasks.parquet import _prepare_org
from tendergraph.ingestion.transforms.ocds import Rows, normalize_record

DIMS = 4
KEYWORDS = (("switch", "router", "red", "lan"), ("firewall", "seguridad", "perimetral"), ("cable", "cableado"))


def fake_vector(text: str) -> list[float]:
    t = (text or "").lower()
    v = [float(sum(t.count(k) for k in group)) for group in KEYWORDS] + [0.3]
    n = math.sqrt(sum(x * x for x in v))
    return [x / n for x in v]


class FakeEmbedder:
    model, dims = "fake-keywords", DIMS

    def embed_one(self, text: str) -> list[float]:
        return fake_vector(text)

    def embed(self, texts, cache=None):
        return [fake_vector(t) for t in texts]


def party(ruc: str, name: str, *roles: str) -> dict:
    return {"id": f"PY-RUC-{ruc}", "name": name, "roles": list(roles),
            "identifier": {"scheme": "PY-RUC", "id": ruc, "legalName": name}}


MITIC = party("80000001-1", "Ministerio de Tecnologías (MITIC)", "buyer", "procuringEntity")
MOPC = party("80000002-1", "Ministerio de Obras Públicas (MOPC)", "buyer", "procuringEntity")
NETCORP = party("80000010-1", "NetCorp S.A.", "tenderer")
SECUSOFT = party("80000011-1", "SecuSoft S.R.L.", "tenderer")
CABLEMAX = party("80000012-1", "CableMax S.A.", "tenderer")


def ref(p: dict) -> dict:
    return {"id": p["id"], "name": p["name"]}


def item(i: str, desc: str, unspsc: str, qty: float, unit_amount: float | None = None) -> dict:
    it = {"id": i, "description": desc, "quantity": qty, "unit": {"name": "Unidad"},
          "classification": {"scheme": "catalogoNivel5DNCP", "id": f"{unspsc}-001"},
          "additionalClassifications": [{"scheme": "UNSPSC", "id": unspsc, "description": f"UNSPSC {unspsc}"}]}
    if unit_amount is not None:
        it["unit"]["value"] = {"amount": unit_amount, "currency": "PYG"}
    return it


def record(n: int, title: str, buyer: dict, status: str, items: list[dict], parties: list[dict], *,
           date: str, amount: float, awards: list[dict] = (), bids: list[dict] = (), documents: list[dict] = ()) -> dict:
    ocid = f"ocds-03ad3f-{n}00000-1"
    return {"ocid": ocid, "id": f"{n}00000-rec", "date": date, "buyer": ref(buyer),
            "parties": [buyer, *parties],
            "tender": {"id": str(n), "title": title, "description": title, "status": status,
                       "statusDetails": {"active": "Convocada", "complete": "Adjudicada"}[status],
                       "procurementMethodDetails": "Licitación Pública Nacional", "mainProcurementCategory": "goods",
                       "value": {"amount": amount, "currency": "PYG"}, "datePublished": date,
                       "tenderPeriod": {"startDate": date, "endDate": date.replace("-01T", "-20T")},
                       "items": items, "documents": list(documents),
                       "tenderers": [ref(p) for p in parties]},
            "awards": list(awards), "bids": {"details": list(bids)}}


T1 = record(1, "Adquisición de switches y routers", MITIC, "complete",
            [item("1", "Switch de 48 puertos", "43222612", 10, 9_000_000)], [NETCORP, SECUSOFT],
            date="2025-03-01T10:00:00Z", amount=100_000_000,
            awards=[{"id": "a1", "status": "active", "date": "2025-04-01T00:00:00Z",
                     "value": {"amount": 95_000_000, "currency": "PYG"}, "suppliers": [ref(NETCORP)]}],
            bids=[{"id": "b1", "status": "valid", "tenderers": [ref(NETCORP)],
                   "items": [{"description": "Switch de 48 puertos", "unit": {"name": "Unidad",
                              "value": {"amount": 9_500_000, "currency": "PYG"}}}]},
                  {"id": "b2", "status": "valid", "tenderers": [ref(SECUSOFT)],
                   "items": [{"description": "Switch de 48 puertos", "unit": {"name": "Unidad",
                              "value": {"amount": 11_000_000, "currency": "PYG"}}}]}])
T2 = record(2, "Provisión de firewall perimetral", MITIC, "complete",
            [item("1", "Firewall perimetral de nueva generación", "43233205", 2)], [NETCORP, SECUSOFT],
            date="2025-06-01T10:00:00Z", amount=300_000_000,
            awards=[{"id": "a1", "status": "active", "date": "2025-07-01T00:00:00Z",
                     "value": {"amount": 280_000_000, "currency": "PYG"}, "suppliers": [ref(SECUSOFT)]}])
T3 = record(3, "Switches de acceso para red LAN", MOPC, "active",
            [item("1", "Switch de acceso 24 puertos", "43222612", 30, 4_000_000)], [],
            date="2026-02-01T10:00:00Z", amount=150_000_000,
            documents=[{"id": "/LE3CwLAk8+b==", "title": "Pliego de bases y condiciones", "documentType": "biddingDocuments",
                        "documentTypeDetails": "Pliego de bases y condiciones", "format": "application/json",
                        "url": "https://www.contrataciones.gov.py/datos/api/v3/doc/pliego/3"}])
T4 = record(4, "Cableado estructurado de oficinas", MOPC, "complete",
            [item("1", "Punto de cableado categoría 6", "39121400", 200)], [NETCORP, CABLEMAX],
            date="2025-09-01T10:00:00Z", amount=80_000_000,
            awards=[{"id": "a1", "status": "active", "date": "2025-10-01T00:00:00Z",
                     "value": {"amount": 78_000_000, "currency": "PYG"}, "suppliers": [ref(CABLEMAX)]}])
RECORDS = [T1, T2, T3, T4]
OCID = {i + 1: r["ocid"] for i, r in enumerate(RECORDS)}
ORG = {name: f"org:{p['id']}" for name, p in
       (("mitic", MITIC), ("mopc", MOPC), ("netcorp", NETCORP), ("secusoft", SECUSOFT), ("cablemax", CABLEMAX))}
PLIEGO_DOC = f"document:{OCID[3]}:/LE3CwLAk8+b=="


def requirement_batch() -> IngestionBatch:
    """What the document flow writes for T3's pliego: one section, a mandatory ISO 27001 requirement, a mandatory
    Cisco authorization, and an optional switching capability."""
    o = OCID[3]
    sec = f"section:{o}:pliego:1"
    reqs = [("1", "certifications", "certification:iso-27001", "ISO 27001", "El oferente deberá contar con certificación ISO 27001.",
             "mandatory"),
            ("2", "brand_authorization", "brand:cisco", "Cisco", "Se requiere carta de autorización del fabricante Cisco.", "mandatory"),
            ("3", "technical_specifications", "capability:network-equipment-supply-switches-routers",
             "Network equipment supply (switches, routers)", "Experiencia en provisión de switches.", "optional")]
    rel_for = {"certifications": "REQUIRES_CERTIFICATION", "brand_authorization": "REQUIRES_BRAND",
               "technical_specifications": "REQUIRES_CAPABILITY"}
    label_for = {"certifications": "Certification", "brand_authorization": "Brand", "technical_specifications": "Capability"}
    kind_for = {"certifications": "certification", "brand_authorization": "brand", "technical_specifications": "capability"}
    nodes = [BatchNode(label="Document", id=PLIEGO_DOC, props={"processed": True, "section_count": 1}),
             BatchNode(label="DocumentSection", id=sec, props={
                 "ocid": o, "title": "Requisitos del oferente", "position": 1, "anchor": "requisitos",
                 "text": " ".join(r[4] for r in reqs), "source_url": "https://www.contrataciones.gov.py/doc/3",
                 "source_type": "document_extraction"}, embedding=fake_vector("switch red seguridad"))]
    rels = [BatchRel(type="HAS_SECTION", start=PLIEGO_DOC, end=sec)]
    for code, cat, eid, name, text, obligation in reqs:
        rid = f"requirement:{o}:{code}"
        nodes.append(BatchNode(label="Requirement", id=rid, props={
            "ocid": o, "requirement_code": code, "category": cat, "description": text.rstrip("."), "source_text": text,
            "obligation": obligation, "confidence": 0.9, "verification_status": "extracted",
            "extraction_method": "test"}, embedding=fake_vector(text)))
        nodes.append(BatchNode(label=label_for[cat], id=eid, props={"name": name, "kind": kind_for[cat]}))
        rels += [BatchRel(type="STATES", start=sec, end=rid), BatchRel(type=rel_for[cat], start=rid, end=eid)]
    return IngestionBatch(nodes=nodes, relationships=rels)


def build_store(path: Path) -> GraphClient:
    rows, pub = Rows(), get_publisher("paraguay_dncp")
    for r in RECORDS:
        normalize_record(r, rows, pub, "2026-01-01T00:00:00+00:00")
    assert not rows.rejected, rows.rejected
    db = GraphClient(path)
    for stmt in all_index_statements(DIMS):
        db.execute(stmt)
    stmts = []
    for label, bucket in rows.nodes.items():
        props = [_prepare_org(n) if label == "Organization" else n for n in bucket.values()]
        stmts.append((f"UNWIND $rows AS r CREATE (n:{label}) SET n = r", {"rows": props}))
    for rtype, bucket in rows.rels.items():
        for (a, b), p in bucket.items():
            la, lb = (_label(a), _label(b))
            stmts.append((f"MATCH (a:{la} {{id: $a}}), (b:{lb} {{id: $b}}) CREATE (a)-[r:{rtype}]->(b) SET r = $p",
                          {"a": a, "b": b, "p": p}))
    for t in rows.nodes["Tender"].values():
        stmts.append((f"MATCH (t:Tender {{id: $id}}) SET t.embedding = vector($v, {DIMS}, FLOAT32)",
                      {"id": t["id"], "v": fake_vector(f"{t['title']} {t.get('item_text') or ''}")}))
    db.write(stmts)
    apply_batch(db, requirement_batch(), DIMS)
    return db


def _label(node_id: str) -> str:
    from tendergraph.graph.schema import label_of

    return label_of(node_id)

"""Company knowledge profile and assertion lifecycle (FR-10, FR-12).

User-managed knowledge lives on a CompanyProfile node and its HAS_CAPABILITY / HOLDS_CERTIFICATION / AUTHORIZED_FOR
relationships, kept apart from official records. Agent proposals are KnowledgeAssertion nodes that change nothing
until approved. Approval supersedes older assertions about the same entity and materializes positive facts;
negative facts remove the entity; revoking removes what the assertion materialized.
"""

from __future__ import annotations

import re
import uuid
from datetime import UTC, datetime

from tendergraph.graph.client import GraphClient

PROFILE_ID = "profile:default"
KIND_REL = {"capability": "HAS_CAPABILITY", "certification": "HOLDS_CERTIFICATION", "brand": "AUTHORIZED_FOR"}
KIND_LABEL = {"capability": "Capability", "certification": "Certification", "brand": "Brand"}
PREDICATES = {
    "has_capability": ("capability", True), "lacks_capability": ("capability", False),
    "holds_certification": ("certification", True), "lacks_certification": ("certification", False),
    "authorized_for_brand": ("brand", True), "not_authorized_for_brand": ("brand", False),
}

DEMO_PROFILE = {
    "name": "Redes Andinas S.A. (fictional demo company)",
    "industry": "IT networking and infrastructure integrator",
    "description": "Fictional company used for the TenderGraph demonstration. Public procurement records are real.",
    "geographic_coverage": "Asunción, Central, Alto Paraná",
    "min_contract_value": 50_000_000.0, "max_contract_value": 3_000_000_000.0, "currency": "PYG",
    "restrictions": "No on-site services outside the listed departments.",
}
DEMO_ENTITIES = [
    ("capability", "Network equipment supply (switches, routers)", "verified"),
    ("capability", "Server and storage supply", "verified"),
    ("capability", "Structured cabling installation", "verified"),
    ("capability", "Firewall deployment and support", "unverified"),
    ("certification", "ISO 9001", "verified"),
    ("brand", "Fortinet", "verified"),
    ("brand", "HPE Aruba", "unverified"),
]


class Conflict(Exception):
    pass


class NotFound(Exception):
    pass


def now() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def canonical_name(kind: str, raw: str) -> str:
    """Normalize names so requirement entities and profile entities meet on one id."""
    name = re.sub(r"\s+", " ", raw.strip().strip(".,;:"))
    if kind == "certification":
        m = re.match(r"(?i)^iso\s*(?:/\s*iec\s*)?[- ]?(\d{4,5})(?:[:\-]\d{4})?", name)
        if m:
            return f"ISO {m.group(1)}"
    if kind == "brand" and name.isupper() and len(name) > 4:
        return name.title()
    return name[:1].upper() + name[1:]


def entity_id(kind: str, name: str) -> str:
    slug = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return f"{kind}:{slug}"


class CompanyService:
    def __init__(self, db: GraphClient):
        self.db = db

    # ---- profile -----------------------------------------------------------------------
    def ensure_demo_profile(self) -> None:
        if self.db.query("MATCH (p:CompanyProfile {id: $id}) RETURN p.id AS id", {"id": PROFILE_ID}):
            return
        self.db.write([("MERGE (p:CompanyProfile {id: $id}) SET p += $props",
                        {"id": PROFILE_ID, "props": {**DEMO_PROFILE, "source_type": "user_provided", "created_at": now(),
                                                     "updated_at": now()}})])
        for kind, name, status in DEMO_ENTITIES:
            self.add_entity(kind, name, status)

    def profile(self) -> dict:
        rows = self.db.query("MATCH (p:CompanyProfile {id: $id}) OPTIONAL MATCH (p)-[:REPRESENTS]->(o:Organization) "
                             "RETURN p, o.id AS org_id, o.name AS org_name, o.ruc AS org_ruc", {"id": PROFILE_ID})
        if not rows:
            raise NotFound("Company profile")
        p = {k: v for k, v in rows[0]["p"].items() if k != "labels"}
        p["entities"] = self.entities()
        p["organization"] = {"id": rows[0]["org_id"], "name": rows[0]["org_name"], "ruc": rows[0]["org_ruc"]} \
            if rows[0]["org_id"] else None
        p["official_experience"] = self.official_experience()
        return p

    def update_profile(self, data: dict) -> dict:
        org = data.pop("organization_id", None)
        stmts = [("MATCH (p:CompanyProfile {id: $id}) SET p += $props",
                  {"id": PROFILE_ID, "props": {**data, "updated_at": now()}}),
                 ("MATCH (p:CompanyProfile {id: $id})-[r:REPRESENTS]->() DELETE r", {"id": PROFILE_ID})]
        if org:
            if not self.db.query("MATCH (o:Organization {id: $id}) RETURN o.id", {"id": org}):
                raise NotFound("Organization")
            stmts.append(("MATCH (p:CompanyProfile {id: $id}), (o:Organization {id: $org}) MERGE (p)-[:REPRESENTS]->(o)",
                          {"id": PROFILE_ID, "org": org}))
        self.db.write(stmts)
        return self.profile()

    def official_experience(self, limit: int = 20) -> list[dict]:
        """Official OCDS history of the organization the profile represents, kept separate."""
        return self.db.query(
            "MATCH (:CompanyProfile {id: $pid})-[:REPRESENTS]->(o:Organization)<-[:SUBMITTED_BY]-(b:Bid)"
            "<-[:HAS_BID]-(t:Tender) RETURN t.ocid AS ocid, t.title AS title, t.buyer_name AS buyer_name,"
            " t.date_published AS date_published, b.outcome AS outcome, b.amount AS amount, b.currency AS currency "
            "ORDER BY t.date_published DESC LIMIT $n",
            {"pid": PROFILE_ID, "n": limit},
        )

    # ---- entities ----------------------------------------------------------------------
    def entities(self) -> list[dict]:
        rows = self.db.query(
            "MATCH (p:CompanyProfile {id: $id})-[r:HAS_CAPABILITY|HOLDS_CERTIFICATION|AUTHORIZED_FOR]->(e) "
            "RETURN e.id AS id, e.kind AS kind, e.name AS name, r.verification_status AS verification_status,"
            " r.source_type AS source_type, r.assertion_id AS assertion_id, r.updated_at AS updated_at,"
            " r.notes AS notes ORDER BY kind, name", {"id": PROFILE_ID})
        return rows

    def _entity_stmts(self, kind: str, name: str, status: str, source: str, assertion_id: str | None = None,
                      notes: str | None = None) -> tuple[str, list]:
        name = canonical_name(kind, name)
        eid = entity_id(kind, name)
        return eid, [
            (f"MERGE (e:{KIND_LABEL[kind]} {{id: $eid}}) ON CREATE SET e.name = $name, e.kind = $kind",
             {"eid": eid, "name": name, "kind": kind}),
            (f"MATCH (p:CompanyProfile {{id: $pid}}), (e:{KIND_LABEL[kind]} {{id: $eid}}) "
             f"MERGE (p)-[r:{KIND_REL[kind]}]->(e) SET r.verification_status = $status, r.source_type = $source,"
             " r.assertion_id = $aid, r.notes = $notes, r.updated_at = $now",
             {"pid": PROFILE_ID, "eid": eid, "status": status, "source": source, "aid": assertion_id,
              "notes": notes, "now": now()}),
        ]

    def add_entity(self, kind: str, name: str, verification_status: str = "unverified", notes: str | None = None) -> dict:
        _, stmts = self._entity_stmts(kind, name, verification_status, "user_provided", None, notes)
        self.db.write(stmts)
        return self.profile()

    def update_entity(self, eid: str, verification_status: str | None, notes: str | None) -> dict:
        sets, params = [], {"pid": PROFILE_ID, "eid": eid, "now": now()}
        if verification_status:
            sets.append("r.verification_status = $status")
            params["status"] = verification_status
        if notes is not None:
            sets.append("r.notes = $notes")
            params["notes"] = notes
        found = self.db.query("MATCH (:CompanyProfile {id: $pid})-[r]->(e {id: $eid}) RETURN e.id", params)
        if not found:
            raise NotFound("Entity")
        self.db.write([("MATCH (:CompanyProfile {id: $pid})-[r]->(e {id: $eid}) SET " + ", ".join(sets + ["r.updated_at = $now"]),
                        params)])
        return self.profile()

    def remove_entity(self, eid: str) -> dict:
        self.db.write([("MATCH (:CompanyProfile {id: $pid})-[r:HAS_CAPABILITY|HOLDS_CERTIFICATION|AUTHORIZED_FOR]->"
                        "(e {id: $eid}) DELETE r", {"pid": PROFILE_ID, "eid": eid})])
        return self.profile()

    # ---- assertions --------------------------------------------------------------------
    def list_assertions(self, status: str | None = None) -> list[dict]:
        rows = self.db.query(
            "MATCH (:CompanyProfile {id: $pid})-[:HAS_ASSERTION]->(a:KnowledgeAssertion) "
            "WHERE $status IS NULL OR a.status = $status RETURN a ORDER BY a.created_at DESC",
            {"pid": PROFILE_ID, "status": status},
        )
        return [{k: v for k, v in r["a"].items() if k != "labels"} for r in rows]

    def get_assertion(self, aid: str) -> dict:
        r = self.db.query("MATCH (a:KnowledgeAssertion {id: $id}) RETURN a", {"id": aid})
        if not r:
            raise NotFound("Assertion")
        return {k: v for k, v in r[0]["a"].items() if k != "labels"}

    def _create(self, predicate: str, object_value: str, status: str, source_type: str, evidence: str | None,
                confidence: float | None, session_id: str | None, expires_at: str | None) -> dict:
        kind = PREDICATES.get(predicate, (None,))[0]
        value = canonical_name(kind, object_value) if kind else object_value.strip()
        aid = f"assertion:{uuid.uuid4().hex[:12]}"
        props = {"subject": PROFILE_ID, "predicate": predicate, "object_value": value, "status": status,
                 "source": "conversation" if source_type == "agent_inferred" else "company_profile_page",
                 "source_type": source_type, "confidence": confidence, "verification_status": "unverified",
                 "evidence": evidence, "created_at": now(), "updated_at": now(), "session_id": session_id,
                 "expires_at": expires_at}
        self.db.write([("MATCH (p:CompanyProfile {id: $pid}) CREATE (a:KnowledgeAssertion {id: $id}) SET a += $props "
                        "CREATE (p)-[:HAS_ASSERTION]->(a)", {"pid": PROFILE_ID, "id": aid, "props": props})])
        return self.get_assertion(aid)

    def propose(self, predicate: str, object_value: str, evidence: str | None = None, confidence: float | None = 0.7,
                session_id: str | None = None) -> dict:
        """Agent proposals: stored as 'proposed' and change nothing until a user approves."""
        if predicate not in PREDICATES and predicate != "note":
            raise ValueError(f"Unknown predicate {predicate}")
        return self._create(predicate, object_value, "proposed", "agent_inferred", evidence, confidence, session_id, None)

    def create_approved(self, predicate: str, object_value: str, evidence: str | None = None,
                        expires_at: str | None = None) -> dict:
        a = self._create(predicate, object_value, "proposed", "user_provided", evidence, 1.0, None, expires_at)
        return self.approve(a["id"])

    def approve(self, aid: str, note: str | None = None) -> dict:
        a = self.get_assertion(aid)
        if a["status"] != "proposed":
            raise Conflict(f"Assertion is {a['status']}; only proposed assertions can be approved")
        stmts: list[tuple[str, dict]] = []
        kind_pos = PREDICATES.get(a["predicate"])
        if kind_pos:
            kind, positive = kind_pos
            related = [p for p, (k, _) in PREDICATES.items() if k == kind]
            stmts.append(("MATCH (:CompanyProfile {id: $pid})-[:HAS_ASSERTION]->(o:KnowledgeAssertion) "
                          "WHERE o.status = 'approved' AND o.predicate IN $preds AND o.object_value = $val "
                          "SET o.status = 'superseded', o.superseded_by = $id, o.updated_at = $now",
                          {"pid": PROFILE_ID, "preds": related, "val": a["object_value"], "id": aid, "now": now()}))
            eid = entity_id(kind, a["object_value"])
            if positive:
                source = "ai_proposed_user_approved" if a["source_type"] == "agent_inferred" else "user_provided"
                stmts += self._entity_stmts(kind, a["object_value"], "unverified", source, aid)[1]
            else:
                stmts.append((f"MATCH (:CompanyProfile {{id: $pid}})-[r:{KIND_REL[kind]}]->(e {{id: $eid}}) DELETE r",
                              {"pid": PROFILE_ID, "eid": eid}))
        stmts.append(("MATCH (a:KnowledgeAssertion {id: $id}) SET a.status = 'approved', a.updated_at = $now,"
                      " a.status_note = $note", {"id": aid, "now": now(), "note": note}))
        self.db.write(stmts)
        return self.get_assertion(aid)

    def reject(self, aid: str, note: str | None = None) -> dict:
        a = self.get_assertion(aid)
        if a["status"] != "proposed":
            raise Conflict(f"Assertion is {a['status']}; only proposed assertions can be rejected")
        self.db.write([("MATCH (a:KnowledgeAssertion {id: $id}) SET a.status = 'rejected', a.updated_at = $now,"
                        " a.status_note = $note", {"id": aid, "now": now(), "note": note})])
        return self.get_assertion(aid)

    def revoke(self, aid: str, note: str | None = None) -> dict:
        a = self.get_assertion(aid)
        if a["status"] != "approved":
            raise Conflict(f"Assertion is {a['status']}; only approved assertions can be revoked")
        self.db.write([
            ("MATCH (:CompanyProfile {id: $pid})-[r]->() WHERE r.assertion_id = $id DELETE r", {"pid": PROFILE_ID, "id": aid}),
            ("MATCH (a:KnowledgeAssertion {id: $id}) SET a.status = 'revoked', a.updated_at = $now, a.status_note = $note",
             {"id": aid, "now": now(), "note": note}),
        ])
        return self.get_assertion(aid)

    def set_status(self, aid: str, status: str, note: str | None = None) -> dict:
        return {"approved": self.approve, "rejected": self.reject, "revoked": self.revoke}[status](aid, note)

    def negative_facts(self) -> dict[str, dict]:
        """Approved 'lacks' assertions by entity id: confirmed gaps the assessment may treat as not met."""
        out = {}
        for a in self.list_assertions("approved"):
            kind_pos = PREDICATES.get(a["predicate"])
            if kind_pos and not kind_pos[1]:
                out[entity_id(kind_pos[0], a["object_value"])] = a
        return out

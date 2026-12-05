"""API contract tests over the fixture world in tests/fixtures.py. Expected values are worked out by hand from it."""

from __future__ import annotations

import json

import pytest

from tendergraph.agents.tools import validate_readonly
from tests.fixtures import OCID, ORG, PLIEGO_DOC

API = "/api/v1"


def test_bidders_outcomes_and_derived_bid_totals(client):
    r = client.get(f"{API}/tenders/{OCID[1]}/bidders").json()
    by_org = {b["orgs"][0]["id"]: b for b in r["bids"]}
    assert by_org[ORG["netcorp"]]["outcome"] == "awarded"
    assert by_org[ORG["secusoft"]]["outcome"] == "unsuccessful"
    # Item offers x quantity (10): NetCorp 9.5M, SecuSoft 11M per unit.
    assert by_org[ORG["netcorp"]]["amount"] == 95_000_000
    assert by_org[ORG["secusoft"]]["amount"] == 110_000_000
    assert by_org[ORG["netcorp"]]["amount_basis"] == "sum_of_item_offers"


def test_similar_tenders_need_more_than_a_shared_buyer(client):
    items = client.get(f"{API}/tenders/{OCID[3]}/similar").json()["items"]
    # T1 shares the switch category; T4 only shares the buyer (MOPC) and T2 neither, so both are excluded.
    assert [t["ocid"] for t in items] == [OCID[1]]
    assert any("categor" in reason for reason in items[0]["reasons"])


def test_likely_competitors_come_from_similar_history(client):
    items = client.get(f"{API}/tenders/{OCID[3]}/competitors").json()["items"]
    assert {c["id"] for c in items} == {ORG["netcorp"], ORG["secusoft"]}
    netcorp = next(c for c in items if c["id"] == ORG["netcorp"])
    assert [t["ocid"] for t in netcorp["evidence_tenders"]] == [OCID[1]]


def test_organization_intelligence_win_rate(client):
    i = client.get(f"{API}/organizations/{ORG['netcorp']}/intelligence").json()
    # NetCorp: won T1, lost T2 and T4.
    assert i["participations"] == 3
    assert i["awarded_processes"] == 1 and i["unsuccessful_processes"] == 2
    assert i["win_rate"] == pytest.approx(1 / 3, abs=1e-3)
    competitors = {c["id"]: c for c in i["frequent_competitors"]}
    assert competitors[ORG["secusoft"]]["shared_processes"] == 2


def test_requirements_keep_source_and_entities(client):
    reqs = client.get(f"{API}/tenders/{OCID[3]}/requirements").json()
    assert len(reqs) == 3
    iso = next(r for r in reqs if r["category"] == "certifications")
    assert iso["obligation"] == "mandatory" and iso["document_id"] == PLIEGO_DOC
    assert iso["needs"] == [{"id": "certification:iso-27001", "kind": "certification", "name": "ISO 27001"}]


def test_assessment_follows_company_knowledge(client):
    url = f"{API}/tenders/{OCID[3]}/assessments"
    # Demo profile has neither ISO 27001 nor Cisco: missing evidence means verify, not unmet.
    a = client.post(url).json()
    assert a["recommendation"] == "conditional"
    assert a["unmet_requirements"] == []
    assert {r["category"] for r in a["requirements_to_verify"]} == {"certifications", "brand_authorization"}

    # A confirmed negative fact makes a mandatory requirement unmet.
    k = client.post(f"{API}/company-profile/knowledge",
                    json={"predicate": "lacks_certification", "object_value": "ISO/IEC 27001:2022"}).json()
    assert k["status"] == "approved"
    a = client.post(url).json()
    assert a["recommendation"] == "not_recommended"
    assert [r["category"] for r in a["unmet_requirements"]] == ["certifications"]

    # Revoking it and adding verified entities makes every mandatory requirement met.
    assert client.delete(f"{API}/company-profile/knowledge/{k['id']}").json()["status"] == "revoked"
    for kind, name in (("certification", "iso 27001"), ("brand", "CISCO")):
        client.post(f"{API}/company-profile/entities",
                    json={"kind": kind, "name": name, "verification_status": "verified"})
    assert client.post(url).json()["recommendation"] == "recommended"


def test_agent_proposals_need_approval(client):
    from tendergraph.main import create_app  # noqa: F401 - the client fixture already started the app

    state = client.app.state.tg
    p = state.services.company.propose("holds_certification", "ISO 27001", "User said so", 0.8, None)
    names = lambda: {e["name"] for e in client.get(f"{API}/company-profile").json()["entities"]}  # noqa: E731
    assert "ISO 27001" not in names()
    assert client.post(f"{API}/knowledge-proposals/{p['id']}/approve").json()["status"] == "approved"
    assert "ISO 27001" in names()
    assert client.post(f"{API}/knowledge-proposals/{p['id']}/approve").status_code == 409


def test_neighbors_are_bounded_and_mix_relationship_types(client):
    from tendergraph.api.graph import _round_robin

    g = client.get(f"{API}/graph/nodes/{ORG['netcorp']}/neighbors", params={"limit": 2}).json()
    official = [e for e in g["edges"] if not e["derived"]]
    assert len(official) == 2
    # Each bid and award is named after its tender and linked to that tender's buyer by a derived edge.
    by_id = {n["id"]: n for n in g["nodes"]}
    for e in official:
        n = by_id[e["source"]]
        assert n["label"].endswith(n["properties"]["tender_title"])
        assert any(d["source"] == n["id"] and d["target"] == n["properties"]["buyer_id"] for d in g["edges"] if d["derived"])
        assert by_id[n["properties"]["buyer_id"]]["properties"]["is_buyer"]
    # One node per tender: the award where NetCorp won (T1, where it also bid), a single "Lost" bid elsewhere.
    full = client.get(f"{API}/graph/nodes/{ORG['netcorp']}/neighbors", params={"limit": 50}).json()
    per_tender = {n["properties"]["ocid"]: n for n in full["nodes"] if n["type"] in ("Bid", "Award")}
    assert len(per_tender) == len([n for n in full["nodes"] if n["type"] in ("Bid", "Award")])
    assert per_tender[OCID[1]]["type"] == "Award"
    assert per_tender[OCID[4]]["label"] == "Lost · Cableado estructurado de oficinas"
    # A busy relationship type listed first must not crowd out the others.
    rows = [{"t": "HAS_BID", "i": i} for i in range(5)] + [{"t": "HAS_AWARD", "i": 9}, {"t": "PUBLISHES", "i": 8}]
    assert [r["t"] for r in _round_robin(rows, 4)] == ["HAS_BID", "HAS_AWARD", "PUBLISHES", "HAS_BID"]
    # Expanding an award links each other bidder straight to it, with the bid's outcome; the winner is not repeated.
    t1 = client.get(f"{API}/graph/nodes/tender:{OCID[1]}/neighbors").json()
    award = next(n["id"] for n in t1["nodes"] if n["type"] == "Award")
    assert sorted(n["label"] for n in t1["nodes"] if n["type"] == "Bid") == ["Lost", "Won"]  # bids in their own tender
    a = client.get(f"{API}/graph/nodes/{award}/neighbors").json()
    assert [(e["source"], e["derived"], e["properties"]["outcome"]) for e in a["edges"] if e["label"] == "COMPETED_FOR"] == \
        [(ORG["secusoft"], True, "unsuccessful")]
    assert not any(n["type"] == "Bid" for n in a["nodes"])
    assert client.get(f"{API}/graph/nodes/tender:ocds-missing-1/neighbors").status_code == 404
    assert client.get(f"{API}/graph/nodes/nolabel:1").status_code == 404
    # DNCP document ids contain '/'.
    doc = client.get(f"{API}/graph/nodes/{PLIEGO_DOC}/neighbors").json()
    assert "HAS_SECTION" in {e["label"] for e in doc["edges"]}
    assert client.get(f"{API}/graph/nodes/{PLIEGO_DOC}").json()["connections"]["HAS_SECTION"] == 1


@pytest.mark.parametrize("q", ['"switches y routers"', "switch AND (router", "C++ / firewall!", "¿?"])
def test_free_text_queries_never_fail(client, q):
    assert client.get(f"{API}/tenders", params={"q": q}).status_code == 200
    assert client.get(f"{API}/organizations", params={"q": q}).status_code == 200
    assert client.get(f"{API}/search", params={"q": q}).status_code == 200


def test_multi_word_search_matches_any_word(client):
    ocids = {t["ocid"] for t in client.get(f"{API}/tenders", params={"q": '"firewall cableado"'}).json()["items"]}
    assert ocids == {OCID[2], OCID[4]}


def test_hybrid_search_finds_requirements(client):
    r = client.get(f"{API}/search", params={"q": "certificación ISO 27001", "target": "requirements"}).json()
    assert r["items"][0]["id"] == f"requirement:{OCID[3]}:1"
    assert "fulltext" in r["items"][0]["matched_by"]


def test_internal_batches_require_token_and_reject_official_labels(client):
    url = f"{API}/internal/ingestion/batches"
    batch = {"nodes": [{"label": "Document", "id": PLIEGO_DOC, "props": {"processing_error": None}}]}
    assert client.post(url, json=batch).status_code == 401
    assert client.post(url, json=batch, headers={"Authorization": "Bearer wrong"}).status_code == 401
    bad = {"nodes": [{"label": "Organization", "id": ORG["netcorp"], "props": {"name": "Hijacked"}}]}
    assert client.post(url, json=bad, headers={"Authorization": "Bearer secret-token"}).status_code == 422
    ok = client.post(url, json=batch, headers={"Authorization": "Bearer secret-token"})
    assert ok.status_code == 200 and ok.json()["nodes"] == 1


@pytest.mark.parametrize("query", [
    "MATCH (n) DETACH DELETE n",
    "MATCH (n:Tender) SET n.title = 'x' RETURN n",
    "CREATE (n:Tender {id: 'x'})",
    "MATCH (n) RETURN n; MATCH (m) DELETE m",
    "LOAD CSV FROM 'http://x' AS row RETURN row",
    "CALL db.labels()",
    "MATCH (n) RETURN n /* sneaky */",
])
def test_readonly_cypher_rejects_writes(query):
    with pytest.raises(ValueError):
        validate_readonly(query)


@pytest.mark.parametrize("prompt, lang", [
    ("Who are the likely competitors for this tender?", "English"),
    ("¿Quiénes son los competidores probables de esta licitación?", "Spanish"),
    ("Which suppliers win most licitaciones de equipos de red?", "English"),
    ("cuánto se pagó por switches en 2025", "Spanish"),
])
def test_reply_language_follows_the_user(prompt, lang):
    from tendergraph.agents.instructions import reply_language

    assert reply_language(prompt) == lang


def test_readonly_cypher_allows_reads_and_bounds_rows():
    assert validate_readonly("MATCH (t:Tender) WHERE t.title CONTAINS 'create' RETURN t.id").endswith("LIMIT 50")
    assert validate_readonly("MATCH (t:Tender) RETURN t.id LIMIT 5").endswith("LIMIT 5")


def _events(client, sid: str, content: str) -> list[tuple[str, dict]]:
    out, name = [], None
    with client.stream("POST", f"{API}/agent/sessions/{sid}/messages", json={"content": content}) as r:
        assert r.status_code == 200
        for line in r.iter_lines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                out.append((name, json.loads(line[6:])))
    return out


def test_agent_streams_tools_evidence_and_keeps_history(store, settings):
    from fastapi.testclient import TestClient
    from pydantic_ai.models.test import TestModel

    from tendergraph.main import create_app

    answer = "NetCorp S.A. won this tender [E1]. Both are likely competitors on similar tenders [E2]."
    model = TestModel(call_tools=["get_tender_bidders", "find_likely_competitors"], custom_output_text=answer)
    with TestClient(create_app(settings, db=store, model=model)) as c:
        sid = c.post(f"{API}/agent/sessions", json={"tender_ocid": OCID[1]}).json()["id"]
        events = _events(c, sid, "Who bid on this tender?")
        names = [n for n, _ in events]
        assert names[0] == "status" and names[-1] == "done"
        started = {d["tool"] for n, d in events if n == "tool_started"}
        assert started == {"get_tender_bidders", "find_likely_competitors"}
        done = events[-1][1]
        assert {e["tool"] for e in done["evidence"]} == started
        bidders = next(e for e in done["evidence"] if e["tool"] == "get_tender_bidders")
        assert {ORG["netcorp"], ORG["secusoft"], f"tender:{OCID[1]}"} <= set(bidders["node_ids"])
        # Abbreviations such as "S.A." do not end a sentence; each claim keeps its own citation.
        assert done["summary"] == "NetCorp S.A. won this tender."
        assert done["claims"] == [{"text": "NetCorp S.A. won this tender.", "evidence_ids": ["E1"]},
                                  {"text": "Both are likely competitors on similar tenders.", "evidence_ids": ["E2"]}]
        assert all(e["cited"] for e in done["evidence"])
        graph = next(d for n, d in events if n == "graph")
        assert ORG["netcorp"] in {n["id"] for n in graph["nodes"]}

        _events(c, sid, "And who won?")
        history = c.get(f"{API}/agent/sessions/{sid}/messages").json()
        assert [m["role"] for m in history] == ["user", "assistant"] * 2
        assert c.get(f"{API}/agent/sessions/{'0' * 32}/messages").status_code == 404


def test_agent_disabled_without_llm(store, settings):
    from fastapi.testclient import TestClient

    from tendergraph.main import create_app

    settings.llm_provider = ""
    with TestClient(create_app(settings, db=store)) as c:
        assert c.get(f"{API}/config/features").json()["ai_analyst"] is False
        sid = c.post(f"{API}/agent/sessions", json={}).json()["id"]
        assert [n for n, _ in _events(c, sid, "hello")] == ["error"]

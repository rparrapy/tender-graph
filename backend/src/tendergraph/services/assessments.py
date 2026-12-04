"""Bid/no-bid assessment (FR-11, 13.3). Deterministic: rules decide every status and the recommendation. An LLM
only writes the executive summary from these results; it cannot change a status.

Rules: a confirmed unmet mandatory requirement prevents a positive recommendation; missing evidence is `unknown`,
never `not_met`; no win probabilities; unverified company claims are flagged for verification.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Literal

from tendergraph.services.company import CompanyService
from tendergraph.services.competitors import CompetitorService
from tendergraph.services.tenders import TenderService

Status = Literal["met", "not_met", "unknown", "not_applicable"]
Recommendation = Literal["recommended", "conditional", "not_recommended", "insufficient_information"]
VERIFIED = ("verified",)


@dataclass
class Match:
    status: Status
    reason: str
    matched_entity: str | None = None
    needs_verification: bool = False


def match_requirement(req: dict, entities: dict[str, dict], negatives: dict[str, dict]) -> Match:
    if req["category"] == "evaluation_criteria":
        return Match("not_applicable", "Evaluation criterion, not a condition a bidder meets")
    needs = [n for n in req.get("needs") or [] if n and n.get("id")]
    if needs:
        results = []
        for n in needs:
            if n["id"] in negatives:
                results.append(Match("not_met", f"Company confirmed it lacks {n['kind']} '{n['name']}'", n["name"]))
            elif n["id"] in entities:
                e = entities[n["id"]]
                verified = e["verification_status"] in VERIFIED
                results.append(Match("met", f"Profile lists {n['kind']} '{e['name']}'"
                                     + ("" if verified else " (unverified claim)"), e["name"], not verified))
            else:
                results.append(Match("unknown", f"No evidence of {n['kind']} '{n['name']}' in the profile"))
        for s in ("not_met", "unknown", "met"):
            for m in results:
                if m.status == s:
                    if s == "met":
                        m.needs_verification = any(x.needs_verification for x in results)
                    return m
    if req["category"] == "brand_authorization":
        return Match("unknown", "Brand authorization required but no brand identified; check the source text")
    return Match("unknown", "Requires review against company documentation")


def _dim(items: list[dict]) -> dict:
    if not items:
        return {"status": "unknown", "detail": "No requirements in this dimension"}
    c = {s: sum(e["status"] == s for e in items) for s in ("met", "not_met", "unknown")}
    mandatory_unmet = any(e["status"] == "not_met" and e["obligation"] == "mandatory" for e in items)
    status = "not_met" if mandatory_unmet else "met" if c["met"] == len(items) else "partial" if c["met"] else "unknown"
    return {"status": status, "detail": f"{c['met']} met, {c['not_met']} not met, {c['unknown']} to verify", **c}


def _template_summary(rec: str, met: list, unmet: list, verify: list, risks: list, total: int) -> str:
    if rec == "insufficient_information":
        return ("No requirements have been extracted from this tender's documents yet, so fit cannot be judged. "
                "Competitors and pricing are still available.")
    s = f"Of {total} extracted requirements, {len(met)} are matched by the company profile and {len(verify)} need verification."
    if unmet:
        s += f" {len(unmet)} mandatory requirement(s) are confirmed unmet, so the tender is not recommended as is."
    if risks:
        s += " Commercial risks: " + "; ".join(risks) + "."
    return s


class AssessmentService:
    def __init__(self, tenders: TenderService, competitors: CompetitorService, company: CompanyService):
        self.tenders, self.competitors, self.company = tenders, competitors, company

    def assess(self, ocid: str) -> dict | None:
        tender = self.tenders.get(ocid)
        if not tender:
            return None
        profile = self.company.profile()
        entities = {e["id"]: e for e in profile["entities"]}
        negatives = self.company.negative_facts()
        reqs = self.tenders.requirements(ocid)
        evaluated = []
        for r in reqs:
            m = match_requirement(r, entities, negatives)
            evaluated.append({**r, "status": m.status, "reason": m.reason, "matched_entity": m.matched_entity,
                              "needs_verification": m.needs_verification})
        mandatory = [e for e in evaluated if e["obligation"] == "mandatory"]
        unmet = [e for e in evaluated if e["status"] == "not_met"]
        unmet_mandatory = [e for e in unmet if e["obligation"] == "mandatory"]
        met = [e for e in evaluated if e["status"] == "met"]
        verify = [e for e in evaluated if e["status"] == "unknown" or (e["status"] == "met" and e["needs_verification"])]

        risks = []
        amt, cur = tender.get("amount"), tender.get("currency")
        if amt is not None and cur == profile.get("currency"):
            if profile.get("max_contract_value") and amt > profile["max_contract_value"]:
                risks.append("Estimated value exceeds the largest contract the company delivers")
            if profile.get("min_contract_value") and amt < profile["min_contract_value"]:
                risks.append("Estimated value is below the company's minimum contract size")
        elif amt is not None and profile.get("currency") and cur != profile.get("currency"):
            risks.append(f"Tender currency {cur} differs from the profile currency; value range not compared")
        if tender.get("status") != "active":
            risks.append(f"Tender is not open for bids (status: {tender.get('status_details') or tender.get('status')})")
        comp = self.competitors.likely_competitors(ocid, limit=5)
        pricing_bids = sum(1 for b in self.tenders.bidders(ocid)["bids"] if b["amount"] is not None)

        dims = {
            "eligibility": _dim([e for e in evaluated if e["category"] in ("legal_eligibility", "administrative_documents",
                                                                           "financial_capacity")]),
            "technical_capability": _dim([e for e in evaluated if e["category"] in (
                "technical_specifications", "certifications", "brand_authorization", "delivery_conditions",
                "warranty_and_support")]),
            "previous_experience": _dim([e for e in evaluated if e["category"] == "previous_experience"]),
            "competitive_landscape": {"status": "info", "detail": f"{len(comp['items'])} likely competitors from "
                                                                  f"{comp['similar_considered']} similar historical tenders"},
            "historical_pricing": {"status": "info" if pricing_bids else "unknown",
                                   "detail": f"{pricing_bids} priced bids on this tender; see Pricing for comparables"},
            "commercial_preferences": {"status": "risk" if risks else "ok", "detail": "; ".join(risks) or
                                       "Within the profile's value range"},
            "information_completeness": {"status": "ok" if reqs else "unknown",
                                         "detail": f"{len(reqs)} extracted requirements" if reqs else
                                         "No requirements extracted for this tender yet"},
        }

        if not reqs:
            rec: Recommendation = "insufficient_information"
        elif unmet_mandatory:
            rec = "not_recommended"
        elif any(e["status"] == "unknown" or e["needs_verification"] for e in mandatory) or risks:
            rec = "conditional"
        else:
            rec = "recommended"

        steps = []
        for e in unmet_mandatory[:5]:
            steps.append(f"Resolve unmet mandatory requirement: {e['description']}")
        for e in [x for x in verify if x["obligation"] == "mandatory"][:5]:
            steps.append(f"Verify: {e['description']}")
        if comp["items"]:
            steps.append("Review historical offers of " + ", ".join(c["name"] for c in comp["items"][:3]))

        evidence = [{"id": e["id"], "kind": "requirement", "label": e["description"], "source_url": e["document_url"],
                     "quote": e["source_text"]} for e in evaluated if e["status"] in ("met", "not_met")][:30]
        evidence += [{"id": c["id"], "kind": "organization", "label": c["name"], "source_url": None,
                      "quote": f"{c['signals']['participation']} similar tenders"} for c in comp["items"]]
        return {
            "ocid": ocid, "tender_title": tender.get("title"), "profile_name": profile.get("name"),
            "recommendation": rec, "summary": _template_summary(rec, met, unmet_mandatory, verify, risks, len(reqs)),
            "dimensions": dims, "matched_requirements": met, "unmet_requirements": unmet,
            "requirements_to_verify": verify,
            "not_applicable": [e for e in evaluated if e["status"] == "not_applicable"],
            "likely_competitors": comp["items"], "commercial_risks": risks, "next_steps": steps, "evidence": evidence,
            "knowledge_used": [{"kind": e["kind"], "name": e["name"], "verification_status": e["verification_status"],
                                "assertion_id": e.get("assertion_id")} for e in profile.get("entities", [])]
                              + [{"kind": "negative_fact", "name": a["object_value"], "verification_status": "user_confirmed",
                                  "assertion_id": a["id"]} for a in negatives.values()],
            "methodology": "Requirements extracted from the tender's pliego are matched deterministically against "
                           "the company profile through shared capability, certification and brand entities. Missing "
                           "evidence is 'to verify', never 'not met'; only a fact the company confirmed makes a "
                           "requirement not met. The recommendation follows fixed rules and is not a win probability.",
            "generated_at": datetime.now(UTC).isoformat(timespec="seconds"),
        }

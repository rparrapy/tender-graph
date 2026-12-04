from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Path, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, not_found, run

router = APIRouter(prefix="/tenders", tags=["tenders"])
OCID = r"^ocds-[A-Za-z0-9-]+$"


async def _exists(st: AppState, ocid: str) -> None:
    if not await st.services.db.aquery("MATCH (t:Tender {ocid: $ocid}) RETURN t.id", {"ocid": ocid}):
        raise not_found("Tender")


@router.get("", response_model=s.TenderPage)
async def search_tenders(
    st: AppState = Depends(get_state),
    q: str | None = Query(None, max_length=200),
    status: Literal["active", "complete", "cancelled", "unsuccessful", "planning"] | None = None,
    buyer_id: str | None = Query(None, pattern=r"^org:"),
    category: str | None = Query(None, pattern=r"^\d{2,8}$"),
    currency: str | None = Query(None, pattern=r"^[A-Z]{3}$"),
    min_amount: float | None = Query(None, ge=0),
    max_amount: float | None = Query(None, ge=0),
    date_from: str | None = Query(None, pattern=r"^\d{4}-\d{2}(-\d{2})?$"),
    date_to: str | None = Query(None, pattern=r"^\d{4}-\d{2}(-\d{2})?$"),
    sort: Literal["date", "amount", "deadline", "relevance"] = "date",
    page: int = Query(1, ge=1, le=500),
    page_size: int = Query(20, ge=1, le=100),
):
    return await run(st.services.tenders.search, q=q, status=status, buyer_id=buyer_id, category=category,
                     currency=currency, min_amount=min_amount, max_amount=max_amount, date_from=date_from,
                     date_to=date_to, page=page, page_size=page_size, sort=sort)


@router.get("/{ocid}", response_model=s.TenderDetail)
async def get_tender(ocid: str = Path(pattern=OCID), st: AppState = Depends(get_state)):
    t = await run(st.services.tenders.get, ocid)
    if not t:
        raise not_found("Tender")
    return t


@router.get("/{ocid}/bidders", response_model=s.BiddersResponse)
async def bidders(ocid: str, st: AppState = Depends(get_state)):
    await _exists(st, ocid)
    return await run(st.services.tenders.bidders, ocid)


@router.get("/{ocid}/similar", response_model=s.SimilarResponse)
async def similar(ocid: str, st: AppState = Depends(get_state), limit: int = Query(15, ge=1, le=40)):
    await _exists(st, ocid)
    return await run(st.services.tenders.similar, ocid, limit)


@router.get("/{ocid}/competitors", response_model=s.CompetitorsResponse)
async def competitors(ocid: str, st: AppState = Depends(get_state), limit: int = Query(15, ge=1, le=40)):
    await _exists(st, ocid)
    return await run(st.services.competitors.likely_competitors, ocid, limit)


@router.get("/{ocid}/pricing", response_model=s.PricingResponse)
async def pricing(ocid: str, st: AppState = Depends(get_state)):
    await _exists(st, ocid)
    return await run(st.services.pricing.for_tender, ocid)


@router.get("/{ocid}/documents", response_model=list[s.DocumentRow])
async def documents(ocid: str, st: AppState = Depends(get_state)):
    await _exists(st, ocid)
    return await run(st.services.tenders.documents, ocid)


@router.get("/{ocid}/requirements", response_model=list[s.RequirementRow])
async def requirements(ocid: str, st: AppState = Depends(get_state), category: str | None = Query(None, max_length=40)):
    await _exists(st, ocid)
    return await run(st.services.tenders.requirements, ocid, category)


@router.get("/{ocid}/graph", response_model=s.GraphResponse)
async def graph(ocid: str, st: AppState = Depends(get_state)):
    await _exists(st, ocid)
    cfg = st.services.settings
    return await run(st.services.tenders.graph, ocid, cfg.max_graph_nodes, cfg.max_graph_edges)


@router.post("/{ocid}/assessments", response_model=s.Assessment)
async def assess(ocid: str, st: AppState = Depends(get_state)):
    a = await run(st.services.assessments.assess, ocid)
    if not a:
        raise not_found("Tender")
    summary = getattr(st.analyst, "summarize_assessment", None)
    if summary and st.analyst.enabled:
        a["ai_summary"] = await summary(a)
    return a

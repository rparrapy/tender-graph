from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, not_found, run

router = APIRouter(prefix="/organizations", tags=["organizations"])


@router.get("", response_model=s.OrganizationPage)
async def search(st: AppState = Depends(get_state), q: str | None = Query(None, max_length=200),
                 role: Literal["buyer", "tenderer", "supplier"] | None = None,
                 page: int = Query(1, ge=1, le=500), page_size: int = Query(20, ge=1, le=100)):
    return await run(st.services.competitors.search, q, role, page, page_size)


async def _get(st: AppState, org_id: str) -> dict:
    o = await run(st.services.competitors.get, org_id)
    if not o:
        raise not_found("Organization")
    return o


@router.get("/{org_id}", response_model=s.OrganizationDetail)
async def get(org_id: str, st: AppState = Depends(get_state)):
    return await _get(st, org_id)


@router.get("/{org_id}/intelligence", response_model=s.OrganizationIntelligence)
async def intelligence(org_id: str, st: AppState = Depends(get_state)):
    await _get(st, org_id)
    return await run(st.services.competitors.intelligence, org_id)


@router.get("/{org_id}/competitors", response_model=list[s.FrequentCompetitor])
async def competitors(org_id: str, st: AppState = Depends(get_state)):
    await _get(st, org_id)
    return await run(st.services.competitors.frequent_competitors, org_id)


@router.get("/{org_id}/graph", response_model=s.GraphResponse)
async def graph(org_id: str, st: AppState = Depends(get_state)):
    await _get(st, org_id)
    cfg = st.services.settings
    return await run(st.services.competitors.graph, org_id, cfg.max_graph_nodes, cfg.max_graph_edges)

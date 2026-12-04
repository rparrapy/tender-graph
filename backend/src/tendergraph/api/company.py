from __future__ import annotations

from collections.abc import Callable

from fastapi import APIRouter, Depends, HTTPException, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, run
from tendergraph.services.company import Conflict, NotFound

router = APIRouter(tags=["company"])


async def _call(fn: Callable, *args, **kwargs):
    try:
        return await run(fn, *args, **kwargs)
    except NotFound as e:
        raise HTTPException(404, f"{e} not found") from None
    except Conflict as e:
        raise HTTPException(409, str(e)) from None
    except ValueError as e:
        raise HTTPException(422, str(e)) from None


@router.get("/company-profile", response_model=s.CompanyProfile)
async def get_profile(st: AppState = Depends(get_state)):
    return await _call(st.services.company.profile)


@router.put("/company-profile", response_model=s.CompanyProfile)
async def put_profile(body: s.CompanyProfileUpdate, st: AppState = Depends(get_state)):
    return await _call(st.services.company.update_profile, body.model_dump())


@router.post("/company-profile/entities", response_model=s.CompanyProfile)
async def add_entity(body: s.EntityCreate, st: AppState = Depends(get_state)):
    return await _call(st.services.company.add_entity, body.kind, body.name, body.verification_status, body.notes)


@router.patch("/company-profile/entities/{entity_id}", response_model=s.CompanyProfile)
async def update_entity(entity_id: str, body: s.EntityUpdate, st: AppState = Depends(get_state)):
    return await _call(st.services.company.update_entity, entity_id, body.verification_status, body.notes)


@router.delete("/company-profile/entities/{entity_id}", response_model=s.CompanyProfile)
async def remove_entity(entity_id: str, st: AppState = Depends(get_state)):
    return await _call(st.services.company.remove_entity, entity_id)


@router.get("/company-profile/knowledge", response_model=list[s.KnowledgeAssertion])
async def list_knowledge(st: AppState = Depends(get_state),
                         status: str | None = Query(None, pattern="^(proposed|approved|rejected|superseded|revoked)$")):
    return await _call(st.services.company.list_assertions, status)


@router.post("/company-profile/knowledge", response_model=s.KnowledgeAssertion)
async def create_knowledge(body: s.AssertionCreate, st: AppState = Depends(get_state)):
    """User-created knowledge is approved on creation; agent proposals go through /knowledge-proposals."""
    return await _call(st.services.company.create_approved, body.predicate, body.object_value, body.evidence,
                       body.expires_at)


@router.patch("/company-profile/knowledge/{aid}", response_model=s.KnowledgeAssertion)
async def update_knowledge(aid: str, body: s.AssertionUpdate, st: AppState = Depends(get_state)):
    return await _call(st.services.company.set_status, aid, body.status, body.note)


@router.delete("/company-profile/knowledge/{aid}", response_model=s.KnowledgeAssertion)
async def revoke_knowledge(aid: str, st: AppState = Depends(get_state)):
    return await _call(st.services.company.revoke, aid)


@router.post("/knowledge-proposals/{aid}/approve", response_model=s.KnowledgeAssertion)
async def approve(aid: str, st: AppState = Depends(get_state)):
    return await _call(st.services.company.approve, aid)


@router.post("/knowledge-proposals/{aid}/reject", response_model=s.KnowledgeAssertion)
async def reject(aid: str, st: AppState = Depends(get_state)):
    return await _call(st.services.company.reject, aid)

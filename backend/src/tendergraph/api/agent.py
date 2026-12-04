from __future__ import annotations

import json

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state

router = APIRouter(prefix="/agent", tags=["agent"])


def _session(st: AppState, sid: str) -> dict:
    try:
        return st.analyst.sessions.get(sid)
    except KeyError:
        raise HTTPException(404, "Session not found") from None


@router.post("/sessions", response_model=s.SessionResponse)
async def create_session(body: s.SessionCreate, st: AppState = Depends(get_state)):
    return st.analyst.sessions.create(body.tender_ocid, body.organization_id)


@router.get("/sessions/{sid}/messages", response_model=list[s.SessionMessage])
async def history(sid: str, st: AppState = Depends(get_state)):
    return _session(st, sid)["messages"]


@router.post("/sessions/{sid}/messages")
async def send(sid: str, body: s.MessageCreate, st: AppState = Depends(get_state)):
    """Server-Sent Events: status, tool_started, tool_completed, text_delta, evidence, graph, knowledge_proposal,
    done, error. Tool summaries are streamed; private model reasoning is not."""
    _session(st, sid)

    async def events():
        async for name, data in st.analyst.stream(sid, body.content, body.tender_ocid, body.organization_id):
            yield f"event: {name}\ndata: {json.dumps(data, default=str, ensure_ascii=False)}\n\n"

    return StreamingResponse(events(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})

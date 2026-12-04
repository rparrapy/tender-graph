from __future__ import annotations

import hmac
from typing import Literal

import httpx
from fastapi import APIRouter, Depends, Header, HTTPException, Query

from tendergraph import schemas as s
from tendergraph.api.state import AppState, get_state, run
from tendergraph.graph.repository import IngestionBatch, apply_batch
from tendergraph.llm import model_name
from tendergraph.services.stats import KNOWN_LIMITATIONS

router = APIRouter(tags=["system"])


@router.get("/health")
async def health():
    return {"status": "ok"}


@router.get("/ready")
async def ready(st: AppState = Depends(get_state)):
    try:
        n = (await st.services.db.aquery("MATCH (t:Tender) RETURN count(t) AS n"))[0]["n"]
    except Exception as e:  # noqa: BLE001
        raise HTTPException(503, f"Database not ready: {type(e).__name__}") from None
    return {"status": "ready", "tenders": n}


@router.get("/stats", response_model=s.Overview)
async def stats(st: AppState = Depends(get_state)):
    return await run(st.services.stats.overview)


@router.get("/data-status", response_model=s.DataStatus)
async def data_status(st: AppState = Depends(get_state)):
    d = await run(st.services.stats.data_status)
    url = st.services.settings.prefect_ui_url
    try:
        async with httpx.AsyncClient(timeout=1.0) as c:
            available = (await c.get(f"{url.rstrip('/')}/api/health")).status_code == 200
    except httpx.HTTPError:
        available = False
    return {**d, "prefect_ui_url": url, "prefect_available": available, "known_limitations": KNOWN_LIMITATIONS}


@router.get("/config/features", response_model=s.Features)
async def features(st: AppState = Depends(get_state)):
    cfg = st.services.settings
    return {"ai_analyst": st.analyst.enabled, "llm_model": model_name(cfg), "embeddings": True,
            "embedding_model": cfg.embedding_model, "text_to_cypher": st.analyst.enabled,
            "max_graph_nodes": cfg.max_graph_nodes, "max_graph_edges": cfg.max_graph_edges,
            "internal_ingestion": bool(cfg.internal_ingestion_token)}


@router.get("/search", response_model=s.SearchResult)
async def hybrid_search(q: str = Query(min_length=2, max_length=300),
                        target: Literal["tenders", "sections", "requirements"] = "tenders",
                        strategy: Literal["hybrid", "fulltext", "vector"] = "hybrid",
                        limit: int = Query(10, ge=1, le=50), ocid: str | None = None,
                        st: AppState = Depends(get_state)):
    return await run(st.services.retrieval.search, q, target, strategy, limit, ocid)


@router.post("/internal/ingestion/batches", include_in_schema=False)
async def ingest_batch(batch: IngestionBatch, st: AppState = Depends(get_state),
                       authorization: str | None = Header(None)):
    """Protected write path for enrichment flows while the API holds the store (PRD 5.1)."""
    token = st.services.settings.internal_ingestion_token
    if not token or not authorization or not hmac.compare_digest(authorization, f"Bearer {token}"):
        raise HTTPException(401, "Invalid or missing ingestion token")
    try:
        return await run(apply_batch, st.services.db, batch, st.services.settings.embedding_dimensions)
    except ValueError as e:
        raise HTTPException(422, str(e)) from None

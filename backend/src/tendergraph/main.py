"""FastAPI application. One process owns the RelateDB store (PRD 5.1); enrichment flows write through the protected
internal batch endpoint while the API runs."""

from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from tendergraph.agents.analyst import Analyst
from tendergraph.api import agent, company, graph, organizations, system, tenders
from tendergraph.api.state import AppState, Services
from tendergraph.config import Settings, get_settings
from tendergraph.graph.client import GraphClient


def create_app(settings: Settings | None = None, db: GraphClient | None = None, model=None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        client = db or GraphClient(settings.relate_db_path)
        services = Services.build(settings, client)
        services.company.ensure_demo_profile()
        app.state.tg = AppState(services, Analyst(services, settings.session_path, model))
        yield
        if db is None:
            client.close()

    app = FastAPI(title="TenderGraph API", version="0.1.0", lifespan=lifespan,
                  description="Procurement intelligence over Paraguay's OCDS data, stored in RelateDB.")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_methods=["*"], allow_headers=["*"])
    for r in (tenders.router, organizations.router, graph.router, company.router, agent.router, system.router):
        app.include_router(r, prefix="/api/v1")
    return app


app = create_app()

"""Application state: one GraphClient (PRD 5.1) and the services built on it."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from functools import partial

from fastapi import HTTPException, Request

from tendergraph.config import Settings
from tendergraph.graph.client import GraphClient
from tendergraph.services.assessments import AssessmentService
from tendergraph.services.company import CompanyService
from tendergraph.services.competitors import CompetitorService
from tendergraph.services.pricing import PricingService
from tendergraph.services.retrieval import RetrievalService
from tendergraph.services.stats import StatsService
from tendergraph.services.tenders import TenderService


@dataclass
class Services:
    settings: Settings
    db: GraphClient
    tenders: TenderService
    competitors: CompetitorService
    pricing: PricingService
    stats: StatsService
    company: CompanyService
    assessments: AssessmentService
    retrieval: RetrievalService

    @classmethod
    def build(cls, settings: Settings, db: GraphClient) -> Services:
        tenders = TenderService(db)
        competitors = CompetitorService(db, tenders)
        company = CompanyService(db)
        return cls(settings, db, tenders, competitors, PricingService(db), StatsService(db), company,
                   AssessmentService(tenders, competitors, company), RetrievalService(db))


@dataclass
class AppState:
    services: Services
    analyst: object  # agents.analyst.Analyst; typed loosely to avoid an import cycle


def get_state(request: Request) -> AppState:
    return request.app.state.tg


def not_found(what: str) -> HTTPException:
    return HTTPException(404, f"{what} not found")


async def run(fn, *args, **kwargs):
    """Run a blocking service call off the event loop; GraphClient serializes the database access itself."""
    return await asyncio.to_thread(partial(fn, *args, **kwargs))

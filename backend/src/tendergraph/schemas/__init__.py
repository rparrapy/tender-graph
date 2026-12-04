"""Pydantic request and response schemas for /api/v1 (PRD section 11)."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field


# ---------------------------------------------------------------------------------------- graph
class GraphNode(BaseModel):
    id: str
    label: str
    type: str
    properties: dict[str, Any] = Field(default_factory=dict)
    sourceUrl: str | None = None
    relevance: float = 0.5


class GraphEdge(BaseModel):
    id: str
    source: str
    target: str
    label: str
    derived: bool = False
    properties: dict[str, Any] = Field(default_factory=dict)


class GraphResponse(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    truncated: bool = False
    highlightedNodeIds: list[str] = Field(default_factory=list)
    evidence_nodes: dict[str, list[str]] = Field(default_factory=dict)


class NodeDetail(BaseModel):
    node: GraphNode
    connections: dict[str, int]


class GraphSchemaResponse(BaseModel):
    labels: list[str]
    relationships: list[dict[str, str]]
    colors: dict[str, str]


# -------------------------------------------------------------------------------------- tenders
class TenderSummary(BaseModel):
    id: str
    ocid: str
    title: str | None
    status: str | None
    status_details: str | None
    buyer_id: str | None
    buyer_name: str | None
    amount: float | None
    currency: str | None
    date_published: str | None
    submission_deadline: str | None
    procurement_method: str | None
    main_category: str | None
    source_url: str | None
    score: float | None = None


class TenderPage(BaseModel):
    items: list[TenderSummary]
    total: int
    page: int
    page_size: int


class Category(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    id: str
    code: str | None
    name: str | None


class Lot(BaseModel):
    id: str
    lot_id: str | None
    title: str | None
    amount: float | None
    currency: str | None
    status: str | None


class Item(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    id: str
    description: str | None
    quantity: float | None
    unit: str | None
    unit_amount: float | None
    currency: str | None
    classification: str | None
    unspsc: str | None
    lot: str | None


class TenderDetail(TenderSummary):
    description: str | None = None
    award_criteria: str | None = None
    number_of_tenderers: int | None = None
    tender_start: str | None = None
    item_count: int | None = None
    lot_count: int | None = None
    source_type: str | None = None
    categories: list[Category]
    lots: list[Lot]
    items: list[Item]
    buyer: dict[str, Any] | None


class OrgRef(BaseModel):
    id: str | None
    name: str | None
    ruc: str | None = None


class BidRow(BaseModel):
    id: str
    bid_kind: str
    status: str | None
    outcome: str
    outcome_reason: str
    amount: float | None
    currency: str | None
    amount_basis: str | None
    awarded_lots: int | None
    applicable_lots: int | None
    consortium: bool | None
    orgs: list[OrgRef]
    source_field: str | None
    source_url: str | None


class AwardRow(BaseModel):
    id: str
    status: str | None
    status_details: str | None
    date: str | None
    amount: float | None
    currency: str | None
    suppliers: list[OrgRef]
    lots: list[str | None]


class BiddersResponse(BaseModel):
    bids: list[BidRow]
    awards: list[AwardRow]
    outcome_counts: dict[str, int]
    methodology: str


class SimilarTender(TenderSummary):
    signals: dict[str, float]
    reasons: list[str]


class SimilarResponse(BaseModel):
    items: list[SimilarTender]
    weights: dict[str, float] = Field(default_factory=dict)
    methodology: str


class EvidenceTender(BaseModel):
    ocid: str
    title: str | None
    date_published: str | None
    same_buyer: bool
    similarity: float
    outcome: str


class LikelyCompetitor(BaseModel):
    id: str
    name: str | None
    ruc: str | None
    ranking_score: float
    signals: dict[str, Any]
    evidence_tenders: list[EvidenceTender]
    evidence_bid_ids: list[str]


class CompetitorsResponse(BaseModel):
    items: list[LikelyCompetitor]
    similar_considered: int = 0
    methodology: str


class PriceStats(BaseModel):
    n: int
    min: float | None
    median: float | None
    max: float | None


class ItemPricing(BaseModel):
    item: dict[str, Any]
    comparable_basis: str
    estimated_unit_price: PriceStats
    offered_unit_price: PriceStats
    winning_offer_unit_price: PriceStats
    unsuccessful_offer_unit_price: PriceStats
    excluded_incomparable: int
    observations: list[dict[str, Any]]


class PricingResponse(BaseModel):
    items: list[ItemPricing]
    tender_bids: list[dict[str, Any]]
    tender_awards: list[dict[str, Any]]
    methodology: str


class DocumentRow(BaseModel):
    id: str
    title: str | None
    url: str | None
    format: str | None
    document_type: str | None
    document_type_details: str | None
    date_published: str | None
    is_pliego: bool | None
    processed: bool | None
    processing_error: str | None
    sections: int


class RequirementRow(BaseModel):
    id: str
    requirement_code: str | None
    category: str
    description: str
    source_text: str
    obligation: str
    threshold: str | None
    unit: str | None
    lot_or_item: str | None
    confidence: float | None
    verification_status: str | None
    extraction_method: str | None
    section_id: str
    section_title: str | None
    anchor: str | None
    page: int | None
    document_id: str
    document_title: str | None
    document_url: str | None
    needs: list[dict[str, Any]]


# -------------------------------------------------------------------------------- organizations
class OrganizationSummary(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    id: str
    name: str | None
    ruc: str | None
    identifier: str | None
    id_scheme: str | None
    roles: str | None
    entity_type: str | None
    participations: int
    published: int


class OrganizationPage(BaseModel):
    items: list[OrganizationSummary]
    total: int
    page: int
    page_size: int


class OrganizationDetail(BaseModel):
    model_config = ConfigDict(coerce_numbers_to_str=True)
    id: str
    name: str | None
    legal_name: str | None
    ruc: str | None
    identifier: str | None
    id_scheme: str | None
    roles: str | None
    entity_type: str | None
    region: str | None
    resolved: bool | None
    source_url: str | None


class FrequentCompetitor(BaseModel):
    id: str
    name: str | None
    ruc: str | None
    shared_processes: int
    their_wins: int


class OrganizationIntelligence(BaseModel):
    participations: int
    outcome_counts: dict[str, int]
    awarded_processes: int
    partially_awarded_processes: int
    unsuccessful_processes: int
    disqualified_processes: int
    pending_or_unknown_processes: int
    win_rate: float | None
    win_rate_basis: int
    awarded_value_by_currency: list[dict[str, Any]]
    main_customers: list[dict[str, Any]]
    main_categories: list[dict[str, Any]]
    published_as_buyer: dict[str, Any]
    activity: list[dict[str, Any]]
    history: list[dict[str, Any]]
    frequent_competitors: list[FrequentCompetitor]
    methodology: str


# ------------------------------------------------------------------------------------ assessment
class Assessment(BaseModel):
    ocid: str
    tender_title: str | None
    profile_name: str | None
    recommendation: Literal["recommended", "conditional", "not_recommended", "insufficient_information"]
    summary: str
    dimensions: dict[str, dict[str, Any]]
    matched_requirements: list[dict[str, Any]]
    unmet_requirements: list[dict[str, Any]]
    requirements_to_verify: list[dict[str, Any]]
    not_applicable: list[dict[str, Any]]
    likely_competitors: list[dict[str, Any]]
    commercial_risks: list[str]
    next_steps: list[str]
    evidence: list[dict[str, Any]]
    knowledge_used: list[dict[str, Any]]
    methodology: str
    generated_at: str | None = None
    ai_summary: str | None = None


# --------------------------------------------------------------------------------------- company
class ProfileEntity(BaseModel):
    id: str
    kind: Literal["capability", "certification", "brand"]
    name: str
    verification_status: str | None
    source_type: str | None
    assertion_id: str | None = None
    updated_at: str | None = None
    notes: str | None = None


class CompanyProfile(BaseModel):
    id: str
    name: str | None = None
    industry: str | None = None
    description: str | None = None
    geographic_coverage: str | None = None
    min_contract_value: float | None = None
    max_contract_value: float | None = None
    currency: str | None = None
    restrictions: str | None = None
    updated_at: str | None = None
    entities: list[ProfileEntity] = Field(default_factory=list)
    organization: dict[str, Any] | None = None
    official_experience: list[dict[str, Any]] = Field(default_factory=list)


class CompanyProfileUpdate(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    industry: str | None = Field(default=None, max_length=200)
    description: str | None = Field(default=None, max_length=2000)
    geographic_coverage: str | None = Field(default=None, max_length=300)
    min_contract_value: float | None = Field(default=None, ge=0)
    max_contract_value: float | None = Field(default=None, ge=0)
    currency: str | None = Field(default="PYG", max_length=3)
    restrictions: str | None = Field(default=None, max_length=1000)
    organization_id: str | None = Field(default=None, pattern=r"^org:")


class EntityCreate(BaseModel):
    kind: Literal["capability", "certification", "brand"]
    name: str = Field(min_length=2, max_length=120)
    verification_status: Literal["verified", "unverified"] = "unverified"
    notes: str | None = Field(default=None, max_length=500)


class EntityUpdate(BaseModel):
    verification_status: Literal["verified", "unverified"] | None = None
    notes: str | None = Field(default=None, max_length=500)


Predicate = Literal["has_capability", "lacks_capability", "holds_certification", "lacks_certification",
                    "authorized_for_brand", "not_authorized_for_brand", "note"]


class KnowledgeAssertion(BaseModel):
    id: str
    subject: str | None
    predicate: str
    object_value: str
    source: str | None
    source_type: str | None
    confidence: float | None
    status: str
    verification_status: str | None
    evidence: str | None = None
    created_at: str | None
    updated_at: str | None = None
    expires_at: str | None = None
    superseded_by: str | None = None
    session_id: str | None = None
    status_note: str | None = None


class AssertionCreate(BaseModel):
    predicate: Predicate
    object_value: str = Field(min_length=1, max_length=200)
    evidence: str | None = Field(default=None, max_length=500)
    expires_at: str | None = None


class AssertionUpdate(BaseModel):
    status: Literal["approved", "rejected", "revoked"]
    note: str | None = Field(default=None, max_length=300)


# ----------------------------------------------------------------------------------------- agent
class SessionCreate(BaseModel):
    tender_ocid: str | None = None
    organization_id: str | None = None


class SessionResponse(BaseModel):
    id: str
    created_at: str
    tender_ocid: str | None
    organization_id: str | None


class MessageCreate(BaseModel):
    content: str = Field(min_length=1, max_length=4000)
    tender_ocid: str | None = None
    organization_id: str | None = None


class SessionMessage(BaseModel):
    role: Literal["user", "assistant"]
    content: str
    at: str | None = None
    response: dict[str, Any] | None = None


# ---------------------------------------------------------------------------------------- system
class Overview(BaseModel):
    tenders: int
    organizations: int
    participating_organizations: int
    bids: int
    awards: int
    documents: int
    activity: list[dict[str, Any]]
    top_buyers: list[dict[str, Any]]
    top_categories: list[dict[str, Any]]
    opportunities: list[dict[str, Any]]
    coverage: dict[str, Any] | None


class DataStatus(BaseModel):
    counts: dict[str, int]
    coverage: dict[str, int]
    last_run: dict[str, Any] | None
    prefect_ui_url: str | None = None
    prefect_available: bool = False
    known_limitations: list[str] = Field(default_factory=list)


class Features(BaseModel):
    ai_analyst: bool
    llm_model: str | None
    embeddings: bool
    embedding_model: str
    text_to_cypher: bool
    max_graph_nodes: int
    max_graph_edges: int
    internal_ingestion: bool


class SearchResult(BaseModel):
    items: list[dict[str, Any]]
    strategy: str
    target: str
    timings: dict[str, float]
    candidates: dict[str, int]

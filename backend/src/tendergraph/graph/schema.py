"""Procurement ontology (PRD section 7): labels, relationships, constraints and search indexes."""

from __future__ import annotations

LABELS = (
    "Tender", "Organization", "Category", "Lot", "Item", "Bid", "BidItem", "Award", "Contract", "Document",
    "DocumentSection", "Requirement", "Capability", "Certification", "Brand", "CompanyProfile", "Preference",
    "KnowledgeAssertion", "IngestionRun",
)

# (type, from, to, description)
RELATIONSHIPS = (
    ("PUBLISHES", "Organization", "Tender", "A government buyer published the tender"),
    ("CLASSIFIED_AS", "Tender", "Category", "The tender requests items in this UNSPSC category"),
    ("HAS_LOT", "Tender", "Lot", "The tender is split into this lot"),
    ("HAS_ITEM", "Tender", "Item", "The tender requests this item"),
    ("CONTAINS", "Lot", "Item", "The lot contains this item"),
    ("HAS_BID", "Tender", "Bid", "An offer, or a tenderer listed without an offer record"),
    ("SUBMITTED_BY", "Bid", "Organization", "The bidder; consortium bids have several"),
    ("FOR_LOT", "Bid|Award", "Lot", "The lot a bid or award applies to"),
    ("HAS_BID_ITEM", "Bid", "BidItem", "An item-level offered price"),
    ("OFFERS", "BidItem", "Item", "The tender item the offered price is for"),
    ("HAS_AWARD", "Tender", "Award", "An award decision"),
    ("AWARDED_TO", "Award", "Organization", "The awarded supplier"),
    ("RESULTS_IN", "Award", "Contract", "The contract signed for the award"),
    ("HAS_DOCUMENT", "Tender", "Document", "A published procurement document"),
    ("HAS_SECTION", "Document", "DocumentSection", "A searchable section of a processed document"),
    ("STATES", "DocumentSection", "Requirement", "A requirement extracted from the section"),
    ("REQUIRES_CAPABILITY", "Requirement", "Capability", "The requirement needs this capability"),
    ("REQUIRES_CERTIFICATION", "Requirement", "Certification", "The requirement needs this certification"),
    ("REQUIRES_BRAND", "Requirement", "Brand", "The requirement needs authorization for this brand"),
    ("REPRESENTS", "CompanyProfile", "Organization", "The profile's organization in official records"),
    ("HAS_CAPABILITY", "CompanyProfile", "Capability", "User-managed capability"),
    ("HOLDS_CERTIFICATION", "CompanyProfile", "Certification", "User-managed certification"),
    ("AUTHORIZED_FOR", "CompanyProfile", "Brand", "User-managed brand authorization"),
    ("HAS_PREFERENCE", "CompanyProfile", "Preference", "Commercial preference"),
    ("HAS_ASSERTION", "CompanyProfile", "KnowledgeAssertion", "Proposed, approved or past knowledge"),
)

COLORS = {
    "Tender": "blue", "Organization": "green", "Bid": "orange", "Award": "teal", "Category": "gray",
    "Document": "purple", "DocumentSection": "purple", "Requirement": "amber", "CompanyProfile": "pink",
    "Capability": "indigo", "Certification": "cyan", "Brand": "sky",
}

ID_PREFIX = {
    "tender": "Tender", "org": "Organization", "category": "Category", "lot": "Lot", "item": "Item", "bid": "Bid",
    "biditem": "BidItem", "award": "Award", "contract": "Contract", "document": "Document",
    "section": "DocumentSection", "requirement": "Requirement", "capability": "Capability",
    "certification": "Certification", "brand": "Brand", "profile": "CompanyProfile", "preference": "Preference",
    "assertion": "KnowledgeAssertion", "ingestion": "IngestionRun",
}


def label_of(node_id: str) -> str:
    prefix = node_id.split(":", 1)[0]
    if prefix not in ID_PREFIX:
        raise ValueError(f"Unknown node id prefix: {node_id}")
    return ID_PREFIX[prefix]


CONSTRAINTS = [f"CREATE CONSTRAINT {l.lower()}_id IF NOT EXISTS FOR (n:{l}) REQUIRE n.id IS UNIQUE" for l in LABELS]

PROPERTY_INDEXES = [
    "CREATE INDEX tender_ocid IF NOT EXISTS FOR (t:Tender) ON (t.ocid)",
    "CREATE INDEX tender_status IF NOT EXISTS FOR (t:Tender) ON (t.status)",
    "CREATE INDEX tender_date IF NOT EXISTS FOR (t:Tender) ON (t.date_published)",
    "CREATE INDEX org_ruc IF NOT EXISTS FOR (o:Organization) ON (o.ruc)",
    "CREATE INDEX category_code IF NOT EXISTS FOR (c:Category) ON (c.code)",
    "CREATE INDEX item_unspsc IF NOT EXISTS FOR (i:Item) ON (i.unspsc)",
    "CREATE INDEX requirement_ocid IF NOT EXISTS FOR (r:Requirement) ON (r.ocid)",
]

_FT = "OPTIONS {indexConfig: {`fulltext.analyzer`: 'standard-folding'}}"
FULLTEXT_INDEXES = [
    f"CREATE FULLTEXT INDEX tender_text IF NOT EXISTS FOR (t:Tender) ON EACH [t.title, t.description, t.buyer_name, t.item_text] {_FT}",
    f"CREATE FULLTEXT INDEX organization_text IF NOT EXISTS FOR (o:Organization) ON EACH [o.name, o.legal_name, o.ruc] {_FT}",
    f"CREATE FULLTEXT INDEX item_text IF NOT EXISTS FOR (i:Item) ON EACH [i.description] {_FT}",
    f"CREATE FULLTEXT INDEX section_text IF NOT EXISTS FOR (s:DocumentSection) ON EACH [s.title, s.text] {_FT}",
    f"CREATE FULLTEXT INDEX requirement_text IF NOT EXISTS FOR (r:Requirement) ON EACH [r.description, r.source_text] {_FT}",
]


def vector_indexes(dims: int) -> list[str]:
    opts = f"OPTIONS {{indexConfig: {{`vector.dimensions`: {dims}, `vector.similarity_function`: 'cosine'}}}}"
    return [
        f"CREATE VECTOR INDEX tender_embedding IF NOT EXISTS FOR (t:Tender) ON (t.embedding) {opts}",
        f"CREATE VECTOR INDEX section_embedding IF NOT EXISTS FOR (s:DocumentSection) ON (s.embedding) {opts}",
        f"CREATE VECTOR INDEX requirement_embedding IF NOT EXISTS FOR (r:Requirement) ON (r.embedding) {opts}",
    ]


def all_index_statements(dims: int) -> list[str]:
    return CONSTRAINTS + PROPERTY_INDEXES + FULLTEXT_INDEXES + vector_indexes(dims)


def fulltext_query(text: str | None) -> str | None:
    """Turn free text into a query the full-text analyzer accepts: plain words joined with OR.

    The index rejects quoted phrases and query syntax characters, so user and model input is reduced to word terms;
    BM25 scoring still ranks records matching more of them first.
    """
    import re

    words = [w for w in re.findall(r"\w+", text or "") if len(w) > 1 and w.upper() not in ("AND", "OR", "NOT")]
    return " OR ".join(dict.fromkeys(words[:20])) or None

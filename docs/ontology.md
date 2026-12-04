# Procurement ontology

The graph schema lives in [`backend/src/tendergraph/graph/schema.py`](../backend/src/tendergraph/graph/schema.py);
the agent's instructions are generated from the same definitions, so this document, the code and the prompt agree.

## Nodes

Every node has a string `id` with a type prefix, so an id alone says what it is (`tender:ocds-03ad3f-485905-1`,
`org:PY-RUC-80013889-9`). Each label has a uniqueness constraint on `id`.

| Label | Id prefix | What it is | Source |
|---|---|---|---|
| Tender | `tender:` | One procurement process (OCDS `ocid`): title, buyer, status, amount, dates | OCDS |
| Organization | `org:` | Buyer, tenderer or supplier, resolved by RUC (`org:PY-RUC-…`); unresolved parties get `org:UNRESOLVED-…` | OCDS |
| Category | `category:` | UNSPSC classification | OCDS |
| Lot, Item | `lot:`, `item:` | Lots of a tender and the items it requests (quantity, unit, estimated unit price) | OCDS |
| Bid | `bid:` | One offer, or one tenderer listed without an offer record; carries the calculated `outcome` | OCDS + calculated |
| BidItem | `biditem:` | Item-level offered price | OCDS |
| Award, Contract | `award:`, `contract:` | Award decisions and signed contracts | OCDS |
| Document | `document:` | A published procurement document (URL, type, `is_pliego`, processing status) | OCDS |
| DocumentSection | `section:` | A heading-based section of a processed pliego, with text and embedding | Document flow |
| Requirement | `requirement:` | A requirement extracted from a section, with the verbatim `source_text` it came from | Document flow (LLM) |
| Capability, Certification, Brand | `capability:`, `certification:`, `brand:` | Shared entities that requirements need and companies have | Document flow and users |
| CompanyProfile | `profile:` | The user's company: coverage, contract value range, restrictions | User |
| Preference | `preference:` | A commercial preference of the company | User |
| KnowledgeAssertion | `assertion:` | A fact about the company: proposed by the agent, approved or rejected by the user | Agent + user |
| IngestionRun | `ingestion:` | One historical import, with its data quality report | Pipeline |

Nodes and relationships keep provenance in `source_type`: `official_ocds` for imported records (which also keep
`source_url` and `source_record_id`), `document_extraction` for sections and requirements, `user_provided` for what
the user enters, and `agent_inferred` for knowledge the agent proposed; once approved, a company relationship records
`ai_proposed_user_approved`. Calculated values, such as bid outcomes, carry their rule in a `*_reason` field.

## Relationships

| Relationship | From | To | Meaning |
|---|---|---|---|
| `PUBLISHES` | Organization | Tender | A government buyer published the tender |
| `CLASSIFIED_AS` | Tender | Category | The tender requests items in this UNSPSC category |
| `HAS_LOT` | Tender | Lot | The tender is split into this lot |
| `HAS_ITEM` | Tender | Item | The tender requests this item |
| `CONTAINS` | Lot | Item | The lot contains this item |
| `HAS_BID` | Tender | Bid | An offer, or a tenderer listed without an offer record |
| `SUBMITTED_BY` | Bid | Organization | The bidder; consortium bids have several |
| `FOR_LOT` | Bid, Award | Lot | The lot a bid or award applies to |
| `HAS_BID_ITEM` | Bid | BidItem | An item-level offered price |
| `OFFERS` | BidItem | Item | The tender item the offered price is for |
| `HAS_AWARD` | Tender | Award | An award decision |
| `AWARDED_TO` | Award | Organization | The awarded supplier |
| `RESULTS_IN` | Award | Contract | The contract signed for the award |
| `HAS_DOCUMENT` | Tender | Document | A published procurement document |
| `HAS_SECTION` | Document | DocumentSection | A searchable section of a processed document |
| `STATES` | DocumentSection | Requirement | A requirement extracted from the section |
| `REQUIRES_CAPABILITY` | Requirement | Capability | The requirement needs this capability |
| `REQUIRES_CERTIFICATION` | Requirement | Certification | The requirement needs this certification |
| `REQUIRES_BRAND` | Requirement | Brand | The requirement needs authorization for this brand |
| `REPRESENTS` | CompanyProfile | Organization | The profile's organization in official records |
| `HAS_CAPABILITY` | CompanyProfile | Capability | User-managed capability |
| `HOLDS_CERTIFICATION` | CompanyProfile | Certification | User-managed certification |
| `AUTHORIZED_FOR` | CompanyProfile | Brand | User-managed brand authorization |
| `HAS_PREFERENCE` | CompanyProfile | Preference | Commercial preference |
| `HAS_ASSERTION` | CompanyProfile | KnowledgeAssertion | Proposed, approved or past knowledge |

Requirements and the company profile meet at the shared Capability, Certification and Brand nodes. That is what
makes a bid/no-bid assessment a graph walk: `(Tender)-[:HAS_DOCUMENT]->()-[:HAS_SECTION]->()-[:STATES]->
(Requirement)-[:REQUIRES_BRAND]->(Brand)<-[:AUTHORIZED_FOR]-(CompanyProfile)`.

## Bid outcomes

OCDS publishes who bid and who was awarded, not who lost. The outcome of each bid is calculated once at ingestion
by [`services/outcomes.py`](../backend/src/tendergraph/services/outcomes.py) and stored on the Bid:

| Outcome | Rule |
|---|---|
| `awarded` | The bidder has an active award for every applicable lot |
| `partially_awarded` | An active award for some applicable lots |
| `unsuccessful` | Not awarded, and the process was finalized with another winner or declared void (desierta) |
| `pending` | Not awarded yet; the process is still open or under evaluation |
| `disqualified`, `withdrawn` | Only when the published bid status says so |
| `unknown` | Cancelled, or finalized without published awards: the data cannot tell |

An award counts as won unless its status is cancelled, unsuccessful or pending. When a bid does not say which lot it
was for (most DNCP bids), the applicable lots are every lot that received a winning award. Missing data is never
counted as a loss. Win rates count each process once with the organization's best outcome and leave out pending
and unknown processes.

## Search indexes

| Index | Kind | On |
|---|---|---|
| `tender_text` | Full-text (`standard-folding`, accent-insensitive) | Tender title, description, buyer name, item descriptions |
| `organization_text` | Full-text | Organization name, legal name, RUC |
| `item_text` | Full-text | Item description |
| `section_text` | Full-text | Document section title and text |
| `requirement_text` | Full-text | Requirement description and source text |
| `tender_embedding`, `section_embedding`, `requirement_embedding` | Vector (cosine, 384 dimensions by default) | `embedding` of the same nodes |

Each embedded node also stores `embedding_model` and, after the `embedding_enrichment` flow has run,
`embedding_hash` (sha1 of model and text) so stale vectors are found and recomputed.

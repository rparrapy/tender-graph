# Architecture

```text
                 OCP Data Registry (DNCP OCDS bulk files)          contrataciones.gov.py (pliegos)
                                  │                                            │
                                  ▼                                            ▼
 ┌──────────────────────── Prefect flows (backend/src/tendergraph/ingestion/flows) ───────────────────────┐
 │ historical_ingestion: download → validate → filter IT categories → normalize (DuckDB + Python)          │
 │   → resolve organizations by RUC → calculate bid outcomes → embed tenders → Parquet → relate import     │
 │   → indexes + validation queries → atomically replace data/demo/tendergraph.rl                          │
 │ document_ingestion: pliego → sections → requirements (LLM, verbatim quotes checked) → embeddings         │
 │ embedding_enrichment: re-embed nodes whose text or model changed                                         │
 └──────────────┬────────────────────────────────────────────────────────────────────┬────────────────────┘
                │ bulk import (API stopped)                                          │ token-protected batches
                ▼                                                                    ▼ POST /internal/ingestion/batches
 ┌────────────────────────────────────────── FastAPI (backend) ───────────────────────────────────────────┐
 │  GraphClient: the one RelateDB connection, on one thread; every statement goes through it             │
 │      │                                                                                                 │
 │  RelateDB file store (data/demo/tendergraph.rl): property graph + full-text + vector indexes            │
 │      │                                                                                                 │
 │  Services (deterministic): tenders, similar tenders, competitors, outcomes, pricing, retrieval (RRF),  │
 │      company profile, bid/no-bid assessments                                                           │
 │      │                                                                                                 │
 │  Pydantic AI analyst: 16 typed tools over the services + read-only Cypher; evidence IDs [E1]…;          │
 │      sessions as JSON files; SSE stream of text, tool calls, evidence and the evidence subgraph        │
 │      │                                                                                                 │
 │  REST /api/v1 (OpenAPI) ─────────────────────────────────────────────────────────┐                     │
 └──────────────────────────────────────────────────────────────────────────────────┼─────────────────────┘
                                                                                    │ JSON + SSE
 ┌──────────────────────────────────────── React frontend (frontend) ───────────────┴─────────────────────┐
 │ Vite, React 19, TanStack Query, types generated from the OpenAPI schema                                │
 │ Overview · Tenders · Tender detail · Companies · Graph explorer (Reagraph) · AI analyst · Company       │
 │ profile · Data status                                                                                  │
 └────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The frontend and backend are separate applications. In development Vite proxies `/api` to the API; in production any
static host can serve the build next to the API.

## How RelateDB is used

RelateDB is an embedded graph database: the whole knowledge graph is one file that ships with the repository's
release and opens in-process, with no server to run. TenderGraph uses four of its capabilities together:

1. **Connected procurement knowledge.** Buyers, tenders, lots, bids, bidders, awards, contracts, documents and
   requirements are one property graph. Competitor analysis, buyer history, unsuccessful bidders and "who bid
   against whom" are Cypher path queries rather than joins across tables.
2. **Structured and unstructured retrieval in one store.** Full-text indexes (`SEARCH … IN (FULLTEXT INDEX …)`)
   and vector indexes (`SEARCH … IN (VECTOR INDEX …)`) live next to the graph. Hybrid search fuses both rankings
   with Reciprocal Rank Fusion in the backend, then expands every hit through the graph to its tender, buyer,
   bidders and winners in the same store.
3. **Evidence subgraphs.** Every agent tool registers the node IDs it read. The answer's citations select those
   records, and the backend reads the stored relationships among them, so the graph shown under an answer is the
   data the answer used, never something drawn from the answer text. Calculated relationships (for example "this
   buyer awards to this supplier") are marked as derived and drawn dashed.
4. **Persistent organizational knowledge.** The company profile and the facts the user approves are nodes in the
   same graph, connected to the Capability, Certification and Brand nodes that extracted requirements point to.
   An approved fact changes the next assessment because it adds a path, and it survives restarts because it is in
   the file.

### Bulk import

The historical flow writes typed Parquet files (with `embedding:vector{…}` columns) and loads them with the
`relate import` CLI into a fresh store in `data/staging/`. It then creates the indexes, runs validation queries
(row counts, a full-text hit, bid paths) and only then replaces the published database, so a failed run never
damages the working one.

### One writer

A RelateDB file store allows one open connection that can write, and a connection belongs to the thread that
opened it. The API therefore owns exactly one connection on a dedicated thread (`graph/client.py`) and funnels all
reads and writes through it. While the API runs, the document flow writes through a protected internal endpoint that
accepts only enrichment batches (sections, requirements, entities, embeddings) and refuses changes to official OCDS
fields. The historical import replaces the file, so the API is stopped for it.

### Read-only Cypher for the agent

`query_graph_readonly` lets the agent explore questions no typed tool answers. A query is accepted only when it
is a single statement starting with MATCH/WITH/UNWIND/RETURN, contains no write or schema keyword (checked outside
string literals), and RelateDB's own `EXPLAIN` classifies it as read-only. Results are capped at 50 rows and 10
seconds.

## Deterministic logic outside the model

The model chooses tools and writes prose; it never computes analytics. Bid outcomes, win rates, similar-tender
scores, competitor rankings, price statistics and bid/no-bid statuses come from fixed rules in `services/`, each
returned with its methodology. The instructions require a citation for every procurement fact, and the response
contract (summary, claims with evidence IDs, evidence, graph, limitations, follow-ups) is assembled by code after
the model finishes.

Similar tenders (PRD 13.1) score shared UNSPSC categories 0.35, text similarity 0.35, same buyer 0.15, value
proximity 0.1 and recency 0.05. Likely competitors (13.2) rank organizations that bid on those tenders by
participation count (0.4), average similarity (0.25), recency (0.15), experience with the buyer (0.1) and their win
rate there (0.1). It is a ranking of who tends to participate, not a probability.

Requirement matching (13.3) walks requirement → entity ← company profile. Missing evidence makes a requirement
"to verify", never "not met"; only a fact the company confirmed it lacks makes it unmet.

## Testing

- `backend/tests`: unit tests for the outcome rules, requirement extraction checks and evidence handling, and API
  integration tests against a small fixture graph in a temporary RelateDB store, with Pydantic AI's `TestModel`.
- `frontend/e2e`: nine Playwright scenarios (PRD 17.3) against the production build and the real API over the
  fixture world, with a deterministic model.
- `evaluations/`: the retrieval evaluation (PRD 17.4) with the real model; see
  [`evaluations/results.md`](../evaluations/results.md).

## Deviations from the PRD

- Incremental synchronization with the DNCP API (`incremental_sync`, PRD 8.4, a P2 feature) is not built. The
  database is rebuilt from the bulk files with `historical_ingestion`; the internal batch endpoint it would write
  through exists.
- The demo dataset is limited to IT equipment and services (UNSPSC 43, 8111, 8116) from the 2024–2026 bulk files,
  which keeps the release asset small; the category filter and years are flow parameters.
- Documents are processed for 30 open tenders in the demo database; the flow processes more on request.
- Docker Compose is provided but was not run in the development environment, which had no Docker daemon.

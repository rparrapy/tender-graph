# TenderGraph

TenderGraph turns Paraguay's open public procurement data into competitive intelligence for suppliers. It connects
government buyers, tenders, historical offers, unsuccessful bidders, awards, tender documents and a company's own
capabilities in one [RelateDB](https://relatedb.ai) graph, so an AI analyst can answer procurement questions with
evidence you can inspect.

- **Explore** 3,003 real IT procurement processes, 2,084 organizations and 6,835 bids, with who won and who lost.
- **Know the competition:** likely competitors for a tender, a supplier's win rate by buyer, comparable prices.
- **Read the pliego faster:** requirements extracted from the tender documents, each with its original quote.
- **Ask the analyst:** answers cite tool results ([E1], [E2], …) and show the subgraph of records they used.
- **Decide bid or no-bid:** a rule-based assessment against your company profile that improves as you teach it.

![AI analyst answer with its evidence subgraph](docs/screenshots/analyst-cited.jpg)

| Tender graph | Bid / no-bid assessment |
|---|---|
| ![Tender graph](docs/screenshots/tender-graph.jpg) | ![Assessment](docs/screenshots/assessment.jpg) |

## Quick start

You need [uv](https://docs.astral.sh/uv/), Node.js 22+ with pnpm (`corepack enable`), and for the AI analyst an
[xAI API key](https://console.x.ai). Everything except the analyst works without a key. No ingestion, Prefect or paid
infrastructure is needed to run the demo.

```bash
git clone https://github.com/rparrapy/tender-graph.git && cd tender-graph
cp .env.example .env          # then set XAI_API_KEY
make setup                    # uv sync + pnpm install
make db                       # downloads the prebuilt database to data/demo/tendergraph.rl (~170 MB)
make dev                      # API on :8000, frontend on http://localhost:5173
```

Without `make`:

```bash
cd backend && uv sync && uv run uvicorn tendergraph.main:app --port 8000
cd frontend && pnpm install && pnpm dev
```

The database is a release asset because it is too large for the repository. If the download fails, get
`tendergraph.rl` from the [latest release](https://github.com/rparrapy/tender-graph/releases/latest) and put it in
`data/demo/`, or build it yourself (below).

`docker compose up --build` runs the same two applications against `./data/demo`; it was not tested in the
development environment.

The first semantic search downloads the local embedding model (about 240 MB) to `data/models/`.

## Try it

1. **Competitive intelligence.** Open *Tenders*, pick an open networking tender, and look at *Bidders*, *Likely
   competitors* and *Graph*. Ask the analyst: "Who are our likely competitors and what can we learn from their
   historical performance?" Click a citation to see the record, or a node to expand it.
2. **Documents and graph together.** On a tender with processed documents (for example
   `ocds-03ad3f-485905-1`), ask: "What technical and administrative requirements apply to this opportunity, and have
   companies with similar experience won previous contracts?"
3. **Organizational learning.** Open the DNIT tender `ocds-03ad3f-484233-1`, go to *Requirements* and click *Assess
   my fit*: the mandatory IBM manufacturer authorization is "to verify". Tell the analyst "We recently became an
   authorized distributor for IBM." Approve the
   proposed fact, assess again, and open a new conversation: the knowledge is still there, because it is in the
   database.

The demo company, "Redes Andinas S.A.", is fictional; every procurement record is real.

## How it works

```text
OCDS bulk files ─▶ Prefect flows ─▶ RelateDB file (graph + full-text + vector) ◀─ FastAPI services ◀─ Pydantic AI analyst
pliegos ─────────▶ requirements ──▶                                                      │
                                                                         React + Reagraph frontend
```

- **Backend** (`backend/`, Python 3.13, uv): FastAPI, one RelateDB connection, deterministic services for outcomes,
  competitors, pricing, retrieval and assessments, and a Pydantic AI agent with 16 typed tools.
- **Frontend** (`frontend/`): Vite, React 19, TanStack Query, Reagraph, with types generated from the OpenAPI schema.
- **Pipeline** (`backend/src/tendergraph/ingestion/flows`): Prefect flows `historical_ingestion`,
  `document_ingestion` and `embedding_enrichment`.

See [docs/architecture.md](docs/architecture.md) for the architecture diagram and how RelateDB is used,
[docs/ontology.md](docs/ontology.md) for the graph schema and the bid outcome rules, and
[docs/data-sources.md](docs/data-sources.md) for provenance and licensing.

## Does the graph help? Evaluation

`evaluations/` asks 19 procurement questions of the same model (Grok) with three tool sets. Gold answers are Cypher
queries run against the database; none is written by hand. From [the latest run](evaluations/results.md):

| | Text and vector search only | Graph tools only | Hybrid (TenderGraph) |
|---|---|---|---|
| Correct answers | 6/19 | 13/19 | 18/19 |
| Evidence completeness | 22% | 77% | 96% |
| Input tokens per answer | 31,788 | 8,013 | 11,907 |
| Latency per answer | 9.0 s | 5.8 s | 4.4 s |

Text retrieval alone cannot count, rank or follow bidder relationships, and uses about 2.7 times the hybrid
analyst's tokens trying.
Graph tools alone miss questions that start from document text. One run, one model; see the per-question table
and scoring rules before drawing conclusions. Rerun with `make eval` (stop the API first).

## Development

```bash
make test       # backend unit and integration tests (pytest)
make e2e        # nine Playwright scenarios against a fixture graph with a deterministic model
make openapi    # regenerate frontend API types after changing the API
```

### Rebuild the data

Each flow writes the database, so stop the API first.

```bash
make ingest      # historical_ingestion: downloads 2024–2026 OCDS files and rebuilds data/demo/tendergraph.rl
make documents   # document_ingestion: 30 open tenders' pliegos -> sections and requirements (needs an LLM key)
make embeddings  # embedding_enrichment: re-embed nodes whose text or embedding model changed
```

The historical flow needs the `relate` CLI (`curl -sSfL https://relatedb.ai/install.sh | bash`) for the bulk
import. To run the flows as Prefect deployments, see [`prefect.yaml`](prefect.yaml). With
`INTERNAL_INGESTION_TOKEN` set, `uv run python -m tendergraph.ingestion.flows.documents --via-api` writes through the
running API instead.

## License

Code: [MIT](LICENSE). Procurement data: DNCP Paraguay, CC BY 4.0, via the Open Contracting Partnership; see
[docs/data-sources.md](docs/data-sources.md).

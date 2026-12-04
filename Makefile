DB := data/demo/tendergraph.rl
DB_URL ?= https://github.com/rparrapy/tender-graph/releases/latest/download/tendergraph.rl
UV := DO_NOT_TRACK=1 PYDANTIC_AI_NO_BANNER=1 uv run

.PHONY: setup db api web dev test e2e eval openapi ingest documents embeddings

setup:  ## install backend and frontend dependencies
	cd backend && uv sync
	cd frontend && pnpm install

db: $(DB)  ## download the prebuilt demo database
$(DB):
	mkdir -p $(dir $(DB))
	curl -fL --retry 3 -o $(DB).part $(DB_URL) && mv $(DB).part $(DB)

api: $(DB)  ## FastAPI on :8000
	cd backend && $(UV) uvicorn tendergraph.main:app --port 8000

web:  ## Vite dev server on :5173, proxying /api to :8000
	cd frontend && pnpm dev

dev: $(DB)  ## API and frontend together
	$(MAKE) -j2 api web

test:  ## backend unit and integration tests
	cd backend && $(UV) pytest -q

e2e:  ## Playwright scenarios against the fixture world (no database or LLM needed)
	cd frontend && pnpm exec playwright test

eval:  ## retrieval evaluation with the configured LLM; stop the API first
	cd backend && $(UV) python ../evaluations/run.py

openapi:  ## regenerate frontend API types from the FastAPI schema
	cd backend && $(UV) python scripts/export_openapi.py ../frontend/openapi.json
	cd frontend && pnpm gen:api

# Data pipeline (Prefect flows). Each writes the store, so stop the API first.
ingest:  ## historical OCDS ingestion -> new data/demo/tendergraph.rl
	cd backend && $(UV) python -m tendergraph.ingestion.flows.historical

documents:  ## download pliegos and extract requirements (needs an LLM)
	cd backend && $(UV) python -m tendergraph.ingestion.flows.documents 30

embeddings:  ## re-embed nodes whose text or embedding model changed
	cd backend && $(UV) python -m tendergraph.ingestion.flows.embeddings

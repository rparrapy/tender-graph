"""API server for the Playwright suite: the fixture world (tests/fixtures.py) in a fresh store, keyword embeddings and
Pydantic AI's offline TestModel instead of a real LLM, so every run is deterministic and free.

    uv run python -m tests.e2e_server --port 8001
"""

from __future__ import annotations

import argparse
import tempfile
from pathlib import Path

import uvicorn
from pydantic_ai.models.test import TestModel

import tendergraph.services.retrieval as retrieval
from tendergraph.config import Settings
from tendergraph.main import create_app
from tests.fixtures import DIMS, FakeEmbedder, build_store

# The mock analyst calls two tools and cites what they return (E1, E2 in call order).
ANSWER = ("NetCorp S.A. won this tender and SecuSoft S.R.L. was unsuccessful [E1]. "
          "Both are likely competitors on similar switch tenders [E2].")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8001)
    a = ap.parse_args()
    tmp = Path(tempfile.mkdtemp(prefix="tendergraph-e2e-"))
    retrieval.get_embedder = lambda: FakeEmbedder()
    db = build_store(tmp / "e2e.rl")
    settings = Settings(_env_file=None, llm_provider="test", relate_db_path=tmp / "e2e.rl", data_dir=tmp,
                        sessions_dir=tmp / "sessions", embedding_dimensions=DIMS, prefect_ui_url="http://127.0.0.1:9")
    model = TestModel(call_tools=["get_tender_bidders", "find_likely_competitors"], custom_output_text=ANSWER)
    uvicorn.run(create_app(settings, db=db, model=model), host="127.0.0.1", port=a.port, log_level="warning")


if __name__ == "__main__":
    main()

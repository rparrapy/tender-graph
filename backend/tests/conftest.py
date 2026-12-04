from __future__ import annotations

import os

import pytest

os.environ.setdefault("DO_NOT_TRACK", "1")


@pytest.fixture(scope="session")
def store(tmp_path_factory):
    from tests.fixtures import build_store

    db = build_store(tmp_path_factory.mktemp("store") / "test.rl")
    yield db
    db.close()


@pytest.fixture(autouse=True)
def fake_embeddings(monkeypatch):
    from tests.fixtures import FakeEmbedder

    monkeypatch.setattr("tendergraph.services.retrieval.get_embedder", lambda: FakeEmbedder())


@pytest.fixture
def settings(tmp_path):
    from tendergraph.config import Settings

    return Settings(_env_file=None, llm_provider="test", relate_db_path=tmp_path / "unused.rl", data_dir=tmp_path,
                    sessions_dir=tmp_path / "sessions", embedding_dimensions=4, internal_ingestion_token="secret-token",
                    prefect_ui_url="http://127.0.0.1:9")


@pytest.fixture
def client(store, settings):
    """API client over the shared store. The company profile is reset so each test starts from the demo profile."""
    from fastapi.testclient import TestClient

    from tendergraph.main import create_app

    store.execute("MATCH (p:CompanyProfile) OPTIONAL MATCH (p)-[:HAS_ASSERTION]->(a) DETACH DELETE p, a")
    with TestClient(create_app(settings, db=store)) as c:
        yield c

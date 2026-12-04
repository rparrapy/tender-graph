"""Configurable embeddings (PRD 8.3) with a content-hash cache keyed by model and text."""

from __future__ import annotations

import hashlib
import json
from functools import lru_cache
from pathlib import Path

from tendergraph.config import get_settings


def tender_text(title: str | None, description: str | None, item_text: str | None) -> str:
    """What a tender's embedding encodes: title, description and its item descriptions."""
    return ". ".join(x for x in (title, description, (item_text or "")[:800]) if x)


def section_text(title: str | None, text: str | None) -> str:
    return f"{title}. {(text or '')[:2000]}"


def requirement_text(description: str | None, source_text: str | None) -> str:
    return f"{description}. {source_text}"


class EmbeddingCache:
    """Append-only JSONL cache: {"k": sha1(model|text), "v": [...]}."""

    def __init__(self, path: Path):
        self.path = path
        self.data: dict[str, list[float]] = {}
        if path.exists():
            for line in path.read_text().splitlines():
                try:
                    row = json.loads(line)
                    self.data[row["k"]] = row["v"]
                except (ValueError, KeyError):
                    continue

    @staticmethod
    def key(model: str, text: str) -> str:
        return hashlib.sha1(f"{model}|{text}".encode()).hexdigest()

    def put_many(self, items: dict[str, list[float]]) -> None:
        if not items:
            return
        self.data.update(items)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a") as f:
            for k, v in items.items():
                f.write(json.dumps({"k": k, "v": [round(x, 6) for x in v]}) + "\n")


class Embedder:
    def __init__(self, provider: str, model: str, dims: int, api_key: str = "", base_url: str = ""):
        self.provider, self.model, self.dims = provider, model, dims
        self.api_key, self.base_url = api_key, base_url
        self._fe = None

    def _embed_raw(self, texts: list[str]) -> list[list[float]]:
        if self.provider == "fastembed":
            if self._fe is None:
                from fastembed import TextEmbedding

                self._fe = TextEmbedding(self.model, cache_dir=str(get_settings().data_dir / "models"))
            return [v.tolist() for v in self._fe.embed(texts, batch_size=64)]
        if self.provider == "openai":
            import httpx

            out: list[list[float]] = []
            for i in range(0, len(texts), 128):
                r = httpx.post(f"{(self.base_url or 'https://api.openai.com/v1').rstrip('/')}/embeddings",
                               json={"model": self.model, "input": texts[i:i + 128]},
                               headers={"Authorization": f"Bearer {self.api_key}"}, timeout=120)
                r.raise_for_status()
                out += [d["embedding"] for d in sorted(r.json()["data"], key=lambda d: d["index"])]
            return out
        raise ValueError(f"Unknown embedding provider {self.provider}")

    def embed(self, texts: list[str], cache: EmbeddingCache | None = None) -> list[list[float]]:
        keys = [EmbeddingCache.key(self.model, t) for t in texts]
        missing = [(k, t) for k, t in dict(zip(keys, texts)).items() if not cache or k not in cache.data]
        fresh: dict[str, list[float]] = {}
        if missing:
            vecs = self._embed_raw([t for _, t in missing])
            for (k, _), v in zip(missing, vecs, strict=True):
                if len(v) != self.dims:
                    raise ValueError(f"{self.model} returned {len(v)} dimensions; EMBEDDING_DIMENSIONS is {self.dims}")
                fresh[k] = v
            if cache:
                cache.put_many(fresh)
        lookup = {**(cache.data if cache else {}), **fresh}
        return [lookup[k] for k in keys]

    def embed_one(self, text: str) -> list[float]:
        return self.embed([text])[0]


@lru_cache
def get_embedder() -> Embedder:
    s = get_settings()
    return Embedder(s.embedding_provider, s.embedding_model, s.embedding_dimensions, s.embedding_api_key,
                    s.embedding_base_url)

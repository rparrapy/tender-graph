"""The single RelateDB connection.

A relate connection belongs to the thread that opened it, and a file store allows one writing open across
processes. GraphClient owns one connection on a dedicated thread and funnels every statement through it, which
also serializes writes (PRD 5.1).
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import threading
import time
from pathlib import Path
from typing import Any

import relate


def to_python(v: Any) -> Any:
    """Convert relate values to JSON-friendly Python values."""
    if isinstance(v, relate.Node):
        return {"labels": list(v.labels), **{k: to_python(x) for k, x in dict(v).items() if k != "embedding"}}
    if isinstance(v, relate.Relationship):
        return {"type": v.type, **{k: to_python(x) for k, x in dict(v).items()}}
    if isinstance(v, relate.Vector):
        return list(v.values)
    if isinstance(v, dict):
        return {k: to_python(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [to_python(x) for x in v]
    if hasattr(v, "isoformat"):
        return v.isoformat()
    return v


class GraphClient:
    def __init__(self, path: str | Path, read_only: bool = False):
        self.path = str(path)
        self.read_only = read_only
        self._pool = concurrent.futures.ThreadPoolExecutor(max_workers=1, thread_name_prefix="relate")
        self._conn: relate.Connection | None = None
        self._pool.submit(self._open).result()
        self.last_ms = 0.0

    def _open(self) -> None:
        self._conn = relate.connect(self.path, read_only=self.read_only)

    def _run(self, fn):
        if threading.current_thread().name.startswith("relate"):
            return fn()
        return self._pool.submit(fn).result()

    def query(self, cypher: str, params: dict | None = None) -> list[dict]:
        def go():
            t = time.perf_counter()
            rows = self._conn.execute(cypher, params or {}).fetchall()
            self.last_ms = (time.perf_counter() - t) * 1000
            return [{k: to_python(v) for k, v in dict(r).items()} for r in rows]
        return self._run(go)

    async def aquery(self, cypher: str, params: dict | None = None) -> list[dict]:
        return await asyncio.get_running_loop().run_in_executor(self._pool, self.query, cypher, params)

    def query_type(self, cypher: str) -> str:
        """The statement's type from EXPLAIN: 'r' read, 'w'/'rw' write, 's' schema."""
        return self._run(lambda: self._conn.execute("EXPLAIN " + cypher).consume().query_type)

    def write(self, statements: list[tuple[str, dict]]) -> None:
        """Run several statements in one transaction."""
        def go():
            self._conn.autocommit = False
            try:
                for cypher, params in statements:
                    self._conn.execute(cypher, params)
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise
            finally:
                self._conn.autocommit = True
        self._run(go)

    def execute(self, cypher: str, params: dict | None = None) -> None:
        self._run(lambda: self._conn.execute(cypher, params or {}).consume())

    def close(self) -> None:
        if self._conn is not None:
            self._pool.submit(self._conn.close).result()
            self._conn = None
        self._pool.shutdown(wait=True)

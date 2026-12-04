"""Prefect flow `historical_ingestion` (PRD 8.1): OCDS bulk files -> validated RelateDB snapshot.

    uv run python -m tendergraph.ingestion.flows.historical --start-year 2024 --end-year 2026

The snapshot is built in data/staging/<publisher>/ and only replaces the output database after it validates.
Stop the API before publishing: a file store allows one writer.
"""

from __future__ import annotations

import argparse
import gzip
import json
import os
import shutil
import subprocess
import zlib
from datetime import UTC, datetime
from pathlib import Path

import duckdb
import httpx
from prefect import flow, get_run_logger, task
from prefect.cache_policies import NO_CACHE

from tendergraph.config import get_settings
from tendergraph.extraction.embeddings import EmbeddingCache, get_embedder
from tendergraph.graph.schema import all_index_statements
from tendergraph.ingestion.publishers.base import CategoryFilter
from tendergraph.ingestion.publishers.paraguay import get_publisher
from tendergraph.ingestion.tasks.parquet import write_parquet
from tendergraph.ingestion.transforms.ocds import Rows, normalize_record


def relate_binary() -> str:
    for c in (shutil.which("relate"), str(Path.home() / ".local/bin/relate")):
        if c and Path(c).exists():
            return c
    raise RuntimeError("relate CLI not found; install with: curl -sSfL https://relatedb.ai/install.sh | bash")


def staging_dir(publisher: str) -> Path:
    d = get_settings().data_dir / "staging" / publisher
    d.mkdir(parents=True, exist_ok=True)
    return d


@task(retries=3, retry_delay_seconds=[10, 30, 90], cache_policy=NO_CACHE)
def download(url: str, dest: Path) -> Path:
    log = get_run_logger()
    if dest.exists() and dest.stat().st_size > 0:
        log.info(f"{dest.name} already downloaded ({dest.stat().st_size / 1e6:.0f} MB)")
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".part")
    with httpx.stream("GET", url, follow_redirects=True, timeout=600) as r:
        r.raise_for_status()
        with tmp.open("wb") as f:
            for chunk in r.iter_bytes(1 << 20):
                f.write(chunk)
    tmp.rename(dest)
    log.info(f"Downloaded {dest.name} ({dest.stat().st_size / 1e6:.0f} MB)")
    return dest


@task(cache_policy=NO_CACHE)
def validate_file(path: Path) -> dict:
    """Gzip integrity (full CRC check) and JSONL structure of the first records."""
    with path.open("rb") as f:
        if f.read(2) != b"\x1f\x8b":
            raise ValueError(f"{path} is not gzip")
    d = zlib.decompressobj(16 + zlib.MAX_WBITS)
    with path.open("rb") as f:
        while chunk := f.read(1 << 22):
            d.decompress(chunk)
    if not d.eof:
        raise ValueError(f"{path} is truncated")
    with gzip.open(path, "rt") as f:
        for _, line in zip(range(5), f):
            rec = json.loads(line)
            if "ocid" not in rec or "tender" not in rec:
                raise ValueError(f"{path}: records lack ocid/tender; not OCDS compiled releases")
    return {"file": path.name, "bytes": path.stat().st_size}


@task(cache_policy=NO_CACHE)
def filter_records(paths: list[Path], flt: CategoryFilter, limit: int | None, out: Path) -> dict:
    """Stream each file and keep matching processes; the newest compiled release wins per OCID.

    A streaming Python pass, not DuckDB read_json: the nested records exhaust DuckDB's memory on these files.
    """
    keep: dict[str, tuple[str, int, int]] = {}  # ocid -> (date, file index, line no)
    scanned = 0
    for fi, p in enumerate(paths):
        with gzip.open(p, "rt") as f:
            for ln, line in enumerate(f):
                scanned += 1
                if '"UNSPSC"' not in line:
                    continue
                rec = json.loads(line)
                if not flt.matches(rec):
                    continue
                prev = keep.get(rec["ocid"])
                if prev is None or (rec.get("date") or "") >= prev[0]:
                    keep[rec["ocid"]] = (rec.get("date") or "", fi, ln)
    wanted: dict[int, set[int]] = {}
    for _, fi, ln in sorted(keep.values(), key=lambda v: v[0], reverse=True)[: limit or None]:
        wanted.setdefault(fi, set()).add(ln)
    n = 0
    with out.open("w") as o:
        for fi, p in enumerate(paths):
            lines = wanted.get(fi, set())
            with gzip.open(p, "rt") as f:
                for ln, line in enumerate(f):
                    if ln in lines:
                        o.write(line if line.endswith("\n") else line + "\n")
                        n += 1
    get_run_logger().info(f"Scanned {scanned} records, kept {n} processes")
    return {"scanned": scanned, "kept": n}


@task(cache_policy=NO_CACHE)
def normalize(path: Path, publisher: str) -> Rows:
    pub = get_publisher(publisher)
    rows, now = Rows(), datetime.now(UTC).isoformat(timespec="seconds")
    with path.open() as f:
        for line in f:
            try:
                normalize_record(json.loads(line), rows, pub, now)
            except Exception as e:  # one bad record must not stop the run
                rows.rejected.append({"reason": f"{type(e).__name__}: {e}"[:300]})
    get_run_logger().info(f"Normalized: {rows.counts()}")
    return rows


@task(cache_policy=NO_CACHE)
def check_integrity(rows: Rows) -> int:
    """Drop and count relationships whose endpoints were not produced as nodes."""
    ids = {nid for bucket in rows.nodes.values() for nid in bucket}
    orphaned = 0
    for rtype, bucket in rows.rels.items():
        for key in [k for k in bucket if k[0] not in ids or k[1] not in ids]:
            del bucket[key]
            orphaned += 1
    return orphaned


@task(cache_policy=NO_CACHE)
def embed_tenders(rows: Rows) -> dict:
    emb = get_embedder()
    cache = EmbeddingCache(get_settings().data_dir / "staging" / "embedding_cache.jsonl")
    tenders = list(rows.nodes["Tender"].values())
    texts = [". ".join(x for x in (t.get("title"), t.get("description"), (t.get("item_text") or "")[:800]) if x)
             for t in tenders]
    for t, v in zip(tenders, emb.embed(texts, cache=cache), strict=True):
        t["embedding"] = v
        t["embedding_model"] = emb.model
    return {"model": emb.model, "dimensions": emb.dims, "count": len(tenders)}


@task(cache_policy=NO_CACHE)
def quality_report(manifest: dict, kept: int, rejected: int, orphaned: int, extra: dict) -> dict:
    """PRD 8.6 metrics, computed with DuckDB over the Parquet files."""
    con = duckdb.connect()
    for label, f in manifest["nodes"].items():  # strip relate header suffixes (id:ID(X), name:string)
        cols = [r[0] for r in con.execute(f"DESCRIBE SELECT * FROM '{f}'").fetchall()]
        sel = ", ".join(f'"{c}" AS "{c.split(":")[0] or c}"' if not c.startswith(("id:ID", ":")) else f'"{c}"'
                        for c in cols)
        con.execute(f'CREATE VIEW "{label}" AS SELECT {sel} FROM \'{f}\'')

    def q(sql: str):
        return con.execute(sql).fetchone()[0]

    def rel_files(rtype: str) -> str:
        files = [f for t, f in manifest["relationships"] if t == rtype]
        return "[" + ",".join(f"'{f}'" for f in files) + "]" if files else "[]"

    def pct(a, b):
        return round(100 * a / b, 1) if b else 0.0

    tenders = q("SELECT count(*) FROM Tender")
    with_bidders = q(f"SELECT count(DISTINCT \":START_ID(Tender)\") FROM read_parquet({rel_files('HAS_BID')})")
    bids = q("SELECT count(*) FROM Bid")
    priced = q("SELECT count(*) FROM Bid WHERE amount IS NOT NULL")
    final = q("SELECT count(*) FROM Tender WHERE status = 'complete'")
    final_won = q(f"""SELECT count(DISTINCT t."id:ID(Tender)") FROM Tender t
        JOIN read_parquet({rel_files('HAS_BID')}) h ON h.":START_ID(Tender)" = t."id:ID(Tender)"
        JOIN Bid b ON b."id:ID(Bid)" = h.":END_ID(Bid)"
        WHERE t.status = 'complete' AND b.outcome IN ('awarded', 'partially_awarded')""")
    with_docs = q("SELECT count(DISTINCT ocid) FROM Document WHERE url IS NOT NULL")
    outcomes = dict(con.execute("SELECT outcome, count(*) FROM Bid GROUP BY 1").fetchall())
    return {
        "processes_discovered": kept, "processes_imported": tenders, "records_rejected": rejected,
        "unique_organizations": q("SELECT count(*) FROM Organization"),
        "unresolved_organizations": q("SELECT count(*) FROM Organization WHERE NOT resolved"),
        "bids": bids, "bid_records": q("SELECT count(*) FROM Bid WHERE bid_kind = 'bid_record'"),
        "tenderer_records": q("SELECT count(*) FROM Bid WHERE bid_kind = 'tenderer_record'"),
        "awards": q("SELECT count(*) FROM Award"),
        "documents": q("SELECT count(*) FROM Document"),
        "pct_processes_with_bidders": pct(with_bidders, tenders), "pct_bids_with_price": pct(priced, bids),
        "pct_finalized_with_winner": pct(final_won, final), "pct_processes_with_documents": pct(with_docs, tenders),
        "orphaned_relationships": orphaned, "bid_outcomes": outcomes,
        "coverage_start": q("SELECT min(date_published) FROM Tender"),
        "coverage_end": q("SELECT max(date_published) FROM Tender"), **extra,
    }


@task(cache_policy=NO_CACHE)
def import_graph(manifest: dict, db_path: Path) -> dict:
    if db_path.exists():
        shutil.rmtree(db_path) if db_path.is_dir() else db_path.unlink()
    args = [relate_binary(), "import", "--database", str(db_path), "--json"]
    args += [a for label, f in manifest["nodes"].items() for a in ("--nodes", f"{label}={f}")]
    args += [a for t, f in manifest["relationships"] for a in ("--relationships", f"{t}={f}")]
    r = subprocess.run(args, capture_output=True, text=True, env={**os.environ, "DO_NOT_TRACK": "1"})
    if r.returncode != 0:
        raise RuntimeError(f"relate import failed ({r.returncode}): {r.stdout[-1500:]} {r.stderr[-1500:]}")
    report = json.loads(r.stdout)
    return {"nodes": report.get("nodes"), "relationships": report.get("relationships")}


@task(cache_policy=NO_CACHE)
def finalize_store(db_path: Path, dims: int, report: dict) -> dict:
    """Create indexes, run validation queries and record the IngestionRun node."""
    from tendergraph.graph.client import GraphClient

    db = GraphClient(db_path)
    try:
        for stmt in all_index_statements(dims):
            db.execute(stmt)
        checks = {
            "tenders": db.query("MATCH (t:Tender) RETURN count(t) AS n")[0]["n"],
            "fulltext_hits": len(db.query("MATCH (t:Tender) SEARCH t IN (FULLTEXT INDEX tender_text FOR 'adquisicion' "
                                          "LIMIT 5) SCORE AS s RETURN t.id")),
            "bid_paths": db.query("MATCH (:Tender)-[:HAS_BID]->(:Bid)-[:SUBMITTED_BY]->(:Organization) "
                                  "RETURN count(*) AS n")[0]["n"],
        }
        if checks["tenders"] != report["processes_imported"] or not checks["fulltext_hits"] or not checks["bid_paths"]:
            raise RuntimeError(f"Snapshot validation failed: {checks}")
        run = {k: (json.dumps(v) if isinstance(v, (dict, list)) else v) for k, v in report.items()}
        db.write([("MERGE (r:IngestionRun {id: $id}) SET r += $props", {"id": run["id"], "props": run})])
    finally:
        db.close()
    return checks


@task(cache_policy=NO_CACHE)
def publish(staged: Path, output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    tmp = output.with_name(output.name + ".new")
    shutil.copy2(staged, tmp)
    os.replace(tmp, output)
    return output


@flow(name="historical_ingestion", log_prints=True)
def historical_ingestion(publisher: str = "paraguay_dncp", start_year: int = 2024, end_year: int = 2026,
                         category_prefixes: list[str] | None = None, limit: int | None = None,
                         output_path: str | None = None) -> dict:
    s = get_settings()
    pub = get_publisher(publisher)
    flt = CategoryFilter(tuple(category_prefixes), f"UNSPSC {', '.join(category_prefixes)}") if category_prefixes \
        else pub.default_filter
    stage = staging_dir(publisher)
    started = datetime.now(UTC).isoformat(timespec="seconds")
    years = list(range(start_year, end_year + 1))
    paths = [download(pub.file_url(y), s.data_dir / "raw" / f"{y}.jsonl.gz") for y in years]
    for p in paths:
        validate_file(p)
    filtered = filter_records(paths, flt, limit, stage / "filtered.jsonl")
    rows = normalize(stage / "filtered.jsonl", publisher)
    orphaned = check_integrity(rows)
    emb = embed_tenders(rows)
    manifest = write_parquet(rows, stage / "parquet", s.embedding_dimensions)
    finished = datetime.now(UTC).isoformat(timespec="seconds")
    report = quality_report(manifest, filtered["kept"], len(rows.rejected), orphaned, {
        "id": f"ingestion:{finished}", "publisher": pub.name, "dataset_url": pub.dataset_url,
        "license_url": pub.license_url, "years": f"{start_year}-{end_year}", "category_filter": flt.description,
        "embedding_model": emb["model"], "embedding_dimensions": emb["dimensions"], "started_at": started,
        "finished_at": finished,
    })
    (stage / "quality_report.json").write_text(json.dumps(report, indent=2))
    staged_db = stage / "tendergraph.rl"
    import_graph(manifest, staged_db)
    finalize_store(staged_db, s.embedding_dimensions, report)
    out = publish(staged_db, Path(output_path) if output_path else s.relate_db_path)
    print(json.dumps(report, indent=2))
    return {"database": str(out), **report}


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--publisher", default="paraguay_dncp")
    ap.add_argument("--start-year", type=int, default=get_settings().ocds_start_year)
    ap.add_argument("--end-year", type=int, default=get_settings().ocds_end_year)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--output")
    a = ap.parse_args()
    historical_ingestion(a.publisher, a.start_year, a.end_year, None, a.limit, a.output)

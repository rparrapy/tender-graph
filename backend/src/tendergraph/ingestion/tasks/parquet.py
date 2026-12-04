"""Write normalized rows as Parquet files in the header format `relate import` reads.

relate import does not take list columns, so organization roles become a ';'-joined string plus boolean flags.
Embeddings are the one list column, declared as a vector in the header.
"""

from __future__ import annotations

from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from tendergraph.graph.schema import label_of
from tendergraph.ingestion.transforms.ocds import Rows


NUMERIC = {"amount", "unit_amount", "quantity", "confidence", "awarded_lots", "applicable_lots", "number_of_tenderers"}


def _arrow_type(values: list, name: str = "") -> pa.DataType:
    kinds = {type(v) for v in values if v is not None}
    if not kinds:
        return pa.float64() if name in NUMERIC else pa.string()
    if kinds <= {bool}:
        return pa.bool_()
    if kinds <= {int}:
        return pa.int64()
    if kinds <= {int, float}:
        return pa.float64()
    return pa.string()


def _header(name: str, t: pa.DataType) -> str:
    """relate import re-detects untyped columns (a code like '81111805' would become an integer)."""
    return f"{name}:string" if t == pa.string() else name


def _cast(v, t: pa.DataType):
    if v is None:
        return None
    if t == pa.string():
        return str(v)
    if t == pa.float64():
        return float(v)
    return v


def _prepare_org(row: dict) -> dict:
    roles = row.get("roles") or set()
    return {**row, "roles": ";".join(sorted(roles)) or None, "is_buyer": "buyer" in roles,
            "is_tenderer": "tenderer" in roles, "is_supplier": "supplier" in roles}


def write_parquet(rows: Rows, out: Path, dims: int) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for f in out.glob("*.parquet"):
        f.unlink()
    manifest: dict = {"nodes": {}, "relationships": []}
    for label, bucket in rows.nodes.items():
        data = [(_prepare_org(r) if label == "Organization" else r) for r in bucket.values()]
        if not data:
            continue
        cols = sorted({k for r in data for k in r} - {"id", "embedding"})
        arrays, names = [pa.array([r["id"] for r in data], pa.string())], [f"id:ID({label})"]
        for c in cols:
            vals = [r.get(c) for r in data]
            t = _arrow_type(vals, c)
            arrays.append(pa.array([_cast(v, t) for v in vals], t))
            names.append(_header(c, t))
        if any(r.get("embedding") is not None for r in data):
            arrays.append(pa.array([r.get("embedding") for r in data], pa.list_(pa.float32())))
            names.append(f"embedding:vector{{coordinateType:float,dimensions:{dims}}}")
        path = out / f"nodes_{label}.parquet"
        pq.write_table(pa.table(arrays, names=names), path)
        manifest["nodes"][label] = str(path)
    for rtype, bucket in rows.rels.items():
        groups: dict[tuple[str, str], list] = {}
        for (s, e), props in bucket.items():
            groups.setdefault((label_of(s), label_of(e)), []).append((s, e, props))
        for (sl, el), items in groups.items():
            cols = sorted({k for _, _, p in items for k in p})
            arrays = [pa.array([s for s, _, _ in items], pa.string()), pa.array([e for _, e, _ in items], pa.string())]
            names = [f":START_ID({sl})", f":END_ID({el})"]
            for c in cols:
                vals = [p.get(c) for _, _, p in items]
                t = _arrow_type(vals, c)
                arrays.append(pa.array([_cast(v, t) for v in vals], t))
                names.append(_header(c, t))
            path = out / f"rels_{rtype}_{sl}_{el}.parquet"
            pq.write_table(pa.table(arrays, names=names), path)
            manifest["relationships"].append((rtype, str(path)))
    return manifest

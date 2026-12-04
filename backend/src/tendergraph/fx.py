"""USD to PYG conversion with Banco Central del Paraguay's daily reference rates (data/usd_pyg_bcp.csv).

Refresh the table with `uv run python scripts/fetch_usd_pyg.py`. A date without a published rate (weekend, holiday)
uses the latest earlier one; dates before the table start use its first rate.
"""

from __future__ import annotations

import bisect
import csv
from functools import lru_cache
from pathlib import Path

RATES = Path(__file__).parent / "data" / "usd_pyg_bcp.csv"
SOURCE = "Banco Central del Paraguay reference rate"


@lru_cache
def _table() -> tuple[list[str], list[float]]:
    with RATES.open() as f:
        rows = [(r["date"], float(r["pyg_per_usd"])) for r in csv.DictReader(f)]
    return [d for d, _ in rows], [v for _, v in rows]


def usd_rate(day: str) -> tuple[str, float]:
    """(date of the rate used, guaraníes per dollar) for an ISO date."""
    dates, values = _table()
    i = max(bisect.bisect_right(dates, day[:10]) - 1, 0)
    return dates[i], values[i]


def to_pyg(amount: float | None, currency: str | None, day: str | None) -> dict | None:
    """The amount in guaraníes, with the rate used when it was converted. None when it cannot be determined."""
    if amount is None:
        return None
    if currency == "PYG":
        return {"amount_pyg": amount}
    if currency == "USD" and day:
        rate_date, rate = usd_rate(day)
        return {"amount_pyg": round(amount * rate), "fx_rate": rate, "fx_rate_date": rate_date, "fx_source": SOURCE}
    return None

"""Download Banco Central del Paraguay's daily USD reference rates into src/tendergraph/data/usd_pyg_bcp.csv.

    uv run python scripts/fetch_usd_pyg.py [first_year] [last_year]

Source: BCP "Cotización Referencial de Monedas - Histórico Anual"
(https://www.bcp.gov.py/webapps/web/cotizacion/monedas-historica), guaraníes per US dollar. Days without a
published rate (weekends, holidays) are absent; lookups use the latest earlier rate.
"""

from __future__ import annotations

import csv
import html
import re
import sys
from datetime import date
from pathlib import Path

import httpx

URL = "https://www.bcp.gov.py/webapps/web/cotizacion/monedas-historica"
OUT = Path(__file__).resolve().parents[1] / "src" / "tendergraph" / "data" / "usd_pyg_bcp.csv"


def year_rates(client: httpx.Client, year: int) -> list[tuple[str, float]]:
    r = client.post(URL, data={"anho": str(year), "moneda": "USD"})
    r.raise_for_status()
    out = []
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", r.text, re.S):
        cells = [html.unescape(re.sub("<[^>]+>", "", c)).strip() for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)]
        if len(cells) != 13 or not cells[0].isdigit():
            continue
        day = int(cells[0])
        for month, v in enumerate(cells[1:], start=1):
            if re.fullmatch(r"[\d.]+,\d+", v):
                try:
                    d = date(year, month, day)
                except ValueError:
                    continue
                out.append((d.isoformat(), float(v.replace(".", "").replace(",", "."))))
    if not out:
        raise RuntimeError(f"No rates parsed for {year}; the BCP page layout may have changed")
    return out


def main() -> None:
    first = int(sys.argv[1]) if len(sys.argv) > 1 else 2010
    last = int(sys.argv[2]) if len(sys.argv) > 2 else date.today().year
    rows: list[tuple[str, float]] = []
    with httpx.Client(timeout=60, headers={"User-Agent": "Mozilla/5.0 (TenderGraph exchange-rate import)"}) as c:
        for y in range(first, last + 1):
            rows += year_rates(c, y)
            print(y, "ok")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["date", "pyg_per_usd"])
        w.writerows(sorted(rows))
    print(f"Wrote {len(rows)} rates to {OUT}")


if __name__ == "__main__":
    main()

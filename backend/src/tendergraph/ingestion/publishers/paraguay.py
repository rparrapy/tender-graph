"""Paraguay's Dirección Nacional de Contrataciones Públicas (DNCP), OCP Data Registry publication 63."""

from __future__ import annotations

from .base import CategoryFilter, Publisher


class ParaguayDNCP(Publisher):
    def source_url(self, record: dict) -> str | None:
        for d in (record.get("tender") or {}).get("documents") or []:
            if d.get("documentType") == "tenderNotice" and d.get("url"):
                return d["url"]
        return None


PARAGUAY = ParaguayDNCP(
    key="paraguay_dncp",
    name="Dirección Nacional de Contrataciones Públicas (DNCP), Paraguay",
    dataset_url="https://data.open-contracting.org/en/publication/63",
    download_url="https://data.open-contracting.org/en/publication/63/download?name={year}.jsonl.gz",
    license_url="https://creativecommons.org/licenses/by/4.0/",
    currency="PYG",
    id_schemes=("PY-RUC", "DNCP-SICP-CODE"),
    allowed_document_hosts=("www.contrataciones.gov.py", "contrataciones.gov.py"),
    # 43: IT and telecommunications equipment; 8111: computer services; 8116: IT service delivery.
    default_filter=CategoryFilter(("43", "8111", "8116"), "UNSPSC 43, 8111, 8116 (IT equipment and services)"),
    pliego_markers=("pliego", "pbc"),
)

PUBLISHERS = {PARAGUAY.key: PARAGUAY}


def get_publisher(key: str) -> Publisher:
    if key not in PUBLISHERS:
        raise KeyError(f"Unknown publisher {key}; known: {', '.join(PUBLISHERS)}")
    return PUBLISHERS[key]

"""Publisher adapters isolate everything specific to one OCDS source, so other countries can be added."""

from __future__ import annotations

from dataclasses import dataclass, field


@dataclass
class CategoryFilter:
    """Keep a process when any item has a UNSPSC classification starting with one of the prefixes."""
    unspsc_prefixes: tuple[str, ...]
    description: str = ""

    def codes(self, record: dict) -> list[str]:
        out = []
        for item in (record.get("tender") or {}).get("items") or []:
            for c in item.get("additionalClassifications") or []:
                if c.get("scheme") == "UNSPSC" and str(c.get("id", "")).startswith(self.unspsc_prefixes):
                    out.append(str(c["id"]))
        return out

    def matches(self, record: dict) -> bool:
        return bool(self.codes(record))


@dataclass
class Publisher:
    key: str
    name: str
    dataset_url: str
    download_url: str  # with {year}
    license_url: str
    currency: str
    id_schemes: tuple[str, ...]  # trusted organization identifier schemes, in order
    allowed_document_hosts: tuple[str, ...]
    default_filter: CategoryFilter
    pliego_markers: tuple[str, ...] = field(default=())

    def file_url(self, year: int) -> str:
        return self.download_url.format(year=year)

    def org_id(self, party_id: str | None) -> str | None:
        """Canonical id for an OCDS party id from a trusted scheme, else None (never merge by name)."""
        if not party_id:
            return None
        for scheme in self.id_schemes:
            if party_id.startswith(scheme + "-"):
                return f"org:{party_id}"
        return None

    def source_url(self, record: dict) -> str | None:
        raise NotImplementedError

"""Download and parse tender documents into semantic sections (PRD 8.2).

Formats: DNCP's electronic pliego JSON (clauses with the buyer's filled-in values), HTML (split at headings) and PDF
(LiteParse, one section per page with its page number; no OCR unless configured). Downloads are restricted to the
publisher's hosts over HTTPS, refuse private addresses and redirects elsewhere, and are size-capped.
"""

from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import re
import socket
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

ALLOWED_HOSTS = {"www.contrataciones.gov.py", "contrataciones.gov.py"}
EXTRACT_SECTION = re.compile(r"requisito|especificaci|suministro", re.I)
EXTRACT_CLAUSE = re.compile(r"autorizaci[oó]n del fabricante|muestras|garant[ií]a de los bienes|experiencia", re.I)
SKIP_SECTION = re.compile(r"formulario|modelo de contrato", re.I)
SKIP_CLAUSE = re.compile(r"conflicto de inter|confidencialidad|aclaraci[oó]n de las ofertas|disconformidades|notificaci[oó]n "
                         r"del resultado|audiencia|desempate|unidad solicitante|an[aá]lisis de precios|sucursales", re.I)


@dataclass
class Section:
    anchor: str
    title: str
    text: str
    position: int
    group: str | None = None
    page: int | None = None
    extract: bool = True  # whether requirement extraction should read it


class DocumentError(Exception):
    """A document could not be retrieved or parsed; recorded on the Document node, never fatal for the flow."""


def _check_url(url: str) -> None:
    u = urlparse(url)
    if u.scheme != "https" or u.hostname not in ALLOWED_HOSTS:
        raise DocumentError(f"Refusing to fetch {u.scheme}://{u.hostname}: not an allowed publisher host")
    for info in socket.getaddrinfo(u.hostname, 443, proto=socket.IPPROTO_TCP):
        ip = ipaddress.ip_address(info[4][0])
        if not ip.is_global:
            raise DocumentError(f"Refusing to fetch {u.hostname}: resolves to non-public address")


async def fetch(client: httpx.AsyncClient, url: str, max_bytes: int, attempts: int = 3) -> tuple[bytes, str]:
    """GET with retries on dropped connections and timeouts (the portal drops some under load)."""
    for i in range(attempts):
        try:
            return await _fetch_once(client, url, max_bytes)
        except (httpx.TransportError, httpx.TimeoutException):
            if i == attempts - 1:
                raise
            await asyncio.sleep(2 * (i + 1))
    raise AssertionError("unreachable")


async def _fetch_once(client: httpx.AsyncClient, url: str, max_bytes: int) -> tuple[bytes, str]:
    """GET with host checks on every redirect hop and a byte cap. Returns (content, content type)."""
    for _ in range(5):
        _check_url(url)
        async with client.stream("GET", url, follow_redirects=False) as r:
            if r.is_redirect:
                url = urljoin(url, r.headers["location"])
                continue
            if r.status_code != 200:
                raise DocumentError(f"HTTP {r.status_code}")
            if int(r.headers.get("content-length") or 0) > max_bytes:
                raise DocumentError(f"Document larger than {max_bytes} bytes")
            buf = bytearray()
            async for chunk in r.aiter_bytes():
                buf += chunk
                if len(buf) > max_bytes:
                    raise DocumentError(f"Document larger than {max_bytes} bytes")
            return bytes(buf), r.headers.get("content-type", "")
    raise DocumentError("Too many redirects")


def content_hash(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def html_text(html: str | None) -> str:
    if not html:
        return ""
    soup = BeautifulSoup(html, "html.parser")
    for tr in soup.find_all("tr"):  # one line per table row
        cells = [re.sub(r"\s+", " ", c.get_text(" ")).strip() for c in tr.find_all(["td", "th"], recursive=False)]
        tr.replace_with(" | ".join(c for c in cells if c) + "\n")
    for br in soup.find_all(["br", "p", "li", "div", "h1", "h2", "h3", "h4"]):
        br.append("\n")
    text = soup.get_text()
    text = re.sub(r"[ \t\r\xa0]+", " ", text)
    return re.sub(r"\n\s*\n+", "\n", text).strip()


def parse_pliego_json(data: bytes) -> list[Section]:
    doc = json.loads(data)
    values = doc.get("datos") or {}
    out: list[Section] = []
    for sec in sorted((doc.get("plantilla") or {}).values(), key=lambda s: s.get("position") or 0):
        group = sec.get("nombre") or ""
        clauses = sorted((sec.get("clausulas") or {}).values(), key=lambda c: c.get("position") or 0)
        for c in clauses:
            ident = c.get("identificador") or ""
            filled = values.get(ident) or {}
            if filled.get("no_aplica") or filled.get("excluida"):
                continue
            if "valor" in filled:
                text = html_text(filled["valor"] if isinstance(filled["valor"], str) else json.dumps(filled["valor"]))
            elif c.get("no_aplica"):
                continue
            else:
                text = html_text(" ".join(c.get(k) or "" for k in ("pre_informacion", "cuerpo", "post_informacion")))
            if len(text.split()) < 8:
                continue
            title = c.get("titulo") or ident
            extract = (not SKIP_SECTION.search(group) and not SKIP_CLAUSE.search(title)
                       and bool(EXTRACT_SECTION.search(group) or EXTRACT_CLAUSE.search(title)))
            out.append(Section(ident, title, text, len(out) + 1, group, None, extract))
    return out


def parse_html(data: bytes) -> list[Section]:
    soup = BeautifulSoup(data, "html.parser")
    for s in soup(["script", "style", "nav", "header", "footer"]):
        s.decompose()
    out: list[Section] = []
    title, buf = "Introducción", []

    def flush():
        text = re.sub(r"\s+", " ", " ".join(buf)).strip()
        if len(text.split()) >= 8:
            out.append(Section(re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:80] or f"s{len(out)+1}",
                               title[:200], text, len(out) + 1))

    for el in soup.find_all(["h1", "h2", "h3", "h4", "p", "li", "td"]):
        if el.name in ("h1", "h2", "h3", "h4"):
            flush()
            title, buf = el.get_text(" ", strip=True) or title, []
        else:
            buf.append(el.get_text(" ", strip=True))
    flush()
    return out


def parse_pdf(data: bytes, ocr: bool = False) -> list[Section]:
    from liteparse import LiteParse

    parser = LiteParse(ocr_enabled=ocr, quiet=True, max_pages=200, continue_on_page_error=True, parse_timeout=120)
    try:
        result = parser.parse(data)
    finally:
        parser.close()
    out = []
    for p in result.pages:
        text = re.sub(r"[ \t]+", " ", p.text or "").strip()
        if len(text.split()) < 8:
            continue
        first = next((ln.strip() for ln in text.splitlines() if len(ln.strip()) > 3), f"Página {p.page_num}")
        out.append(Section(f"page-{p.page_num}", first[:120], text, len(out) + 1, None, p.page_num))
    if not out and result.total_pages:
        raise DocumentError("PDF has no text layer; OCR is disabled")
    return out


def parse(data: bytes, content_type: str, url: str) -> tuple[str, list[Section]]:
    """Detect the format from content, not the declared type. Returns (kind, sections)."""
    head = data[:512].lstrip()
    if head.startswith(b"%PDF"):
        return "pdf", parse_pdf(data)
    if head.startswith(b"{") and b"plantilla" in data[:4096]:
        return "pliego_json", parse_pliego_json(data)
    if head[:1] == b"<" or "html" in content_type:
        return "html", parse_html(data)
    if head.startswith(b"PK"):
        raise DocumentError("ZIP archives are not processed")
    raise DocumentError(f"Unsupported document format ({content_type or 'unknown'})")

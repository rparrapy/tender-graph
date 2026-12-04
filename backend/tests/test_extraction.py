"""Document parsing and requirement post-processing: the guards that keep extracted knowledge honest."""

from __future__ import annotations

import json

import pytest

from tendergraph.extraction.documents import DocumentError, _check_url, parse
from tendergraph.extraction.requirements import ExtractedRequirement, postprocess
from tendergraph.extraction.documents import Section

TEXT = ("El oferente deberá contar con certificación ISO/IEC 27001:2013 vigente.\n"
        "En caso de consorcio, cada integrante deberá presentar la constancia de RUC.")
SECTION = Section("requisitos", "Requisitos", TEXT, 1)


def req(source: str, obligation: str = "mandatory", **kw) -> ExtractedRequirement:
    return ExtractedRequirement(category=kw.pop("category", "certifications"), description="x", source_text=source,
                                obligation=obligation, confidence=0.9, **kw)


def test_unverifiable_quotes_are_dropped():
    out, dropped = postprocess(SECTION, [req("deberá contar con certificación ISO/IEC 27001:2013"),
                                         req("El oferente deberá contar con certificación ISO 9001")])
    assert dropped == 1 and len(out) == 1


def test_quote_match_ignores_case_and_whitespace():
    out, dropped = postprocess(SECTION, [req("EL OFERENTE   deberá contar con certificación ISO/IEC 27001:2013")])
    assert dropped == 0 and len(out) == 1


def test_conditional_language_is_never_mandatory():
    out, _ = postprocess(SECTION, [req("En caso de consorcio, cada integrante deberá presentar la constancia de RUC")])
    assert out[0]["obligation"] == "unknown"
    out, _ = postprocess(SECTION, [req("El oferente deberá contar con certificación ISO/IEC 27001:2013 vigente")])
    assert out[0]["obligation"] == "mandatory"


def test_entities_are_canonicalized_to_profile_ids():
    out, _ = postprocess(SECTION, [req("El oferente deberá contar con certificación ISO/IEC 27001:2013",
                                       entities=[{"kind": "certification", "name": "ISO/IEC 27001:2013"}])])
    assert out[0]["entities"] == [{"kind": "certification", "name": "ISO 27001"}]


def test_pliego_json_uses_filled_values_and_skips_not_applicable():
    clause = lambda i, pos, title, body: {"identificador": i, "position": pos, "titulo": title,  # noqa: E731
                                          "cuerpo": body, "tipo_componente": "richtext"}
    doc = {"plantilla": {
        "req": {"nombre": "Requisitos de participación", "position": 2, "clausulas": {
            "exp": clause("exp", 0, "Experiencia requerida", "<p>Texto de plantilla genérico sin completar aquí.</p>"),
            "fab": clause("fab", 1, "Autorización del fabricante", "<p>Plantilla de autorización del fabricante x.</p>")}},
        "form": {"nombre": "Formularios", "position": 6, "clausulas": {
            "f1": clause("f1", 0, "Formulario de oferta", "<p>Fecha: ____ En nombre y representación de la firma</p>")}}},
        "datos": {"exp": {"valor": "<table><tr><td>Años</td><td>3 años de experiencia en redes LAN</td></tr></table>"},
                  "fab": {"no_aplica": True}}}
    kind, secs = parse(json.dumps(doc).encode(), "application/json", "")
    assert kind == "pliego_json"
    assert [s.anchor for s in secs] == ["exp", "f1"]
    exp, form = secs
    assert "Años | 3 años de experiencia en redes LAN" in exp.text and exp.extract
    assert not form.extract  # forms are templates, not requirements


@pytest.mark.parametrize("url", ["http://www.contrataciones.gov.py/doc", "https://evil.example.com/doc",
                                 "https://169.254.169.254/latest/meta-data", "file:///etc/passwd"])
def test_downloads_only_from_publisher_over_https(url):
    with pytest.raises(DocumentError):
        _check_url(url)


def test_unsupported_formats_are_errors_not_crashes():
    with pytest.raises(DocumentError):
        parse(b"PK\x03\x04zipdata", "application/zip", "")

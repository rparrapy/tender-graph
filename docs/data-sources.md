# Data sources and attribution

## Paraguay public procurement (OCDS)

- **Publisher:** Dirección Nacional de Contrataciones Públicas (DNCP), Paraguay.
- **Distribution:** Open Contracting Partnership, OCP Data Registry, publication 63:
  <https://data.open-contracting.org/en/publication/63>. Yearly bulk files,
  `https://data.open-contracting.org/en/publication/63/download?name=<year>.jsonl.gz`, in the Open Contracting
  Data Standard (OCDS) as compiled releases.
- **License:** Creative Commons Attribution 4.0 International (CC BY 4.0),
  <https://creativecommons.org/licenses/by/4.0/>.
- **Attribution:** Contains public procurement data from the Dirección Nacional de Contrataciones Públicas (DNCP) of
  Paraguay, published under CC BY 4.0 through the Open Contracting Partnership's Data Registry. TenderGraph has
  filtered, normalized and enriched this data (see below); the DNCP does not endorse this project.

Each record in the graph keeps `source_record_id` and, where the data has one, a `source_url` to the DNCP portal page
(`https://www.contrataciones.gov.py/licitaciones/convocatoria/<id>.html`), so any fact can be checked at its source.

### What the demo database contains

The prebuilt `data/demo/tendergraph.rl` comes from the `historical_ingestion` flow run on 2026-12-04 over the 2024,
2025 and 2026 bulk files, filtered to processes with IT equipment and services items (UNSPSC 43, 8111, 8116).
Its data quality report, stored on the `IngestionRun` node and shown on the Data status page:

| Measure | Value |
|---|---|
| Procurement processes imported | 3,003 (0 rejected) |
| Organizations | 2,084 (212 without a resolvable RUC) |
| Bids / awards / documents | 6,835 / 6,422 / 37,757 |
| Processes with known bidders | 89.3% |
| Bids with an offered price | 5.0% |
| Finalized processes with a winner | 97.8% |
| Dates covered | 2010-04-12 to 2026-08-14 |

Only 5% of bids carry a price in the published data, so price statistics rest on few observations; the application
says so wherever it shows them.

### Changes TenderGraph makes to the source data

- **Organization identity:** parties are merged by Paraguayan RUC (`PY-RUC`); parties without one stay separate
  (`org:UNRESOLVED-…`) rather than being guessed from names.
- **Bid outcomes** (awarded, partially awarded, unsuccessful, pending, unknown) are calculated from bids, awards and
  process status; OCDS does not publish them. The rules are in [ontology.md](ontology.md#bid-outcomes).
- **Embeddings** of tender text are computed locally with
  `sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2` (Apache 2.0), 384 dimensions.

## Tender documents (pliegos)

Pliegos de bases y condiciones are downloaded from the DNCP portal (`www.contrataciones.gov.py`) through the
document URLs in the OCDS data. They are public documents of the Paraguayan government. The demo database holds
2,646 sections and 1,968 requirements from the pliegos of 30 open tenders.

Requirements are extracted by a language model (xAI Grok in the demo). Each requirement keeps the verbatim passage
it came from, which is checked against the document text; requirements whose quote is not found are dropped. The
interface labels them as extracted and links to the source document. They are aids for reading the pliego, not a
legal interpretation of it.

## Exchange rates

USD amounts (46 tenders, awards and contracts in the demo database) are converted to guaraníes for display and graph
sizing with the Banco Central del Paraguay's daily reference rate (*Cotización Referencial de Monedas*,
<https://www.bcp.gov.py/webapps/web/cotizacion/monedas-historica>), at the record's own date: publication date for
tenders, award date for awards, signing date for contracts and the tender's date for bids. A day without a published
rate uses the latest earlier one. The rates are stored in `backend/src/tendergraph/data/usd_pyg_bcp.csv`; refresh
them with `uv run python scripts/fetch_usd_pyg.py`. The original amount and currency are always kept and shown.

## Demo company

"Redes Andinas S.A." is a fictional company created for the demonstration. Its profile, capabilities,
certifications and brand authorizations are invented; every procurement record it is compared against is real.

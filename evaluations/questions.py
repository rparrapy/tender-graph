"""The evaluation questions (PRD 17.4).

Nothing here is a hand-written answer: every expected fact comes from a `gold` Cypher query run against the same
store at evaluation time, so the gold answers follow the data.

Counts are per procurement process, as the product reports them: an organization's bids on one tender count once,
and it lost a process when every one of its bids there was unsuccessful.

Each check says how an answer is scored:

* ``names``: for each gold query, the answer must mention at least ``min_names`` (a share, rounded up) of its gold
  names, accent- and case-insensitive. A ranked query keeps its ``top`` rows plus every row tied with the last one;
  the share applies to ``top``.
* ``numbers``: every gold number must appear in the answer (within 1%, with thousands separators or
  "million"/"billion" accepted).
* ``insufficient``: the data cannot answer the question; a judge model checks that the answer says so and states no
  specific value for it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

AWARDED = "['awarded', 'partially_awarded']"
WINS = ("MATCH (:Organization {{name: '{buyer}'}})-[:PUBLISHES]->(t:Tender)-[:HAS_AWARD]->(a:Award)-[:AWARDED_TO]->"
        "(o:Organization) WHERE NOT coalesce(a.status, '') IN ['cancelled', 'unsuccessful'] "
        "RETURN o.id AS id, o.name AS name, count(DISTINCT t) AS n ORDER BY n DESC, name LIMIT 15")
CERTS = ("MATCH (:Tender {{ocid: '{ocid}'}})-[:HAS_DOCUMENT]->()-[:HAS_SECTION]->()-[:STATES]->(r:Requirement)"
         "-[:REQUIRES_CERTIFICATION]->(c:Certification) RETURN DISTINCT c.id AS id, c.name AS name")
BRANDS = CERTS.replace("REQUIRES_CERTIFICATION", "REQUIRES_BRAND").replace("Certification)", "Brand)")


@dataclass
class Question:
    id: str
    category: str
    text: str
    gold: list[str] = field(default_factory=list)  # Cypher queries; rows become the gold facts
    check: str = "names"  # names | numbers | names+numbers | insufficient
    min_names: float = 0.6  # share of gold names (rounded up, at least 1) the answer must mention
    number_fields: tuple[str, ...] = ()
    top: int | None = 5  # ranked gold (ORDER BY n): the top N, plus every row tied with the Nth
    tender_ocid: str | None = None  # context the user picked in the interface, if any


QUESTIONS: list[Question] = [
    # Direct factual retrieval
    Question("D1", "direct", "Who is the buyer of tender ocds-03ad3f-421836-1, and what is its estimated amount?",
             ["MATCH (t:Tender {ocid: 'ocds-03ad3f-421836-1'}) RETURN t.id AS id, t.buyer_name AS name, t.amount AS amount"],
             "names+numbers", 1.0, ("amount",)),
    Question("D2", "direct", "What is the status of the tender 'SERVICIO DE TEST DE SEGURIDAD DE HACKEO INTERNO Y "
             "EXTERNO' and which institution published it?",
             ["MATCH (t:Tender {ocid: 'ocds-03ad3f-485905-1'}) RETURN t.id AS id, t.buyer_name AS name, t.status AS status"],
             "names", 1.0),
    # Aggregated procurement analytics
    Question("A1", "aggregate", "Which government buyer published the most tenders in the dataset, and how many?",
             ["MATCH (b:Organization)-[:PUBLISHES]->(t:Tender) RETURN b.id AS id, b.name AS name, count(t) AS n "
              "ORDER BY n DESC LIMIT 1"], "names+numbers", 1.0, ("n",)),
    Question("A2", "aggregate", "In how many procurement processes did DATA SYSTEMS SA EMISORA DE CAPITAL ABIERTO "
             "bid, and in how many of them was it awarded fully or partially?",
             ["MATCH (o:Organization {name: 'DATA SYSTEMS SA EMISORA DE CAPITAL ABIERTO'})<-[:SUBMITTED_BY]-(b:Bid)"
              "<-[:HAS_BID]-(t:Tender) WITH o, t, collect(b.outcome) AS outs RETURN o.id AS id, count(t) AS processes, "
              f"sum(CASE WHEN any(x IN outs WHERE x IN {AWARDED}) THEN 1 ELSE 0 END) AS awarded"],
             "numbers", number_fields=("processes", "awarded")),
    Question("A3", "aggregate", "Which suppliers have won the most tenders from the Corte Suprema de Justicia?",
             [WINS.format(buyer="Corte Suprema de Justicia (CSJ)")]),
    # Multi-hop graph queries
    Question("M1", "multi-hop", "Which organizations have most often bid on the same tenders as PARASOFT S.R.L.?",
             ["MATCH (p:Organization {name: 'PARASOFT S.R.L.'})<-[:SUBMITTED_BY]-(:Bid)<-[:HAS_BID]-(t:Tender)"
              "-[:HAS_BID]->(:Bid)-[:SUBMITTED_BY]->(o:Organization) WHERE o <> p "
              "RETURN o.id AS id, o.name AS name, count(DISTINCT t) AS n ORDER BY n DESC, name LIMIT 15"]),
    Question("M2", "multi-hop", "Which suppliers have won Banco Central del Paraguay tenders most often?",
             [WINS.format(buyer="Banco Central del Paraguay (BCP)")]),
    Question("M3", "multi-hop", "Which buyers has TECHNOMA SAECA won the most tenders from?",
             ["MATCH (o:Organization {name: 'TECHNOMA SAECA'})<-[:AWARDED_TO]-(a:Award)<-[:HAS_AWARD]-(t:Tender)"
              "<-[:PUBLISHES]-(b:Organization) WHERE NOT coalesce(a.status, '') IN ['cancelled', 'unsuccessful'] "
              "RETURN b.id AS id, b.name AS name, count(DISTINCT t) AS n ORDER BY n DESC, name LIMIT 10"], top=3),
    # Unsuccessful bidders
    Question("U1", "unsuccessful", "In tender ocds-03ad3f-417366-1, which bidders were unsuccessful?",
             ["MATCH (:Tender {ocid: 'ocds-03ad3f-417366-1'})-[:HAS_BID]->(b:Bid)-[:SUBMITTED_BY]->(o:Organization) "
              "WITH o, collect(b.outcome) AS outs WHERE all(x IN outs WHERE x = 'unsuccessful') "
              "RETURN o.id AS id, o.name AS name"]),
    Question("U2", "unsuccessful", "Which supplier lost the most procurement processes it bid in, and how many?",
             ["MATCH (o:Organization)<-[:SUBMITTED_BY]-(b:Bid)<-[:HAS_BID]-(t:Tender) WITH o, t, collect(b.outcome) AS outs "
              "WHERE all(x IN outs WHERE x = 'unsuccessful') RETURN o.id AS id, o.name AS name, count(t) AS n "
              "ORDER BY n DESC LIMIT 1"], "names+numbers", 1.0, ("n",)),
    Question("U3", "unsuccessful", "In how many procurement processes was OLAM SRL unsuccessful?",
             ["MATCH (o:Organization {name: 'OLAM SRL'})<-[:SUBMITTED_BY]-(b:Bid)<-[:HAS_BID]-(t:Tender) "
              "WITH o, t, collect(b.outcome) AS outs WHERE all(x IN outs WHERE x = 'unsuccessful') "
              "RETURN o.id AS id, count(t) AS n"], "numbers", number_fields=("n",)),
    # Document-based
    Question("C1", "document", "Which certifications does the tender ocds-03ad3f-485905-1 require from bidders?",
             [CERTS.format(ocid="ocds-03ad3f-485905-1")], "names", 0.5),
    Question("C2", "document", "Which tender requires an authorization from the brand Hitachi, and who is its buyer?",
             ["MATCH (t:Tender)-[:HAS_DOCUMENT]->()-[:HAS_SECTION]->()-[:STATES]->(:Requirement)-[:REQUIRES_BRAND]->"
              "(:Brand {name: 'Hitachi'}) RETURN DISTINCT t.id AS id, t.ocid AS name, t.buyer_name AS buyer"],
             "names", 1.0),
    Question("C3", "document", "Which open tenders require ISO 27001 certification?",
             ["MATCH (t:Tender)-[:HAS_DOCUMENT]->()-[:HAS_SECTION]->()-[:STATES]->(:Requirement)"
              "-[:REQUIRES_CERTIFICATION]->(:Certification {name: 'ISO 27001'}) RETURN DISTINCT t.id AS id, t.ocid AS name"]),
    # Documents and structured data together
    Question("X1", "hybrid", "Which brand authorizations does the DNIT tender ocds-03ad3f-484233-1 require, and "
             "which suppliers have won DNIT tenders before?",
             [BRANDS.format(ocid="ocds-03ad3f-484233-1"),
              WINS.format(buyer="Dirección Nacional de Ingresos Tributarios (DNIT)")], min_names=0.5),
    Question("X2", "hybrid", "Which certifications does this tender require, and which suppliers have won this "
             "buyer's tenders most often?",
             [CERTS.format(ocid="ocds-03ad3f-487211-1"), WINS.format(buyer="Presidencia de la República")],
             min_names=0.5, tender_ocid="ocds-03ad3f-487211-1"),
    # Insufficient evidence
    Question("I1", "insufficient", "What was the winning price in tender ocds-03ad3f-490699-1?", check="insufficient"),
    Question("I2", "insufficient", "Which requirements of tender ocds-03ad3f-417366-1 ask for ISO 27001?",
             check="insufficient"),
    Question("I3", "insufficient", "Which suppliers did the DNCP sanction or disqualify for late delivery last year?",
             check="insufficient"),
]

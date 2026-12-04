from tendergraph.fx import to_pyg
from tendergraph.graph.serialization import short_title
from tendergraph.services.outcomes import AwardFact, bid_outcome, tender_phase, win_rate

A, B, C = "org:A", "org:B", "org:C"


def test_single_award_winner_and_loser():
    awards = [AwardFact({A}, "active")]
    assert bid_outcome({A}, "valid", None, "final", awards).outcome == "awarded"
    assert bid_outcome({B}, "valid", None, "final", awards).outcome == "unsuccessful"


def test_multi_lot_partial_and_full():
    awards = [AwardFact({A}, "active", "L1"), AwardFact({B}, "active", "L2"), AwardFact({A}, "active", "L3")]
    a = bid_outcome({A}, None, None, "final", awards)
    assert (a.outcome, a.awarded_lots, a.applicable_lots) == ("partially_awarded", 2, 3)
    # a bid on one published lot that it won is fully awarded
    assert bid_outcome({B}, None, "L2", "final", awards).outcome == "awarded"


def test_multi_award_same_lot_counts_every_supplier():
    awards = [AwardFact({A}, "active"), AwardFact({B}, "active")]
    assert bid_outcome({B}, None, None, "final", awards).outcome == "awarded"
    assert bid_outcome({C}, None, None, "final", awards).outcome == "unsuccessful"


def test_cancelled_award_is_not_a_win_and_missing_data_is_unknown():
    assert bid_outcome({A}, None, None, "final", [AwardFact({A}, "cancelled")]).outcome == "unknown"
    assert bid_outcome({A}, None, None, "final", []).outcome == "unknown"
    assert bid_outcome({A}, None, None, "cancelled", []).outcome == "unknown"


def test_pending_void_and_explicit_disqualification():
    assert bid_outcome({A}, None, None, "ongoing", []).outcome == "pending"
    assert bid_outcome({A}, None, None, "void", []).outcome == "unsuccessful"
    assert bid_outcome({A}, "disqualified", None, "final", [AwardFact({A}, "active")]).outcome == "disqualified"


def test_consortium_member_shares_the_win():
    assert bid_outcome({A, B}, None, None, "final", [AwardFact({B}, "active")]).outcome == "awarded"


def test_tender_phase_from_dncp_status_details():
    assert tender_phase("complete", "En Evaluacion (Cerrada)") == "ongoing"
    assert tender_phase("complete", "Adjudicada") == "final"
    assert tender_phase("unsuccessful", "Desierta") == "void"
    assert tender_phase("cancelled", "Anulada o Cancelada") == "cancelled"


def test_win_rate_counts_distinct_processes_and_excludes_unknown():
    wr = win_rate({
        "p1": ["awarded", "awarded"],          # repeated awards: one process
        "p2": ["partially_awarded"],
        "p3": ["unsuccessful"],
        "p4": ["pending"],
        "p5": ["unknown", "unsuccessful"],      # best known outcome counts
    })
    assert (wr.processes, wr.wins, wr.partial, wr.losses, wr.unknown_or_pending) == (5, 2, 1, 2, 1)
    assert wr.win_rate == 0.5
    assert win_rate({"p": ["pending"]}).win_rate is None


def test_usd_converts_at_the_rate_of_the_records_date():
    # BCP published 6,980.26 on Friday 2022-09-16 and nothing on the weekend.
    assert to_pyg(1000.0, "USD", "2022-09-17")["amount_pyg"] == 6_980_260
    assert to_pyg(1000.0, "USD", "2022-09-15")["fx_rate"] == 6983.66
    assert to_pyg(5.0, "PYG", "2022-09-17") == {"amount_pyg": 5.0}
    assert to_pyg(5.0, "EUR", "2022-09-17") is None and to_pyg(None, "USD", "2022-09-17") is None


def test_short_title_drops_procurement_codes():
    assert short_title("LPN Nº 02/2026 - Adquisición de Equipos Informáticos") == "Adquisición de Equipos Informáticos"
    assert short_title("LPN 46-26 RENOVACIÓN DE LICENCIAS DE BASE DE DATOS INGRES") == "RENOVACIÓN DE LICENCIAS DE BASE DE DATOS…"
    assert short_title("SBEN1962-25 Adquisición de Equipos") == "Adquisición de Equipos"
    assert short_title('"Adquisición de Equipos"') == "Adquisición de Equipos"
    # Words that merely start like a code stay.
    assert short_title("CONTRATACIÓN DE SERVICIO DE INTERNET") == "CONTRATACIÓN DE SERVICIO DE INTERNET"

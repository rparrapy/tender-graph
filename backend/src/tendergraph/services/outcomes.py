"""Bidder outcomes and win rates (PRD FR-04). Pure functions, so ingestion and services share one definition.

Rules:
- An award counts as won unless its status is cancelled, unsuccessful or pending.
- Applicable lots: the bid's own lot when published; otherwise every lot that received a winning award (DNCP
  rarely publishes which lots a bidder offered on).
- Won every applicable lot -> awarded; some -> partially_awarded.
- Not won: ongoing process -> pending; void process (desierta) or finalized with a winner -> unsuccessful;
  anything else (cancelled, finalized without published awards) -> unknown. Missing data is never a loss.
- disqualified / withdrawn only when the bid status says so explicitly.
"""

from __future__ import annotations

from dataclasses import dataclass, field

WIN = ("awarded", "partially_awarded")
LOSS = ("unsuccessful", "disqualified")
KNOWN = WIN + LOSS
_RANK = {"awarded": 6, "partially_awarded": 5, "disqualified": 4, "unsuccessful": 3, "withdrawn": 2, "pending": 1,
         "unknown": 0}
NOT_WON_AWARD = {"cancelled", "unsuccessful", "pending"}


@dataclass
class AwardFact:
    supplier_ids: set[str]
    status: str | None
    lot: str | None = None

    @property
    def wins(self) -> bool:
        return (self.status or "") not in NOT_WON_AWARD


@dataclass
class Outcome:
    outcome: str
    reason: str
    awarded_lots: int = 0
    applicable_lots: int = 0


def tender_phase(status: str | None, status_details: str | None) -> str:
    """'ongoing', 'void', 'cancelled' or 'final'."""
    d = (status_details or "").lower()
    if status in ("active", "planning", "planned") or "evaluacion" in d or "evaluación" in d:
        return "ongoing"
    if status == "unsuccessful" or "desierta" in d:
        return "void"
    if status in ("cancelled", "withdrawn") or "cancelad" in d or "suspendida" in d:
        return "cancelled"
    if status == "complete":
        return "final"
    return "unknown"


def bid_outcome(org_ids: set[str], bid_status: str | None, bid_lot: str | None, phase: str,
                awards: list[AwardFact]) -> Outcome:
    s = (bid_status or "").lower()
    if s == "disqualified":
        return Outcome("disqualified", "Bid status published as disqualified")
    if s == "withdrawn":
        return Outcome("withdrawn", "Bid status published as withdrawn")
    winning = [a for a in awards if a.wins]
    won = [a for a in winning if a.supplier_ids & org_ids]
    if bid_lot:
        applicable = {bid_lot}
    else:
        applicable = {a.lot for a in winning if a.lot} or ({None} if winning else set())
    won_lots = {a.lot for a in won if a.lot} or ({None} if won else set())
    if bid_lot:
        won_lots &= applicable
    if won_lots:
        if won_lots >= applicable:
            return Outcome("awarded", f"Active award for all {len(applicable)} applicable lot(s)",
                           len(won_lots), len(applicable))
        return Outcome("partially_awarded", f"Active award for {len(won_lots)} of {len(applicable)} lots",
                       len(won_lots), len(applicable))
    if phase == "ongoing":
        return Outcome("pending", "Process still open or under evaluation")
    if phase == "void":
        return Outcome("unsuccessful", "Process declared void (desierta); no bidder was awarded")
    if phase == "final" and winning:
        return Outcome("unsuccessful", "Finalized process awarded to other supplier(s)",
                       0, len(applicable))
    if phase == "cancelled":
        return Outcome("unknown", "Process cancelled; no outcome on merit")
    return Outcome("unknown", "Finalized without published awards; outcome not determinable")


def best(outcomes: list[str]) -> str:
    return max(outcomes, key=lambda o: _RANK.get(o, 0)) if outcomes else "unknown"


@dataclass
class WinRate:
    processes: int
    wins: int
    partial: int
    losses: int
    unknown_or_pending: int
    win_rate: float | None
    by_process: dict[str, str] = field(default_factory=dict)


def win_rate(process_outcomes: dict[str, list[str]]) -> WinRate:
    """Distinct processes; a process counts once with its best outcome; pending/unknown are excluded."""
    per = {ocid: best(os) for ocid, os in process_outcomes.items()}
    wins = sum(o in WIN for o in per.values())
    partial = sum(o == "partially_awarded" for o in per.values())
    losses = sum(o in LOSS for o in per.values())
    basis = wins + losses
    return WinRate(len(per), wins, partial, losses, len(per) - basis,
                   round(wins / basis, 4) if basis else None, per)

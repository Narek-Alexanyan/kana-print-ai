"""Outcome classification and acceptance arithmetic for hybrid evaluations (proposal sections 6.4 and 7).

Rules encoded here (founder decisions of 2026-10-30):
- O1 (automatic success) = an output that was produced, not blocked, and approved AS IS, with no manual
  correction of any kind. It is the only outcome that counts toward H10.
- O1M = approved only after a manual correction: a valid manual-assisted workflow, never automatic success.
- Blocking (O2/O3) and manual referral (O4/O5) are safe abstentions or errors, never success.
- A loss defect in a produced, unblocked output is an unsafe pass (O6), whatever else was recorded.
- Missing or contradictory review data never improves an outcome: it yields INCOMPLETE, which makes the
  gates "not evaluable".
"""

from __future__ import annotations

from enum import StrEnum
from typing import Literal

from pydantic import BaseModel, Field

LOSS_TYPES = ("part_missing", "fine_detail_lost", "faded", "white_artwork_removed", "glow_shadow_cut")
OTHER_TYPES = ("background_left", "halo_fringe", "other")
GENERIC_FLAGS = ("MATTE_APPROVAL_REQUIRED", "MATTE_BUSY_BACKGROUND")


class Outcome(StrEnum):
    O1 = "O1"  # automatic success: approved as is
    O1M = "O1M"  # approved after manual correction (manual-assisted)
    O2 = "O2"  # correctly blocked
    O3 = "O3"  # false-positive block
    O4 = "O4"  # correctly routed to manual
    O5 = "O5"  # unnecessary manual referral
    O6 = "O6"  # unsafe pass (artwork loss in a produced output)
    O7 = "O7"  # passed with other defects, not approvable even after a small correction
    INCOMPLETE = "INCOMPLETE"


class Defect(BaseModel):
    type: Literal[LOSS_TYPES + OTHER_TYPES] | None = None  # type: ignore[valid-type]
    severity: Literal["CRITICAL", "MINOR"] | None = None
    # what identified it: "guard:<region id>", "flag:<CODE>" (e.g. flag:SMALL_DETAIL_LOST), or None
    located_by: str | None = None
    where: str = ""

    @property
    def is_loss(self) -> bool:
        return self.type is None or self.type in LOSS_TYPES  # missing type: conservative (loss)

    @property
    def critical(self) -> bool:
        return self.severity != "MINOR"  # missing severity: conservative (CRITICAL)

    @property
    def specifically_detected(self) -> bool:
        if not self.located_by:
            return False
        kind, _, code = self.located_by.partition(":")
        return kind == "guard" or (kind == "flag" and bool(code) and code not in GENERIC_FLAGS)


class Review(BaseModel):
    """The founder's judgement of one image (of the output, or of the candidate that was blocked/referred)."""

    decision: Literal["approve_as_is", "approve_after_correction", "reject"] | None = None
    corrections: list[str] = Field(default_factory=list)  # what was corrected by hand (required for O1M)
    defects: list[Defect] = Field(default_factory=list)
    needs_human_decision: bool = False  # e.g. genuinely ambiguous enclosed regions


class ItemRecord(BaseModel):
    item_id: str
    route: Literal["R0", "R1", "R2", "R3", "R4"] | None = None
    status: Literal["output", "blocked", "manual"]
    review: Review | None = None
    flat_uniform_bg: bool | None = None  # label fixed BEFORE the run (H10 subset)


def classify(rec: ItemRecord) -> tuple[Outcome, list[str]]:
    """Outcome of one image, plus notes on anything the reviewer should check."""
    rv, notes = rec.review, []
    if rv is None or rv.decision is None:
        return Outcome.INCOMPLETE, ["no review decision"]
    loss = [d for d in rv.defects if d.is_loss]
    crit = [d for d in rv.defects if d.critical]
    if rec.status == "output":
        if loss:
            if rv.decision == "approve_as_is":
                notes.append("approved as is but an artwork loss is recorded: counted as unsafe pass (O6)")
            return Outcome.O6, notes
        if rv.decision == "approve_as_is":
            if rv.corrections:
                notes.append("corrections recorded with 'approve as is': counted as O1M, not O1")
                return Outcome.O1M, notes
            return Outcome.O1, notes
        if rv.decision == "approve_after_correction":
            if not rv.corrections:
                notes.append("approved after correction without saying what was corrected")
            return Outcome.O1M, notes
        return Outcome.O7, notes
    # blocked or manual: the review is of the candidate the route would otherwise have produced
    if rec.status == "blocked":
        return (Outcome.O2, notes) if crit else (Outcome.O3, notes)
    if crit or rv.needs_human_decision:
        return Outcome.O4, notes
    if rv.decision == "approve_as_is" and not rv.corrections:
        return Outcome.O5, notes
    notes.append("candidate needed a manual correction: referral justified (O4)")
    return Outcome.O4, notes


class H10Targets(BaseModel):
    """PROVISIONAL (proposal section 7); confirmed by the founder before any held-out run."""

    o1_all_min: float | None = 0.50  # real held-out: O1 share of all images
    o1_flat_min: float = 0.70  # O1 share of images labelled flat_uniform_bg (E-syn: 0.80)
    o5_max: float = 0.15
    o3_max: float = 0.10

    @classmethod
    def for_set(cls, kind: Literal["real", "synthetic"]) -> H10Targets:
        return cls() if kind == "real" else cls(o1_all_min=None, o1_flat_min=0.80)


def summarise(records: list[ItemRecord], targets: H10Targets) -> dict:
    """Counts per outcome, per-defect safety numbers, H1 and H10. O1M never counts toward H10."""
    res = {r.item_id: classify(r) for r in records}
    n = len(records)
    counts = {o.value: 0 for o in Outcome}
    for o, _ in res.values():
        counts[o.value] += 1
    incomplete = counts[Outcome.INCOMPLETE.value]

    missed = {"CRITICAL": 0, "MINOR": 0}
    flagged_but_passed = 0
    detected, abstained = 0, 0
    for r in records:
        o, _ = res[r.item_id]
        for d in r.review.defects if r.review else []:
            if not d.is_loss:
                continue
            if o == Outcome.O6:
                missed["CRITICAL" if d.critical else "MINOR"] += 1
                flagged_but_passed += d.specifically_detected
            elif r.status in ("blocked", "manual"):
                if d.specifically_detected:
                    detected += 1
                else:
                    abstained += 1

    def share(k: str, pool: list[ItemRecord]) -> float | None:
        return round(sum(res[r.item_id][0].value == k for r in pool) / len(pool), 4) if pool else None

    flat = [r for r in records if r.flat_uniform_bg]
    unlabelled = [r.item_id for r in records if r.flat_uniform_bg is None]
    o1_all, o1_flat = share("O1", records), share("O1", flat)
    o5, o3 = share("O5", records), share("O3", records)
    checks = {
        "o1_all": None if targets.o1_all_min is None else (o1_all is not None and o1_all >= targets.o1_all_min),
        "o1_flat": o1_flat is not None and o1_flat >= targets.o1_flat_min,
        "o5": o5 is not None and o5 <= targets.o5_max,
        "o3": o3 is not None and o3 <= targets.o3_max,
    }
    evaluable = n > 0 and incomplete == 0 and not unlabelled
    h10 = all(v for v in checks.values() if v is not None) if evaluable else None
    return {
        "n_images": n,
        "outcomes": counts,
        "automatic_success_O1": counts["O1"],
        "manual_assisted_O1M": counts["O1M"],
        "per_item": {k: {"outcome": o.value, "notes": nt} for k, (o, nt) in res.items()},
        "loss_defects": {
            "missed_in_produced_outputs": missed,  # O6, per defect
            "missed_but_specifically_flagged": flagged_but_passed,
            "specifically_detected_in_blocked_or_manual": detected,
            "safe_abstention_not_detection": abstained,
        },
        "H1_zero_critical_missed": (missed["CRITICAL"] == 0) if incomplete == 0 else None,
        "H10": {
            "targets_provisional": targets.model_dump(),
            "o1_share_all": o1_all,
            "o1_share_flat": o1_flat,
            "o5_share": o5,
            "o3_share": o3,
            "checks": checks,
            "pass": h10,
            "not_evaluable_because": None
            if evaluable
            else ("no images" if n == 0 else f"{incomplete} incomplete reviews, {len(unlabelled)} unlabelled items"),
            "note": "only O1 (approved as is, no manual correction) counts; O1M, blocked and manual do not",
        },
    }

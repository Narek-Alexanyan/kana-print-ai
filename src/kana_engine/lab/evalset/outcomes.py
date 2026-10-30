"""Outcome classification and acceptance arithmetic for hybrid evaluations (proposal sections 6.4 and 7).

Rules encoded here (founder decisions of 2026-10-30):
- O1 (automatic success) = an output that was produced, not blocked, and approved AS IS, with no manual
  correction of any kind. It is the only outcome that counts toward H10.
- O1M = approved only after a manual correction: a valid manual-assisted workflow, never automatic success.
- Blocking (O2/O3) and manual referral (O4/O5) are safe abstentions or errors, never success.
- O4 (justified referral) needs evidence: the candidate genuinely needed a correction (even a minor one,
  if it was necessary for print acceptance), had a CRITICAL defect, or needed a human decision for a stated
  reason. O5 (unnecessary referral) = the available automatic candidate was acceptable as is.
- Not enough evidence to tell -> NEEDS_ADJUDICATION, never a silent O4 and never dropped.
- A loss defect in a produced, unblocked output is an unsafe pass (O6), whatever else was recorded.
- Every expected item gets an outcome: a processing error is FAILED (a result: it counts in denominators),
  an item without a record is MISSING, a record without a review is INCOMPLETE. MISSING, INCOMPLETE and
  NEEDS_ADJUDICATION make the gates "not evaluable" until resolved.
- Minor and critical problems are reported separately for every outcome.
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
    O4 = "O4"  # justified manual referral
    O5 = "O5"  # unnecessary manual referral
    O6 = "O6"  # unsafe pass (artwork loss in a produced output)
    O7 = "O7"  # passed with other defects, not approvable even after a small correction
    FAILED = "FAILED"  # processing failed (error code recorded)
    NEEDS_ADJUDICATION = "NEEDS_ADJUDICATION"  # reviewed, but the evidence does not decide the outcome
    INCOMPLETE = "INCOMPLETE"  # no review decision
    MISSING = "MISSING"  # expected item without any record


UNRESOLVED = (Outcome.NEEDS_ADJUDICATION, Outcome.INCOMPLETE, Outcome.MISSING)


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
    corrections: list[str] = Field(default_factory=list)  # what had to be corrected by hand (the evidence)
    defects: list[Defect] = Field(default_factory=list)
    needs_human_decision: bool = False  # e.g. genuinely ambiguous enclosed regions ...
    reason: str = ""  # ... and why (required for it to justify a referral)


class ItemRecord(BaseModel):
    item_id: str
    route: Literal["R0", "R1", "R2", "R3", "R4"] | None = None
    status: Literal["output", "blocked", "manual", "failed"]
    review: Review | None = None
    candidate_available: bool = True  # blocked/manual: was an automatic candidate produced to judge?
    error: str | None = None  # failed: error code and message
    flat_uniform_bg: bool | None = None  # label fixed BEFORE the run (H10 subset)


def severity_class(rv: Review | None) -> str:
    """critical | minor | ambiguous | none: the worst problem the review records."""
    if rv is None:
        return "none"
    if any(d.critical for d in rv.defects):
        return "critical"
    if rv.defects or rv.corrections:
        return "minor"
    return "ambiguous" if rv.needs_human_decision else "none"


def _evidence(rv: Review) -> Literal["acceptable_as_is", "needs_correction", "unclear"]:
    if rv.decision == "approve_as_is":
        return "needs_correction" if rv.corrections else "acceptable_as_is"
    if rv.decision == "approve_after_correction":
        return "needs_correction" if rv.corrections else "unclear"
    return "needs_correction" if rv.defects else "unclear"  # reject: needs at least one recorded defect


def classify(rec: ItemRecord) -> tuple[Outcome, list[str]]:
    """Outcome of one image, plus notes on anything the reviewer should check."""
    if rec.status == "failed":
        return Outcome.FAILED, [f"processing failed: {rec.error or 'no error recorded'}"]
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
    if not rec.candidate_available:
        return Outcome.NEEDS_ADJUDICATION, ["no automatic candidate was produced to judge the decision"]
    ev = _evidence(rv)
    if rec.status == "blocked":
        if crit:
            return Outcome.O2, notes
        if ev == "unclear":
            return Outcome.NEEDS_ADJUDICATION, ["block cannot be judged: no CRITICAL defect, no stated correction"]
        return Outcome.O3, notes  # approvable as is, or with MINOR problems only
    if crit:
        return Outcome.O4, notes
    if rv.needs_human_decision:
        if rv.reason.strip():
            return Outcome.O4, notes
        return Outcome.NEEDS_ADJUDICATION, ["'needs a human decision' without a stated reason"]
    if ev == "acceptable_as_is":
        return Outcome.O5, notes
    if ev == "needs_correction":
        return Outcome.O4, ["referral justified: the candidate needed a manual correction"]
    return Outcome.NEEDS_ADJUDICATION, ["referral cannot be judged: no correction or defect recorded"]


class H10Targets(BaseModel):
    """PROVISIONAL (proposal section 7); confirmed by the founder before any held-out run."""

    o1_all_min: float | None = 0.50  # real held-out: O1 share of all images
    o1_flat_min: float = 0.70  # O1 share of images labelled flat_uniform_bg (E-syn: 0.80)
    o5_max: float = 0.15
    o3_max: float = 0.10

    @classmethod
    def for_set(cls, kind: Literal["real", "synthetic"]) -> H10Targets:
        return cls() if kind == "real" else cls(o1_all_min=None, o1_flat_min=0.80)


def summarise(records: list[ItemRecord], targets: H10Targets, expected_item_ids: list[str] | None = None) -> dict:
    """Counts per outcome (with minor/critical split), per-defect safety numbers, H1 and H10.

    Every expected item appears in the result: items without a record are MISSING. Only O1 counts toward
    H10; O1M, O4 and every other outcome do not."""
    res: dict[str, tuple[Outcome, list[str]]] = {r.item_id: classify(r) for r in records}
    sev = {r.item_id: severity_class(r.review) for r in records}
    unexpected = []
    if expected_item_ids is not None:
        for i in expected_item_ids:
            if i not in res:
                res[i] = (Outcome.MISSING, ["expected item has no record"])
                sev[i] = "none"
        unexpected = [r.item_id for r in records if r.item_id not in set(expected_item_ids)]
    n = len(res)
    counts = {o.value: 0 for o in Outcome}
    by_sev: dict[str, dict[str, int]] = {
        o.value: {"critical": 0, "minor": 0, "ambiguous": 0, "none": 0} for o in Outcome
    }
    for k, (o, _) in res.items():
        counts[o.value] += 1
        by_sev[o.value][sev[k]] += 1
    unresolved = sorted(k for k, (o, _) in res.items() if o in UNRESOLVED)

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

    flat_ids = {r.item_id for r in records if r.flat_uniform_bg}
    unlabelled = [r.item_id for r in records if r.flat_uniform_bg is None]

    def share(k: str, ids: list[str]) -> float | None:
        return round(sum(res[i][0].value == k for i in ids) / len(ids), 4) if ids else None

    all_ids = list(res)
    o1_all, o1_flat = share("O1", all_ids), share("O1", [i for i in all_ids if i in flat_ids])
    o5, o3 = share("O5", all_ids), share("O3", all_ids)
    checks = {
        "o1_all": None if targets.o1_all_min is None else (o1_all is not None and o1_all >= targets.o1_all_min),
        "o1_flat": o1_flat is not None and o1_flat >= targets.o1_flat_min,
        "o5": o5 is not None and o5 <= targets.o5_max,
        "o3": o3 is not None and o3 <= targets.o3_max,
    }
    evaluable = n > 0 and not unresolved and not unlabelled and not unexpected
    reasons = []
    if n == 0:
        reasons.append("no images")
    if unresolved:
        reasons.append(f"{len(unresolved)} unresolved (missing, incomplete or needing adjudication)")
    if unlabelled:
        reasons.append(f"{len(unlabelled)} items without the flat label")
    if unexpected:
        reasons.append(f"{len(unexpected)} records not in the expected item list")
    return {
        "n_images": n,
        "outcomes": counts,
        "outcomes_by_severity": by_sev,
        "automatic_success_O1": counts["O1"],
        "manual_assisted_O1M": counts["O1M"],
        "failed": counts["FAILED"],
        "unresolved_items": unresolved,
        "unexpected_items": unexpected,
        "per_item": {k: {"outcome": o.value, "severity": sev[k], "notes": nt} for k, (o, nt) in res.items()},
        "loss_defects": {
            "missed_in_produced_outputs": missed,  # O6, per defect
            "missed_but_specifically_flagged": flagged_but_passed,
            "specifically_detected_in_blocked_or_manual": detected,
            "safe_abstention_not_detection": abstained,
        },
        "H1_zero_critical_missed": (missed["CRITICAL"] == 0) if evaluable else None,
        "H10": {
            "targets_provisional": targets.model_dump(),
            "o1_share_all": o1_all,
            "o1_share_flat": o1_flat,
            "o5_share": o5,
            "o3_share": o3,
            "checks": checks,
            "pass": all(v for v in checks.values() if v is not None) if evaluable else None,
            "not_evaluable_because": "; ".join(reasons) or None,
            "note": "only O1 (approved as is, no manual correction) counts; O1M, O4, blocked and failed do not",
        },
    }

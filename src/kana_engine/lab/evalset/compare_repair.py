"""Score the J1 bad-PNG repair (T-413) against the exact ground truth of a bad-PNG set.

TARGETS were written down on 2026-11-01, before the repair was first run on any set. They are provisional
until the founder approves them, and they are not changed after held-out results are seen (CLAUDE.md rule 6).
Held-out sets are scored only through `open_set(..., "evaluation")`, which logs every use.
"""

from __future__ import annotations

import time
from pathlib import Path

import numpy as np

from kana_engine import repair
from kana_engine.lab.evalset import pngsets as P

OK_ERR = 32 / 255  # an alpha within this of the truth counts as correct
DETAIL_KINDS = {"letter_detail", "armenian_mark", "punctuation", "dot", "hairline"}
SOFT_KINDS = {"glow", "shadow", "feathered_edge"}

TARGETS = {
    "A1_protected_details_lost": "0 on every item (letter dots, Armenian marks, punctuation, tiny or fine elements)",
    "A2_elements_lost": "0 on every item, except background-like elements (colour within 24 of the old "
    "background), which are reported separately as a known limit",
    "A3_halo_fragments_fixed": ">= 95% of halo and of fragment pixels, items with a uniform old background",
    "A3_fringe_colour": "p95 colour error <= 16 levels on fringe pixels, uniform old background",
    "A4_partial_fixed": ">= 95% of partial-alpha pixels, hard-edged designs",
    "A5_checker": ">= 98% of checkerboard pixels fixed and alpha IoU >= 0.99",
    "A6_clean_controls": "clean hard-edged items: no change; soft-content items: no hardening and alpha MAE "
    "<= 1 level on glow, shadow and feathered elements",
    "A7_collateral": "<= 0.2% of artwork pixels newly wrong outside the defect masks",
    "A8_time": "<= 2 s per item (these sizes, one CPU)",
}


def _elements(meta: dict, labels: np.ndarray, ao: np.ndarray, ag: np.ndarray) -> dict:
    lost, lost_detail, lost_bg_like, softened = [], [], [], []
    soft_err = []
    for e in meta["elements"]:
        if not e["artwork"]:
            continue
        m = labels == e["id"]
        mass = float(ag[m].sum())
        if mass <= 0:
            continue
        kept = float(np.minimum(ao[m], ag[m]).sum()) / mass
        if e["kind"] in SOFT_KINDS:
            soft_err.append(float(np.abs(ao[m] - ag[m]).mean()) * 255)
        name = f"{e['id']}:{e['kind']}"
        if kept < 0.5:
            if e.get("bg_like"):
                lost_bg_like.append(name)
            else:
                lost.append(name)
                if e["kind"] in DETAIL_KINDS or e.get("tiny") or e.get("fine"):
                    lost_detail.append(name)
        elif kept < 0.9:
            softened.append(name)
    return {
        "elements_lost": lost,
        "details_lost": lost_detail,
        "bg_like_lost": lost_bg_like,
        "elements_softened": len(softened),
        "soft_mae_levels": round(max(soft_err), 3) if soft_err else None,
    }


def score_item(
    meta: dict, inp: np.ndarray, out: np.ndarray, gt: np.ndarray, defects: np.ndarray, labels: np.ndarray
) -> dict:
    ai = inp[..., 3].astype(np.float32) / 255
    ao = out[..., 3].astype(np.float32) / 255
    ag = gt[..., 3].astype(np.float32) / 255
    if "checker" in meta["defects"]:
        ai = np.ones_like(ai)
    err_o, err_i = np.abs(ao - ag), np.abs(ai - ag)
    row: dict = {}
    for name, bit in P.DEFECT_BITS.items():
        reg = (defects & bit) > 0
        if name == "fringe":
            reg &= ag > 0.5
        if reg.any():
            row[f"{name}_fixed"] = round(float((err_o[reg] <= OK_ERR).mean()), 4)
            row[f"{name}_ok_before"] = round(float((err_i[reg] <= OK_ERR).mean()), 4)
    fr = ((defects & P.FRINGE) > 0) & (ag > 0.5) & (ao > 0.5)
    if fr.any():
        ce = np.abs(out[..., :3].astype(np.int16) - gt[..., :3].astype(np.int16)).max(axis=2)
        row["fringe_colour_p95"] = float(np.percentile(ce[fr], 95))
    art = ag > 0.02
    clean_zone = defects == 0
    newly_wrong = clean_zone & (err_o > OK_ERR) & (err_i <= OK_ERR)
    row["collateral_share"] = round(float(newly_wrong.sum()) / max(int(art.sum()), 1), 5)
    o, g = ao >= 0.5, ag >= 0.5
    row["iou"] = round(float((o & g).sum()) / max(int((o | g).sum()), 1), 5)
    row["changed_px"] = int((np.abs(out.astype(np.int16) - inp.astype(np.int16)).max(axis=2) > 2).sum())
    row.update(_elements(meta, labels, ao, ag))
    return row


def run(
    set_id: str, root: Path = P.DEFAULT_ROOT, cfg: repair.RepairConfig = repair.DEFAULT, purpose: str = "tuning"
) -> dict:
    s = P.open_set(set_id, purpose, root)  # type: ignore[arg-type]
    rows = []
    for m in s.items:
        iid = m["item_id"]
        inp, gt = s.read(iid, "input"), s.read(iid, "gt")
        t = time.perf_counter()
        res = repair.repair(inp, cfg)
        sec = round(time.perf_counter() - t, 3)
        out = res.rgba if res.rgba is not None else inp
        row = {
            "item": iid,
            "recipe": m["recipe"],
            "defects": m["defects"],
            "status": res.status,
            "seconds": sec,
            "changes": len(res.changes),
            "decisions": [d["kind"] for d in res.decisions],
            "old_background": (res.metrics.get("old_background") or {}).get("rgb"),
            "true_background": m["background"].get("rgb"),
        }
        row.update(score_item(m, inp, out, gt, s.read(iid, "defects"), s.read(iid, "elements")))
        rows.append(row)
    return {
        "set_id": set_id,
        "repair_config": {"version": cfg.version, "sha256": cfg.sha256()},
        "prior_evaluations": s.prior_evaluations,
        "targets": TARGETS,
        "rows": rows,
        "checks": check(rows),
    }


def check(rows: list[dict]) -> dict:
    """Target by target: pass/fail with the items that fail."""

    def fails(pred) -> list[str]:
        return [r["item"] for r in rows if pred(r)]

    uniform = [r for r in rows if r["true_background"] is not None]
    hard = {"flat_logo", "fine_text", "enclosed_holes", "black_on_black", "white_on_white"}
    out = {
        "A1": fails(lambda r: r["details_lost"]),
        "A2": fails(lambda r: r["elements_lost"]),
        "A3_halo_fragments": [
            r["item"] for r in uniform if r.get("halo_fixed", 1) < 0.95 or r.get("fragments_fixed", 1) < 0.95
        ],
        "A3_fringe_colour": [r["item"] for r in uniform if r.get("fringe_colour_p95", 0) > 16],
        "A4": fails(lambda r: r["recipe"] in hard and r.get("partial_fixed", 1) < 0.95),
        "A5": fails(lambda r: "checker" in r["defects"] and (r.get("checker_fixed", 1) < 0.98 or r["iou"] < 0.99)),
        "A6": fails(
            lambda r: (
                not r["defects"]
                and (
                    (r["recipe"] != "soft_edges" and r["changed_px"] > 0)
                    or (r["recipe"] == "soft_edges" and (r["soft_mae_levels"] or 0) > 1.0)
                )
            )
        ),
        "A7": fails(lambda r: r["collateral_share"] > 0.002),
        "A8": fails(lambda r: r["seconds"] > 2.0),
        "reported_bg_like_lost": {r["item"]: r["bg_like_lost"] for r in rows if r["bg_like_lost"]},
    }
    passed = all(not v for k, v in out.items() if k.startswith("A"))
    return {**out, "all_pass": passed}

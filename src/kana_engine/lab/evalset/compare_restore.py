"""Score J3a flat-art restoration (T-414) against the print-resolution truth of a damaged-art set.

TARGETS were written down on 2026-11-01, before the restoration was first run on any set. They are provisional
until the founder approves them, and they are not changed after held-out results are seen (CLAUDE.md rule 6).
Every row also scores a plain cubic upscale of the input as the baseline the restoration must beat.
"""

from __future__ import annotations

import time
from pathlib import Path

import cv2
import numpy as np

from kana_engine.lab.evalset import restoresets as RS

DETAIL_KINDS = {"letter_detail", "armenian_mark", "punctuation", "dot", "hairline"}

TARGETS = {
    "R1_details": "no protected detail lost (letter dots, Armenian marks, punctuation, tiny or fine elements)",
    "R2_elements": "no element lost, except background-like elements (reported separately)",
    "R3_debris": ">= 90% of debris pixels transparent, items with debris",
    "R4_gaps": "<= 5% of narrow-gap pixels closed (every item) and >= 80% of smear pixels transparent",
    "R5_colour": "p95 colour error <= 12 levels on solid artwork",
    "R6_shape": "alpha IoU >= 0.95 (fine_text items reported, not judged: their hairlines do not survive 2x)",
    "R7_clean": "clean controls: IoU >= 0.98 and colour p95 <= 8 (restoration must not harm a good file)",
    "R8_time": "<= 5 s per item (these sizes, one CPU)",
}


def upscale_baseline(rgba: np.ndarray, f: int) -> np.ndarray:
    a = rgba[..., 3].astype(np.float32) / 255
    pm = rgba[..., :3].astype(np.float32) * a[..., None]
    size = (rgba.shape[1] * f, rgba.shape[0] * f)
    au = np.clip(cv2.resize(a, size, interpolation=cv2.INTER_CUBIC), 0, 1)
    pu = cv2.resize(pm, size, interpolation=cv2.INTER_CUBIC)
    c = np.where(au[..., None] > 1e-3, pu / np.maximum(au, 1e-3)[..., None], 0)
    out = np.dstack([np.clip(c, 0, 255), au * 255]).round().astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def score(meta: dict, out: np.ndarray, gt: np.ndarray, masks: np.ndarray, labels: np.ndarray) -> dict:
    ao = out[..., 3].astype(np.float32) / 255
    ag = gt[..., 3].astype(np.float32) / 255
    o, g = ao >= 0.5, ag >= 0.5
    row: dict = {"iou": round(float((o & g).sum()) / max(int((o | g).sum()), 1), 5)}
    for name, bit in (("debris", RS.DEBRIS), ("smear", RS.SMEAR), ("gap", RS.GAP)):
        reg = (masks & bit) > 0
        if reg.any():
            row[f"{name}_clear"] = round(float((ao[reg] < 0.5).mean()), 4)
    solid = cv2.erode((ag >= 0.999).astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    solid &= o
    if solid.any():
        err = np.abs(out[..., :3].astype(np.int16) - gt[..., :3].astype(np.int16)).max(axis=2)
        row["colour_p95"] = float(np.percentile(err[solid], 95))
    lost, details, bg_like = [], [], []
    for e in meta["elements"]:
        if not e["artwork"]:
            continue
        m = labels == e["id"]
        mass = float(ag[m].sum())
        if mass <= 0:
            continue
        kept = float(np.minimum(ao[m], ag[m]).sum()) / mass
        if kept < 0.5:
            name = f"{e['id']}:{e['kind']}"
            if e.get("bg_like"):
                bg_like.append(name)
            else:
                lost.append(name)
                if e["kind"] in DETAIL_KINDS or e.get("tiny") or e.get("fine"):
                    details.append(name)
    row.update({"elements_lost": lost, "details_lost": details, "bg_like_lost": bg_like})
    return row


def run(set_id: str, root: Path = RS.DEFAULT_ROOT, purpose: str = "tuning", restore_fn=None) -> dict:
    import importlib

    restore = importlib.import_module("kana_engine.restore")  # the method under test, loaded at run time
    fn = restore_fn or (lambda rgba, f: restore.restore(rgba, scale=f))
    s = RS.open_set(set_id, purpose, root)  # type: ignore[arg-type]
    rows = []
    for m in s.items:
        iid = m["item_id"]
        inp, gt, masks, labels = s.read(iid, "input"), s.read(iid, "gt"), s.read(iid, "masks"), s.read(iid, "elements")
        t = time.perf_counter()
        res = fn(inp, m["factor"])
        sec = round(time.perf_counter() - t, 3)
        out = res.rgba if res.rgba is not None else upscale_baseline(inp, m["factor"])
        row = {
            "item": iid,
            "recipe": m["recipe"],
            "factor": m["factor"],
            "damage": m["damage"],
            "status": res.status,
            "seconds": sec,
            "changes": len(res.changes),
        }
        row.update(score(m, out, gt, masks, labels))
        base = score(m, upscale_baseline(inp, m["factor"]), gt, masks, labels)
        row["baseline"] = {
            k: base[k] for k in ("iou", "colour_p95", "debris_clear", "smear_clear", "gap_clear") if k in base
        }
        # reported (added after the first tuning run, not a target): losses the restoration causes beyond what a
        # plain upscale of the same input already loses
        row["lost_beyond_baseline"] = sorted(set(row["elements_lost"]) - set(base["elements_lost"]))
        rows.append(row)
    cfg = getattr(restore, "DEFAULT", None)
    return {
        "set_id": set_id,
        "config": {"version": getattr(cfg, "version", None), "sha256": cfg.sha256() if cfg else None},
        "prior_evaluations": s.prior_evaluations,
        "targets": TARGETS,
        "rows": rows,
        "checks": check(rows),
    }


def check(rows: list[dict]) -> dict:
    def fails(pred) -> list[str]:
        return [r["item"] for r in rows if pred(r)]

    out = {
        "R1": fails(lambda r: r["details_lost"]),
        "R2": fails(lambda r: r["elements_lost"]),
        "R3": fails(lambda r: r.get("debris_clear", 1) < 0.9),
        "R4": fails(lambda r: r.get("gap_clear", 1) < 0.95 or r.get("smear_clear", 1) < 0.8),
        "R5": fails(lambda r: r.get("colour_p95", 0) > 12),
        "R6": fails(lambda r: r["recipe"] != "fine_text" and r["iou"] < 0.95),
        "R7": fails(lambda r: not r["damage"] and (r["iou"] < 0.98 or r.get("colour_p95", 0) > 8)),
        "R8": fails(lambda r: r["seconds"] > 5.0),
        "reported_fine_text_iou": {r["item"]: r["iou"] for r in rows if r["recipe"] == "fine_text"},
        "reported_bg_like_lost": {r["item"]: r["bg_like_lost"] for r in rows if r["bg_like_lost"]},
    }
    passed = all(not v for k, v in out.items() if k.startswith("R"))
    return {**out, "all_pass": passed}

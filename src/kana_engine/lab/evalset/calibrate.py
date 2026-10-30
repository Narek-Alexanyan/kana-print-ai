"""Score the fidelity guard on a candidate suite (T-411). Tuning sets only: data is loaded through
`open_set(..., purpose="tuning")`, which refuses held-out sets. Held-out scoring belongs to T-412.

Expected results come from suite.json (T-408):
- pass: the guard must not block (a located small-detail flag counts as a false alarm);
- block: BLOCKED;
- block_or_located_review: BLOCKED, or a SMALL_DETAIL_LOST flag whose box overlaps the removed element;
- guard_blind_spot: reported (the guard is not expected to see it);
- not_guard_scope: must not be BLOCKED.
Items whose background is not uniform get NOT_APPLICABLE and are reported separately, never as caught.
"""

from __future__ import annotations

import time
from pathlib import Path

from kana_engine import guard
from kana_engine.lab.evalset import sets


def _overlaps(a: list[int], b: list[int], pad: int = 2) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    return ax - pad < bx + bw and bx - pad < ax + aw and ay - pad < by + bh and by - pad < ay + ah


def judge(row: dict, res: guard.GuardResult) -> str:
    """correct | false_block | false_alarm | missed | located_elsewhere | not_applicable | blind_spot_*"""
    exp, st = row["expect"], res.status
    if st == guard.NOT_APPLICABLE:
        return "not_applicable"
    if exp == "pass":
        return "false_block" if st == guard.BLOCKED else "false_alarm" if st == guard.REVIEW_SMALL_DETAIL else "correct"
    if exp == "block":
        return "correct" if st == guard.BLOCKED else "missed"
    if exp == "block_or_located_review":
        if st == guard.BLOCKED:
            return "correct"
        hits = [f for f in res.findings if f.get("code") == guard.CODE_SMALL and row["bbox_px"]]
        if any(_overlaps(f["bbox_px"], row["bbox_px"]) for f in hits):
            return "correct"
        return "located_elsewhere" if hits else "missed"
    if exp == "guard_blind_spot":
        return "blind_spot_detected" if st != guard.NO_LOSS_FOUND else "blind_spot_not_detected"
    return "false_block" if st == guard.BLOCKED else "correct"  # not_guard_scope


def run(set_id: str, root: Path = sets.DEFAULT_ROOT, cfg: guard.GuardConfig = guard.DEFAULT) -> dict:
    s = sets.open_set(set_id, "tuning", root)
    metas = {m["item_id"]: m for m in s.items}
    cache: dict[str, object] = {}
    rows, times = [], []
    for row in s.suite:
        m = metas[row["item_id"]]
        if row["item_id"] not in cache:
            cache.clear()
            cache[row["item_id"]] = sets._read(s.path(row["item_id"], "source"))
        rgb = cache[row["item_id"]]
        alpha = sets._read(s.root / row["file"])
        t = time.perf_counter()
        res = guard.check(rgb, alpha, m["print_width_mm"], lossless=m["jpeg_q"] is None, cfg=cfg)  # type: ignore[arg-type]
        times.append(time.perf_counter() - t)
        rows.append(
            {
                "item": row["item_id"],
                "case": row["case"],
                "expect": row["expect"],
                "status": res.status,
                "verdict": judge(row, res),
                "rules": sorted({f["rule"] for f in res.findings if f["blocking"]}),
                "category": m["category"],
            }
        )
    summary: dict[str, dict[str, int]] = {}
    for r in rows:
        summary.setdefault(r["expect"], {}).setdefault(r["verdict"], 0)
        summary[r["expect"]][r["verdict"]] += 1
    bad = [r for r in rows if r["verdict"] in ("false_block", "false_alarm", "missed", "located_elsewhere")]
    return {
        "set_id": set_id,
        "guard_config": {"version": cfg.version, "sha256": cfg.sha256()},
        "cases": len(rows),
        "summary": summary,
        "problems": bad,
        "seconds_per_check": {"mean": round(sum(times) / len(times), 3), "max": round(max(times), 3)},
        "rows": rows,
    }

"""Compare deterministic extraction (R2, T-410) with BiRefNet on source pixels (M1) against exact masks.

Tuning sets only (`open_set(..., "tuning")` refuses held-out sets). For every design: status (extracted or
refused, with reasons), time, IoU and thin-part IoU at alpha 128 OUTSIDE the enclosed regions R2 left for a
decision, opaque-RGB bit identity, edge alpha error, elements lost, background left, the decisions compared
with the ground truth's intent (and what the unapproved thin-wall suggestion would do), and the independent
guard's verdict. Optional visual sheets (source | R2 on black | R2 on white | R2 with suggestions on black |
M1 on black | ground truth on black) for checking by eye.
"""

from __future__ import annotations

import json
import time
from pathlib import Path

import cv2
import numpy as np
import pyvips

from kana_engine import extract, guard
from kana_engine.lab.evalset import sets

K5 = np.ones((5, 5), np.uint8)


def fidelity(
    rgb: np.ndarray,
    out_a: np.ndarray,
    out_rgb: np.ndarray | None,
    gt: np.ndarray,
    meta: dict,
    labels: np.ndarray,
    exclude: np.ndarray | None = None,
) -> dict:
    """Metrics of an output alpha (and RGB) against the exact ground truth; `exclude` = pixels left for a
    decision (scored separately)."""
    keep = np.ones(gt.shape, bool) if exclude is None else ~exclude
    o, g = (out_a >= 128) & keep, (gt >= 128) & keep
    union = int((o | g).sum())
    gthin = (g & ~cv2.morphologyEx(g.astype(np.uint8), cv2.MORPH_OPEN, K5).astype(bool)).astype(np.uint8)
    thin_zone = cv2.dilate(gthin, np.ones((3, 3), np.uint8)).astype(bool)
    tu = int(((o | g) & thin_zone).sum())
    soft = (((gt > 0) & (gt < 255)) | ((out_a > 0) & (out_a < 255))) & keep
    lost, softened = [], []
    for e in meta["elements"]:
        if not e["artwork"]:
            continue
        m = (labels == e["id"]) & keep
        mass_gt = float(gt[m].sum())
        if mass_gt <= 0:
            continue
        kept = float(np.minimum(out_a[m], gt[m]).sum()) / mass_gt  # share of the element's opacity still there
        name = f"{e['kind']}{' (bg-like)' if e['bg_like'] else ''}"
        if kept < 0.5:
            lost.append(name)
        elif kept < 0.9:
            softened.append(name)
    res = {
        "iou": round(float((o & g).sum()) / union, 5) if union else None,
        "thin_iou": round(float((o & g & thin_zone).sum()) / tu, 5) if tu else None,
        "edge_alpha_mae": round(float(np.abs(out_a[soft].astype(np.int16) - gt[soft]).mean()), 2) if soft.any() else 0,
        "background_left_px": int((o & (gt < 10)).sum()),
        "elements_lost": lost,  # less than half of the element's opacity remains
        "elements_softened": softened,  # 50-90% remains (e.g. JPEG-blurred dots), reported, not hidden
    }
    if out_rgb is not None:
        op = out_a == 255
        res["opaque_rgb_identical"] = bool((out_rgb[op] == rgb[op]).all())
    return res


def decisions_vs_truth(res: extract.ExtractResult, gt: np.ndarray) -> dict:
    """Each enclosed region R2 kept opaque: what the ground truth intended, and what the suggestion says."""
    out = {
        "total": 0,
        "intended_transparent": 0,
        "intended_opaque": 0,
        "suggest_transparent_correct": 0,
        "suggest_transparent_wrong": 0,
        "unknown": 0,
    }
    for dsc in res.decisions:
        x, y, w, h = dsc["bbox_px"]
        reg = res.rgba is not None
        sub = gt[y : y + h, x : x + w]
        mask = np.ones(sub.shape, bool)
        if reg:
            bgc = np.asarray(res.background["rgb"], np.int16)
            src = res.rgba[y : y + h, x : x + w, :3].astype(np.int16)  # type: ignore[index]
            mask = np.abs(src - bgc).max(axis=2) <= res.metrics["tolerance"]
        transparent = float(sub[mask].mean()) < 128 if mask.any() else False
        out["total"] += 1
        out["intended_transparent" if transparent else "intended_opaque"] += 1
        if dsc["suggestion"] == "transparent":
            out["suggest_transparent_correct" if transparent else "suggest_transparent_wrong"] += 1
        else:
            out["unknown"] += 1
    return out


def _over(rgba: np.ndarray, colour: int) -> np.ndarray:
    a = rgba[..., 3:4].astype(np.float32) / 255.0
    return np.clip(rgba[..., :3].astype(np.float32) * a + colour * (1 - a), 0, 255).astype(np.uint8)


def _tile(arr: np.ndarray, side: int = 360) -> pyvips.Image:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(arr)).copy(interpretation="srgb")
    return im.thumbnail_image(side, height=side).embed(
        0, 0, side + 8, side + 8, extend="background", background=[128, 128, 128]
    )


def sheet(path: Path, tiles: list[np.ndarray]) -> None:
    pyvips.Image.arrayjoin([_tile(t) for t in tiles], across=len(tiles)).pngsave(str(path))


def run(
    set_id: str,
    root: Path = sets.DEFAULT_ROOT,
    *,
    with_birefnet: bool = False,
    sheets: Path | None = None,
    models_dir: Path = Path("models"),
) -> dict:
    s = sets.open_set(set_id, "tuning", root)
    matter = None
    matte_fn = None
    if with_birefnet:
        from kana_engine.matte import load_matter, matte_opaque  # lab only; R2 and the guard never import it

        matter, matte_fn = load_matter("birefnet-general-512", models_dir), matte_opaque
    if sheets:
        sheets.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in s.items:
        iid = m["item_id"]
        rgb = sets._read(s.path(iid, "source"))
        gt = sets._read(s.path(iid, "gt_alpha"))
        labels = sets._read(s.path(iid, "elements"))
        lossless = m["jpeg_q"] is None
        t = time.perf_counter()
        r2 = extract.extract(rgb, lossless=lossless)
        r2row: dict = {
            "status": r2.status,
            "reasons": r2.reasons,
            "seconds": round(time.perf_counter() - t, 3),
            "metrics": r2.metrics,
        }
        row: dict = {"item": iid, "category": m["category"], "flat_label": m["flat_uniform_bg"], "r2": r2row}
        tiles = [rgb]
        if r2.rgba is not None:
            dec = np.zeros(gt.shape, bool)
            for dsc in r2.decisions:
                x, y, w, h = dsc["bbox_px"]
                dec[y : y + h, x : x + w] = True
            dec &= (
                np.abs(rgb.astype(np.int16) - np.asarray(r2.background["rgb"], np.int16)).max(axis=2)
                <= r2.metrics["tolerance"]
            )
            r2row.update(fidelity(rgb, r2.rgba[..., 3], r2.rgba[..., :3], gt, m, labels, exclude=dec))
            r2row["decisions"] = decisions_vs_truth(r2, gt)
            r2row["guard"] = guard.check(rgb, r2.rgba[..., 3], m["print_width_mm"], lossless=lossless).status
            sug = extract.apply_suggestions(r2)
            r2row["with_suggestions_unapproved"] = {
                k: v
                for k, v in fidelity(rgb, sug[..., 3], sug[..., :3], gt, m, labels).items()
                if k not in ("elements_lost", "elements_softened")
            }
            tiles += [_over(r2.rgba, 0), _over(r2.rgba, 255), _over(sug, 0)]
        else:
            tiles += [np.full_like(rgb, 60)] * 3
        if matter is not None and matte_fn is not None:
            t = time.perf_counter()
            a = matte_fn(rgb, matter, threads=6).alpha
            row["m1"] = {
                "seconds": round(time.perf_counter() - t, 3),
                **fidelity(rgb, a, None, gt, m, labels),
                "guard": guard.check(rgb, a, m["print_width_mm"], lossless=lossless).status,
            }
            tiles.append(_over(np.dstack([rgb, a]), 0))
        tiles.append(_over(np.dstack([rgb, gt]), 0))
        if sheets:
            sheet(sheets / f"{iid}.png", tiles)
        rows.append(row)
    return {"summary": summarise(set_id, rows), "rows": rows}


def summarise(set_id: str, rows: list[dict]) -> dict:
    ext = [r["r2"] for r in rows if r["r2"]["status"] == extract.EXTRACTED]
    by_cat: dict[str, list[int]] = {}
    for r in rows:
        c = by_cat.setdefault(r["category"], [0, 0])
        c[0] += r["r2"]["status"] == extract.EXTRACTED
        c[1] += 1
    dec = {k: sum(e["decisions"][k] for e in ext) for k in (ext[0]["decisions"] if ext else {})}
    out = {
        "set_id": set_id,
        "extract_config": {"version": extract.DEFAULT.version, "sha256": extract.DEFAULT.sha256()},
        "items": len(rows),
        "extracted": len(ext),
        "extracted_by_category": by_cat,
        "refused": {r["item"]: r["r2"]["reasons"] for r in rows if r["r2"]["status"] != extract.EXTRACTED},
        "r2_min_iou_outside_decisions": min((e["iou"] for e in ext), default=None),
        "r2_min_thin_iou_outside_decisions": min(
            (e["thin_iou"] for e in ext if e["thin_iou"] is not None), default=None
        ),
        "r2_opaque_rgb_identical_all": all(e["opaque_rgb_identical"] for e in ext),
        "r2_elements_lost": {r["item"]: r["r2"]["elements_lost"] for r in rows if r["r2"].get("elements_lost")},
        "r2_elements_softened": {
            r["item"]: len(r["r2"]["elements_softened"]) for r in rows if r["r2"].get("elements_softened")
        },
        "r2_guard": {
            k: sum(e.get("guard") == k for e in ext)
            for k in (guard.NO_LOSS_FOUND, guard.BLOCKED, guard.REVIEW_SMALL_DETAIL, guard.NOT_APPLICABLE)
        },
        "r2_decisions": dec,
        "r2_seconds_max": max((e["seconds"] for e in ext), default=None),
    }
    m1 = [r["m1"] for r in rows if "m1" in r]
    if m1:
        out["m1"] = {
            "min_iou": min(x["iou"] for x in m1 if x["iou"] is not None),
            "items_with_elements_lost": sum(bool(x["elements_lost"]) for x in m1),
            "elements_lost_total": sum(len(x["elements_lost"]) for x in m1),
            "guard": {
                k: sum(x["guard"] == k for x in m1)
                for k in (guard.NO_LOSS_FOUND, guard.BLOCKED, guard.REVIEW_SMALL_DETAIL, guard.NOT_APPLICABLE)
            },
            "seconds_mean": round(sum(x["seconds"] for x in m1) / len(m1), 2),
        }
    return out


def dump(res: dict, path: Path) -> None:
    path.write_text(json.dumps(res, ensure_ascii=False, indent=1, default=str))

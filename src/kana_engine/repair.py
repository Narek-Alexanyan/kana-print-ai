"""J1: deterministic repair of badly cut transparent PNGs for DTF (T-413, issue #39). EXPERIMENTAL.

Input is an RGBA image (straight alpha), typically made with a chat assistant or a quick cut-out tool. The repair:

1. **Fake transparency.** If the image is fully opaque and a grey-white checkerboard covers the frame, pixels
   that match the checkerboard pattern (with both tile colours present nearby) become transparent. The edge
   is un-mixed against the local tile colour.
2. **Old background colour B.** B is estimated from semi-transparent pixels whose colour is rare in the solid
   artwork: background left around the cut. Without such evidence nothing is un-mixed or removed.
3. **Fragments.** Detached pieces with no solid artwork and B's colour are removed when they are faint (mean
   alpha below `fragment_solid`) or tiny. Solid pieces of B's colour are kept and listed as decisions, because
   they may be intended (white text on a PNG meant for a dark shirt).
4. **Halo and fringe.** Semi-transparent pixels near the transparent area are un-mixed between the nearest
   solid artwork colour F and B. The share of B is removed from their alpha and their colour becomes F.
   Fully opaque pixels are never changed by this step, so B-coloured artwork inside a shape (white letters on
   a red disc) is safe. Pixels whose colour is not on the F-B line keep their own colour.
5. **Semi-transparent artwork.** Each component whose interior is semi-transparent with a hard edge is scaled
   back to full opacity, keeping its anti-aliased edge. Components with a long soft ramp (glow, shadow,
   feathering) are kept as they are and listed as decisions.

Every change is reported with its location (principle P2, `docs/research/product_proposal.md`). All
thresholds are PROVISIONAL (`RepairConfig.version`).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

REPAIRED = "REPAIRED"
NO_CHANGE = "NO_CHANGE"
NOT_APPLICABLE = "NOT_APPLICABLE"

K_CHECKER, K_FRAGMENT = "checkerboard_removed", "fragment_removed"
K_HALO, K_HARDEN = "halo_fringe_unmixed", "alpha_hardened"
NOTE_OPAQUE = "the image has no transparency and no drawn checkerboard: background removal (J2) is needed"
Q_SOFT = "glow, shadow or feathering: keep semi-transparent (weak white ink) or make opaque?"
_KIND = {1: K_CHECKER, 2: K_FRAGMENT, 3: K_HALO, 4: K_HARDEN}


@dataclass(frozen=True)
class RepairConfig:
    version: str = "r1-provisional"
    opaque: float = 0.98  # alpha at or above this counts as opaque
    # checkerboard
    checker_frame_px: int = 6
    checker_tol: int = 6
    checker_frame_share: float = 0.9
    checker_cell_min: int = 4
    checker_cell_max: int = 64
    checker_local_share: float = 0.5  # both tile colours matched in at least this share nearby
    # old background colour
    bg_quant: int = 8
    bg_low_alpha: tuple[float, float] = (0.02, 0.9)
    bg_min_px: int = 150
    bg_core_share_max: float = 0.01  # B must be rare among solid artwork pixels
    # fragments, halo, fringe
    bg_tol: float = 12.0  # colour within this max-channel distance of B is background-coloured
    core_alpha: float = 0.5
    edge_reach_px: float = 9.0  # un-mixing applies only this close to the transparent area
    colour_reach_px: float = 12.0  # nearest solid artwork colour searched this far
    min_sep: float = 40.0  # F and B must differ by at least this to un-mix
    resid_frac: float = 0.35
    fragment_solid: float = 0.95
    fragment_tiny_px: int = 6
    # hardening
    interior_px: float = 3.0
    harden_below: float = 0.95  # interior level below this is treated as semi-transparent artwork
    harden_min_level: float = 0.3
    soft_ramp_px: float = 4.0  # ramp longer than this = intentional soft content
    min_component_px: int = 20

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


DEFAULT = RepairConfig()


@dataclass
class RepairResult:
    status: str
    reasons: list[str]
    rgba: np.ndarray | None
    changes: list[dict]  # what was changed and where (id, kind, bbox_px, area_px)
    decisions: list[dict]  # kept, but worth showing the user (soft content, solid background-coloured pieces)
    metrics: dict
    notes: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("rgba")
        return d


# ---------------------------------------------------------------------------------------------------------
# helpers


def _maxdist(c: np.ndarray, b: np.ndarray) -> np.ndarray:
    return np.abs(c - b).max(axis=-1)


def _dist_to(mask: np.ndarray) -> np.ndarray:
    """Distance of every pixel to the nearest True pixel of mask (inf-like when none)."""
    if not mask.any():
        return np.full(mask.shape, 1e9, np.float32)
    return cv2.distanceTransform((~mask).astype(np.uint8), cv2.DIST_L2, 5)


def _nearest_colour(colour: np.ndarray, src: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Colour of the nearest src pixel and the distance to it."""
    if not src.any():
        return np.zeros_like(colour), np.full(src.shape, 1e9, np.float32)
    dist, lab = cv2.distanceTransformWithLabels((~src).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL)
    lut = np.zeros((int(lab.max()) + 1, 3), np.float32)
    lut[lab[src]] = colour[src]
    return lut[lab], dist


def _bbox(m: np.ndarray) -> list[int]:
    ys, xs = np.nonzero(m)
    return [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]


# ---------------------------------------------------------------------------------------------------------
# steps


def detect_checker(rgb: np.ndarray, cfg: RepairConfig = DEFAULT) -> dict | None:
    """A two-colour checkerboard covering the frame: tile colours, cell size and phase, or None."""
    k = cfg.checker_frame_px
    top = rgb[0].astype(np.int16)
    q = (top // 4).astype(np.int32)
    keys = q[:, 0] * 65536 + q[:, 1] * 256 + q[:, 2]
    vals, counts = np.unique(keys, return_counts=True)
    if len(vals) < 2:
        return None
    order = np.argsort(counts)[::-1][:2]
    if counts[order].sum() < 0.8 * len(keys):
        return None
    c1 = np.median(top[keys == vals[order[0]]], axis=0)
    c2 = np.median(top[keys == vals[order[1]]], axis=0)
    if float(np.abs(c1 - c2).max()) < 2 * cfg.checker_tol:
        return None
    is1 = np.abs(top - c1).max(axis=1) <= np.abs(top - c2).max(axis=1)
    switches = np.nonzero(is1[1:] != is1[:-1])[0] + 1
    if len(switches) < 3:
        return None
    runs = np.diff(switches)
    cell = int(np.median(runs))
    if not cfg.checker_cell_min <= cell <= cfg.checker_cell_max:
        return None
    left = rgb[:, 0].astype(np.int16)
    is1l = np.abs(left - c1).max(axis=1) <= np.abs(left - c2).max(axis=1)
    sw_l = np.nonzero(is1l[1:] != is1l[:-1])[0] + 1
    if len(sw_l) < 1:
        return None
    ox, oy = int(-switches[0]) % cell, int(-sw_l[0]) % cell
    h, w = rgb.shape[:2]
    yy, xx = np.mgrid[0:h, 0:w]
    odd = (((yy + oy) // cell + (xx + ox) // cell) % 2).astype(bool)
    if not is1[0]:  # the tile at (0, 0) has the second colour
        c1, c2 = c2, c1
    pat = np.where(odd[..., None], c2, c1).astype(np.float32)
    frame = np.zeros((h, w), bool)
    frame[:k], frame[-k:], frame[:, :k], frame[:, -k:] = True, True, True, True
    share = float((_maxdist(rgb[frame].astype(np.float32), pat[frame]) <= cfg.checker_tol).mean())
    if share < cfg.checker_frame_share:
        return None
    best = (share, ox, oy, pat)
    return {
        "c1": [int(v) for v in c1],
        "c2": [int(v) for v in c2],
        "cell": cell,
        "phase": [best[1], best[2]],
        "frame_share": round(best[0], 4),
        "_pattern": best[3],
    }


def _remove_checker(rgb: np.ndarray, chk: dict, cfg: RepairConfig) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    pat = chk["_pattern"]
    c = rgb.astype(np.float32)
    match = _maxdist(c, pat) <= cfg.checker_tol
    is1 = np.abs(pat - np.asarray(chk["c1"], np.float32)).max(axis=2) < 1
    n = 2 * chk["cell"] + 1
    box = (n, n)
    f1 = cv2.boxFilter((match & is1).astype(np.float32), -1, box, normalize=False)
    t1 = cv2.boxFilter(is1.astype(np.float32), -1, box, normalize=False)
    f2 = cv2.boxFilter((match & ~is1).astype(np.float32), -1, box, normalize=False)
    t2 = cv2.boxFilter((~is1).astype(np.float32), -1, box, normalize=False)
    local = (f1 >= cfg.checker_local_share * t1) & (f2 >= cfg.checker_local_share * t2)
    bg = match & local
    a = np.where(bg, 0.0, 1.0).astype(np.float32)
    # edge: un-mix against the local tile colour, with the nearest solid artwork colour as F
    dist_bg = _dist_to(bg)
    core = ~bg & (dist_bg > 2.0)
    f, dist_f = _nearest_colour(c, core)
    band = ~bg & (dist_bg <= chk["cell"]) & ~core
    sep = _maxdist(f, pat)
    ok = band & (sep >= cfg.min_sep) & (dist_f <= cfg.colour_reach_px)
    m = _mix(c, f, pat)
    a[ok] = m[ok]
    newc = c.copy()
    newc[ok] = f[ok]
    plain = band & ~ok & match  # tile-coloured pixels next to the background without usable F
    a[plain] = 0.0
    cause = np.zeros(a.shape, np.uint8)
    cause[(a < 0.99)] = 1
    return newc, a, cause


def _mix(c: np.ndarray, f: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Share m of F in c = m*F + (1-m)*B (least squares, clipped)."""
    fb = f - b
    den = (fb * fb).sum(axis=-1)
    m = ((c - b) * fb).sum(axis=-1) / np.maximum(den, 1e-6)
    return np.clip(m, 0.0, 1.0)


def estimate_old_background(c: np.ndarray, a: np.ndarray, cfg: RepairConfig = DEFAULT) -> dict | None:
    """Colour of background left around the cut, from semi-transparent pixels whose colour is rare in the
    solid artwork. None when there is no such evidence (a clean cut)."""
    lo, hi = cfg.bg_low_alpha
    low = (a > lo) & (a < hi)
    core = a >= cfg.core_alpha
    if int(low.sum()) < cfg.bg_min_px:
        return None
    qz = cfg.bg_quant
    qc = (c // qz).astype(np.int32)
    key = qc[..., 0] * 65536 + qc[..., 1] * 256 + qc[..., 2]
    lk, lcount = np.unique(key[low], return_counts=True)
    ck, ccount = np.unique(key[core], return_counts=True)
    core_share = dict(zip(ck.tolist(), (ccount / max(int(core.sum()), 1)).tolist(), strict=True))
    for i in np.argsort(lcount)[::-1]:
        if lcount[i] < cfg.bg_min_px:
            break
        k = int(lk[i])
        if core_share.get(k, 0.0) <= cfg.bg_core_share_max:
            sel = low & (key == k)
            b = np.median(c[sel], axis=0)
            return {
                "rgb": [round(float(v)) for v in b],
                "evidence_px": int(lcount[i]),
                "core_share": round(core_share.get(k, 0.0), 5),
            }
    return None


# ---------------------------------------------------------------------------------------------------------
# the repair


def repair(rgba: np.ndarray, cfg: RepairConfig = DEFAULT) -> RepairResult:
    if rgba.ndim != 3 or rgba.shape[2] != 4 or rgba.dtype != np.uint8:
        raise ValueError(f"repair: input must be HxWx4 uint8 (RGBA), got {rgba.shape} {rgba.dtype}")
    t0 = time.perf_counter()
    conf = {"version": cfg.version, "sha256": cfg.sha256(), "provisional": True}
    c = rgba[..., :3].astype(np.float32)
    a = rgba[..., 3].astype(np.float32) / 255.0
    h, w = a.shape
    cause = np.zeros((h, w), np.uint8)
    reasons: list[str] = []
    notes: list[str] = []
    decisions: list[dict] = []
    metrics: dict = {}

    if a.min() >= cfg.opaque:
        chk = detect_checker(rgba[..., :3], cfg)
        if chk is None:
            return RepairResult(
                NOT_APPLICABLE,
                ["J1_OPAQUE_NO_TRANSPARENCY"],
                None,
                [],
                [],
                {"seconds": round(time.perf_counter() - t0, 3)},
                [NOTE_OPAQUE],
                conf,
            )
        c, a, cause = _remove_checker(rgba[..., :3], chk, cfg)
        metrics["checkerboard"] = {k: v for k, v in chk.items() if not k.startswith("_")}
        reasons.append("J1_FAKE_TRANSPARENCY")
    else:
        bgc = estimate_old_background(c, a, cfg)
        metrics["old_background"] = bgc
        if bgc is not None:
            b = np.asarray(bgc["rgb"], np.float32)
            bgcol = _maxdist(c, b) <= cfg.bg_tol
            core = (a >= cfg.core_alpha) & ~bgcol
            # fragments: detached pieces without solid artwork, in B's colour
            n, lab_any, st, _ = cv2.connectedComponentsWithStats((a > 0.02).astype(np.uint8), connectivity=8)
            lab = lab_any.astype(np.int32)
            has_core = np.bincount(lab[core], minlength=n) > 0
            asum = np.bincount(lab.ravel(), weights=a.ravel(), minlength=n)
            bgsum = np.bincount(lab.ravel(), weights=(a * bgcol).ravel(), minlength=n)
            area = st[:, cv2.CC_STAT_AREA]
            mean_a = asum / np.maximum(area, 1)
            bgshare = bgsum / np.maximum(asum, 1e-6)
            frag = np.zeros(n, bool)
            for i in range(1, n):
                if has_core[i] or bgshare[i] < 0.8:
                    continue
                if mean_a[i] < cfg.fragment_solid or area[i] <= cfg.fragment_tiny_px:
                    frag[i] = True
                else:
                    decisions.append(
                        {
                            "id": f"D{len(decisions) + 1}",
                            "kind": "solid_background_coloured_piece",
                            "bbox_px": _bbox(lab == i),
                            "area_px": int(area[i]),
                            "kept": True,
                            "question": "leftover background, or intended artwork in the background colour?",
                        }
                    )
            fm = frag[lab]
            a[fm] = 0.0
            cause[fm] = 2
            # halo and fringe: semi-transparent pixels near the transparent area
            transparent = a <= 0.02
            near = _dist_to(transparent) <= cfg.edge_reach_px
            f, dist_f = _nearest_colour(c, core & (_dist_to(transparent) > 1.0))
            cand = near & (a > 0.02) & (a < cfg.opaque) & ~core
            sep = _maxdist(f, b)
            m = _mix(c, f, np.broadcast_to(b, c.shape))
            resid = _maxdist(c, b + m[..., None] * (f - b))
            ok = cand & (dist_f <= cfg.colour_reach_px) & (sep >= cfg.min_sep) & (resid <= cfg.resid_frac * sep)
            a_new = np.where(ok, a * m, a)
            far_bg = cand & ~ok & bgcol & (dist_f > cfg.colour_reach_px)  # background haze far from artwork
            a_new[far_bg] = 0.0
            ch = (ok & (np.abs(a_new - a) > 0.02)) | far_bg
            cause[ch & (cause == 0)] = 3
            c = np.where(ok[..., None], f, c)
            a = a_new
            # fringe on solid edge pixels inside the artwork colour range is handled above only below opaque
        else:
            notes.append("no background left around the cut was found: fragments, halo and fringe were not changed")
        # semi-transparent artwork: per component, interior level and edge ramp
        trans = a <= 0.02
        d0 = _dist_to(trans)
        n, lab2, st, _ = cv2.connectedComponentsWithStats((a > 0.02).astype(np.uint8), connectivity=8)
        lab = lab2.astype(np.int32)
        harden = np.zeros(n, bool)
        level = np.ones(n, np.float32)
        for i in range(1, n):
            if st[i, cv2.CC_STAT_AREA] < cfg.min_component_px:
                continue
            x, y, ww, hh = (int(v) for v in st[i, :4])
            sl = (slice(y, y + hh), slice(x, x + ww))
            comp = lab[sl] == i
            ai, di = a[sl][comp], d0[sl][comp]
            interior = di >= cfg.interior_px
            if interior.sum() < 4:
                continue
            lv = float(np.percentile(ai[interior], 10))
            peak = float(np.percentile(ai[interior], 90))
            if peak >= cfg.harden_below or lv < cfg.harden_min_level:
                continue
            ramp = (ai > 0.05) & (ai < 0.8 * lv)
            ramp_w = float(np.percentile(di[ramp], 90)) if ramp.any() else 0.0
            if ramp_w > cfg.soft_ramp_px or (peak - lv) > 0.25:
                decisions.append(
                    {
                        "id": f"D{len(decisions) + 1}",
                        "kind": "soft_semi_transparent_content",
                        "bbox_px": [x, y, ww, hh],
                        "area_px": int(comp.sum()),
                        "kept": True,
                        "level": round(lv, 3),
                        "ramp_px": round(ramp_w, 2),
                        "question": Q_SOFT,
                    }
                )
                continue
            harden[i], level[i] = True, lv
        hm = harden[lab]
        if hm.any():
            a = np.where(hm, np.clip(a / level[lab], 0.0, 1.0), a)
            cause[hm & (cause == 0)] = 4

    out = np.dstack([np.clip(np.rint(c), 0, 255), np.clip(np.rint(a * 255.0), 0, 255)]).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    before = rgba.copy()
    before[before[..., 3] == 0, :3] = 0
    diff = (np.abs(out[..., 3].astype(np.int16) - before[..., 3].astype(np.int16)) > 24) | (
        (out[..., 3] > 24) & (np.abs(out[..., :3].astype(np.int16) - before[..., :3].astype(np.int16)).max(axis=2) > 24)
    )
    changes: list[dict] = []
    if diff.any():
        grown = cv2.dilate(diff.astype(np.uint8), np.ones((5, 5), np.uint8))
        n, lab3, st, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
        lab = lab3.astype(np.int32)
        for i in range(1, n):
            reg = (lab == i) & diff
            if not reg.any():
                continue
            kinds = np.bincount(cause[reg], minlength=5)
            kinds[0] = 0
            kind = _KIND.get(int(np.argmax(kinds)), "changed") if kinds.any() else "changed"
            changes.append(
                {"id": f"C{len(changes) + 1}", "kind": kind, "bbox_px": _bbox(reg), "area_px": int(reg.sum())}
            )
    metrics["changed_px"] = int(diff.sum())
    metrics["seconds"] = round(time.perf_counter() - t0, 3)
    status = REPAIRED if changes else NO_CHANGE
    return RepairResult(status, reasons, out, changes, decisions, metrics, notes, conf)

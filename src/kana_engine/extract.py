"""Deterministic exterior background extraction, route R2 (T-410, issue #30; ADR-17).

For flat artwork on a uniform background: remove ONLY the background that is connected to the image border,
keep everything else exactly, and refuse whenever the image does not fit that model.

Works on the source grid (original pixels, original resolution). No model, no resizing, no super-resolution,
no reconstruction: those are separate stages. It imports no matte, adapter, guard, lab or prepress code; the
independent guard (kana_engine.guard) judges its output from outside.

Steps
1. Background B from the 4-px frame: every side uniform and in agreement; noise measured there.
2. Exterior = background-coloured pixels (within t of B) connected to the border, 4-connected (a diagonal
   one-pixel gap cannot leak). On lossy sources, tiny low-contrast isolated specks are returned to it.
3. Everything else is artwork. Background-coloured regions enclosed by artwork (white lettering inside a red
   disc, letter counters, intentional black) are KEPT opaque and listed as decisions; never filled or cut.
4. Edge band (<= band_px next to the exterior): alpha = projection of (p - B) onto (F - B), RGB = F, where F
   is the colour of the nearest solid pixel of the same shape (or, for thin strokes without a solid core, the
   stroke's most contrasting pixel). Alpha below a floor becomes 0 (no fog from JPEG ringing).
5. Every other artwork pixel keeps its source RGB bit for bit, alpha 255. Hidden (alpha 0) pixels get the
   nearest artwork colour so later resampling cannot pull the background colour in.

Refusals (status REFUSED, no output): background not uniform / sides disagree / too noisy, artwork touching
the edge, soft edges (glow, shadow, feather), low-contrast edges (artwork close to the background colour along
the exterior), no artwork. All thresholds are PROVISIONAL.

Known limit: artwork in the background colour that touches the exterior (a white shape on white reaching the
outside) is indistinguishable from background and is removed; the guard cannot see it either (#29).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

EXTRACTED = "EXTRACTED"
REFUSED = "REFUSED"

R_BG_NOT_UNIFORM = "R2_BG_NOT_UNIFORM"
R_BG_SIDES_DISAGREE = "R2_BG_SIDES_DISAGREE"
R_BG_NOISY = "R2_BG_NOISY"
R_SOFT_EDGES = "R2_SOFT_EDGES"
R_LOW_CONTRAST_EDGE = "R2_LOW_CONTRAST_EDGE"
R_NO_ARTWORK = "R2_NO_ARTWORK"
R_TOO_MANY_DECISIONS = "R2_TOO_MANY_ENCLOSED_REGIONS"
R_JPEG_AMBIGUOUS = "R2_JPEG_NOISE_AMBIGUOUS"
R_EDGES_NOT_SEPARABLE = "R2_EDGES_NOT_SEPARABLE"
MAX_LISTED = 300


@dataclass(frozen=True)
class ExtractConfig:
    """Every threshold is PROVISIONAL until evaluated (T-412)."""

    version: str = "x1-provisional"
    frame_px: int = 4
    uniform_tol: int = 12  # frame pixel within this max-channel distance of the median counts as background
    uniform_share: float = 0.98  # per side; artwork touching the edge fails this
    noise_mult: float = 2.0  # background tolerance = clamp(noise_mult * frame noise + 4, min, max)
    tol_min: float = 6.0
    tol_max: float = 24.0
    noise_max: float = 10.0  # frame noise (p99.5) above this: refuse
    band_px: float = 3.0  # edge band that gets un-mixed alpha
    alpha_floor: float = 0.1  # band alpha below this becomes 0
    resid_frac: float = 0.35  # band pixel off the background-artwork line by more than this share: own colour
    colour_zone_px: float = 12.0  # each shape's fallback colour is its strongest pixel within this of the exterior
    colour_tile_px: int = 16  # thin strokes: look for the full-strength colour within about 3 tiles
    colour_cos_min: float = 0.97  # same colour family (direction from the background)
    borrow_min_strength: float = 0.5  # ... and the stroke reaches at least this share of that colour's strength
    own_colour_max: float = 0.15  # more faint, unexplainable edge pixels than this share: refuse
    own_colour_faint: float = 96.0  # "faint": within this max-channel distance of the background
    weak_contrast: float = 40.0  # artwork colour within this of the background cannot be un-mixed reliably
    low_contrast_share: float = 0.08  # refuse when this share of the exterior boundary is low-contrast artwork
    soft_depth_px: int = 8  # zone examined for soft transitions
    soft_ratio: float = 2.5  # refuse when faint pixels per boundary pixel (next to the exterior) exceed this
    speck_max_area: int = 6  # lossy sources: isolated specks this small ...
    speck_max_contrast: float = 48.0  # ... and this faint are compression noise
    ring_max: float = 48.0  # lossy sources: JPEG ringing next to strong edges, at most this far from B ...
    ring_frac: float = 0.25  # ... and at most this share of the nearby edge contrast, joins the exterior
    ring_px: int = 16  # ... within this distance of the exterior (ringing reaches about two JPEG blocks)
    ring_window: int = 33  # neighbourhood for the "nearby edge contrast"
    ring_per_boundary_max: float = 8.0  # more removed as compression noise per boundary pixel: refuse (ambiguous)
    soft_frac: float = 0.5  # soft-edge pixel: colour distance below this share of the local maximum
    enclosed_min_area: int = 4  # enclosed background-coloured regions listed from this size
    hole_min_half_width: float = 1.5  # a chosen hole is at least this thick (half-width, px)
    thin_wall_px: float = 2.5  # suggestion rule: enclosed region walled by artwork this thin (half-width)
    max_enclosed: int = 500  # more than this many listed decisions: refuse (too ambiguous)

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


DEFAULT = ExtractConfig()


@dataclass
class ExtractResult:
    status: str
    reasons: list[str]
    rgba: np.ndarray | None  # HxWx4 uint8 on the source grid; None when refused
    decisions: list[dict]  # enclosed background-coloured regions kept opaque: hole or intentional? (decide)
    metrics: dict
    background: dict
    config: dict
    notes: list[str] = field(default_factory=list)

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("rgba")
        return d


def _frame_model(rgb: np.ndarray, cfg: ExtractConfig) -> dict:
    k = cfg.frame_px
    sides = [rgb[:k].reshape(-1, 3), rgb[-k:].reshape(-1, 3), rgb[:, :k].reshape(-1, 3), rgb[:, -k:].reshape(-1, 3)]
    frame = np.concatenate(sides).astype(np.int16)
    b = np.median(frame, axis=0)
    share = [float((np.abs(s.astype(np.int16) - b).max(axis=1) <= cfg.uniform_tol).mean()) for s in sides]
    meds = [np.median(s.astype(np.int16), axis=0) for s in sides]
    agree = all(float(np.abs(m - b).max()) <= cfg.uniform_tol for m in meds)
    noise = float(np.percentile(np.abs(frame - b).max(axis=1), 99.5))
    return {
        "rgb": [int(v) for v in np.rint(b)],
        "frame_noise_p995": round(noise, 2),
        "side_uniform_share": [round(s, 4) for s in share],
        "sides_agree": bool(agree),
    }


def _channel_dist(rgb: np.ndarray, b: list[int]) -> np.ndarray:
    d = np.zeros(rgb.shape[:2], np.int16)
    for c in range(3):
        np.maximum(d, np.abs(rgb[..., c].astype(np.int16) - b[c]), out=d)
    return d


def extract(
    rgb: np.ndarray, *, lossless: bool, cfg: ExtractConfig = DEFAULT, enclosed_transparent: bool = False
) -> ExtractResult:
    """R2 on an opaque source (HxWx3 uint8, source grid). Returns EXTRACTED with RGBA, or REFUSED.

    `enclosed_transparent` is the user's decision (never a default) that background-coloured regions enclosed by
    artwork are holes: they join the exterior *before* edge un-mixing and JPEG ringing handling, so their edges
    are cut as cleanly as the outer edge."""
    t0 = time.perf_counter()
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError(f"extract: source must be HxWx3 uint8, got {rgb.shape} {rgb.dtype}")
    h, w = rgb.shape[:2]
    conf = {"version": cfg.version, "sha256": cfg.sha256(), "provisional": True}
    bg = _frame_model(rgb, cfg)

    def refuse(*codes: str, **metrics) -> ExtractResult:
        metrics["seconds"] = round(time.perf_counter() - t0, 3)
        return ExtractResult(REFUSED, list(codes), None, [], metrics, bg, conf)

    reasons = []
    if min(bg["side_uniform_share"]) < cfg.uniform_share:
        reasons.append(R_BG_NOT_UNIFORM)
    if not bg["sides_agree"]:
        reasons.append(R_BG_SIDES_DISAGREE)
    if bg["frame_noise_p995"] > cfg.noise_max:
        reasons.append(R_BG_NOISY)
    if reasons:
        return refuse(*reasons)

    tol = float(np.clip(cfg.noise_mult * bg["frame_noise_p995"] + 4.0, cfg.tol_min, cfg.tol_max))
    d = _channel_dist(rgb, bg["rgb"])
    cand_bg = (d <= tol).astype(np.uint8)
    _, lab = cv2.connectedComponents(cand_bg, connectivity=4)
    border = np.unique(np.concatenate([lab[0], lab[-1], lab[:, 0], lab[:, -1]]))
    ext = np.isin(lab, border[border != 0])  # label 0 = not background-coloured
    if enclosed_transparent:
        # only real holes: an enclosed background-coloured region at least 1.5 px thick. A 1-px line of that colour
        # inside detailed artwork (the anti-aliased edge between white text and a dark pattern) is not a hole.
        nh_, labh_any, sth, _ = cv2.connectedComponentsWithStats(cand_bg, connectivity=4)
        labh = labh_any.astype(np.int32)
        thick = np.zeros(nh_, np.float32)
        np.maximum.at(thick, labh.ravel(), cv2.distanceTransform(cand_bg, cv2.DIST_L2, 3).ravel())
        hole = (thick >= cfg.hole_min_half_width) & (sth[:, cv2.CC_STAT_AREA] >= cfg.enclosed_min_area)
        hole[0] = False
        cand_hole = hole[labh]
        ext |= cand_hole
    else:
        cand_hole = np.zeros_like(ext)

    ring = 0
    if not lossless:  # JPEG ringing next to strong edges: faint relative to the edge, close to the exterior
        local = cv2.dilate(d.astype(np.float32), np.ones((cfg.ring_window, cfg.ring_window), np.uint8))
        near = cv2.distanceTransform((~ext).astype(np.uint8), cv2.DIST_L2, 3) <= cfg.ring_px
        cond = ext | (near & (d <= cfg.ring_max) & (d <= cfg.ring_frac * local))
        _, lab2 = cv2.connectedComponents(cond.astype(np.uint8), connectivity=4)
        b2 = np.unique(np.concatenate([lab2[0], lab2[-1], lab2[:, 0], lab2[:, -1]]))
        if enclosed_transparent:  # holes chosen by the user grow their ringing too
            b2 = np.union1d(b2, np.unique(lab2[cand_hole]))
        grown = np.isin(lab2, b2[b2 != 0])
        ring = int((grown & ~ext).sum())
        ext = grown
    specks = 0
    if not lossless:  # compression noise left behind by the flood: tiny, faint, isolated
        ns, labs, sts, _ = cv2.connectedComponentsWithStats((~ext).astype(np.uint8), connectivity=8)
        dmax = np.zeros(ns, np.int16)
        np.maximum.at(dmax, labs.ravel().astype(np.intp), d.ravel())
        for i in range(1, ns):
            if sts[i, cv2.CC_STAT_AREA] <= cfg.speck_max_area and dmax[i] <= cfg.speck_max_contrast:
                x, y, sw, sh = (int(v) for v in sts[i, :4])
                ext[y : y + sh, x : x + sw] |= labs[y : y + sh, x : x + sw] == i
                specks += 1

    art = ~ext
    if not art.any():
        return refuse(R_NO_ARTWORK, tolerance=tol)

    # distance from the exterior; the edge band; solid pixels (not background-coloured, deeper than the band)
    dist = cv2.distanceTransform(art.astype(np.uint8), cv2.DIST_L2, 3)
    ncomp, comp = cv2.connectedComponents(art.astype(np.uint8), connectivity=8)
    solid = art & (cand_bg == 0) & (dist > cfg.band_px)

    # colour of each shape's most contrasting pixel (fallback for thin strokes without a solid core)
    # (taken from each shape's pixels near the exterior: thin shapes lie there entirely, and it is where the
    # fallback is used; sorting only those keeps 20 MP images fast)
    comp_best = np.zeros((ncomp, 3), np.float32)
    pix = np.flatnonzero((art & (dist <= cfg.colour_zone_px)).ravel())
    if pix.size:
        cl = comp.ravel()[pix]
        order = np.lexsort((d.ravel()[pix], cl))  # last entry per component = its max contrast
        last = np.r_[np.nonzero(np.diff(cl[order]))[0], order.size - 1]
        comp_best[cl[order[last]]] = rgb.reshape(-1, 3)[pix[order[last]]].astype(np.float32)

    # thin strokes (small text) have no fully covered pixel of their own; the same colour at full strength is
    # usually nearby in thicker strokes. Strongest artwork pixel per tile, pooled over the 3x3 neighbouring tiles.
    tsz = cfg.colour_tile_px
    th, tw = -(-h // tsz), -(-w // tsz)
    dpad = np.full((th * tsz, tw * tsz), -1, np.int32)
    dpad[:h, :w] = np.where(art & (cand_bg == 0), d, -1)
    blocks = dpad.reshape(th, tsz, tw, tsz).transpose(0, 2, 1, 3).reshape(th, tw, tsz * tsz)
    arg = blocks.argmax(axis=2)
    val = np.take_along_axis(blocks, arg[..., None], 2)[..., 0]
    ty, tx = np.divmod(arg, tsz)
    gy = (np.arange(th)[:, None] * tsz + ty).clip(0, h - 1)
    gx = (np.arange(tw)[None, :] * tsz + tx).clip(0, w - 1)
    pv = np.pad(val, 1, constant_values=-1)
    py_, px_ = np.pad(gy, 1), np.pad(gx, 1)
    best_v = np.full((th, tw), -1, np.int32)
    best_y, best_x = np.zeros((th, tw), np.int64), np.zeros((th, tw), np.int64)
    for oy in range(3):
        for ox in range(3):
            v = pv[oy : oy + th, ox : ox + tw]
            better = v > best_v
            best_v = np.where(better, v, best_v)
            best_y = np.where(better, py_[oy : oy + th, ox : ox + tw], best_y)
            best_x = np.where(better, px_[oy : oy + th, ox : ox + tw], best_x)
    tile_colour = rgb[best_y, best_x].astype(np.float32)  # th x tw x 3

    solid_near = None  # nearest solid pixel for every pixel, computed once
    if solid.any():
        dd0, lab0 = cv2.distanceTransformWithLabels(
            (~solid).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
        )
        # only solid pixels near the solid boundary can be "nearest within reach" (reach <= band + 2 px)
        sy0, sx0 = np.nonzero(solid & (cv2.dilate((~solid).astype(np.uint8), np.ones((13, 13), np.uint8)) > 0))
        idx0 = np.zeros(int(lab0.max()) + 1, np.int64)
        idx0[lab0[sy0, sx0]] = sy0 * w + sx0
        solid_near = (dd0, lab0, idx0)

    def artwork_colour(
        mask: np.ndarray, reach: float, borrow: bool = True
    ) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """F for the pixels in `mask`: nearest solid pixel of the same shape within `reach`, else the shape's
        most contrasting colour. Returns (ys, xs) order arrays F (Nx3 float32)."""
        ys, xs = np.nonzero(mask)
        f = comp_best[comp[ys, xs]].copy()
        if borrow:
            # a thin stroke that reaches at least half the strength of a nearby colour in the same direction from
            # the background is that colour, partly covered; a weaker element keeps its own colour (dark red specks
            # next to bright red stay dark red)
            t2 = tile_colour[ys // tsz, xs // tsz]
            fb0, fb2 = f - b, t2 - b
            n0, n2 = np.sqrt((fb0 * fb0).sum(1)), np.sqrt((fb2 * fb2).sum(1))
            cos = (fb0 * fb2).sum(1) / np.maximum(n0 * n2, 1e-6)
            use = (cos >= cfg.colour_cos_min) & (n2 > n0) & (n0 >= cfg.borrow_min_strength * n2)
            f[use] = t2[use]
        if solid_near is not None:
            dd, labels, idx = solid_near
            near = idx[labels[ys, xs]]
            ny, nx = near // w, near % w
            ok = (dd[ys, xs] <= reach) & (comp[ny, nx] == comp[ys, xs])
            f[ok] = rgb[ny[ok], nx[ok]].astype(np.float32)
        return ys, xs, f

    b = np.asarray(bg["rgb"], np.float32)
    boundary = art & (cv2.dilate(ext.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0)
    n_boundary = int(boundary.sum())

    # soft-edge check: a glow, shadow or feather keeps getting further from the background colour pixel after
    # pixel inward; a hard (anti-aliased) edge does so for 1-2 px only. Count "still rising" pixels in the zone
    # next to the exterior, per boundary pixel (d smoothed 3x3 against JPEG noise).
    k = 2 * cfg.soft_depth_px + 1
    localmax = cv2.dilate(np.where(art, d, 0).astype(np.float32), np.ones((k, k), np.uint8))
    zone = art & (dist <= cfg.soft_depth_px)
    faint = (
        zone & (cand_bg == 0) & (d < cfg.soft_frac * localmax)
    )  # enclosed background is not a glow  # a hard edge has ~1 such px per boundary px; a glow many
    soft_ratio = float(faint.sum()) / max(n_boundary, 1)
    # low-contrast check: boundary pixels whose artwork colour is too close to the background to separate
    _, _, bf0 = artwork_colour(boundary, cfg.band_px + 2, borrow=False)
    strong = np.sqrt(((bf0 - b) ** 2).sum(1)) >= cfg.weak_contrast
    low_share = float((~strong).sum()) / max(n_boundary, 1)
    metrics = {
        "tolerance": round(tol, 2),
        "exterior_share": round(float(ext.mean()), 5),
        "boundary_px": n_boundary,
        "soft_ratio": round(soft_ratio, 3),
        "low_contrast_boundary_share": round(low_share, 4),
        "jpeg_specks_removed": specks,
        "jpeg_ringing_removed_px": ring,
    }
    reasons = []
    if soft_ratio > cfg.soft_ratio:
        reasons.append(R_SOFT_EDGES)
    if low_share > cfg.low_contrast_share:
        reasons.append(R_LOW_CONTRAST_EDGE)
    if ring > cfg.ring_per_boundary_max * max(n_boundary, 1):
        reasons.append(R_JPEG_AMBIGUOUS)

    # enclosed background-coloured regions: kept, listed as decisions
    enc = (cand_bg > 0) & art
    ne, labe, ste, _ = cv2.connectedComponentsWithStats(enc.astype(np.uint8), connectivity=4)
    # wall half-thickness around each region: distance to the nearest exterior or enclosed pixel, maximum
    # within a 9x9 window, read on the ring of artwork touching the region
    walls = cv2.distanceTransform((art & ~enc).astype(np.uint8), cv2.DIST_L2, 3)
    walls = cv2.dilate(walls, np.ones((9, 9), np.uint8))
    decisions: list[dict] = []
    for i in range(1, ne):
        if ste[i, cv2.CC_STAT_AREA] >= cfg.enclosed_min_area:
            x, y, ew, eh, ea = (int(v) for v in ste[i])
            x0, y0, x1, y1 = max(0, x - 2), max(0, y - 2), min(w, x + ew + 2), min(h, y + eh + 2)
            reg = labe[y0:y1, x0:x1] == i
            ringm = cv2.dilate(reg.astype(np.uint8), np.ones((3, 3), np.uint8)).astype(bool) & ~reg
            ringm &= art[y0:y1, x0:x1] & ~enc[y0:y1, x0:x1]
            wall = float(np.median(walls[y0:y1, x0:x1][ringm])) if ringm.any() else 0.0
            decisions.append(
                {
                    "id": f"E{len(decisions) + 1}",
                    "bbox_px": [x, y, ew, eh],
                    "area_px": ea,
                    "kept": "opaque",
                    "question": "intended transparent hole, or intentional colour?",
                    "wall_half_thickness_px": round(wall, 2),
                    "suggestion": "transparent" if wall <= cfg.thin_wall_px else "unknown",
                    "suggestion_rule": "thin-wall (letter counter / outline interior); NOT approved, never applied",
                    "status": "unresolved",  # an operator decision is required (founder, 2026-10-30)
                }
            )
    metrics["enclosed_regions"] = len(decisions)
    # unresolved enclosed regions: the result must not be treated as approvable as is until an operator decides
    metrics["operator_decisions_required"] = len(decisions)
    metrics["enclosed_area_px"] = sum(int(x["area_px"]) for x in decisions)
    if len(decisions) > cfg.max_enclosed:
        reasons.append(R_TOO_MANY_DECISIONS)
    if reasons:
        metrics["seconds"] = round(time.perf_counter() - t0, 3)
        return ExtractResult(REFUSED, reasons, None, decisions[:MAX_LISTED], metrics, bg, conf)

    # build the RGBA: opaque artwork untouched; band un-mixed; hidden pixels get the nearest artwork colour
    out = np.zeros((h, w, 4), np.uint8)
    out[..., :3] = rgb
    out[..., 3] = np.where(art, 255, 0).astype(np.uint8)
    band = art & (dist <= cfg.band_px) & (cand_bg == 0)  # background-coloured enclosed pixels stay opaque
    by, bx, bf = artwork_colour(band, cfg.band_px + 2)
    p = rgb[by, bx].astype(np.float32)
    fb = bf - b
    den = (fb * fb).sum(1)
    pb = p - b
    proj = (pb * fb).sum(1) / np.maximum(den, 1.0)
    a = np.clip(proj, 0.0, 1.0)
    # a pixel that is not a mix of the background and this artwork colour (e.g. a white outline next to red,
    # or a light row beside dark texture) is another colour of the artwork: keep it exactly as drawn
    resid = np.sqrt(((pb - np.clip(proj, 0.0, 1.0)[:, None] * fb) ** 2).sum(1))
    foreign = resid > np.maximum(cfg.weak_contrast, cfg.resid_frac * np.sqrt((pb * pb).sum(1)))
    # a second chance for edges between two artwork colours (a white outline next to red): a STRONG colour of
    # the pixel's own colour family within 2 px may explain it as a mix with the background
    if foreign.any():
        fy, fx = by[foreign], bx[foreign]
        pf = pb[foreign]
        npf = np.sqrt((pf * pf).sum(1))
        best = np.zeros_like(pf)
        best_n = np.zeros(len(fy), np.float32)
        for oy in range(-2, 3):
            for ox in range(-2, 3):
                yy, xx = np.clip(fy + oy, 0, h - 1), np.clip(fx + ox, 0, w - 1)
                q = rgb[yy, xx].astype(np.float32) - b
                nq = np.sqrt((q * q).sum(1))
                cosq = (q * pf).sum(1) / np.maximum(nq * npf, 1e-6)
                ok = art[yy, xx] & (cosq >= cfg.colour_cos_min) & (nq > best_n) & (nq >= 2 * cfg.ring_max)
                best[ok], best_n[ok] = q[ok], nq[ok]
        fixable = best_n >= npf
        if fixable.any():
            idx = np.nonzero(foreign)[0][fixable]
            fb[idx] = best[fixable]
            bf[idx] = best[fixable] + b
            den[idx] = (best[fixable] ** 2).sum(1)
            proj[idx] = (pb[idx] * fb[idx]).sum(1) / np.maximum(den[idx], 1.0)
            a[idx] = np.clip(proj[idx], 0.0, 1.0)
            foreign[idx] = False
    weak = (np.sqrt(den) < cfg.weak_contrast) | foreign  # cannot un-mix: keep as drawn
    a[weak] = 1.0
    a[a < cfg.alpha_floor] = 0.0
    # unexplained edge pixels that are themselves faint (near the background colour) are the ambiguous kind:
    # compression halos or low-contrast texture. Strong ones (a white outline next to red) are simply another
    # opaque colour of the artwork and are kept as drawn.
    pdist = np.abs(pb).max(axis=1)
    faint_foreign = foreign & (pdist <= cfg.own_colour_faint)
    own_share = float(faint_foreign.sum()) / max(int(band.sum()), 1)
    metrics["edge_own_colour_share"] = round(float(foreign.sum()) / max(int(band.sum()), 1), 4)
    metrics["edge_faint_unexplained_share"] = round(own_share, 4)
    if own_share > cfg.own_colour_max:  # textured / photographic edges or heavy compression halos
        metrics["seconds"] = round(time.perf_counter() - t0, 3)
        return ExtractResult(REFUSED, [R_EDGES_NOT_SEPARABLE], None, decisions[:MAX_LISTED], metrics, bg, conf)
    a8 = np.clip(np.rint(a * 255), 0, 255).astype(np.uint8)
    col = np.where((weak | (a8 == 255))[:, None], p, bf)  # fully opaque: the source RGB, bit for bit
    out[by, bx, :3] = np.clip(np.rint(col), 0, 255).astype(np.uint8)
    out[by, bx, 3] = a8
    # band pixels of the background colour next to the exterior (anti-aliasing that fell under the tolerance)
    # are exterior already; hidden pixels: nearest visible artwork colour
    vis = out[..., 3] > 0
    if (~vis).any() and vis.any():
        _, lab_v = cv2.distanceTransformWithLabels(
            (~vis).astype(np.uint8), cv2.DIST_L2, 3, labelType=cv2.DIST_LABEL_PIXEL
        )
        vy, vx = np.nonzero(vis & (cv2.dilate((~vis).astype(np.uint8), np.ones((11, 11), np.uint8)) > 0))
        idx = np.zeros(int(lab_v.max()) + 1, np.int64)
        idx[lab_v[vy, vx]] = vy * w + vx
        ring_v = (~vis) & (cv2.dilate(vis.astype(np.uint8), np.ones((9, 9), np.uint8)) > 0)  # resampling reach
        hy, hx = np.nonzero(ring_v)
        src = idx[lab_v[hy, hx]]
        out[hy, hx, :3] = out[..., :3].reshape(-1, 3)[src]
    metrics.update(
        {
            "band_px": int(band.sum()),
            "band_unmixed_px": int((~weak).sum()),
            "band_kept_as_drawn_px": int(weak.sum()),
            "band_own_colour_px": int(foreign.sum()),
            "opaque_px": int((out[..., 3] == 255).sum()),
            "seconds": round(time.perf_counter() - t0, 3),
        }
    )
    notes = []
    if decisions:
        notes.append(
            f"{len(decisions)} UNRESOLVED: background-coloured regions enclosed by artwork were KEPT opaque. An "
            "operator decision is required before this result can count as approved as is. Decide "
            "whether each is an intended transparent hole or intentional colour"
        )
    notes.append(
        "artwork in the background colour that touches the exterior is indistinguishable from background "
        "and was removed if present (routing and review must cover it)"
    )
    return ExtractResult(EXTRACTED, [], out, decisions[:MAX_LISTED], metrics, bg, conf, notes)


def apply_suggestions(res: ExtractResult) -> np.ndarray:
    """RGBA with every 'transparent' suggestion applied, FOR COMPARISON ONLY (evaluation sheets). The thin-wall rule
    is NOT approved (founder, 2026-10-30): no production path may call this; a rule may be applied only after
    explicit founder approval (ADR-17)."""
    if res.rgba is None:
        raise ValueError("nothing to apply: the result was refused")
    out = res.rgba.copy()
    bgc = np.asarray(res.background["rgb"], np.int16)
    for dsc in res.decisions:
        if dsc["suggestion"] != "transparent":
            continue
        x, y, ew, eh = dsc["bbox_px"]
        sub = out[y : y + eh, x : x + ew]
        m = (np.abs(sub[..., :3].astype(np.int16) - bgc).max(axis=2) <= res.metrics["tolerance"]) & (sub[..., 3] > 0)
        sub[m, 3] = 0
    return out

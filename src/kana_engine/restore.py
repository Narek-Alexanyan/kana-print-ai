"""J3a: deterministic restoration of damaged flat artwork (T-414, issue #41). EXPERIMENTAL.

Input: an RGBA image of flat artwork with few colours (logos, text, line art), typically after J1 cleaned the
background. The image is low resolution, soft or wavy at the edges, has grey dirt inside solid colour, torn
debris in the gaps, or gaps partly filled. The output is the same artwork at `scale` times the resolution:

1. **Palette.** The few true colours are each cluster's most frequent colour, not the dirty mean. The image is
   refused as not flat when the palette does not cover the solid pixels.
2. **Smear.** Semi-transparent plateaus inside narrow gaps between solid strokes are cleared. A plateau is low
   alpha with a small gradient; a stroke edge has a steep ramp.
3. **Edges.** Each palette colour's coverage is enlarged and smoothed. The smoothing is limited by the
   narrowest stroke and gap. A pixel takes the strongest colour, or background, and the alpha keeps an
   anti-aliased edge about 1 px wide.
4. **Debris.** Small detached pieces lying next to large artwork are removed. Text-like pieces are protected:
   a piece of similar height on the same line close by, or close to such a letter (dots, diacritics,
   punctuation). Isolated decorations far from other artwork are kept.

Holes larger than about 1 source px are never filled, because they may be letter counters. Every change is
reported for a before/after review. All thresholds are PROVISIONAL (`RestoreConfig.version`).
"""

from __future__ import annotations

import hashlib
import json
import time
from dataclasses import asdict, dataclass, field

import cv2
import numpy as np

RESTORED = "RESTORED"
NOT_APPLICABLE = "NOT_APPLICABLE"


@dataclass(frozen=True)
class RestoreConfig:
    version: str = "f3-provisional"
    palette_k: int = 12
    palette_min_share: float = 0.03
    palette_distinct_de: float = 14.0  # a smaller cluster is still a palette colour when this far from all others
    palette_distinct_share: float = 0.002  # ... and at least this share (gold berries, a purple flower)
    palette_merge_de: float = 14.0
    flat_de: float = 20.0  # solid pixels within this of a palette colour ...
    flat_cover: float = 0.85  # ... must be at least this share, else not flat art
    mode_de: float = 6.0  # ... and at least that share must lie this close to their cluster's mode
    sigma_px: float = 0.7  # edge smoothing (source px), capped by the narrowest stroke or gap
    sigma_share: float = 0.45
    sigma_min: float = 0.3
    stroke_alpha: float = 0.75  # solid strokes for the gap zone
    gap_close_px: int = 4  # gap zone: background closed between strokes up to this many source px apart
    smear_alpha: tuple[float, float] = (0.05, 0.8)
    smear_grad: float = 0.12  # alpha change per source px below this = plateau, not an edge
    smear_min_px: int = 30  # ... in patches of at least this many source px
    debris_rel: float = 0.004  # pieces smaller than this share of all artwork ...
    debris_near: float = 3.0  # ... and within this many of their own size of large artwork
    debris_reach_px: float = 5.0  # ... and never further than this many source px from it
    debris_in_gap: float = 0.5  # ... and at least this share of the piece inside a gap between strokes
    rescue_level: float = 0.15  # features a plain enlargement shows at this level ...
    rescue_cover: float = 0.6  # ... and the restoration covers less than this share of, are taken from it
    pinhole_px: float = 1.0  # enclosed holes at most this many source px across (squared area) are filled
    max_pixels: int = 60_000_000

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


DEFAULT = RestoreConfig()


@dataclass
class RestoreResult:
    status: str
    reasons: list[str]
    rgba: np.ndarray | None
    changes: list[dict]
    palette: list[list[int]]
    metrics: dict
    notes: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("rgba")
        return d


def _lab(rgb: np.ndarray) -> np.ndarray:
    """CIE L*a*b* (L 0-100), so colour distances are real Delta E."""
    f = (np.clip(rgb, 0, 255) / 255.0).astype(np.float32)
    return cv2.cvtColor(f.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(rgb.shape).astype(np.float32)


def _bbox(m: np.ndarray) -> list[int]:
    ys, xs = np.nonzero(m)
    return [int(xs.min()), int(ys.min()), int(xs.max() - xs.min() + 1), int(ys.max() - ys.min() + 1)]


def palette(c: np.ndarray, a: np.ndarray, cfg: RestoreConfig = DEFAULT) -> tuple[np.ndarray, float] | None:
    """Clean colours of the solid artwork and a flatness score (>= `flat_cover` means flat). The score is the
    smaller of: the share of solid pixels close to a palette colour, and the share close to their cluster's most
    frequent colour."""
    solid = a >= 0.9
    if solid.sum() < 50:
        return None
    px = c[solid]
    if len(px) > 200_000:
        px = px[np.linspace(0, len(px) - 1, 200_000).astype(np.int64)]
    lab = _lab(px)
    k = min(cfg.palette_k, len(px))
    crit = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 30, 0.5)
    cv2.setRNGSeed(1)
    _, lbl_any, _ = cv2.kmeans(lab, k, None, crit, 2, cv2.KMEANS_PP_CENTERS)  # type: ignore[call-overload]
    lbl = np.asarray(lbl_any).ravel()
    share = np.bincount(lbl, minlength=k) / len(lbl)
    cols: list[np.ndarray | None] = []
    near_mode = 0
    for i in range(k):
        m = lbl == i
        if not m.any():
            cols.append(None)
            continue
        q = (px[m] // 4).astype(np.int64)
        key = q[:, 0] * 4096 + q[:, 1] * 64 + q[:, 2]
        vals, cnt = np.unique(key, return_counts=True)
        top = key == vals[np.argmax(cnt)]
        mode = np.median(px[m][top], axis=0)  # the cluster's most frequent colour
        cols.append(mode)
        near_mode += int((np.sqrt(((lab[m] - _lab(mode[None])[0]) ** 2).sum(-1)) <= cfg.mode_de).sum())
    order = [i for i in np.argsort(share)[::-1] if cols[i] is not None]
    pal: list[np.ndarray] = []
    pal_share: list[float] = []
    for i in order:
        li = _lab(cols[i][None])[0]
        near = [j for j, p in enumerate(pal) if float(np.linalg.norm(_lab(p[None])[0] - li)) < cfg.palette_merge_de]
        if near:
            pal_share[near[0]] += float(share[i])
        elif share[i] >= cfg.palette_min_share or (
            share[i] >= cfg.palette_distinct_share
            and all(float(np.linalg.norm(_lab(p[None])[0] - li)) >= cfg.palette_distinct_de for p in pal)
            and not _is_blend(cols[i], pal)
        ):
            pal.append(cols[i])
            pal_share.append(float(share[i]))
    if not pal:
        return None
    pal_arr = np.array(pal, np.float32)
    plab = _lab(pal_arr[:, None, :])[:, 0, :]
    d = np.sqrt(((lab[:, None, :] - plab[None]) ** 2).sum(-1)).min(axis=1)
    # flat art: most pixels sit near their cluster's most frequent colour; a gradient or a photo spreads evenly
    mode_share = near_mode / len(px)
    return pal_arr, min(float((d <= cfg.flat_de).mean()), mode_share)


def _is_blend(c: np.ndarray, pal: list[np.ndarray], tol: float = 12.0) -> bool:
    """A colour that is a mix of two palette colours (the anti-aliased boundary between them) is not a colour of
    its own."""
    for i in range(len(pal)):
        for j in range(i + 1, len(pal)):
            p, q = pal[i].astype(np.float64), pal[j].astype(np.float64)
            d = q - p
            t = float(np.clip(np.dot(c - p, d) / max(float(np.dot(d, d)), 1e-6), 0.0, 1.0))
            if 0.05 < t < 0.95 and float(np.abs(c - (p + t * d)).max()) <= tol:
                return True
    return False


def _half_widths(mask: np.ndarray) -> float:
    """Typical half-width (10th percentile over the medial ridge) of the True regions."""
    if mask.sum() < 20:
        return 99.0
    dt = cv2.distanceTransform(mask.astype(np.uint8), cv2.DIST_L2, 5)
    ridge = (dt >= cv2.dilate(dt, np.ones((3, 3), np.uint8)) - 1e-6) & (dt >= 0.9)
    return float(np.percentile(dt[ridge], 10)) if ridge.any() else 99.0


def _text_like(st: np.ndarray, cent: np.ndarray, lab: np.ndarray, ids: np.ndarray, pool: set[int]) -> set[int]:
    """Pieces in `ids` that look like text: a neighbour from `pool` of similar height on the same line close
    by, then anything close to such a letter (dots, diacritics, punctuation)."""
    h, w = lab.shape

    def neighbours(i: int, r: float) -> set[int]:
        x, y, ww, hh = (int(v) for v in st[i, :4])
        rr = int(np.ceil(r))
        y0, y1, x0, x1 = max(0, y - rr), min(h, y + hh + rr), max(0, x - rr), min(w, x + ww + rr)
        win = lab[y0:y1, x0:x1]
        k = 2 * rr + 1
        near = cv2.dilate((win == i).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
        return {int(j) for j in np.unique(win[near])} - {0, i}

    letters: set[int] = set()
    for i in ids:
        hi = float(st[i, cv2.CC_STAT_HEIGHT])
        for j in neighbours(int(i), max(3.0, 1.0 * hi)) & pool:
            hj = float(st[j, cv2.CC_STAT_HEIGHT])
            if 0.33 <= hj / max(hi, 1.0) <= 3.0 and abs(cent[i, 1] - cent[j, 1]) <= 0.6 * max(hi, hj):
                letters.add(int(i))
                break
    out = set(letters)
    idset = {int(i) for i in ids}
    for j in letters:  # dots, diacritics and punctuation: within a letter height of a letter
        out |= neighbours(j, max(3.0, 1.0 * float(st[j, cv2.CC_STAT_HEIGHT]))) & idset
    return out


def restore(rgba: np.ndarray, *, scale: int, cfg: RestoreConfig = DEFAULT) -> RestoreResult:
    if rgba.ndim != 3 or rgba.shape[2] != 4 or rgba.dtype != np.uint8:
        raise ValueError(f"restore: input must be HxWx4 uint8 (RGBA), got {rgba.shape} {rgba.dtype}")
    if scale < 1 or rgba.shape[0] * rgba.shape[1] * scale * scale > cfg.max_pixels:
        raise ValueError(f"restore: scale {scale} gives more than {cfg.max_pixels} output pixels")
    t0 = time.perf_counter()
    conf = {"version": cfg.version, "sha256": cfg.sha256(), "provisional": True}
    c = rgba[..., :3].astype(np.float32)
    a = rgba[..., 3].astype(np.float32) / 255.0
    h, w = a.shape
    pal = palette(c, a, cfg)
    if pal is None or pal[1] < cfg.flat_cover:
        cover = None if pal is None else round(pal[1], 3)
        return RestoreResult(
            NOT_APPLICABLE,
            ["J3A_NOT_FLAT_ART"],
            None,
            [],
            [],
            {"palette_cover": cover},
            ["not flat artwork (gradients, photo or too many colours): J3a does not apply"],
            conf,
        )
    colours, cover = pal
    changes: list[dict] = []
    notes: list[str] = []
    # 2. smear: semi-transparent plateaus inside narrow gaps between solid strokes
    strokes = (a >= cfg.stroke_alpha).astype(np.uint8)
    k = 2 * cfg.gap_close_px + 1
    zone = cv2.morphologyEx(strokes, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
    zone &= strokes == 0
    gy, gx = np.gradient(cv2.GaussianBlur(a, (0, 0), 0.7))
    flat = np.hypot(gx, gy) < cfg.smear_grad
    smear = zone & flat & (a > cfg.smear_alpha[0]) & (a < cfg.smear_alpha[1])
    if smear.any():  # only patches: the strokes of small text are thin semi-transparent plateaus too
        _ns, lab_s, st_s, _ = cv2.connectedComponentsWithStats(smear.astype(np.uint8), connectivity=8)
        patch = st_s[:, cv2.CC_STAT_AREA] >= cfg.smear_min_px
        patch[0] = False
        smear = patch[lab_s.astype(np.int32)]
    if smear.any():
        a = np.where(smear, 0.0, a).astype(np.float32)
        changes.append(
            {
                "id": f"C{len(changes) + 1}",
                "kind": "gap_smear_cleared",
                "area_px": int(smear.sum() * scale * scale),
                "bbox_px": [v * scale for v in _bbox(smear)],
            }
        )
    # 3. edges: label per pixel, smoothed coverage per label at the target resolution
    plab = _lab(colours[:, None, :])[:, 0, :]
    lab_img = _lab(c)
    dist = np.stack([np.sqrt(((lab_img - p) ** 2).sum(-1)) for p in plab], axis=0)
    label = np.argmin(dist, axis=0)
    # edge pixels mix the artwork with what was behind it, so their own colour can match the wrong palette
    # colour (a white stroke's edge over black reads as brown): they take the label of the nearest solid pixel
    solid_px = a >= 0.9
    if solid_px.any() and (~solid_px).any():
        _, nearest = cv2.distanceTransformWithLabels(
            (~solid_px).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
        )
        lut = np.zeros(int(nearest.max()) + 1, np.int64)
        lut[nearest[solid_px]] = label[solid_px]
        label = np.where(solid_px, label, lut[nearest])
    half = min(_half_widths(a >= 0.5), _half_widths(a < 0.5))
    sigma = float(np.clip(cfg.sigma_share * half, cfg.sigma_min, cfg.sigma_px))
    size = (w * scale, h * scale)

    def field_up(cov: np.ndarray) -> np.ndarray:
        up = cv2.resize(cov.astype(np.float32), size, interpolation=cv2.INTER_CUBIC)
        return cv2.GaussianBlur(up, (0, 0), sigma * scale)

    f_bg = field_up(1.0 - a)
    f_art = [field_up(a * (label == i)) for i in range(len(colours))]
    best = np.argmax(np.stack(f_art, axis=0), axis=0)
    # alpha: signed distance to the 0.5 level, in target px, gives a ~1 px anti-aliased ramp. Smoothing can
    # erase a thin feature (a hairline or a small letter after reduction) that a plain cubic enlargement keeps:
    # such features (mostly uncovered by the restoration) are taken from the plain enlargement, soft values
    # included, so the restoration does not lose what the input still shows.
    g = 1.0 - f_bg
    gy2, gx2 = np.gradient(g)
    grad = np.maximum(np.hypot(gx2, gy2), 1e-4)
    alpha = np.clip(0.5 + (g - 0.5) / grad, 0.0, 1.0)
    plain = np.clip(cv2.resize(a, size, interpolation=cv2.INTER_CUBIC), 0.0, 1.0)
    nb, lab_plain, st_plain, _ = cv2.connectedComponentsWithStats(
        (plain >= cfg.rescue_level).astype(np.uint8), connectivity=8
    )
    lab_plain = lab_plain.astype(np.int32)
    covered = np.bincount(lab_plain[alpha >= 0.5], minlength=nb) / np.maximum(st_plain[:, cv2.CC_STAT_AREA], 1)
    lost = covered < cfg.rescue_cover
    lost[0] = False
    rescued = int(lost.sum())
    if rescued:
        lm = lost[lab_plain]
        lm = cv2.dilate(lm.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        alpha = np.where(lm, np.maximum(alpha, plain), alpha)
    # the same for enclosed gaps: a narrow transparent gap that the plain enlargement keeps open (a thin ring
    # between two strokes) but smoothing closed is reopened from the plain enlargement
    ng, lab_gap, st_gap, _ = cv2.connectedComponentsWithStats((plain < 0.5).astype(np.uint8), connectivity=4)
    lab_gap = lab_gap.astype(np.int32)
    border = np.zeros(ng, bool)
    border[np.unique(np.concatenate([lab_gap[0], lab_gap[-1], lab_gap[:, 0], lab_gap[:, -1]]))] = True
    closed = np.bincount(lab_gap[alpha >= 0.5], minlength=ng) / np.maximum(st_gap[:, cv2.CC_STAT_AREA], 1)
    reopen = (closed > 1.0 - cfg.rescue_cover) & ~border
    reopen[0] = False
    reopened = int(reopen.sum())
    if reopened:
        gm = cv2.dilate(reopen[lab_gap].astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
        alpha = np.where(gm, np.minimum(alpha, plain), alpha)
    alpha[g < 0.02] = 0.0
    alpha[g > 0.98] = 1.0
    # 4. debris: small detached pieces next to large artwork, unless text-like
    solid_t = (alpha >= 0.5).astype(np.uint8)
    n, lab_any, st, cent = cv2.connectedComponentsWithStats(solid_t, connectivity=8)
    lab_t = lab_any.astype(np.int32)
    area = st[:, cv2.CC_STAT_AREA].astype(np.float64)
    total = float(area[1:].sum()) if n > 1 else 0.0
    small = np.nonzero((area < cfg.debris_rel * total) & (np.arange(n) > 0))[0]
    removed = 0
    if len(small):
        big = np.zeros(n, bool)
        big[1:] = area[1:] >= cfg.debris_rel * total
        dist_big = cv2.distanceTransform((~big[lab_t]).astype(np.uint8), cv2.DIST_L2, 5) if big.any() else None
        # neighbours that make a piece a letter: any component except the main shapes (>= 10% of the artwork)
        pool = {int(i) for i in range(1, n) if area[i] < 0.1 * total}
        text = _text_like(st, cent, lab_t, small, pool)
        # debris lies in the gaps between strokes; small pieces outside the artwork's outline (paint splatter,
        # sparkles, dots around a brush stroke) are part of the design and are kept
        k = 2 * int(cfg.debris_reach_px * scale) + 1
        big_m = big[lab_t].astype(np.uint8)
        gap_zone = cv2.morphologyEx(big_m, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
        gap_zone &= big_m == 0
        drop = np.zeros(n, bool)
        for i in small:
            if int(i) in text or dist_big is None:
                continue
            piece = lab_t == i
            if float(gap_zone[piece].mean()) < cfg.debris_in_gap:
                continue
            size_i = float(max(st[i, cv2.CC_STAT_WIDTH], st[i, cv2.CC_STAT_HEIGHT]))
            if float(dist_big[piece].min()) <= min(cfg.debris_near * size_i, cfg.debris_reach_px * scale):
                drop[i] = True
                changes.append(
                    {
                        "id": f"C{len(changes) + 1}",
                        "kind": "debris_removed",
                        "bbox_px": [int(v) for v in st[i, :4]],
                        "area_px": int(area[i]),
                    }
                )
                removed += 1
        if drop.any():
            gone = cv2.dilate(drop[lab_t].astype(np.uint8), np.ones((3, 3), np.uint8)) > 0
            alpha[gone & ~big[lab_t] & (lab_t == 0) | drop[lab_t]] = 0.0
    # pinholes: enclosed transparent spots smaller than `pinhole_px` source px across are dirt, not counters (a
    # letter counter that small would not print); larger holes are never filled
    holes = (alpha < 0.5).astype(np.uint8)
    nh, lab_h, st_h, _ = cv2.connectedComponentsWithStats(holes, connectivity=4)
    border = np.zeros(nh, bool)
    border[np.unique(np.concatenate([lab_h[0], lab_h[-1], lab_h[:, 0], lab_h[:, -1]]))] = True
    tiny_hole = (st_h[:, cv2.CC_STAT_AREA] <= (cfg.pinhole_px * scale) ** 2) & ~border
    tiny_hole[0] = False
    pinholes = int(tiny_hole.sum())
    if pinholes:
        alpha = np.where(tiny_hole[lab_h.astype(np.int32)], 1.0, alpha)
        changes.append({"id": f"C{len(changes) + 1}", "kind": "pinholes_filled", "count": pinholes})
    col = colours[best]
    out = np.dstack([np.rint(col), np.rint(alpha * 255.0)]).clip(0, 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    flat_changed = float((dist.min(axis=0)[a >= 0.5] > 12).mean()) if (a >= 0.5).any() else 0.0
    changes.append(
        {
            "id": f"C{len(changes) + 1}",
            "kind": "colours_flattened",
            "palette": [[round(float(v)) for v in p] for p in colours],
            "share_of_artwork_recoloured": round(flat_changed, 4),
        }
    )
    changes.append(
        {"id": f"C{len(changes) + 1}", "kind": "edges_rebuilt", "scale": scale, "smoothing_px": round(sigma, 3)}
    )
    metrics = {
        "palette_cover": round(cover, 4),
        "half_width_px": round(half, 2),
        "sigma_px": round(sigma, 3),
        "debris_removed": removed,
        "thin_rescued": rescued,
        "gaps_reopened": reopened,
        "seconds": round(time.perf_counter() - t0, 3),
    }
    return RestoreResult(
        RESTORED, [], out, changes, [[round(float(v)) for v in p] for p in colours], metrics, notes, conf
    )

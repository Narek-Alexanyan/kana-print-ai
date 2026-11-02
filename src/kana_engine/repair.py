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
    version: str = "r2-provisional"
    opaque: float = 0.98  # alpha at or above this counts as opaque
    # checkerboard
    checker_frame_px: int = 6
    checker_tol: int = 6
    checker_frame_share: float = 0.9
    checker_cell_min: int = 4
    checker_cell_max: int = 64
    checker_local_share: float = 0.5  # both tile colours matched in at least this share nearby
    gen_checker_neutral: float = 14.0  # generated board: frame pixels are greys (channel spread at most this)
    gen_checker_min_step: float = 15.0  # ... with two tile levels at least this far apart
    gen_checker_tol: float = 10.0  # ... and board pixels within this of the segment between the tile colours
    # old background colour
    bg_quant: int = 8
    bg_low_alpha: tuple[float, float] = (0.02, 0.9)
    bg_min_px: int = 150
    bg_semi_share_min: float = 0.5  # B-coloured pixels at the artwork edge must be mostly below the solid level
    bg_band_min_px: float = 1.5  # left-over background is at least this wide (a tinted 1-px edge is not)
    bg_band_max_px: float = 10.0  # ... and at most this wide (a glow is wider)
    # fragments, halo, fringe
    bg_tol: float = 12.0  # colour within this max-channel distance of B is background-coloured
    core_alpha: float = 0.5
    edge_reach_px: float = 9.0  # un-mixing applies only this close to the transparent area
    colour_reach_px: float = 12.0  # nearest solid artwork colour searched this far
    min_sep: float = 40.0  # F and B must differ by at least this to un-mix
    resid_frac: float = 0.35
    fragment_solid: float = 0.95
    fragment_tiny_px: int = 6
    fragment_min_count: int = 3
    fragment_faint: float = 0.6  # without a halo, only pieces whose own solid level is below this
    # hardening
    interior_px: float = 3.0
    harden_below: float = 0.95  # interior level below this is treated as semi-transparent artwork
    harden_min_level: float = 0.3
    soft_ramp_px: float = 4.0  # ramp longer than this = intentional soft content
    min_component_px: int = 20
    global_level_spread: float = 0.12  # hardened components agreeing within this share one level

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


def _purest_colour(
    colour: np.ndarray, src: np.ndarray, away: np.ndarray, steps: int, reach: float
) -> tuple[np.ndarray, np.ndarray]:
    """For every pixel, the colour of the src pixel within `steps` px that differs most from `away` (the least
    background-contaminated colour nearby: thin strokes are tinted all the way through, so the nearest pixel is
    not enough). Pixels with no src within `steps` px fall back to the nearest src pixel within `reach` px.
    Returns the colour and whether one was found. One max filter on a key packing score and colour (exact in
    float64)."""
    rgb8 = np.clip(np.rint(colour), 0, 255).astype(np.int64)
    score = np.clip(np.rint(_maxdist(colour, away)), 0, 255).astype(np.int64) + 1
    key = np.where(src, (score << 24) | (rgb8[..., 0] << 16) | (rgb8[..., 1] << 8) | rgb8[..., 2], 0)
    k = 2 * steps + 1
    mx = cv2.dilate(key.astype(np.float64), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))).astype(np.int64)
    found = mx > 0
    best = np.stack([(mx >> 16) & 255, (mx >> 8) & 255, mx & 255], axis=-1).astype(np.float32)
    near, dist = _nearest_colour(colour, src)
    best = np.where(found[..., None], best, near)
    return best, found | (dist <= reach)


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
    src = ~bg & ~match
    f, has_f = _purest_colour(c, src, pat, 3, cfg.colour_reach_px)
    band = ~bg & (dist_bg <= chk["cell"])
    sep = _maxdist(f, pat)
    ok = band & (sep >= cfg.min_sep) & has_f
    m = _mix(c, f, pat)
    a[ok] = m[ok]
    newc = c.copy()
    newc[ok] = f[ok]
    plain = band & ~ok & match  # tile-coloured pixels next to the background without usable F
    a[plain] = 0.0
    cause = np.zeros(a.shape, np.uint8)
    cause[(a < 0.99)] = 1
    return newc, a, cause


def detect_generated_checker(rgb: np.ndarray, cfg: RepairConfig = DEFAULT) -> dict | None:
    """A checkerboard drawn by an image generator: two grey tile colours that vary from tile to tile, with
    blended seams and distortions, so no exact pattern fits. Detected from the frame: almost every frame pixel
    is a neutral grey on the segment between a darker and a lighter tile colour, and the top row alternates."""
    k = cfg.checker_frame_px
    frame = np.concatenate(
        [rgb[:k].reshape(-1, 3), rgb[-k:].reshape(-1, 3), rgb[:, :k].reshape(-1, 3), rgb[:, -k:].reshape(-1, 3)]
    ).astype(np.float32)
    if float(((frame.max(axis=1) - frame.min(axis=1)) <= cfg.gen_checker_neutral).mean()) < 0.95:
        return None
    lum = frame.mean(axis=1)
    lo_v, hi_v = np.percentile(lum, 10), np.percentile(lum, 90)
    if hi_v - lo_v < cfg.gen_checker_min_step:
        return None
    mid = (lo_v + hi_v) / 2
    lo = np.median(frame[lum < mid], axis=0)
    hi = np.median(frame[lum >= mid], axis=0)
    t, perp = _segment(frame, lo, hi)
    share = float(((perp <= cfg.gen_checker_tol) & (t >= -0.4) & (t <= 1.4)).mean())
    row = rgb[0].astype(np.float32).mean(axis=1) >= mid
    switches = int((row[1:] != row[:-1]).sum())
    if share < 0.95 or switches < rgb.shape[1] / cfg.checker_cell_max:
        return None
    return {
        "dark": [round(float(v)) for v in lo],
        "light": [round(float(v)) for v in hi],
        "frame_share": round(share, 4),
        "top_row_switches": switches,
        "kind": "generated",
    }


def _segment(c: np.ndarray, lo: np.ndarray, hi: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Position t along the segment lo->hi (0 at lo, 1 at hi) and the distance from its line."""
    d = hi - lo
    t = ((c - lo) * d).sum(axis=-1) / max(float((d * d).sum()), 1e-6)
    perp = np.abs(c - (lo + t[..., None] * d)).max(axis=-1)
    return t, perp


def _remove_generated_checker(
    rgb: np.ndarray, chk: dict, cfg: RepairConfig
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Board = grey pixels between the dark tile level and a cut placed in the emptiest luminance band above the
    light tiles (generated boards have lighter and darker tiles than the frame shows). Artwork edges next to the
    board are un-mixed against the local tile colour, so the anti-aliased edge is kept. Artwork whose colour lies
    in the tile greys cannot be told from the board."""
    c = rgb.astype(np.float32)
    lo, hi = np.asarray(chk["dark"], np.float32), np.asarray(chk["light"], np.float32)
    lum = c.mean(axis=-1)
    grey = (c.max(axis=-1) - c.min(axis=-1)) <= cfg.gen_checker_neutral
    lo_l, hi_l = float(lo.mean()), float(hi.mean())
    hist, edges = np.histogram(lum[grey], bins=64, range=(0, 256))
    sm = np.convolve(hist, np.ones(3) / 3, mode="same")
    i0, i1 = int((hi_l + 6) // 4), int(min(250.0, hi_l + 60) // 4)
    cut = float(edges[i0 + int(np.argmin(sm[i0:i1]))] + 2) if i1 > i0 else hi_l + 15
    board = grey & (lum >= lo_l - 20) & (lum < cut)
    n, lab_any, st, _ = cv2.connectedComponentsWithStats((~board).astype(np.uint8), connectivity=8)
    lab = lab_any.astype(np.int32)
    tiny = st[:, cv2.CC_STAT_AREA] <= cfg.fragment_tiny_px
    tiny[0] = False
    board |= tiny[lab]
    art = ~board
    near_art = cv2.dilate(art.astype(np.uint8), np.ones((5, 5), np.uint8)) > 0
    clean_board = board & ~near_art  # tile colour sampled away from artwork edges
    local, _ = _nearest_colour(c, clean_board)
    f, has_f = _purest_colour(c, art & (_dist_to(board) > 1.0), local, 4, cfg.colour_reach_px)
    edge = near_art & (_dist_to(art) <= 2.0) | (art & (_dist_to(board) <= 2.0))
    ok = edge & has_f & (_maxdist(f, local) >= cfg.min_sep)
    a = np.where(board, 0.0, 1.0).astype(np.float32)
    m = _mix(c, f, local)
    a[ok] = m[ok]
    newc = np.where(ok[..., None], f, c)
    cause = np.zeros(a.shape, np.uint8)
    cause[a < 0.99] = 1
    chk["cut_luminance"] = round(cut, 1)
    del n
    return newc, a, cause


def _mix(c: np.ndarray, f: np.ndarray, b: np.ndarray) -> np.ndarray:
    """Share m of F in c = m*F + (1-m)*B (least squares, clipped)."""
    fb = f - b
    den = (fb * fb).sum(axis=-1)
    m = ((c - b) * fb).sum(axis=-1) / np.maximum(den, 1e-6)
    return np.clip(m, 0.0, 1.0)


def _components(a: np.ndarray) -> tuple[int, np.ndarray, np.ndarray]:
    n, lab_any, st, _ = cv2.connectedComponentsWithStats((a > 0.02).astype(np.uint8), connectivity=8)
    return n, lab_any.astype(np.int32), st


def _component_level(a: np.ndarray, lab: np.ndarray, n: int, q: float = 0.95) -> np.ndarray:
    """Per component: the q-quantile of its alpha (its 'solid' level; below 1 for semi-transparent art)."""
    sel = lab.ravel() > 0
    lv, va = lab.ravel()[sel], a.ravel()[sel]
    o = np.lexsort((va, lv))
    lv, va = lv[o], va[o]
    ids = np.arange(n)
    start, end = np.searchsorted(lv, ids), np.searchsorted(lv, ids, side="right")
    cnt = end - start
    out = np.zeros(n, np.float32)
    has = cnt > 0
    out[has] = va[(start + np.floor(q * (cnt - 1)).astype(np.int64))[has]]
    return out


def estimate_old_background(c: np.ndarray, a: np.ndarray, cfg: RepairConfig = DEFAULT) -> dict | None:
    """Colour B of background left around the cut, or None (a clean cut: nothing is removed).

    Evidence: the outermost pixels of real artwork components (which also hold solid pixels of another colour)
    are mostly one colour B, below the component's own solid level, and B-coloured pixels form a band at least
    `bg_band_min_px` wide (left-over background has width; a tinted anti-aliased edge does not). Near the edge,
    B-coloured pixels must be mostly below the solid level (an intended outline in colour B is solid)."""
    trans = a <= 0.02
    d0 = _dist_to(trans)
    n, lab, _ = _components(a)
    lvl = _component_level(a, lab, n)[lab]
    rel_solid = (a >= 0.85 * lvl) & (a > 0.02)
    ring = (a > 0.02) & (d0 <= 1.5) & ~rel_solid
    if int(ring.sum()) < cfg.bg_min_px:
        return None
    qc = (c // cfg.bg_quant).astype(np.int32)
    key = qc[..., 0] * 65536 + qc[..., 1] * 256 + qc[..., 2]
    rk, rcount = np.unique(key[ring], return_counts=True)
    for i in np.argsort(rcount)[::-1][:6]:
        if rcount[i] < cfg.bg_min_px:
            break
        b = np.median(c[ring & (key == rk[i])], axis=0)
        near_b = _maxdist(c, b) <= cfg.bg_tol
        art_px = rel_solid & ~near_b & (a >= 0.3)
        art_comp = np.bincount(lab[art_px], minlength=n) > 0
        art_comp[0] = False
        ring_art = ring & art_comp[lab]
        evidence = ring_art & near_b
        if int(evidence.sum()) < cfg.bg_min_px or evidence.sum() < 0.4 * ring_art.sum():
            continue
        width = float(np.median(_dist_to(art_px)[evidence]))
        if width < cfg.bg_band_min_px or width > cfg.bg_band_max_px:
            continue  # too thin: a tinted edge; too wide: a glow or shadow, which may be intended
        band = near_b & (d0 <= cfg.edge_reach_px) & (a > 0.02) & art_comp[lab]
        semi_share = float((band & ~rel_solid).sum()) / max(int(band.sum()), 1)
        if semi_share >= cfg.bg_semi_share_min:
            return {
                "rgb": [round(float(v)) for v in b],
                "evidence_px": int(evidence.sum()),
                "band_px": round(width, 2),
                "semi_share": round(semi_share, 4),
            }
    return None


def _text_like(lab: np.ndarray, st: np.ndarray, ids: np.ndarray) -> set[int]:
    """Candidate pieces that look like text, not left-over background: a piece with another candidate piece of
    similar size close by (letters of one word, same colour group), and then any candidate close to such a
    letter (dots, diacritics, punctuation). Left-over blobs are scattered, so they rarely qualify; a blob next to
    a letter of another colour does not count."""
    if len(ids) == 0:
        return set()
    pool = {int(i) for i in ids}
    area = st[:, cv2.CC_STAT_AREA].astype(np.float64)
    h, w = lab.shape

    def neighbours(i: int, r: float) -> np.ndarray:
        x, y, ww, hh = (int(v) for v in st[i, :4])
        rr = int(np.ceil(r))
        y0, y1, x0, x1 = max(0, y - rr), min(h, y + hh + rr), max(0, x - rr), min(w, x + ww + rr)
        win = lab[y0:y1, x0:x1]
        k = 2 * rr + 1
        near = cv2.dilate((win == i).astype(np.uint8), cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (k, k))) > 0
        found = np.unique(win[near])
        return found[(found != 0) & (found != i)]

    protected: set[int] = set()
    for i in ids:
        r = max(3.0, 0.6 * float(st[i, cv2.CC_STAT_HEIGHT]))
        nb = [int(j) for j in neighbours(int(i), r) if int(j) in pool]
        if any(0.2 <= area[j] / max(area[i], 1.0) <= 5.0 for j in nb):
            protected.add(int(i))
    for i in ids:
        if int(i) in protected:
            continue
        for j in protected:
            r = max(3.0, 0.6 * float(st[j, cv2.CC_STAT_HEIGHT]))
            if int(i) in set(neighbours(j, r).tolist()):
                protected.add(int(i))
                break
    return protected


def _fragment_colour(c: np.ndarray, a: np.ndarray, cfg: RepairConfig = DEFAULT) -> dict | None:
    """Without a halo: at least `fragment_min_count` faint detached pieces (each under 2% of the opaque area) in
    one colour that is rare in the large artwork components are taken as left-over background."""
    n, lab, st = _components(a)
    if n <= 2:
        return None
    area = st[:, cv2.CC_STAT_AREA].astype(np.float64)
    asum = np.bincount(lab.ravel(), weights=a.ravel(), minlength=n)
    big = area >= 0.02 * float(area[1:].sum())
    big[0] = False
    if not big.any():
        return None
    lvl = _component_level(a, lab, n)
    big_level = float(np.median(lvl[big]))  # semi-transparent artwork: pieces are faint only relative to it
    if big_level < cfg.fragment_solid:
        return None  # semi-transparent main artwork: faint pieces cannot be told from thin artwork
    faint = lvl < cfg.fragment_faint  # the piece's own solid level (thin text reaches near 1 at stroke centres)
    piece = ~big & faint & (area > cfg.fragment_tiny_px)
    piece[0] = False
    ids = np.nonzero(piece)[0]
    ids = np.array([i for i in ids if int(i) not in _text_like(lab, st, ids)], np.int64)
    if len(ids) < cfg.fragment_min_count:
        return None
    col = (
        np.stack([np.bincount(lab.ravel(), weights=(a * c[..., k]).ravel(), minlength=n) for k in range(3)], axis=1)
        / np.maximum(asum, 1e-6)[:, None]
    )
    med = np.median(col[ids], axis=0)
    agree = ids[np.abs(col[ids] - med).max(axis=1) <= cfg.bg_tol]
    if len(agree) < cfg.fragment_min_count:
        return None
    in_big = big[lab] & (a >= 0.5)
    share = float((in_big & (_maxdist(c, med) <= cfg.bg_tol)).sum()) / max(int(in_big.sum()), 1)
    if share > 0.02:
        return None
    return {"rgb": [round(float(v)) for v in med], "pieces": len(agree), "share_in_artwork": round(share, 4)}


def _remove_fragments(
    c: np.ndarray, a: np.ndarray, b: np.ndarray, cfg: RepairConfig, cause: np.ndarray, decisions: list[dict]
) -> np.ndarray:
    """Detached pieces in B's colour without solid artwork: removed when faint or tiny, else listed."""
    bgcol = _maxdist(c, b) <= cfg.bg_tol
    n, lab, st = _components(a)
    lvl = _component_level(a, lab, n)
    art = (a >= 0.85 * lvl[lab]) & (a >= 0.3) & ~bgcol
    has_art = np.bincount(lab[art], minlength=n) > 0
    asum = np.bincount(lab.ravel(), weights=a.ravel(), minlength=n)
    bgsum = np.bincount(lab.ravel(), weights=(a * bgcol).ravel(), minlength=n)
    area = st[:, cv2.CC_STAT_AREA]
    bgshare = bgsum / np.maximum(asum, 1e-6)
    lvl = _component_level(a, lab, n)
    frag = np.zeros(n, bool)
    cand = np.array([i for i in range(1, n) if not has_art[i] and bgshare[i] >= 0.8], np.int64)
    text = _text_like(lab, st, cand)
    for i in cand:
        if int(i) in text:
            continue
        if lvl[i] < cfg.fragment_solid or area[i] <= cfg.fragment_tiny_px:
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
    if text:
        tm = np.isin(lab, list(text))
        decisions.append(
            {
                "id": f"D{len(decisions) + 1}",
                "kind": "background_coloured_text_like_pieces",
                "bbox_px": _bbox(tm),
                "area_px": int(tm.sum()),
                "pieces": len(text),
                "kept": True,
                "question": "text in the background colour, or left-over background? (kept)",
            }
        )
    fm = frag[lab]
    out = a.copy()
    out[fm] = 0.0
    cause[fm] = 2
    return out


def _unmix(
    c: np.ndarray, a: np.ndarray, b: np.ndarray, cfg: RepairConfig, cause: np.ndarray
) -> tuple[np.ndarray, np.ndarray]:
    """Halo and fringe. Each pixel near the transparent area is split between the nearest solid artwork colour
    F and B. A pixel below opaque loses B's share of its alpha, and its colour becomes F. Opaque pixels on the
    outermost 2 px are only recoloured, and opaque pixels deeper inside are never changed. Semi-transparent
    B-coloured pixels away from any artwork colour are removed."""
    bgcol = _maxdist(c, b) <= cfg.bg_tol
    d0 = _dist_to(a <= 0.02)
    n, lab, st = _components(a)
    rel_solid = a >= 0.85 * _component_level(a, lab, n)[lab]
    src = rel_solid & (a >= 0.3) & ~bgcol
    f, has_f = _purest_colour(c, src, np.broadcast_to(b, c.shape), 3, cfg.colour_reach_px)
    semi = (a > 0.02) & (a < cfg.opaque) & ((d0 <= cfg.edge_reach_px) | bgcol)
    solid_edge = (a >= cfg.opaque) & (d0 <= 2.0)
    cand = semi | solid_edge
    sep = _maxdist(f, b)
    m = _mix(c, f, np.broadcast_to(b, c.shape))
    resid = _maxdist(c, b + m[..., None] * (f - b))
    ok = cand & has_f & (sep >= cfg.min_sep) & (resid <= cfg.resid_frac * sep)
    # solid pieces in colour B that stand apart from the main artwork (a white caption under a logo cut from
    # white) keep all their pixels, anti-aliased edge included: they may be text, not left-over background
    has_art = np.bincount(lab[rel_solid & (a >= 0.3) & ~bgcol], minlength=n) > 0
    has_art[0] = False
    comp_lvl = _component_level(a, lab, n)
    apart = np.nonzero(~has_art)[0]
    apart = apart[apart > 0]
    keep = np.zeros(n, bool)
    keep[apart[comp_lvl[apart] >= cfg.fragment_solid]] = True
    keep[list(_text_like(lab, st, apart))] = True
    protect = keep[lab]
    ok &= ~protect
    a_new = np.where(ok & semi, a * m, a)
    far_bg = semi & ~ok & bgcol & ~has_f & ~protect
    a_new[far_bg] = 0.0
    recolour = ok & (m > 0.02) & (semi | ~bgcol)  # a solid pixel in pure B colour may be artwork
    c_new = np.where(recolour[..., None], f, c)
    ch = (np.abs(a_new - a) > 0.02) | (np.abs(c_new - c).max(axis=-1) > 2)
    cause[ch & (cause == 0)] = 3
    return c_new, a_new


def _harden(a: np.ndarray, cfg: RepairConfig, cause: np.ndarray, decisions: list[dict]) -> np.ndarray:
    """Semi-transparent artwork with a hard edge is scaled back to full opacity (anti-aliasing kept); soft
    content (long ramp: glow, shadow, feathering) is kept and listed. When at least 3 components share one level,
    small components without an interior (fine text) are scaled by that level too."""
    d0 = _dist_to(a <= 0.02)
    n, lab, st = _components(a)
    peak95 = _component_level(a, lab, n)
    level = np.ones(n, np.float32)
    harden = np.zeros(n, bool)
    peaks = np.full(n, np.nan, np.float32)
    soft = np.zeros(n, bool)
    for i in range(1, n):
        if st[i, cv2.CC_STAT_AREA] < cfg.min_component_px:
            continue
        x, y, ww, hh = (int(v) for v in st[i, :4])
        sl = (slice(y, y + hh), slice(x, x + ww))
        comp = lab[sl] == i
        ai, di = a[sl][comp], d0[sl][comp]
        reach = min(cfg.interior_px, 0.6 * float(di.max()))  # thin strokes: their own thickest part
        if reach < 1.0:
            continue
        interior = di >= reach
        if interior.sum() < 4:
            continue
        lv = float(np.percentile(ai[interior], 10))
        peak = float(np.percentile(ai[interior], 90))
        peaks[i] = peak
        if peak >= cfg.harden_below or lv < cfg.harden_min_level:
            continue
        ramp = (ai > 0.05) & (ai < 0.8 * lv)
        ramp_w = float(np.percentile(di[ramp], 90)) if ramp.any() else 0.0
        if ramp_w > cfg.soft_ramp_px or (peak - lv) > 0.25:
            soft[i] = True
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
    # the whole image semi-transparent (nothing reaches opaque): when the components' peaks agree, that one level
    # applies everywhere, including thin strokes whose own interior is mostly anti-aliasing. Never used when
    # some artwork is opaque, so the anti-aliased edges of clean fine text are not thickened.
    vis = a > 0.02
    pk = peaks[~np.isnan(peaks) & ~soft]
    if vis.any() and len(pk) >= 3 and float(np.percentile(a[vis], 99.9)) < cfg.harden_below:
        g = float(np.median(pk))
        if (np.abs(pk - g) <= cfg.global_level_spread / 2).sum() >= 0.6 * len(pk) and g >= cfg.harden_min_level:
            rest = ~soft & (peak95 > 0.02)
            rest[0] = False
            harden |= rest
            level[rest] = g
    hm = harden[lab]
    if not hm.any():
        return a
    cause[hm & (cause == 0)] = 4
    return np.where(hm, np.clip(a / level[lab], 0.0, 1.0), a)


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
        gen = detect_generated_checker(rgba[..., :3], cfg) if chk is None else None
        if chk is None and gen is not None:
            c, a, cause = _remove_generated_checker(rgba[..., :3], gen, cfg)
            metrics["checkerboard"] = gen
            reasons.append("J1_FAKE_TRANSPARENCY_GENERATED")
            notes.append("checkerboard drawn by an image generator: artwork in the tile greys cannot be separated")
        elif chk is None:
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
        else:
            c, a, cause = _remove_checker(rgba[..., :3], chk, cfg)
            metrics["checkerboard"] = {k: v for k, v in chk.items() if not k.startswith("_")}
            reasons.append("J1_FAKE_TRANSPARENCY")
    else:
        bgc = estimate_old_background(c, a, cfg)
        metrics["old_background"] = bgc
        if bgc is not None:
            b = np.asarray(bgc["rgb"], np.float32)
            a = _remove_fragments(c, a, b, cfg, cause, decisions)
            for _ in range(2):  # the second pass sees the edge that was under the removed halo
                c, a = _unmix(c, a, b, cfg, cause)
        else:
            fb = _fragment_colour(c, a, cfg)
            metrics["fragment_colour"] = fb
            if fb is not None:
                a = _remove_fragments(c, a, np.asarray(fb["rgb"], np.float32), cfg, cause, decisions)
                notes.append("no background left around the cut; faint detached pieces of one colour were removed")
            else:
                notes.append("no background left around the cut was found: fragments, halo and fringe were not changed")
        a = _harden(a, cfg, cause, decisions)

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
        n, lab3, _st, _ = cv2.connectedComponentsWithStats(grown, connectivity=8)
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

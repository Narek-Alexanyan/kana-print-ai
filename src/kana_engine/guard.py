"""Independent fidelity guard (T-411, issue #27; ADR-17, proposal section 3.5).

Checks a background-removal result against the source's own colours, without knowing which method made it.
It imports no matte, extraction or model code (tests/test_architecture.py), so BiRefNet, the deterministic
extraction (T-410) or a manual mask are all judged the same way.

Evidence. On a known uniform background B, a source pixel p can only be a composite p = a*F + (1-a)*B, so
its true alpha is at least
    a_min = max over channels |p_c - B_c| / max(B_c, 255 - B_c).
A candidate alpha far below a_min removes artwork that the colours prove is there:
    deficit = a_min - candidate alpha
    lost     = deficit >= max(loss_abs, loss_rel * a_min)
    weakened = loss_abs <= deficit < that   (opaque artwork made partly transparent)
Low-contrast noise, JPEG ringing and faint glow tails have a small a_min, so they cannot trigger. Pixels at the
rim of thick shapes (a 1-px erosion) are excluded and reported separately.

Rules (all thresholds PROVISIONAL; calibrated on the tuning set only):
    G1 lost share of all clearly-artwork pixels       G2 lost region area
    G3 lost region size in mm at print size           G4 element or skeleton damage
    G5 semi-transparency                              G6 small details judged on evidence
A result is BLOCKED (never released as output.png without a recorded override), REVIEW_SMALL_DETAIL (located
SMALL_DETAIL_LOST flags), NO_LOSS_FOUND (the guard found no loss; manual approval is still required) or
NOT_APPLICABLE (no uniform background: the guard did not run).

Blind spot: artwork whose colour is (nearly) the background colour has a_min ~ 0, so its loss is invisible here
(white on white, near-black on black, faint glow tails). Routing and human review must cover it.
"""

from __future__ import annotations

import hashlib
import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import pyvips

BLOCKED = "BLOCKED"
REVIEW_SMALL_DETAIL = "REVIEW_SMALL_DETAIL"
NO_LOSS_FOUND = "NO_LOSS_FOUND"
NOT_APPLICABLE = "NOT_APPLICABLE"

CODE_BLOCK = "ARTWORK_LOSS_GUARD"
CODE_SMALL = "SMALL_DETAIL_LOST"
CODE_NA = "GUARD_NOT_APPLICABLE"
CODE_BLIND = "GUARD_BLIND_SPOT"
BLIND_SPOT_NOTE = (
    "the guard cannot see the loss of artwork whose colour is the background colour or close to it "
    "(white on white, near-black on black, faint glow tails); routing and human review must cover it"
)
MAX_LISTED = 300  # findings written to guard.json (counts are always complete)


@dataclass(frozen=True)
class GuardConfig:
    """Every threshold is PROVISIONAL (proposal section 3.5) until evaluated and approved."""

    version: str = "g1-provisional"
    frame_px: int = 4
    uniform_tol: int = 12  # max-channel distance for a frame pixel to match the background
    uniform_share: float = 0.95  # share of each side within uniform_tol
    t_art_min: float = 24.0  # clearly-artwork: colour distance above max(noise_mult * frame noise, this)
    noise_mult: float = 3.0
    loss_abs: float = 0.25  # alpha deficit floor
    loss_rel: float = 0.5  # lost when the candidate removes at least this share of the proven alpha
    rim_px: float = 2.5  # rim of thick shapes excluded (a 1-px erosion moves the anti-aliased edge ~2 px)
    rim_half_thickness: float = 2.0  # local half-thickness needed for the rim exclusion
    p_lost: float = 0.001  # G1
    a_reg: int = 200  # G2, source px
    l_mm: float = 0.5  # G3
    f_el: float = 0.20  # G4 pixel share
    f_sk: float = 0.10  # G4 skeleton share
    p_weak: float = 0.005  # G5 share of all clearly-artwork pixels
    f_el_weak: float = 0.20  # G5 per element
    tiny_area: int = 4  # noise floor (proposal section 3.5.2)
    tiny_mm: float = 0.2
    g6_contrast: float = 0.6  # G6 evidence: proven alpha of the lost detail
    g6_context_px: int = 3
    g6_context_mm: float = 0.6
    g6_repeat_n: int = 3  # similar kept elements elsewhere
    cleared_max: float = 0.1  # candidate alpha below this = fully removed
    g6_min_alpha: float = 0.25  # G6 flags only details whose colour proves at least this alpha

    def sha256(self) -> str:
        return hashlib.sha256(json.dumps(asdict(self), sort_keys=True).encode()).hexdigest()


DEFAULT = GuardConfig()


@dataclass
class GuardResult:
    status: str
    reasons: list[str]
    findings: list[dict]  # every rule hit (id, rule, blocking, bbox, size, evidence)
    listed_small: list[dict]  # small losses without enough evidence: listed, not ignored
    metrics: dict
    background: dict
    notes: list[str] = field(default_factory=list)
    config: dict = field(default_factory=dict)

    @property
    def blocked(self) -> bool:
        return self.status == BLOCKED

    def blocking_ids(self) -> list[str]:
        return [f["id"] for f in self.findings if f["blocking"]]

    def to_dict(self) -> dict:
        return asdict(self)


# ---------------------------------------------------------------------------------------------------------
# background model


def background_model(rgb: np.ndarray, cfg: GuardConfig = DEFAULT) -> dict:
    """Uniform-background model from the frame: colour, noise and whether the guard can apply."""
    k = cfg.frame_px
    sides = [rgb[:k].reshape(-1, 3), rgb[-k:].reshape(-1, 3), rgb[:, :k].reshape(-1, 3), rgb[:, -k:].reshape(-1, 3)]
    frame = np.concatenate(sides).astype(np.int16)
    b = np.median(frame, axis=0)
    side_share = [float((np.abs(s.astype(np.int16) - b).max(axis=1) <= cfg.uniform_tol).mean()) for s in sides]
    side_med = [np.median(s.astype(np.int16), axis=0) for s in sides]
    agree = all(float(np.abs(m - b).max()) <= cfg.uniform_tol for m in side_med)
    noise = float(np.percentile(np.abs(frame - b).max(axis=1), 99.5))
    ok = agree and min(side_share) >= cfg.uniform_share
    return {
        "rgb": [int(v) for v in np.rint(b)],
        "frame_noise_p995": round(noise, 2),
        "side_uniform_share": [round(s, 4) for s in side_share],
        "sides_agree": bool(agree),
        "applicable": bool(ok),
    }


# ---------------------------------------------------------------------------------------------------------
# helpers


def _skeleton(m: np.ndarray) -> np.ndarray:
    """Morphological skeleton of a binary mask (deterministic, OpenCV only)."""
    img: np.ndarray = np.pad(m.astype(np.uint8), 1)  # zero border: OpenCV erodes as if outside pixels were set
    sk = np.zeros(img.shape, bool)
    k = cv2.getStructuringElement(cv2.MORPH_CROSS, (3, 3))
    while img.any():
        er = cv2.erode(img, k)
        sk |= (img > 0) & (cv2.dilate(er, k) == 0)
        img = er
    return sk[1:-1, 1:-1]


def _bbox(st: np.ndarray, i: int) -> list[int]:
    return [int(st[i, 0]), int(st[i, 1]), int(st[i, 2]), int(st[i, 3])]


def _resample(alpha: np.ndarray, h: int, w: int) -> np.ndarray:
    interp = cv2.INTER_AREA if alpha.shape[0] * alpha.shape[1] > h * w else cv2.INTER_LINEAR
    return cv2.resize(alpha, (w, h), interpolation=interp)


def _colour_evidence(rgb: np.ndarray, bg_rgb: list[int]) -> tuple[np.ndarray, np.ndarray]:
    """d = max-channel distance to the background; a_min = lowest alpha the colour allows (compositing).
    Channel-wise maxima (a reduction over the 3-long last axis is several times slower)."""
    d = np.zeros(rgb.shape[:2], np.float32)
    a_min = np.zeros(rgb.shape[:2], np.float32)
    for c in range(3):
        bc = float(bg_rgb[c])
        dc = np.abs(rgb[..., c].astype(np.float32) - np.float32(bc))
        np.maximum(d, dc, out=d)
        np.maximum(a_min, dc / np.float32(max(bc, 255.0 - bc)), out=a_min)
    return d, a_min


# ---------------------------------------------------------------------------------------------------------
# the check


def check(
    rgb: np.ndarray, alpha: np.ndarray, print_width_mm: float, *, lossless: bool, cfg: GuardConfig = DEFAULT
) -> GuardResult:
    """Judge a candidate alpha against an opaque source. rgb: HxWx3 uint8 on the source grid; alpha: uint8 at
    any resolution (resampled to the source grid)."""
    if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
        raise ValueError(f"guard: source must be HxWx3 uint8, got {rgb.shape} {rgb.dtype}")
    if alpha.ndim != 2 or alpha.dtype != np.uint8:
        raise ValueError(f"guard: alpha must be HxW uint8, got {alpha.shape} {alpha.dtype}")
    if not print_width_mm > 0:
        raise ValueError("guard: print width must be > 0 mm")
    h, w = rgb.shape[:2]
    notes = [BLIND_SPOT_NOTE]
    conf = {"version": cfg.version, "sha256": cfg.sha256(), "provisional": True}
    if alpha.shape != (h, w):
        notes.append(f"alpha {alpha.shape[1]}x{alpha.shape[0]} resampled to the source grid {w}x{h}")
        alpha = _resample(alpha, h, w)
    bg = background_model(rgb, cfg)
    if not bg["applicable"]:
        notes.append(
            "no uniform background on all four sides: the guard did not run; the result can be no better than REVIEW"
        )
        return GuardResult(NOT_APPLICABLE, [CODE_NA, CODE_BLIND], [], [], {}, bg, notes, conf)

    px_per_mm = w / print_width_mm
    d, a_min = _colour_evidence(rgb, bg["rgb"])
    t_art = max(cfg.noise_mult * bg["frame_noise_p995"], cfg.t_art_min)
    art = d > t_art  # clearly artwork: colour proves it is not background
    n_art = int(art.sum())
    cand = alpha.astype(np.float32) / 255.0
    deficit = a_min - cand
    lost_raw = art & (deficit >= np.maximum(cfg.loss_abs, cfg.loss_rel * a_min))
    weak_raw = art & ~lost_raw & (deficit >= cfg.loss_abs)
    # fully removed although the colour is clearly not background (low contrast: dark on black, light on white,
    # faint glows); the proven alpha is small there, so this is judged by solid area or by evidence (G6)
    cleared_raw = art & (cand < cfg.cleared_max) & ~lost_raw & ~weak_raw

    kept = (art & (cand >= 0.5)).astype(np.uint8)
    dist_kept = cv2.distanceTransform(1 - kept, cv2.DIST_L2, 3)
    dt_art = cv2.distanceTransform(art.astype(np.uint8), cv2.DIST_L2, 3)
    thick = cv2.dilate(dt_art, np.ones((7, 7), np.uint8)) > cfg.rim_half_thickness
    # rim: the outer edge of thick shapes next to real background (an interior hole is never rim). On lossy
    # sources ringing makes the background next to edges look like artwork, so "background" there means
    # "colour proves less than loss_abs alpha".
    if lossless:
        near_bg = dt_art <= cfg.rim_px + 1
    else:
        bgish = (a_min < cfg.loss_abs).astype(np.uint8)
        near_bg = cv2.distanceTransform(1 - bgish, cv2.DIST_L2, 3) <= cfg.rim_px + 1
    rim = (lost_raw | weak_raw | cleared_raw) & (dist_kept <= cfg.rim_px) & thick & near_bg
    lost, weak, faint = lost_raw & ~rim, weak_raw & ~rim, cleared_raw & ~rim

    n_el, lab_el, st_el, _ = cv2.connectedComponentsWithStats(art.astype(np.uint8), connectivity=8)
    lost_per_el = np.bincount(lab_el[lost], minlength=n_el)
    weak_per_el = np.bincount(lab_el[weak], minlength=n_el)
    kept_ok = art & ~(lost_raw | weak_raw | cleared_raw)  # not reduced below what the colour proves
    kept_per_el = np.bincount(lab_el[kept_ok], minlength=n_el)
    area_el = st_el[:, cv2.CC_STAT_AREA]
    mean_col = np.stack([np.bincount(lab_el.ravel(), weights=rgb[..., c].ravel(), minlength=n_el) for c in range(3)], 1)
    mean_col /= np.maximum(area_el, 1)[:, None]

    def mm(px: float) -> float:
        return round(px / px_per_mm, 3)

    def tiny(area: int, wpx: int, hpx: int) -> bool:
        return area < cfg.tiny_area or max(wpx, hpx) / px_per_mm < cfg.tiny_mm

    findings: list[dict] = []
    listed: list[dict] = []

    def add(rule: str, blocking: bool, kind: str, **kw) -> None:
        findings.append({"id": f"F{len(findings) + 1}", "rule": rule, "blocking": blocking, "kind": kind, **kw})

    lost_share = float(lost.sum()) / max(n_art, 1)
    weak_share = float(weak.sum()) / max(n_art, 1)

    # G4/G5: element damage (elements above the noise floor)
    g4_elems = set()
    for e in np.nonzero((lost_per_el > 0) | (weak_per_el > 0))[0]:
        if e == 0:
            continue
        x, y, ew, eh, ea = (int(v) for v in st_el[e])
        if tiny(ea, ew, eh):
            continue
        box = {"bbox_px": [x, y, ew, eh], "bbox_mm": [mm(ew), mm(eh)], "element_area_px": ea}
        f_lost = lost_per_el[e] / ea
        sk_share = 0.0
        if lost_per_el[e] and f_lost < cfg.f_el and ea <= 200_000:
            crop = lab_el[y : y + eh, x : x + ew] == e
            sk = _skeleton(crop)
            if sk.any():
                sk_share = float((sk & lost[y : y + eh, x : x + ew]).sum()) / float(sk.sum())
        if f_lost >= cfg.f_el or sk_share >= cfg.f_sk:
            add(
                "G4",
                True,
                "element",
                element=int(e),
                lost_share=round(float(f_lost), 4),
                skeleton_lost_share=round(sk_share, 4),
                **box,
            )
            g4_elems.add(int(e))
        if weak_per_el[e] >= cfg.tiny_area and weak_per_el[e] / ea >= cfg.f_el_weak:
            add("G5", True, "element", element=int(e), weakened_share=round(float(weak_per_el[e] / ea), 4), **box)

    ctx_px = max(cfg.g6_context_px, cfg.g6_context_mm * px_per_mm)

    def judge_small(e: int, m: np.ndarray, x: int, y: int, rw: int, rh: int, ra: int, faint: bool = False) -> bool:
        """G6: a small (or fully removed low-contrast) detail, judged on evidence. True if blocked or flagged."""
        box = {"bbox_px": [x, y, rw, rh], "bbox_mm": [mm(rw), mm(rh)], "area_px": ra, "element": e}
        amax = float(a_min[y : y + rh, x : x + rw][m].max())
        contrast = amax >= cfg.g6_contrast
        near = dist_kept[y : y + rh, x : x + rw][m]
        context = bool(near.size and float(near.min()) <= ctx_px)
        ea = max(int(area_el[e]), 1)
        sim = (
            (area_el >= ea / 2)
            & (area_el <= ea * 2)
            & (np.abs(mean_col - mean_col[e]).max(axis=1) <= 40)
            & (kept_per_el >= 0.9 * area_el)
        )
        sim[0] = False
        sim[e] = False
        n_sim = int(sim.sum())
        repetition = n_sim >= cfg.g6_repeat_n
        ev = {
            "contrast": contrast,
            "context": context,
            "repetition": repetition,
            "lossless_source": lossless,
            "proven_alpha_max": round(amax, 3),
            "tiny": tiny(ra, rw, rh),
            "fully_removed_low_contrast": faint,
            "similar_kept_elements": n_sim,
        }
        if amax < cfg.g6_min_alpha:  # colour cannot tell it from compression noise: listed only
            listed.append({"evidence": ev, **box})
            return False
        points = contrast + context + repetition + lossless
        if contrast and (context or repetition):
            add("G6", True, "region", evidence=ev, **box)
            return True
        if (points >= 2 and (contrast or lossless)) or n_sim >= 2 * cfg.g6_repeat_n:  # a kept pattern of similar parts
            add("G6", False, "region", code=CODE_SMALL, evidence=ev, **box)
            return True
        listed.append({"evidence": ev, **box})
        return False

    # G2/G3/G6: lost regions
    n_r, lab_r, st_r, _ = cv2.connectedComponentsWithStats(lost.astype(np.uint8), connectivity=8)
    counted_for_g1 = np.zeros(n_r, bool)
    for r in range(1, n_r):
        x, y, rw, rh, ra = (int(v) for v in st_r[r])
        m = lab_r[y : y + rh, x : x + rw] == r
        els = lab_el[y : y + rh, x : x + rw][m]
        el = int(np.bincount(els).argmax())
        box = {"bbox_px": [x, y, rw, rh], "bbox_mm": [mm(rw), mm(rh)], "area_px": ra, "element": el}
        size_mm = max(rw, rh) / px_per_mm
        if ra >= cfg.a_reg:
            add("G2", True, "region", **box)
            counted_for_g1[r] = True
            continue
        if size_mm >= cfg.l_mm:
            add("G3", True, "region", size_mm=round(size_mm, 3), **box)
            counted_for_g1[r] = True
            continue
        if el in g4_elems:
            counted_for_g1[r] = True
            continue
        if judge_small(el, m, x, y, rw, rh, ra):
            counted_for_g1[r] = True

    # faint (low-contrast) artwork fully removed: solid areas block; small or thin ones are judged on evidence
    k3 = np.ones((3, 3), np.uint8)
    solid = cv2.erode(faint.astype(np.uint8), k3)  # thin bands (JPEG ringing, rims) vanish
    n_s, _lab_s, st_s, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    for i in range(1, n_s):
        if st_s[i, cv2.CC_STAT_AREA] >= cfg.a_reg:
            x, y, sw, sh, sa = (int(v) for v in st_s[i])
            add(
                "G2",
                True,
                "faint_region",
                bbox_px=[x, y, sw, sh],
                bbox_mm=[mm(sw), mm(sh)],
                solid_area_px=sa,
                note="low-contrast artwork removed",
            )
    faint_per_el = np.bincount(lab_el[faint], minlength=n_el)
    done = {f.get("element") for f in findings}
    for e in np.nonzero(faint_per_el)[0]:
        if e == 0 or int(e) in done or faint_per_el[e] + lost_per_el[e] < 0.9 * area_el[e]:
            continue
        x, y, ew, eh, ea = (int(v) for v in st_el[e])
        m = lab_el[y : y + eh, x : x + ew] == e
        judge_small(int(e), m, x, y, ew, eh, ea, faint=True)

    g1_px = int(sum(int(st_r[r, cv2.CC_STAT_AREA]) for r in range(1, n_r) if counted_for_g1[r]))
    g1_share = g1_px / max(n_art, 1)
    if g1_share > cfg.p_lost:
        add("G1", True, "global", lost_share=round(g1_share, 5))
    if weak_share > cfg.p_weak:
        add("G5", True, "global", weakened_share=round(weak_share, 5))

    # information for review: transparent regions enclosed by kept artwork (intended holes, or lost
    # background-coloured artwork the guard cannot see)
    clear = (cand < 0.5).astype(np.uint8)
    n_c, lab_c, st_c, _ = cv2.connectedComponentsWithStats(clear, connectivity=4)
    border = set(np.unique(np.concatenate([lab_c[0], lab_c[-1], lab_c[:, 0], lab_c[:, -1]])).tolist())
    enclosed = [
        {"bbox_px": _bbox(st_c, i), "area_px": int(st_c[i, cv2.CC_STAT_AREA])}
        for i in range(1, n_c)
        if i not in border and st_c[i, cv2.CC_STAT_AREA] >= cfg.tiny_area
    ]
    if enclosed:
        notes.append(
            f"{len(enclosed)} transparent regions are enclosed by artwork: intended holes, or lost "
            "background-coloured artwork (the guard cannot tell; decide on review)"
        )

    blocking = any(f["blocking"] for f in findings)
    review = any(not f["blocking"] for f in findings)
    status = BLOCKED if blocking else REVIEW_SMALL_DETAIL if review else NO_LOSS_FOUND
    reasons = [CODE_BLOCK] if blocking else []
    if review:
        reasons.append(CODE_SMALL)
    reasons.append(CODE_BLIND)
    metrics = {
        "source_px": [w, h],
        "px_per_mm": round(px_per_mm, 4),
        "t_art": round(t_art, 2),
        "artwork_px": n_art,
        "lost_px": int(lost.sum()),
        "lost_share": round(lost_share, 6),
        "g1_share": round(g1_share, 6),
        "weakened_px": int(weak.sum()),
        "weakened_share": round(weak_share, 6),
        "rim_excluded_px": int(rim.sum()),
        "lost_regions": n_r - 1,
        "listed_small_losses": len(listed),
        "enclosed_transparent_regions": len(enclosed),
        "enclosed_transparent": enclosed[:MAX_LISTED],
        "findings_total": len(findings),
    }
    findings.sort(key=lambda f: (not f["blocking"], f["rule"]))
    return GuardResult(status, reasons, findings[:MAX_LISTED], listed[:MAX_LISTED], metrics, bg, notes, conf)


# ---------------------------------------------------------------------------------------------------------
# files: overlay, release (the blocking contract), override


def loss_overlay(rgb: np.ndarray, alpha: np.ndarray, res: GuardResult, cfg: GuardConfig = DEFAULT) -> np.ndarray:
    """Source dimmed, lost pixels magenta, weakened orange; blocking findings red boxes, located small-detail
    flags cyan, listed small losses yellow."""
    h, w = rgb.shape[:2]
    if alpha.shape != (h, w):
        alpha = _resample(alpha, h, w)
    out = (rgb.astype(np.float32) * 0.45 + 70).astype(np.uint8)
    if res.status != NOT_APPLICABLE:
        d, a_min = _colour_evidence(rgb, res.background["rgb"])
        art = d > res.metrics["t_art"]
        deficit = a_min - alpha.astype(np.float32) / 255.0
        lost = art & (deficit >= np.maximum(cfg.loss_abs, cfg.loss_rel * a_min))
        weak = art & ~lost & (deficit >= cfg.loss_abs)
        out[weak] = (255, 140, 0)
        out[lost] = (255, 0, 255)
    for f in res.findings:
        if "bbox_px" in f:
            x, y, bw, bh = f["bbox_px"]
            colour = (255, 0, 0) if f["blocking"] else (0, 220, 255)
            cv2.rectangle(out, (x - 2, y - 2), (x + bw + 1, y + bh + 1), colour, 2)
    for f in res.listed_small:
        x, y, bw, bh = f["bbox_px"]
        cv2.rectangle(out, (x - 2, y - 2), (x + bw + 1, y + bh + 1), (255, 230, 0), 1)
    return out


def _read(path: Path) -> np.ndarray:
    im = pyvips.Image.new_from_buffer(path.read_bytes(), "")  # bytes: never a stale libvips file cache
    if im.interpretation not in ("srgb", "b-w", "rgb") and im.bands >= 3:
        im = im.colourspace("srgb")
    if im.format != "uchar":
        im = im.cast("uchar")
    a = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, im.bands))
    return a.copy()


def _save(arr: np.ndarray, path: Path) -> None:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(arr))
    if arr.ndim == 3:
        im = im.copy(interpretation="srgb")
    im.pngsave(str(path), compression=6)


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def release(
    source: Path,
    candidate: Path,
    out_dir: Path,
    *,
    method: str,
    print_width_mm: float,
    lossless: bool | None = None,
    cfg: GuardConfig = DEFAULT,
) -> GuardResult:
    """The blocking contract. Writes guard.json always. BLOCKED: keeps candidate_<method>.png and
    loss_overlay.png and writes NO output.png. Otherwise writes output.png (the candidate, unchanged when it
    is RGBA; the source with the candidate alpha when it is a mask). Refuses a folder with an output.png."""
    out_dir.mkdir(parents=True, exist_ok=True)
    if (out_dir / "output.png").exists():
        raise ValueError(f"{out_dir}/output.png exists: the guard writes into a fresh folder only")
    if not method.replace("-", "").replace("_", "").isalnum():
        raise ValueError(f"method id must be alphanumeric (with - or _), got {method!r}")
    src = _read(source)
    if src.shape[2] in (2, 4):
        raise ValueError("guard: the source already has transparency; it checks background removal of opaque sources")
    rgb = np.ascontiguousarray(src[..., :3]) if src.shape[2] >= 3 else np.repeat(src, 3, axis=2)
    cnd = _read(candidate)
    alpha = np.ascontiguousarray(cnd[..., -1]) if cnd.shape[2] in (2, 4) else np.ascontiguousarray(cnd[..., 0])
    if lossless is None:
        lossless = source.suffix.lower() == ".png"
    res = check(rgb, alpha, print_width_mm, lossless=lossless, cfg=cfg)
    record = {
        "guard": "kana_engine.guard",
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "method": method,
        "source": {"file": source.name, "sha256": _sha(source)},
        "candidate": {"file": candidate.name, "sha256": _sha(candidate)},
        "print_width_mm": print_width_mm,
        "released_as_output": not res.blocked,
        **res.to_dict(),
    }
    if res.blocked or res.status == REVIEW_SMALL_DETAIL:
        _save(loss_overlay(rgb, alpha, res, cfg), out_dir / "loss_overlay.png")
    if res.blocked:
        shutil.copyfile(candidate, out_dir / f"candidate_{method}.png")
    elif cnd.shape[2] == 4:
        shutil.copyfile(candidate, out_dir / "output.png")
    else:
        a = alpha if alpha.shape == rgb.shape[:2] else _resample(alpha, *rgb.shape[:2])
        _save(np.dstack([rgb, a]), out_dir / "output.png")
    (out_dir / "guard.json").write_text(json.dumps(record, ensure_ascii=False, indent=1) + "\n")
    return res


def override(out_dir: Path, *, method: str, who: str, why: str, accepted: list[str]) -> Path:
    """Release a BLOCKED candidate only with a recorded decision: who, why, and every blocking finding id
    accepted. Writes override.json, then output.png. guard.json is left unchanged."""
    g = json.loads((out_dir / "guard.json").read_text())
    if g["status"] != BLOCKED:
        raise ValueError("override applies only to a BLOCKED result")
    if not who.strip() or not why.strip():
        raise ValueError("override needs who and why")
    needed = {f["id"] for f in g["findings"] if f["blocking"]}
    missing = sorted(needed - set(accepted))
    if missing:
        raise ValueError(f"override must accept every blocking finding; not accepted: {missing}")
    if (out_dir / "output.png").exists():
        raise ValueError("output.png already exists")
    cand = out_dir / f"candidate_{method}.png"
    rec = {
        "utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "who": who,
        "why": why,
        "accepted_findings": sorted(set(accepted)),
        "guard_json_sha256": _sha(out_dir / "guard.json"),
        "candidate_sha256": _sha(cand),
        "status": "RELEASED_BY_OVERRIDE",
    }
    (out_dir / "override.json").write_text(json.dumps(rec, ensure_ascii=False, indent=1) + "\n")
    shutil.copyfile(cand, out_dir / "output.png")
    return out_dir / "output.png"

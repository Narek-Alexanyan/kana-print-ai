"""QA: Level-1 technical checks (blocking) and Level-2 fidelity metrics (reported, NOT yet calibrated).

Metric thresholds are deliberately absent in M1: per docs/ADRS.md ADR-08 they are set from print labels.
Status logic: any critical finding -> FAIL, any warning -> REVIEW, otherwise PASS.
"""

from __future__ import annotations

import math
from pathlib import Path

import cv2
import numpy as np
import pyvips

from kana_engine.core import imageops as io
from kana_engine.core.colour import ciede2000, srgb_to_lab

COMPARE_MAX_PIXELS = 8_000_000  # fidelity metrics run at source scale, capped for memory
ALPHA_HEALTH_MAX_PIXELS = 50_000_000
DELTAE_MAX_SAMPLES = 2_000_000


def finding(severity: str, code: str, message: str) -> dict:
    return {"severity": severity, "code": code, "message": message}


def status_from(findings: list[dict]) -> str:
    sev = {f["severity"] for f in findings}
    return "FAIL" if "critical" in sev else "REVIEW" if "warning" in sev else "PASS"


def _open_seq(path: Path) -> pyvips.Image:
    return pyvips.Image.new_from_file(str(path), access="sequential", fail_on="error")


# ---------------------------------------------------------------- Level 1


def l1_checks(out: Path, tw: int, th: int, dpi: float, src_has_alpha: bool, src_border_clear: bool) -> list[dict]:
    f: list[dict] = []
    try:
        img = _open_seq(out)
        img.avg()
    except pyvips.Error as e:
        return [finding("critical", "OUTPUT_UNREADABLE", " ".join(str(e).split())[:200])]
    if abs(img.width - tw) > 1 or abs(img.height - th) > 1:
        f.append(finding("critical", "WRONG_DIMENSIONS", f"{img.width}x{img.height}, expected {tw}x{th}"))
    if src_has_alpha and not img.hasalpha():
        f.append(finding("critical", "ALPHA_LOST", "source had transparency, output has none"))
    if img.format != "uchar" or img.bands not in (3, 4):
        f.append(finding("critical", "WRONG_PIXEL_FORMAT", f"{img.bands} bands, {img.format}"))
    if img.get_typeof("icc-profile-data") == 0:
        f.append(finding("warning", "NO_ICC", "no ICC profile embedded"))
    out_dpi = img.xres * io.MM_PER_INCH
    if abs(out_dpi - dpi) > 0.5:
        f.append(finding("warning", "DPI_METADATA", f"resolution tag {out_dpi:.1f} DPI, expected {dpi:g}"))
    if img.hasalpha() and src_border_clear:
        # random access: four edge crops would be out-of-order reads on a sequential image
        a = pyvips.Image.new_from_file(str(out), fail_on="error")[img.bands - 1]
        edges = [
            a.crop(0, 0, a.width, 1),
            a.crop(0, a.height - 1, a.width, 1),
            a.crop(0, 0, 1, a.height),
            a.crop(a.width - 1, 0, 1, a.height),
        ]
        if max(e.max() for e in edges) > 0:
            f.append(
                finding(
                    "warning",
                    "TOUCHES_EDGE",
                    "visible pixels reach the image edge although the source edge was transparent",
                )
            )
    return f


def border_clear(rgba: np.ndarray) -> bool:
    a = rgba[:, :, 3]
    return bool(a[0].max() == 0 and a[-1].max() == 0 and a[:, 0].max() == 0 and a[:, -1].max() == 0)


# ---------------------------------------------------------------- Level 2


def compare_size(w: int, h: int) -> tuple[int, int]:
    if w * h <= COMPARE_MAX_PIXELS:
        return w, h
    k = math.sqrt(COMPARE_MAX_PIXELS / (w * h))
    return max(1, round(w * k)), max(1, round(h * k))


def load_compare_pair(src: Path, out: Path) -> tuple[np.ndarray, np.ndarray, dict]:
    """Source and output as RGBA uint8 at the same (source-scale) size."""
    from kana_engine.core.ingest import load_srgb

    s_img, _ = load_srgb(src)
    cw, ch = compare_size(s_img.width, s_img.height)
    info = {"compare_width": cw, "compare_height": ch, "compare_scale": "source" if cw == s_img.width else "capped"}
    s = io.rgba_numpy(s_img if cw == s_img.width else io.resize_exact(s_img, cw, ch))
    o_img = _open_seq(out)
    o = io.rgba_numpy(io.resize_exact(o_img, cw, ch))
    return s, o, info


def _gray(rgba: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(io.composite_over(rgba, (128, 128, 128)), cv2.COLOR_RGB2GRAY)


def ssim(x: np.ndarray, y: np.ndarray) -> float:
    x, y = x.astype(np.float32), y.astype(np.float32)
    c1, c2 = (0.01 * 255) ** 2, (0.03 * 255) ** 2
    blur = lambda z: cv2.GaussianBlur(z, (11, 11), 1.5)  # noqa: E731
    mx, my = blur(x), blur(y)
    sxx, syy, sxy = blur(x * x) - mx * mx, blur(y * y) - my * my, blur(x * y) - mx * my
    m = ((2 * mx * my + c1) * (2 * sxy + c2)) / ((mx * mx + my * my + c1) * (sxx + syy + c2))
    return float(m.mean())


def psnr(x: np.ndarray, y: np.ndarray) -> float | None:
    mse = float(np.mean((x.astype(np.float32) - y.astype(np.float32)) ** 2))
    return None if mse == 0 else 10 * math.log10(255.0**2 / mse)


def edge_f1(gx: np.ndarray, gy: np.ndarray) -> float | None:
    ex, ey = cv2.Canny(gx, 50, 150) > 0, cv2.Canny(gy, 50, 150) > 0
    if not ex.any() and not ey.any():
        return None
    k = np.ones((3, 3), np.uint8)
    dx, dy = cv2.dilate(ex.astype(np.uint8), k) > 0, cv2.dilate(ey.astype(np.uint8), k) > 0
    precision = float((ey & dx).sum()) / max(1, int(ey.sum()))
    recall = float((ex & dy).sum()) / max(1, int(ex.sum()))
    return float(0 if precision + recall == 0 else 2 * precision * recall / (precision + recall))


def delta_e(s: np.ndarray, o: np.ndarray) -> dict:
    mask = (s[:, :, 3] >= 250) & (o[:, :, 3] >= 250)
    n = int(mask.sum())
    if n < 100:
        return {"deltaE2000_median": None, "deltaE2000_p95": None, "deltaE2000_pixels": n}
    a, b = s[:, :, :3][mask], o[:, :, :3][mask]
    if n > DELTAE_MAX_SAMPLES:
        step = math.ceil(n / DELTAE_MAX_SAMPLES)
        a, b = a[::step], b[::step]
    de = ciede2000(srgb_to_lab(a), srgb_to_lab(b))
    return {
        "deltaE2000_median": float(np.median(de)),
        "deltaE2000_p95": float(np.percentile(de, 95)),
        "deltaE2000_pixels": n,
    }


def _components(mask: np.ndarray, min_area: int) -> int:
    _n, _, stats, _ = cv2.connectedComponentsWithStats(mask.astype(np.uint8), connectivity=8)
    return int((stats[1:, cv2.CC_STAT_AREA] >= min_area).sum())


def fidelity_metrics(s: np.ndarray, o: np.ndarray) -> dict:
    gs, go = _gray(s), _gray(o)
    m: dict = {"ssim": ssim(gs, go), "psnr_db": psnr(gs, go), "edge_f1": edge_f1(gs, go)}
    m.update(delta_e(s, o))
    sa, oa = s[:, :, 3] >= 128, o[:, :, 3] >= 128
    if (s[:, :, 3] < 255).any() or (o[:, :, 3] < 255).any():
        # soft (weighted Jaccard) IoU: threshold-free, stable on thin anti-aliased strokes
        a1, a2 = s[:, :, 3].astype(np.float32), o[:, :, 3].astype(np.float32)
        den = np.maximum(a1, a2).sum()
        m["alpha_iou"] = float(np.minimum(a1, a2).sum() / den) if den else 1.0
        m["alpha_mae"] = float(np.abs(s[:, :, 3].astype(np.int16) - o[:, :, 3]).mean())
        cs, co = _components(sa, 4), _components(oa, 4)
        m["components_source"], m["components_output"], m["components_delta"] = cs, co, co - cs
    else:
        m["alpha_iou"] = m["alpha_mae"] = None
        m["components_source"] = m["components_output"] = m["components_delta"] = None
    return m


def alpha_health(out: Path, dpi: float) -> dict:
    """Print-risk signals on the output alpha: near-transparent fog, semi-transparent share, tiny specks."""
    img = _open_seq(out)
    if not img.hasalpha():
        return {"fog_fraction": None, "semi_transparent_fraction": None, "specks_lt_0_5mm2": None}
    a_img = img[img.bands - 1]
    scale = 1.0
    if a_img.width * a_img.height > ALPHA_HEALTH_MAX_PIXELS:
        scale = math.sqrt(ALPHA_HEALTH_MAX_PIXELS / (a_img.width * a_img.height))
        a_img = a_img.resize(scale, kernel="nearest")
    a = io.to_numpy(a_img)[:, :, 0]
    visible = a > 0
    nvis = int(visible.sum())
    px_per_mm = dpi / io.MM_PER_INCH * scale
    min_area = max(1, round(0.5 * px_per_mm**2))
    _n, _, stats, _ = cv2.connectedComponentsWithStats((a >= 128).astype(np.uint8), connectivity=8)
    specks = int((stats[1:, cv2.CC_STAT_AREA] < min_area).sum())
    return {
        "fog_fraction": float(((a >= 1) & (a <= 25)).sum() / a.size),
        "semi_transparent_fraction": float(((a > 25) & (a < 230)).sum() / nvis) if nvis else 0.0,
        "specks_lt_0_5mm2": specks,
        "alpha_health_scale": scale,
    }


# ---------------------------------------------------------------- report helpers


def pick_detail_center(rgba: np.ndarray) -> tuple[float, float]:
    """Centre (normalised) of the tile with the most edges: where fidelity problems show first."""
    g = _gray(rgba)
    e = cv2.Canny(g, 50, 150).astype(np.float32)
    h, w = e.shape
    t = max(8, min(h, w) // 6)
    dens = cv2.boxFilter(e, -1, (t, t), normalize=True)
    y, x = np.unravel_index(int(np.argmax(dens)), dens.shape)
    return (x + 0.5) / w, (y + 0.5) / h


def detail_crops(
    src: Path, out: Path, center: tuple[float, float], src_out: Path, out_out: Path, size: int = 384
) -> None:
    """Same region: output at 100 %, and the source pixels enlarged (nearest) to the same size."""
    from kana_engine.core.ingest import load_srgb

    o = _open_seq(out)
    cs = min(size, o.width, o.height)
    ox = min(max(0, round(center[0] * o.width - cs / 2)), o.width - cs)
    oy = min(max(0, round(center[1] * o.height - cs / 2)), o.height - cs)
    o.crop(ox, oy, cs, cs).pngsave(str(out_out), compression=6, keep="none")

    s, _ = load_srgb(src)
    kx, ky = s.width / o.width, s.height / o.height
    # whole source pixels covering the output window, enlarged, then cut at the exact sub-pixel offset
    sx0, sy0 = math.floor(ox * kx), math.floor(oy * ky)
    sx1, sy1 = min(s.width, math.ceil((ox + cs) * kx) + 1), min(s.height, math.ceil((oy + cs) * ky) + 1)
    up = s.crop(sx0, sy0, sx1 - sx0, sy1 - sy0).resize(1 / kx, vscale=1 / ky, kernel="nearest")
    offx = min(round((ox * kx - sx0) / kx), max(0, up.width - cs))
    offy = min(round((oy * ky - sy0) / ky), max(0, up.height - cs))
    up.crop(offx, offy, min(cs, up.width - offx), min(cs, up.height - offy)).pngsave(
        str(src_out), compression=6, keep="none"
    )

"""Product pipeline for the investor demo (T-415, ADR-18). EXPERIMENTAL.

One call takes an upload to print-ready artwork using only the free, local steps:

1. **Route** (proposal §4):
   - a transparent PNG goes to J1 repair;
   - an opaque image with a drawn checkerboard goes to J1;
   - other opaque images go to R2 deterministic extraction, judged by the guard;
   - otherwise the background is kept and the reason is reported. AI matting comes after the demo.
2. **Trim:** fully transparent borders are removed (decision D5).
3. **Size:** enlarged to the print width at 300 DPI.
   - With `enhance`, flat artwork is restored by J3a (colours flattened, edges rebuilt, debris removed).
   - Otherwise it is resampled with Lanczos, premultiplied.
4. **Outputs:** the RGBA at print size, and an SVG for flat artwork when VTracer is installed. TIFF + W1 is
   made on request by `tiff_bytes`, with an explicit choke.

Every step, change, decision and warning is reported. Boxes are normalised to the trimmed artwork (0-1), so the
UI can draw them on any preview.
"""

from __future__ import annotations

import math
import tempfile
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np

from kana_engine import extract, guard, repair, restore, vector
from kana_engine.core import imageops as io

DPI = 300.0
MAX_ENHANCE_SCALE = 4
Enclosed = Literal["keep", "transparent"]


@dataclass
class PipelineResult:
    route: str
    rgba: np.ndarray  # final artwork at print size (HxWx4 uint8)
    width_mm: float
    height_mm: float
    dpi: float
    steps: list[dict] = field(default_factory=list)
    changes: list[dict] = field(default_factory=list)  # each with "box": [x, y, w, h] in 0-1 of the artwork
    decisions: list[dict] = field(default_factory=list)
    warnings: list[dict] = field(default_factory=list)  # {"code", "text"}; codes are stable for the UI
    palette: list[list[int]] = field(default_factory=list)
    svg: str | None = None
    seconds: float = 0.0

    def summary(self) -> dict:
        d = asdict(self)
        d.pop("rgba")
        d.pop("svg")
        d["has_svg"] = self.svg is not None
        d["width_px"], d["height_px"] = int(self.rgba.shape[1]), int(self.rgba.shape[0])
        return d


def _norm_box(box: list[int], offset: tuple[int, int], size: tuple[int, int], scale: float = 1.0) -> list[float]:
    x, y, w, h = box
    ox, oy = offset
    sw, sh = size
    return [
        round((x / scale - ox) / sw, 5),
        round((y / scale - oy) / sh, 5),
        round(w / scale / sw, 5),
        round(h / scale / sh, 5),
    ]


def _resize(rgba: np.ndarray, w: int, h: int) -> np.ndarray:
    return io.rgba_numpy(io.resize_exact(io.from_numpy(np.ascontiguousarray(rgba)), w, h))


def _drop_stray_specks(rgba: np.ndarray) -> tuple[np.ndarray, list[list[int]]]:
    """Tiny pieces far from all other artwork (left over by background removal) would stretch the trim box and
    print as dots. A piece is removed when it is under 0.05% of the artwork and more than max(24 px, 4% of the
    image size) from any other piece. Letter dots and marks sit next to their letters and are kept."""
    import cv2

    solid = (rgba[..., 3] > 0).astype(np.uint8)
    n, lab, st, _ = cv2.connectedComponentsWithStats(solid, connectivity=8)
    if n <= 2:
        return rgba, []
    area = st[:, cv2.CC_STAT_AREA]
    total = int(area[1:].sum())
    reach = max(24.0, 0.04 * max(rgba.shape[:2]))
    out, boxes = rgba, []
    for i in range(1, n):
        if area[i] >= max(4, 0.0005 * total):
            continue
        others = (lab != i) & (lab > 0)
        x, y, w, h = (int(v) for v in st[i, :4])
        r = int(reach)
        y0, y1, x0, x1 = max(0, y - r), min(lab.shape[0], y + h + r), max(0, x - r), min(lab.shape[1], x + w + r)
        if others[y0:y1, x0:x1].any():
            dist = cv2.distanceTransform((~others[y0:y1, x0:x1]).astype(np.uint8), cv2.DIST_L2, 5)
            if float(dist[(lab[y0:y1, x0:x1] == i)].min()) <= reach:
                continue
        if out is rgba:
            out = rgba.copy()
        out[lab == i, 3] = 0
        boxes.append([x, y, w, h])
    return out, boxes


def _apply_enclosed(res: extract.ExtractResult, rgb: np.ndarray) -> tuple[np.ndarray, int]:
    """Make R2's listed enclosed background-coloured regions transparent (the user's decision)."""
    assert res.rgba is not None
    out = res.rgba.copy()
    bg = np.asarray(res.background["rgb"], np.int16)
    near_bg = np.abs(rgb.astype(np.int16) - bg).max(axis=2) <= res.metrics["tolerance"]
    n = 0
    for d in res.decisions:
        x, y, w, h = d["bbox_px"]
        m = np.zeros(near_bg.shape, bool)
        m[y : y + h, x : x + w] = True
        m &= near_bg
        out[m, 3] = 0
        n += 1
    return out, n


def run(
    image: np.ndarray,
    *,
    width_mm: float,
    lossless: bool,
    enhance: bool = True,
    remove_background: bool = True,
    enclosed: Enclosed = "keep",
) -> PipelineResult:
    """image: HxWx3 or HxWx4 uint8 sRGB. width_mm: printed width of the (trimmed) artwork."""
    if image.ndim != 3 or image.shape[2] not in (3, 4) or image.dtype != np.uint8:
        raise ValueError(f"pipeline: image must be HxWx3 or HxWx4 uint8, got {image.shape} {image.dtype}")
    if not 5 <= width_mm <= 2000:
        raise ValueError("pipeline: print width must be between 5 and 2000 mm")
    t0 = time.perf_counter()
    steps: list[dict] = []
    changes: list[dict] = []
    decisions: list[dict] = []
    warnings: list[dict] = []
    has_alpha = image.shape[2] == 4 and int(image[..., 3].min()) < 255
    rgba = image if image.shape[2] == 4 else np.dstack([image, np.full(image.shape[:2], 255, np.uint8)])
    rgb = np.ascontiguousarray(rgba[..., :3])
    src_changes: list[dict] = []  # boxes in source px, normalised after trimming

    # 1. route
    route = "R1_keep_background"
    if has_alpha or remove_background:
        rep = repair.repair(rgba)
        steps.append({"step": "J1_repair", "status": rep.status, "reasons": rep.reasons})
        if rep.status != repair.NOT_APPLICABLE and rep.rgba is not None:
            rgba = rep.rgba
            route = "J1_fake_transparency" if not has_alpha else "R0_repair"
            src_changes += [dict(c, stage="J1") for c in rep.changes]
            decisions += [dict(d, stage="J1") for d in rep.decisions]
        elif not has_alpha:
            ext = extract.extract(rgb, lossless=lossless)
            steps.append({"step": "R2_extract", "status": ext.status, "reasons": ext.reasons})
            if ext.status == extract.EXTRACTED and ext.rgba is not None:
                g = guard.check(rgb, ext.rgba[..., 3], width_mm, lossless=lossless)
                steps.append({"step": "guard", "status": g.status, "reasons": g.reasons})
                if g.status == guard.BLOCKED:
                    warnings.append(
                        {"code": "guard_blocked", "text": "background removal blocked by the fidelity guard"}
                    )
                else:
                    extracted = ext.rgba
                    if ext.decisions and enclosed == "transparent":
                        extracted, n = _apply_enclosed(ext, rgb)
                        steps.append({"step": "enclosed_regions", "status": "made_transparent", "count": n})
                    rgba = extracted
                    route = "R2_extract"
                    for d in ext.decisions:
                        decisions.append(
                            {
                                "stage": "R2",
                                "kind": "enclosed_region",
                                "bbox_px": d["bbox_px"],
                                "applied": enclosed,
                                "question": d["question"],
                            }
                        )
            else:
                warnings.append({"code": "bg_complex", "text": "the background is not a plain colour: it was kept"})
    else:
        steps.append({"step": "background", "status": "kept_by_choice"})

    # 2. stray specks far from the artwork, then trim fully transparent borders
    rgba, specks = _drop_stray_specks(rgba)
    for b in specks:
        src_changes.append({"kind": "stray_speck_removed", "stage": "trim", "bbox_px": b})
    alpha = rgba[..., 3]
    ys, xs = np.nonzero(alpha > 0)
    if len(ys) == 0:
        raise ValueError("pipeline: nothing is left of the artwork (fully transparent)")
    x0, y0, x1, y1 = int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1
    rgba = np.ascontiguousarray(rgba[y0:y1, x0:x1])
    th, tw = rgba.shape[:2]
    if (x0, y0, x1, y1) != (0, 0, alpha.shape[1], alpha.shape[0]):
        steps.append({"step": "trim", "status": "trimmed", "box_px": [x0, y0, x1 - x0, y1 - y0]})
    for c in src_changes:
        if "bbox_px" in c:
            changes.append(dict(c, box=_norm_box(c.pop("bbox_px"), (x0, y0), (tw, th))))

    # 3. size (and restore)
    target_w = max(1, round(width_mm / 25.4 * DPI))
    target_h = max(1, round(target_w * th / tw))
    palette: list[list[int]] = []
    out: np.ndarray | None = None
    if enhance:
        scale = int(min(MAX_ENHANCE_SCALE, max(1, math.ceil(target_w / tw))))
        if tw * th * scale * scale > restore.DEFAULT.max_pixels:
            scale = max(1, int(math.sqrt(restore.DEFAULT.max_pixels / (tw * th))))
        rs = restore.restore(rgba, scale=scale)
        steps.append({"step": "J3a_restore", "status": rs.status, "scale": scale, "metrics": rs.metrics})
        if rs.rgba is not None:
            palette = rs.palette
            for c in rs.changes:
                if "bbox_px" in c:
                    changes.append(dict(c, stage="J3a", box=_norm_box(c.pop("bbox_px"), (0, 0), (tw, th), scale)))
                else:
                    changes.append(dict(c, stage="J3a"))
            out = rs.rgba
        else:
            warnings.append({"code": "not_flat", "text": "not flat artwork: enlarged without restoration"})
    if out is None:
        out = rgba
    if out.shape[1] != target_w or out.shape[0] != target_h:
        out = _resize(out, target_w, target_h)
        steps.append({"step": "resize", "status": "lanczos", "to_px": [target_w, target_h]})
    if target_w > tw * MAX_ENHANCE_SCALE:
        warnings.append({"code": "small_source", "text": f"the source is small for {width_mm:.0f} mm", "px": tw})

    # 4. SVG for flat artwork
    svg = None
    if palette and vector.available():
        try:
            svg = vector.to_svg(out, palette, width_mm)
            steps.append({"step": "svg", "status": "traced", "colours": len(palette)})
        except Exception as e:  # tracing failure must not lose the raster result
            warnings.append({"code": "svg_failed", "text": f"SVG tracing failed: {type(e).__name__}"})
    return PipelineResult(
        route=route,
        rgba=out,
        width_mm=round(width_mm, 2),
        height_mm=round(width_mm * out.shape[0] / out.shape[1], 2),
        dpi=DPI,
        steps=steps,
        changes=changes,
        decisions=decisions,
        warnings=warnings,
        palette=palette,
        svg=svg,
        seconds=round(time.perf_counter() - t0, 3),
    )


def png_bytes(rgba: np.ndarray, dpi: float = DPI) -> bytes:
    """PNG with the physical resolution set, so print software opens it at the chosen size."""
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "out.png"
        io.save_png(io.from_numpy(np.ascontiguousarray(rgba)), p, dpi)
        return p.read_bytes()


def tiff_bytes(rgba: np.ndarray, icc: bytes, choke_px: int, dpi: float = DPI, spot_name: str = "W1") -> bytes:
    """CMYK (shop profile) + transparency + W1 spot TIFF, as validated at the printer (G1). The white choke
    is an explicit per-job choice (1 or 2 px at 300 DPI), never assumed."""
    if choke_px not in (1, 2):
        raise ValueError("tiff: choke must be 1 or 2 px (chosen per job)")
    from kana_engine.prepress import white_from_alpha
    from kana_engine.tiff.encoder import SpotChannel, rgba_to_cmyk, write_spot_tiff

    cmyk, alpha = rgba_to_cmyk(np.ascontiguousarray(rgba), icc)
    ink = white_from_alpha(alpha, choke_px)
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "out.tif"
        write_spot_tiff(p, cmyk, alpha, [SpotChannel(spot_name, ink)], dpi, icc, None)
        return p.read_bytes()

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
import os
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
MODELS_DIR = Path(os.environ.get("KANA_MODELS_DIR", "models"))
SR_ADAPTER = "realesrgan-x4plus"  # BSD-3, local CPU. The anime-6B model is 4x faster but invents shapes inside
# small JPEG letters (founder review, 2026-11-02); fidelity first.
SR_MAX_SOURCE_PX = 1_200_000  # about 2-3 min on a 6-core CPU at this size; larger sources rarely need 4x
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


def _ai_upscale(rgba: np.ndarray) -> np.ndarray | None:
    """4x local AI super-resolution of the colours only (ADR-17): the alpha from extraction is enlarged on its own
    and never re-estimated from the AI output. None when the runtime or weights are not installed."""
    import cv2

    from kana_engine.adapters import realesrgan
    from kana_engine.adapters.registry import require_adapter, weights_path

    if not realesrgan.sr_runtime_available():
        return None
    require_adapter(SR_ADAPTER)
    w = weights_path(MODELS_DIR, SR_ADAPTER)
    if not w.is_file():
        return None
    rgb = io.bleed_rgb(np.ascontiguousarray(rgba[..., :3]), rgba[..., 3])  # no hidden black mixed into edges
    # physical cores: hyper-threads slow the CPU model down (measured 3x slower with 12 threads on 6 cores)
    threads = max(1, (os.cpu_count() or 4) // 2)
    up = realesrgan.upscale4x(np.ascontiguousarray(rgb), w, threads=threads)
    h, wd = up.shape[:2]
    alpha = cv2.resize(rgba[..., 3], (wd, h), interpolation=cv2.INTER_LANCZOS4)
    return np.dstack([up, alpha])


def add_outline(rgba: np.ndarray, px: int) -> np.ndarray:
    """A white outline under the artwork, `px` wide with an anti-aliased edge, so dark artwork stays visible on a
    dark garment (what a designer adds by hand). Counters smaller than the outline fill with white. The canvas
    grows by px + 1 on each side: the artwork keeps its size and the outline adds to it."""
    import cv2

    if px <= 0:
        return rgba
    m = px + 1  # the canvas grows so the outline is not cut at the trimmed edges
    rgba = np.pad(rgba, ((m, m), (m, m), (0, 0)))
    a = rgba[..., 3].astype(np.float32) / 255.0
    pad = px + 2
    solid = np.pad((a >= 0.5).astype(np.uint8), pad)
    dist = cv2.distanceTransform(1 - solid, cv2.DIST_L2, 5)[pad:-pad, pad:-pad]
    ring = np.clip(px + 0.5 - dist, 0.0, 1.0)
    out_a = a + ring * (1.0 - a)
    pm = rgba[..., :3].astype(np.float32) * a[..., None] + 255.0 * (ring * (1.0 - a))[..., None]
    c = np.where(out_a[..., None] > 1e-6, pm / np.maximum(out_a, 1e-6)[..., None], 0.0)
    out = np.dstack([np.clip(np.rint(c), 0, 255), np.clip(np.rint(out_a * 255), 0, 255)]).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def run(
    image: np.ndarray,
    *,
    width_mm: float,
    lossless: bool,
    enhance: bool = True,
    remove_background: bool = True,
    enclosed: Enclosed = "keep",
    outline_mm: float = 0.0,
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
                        # the user's decision: holes are cut by R2 itself, with the same clean edges as the outline
                        holes = extract.extract(rgb, lossless=lossless, enclosed_transparent=True)
                        if holes.rgba is not None:
                            extracted = holes.rgba
                            steps.append(
                                {"step": "enclosed_regions", "status": "made_transparent", "count": len(ext.decisions)}
                            )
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
            up = None
            if target_w > tw * 1.4 and tw * th <= SR_MAX_SOURCE_PX:
                t_sr = time.perf_counter()
                up = _ai_upscale(rgba)
                if up is not None:
                    steps.append(
                        {
                            "step": "ai_upscale",
                            "status": "done",
                            "adapter": SR_ADAPTER,
                            "seconds": round(time.perf_counter() - t_sr, 1),
                        }
                    )
                    changes.append({"kind": "ai_upscaled", "stage": "enhance"})
                    out = up
            if up is None:
                warnings.append({"code": "not_flat", "text": "not flat artwork: enlarged without restoration"})
    if out is None:
        out = rgba
    if out.shape[1] != target_w or out.shape[0] != target_h:
        out = _resize(out, target_w, target_h)
        steps.append({"step": "resize", "status": "lanczos", "to_px": [target_w, target_h]})
    if target_w > tw * MAX_ENHANCE_SCALE:
        warnings.append({"code": "small_source", "text": f"the source is small for {width_mm:.0f} mm", "px": tw})

    # optional white outline for dark garments (the user's choice, never a default)
    if outline_mm > 0:
        px = max(1, round(outline_mm / 25.4 * DPI))
        out = add_outline(out, px)
        steps.append({"step": "white_outline", "status": "added", "mm": outline_mm, "px": px})
        changes.append({"kind": "white_outline_added", "stage": "finish"})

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
        width_mm=round(out.shape[1] / DPI * 25.4, 2),  # includes an outline when one was added
        height_mm=round(out.shape[0] / DPI * 25.4, 2),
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

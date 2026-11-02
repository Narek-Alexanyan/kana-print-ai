"""SVG output for flat artwork (T-415) with VTracer (MIT, optional extra `vector`).

Each palette colour is traced separately as a binary mask, and the traced paths are filled with that exact
colour, so the SVG has the artwork's clean colours and nothing else. The SVG states its physical size in
millimetres, so it prints at the chosen size. Tracing runs on an image whose long side is at most `max_side` px;
curves keep the quality at any size.
"""

from __future__ import annotations

import re

import cv2
import numpy as np

PATH_RE = re.compile(r"<path\b[^>]*/>")
FILL_RE = re.compile(r'fill="[^"]*"')
TRANSFORM_RE = re.compile(r'transform="[^"]*"')


def available() -> bool:
    try:
        import vtracer  # noqa: F401
    except ImportError:
        return False
    return True


def _trace(mask: np.ndarray, speckle: int) -> list[str]:
    import vtracer

    h, w = mask.shape
    img = np.where(mask, 0, 255).astype(np.uint8)
    rgba = np.dstack([img, img, img, np.full_like(img, 255)])
    cfg = vtracer.Config(
        clustering="binary",
        mode="spline",
        filter_speckle=speckle,
        corner_threshold=60,
        length_threshold=4.0,
        splice_threshold=45,
        path_precision=2,
    )
    svg = vtracer.convert_pixels(np.ascontiguousarray(rgba).tobytes(), w, h, config=cfg)
    return PATH_RE.findall(svg)


def to_svg(
    rgba: np.ndarray, palette: list[list[int]], width_mm: float, *, max_side: int = 3000, speckle: int = 4
) -> str:
    """SVG of flat RGBA artwork: one filled path group per palette colour, sized in millimetres."""
    if not palette:
        raise ValueError("vector: a palette is needed (flat artwork)")
    h, w = rgba.shape[:2]
    k = min(1.0, max_side / max(h, w))
    if k < 1.0:
        rgba = cv2.resize(rgba, (max(1, round(w * k)), max(1, round(h * k))), interpolation=cv2.INTER_AREA)
    th, tw = rgba.shape[:2]
    solid = rgba[..., 3] >= 128
    pal = np.asarray(palette, np.float32)
    dist = np.stack([np.abs(rgba[..., :3].astype(np.float32) - p).max(axis=-1) for p in pal], axis=0)
    label = np.argmin(dist, axis=0)
    groups = []
    for i, colour in enumerate(palette):
        mask = solid & (label == i)
        if mask.sum() < 4:
            continue
        hexc = "#{:02x}{:02x}{:02x}".format(*[int(v) for v in colour])
        paths = [FILL_RE.sub(f'fill="{hexc}"', p) for p in _trace(mask, speckle)]
        groups.append(f'<g fill="{hexc}">' + "".join(paths) + "</g>")
    height_mm = width_mm * th / tw
    return (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        f'<svg xmlns="http://www.w3.org/2000/svg" version="1.1" width="{width_mm:.2f}mm" '
        f'height="{height_mm:.2f}mm" viewBox="0 0 {tw} {th}">\n' + "\n".join(groups) + "\n</svg>\n"
    )

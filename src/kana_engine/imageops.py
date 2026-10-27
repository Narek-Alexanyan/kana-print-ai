"""Small libvips/numpy helpers shared by adapters, QA and the report."""

from __future__ import annotations

import hashlib
from pathlib import Path

import cv2
import numpy as np
import pyvips

MM_PER_INCH = 25.4


def target_size(src_w: int, src_h: int, width_mm: float, dpi: float) -> tuple[int, int]:
    """Pixel size for a print width at a DPI, keeping the source aspect ratio."""
    w = max(1, round(width_mm / MM_PER_INCH * dpi))
    h = max(1, round(w * src_h / src_w))
    return w, h


def resize_exact(img: pyvips.Image, w: int, h: int, kernel: str = "lanczos3") -> pyvips.Image:
    """Resample to exactly w x h. Alpha images are resampled premultiplied to avoid colour fringes."""
    alpha = img.hasalpha()
    x = img.premultiply() if alpha else img.cast("float")
    x = x.resize(w / img.width, vscale=h / img.height, kernel=kernel)
    if x.width != w or x.height != h:  # rounding inside libvips can be off by one
        x = x.gravity("centre", w, h, extend="copy")
    if alpha:
        x = x.unpremultiply()
    return x.rint().cast("uchar").copy(interpretation="srgb")


def save_png(img: pyvips.Image, path: Path, dpi: float) -> None:
    """Deterministic PNG: fixed compression, sRGB ICC embedded, physical resolution, no other metadata."""
    ppmm = dpi / MM_PER_INCH
    img.copy(xres=ppmm, yres=ppmm).pngsave(str(path), compression=6, profile="srgb", keep="icc")


def to_numpy(img: pyvips.Image) -> np.ndarray:
    arr = img.numpy()
    return arr[:, :, None] if arr.ndim == 2 else arr


def from_numpy(arr: np.ndarray) -> pyvips.Image:
    return pyvips.Image.new_from_array(np.ascontiguousarray(arr)).copy(interpretation="srgb")


def rgba_numpy(img: pyvips.Image) -> np.ndarray:
    """HxWx4 uint8; opaque alpha added when missing."""
    if not img.hasalpha():
        img = img.bandjoin(255)
    return to_numpy(img.cast("uchar"))


def pixel_sha256(arr: np.ndarray) -> str:
    h = hashlib.sha256()
    h.update(str(arr.shape).encode())
    h.update(np.ascontiguousarray(arr).tobytes())
    return h.hexdigest()


def bleed_rgb(rgb: np.ndarray, alpha: np.ndarray) -> np.ndarray:
    """Fill fully transparent pixels with the colour of the nearest visible pixel.

    Models and resamplers then never mix hidden (often black) RGB into visible edges.
    """
    visible = alpha > 0
    if visible.all() or not visible.any():
        return rgb
    # Each visible pixel is a "zero" seed with its own label; every pixel gets the label of its nearest seed.
    _, labels = cv2.distanceTransformWithLabels(
        (~visible).astype(np.uint8), cv2.DIST_L2, 5, labelType=cv2.DIST_LABEL_PIXEL
    )
    seeds = np.flatnonzero(visible.ravel())  # labels are assigned to seeds in raster order, starting at 1
    out = rgb.reshape(-1, rgb.shape[2])[seeds[labels.ravel() - 1]].reshape(rgb.shape)
    out[visible] = rgb[visible]
    return out


def composite_over(rgba: np.ndarray, bg: tuple[int, int, int]) -> np.ndarray:
    a = rgba[:, :, 3:4].astype(np.float32) / 255.0
    rgb = rgba[:, :, :3].astype(np.float32)
    return (rgb * a + np.asarray(bg, np.float32) * (1 - a)).round().clip(0, 255).astype(np.uint8)


def thumbnail(path: Path, out: Path, max_side: int = 640) -> None:
    img = pyvips.Image.thumbnail(str(path), max_side, height=max_side, size="down")
    img.pngsave(str(out), compression=6, keep="none")

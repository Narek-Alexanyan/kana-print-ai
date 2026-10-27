"""Diagnostic test files for RIP behaviour (no customer artwork).

edge_test: does the RIP/printer clip artwork that touches the canvas edge? Two files share identical artwork
(a 1 mm frame on the outermost pixels + labelled corner squares). One has the art touching every edge; the
other has the same art inside a fully transparent margin. Colour conversion and W1 use the standard code.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np
import pyvips

from kana_engine.core import imageops as io
from kana_engine.prepress import white_from_alpha
from kana_engine.tiff.encoder import SpotChannel, rgba_to_cmyk, write_spot_tiff

CORNERS = {  # label: (RGB, position)
    "TL": ((0, 160, 230), "top-left"),
    "TR": ((230, 0, 120), "top-right"),
    "BL": ((250, 210, 0), "bottom-left"),
    "BR": ((30, 30, 30), "bottom-right"),
}


def _label(text: str, height_px: int) -> np.ndarray:
    m = pyvips.Image.text(text, font="DejaVu Sans Bold", height=height_px, dpi=300)
    return io.to_numpy(m)[:, :, 0]


def _paste(rgba: np.ndarray, mask: np.ndarray, x: int, y: int, rgb: tuple[int, int, int]) -> None:
    x, y = max(0, x), max(0, y)
    mask = mask[: rgba.shape[0] - y, : rgba.shape[1] - x]  # clip to canvas
    h, w = mask.shape
    m = mask.astype(np.float32)[:, :, None] / 255
    reg = rgba[y : y + h, x : x + w].astype(np.float32)
    reg[:, :, :3] = reg[:, :, :3] * (1 - m) + np.asarray(rgb, np.float32) * m
    reg[:, :, 3:] = np.maximum(reg[:, :, 3:], m * 255)
    rgba[y : y + h, x : x + w] = reg.round().astype(np.uint8)


def edge_art(size_mm: float, dpi: float) -> np.ndarray:
    n = round(size_mm / 25.4 * dpi)
    mm = dpi / 25.4
    a = np.zeros((n, n, 4), np.uint8)
    f = max(1, round(1 * mm))  # 1 mm frame on the outermost pixels
    for sl in (np.s_[:f, :], np.s_[-f:, :], np.s_[:, :f], np.s_[:, -f:]):
        a[sl] = (200, 0, 0, 255)
    sq = round(min(18 * mm, n * 0.18))
    for label, (rgb, _) in CORNERS.items():
        y = 0 if label[0] == "T" else n - sq
        x = 0 if label[1] == "L" else n - sq
        a[y : y + sq, x : x + sq] = (*rgb, 255)
        t = _label(label, max(4, round(sq * 0.44)))
        _paste(a, t, x + (sq - t.shape[1]) // 2, y + (sq - t.shape[0]) // 2, (255, 255, 255))
    t = _label(f"KANA edge test {size_mm:g} mm", max(4, round(min(6 * mm, n * 0.06))))
    _paste(a, t, (n - t.shape[1]) // 2, n // 2 - t.shape[0], (20, 20, 20))
    t = _label("top-right must be complete", max(4, round(min(4 * mm, n * 0.04))))
    _paste(a, t, (n - t.shape[1]) // 2, n // 2 + round(min(3 * mm, n * 0.03)), (20, 20, 20))
    return a


def edge_test(
    out_dir: Path, icc: bytes, size_mm: float = 100, dpi: float = 300, choke_radius_px: int = 2, margin_mm: float = 5
) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    art = edge_art(size_mm, dpi)
    pad = round(margin_mm / 25.4 * dpi)
    outs = []
    for name, rgba in [
        (f"edge_touching_{size_mm:g}mm.tif", art),
        (
            f"edge_margin_{margin_mm:g}mm_{size_mm + 2 * margin_mm:g}mm.tif",
            np.pad(art, ((pad, pad), (pad, pad), (0, 0))),
        ),
    ]:
        cmyk, alpha = rgba_to_cmyk(rgba, icc)
        ink = white_from_alpha(alpha, choke_radius_px)
        p = out_dir / name
        write_spot_tiff(p, cmyk, alpha, [SpotChannel("W1", ink)], dpi, icc)
        outs.append(p)
    return outs

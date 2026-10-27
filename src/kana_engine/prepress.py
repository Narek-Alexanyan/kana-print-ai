"""White underbase (W1) from artwork alpha.

Reverse-engineered from KANA's Photoshop references (docs/research/reference_tiff_kenzo.md):
Photoshop "Contract selection by r px" on the transparency equals a grey-level minimum filter with a disk
x² + y² ≤ r², where pixels outside the canvas count as transparent. Our implementation reproduced the W1
channel of both reference files byte-for-byte (r = 1 and r = 2).
"""

from __future__ import annotations

from typing import Any

import cv2
import numpy as np

from kana_engine.core.imageops import MM_PER_INCH


def disk(radius_px: int) -> np.ndarray:
    r = int(radius_px)
    yy, xx = np.mgrid[-r : r + 1, -r : r + 1]
    return ((xx * xx + yy * yy) <= r * r).astype(np.uint8)


def choke_px(choke_mm: float, dpi: float) -> int:
    """Physical choke to whole pixels at the output resolution (1 px ≈ 0.085 mm at 300 DPI)."""
    return max(0, round(choke_mm * dpi / MM_PER_INCH))


def white_from_alpha(alpha: np.ndarray, radius_px: int) -> np.ndarray:
    """W1 ink amount (0 = none, 255 = full) = alpha contracted by radius_px, soft edges preserved."""
    if alpha.dtype != np.uint8 or alpha.ndim != 2:
        raise ValueError("alpha must be a 2-D uint8 array")
    if radius_px < 0:
        raise ValueError(f"choke radius must be >= 0 px, got {radius_px}")
    if radius_px == 0:
        return alpha.copy()
    return cv2.erode(alpha, disk(radius_px), borderType=cv2.BORDER_CONSTANT, borderValue=0)


def estimate_choke(alpha: np.ndarray, white_ink: np.ndarray, max_radius: int = 6) -> dict:
    """Which disk radius best explains an existing white channel (for inspecting reference files)."""
    best: dict[str, Any] = {"radius_px": None, "exact_fraction": 0.0}
    scores: dict[int, float] = {}
    for r in range(0, max_radius + 1):
        exact = float((white_from_alpha(alpha, r) == white_ink).mean())
        scores[r] = exact
        if exact > best["exact_fraction"]:
            best = {"radius_px": r, "exact_fraction": exact}
    best["byte_identical"] = best["exact_fraction"] == 1.0
    best["scores"] = scores
    return best

"""Demo pipeline (T-415): routing, trimming, sizing and what it never removes."""

from __future__ import annotations

import numpy as np
import pytest

from kana_engine import pipeline
from kana_engine.lab.evalset import render as r

H = W = 300


def logo_on_white() -> np.ndarray:
    disc = r.disc(H, W, 150, 130, 70)
    rgb = np.full((H, W, 3), 255.0) * (1 - disc[..., None]) + np.array([220, 20, 30]) * disc[..., None]
    return np.rint(rgb).astype(np.uint8)


def test_opaque_flat_logo_goes_through_r2_and_is_sized():
    res = pipeline.run(logo_on_white(), width_mm=100, lossless=True, enhance=False)
    assert res.route == "R2_extract"
    assert res.rgba.shape[1] == round(100 / 25.4 * 300)
    assert res.rgba[..., 3].max() == 255 and res.rgba[0, 0, 3] == 0  # trimmed to the disc, corners transparent
    assert abs(res.height_mm - 100) < 1.0


def test_far_stray_speck_removed_but_letter_dot_kept():
    a = np.zeros((H, W, 4), np.uint8)
    a[..., :3] = (20, 40, 120)
    body = np.maximum(r.rect(H, W, 100, 100, 200, 200), r.rect(H, W, 150, 60, 156, 90))  # shape + an "i" stem
    dot = r.disc(H, W, 153, 50, 3)  # the i dot, 4 px above its stem
    a[..., 3] = np.rint(np.maximum(body, dot) * 255).astype(np.uint8)
    a[290, 5, 3] = 255  # a stray speck in the far corner
    res = pipeline.run(a, width_mm=50, lossless=True, enhance=False)
    kinds = [c["kind"] for c in res.changes]
    assert "stray_speck_removed" in kinds
    # trimmed to the shape and the dot: the speck no longer stretches the box
    assert res.rgba.shape[0] / res.rgba.shape[1] == pytest.approx((200 - 47) / (200 - 100), rel=0.06)


def test_complex_background_is_kept_with_a_coded_warning():
    rng = np.random.default_rng(3)
    photo = rng.integers(0, 255, (H, W, 3), dtype=np.uint8)
    res = pipeline.run(photo, width_mm=60, lossless=False, enhance=False)
    assert res.route == "R1_keep_background"
    assert any(w["code"] == "bg_complex" for w in res.warnings)
    assert (res.rgba[..., 3] == 255).all()


def test_tiff_needs_choke_1_or_2():
    res = pipeline.run(logo_on_white(), width_mm=30, lossless=True, enhance=False)
    with pytest.raises(ValueError):
        pipeline.tiff_bytes(res.rgba, b"", 3)


def test_width_limits():
    with pytest.raises(ValueError):
        pipeline.run(logo_on_white(), width_mm=1, lossless=True)

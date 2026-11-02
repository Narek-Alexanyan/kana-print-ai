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


def test_detailed_artwork_is_enlarged_with_local_ai_when_installed():
    """Non-flat artwork that J3a refuses is enlarged with Real-ESRGAN on the colours only; the alpha comes from
    extraction, enlarged on its own (ADR-17). Skipped where the CPU runtime or weights are not installed (CI)."""
    from kana_engine.adapters import realesrgan
    from kana_engine.adapters.registry import weights_path

    if not realesrgan.sr_runtime_available() or not weights_path(pipeline.MODELS_DIR, pipeline.SR_ADAPTER).is_file():
        pytest.skip("local SR runtime or weights not installed")
    h = w = 96
    yy, xx = np.mgrid[0:h, 0:w]
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 0] = (xx * 255 // w).astype(np.uint8)  # a gradient: not flat artwork
    rgba[..., 1] = (yy * 255 // h).astype(np.uint8)
    rgba[..., 2] = 120
    rgba[..., 3] = np.rint(r.disc(h, w, 48, 48, 40) * 255).astype(np.uint8)
    res = pipeline.run(rgba, width_mm=60, lossless=True, enhance=True)
    assert any(s["step"] == "ai_upscale" for s in res.steps)
    assert res.rgba.shape[1] == round(60 / 25.4 * 300)
    assert res.rgba[0, 0, 3] == 0 and res.rgba[res.rgba.shape[0] // 2, res.rgba.shape[1] // 2, 3] == 255


def test_white_outline_for_dark_garments():
    a = np.zeros((H, W, 4), np.uint8)
    a[..., :3] = 10  # near-black artwork
    a[..., 3] = np.rint(r.rect(H, W, 100, 100, 200, 200) * 255).astype(np.uint8)
    plain = pipeline.run(a, width_mm=50, lossless=True, enhance=False)
    out = pipeline.run(a, width_mm=50, lossless=True, enhance=False, outline_mm=1.0)
    px = round(1.0 / 25.4 * 300)
    assert "white_outline_added" in [c["kind"] for c in out.changes]
    hh, ww = plain.rgba.shape[:2]
    # the outline widens the artwork by about 2 px of outline each side, and the new rim is white and opaque
    oy = out.rgba.shape[0] // 2
    row = out.rgba[oy]
    left = int(np.argmax(row[:, 3] > 128))
    assert row[left + 1, :3].min() > 240 and row[left + px + 3, :3].max() < 40
    assert out.rgba.shape[1] == ww + 2 * (px + 1)  # the artwork keeps its size; the outline adds to it
    assert out.width_mm > plain.width_mm and hh > 0

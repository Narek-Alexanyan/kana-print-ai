from __future__ import annotations

import numpy as np
import pyvips

from kana_engine.core import imageops as io
from kana_engine.core.ingest import sha256_file


def test_target_size_mm_to_px():
    # 250 mm at 300 DPI = 2952.76 px -> 2953; height keeps aspect
    assert io.target_size(800, 400, 250, 300) == (2953, 1476)
    assert io.target_size(1000, 1000, 25.4, 300) == (300, 300)


def test_resize_exact_dimensions_and_alpha():
    rng = np.random.default_rng(1)
    arr = rng.integers(0, 255, (37, 53, 4), dtype=np.uint8)
    out = io.resize_exact(io.from_numpy(arr), 211, 149)
    assert (out.width, out.height, out.bands, out.format) == (211, 149, 4, "uchar")


def test_premultiplied_resize_has_no_dark_fringe():
    # opaque white square on transparent *black*: a naive resize mixes black into the edge colour
    a = np.zeros((20, 20, 4), np.uint8)
    a[5:15, 5:15] = 255
    out = io.to_numpy(io.resize_exact(io.from_numpy(a), 60, 60))
    visible = out[:, :, 3] > 10
    assert out[:, :, :3][visible].min() >= 250


def test_save_png_deterministic_with_metadata(tmp_path):
    arr = np.random.default_rng(2).integers(0, 255, (40, 40, 4), dtype=np.uint8)
    p1, p2 = tmp_path / "a.png", tmp_path / "b.png"
    io.save_png(io.from_numpy(arr), p1, 300)
    io.save_png(io.from_numpy(arr), p2, 300)
    assert sha256_file(p1) == sha256_file(p2)
    r = pyvips.Image.new_from_file(str(p1))
    assert abs(r.xres * 25.4 - 300) < 0.5
    assert r.get_typeof("icc-profile-data") != 0


def test_bleed_fills_hidden_pixels_with_nearest_visible_colour():
    rgb = np.zeros((5, 7, 3), np.uint8)
    alpha = np.zeros((5, 7), np.uint8)
    rgb[1, 1], alpha[1, 1] = (255, 0, 0), 255
    rgb[3, 5], alpha[3, 5] = (0, 0, 255), 255
    out = io.bleed_rgb(rgb, alpha)
    assert tuple(out[0, 0]) == (255, 0, 0)
    assert tuple(out[4, 6]) == (0, 0, 255)
    assert tuple(out[1, 1]) == (255, 0, 0) and tuple(out[3, 5]) == (0, 0, 255)
    # every hidden pixel took the colour of its nearest seed
    for y in range(5):
        for x in range(7):
            d_red, d_blue = (y - 1) ** 2 + (x - 1) ** 2, (y - 3) ** 2 + (x - 5) ** 2
            if d_red != d_blue:
                assert tuple(out[y, x]) == ((255, 0, 0) if d_red < d_blue else (0, 0, 255))

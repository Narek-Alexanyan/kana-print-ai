"""Photoshop "Select → Modify → Contract by r px" for a NEW W1 channel, tested end to end through the
PNG -> TIFF path (`make_spot_tiff`). Contraction is about the white underbase only. It has nothing to do with
LZW/ZIP file compression."""

from __future__ import annotations

import cv2
import numpy as np
import pytest
import pyvips
import tifffile

from kana_engine.prepress import white_from_alpha
from kana_engine.tiff.inspect import inspect
from kana_engine.tiff.make import make_spot_tiff

DPI = 300
W, H = 240, 200


@pytest.fixture(scope="module")
def cmyk_icc() -> bytes:
    img = pyvips.Image.black(2, 2, bands=3).copy(interpretation="srgb").icc_transform("cmyk")
    return img.get("icc-profile-data")


def _png(path, rgba: np.ndarray):
    h, w, _ = rgba.shape
    pyvips.Image.new_from_memory(rgba.tobytes(), w, h, 4, "uchar").copy(interpretation="srgb").pngsave(str(path))
    return path


@pytest.fixture(scope="module")
def art_png(tmp_path_factory):
    """Hard-edged disc + soft-edged (anti-aliased) disc + a black bar; different colours."""
    yy, xx = np.mgrid[0:H, 0:W]
    hard = (np.hypot(yy - 100, xx - 70) <= 50).astype(np.uint8) * 255
    soft = np.clip(255 * (45 - np.hypot(yy - 100, xx - 175)) / 4, 0, 255).astype(np.uint8)
    alpha = np.maximum(hard, soft)
    alpha[170:185, 20:220] = 255
    rgba = np.zeros((H, W, 4), np.uint8)
    rgba[..., :3] = (30, 160, 220)
    rgba[yy > xx, :3] = (220, 40, 30)
    rgba[170:185, 20:220, :3] = 5          # near-black: white must stay underneath (no knockout)
    rgba[..., 3] = alpha
    return _png(tmp_path_factory.mktemp("choke") / "art.png", rgba)


def _make(tmp_path, src, icc, r):
    out = tmp_path / f"r{r}.tif"
    res = make_spot_tiff(src, out, width_mm=W * 25.4 / DPI, icc=icc, choke_radius_px=r, dpi=DPI)
    arr = tifffile.imread(out)
    return res, out, arr[..., :4], arr[..., 4], 255 - arr[..., 5]   # W1 stored inverted (0 = full ink)


@pytest.mark.parametrize("r", [1, 2])
def test_w1_is_photoshop_contract_of_the_artwork_selection(tmp_path, art_png, cmyk_icc, r):
    res, out, _, alpha, w1 = _make(tmp_path, art_png, cmyk_icc, r)
    assert (res["width_px"], res["height_px"]) == (W, H) and res["choke_radius_px"] == r
    assert np.array_equal(w1, white_from_alpha(alpha, r))
    # Independent check of a round (disk) contraction: a fully selected pixel keeps full white
    # exactly when no unselected pixel lies within distance r (pixels outside the canvas count as unselected).
    selected = np.pad((alpha == 255).astype(np.uint8), 1)
    dist = cv2.distanceTransform(selected, cv2.DIST_L2, cv2.DIST_MASK_PRECISE)[1:-1, 1:-1]
    hard_zone = np.zeros_like(alpha, bool)
    hard_zone[:, :125] = True                      # hard-edged disc only (soft edges checked separately)
    assert np.array_equal((w1 == 255)[hard_zone], (dist > r)[hard_zone])
    # The inspector reads the setting back from the file.
    spot = inspect(out)["pixels"]["spots"][0]
    assert spot["choke"]["radius_px"] == r and spot["choke"]["byte_identical"]


def test_contraction_inset_is_r_px_at_every_angle(tmp_path, art_png, cmyk_icc):
    """Hard disc of radius 50 px: the white disc must be 50 - r px at every angle (round, not square)."""
    for r in (1, 2):
        _, _, _, alpha, w1 = _make(tmp_path, art_png, cmyk_icc, r)
        for deg in range(0, 360, 15):
            t = np.deg2rad(deg)
            def reach(ch):
                d = 0.0
                while ch[int(round(100 + (d + 0.5) * np.sin(t))), int(round(70 + (d + 0.5) * np.cos(t)))] == 255:
                    d += 0.5
                return d
            inset = reach(alpha) - reach(w1)
            assert r - 1 <= inset <= r + 1, (r, deg, inset)


def test_choke_changes_only_the_white(tmp_path, art_png, cmyk_icc):
    """Artwork (CMYK) and transparency are byte-identical for every setting; only W1 changes."""
    runs = {r: _make(tmp_path, art_png, cmyk_icc, r) for r in (0, 1, 2)}
    for r in (1, 2):
        assert np.array_equal(runs[r][2], runs[0][2])   # CMYK
        assert np.array_equal(runs[r][3], runs[0][3])   # transparency
    assert np.array_equal(runs[0][4], runs[0][3])       # 0 px = W1 equals the selection itself
    w0, w1, w2 = runs[0][4], runs[1][4], runs[2][4]
    assert (w1 <= w0).all() and (w2 <= w1).all() and w2.sum() < w1.sum() < w0.sum()


def test_soft_edges_preserved_and_white_never_outside_art(tmp_path, art_png, cmyk_icc):
    for r in (1, 2):
        _, _, cmyk, alpha, w1 = _make(tmp_path, art_png, cmyk_icc, r)
        assert (w1 <= alpha).all()                                   # no white outside the artwork
        soft_zone = w1[:, 125:]
        assert ((soft_zone > 0) & (soft_zone < 255)).sum() > 100     # anti-aliased edge kept, not thresholded
        assert len(np.unique(soft_zone)) > 20
        bar = (slice(170 + r, 185 - r), slice(20 + r, 220 - r))
        assert (w1[bar] == 255).all() and (cmyk[bar][..., 3] > 200).all()   # black art keeps full white under it


def test_negative_choke_rejected(tmp_path, art_png, cmyk_icc):
    with pytest.raises(ValueError):
        _make(tmp_path, art_png, cmyk_icc, -1)

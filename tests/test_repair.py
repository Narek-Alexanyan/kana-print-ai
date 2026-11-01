"""J1 bad-PNG repair (T-413): what it must fix and, above all, what it must never touch."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from kana_engine import repair
from kana_engine.lab.evalset import pngsets
from kana_engine.lab.evalset import render as r

H = W = 240
RED, WHITE, YELLOW = (220, 20, 30), (255, 255, 255), (250, 200, 0)


def rgba(cov: np.ndarray, colour, alpha_scale: float = 1.0) -> np.ndarray:
    out = np.zeros((H, W, 4), np.uint8)
    out[..., :3] = colour
    out[..., 3] = np.clip(np.rint(cov * alpha_scale * 255), 0, 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def put(img: np.ndarray, cov: np.ndarray, colour, alpha: float = 1.0) -> np.ndarray:
    """Straight-alpha 'over' of one flat layer onto img."""
    a0 = img[..., 3].astype(np.float64) / 255
    a1 = cov * alpha
    out_a = a1 + a0 * (1 - a1)
    pm = np.asarray(colour, np.float64) * a1[..., None] + img[..., :3] * (a0 * (1 - a1))[..., None]
    c = np.where(out_a[..., None] > 0, pm / np.maximum(out_a, 1e-9)[..., None], 0)
    res = np.dstack([np.rint(c), np.rint(out_a * 255)]).clip(0, 255).astype(np.uint8)
    res[res[..., 3] == 0, :3] = 0
    return res


def _under(img: np.ndarray, cov: np.ndarray, colour, alpha: float) -> np.ndarray:
    """A background layer below the artwork (left-over background)."""
    a_art = img[..., 3].astype(np.float64) / 255
    a_bg = cov * alpha
    out_a = a_art + a_bg * (1 - a_art)
    pm = img[..., :3] * a_art[..., None] + np.asarray(colour, np.float64) * (a_bg * (1 - a_art))[..., None]
    c = np.where(out_a[..., None] > 0, pm / np.maximum(out_a, 1e-9)[..., None], 0)
    res = np.dstack([np.rint(c), np.rint(out_a * 255)]).clip(0, 255).astype(np.uint8)
    res[res[..., 3] == 0, :3] = 0
    return res


def halo_cov(cov: np.ndarray, width: float = 5.0) -> np.ndarray:
    inside = (cov >= 0.5).astype(np.uint8)
    d = cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5)
    return np.clip(1 - d / width, 0, 1) * (d > 0)


DISC = r.disc(H, W, 120, 120, 60)


def test_clean_png_is_left_alone():
    img = rgba(DISC, RED)
    res = repair.repair(img)
    assert res.status == repair.NO_CHANGE
    assert np.array_equal(res.rgba, img)


def test_opaque_image_without_checkerboard_is_not_applicable():
    img = np.full((H, W, 4), 255, np.uint8)
    img[..., :3] = (10, 120, 200)
    res = repair.repair(img)
    assert res.status == repair.NOT_APPLICABLE
    assert res.rgba is None


def test_drawn_checkerboard_becomes_transparent():
    yy, xx = np.mgrid[0:H, 0:W]
    board = np.where((((yy // 10) + (xx // 10)) % 2).astype(bool)[..., None], 204, 255).astype(np.float64)
    a = DISC[..., None]
    rgb = np.rint(np.asarray(RED) * a + board * (1 - a)).astype(np.uint8)
    img = np.dstack([rgb, np.full((H, W), 255, np.uint8)])
    res = repair.repair(img)
    assert res.status == repair.REPAIRED
    assert "J1_FAKE_TRANSPARENCY" in res.reasons
    out_a = res.rgba[..., 3] >= 128
    gt = DISC >= 0.5
    assert (out_a & gt).sum() / (out_a | gt).sum() > 0.99


def test_halo_and_faint_fragments_removed_detail_kept():
    art = rgba(DISC, RED)
    dot = r.disc(H, W, 200, 30, 3)  # a small detached red detail (like a letter dot): must stay
    art = put(art, dot, RED)
    frag = r.disc(H, W, 30, 200, 8)  # faint left-over background piece: removed
    lay = np.maximum(halo_cov(DISC) * 0.8, frag * 0.6)
    img = _under(art, lay, WHITE, 1.0)
    res = repair.repair(img)
    assert res.metrics["old_background"]["rgb"] == [255, 255, 255]
    out = res.rgba
    assert out[200, 30, 3] == 0  # fragment
    ring = (halo_cov(DISC) > 0.3) & (DISC < 0.02)
    assert (out[..., 3][ring] < 32).mean() > 0.95  # halo
    assert out[30, 200, 3] > 200 and tuple(out[30, 200, :3]) == RED  # detail kept
    assert out[120, 120, 3] == 255


def test_white_letters_inside_a_red_disc_survive_a_white_halo():
    """GEEK DJ case: artwork in the old background colour, fully inside the shape, is never touched."""
    letters = r.rect(H, W, 90, 105, 150, 135)
    art = put(rgba(DISC, RED), letters, WHITE)
    img = _under(art, halo_cov(DISC) * 0.8, WHITE, 1.0)
    res = repair.repair(img)
    out = res.rgba
    inner = letters >= 0.99
    assert (out[..., 3][inner] == 255).all()
    assert (out[..., :3][inner] == 255).all()


def test_solid_outline_in_any_colour_is_not_mistaken_for_background():
    fill = r.disc(H, W, 120, 120, 56)
    img = put(rgba(r.disc(H, W, 120, 120, 62), RED), fill, YELLOW)  # 6 px solid red outline
    res = repair.repair(img)
    assert res.status == repair.NO_CHANGE


def test_uniform_partial_alpha_is_hardened():
    img = rgba(DISC, RED, alpha_scale=0.6)
    res = repair.repair(img)
    assert res.status == repair.REPAIRED
    assert res.rgba[120, 120, 3] >= 250
    assert res.rgba[60, 120, 3] < 255 or res.rgba[59, 120, 3] < 255  # the edge stays anti-aliased


def test_glow_is_kept_semi_transparent():
    glow = r.blur(r.disc(H, W, 120, 120, 70), 12)
    img = put(rgba(glow, YELLOW, 0.7), DISC, RED)
    res = repair.repair(img)
    assert res.status == repair.NO_CHANGE
    assert np.array_equal(res.rgba, img)


def test_solid_background_coloured_piece_is_listed_not_removed():
    art = rgba(DISC, RED)
    piece = r.disc(H, W, 30, 205, 12)
    lay = np.maximum(halo_cov(DISC) * 0.8, piece)
    img = _under(art, lay, WHITE, 1.0)
    res = repair.repair(img)
    assert res.rgba[205, 30, 3] == 255
    assert any(d["kind"] == "solid_background_coloured_piece" for d in res.decisions)


def test_rejects_wrong_input():
    with pytest.raises(ValueError):
        repair.repair(np.zeros((4, 4, 3), np.uint8))


def test_pngset_plan_is_stable_and_holdout_refused_for_tuning(tmp_path):
    ids = [i for i, *_ in pngsets.item_plan(pngsets.SETS["png_tuning_v1"])]
    assert len(ids) == len(pngsets.PLAN) == len(set(ids))
    assert ids[0] == "pt1-01-flat_logo-halo+fragments"
    with pytest.raises(ValueError, match="held-out"):
        pngsets.open_set("png_holdout_v1", "tuning", tmp_path)
    with pytest.raises(ValueError, match="tuning set"):
        pngsets.open_set("png_tuning_v1", "evaluation", tmp_path)


def test_bad_png_generator_is_deterministic():
    spec = pngsets.SETS["png_tuning_v1"]
    _, recipe, defects, seed = pngsets.item_plan(spec)[0]
    from kana_engine.lab.evalset import designs as D

    one = pngsets.make_bad(D.make(recipe, seed, spec.vocab), defects, seed)
    two = pngsets.make_bad(D.make(recipe, seed, spec.vocab), defects, seed)
    assert np.array_equal(one.rgba, two.rgba) and np.array_equal(one.defects, two.defects)
    assert (one.defects & pngsets.HALO).any() and (one.defects & pngsets.FRAGMENT).any()


def _logo_with_caption(px: int, scale: float = 1.0) -> tuple[np.ndarray, np.ndarray]:
    h = w = 400
    disc = r.disc(h, w, 200, 170, 120)
    img = np.zeros((h, w, 4), np.uint8)
    img[..., :3] = RED
    img[..., 3] = np.rint(disc * 255).astype(np.uint8)
    cap = r.place(h, w, r.text("Երևան Studio i;", px), 60, 320)
    a = img[..., 3] / 255.0
    na = cap + a * (1 - cap)
    col = (np.array([250, 250, 250]) * cap[..., None] + img[..., :3] * (a * (1 - cap))[..., None]) / np.maximum(
        na, 1e-9
    )[..., None]
    out = np.dstack([np.rint(col), np.rint(na * 255 * scale)]).clip(0, 255).astype(np.uint8)
    return out, cap > 0.5


@pytest.mark.parametrize("px", [12, 14, 18])
def test_white_caption_survives_partial_alpha(px):
    """Regression (png_holdout_v1, item 16): thin white letters in a semi-transparent image were removed as
    'faint fragments'."""
    img, cap = _logo_with_caption(px, 0.6)
    res = repair.repair(img)
    assert not any(c["kind"] == repair.K_FRAGMENT for c in res.changes)
    assert (res.rgba[..., 3][cap] > 0).all()


@pytest.mark.parametrize("px", [12, 14, 18])
def test_white_caption_survives_a_white_halo(px):
    """Detached text in the old background colour (white caption under a logo cut from white) is not a fragment."""
    img, cap = _logo_with_caption(px)
    disc = r.disc(400, 400, 200, 170, 120)
    inside = (disc >= 0.5).astype(np.uint8)
    d = cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5)
    halo = np.clip(1 - d / 5, 0, 1) * (d > 0) * 0.8
    res = repair.repair(_under(img, halo, WHITE, 1.0))
    assert (res.rgba[..., 3][cap] >= 128).mean() > 0.98


def test_generated_checkerboard_with_uneven_tiles_and_white_art():
    """Real ChatGPT case (founder, 2026-11-01): a drawn board whose tiles vary from tile to tile, with blended
    seams, behind WHITE artwork. No exact pattern fits; the board is removed by its grey levels."""
    rng = np.random.default_rng(7)
    h = w = 260
    cell = 13
    ty, tx = np.mgrid[0:h, 0:w] // cell
    dark = rng.uniform(158, 170, (ty.max() + 1, tx.max() + 1))
    light = rng.uniform(194, 212, (ty.max() + 1, tx.max() + 1))
    board = np.where(((ty + tx) % 2).astype(bool), dark[ty, tx], light[ty, tx])
    board = cv2.blur(board, (3, 3)) + rng.normal(0, 1.5, (h, w))
    ring = np.clip(r.disc(h, w, 130, 130, 70) - r.disc(h, w, 130, 130, 62), 0, 1)
    grey = board * (1 - ring) + 252 * ring
    rgb = np.repeat(np.clip(np.rint(grey), 0, 255)[..., None], 3, axis=2).astype(np.uint8)
    img = np.dstack([rgb, np.full((h, w), 255, np.uint8)])
    res = repair.repair(img)
    assert "J1_FAKE_TRANSPARENCY_GENERATED" in res.reasons
    out, gt = res.rgba[..., 3] >= 128, ring >= 0.5
    assert (out & gt).sum() / (out | gt).sum() > 0.95
    assert (res.rgba[..., 3][ring < 0.02] == 0).mean() > 0.99

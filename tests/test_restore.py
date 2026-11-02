"""J3a flat-art restoration (T-414): what it must clean, and what it must never lose."""

from __future__ import annotations

import numpy as np
import pytest

from kana_engine import restore
from kana_engine.lab.evalset import compare_restore
from kana_engine.lab.evalset import designs as D
from kana_engine.lab.evalset import render as r
from kana_engine.lab.evalset import restoresets as RS

H = W = 160
RED = (220, 20, 30)


def rgba(cov: np.ndarray, colour, scale: float = 1.0) -> np.ndarray:
    out = np.zeros((*cov.shape, 4), np.uint8)
    out[..., :3] = colour
    out[..., 3] = np.clip(np.rint(cov * scale * 255), 0, 255).astype(np.uint8)
    out[out[..., 3] == 0, :3] = 0
    return out


def iou(a: np.ndarray, b: np.ndarray) -> float:
    return float((a & b).sum() / max((a | b).sum(), 1))


def test_clean_shape_is_enlarged_faithfully():
    disc = r.disc(H, W, 80, 80, 50)
    res = restore.restore(rgba(disc, RED), scale=2)
    assert res.status == restore.RESTORED
    assert res.rgba.shape == (2 * H, 2 * W, 4)
    big = r.disc(2 * H, 2 * W, 160, 160, 100) >= 0.5
    assert iou(res.rgba[..., 3] >= 128, big) > 0.99
    assert res.palette == [list(RED)]


def test_grey_dirt_is_flattened_to_the_clean_colour():
    disc = r.disc(H, W, 80, 80, 60)
    img = rgba(disc, (255, 255, 255))
    rng = np.random.default_rng(1)
    dirt = (rng.random((H, W)) < 0.25) & (disc > 0.99)
    img[dirt, :3] = 225
    res = restore.restore(img, scale=2)
    inside = r.disc(2 * H, 2 * W, 160, 160, 110) >= 0.99
    assert (res.rgba[..., :3][inside] == 255).all()


def rings_with_gap() -> np.ndarray:
    outer = np.clip(r.disc(H, W, 80, 80, 60) - r.disc(H, W, 80, 80, 52), 0, 1)
    inner = np.clip(r.disc(H, W, 80, 80, 48) - r.disc(H, W, 80, 80, 40), 0, 1)
    return np.maximum(outer, inner)  # a 4 px gap between the rings


def test_debris_in_a_gap_is_removed_and_the_gap_stays_open():
    cov = np.maximum(rings_with_gap(), r.line(H, W, (130, 77), (130, 83), 1.2))  # torn piece inside the gap
    res = restore.restore(rgba(cov, RED), scale=2)
    assert res.rgba[2 * 80, 2 * 130, 3] < 64
    gap = (r.disc(2 * H, 2 * W, 160, 160, 102) - r.disc(2 * H, 2 * W, 160, 160, 98)) > 0.99
    assert (res.rgba[..., 3][gap] < 128).mean() > 0.95
    assert any(c["kind"] == "debris_removed" for c in res.changes)


def test_smear_in_a_gap_is_cleared():
    cov = rings_with_gap()
    smear = (r.disc(H, W, 80, 80, 52) - r.disc(H, W, 80, 80, 48)) * 0.5
    img = rgba(np.maximum(cov, smear), RED)
    res = restore.restore(img, scale=2)
    gap = (r.disc(2 * H, 2 * W, 160, 160, 102) - r.disc(2 * H, 2 * W, 160, 160, 98)) > 0.99
    assert (res.rgba[..., 3][gap] < 128).mean() > 0.9


def test_small_text_next_to_a_shape_is_not_debris():
    cov = r.disc(H, W, 80, 60, 40)
    text = r.place(H, W, r.text("Երևան i;", 12), 40, 104)
    img = rgba(np.maximum(cov, text), RED)
    res = restore.restore(img, scale=2)
    plain = np.kron(text >= 0.5, np.ones((2, 2), bool))  # where the letters are, at 2x
    base = compare_restore.upscale_baseline(img, 2)
    # 1-px strokes thin slightly under smoothing; never much more than a plain enlargement loses
    assert (res.rgba[..., 3][plain] >= 128).mean() >= (base[..., 3][plain] >= 128).mean() - 0.1
    assert not any(c["kind"] == "debris_removed" for c in res.changes)


def test_faint_hairline_is_not_lost():
    cov = np.maximum(r.disc(H, W, 50, 80, 30), r.line(H, W, (100, 20), (100, 140), 1.0) * 0.45)
    res = restore.restore(rgba(cov, RED), scale=2)
    assert (res.rgba[40:280, 199:202, 3] >= 64).any(axis=1).mean() > 0.9  # kept at least as a plain enlargement would


def test_pinhole_filled_but_letter_counter_kept():
    cov = r.rect(H, W, 20, 20, 140, 140)
    cov[50, 50] = 0.0  # 1 px dirt hole
    cov = np.clip(cov - r.disc(H, W, 100, 100, 6), 0, 1)  # a counter-sized hole
    res = restore.restore(rgba(cov, RED), scale=2)
    assert res.rgba[100, 100, 3] == 255
    assert res.rgba[200, 200, 3] == 0


def test_gradient_artwork_is_not_applicable():
    t = np.linspace(0, 1, W)[None, :, None]
    img = np.zeros((H, W, 4), np.uint8)
    img[..., :3] = np.rint(np.asarray(RED) * (1 - t) + np.asarray((20, 40, 200)) * t).astype(np.uint8)
    img[..., 3] = 255
    res = restore.restore(img, scale=2)
    assert res.status == restore.NOT_APPLICABLE and res.rgba is None


def test_rejects_wrong_input_and_huge_output():
    with pytest.raises(ValueError):
        restore.restore(np.zeros((4, 4, 3), np.uint8), scale=2)
    with pytest.raises(ValueError):
        restore.restore(np.zeros((4000, 4000, 4), np.uint8), scale=4)


def test_restore_sets_plan_and_purpose(tmp_path):
    ids = [i for i, *_ in RS.item_plan(RS.SETS["restore_tuning_v1"])]
    assert len(ids) == len(RS.PLAN) == len(set(ids))
    with pytest.raises(ValueError, match="held-out"):
        RS.open_set("restore_holdout_v1", "tuning", tmp_path)
    spec = RS.SETS["restore_tuning_v1"]
    _, recipe, f, dmg, seed = RS.item_plan(spec)[9]
    one = RS.make_damaged(RS.make_design(recipe, seed, spec.vocab), f, dmg, seed)
    two = RS.make_damaged(RS.make_design(recipe, seed, spec.vocab), f, dmg, seed)
    assert np.array_equal(one.rgba, two.rgba) and np.array_equal(one.masks, two.masks)
    assert one.gt.shape[0] == one.rgba.shape[0] * f
    assert D.CATEGORIES  # designs module stays importable alongside

"""Shared matte step (kana_engine.matte, T-402 #8): artwork-protection rules, with a fake model. No weights."""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from kana_engine import matte as M
from kana_engine.adapters.registry import ADAPTERS

from .matte_fixtures import black_bg_design, compose, flat_logo, iou


class FakeMatter:
    """A Matter whose answer is fixed in advance (what a model 'would' say)."""

    info = ADAPTERS["birefnet-general"]

    def __init__(self, alpha: np.ndarray):
        self.alpha = alpha

    def version(self) -> str:
        return "fake"

    def matte(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        assert rgb.shape[:2] == self.alpha.shape
        return self.alpha.copy()


def _fringe(alpha: np.ndarray, gt: np.ndarray) -> float:
    outside = ~cv2.dilate((gt > 0).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return float((alpha[outside] >= 13).mean())


def test_matter_protocol_fake_is_valid():
    from kana_engine.adapters.protocols import Matter

    assert isinstance(FakeMatter(np.zeros((2, 2), np.uint8)), Matter)


# --- background colour -------------------------------------------------------------------------------------


def test_background_colour_plain_and_busy():
    rgb, gt = flat_logo(800)
    assert M.background_colour(rgb, gt).tolist() == [255, 255, 255]
    rng = np.random.default_rng(1)
    busy = rng.integers(0, 255, rgb.shape, dtype=np.uint8)
    assert M.background_colour(busy, np.zeros(gt.shape, np.uint8)) is None
    # the model keeps the whole frame: no border background to measure
    assert M.background_colour(rgb, np.full(gt.shape, 255, np.uint8)) is None


# --- rule 1: plain backgrounds -----------------------------------------------------------------------------


def _panel_only_model(ring, stripes):
    """The real failure seen with BiRefNet-general (1024) on C2: it kept only the white panel."""
    panel_only = np.zeros(ring.shape, np.uint8)
    panel_only[210:391, 190:411] = 255
    panel_only[stripes > 0] = 0
    return panel_only


def test_dropped_artwork_is_flagged_not_silently_changed():
    rgb, ring, stripes = black_bg_design(600)
    model = _panel_only_model(ring, stripes)
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    assert res.background == "#000000"
    assert "MATTE_DROPPED_ARTWORK" in {f["code"] for f in res.findings}
    assert res.dropped > 50_000 and res.restored == 0
    assert (res.alpha[ring > 200] == 0).all()  # default: the model's answer stands, the reviewer decides
    # Pure-black stripes on a pure-black background have the background colour: like letter counters, they are
    # the model's call (here: dropped). Known limitation, see docs/research/birefnet_t402.md.
    assert (res.alpha[stripes > 0] < 128).all()


def test_restore_dropped_option_keeps_the_artwork():
    rgb, ring, stripes = black_bg_design(600)
    res = M.matte_opaque(
        rgb, FakeMatter(_panel_only_model(ring, stripes)), threads=1, rules=M.MatteRules(restore_dropped=True)
    )
    disc = np.zeros(ring.shape, np.uint8)
    cv2.circle(disc, (300, 300), 200, 255, -1)
    art = (disc > 0) & (stripes == 0)  # stripes have the background colour: never restored by colour rules
    assert (res.alpha[art] >= 128).mean() > 0.999
    assert (res.alpha[ring > 200] >= 128).mean() > 0.99
    assert res.alpha[:20, :20].max() == 0 and res.restored > 50_000


def test_model_blob_over_small_text_is_opened_by_the_colour_mix():
    """A model that sees a line of small text as one blob: the gaps and counters open up."""
    rgb, gt = flat_logo(1600)
    blob = cv2.dilate(gt, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (31, 31)))
    res = M.matte_opaque(rgb, FakeMatter(blob), threads=1)
    text = (slice(610, 680), slice(770, 1500))
    assert iou(blob[text], gt[text]) < 0.5  # the fake really is a blob
    ink = gt[text] >= 128
    open_bg = M._border_connected(gt < 128)[text]  # gaps between letters, reachable from the background
    counters = (gt[text] < 128) & ~open_bg  # enclosed holes: rule 1c leaves them to the model
    assert (res.alpha[text][ink] >= 128).mean() > 0.99
    assert (res.alpha[text][open_bg] < 13).mean() > 0.99
    assert (res.alpha[text][counters] == blob[text][counters]).all()
    far_open = M._border_connected(gt < 128) & ~cv2.dilate((gt > 0).astype(np.uint8), np.ones((5, 5))).astype(bool)
    assert (res.alpha[far_open] >= 13).mean() < 0.001  # no halo in the open background
    assert res.removed > 10_000
    assert "MATTE_REMOVED_KEPT_AREA" in {f["code"] for f in res.findings}  # big change: a person checks it


def test_antialiased_edges_follow_the_true_coverage():
    """A hard model mask is softened on its inner edge to the true coverage; nothing is added outside it."""
    rgb, gt = flat_logo(1600)
    model = (gt >= 128).astype(np.uint8) * 255
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    inner_edge = (gt >= 128) & (gt < 255)
    assert np.abs(res.alpha[inner_edge].astype(int) - gt[inner_edge]).mean() < 20
    assert (res.alpha <= model).all()


def test_enclosed_background_colour_is_left_to_the_model():
    """White inside an orange ring on white: hole or intentional white? Only the model can say."""
    n = 400
    ring = np.zeros((n, n), np.uint8)
    cv2.circle(ring, (200, 200), 150, 255, 40, cv2.LINE_AA)
    rgb, gt = compose([(ring, (232, 93, 4))], (255, 255, 255), (n, n))
    inner = np.zeros((n, n), bool)
    cv2.circle(inner.view(np.uint8), (200, 200), 100, 1, -1)
    kept = gt.copy()
    kept[inner] = 255
    assert (M.matte_opaque(rgb, FakeMatter(kept), threads=1).alpha[inner] == 255).all()
    assert (M.matte_opaque(rgb, FakeMatter(gt), threads=1).alpha[inner] == 0).all()


def test_black_outline_on_black_background_is_never_removed_by_the_rules():
    """C2 rule: a pure-black outline the model kept stays, even though it has the background colour."""
    n = 400
    rgb = np.zeros((n, n, 3), np.uint8)
    cv2.circle(rgb, (200, 200), 120, (30, 160, 60), -1)
    model = np.zeros((n, n), np.uint8)
    cv2.circle(model, (200, 200), 140, 255, -1)  # the model keeps the shape plus a 20 px black outline
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    outline = (model > 0) & (rgb.max(axis=2) == 0)
    assert outline.sum() > 10_000
    assert (res.alpha[outline] == 255).all()


def test_light_halo_pixels_are_removed_but_light_ink_is_kept():
    n = 300
    shape = np.zeros((n, n), np.uint8)
    cv2.rectangle(shape, (100, 100), (200, 200), 255, -1)
    rgb, gt = compose([(shape, (225, 225, 225))], (255, 255, 255), (n, n))  # light grey ink, d = 30
    model = cv2.dilate(gt, np.ones((15, 15), np.uint8))  # fat mask: a 7 px white halo around the ink
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    assert (res.alpha[gt == 255] == 255).all()
    assert _fringe(res.alpha, gt) == 0.0


def _glow(n=600, bg=(0, 0, 0)):
    yy, xx = np.mgrid[0:n, 0:n]
    glow = (255 * np.exp(-((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (2 * (n / 8) ** 2))).astype(np.uint8)
    return compose([(glow, (255, 170, 40))], bg, (n, n))


@pytest.mark.parametrize("bg", [(0, 0, 0), (255, 255, 255)])
def test_soft_glow_is_left_as_the_model_made_it(bg):
    """Measured with the real models: restoring a glow's dropped tail made it opaque fog. Default rules don't."""
    rgb, gt = _glow(bg=bg)
    model = np.where(gt >= 100, 255, 0).astype(np.uint8)  # a model that cuts the glow at ~40 %
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    tail = (gt > 5) & (gt < 100)
    assert (res.alpha[tail] == 0).all()
    assert res.restored == 0


def test_dropped_drop_shadow_is_flagged():
    """Held-out finding (h7): the model drops a soft shadow while keeping the box; that must not be silent."""
    n = 400
    box = np.zeros((n, n), np.uint8)
    cv2.rectangle(box, (100, 100), (280, 240), 255, -1)
    shadow = (cv2.GaussianBlur(np.roll(box, (15, 15), (0, 1)), (0, 0), 8) * 0.55).astype(np.uint8)
    rgb, gt = compose([(shadow, (0, 0, 0)), (box, (20, 110, 200))], (255, 255, 255), (n, n))
    res = M.matte_opaque(rgb, FakeMatter(box), threads=1)  # model keeps only the box
    assert "MATTE_DROPPED_ARTWORK" in {f["code"] for f in res.findings}
    clean = M.matte_opaque(rgb, FakeMatter(gt), threads=1)  # model keeps the shadow too
    assert "MATTE_DROPPED_ARTWORK" not in {f["code"] for f in clean.findings}


def test_wide_soft_area_is_flagged_but_antialiased_text_is_not():
    rgb, gt = _glow()
    assert "MATTE_SOFT_AREA" in {f["code"] for f in M.matte_opaque(rgb, FakeMatter(gt), threads=1).findings}
    rgb, gt = flat_logo(400)  # small, text-heavy: many anti-aliased edge pixels, no wide soft area
    assert "MATTE_SOFT_AREA" not in {f["code"] for f in M.matte_opaque(rgb, FakeMatter(gt), threads=1).findings}


def test_rules_never_change_rgb_and_can_be_switched_off():
    rgb, gt = flat_logo(800)
    before = rgb.copy()
    blob = cv2.dilate(gt, np.ones((21, 21), np.uint8))
    off = M.matte_opaque(rgb, FakeMatter(blob), threads=1, rules=M.MatteRules(anti_halo=False, dark_guard=False))
    np.testing.assert_array_equal(rgb, before)
    assert (off.alpha == blob).all()  # model answer untouched


def test_busy_background_keeps_the_model_answer():
    rng = np.random.default_rng(3)
    rgb = rng.integers(80, 255, (200, 200, 3), dtype=np.uint8)
    model = np.zeros((200, 200), np.uint8)
    model[50:150, 50:150] = 255
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    assert res.background is None and (res.alpha == model).all()
    assert [f["code"] for f in res.findings] == ["MATTE_APPROVAL_REQUIRED", "MATTE_BUSY_BACKGROUND"]


# --- rule 2: dark guard ------------------------------------------------------------------------------------


def test_dark_guard_never_fills_counters_on_a_near_black_background():
    """Held-out finding (h5): on a dark-grey background, letter counters are near-black too; they stay holes."""
    n = 200
    rgb = np.full((n, n, 3), 58, np.uint8)  # dark grey background
    ring = np.zeros((n, n), np.uint8)
    cv2.circle(ring, (100, 100), 60, 255, 14)  # a black "O"
    rgb[ring > 0] = 5
    model = ring.copy()  # the model keeps the letter, counter dropped
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    counter = np.zeros((n, n), np.uint8)
    cv2.circle(counter, (100, 100), 45, 255, -1)
    assert res.background == "#3a3a3a" and (res.alpha[counter > 0] == 0).all() and res.dark_restored == 0


def test_dark_guard_restores_enclosed_black_only():
    alpha = np.full((9, 9), 255, np.uint8)
    rgb = np.full((9, 9, 3), 200, np.uint8)
    rgb[0, :] = rgb[:, 0] = 0  # dark background touching the border
    alpha[0, :] = alpha[:, 0] = 0
    rgb[4, 4] = 0  # enclosed black detail the model dropped
    alpha[4, 4] = 0
    assert M.dark_guard(alpha, rgb) == 1
    assert alpha[4, 4] == 255 and alpha[0, 3] == 0 and alpha[3, 0] == 0


def test_dark_guard_applies_without_plain_background():
    rng = np.random.default_rng(4)
    rgb = rng.integers(100, 255, (60, 60, 3), dtype=np.uint8)
    rgb[25:35, 25:35] = 0
    model = np.full((60, 60), 255, np.uint8)
    model[25:35, 25:35] = 0  # the model punched out the black square
    res = M.matte_opaque(rgb, FakeMatter(model), threads=1)
    assert res.background is None and res.dark_restored == 100 and (res.alpha == 255).all()


@pytest.mark.parametrize("w", [64, 1])
def test_tiny_images_do_not_crash(w):
    rgb = np.full((w, w, 3), 255, np.uint8)
    res = M.matte_opaque(rgb, FakeMatter(np.zeros((w, w), np.uint8)), threads=1)
    assert res.alpha.shape == (w, w)


# --- lab wiring: run option, isolated matte task -----------------------------------------------------------


@pytest.mark.parametrize("bad", ["no-such-model", "realesrgan-x4plus"])
def test_run_rejects_unknown_or_wrong_role_matte_model(tmp_path, fixtures_dir, bad):
    from kana_engine.core.errors import KanaError
    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run

    with pytest.raises(KanaError):
        run(fixtures_dir / "manifest.yaml", ["p2"], tmp_path, Limits(), tmp_path / "models", matte_model=bad)
    assert not any(tmp_path.iterdir())  # refused before any work


def test_matte_task_without_weights_is_skipped_not_crash(tmp_path):
    from kana_engine.core import imageops as io
    from kana_engine.core.errors import SKIP_CODES
    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run_task

    rgb, _ = flat_logo(200)
    io.from_numpy(rgb).pngsave(str(tmp_path / "rgb.png"))
    r = run_task(
        {
            "kind": "matte",
            "rgb": str(tmp_path / "rgb.png"),
            "alpha_out": str(tmp_path / "alpha.png"),
            "matte_model": "birefnet-general-512",
            "models_dir": str(tmp_path / "no-models"),
            "allow_non_commercial": False,
            "limits": Limits().model_dump(),
        },
        tmp_path / "task",
        "matte",
        Limits(),
    )
    assert not r["ok"] and r["error"]["code"] in {c.value for c in SKIP_CODES}
    assert not (tmp_path / "alpha.png").exists()


def test_load_matter_rejects_non_matte_ids(tmp_path):
    from kana_engine.core.errors import KanaError

    with pytest.raises(KanaError):
        M.load_matter("lanczos3", tmp_path)


# --- merge-readiness: approval and no silent damage --------------------------------------------------------


@pytest.mark.parametrize("case", ["logo", "c2", "glow", "busy"])
def test_every_result_requires_manual_approval(case):
    """Even a perfect model answer never comes out PASS: AI background removal is experimental."""
    if case == "logo":
        rgb, gt = flat_logo(400)
    elif case == "c2":
        rgb, _, _ = black_bg_design(300)
        gt = (rgb.max(axis=2) > 0).astype(np.uint8) * 255
    elif case == "glow":
        rgb, gt = _glow(300)
    else:
        rng = np.random.default_rng(5)
        rgb = rng.integers(0, 255, (100, 100, 3), dtype=np.uint8)
        gt = np.full((100, 100), 255, np.uint8)
    res = M.matte_opaque(rgb, FakeMatter(gt), threads=1)
    assert res.findings[0]["code"] == "MATTE_APPROVAL_REQUIRED" and res.findings[0]["severity"] == "warning"
    assert res.review()["status"].startswith("manual approval required")


@pytest.mark.parametrize("ink", [(255, 170, 40), (0, 0, 0)])
def test_correctly_kept_glow_or_shadow_on_white_is_barely_touched(ink):
    """Merge review finding: the rules used to erase a correct glow's faint tail on white (-7.8 % alpha mass)."""
    rgb, gt = _glow(600, bg=(255, 255, 255)) if ink != (0, 0, 0) else _shadow_on_white()
    res = M.matte_opaque(rgb, FakeMatter(gt), threads=1)
    drop = np.clip(gt.astype(int) - res.alpha, 0, None)
    assert drop.max() <= 6  # only pixels within BG_NOISE of the background colour (true alpha < ~2 %)
    assert res.alpha_removed < 0.03 and res.alpha_added == 0  # measured: glow 1.7 %, soft shadow 2.4 %


def test_correct_counters_and_black_details_are_not_changed():
    rgb, gt = flat_logo(1600)  # letter counters (A, Armenian letters) and dark text
    res = M.matte_opaque(rgb, FakeMatter(gt), threads=1)
    counters = (gt == 0) & ~M._border_connected(gt < 128)
    assert counters.sum() > 1000 and (res.alpha[counters] == 0).all()
    rgb, ring, stripes = black_bg_design(600)
    gt = np.zeros(ring.shape, np.uint8)
    cv2.circle(gt, (300, 300), 216, 255, -1, cv2.LINE_AA)
    res = M.matte_opaque(rgb, FakeMatter(gt), threads=1)
    assert (res.alpha[stripes > 0] == 255).all()
    assert (res.alpha[ring > 0] == gt[ring > 0]).all()  # near-black ring left exactly as the model kept it


def _shadow_on_white(n=600):
    yy, xx = np.mgrid[0:n, 0:n]
    shadow = (140 * np.exp(-((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (2 * (n / 8) ** 2))).astype(np.uint8)
    return compose([(shadow, (0, 0, 0))], (255, 255, 255), (n, n))

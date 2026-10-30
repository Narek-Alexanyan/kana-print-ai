"""Independent fidelity guard (T-411, issue #27). Synthetic designs only; held-out sets are never used here."""

from __future__ import annotations

import ast
import json
from pathlib import Path

import numpy as np
import pytest
import pyvips

from kana_engine import guard
from kana_engine.lab.evalset import calibrate, sets
from kana_engine.lab.evalset import render as r

REPO = Path(__file__).resolve().parents[1]
WHITE, NEAR_WHITE, RED = (255, 255, 255), (253, 253, 253), (228, 0, 0)


def geek_like(h: int = 600, w: int = 600):
    """r05-type logo: red disc, white outline lettering and white brush strokes inside, near-white outside."""
    st = r.Stack(h, w)
    disc = r.disc(h, w, w / 2, h / 2, w * 0.45)
    st.over(disc, RED)
    letters = np.zeros((h, w))
    for i in range(4):  # outline 'letters': white rectangles with red counters
        x0 = 90 + i * 110
        letters = np.maximum(
            letters, np.clip(r.rect(h, w, x0, 200, x0 + 90, 300) - r.rect(h, w, x0 + 8, 208, x0 + 82, 292), 0, 1)
        )
    st.over(letters, WHITE)
    stroke = r.line(h, w, (180, 420), (430, 360), 18)
    st.over(stroke, WHITE)
    return st.compose(NEAR_WHITE), st.alpha8(), disc


def test_geek_dj_type_loss_is_blocked_and_the_exact_alpha_passes():
    rgb, gt, disc = geek_like()
    ok = guard.check(rgb, gt, 280, lossless=True)
    assert ok.status == guard.NO_LOSS_FOUND and not ok.findings
    bad = gt.copy()
    bad[:300, 300:][disc[:300, 300:] > 0.5] = 0  # the top-right wedge of the disc
    bad[210:290, 100:170] = 0  # red inside a letter
    res = guard.check(rgb, bad, 280, lossless=True)
    assert res.status == guard.BLOCKED and guard.CODE_BLOCK in res.reasons
    assert {"G1", "G2"} <= {f["rule"] for f in res.findings if f["blocking"]}
    # the print-size candidate (2.64x, as P2 makes it) is resampled to the source grid and judged the same way
    big = pyvips.Image.new_from_array(bad).resize(2.64, kernel="nearest")
    a = np.ndarray(buffer=big.write_to_memory(), dtype=np.uint8, shape=(big.height, big.width))
    res2 = guard.check(rgb, a, 280, lossless=True)
    assert res2.status == guard.BLOCKED and any("resampled" in n for n in res2.notes)


def _armenian_line():
    h, w = 160, 900
    st = r.Stack(h, w)
    marks = []
    x = 20
    for word, mark in (("Երևան", "։"), ("Գյումրի", "՞"), ("Սևան", "՛")):
        m = r.text(word, 22)
        st.over(r.place(h, w, m, x, 60), (15, 15, 15))
        x += m.shape[1] + 1
        mm = r.text(mark, 22)
        cov = r.place(h, w, mm, x, 60)
        st.over(cov, (15, 15, 15))
        marks.append(cov)
        x += mm.shape[1] + 14
    return st.compose(WHITE), st.alpha8(), marks


def test_a_lost_armenian_mark_is_blocked_or_flagged_where_it_is():
    rgb, gt, marks = _armenian_line()
    assert guard.check(rgb, gt, 60, lossless=True).status == guard.NO_LOSS_FOUND
    for cov in marks:
        a = gt.copy()
        a[cov > 0.02] = 0
        res = guard.check(rgb, a, 60, lossless=True)
        ys, xs = np.nonzero(cov > 0.02)
        hits = [f for f in res.findings if f["rule"] == "G6" or f["blocking"]]
        assert res.status in (guard.BLOCKED, guard.REVIEW_SMALL_DETAIL), res.listed_small
        assert any(
            f.get("bbox_px") and abs(f["bbox_px"][0] - xs.min()) <= 3 and abs(f["bbox_px"][1] - ys.min()) <= 3
            for f in hits
        )


def test_holes_intentional_white_and_filled_holes():
    h, w = 400, 400
    bg = (40, 90, 200)  # coloured background, so white is distinguishable here
    st = r.Stack(h, w)
    st.over(r.ring(h, w, 120, 200, 90, 50), (250, 200, 0))  # ring: transparent centre
    st.over(r.disc(h, w, 300, 200, 80), (220, 20, 30))
    fill = r.disc(h, w, 300, 200, 40)
    st.over(fill, WHITE)  # intentional white
    rgb, gt = st.compose(bg), st.alpha8()
    ok = guard.check(rgb, gt, 100, lossless=True)
    assert ok.status == guard.NO_LOSS_FOUND and ok.metrics["enclosed_transparent_regions"] >= 1
    filled = gt.copy()
    filled[r.disc(h, w, 120, 200, 50) > 0.5] = 255  # intended hole filled: background left, not an artwork loss
    assert guard.check(rgb, filled, 100, lossless=True).status != guard.BLOCKED
    lost_white = gt.copy()
    lost_white[fill > 0.02] = 0
    assert guard.check(rgb, lost_white, 100, lossless=True).status == guard.BLOCKED


def test_jpeg_noise_with_a_correct_alpha_raises_nothing():
    rgb, gt, _ = geek_like()
    jb = pyvips.Image.new_from_array(rgb).copy(interpretation="srgb").jpegsave_buffer(Q=60)
    im = pyvips.Image.new_from_buffer(jb, "")
    jrgb = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, 3)).copy()
    res = guard.check(jrgb, gt, 280, lossless=False)
    assert res.status == guard.NO_LOSS_FOUND, res.findings[:3]


def test_black_on_black_and_white_on_white_limits_are_explicit():
    h, w = 300, 400
    st = r.Stack(h, w)
    grey = r.rect(h, w, 50, 50, 350, 250)
    st.over(grey, (60, 60, 60))
    near_black = r.place(h, w, r.text("Սևան", 30), 60, 10)
    st.over(near_black, (20, 20, 20))  # within 24 levels of black: indistinguishable
    rgb, gt = st.compose((0, 0, 0)), st.alpha8()
    a = gt.copy()
    a[near_black > 0.02] = 0
    blind = guard.check(rgb, a, 100, lossless=True)
    assert blind.status == guard.NO_LOSS_FOUND
    assert guard.CODE_BLIND in blind.reasons and any("cannot see" in n for n in blind.notes)
    wedge = gt.copy()
    wedge[50:250, 200:350] = 0  # low-contrast grey artwork removed in bulk: still provably lost
    assert guard.check(rgb, wedge, 100, lossless=True).status == guard.BLOCKED
    st = r.Stack(h, w)
    st.over(r.disc(h, w, 200, 150, 100), (20, 40, 120))
    star = r.star(h, w, 290, 70, 40, 18, 5)
    st.over(star, WHITE)  # white crossing into the white exterior
    rgb, gt = st.compose(WHITE), st.alpha8()
    a = gt.copy()
    a[star > 0.02] = 0
    outside = guard.check(rgb, a, 100, lossless=True)
    assert guard.CODE_BLIND in outside.reasons  # inside part is visible (on blue), outside part never is


def test_non_uniform_background_is_not_applicable():
    g = np.random.default_rng(0)
    rgb = r.value_noise(g, 200, 300, 6)
    res = guard.check(rgb, np.zeros((200, 300), np.uint8), 100, lossless=True)
    assert res.status == guard.NOT_APPLICABLE and guard.CODE_NA in res.reasons


def test_invalid_input_never_passes():
    with pytest.raises(ValueError):
        guard.check(np.zeros((10, 10), np.uint8), np.zeros((10, 10), np.uint8), 100, lossless=True)
    with pytest.raises(ValueError):
        guard.check(np.zeros((10, 10, 3), np.uint8), np.zeros((10, 10), np.uint8), 0, lossless=True)


def test_deterministic_and_versioned():
    rgb, gt, _ = geek_like()
    a = gt.copy()
    a[:200, 300:] = 0
    one, two = guard.check(rgb, a, 280, lossless=True), guard.check(rgb, a, 280, lossless=True)
    assert one.to_dict() == two.to_dict()
    assert one.config["provisional"] and one.config["sha256"] == guard.DEFAULT.sha256()


# ------------------------------------------------------------------------------------------ blocking contract


def _write(arr: np.ndarray, p: Path) -> Path:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(arr))
    if arr.ndim == 3:
        im = im.copy(interpretation="srgb")
    im.pngsave(str(p))
    return p


def test_blocked_result_is_never_released_and_diagnostics_are_kept(tmp_path):
    rgb, gt, _ = geek_like()
    src = _write(rgb, tmp_path / "src.png")
    bad = gt.copy()
    bad[:300, 300:] = 0
    cand = _write(np.dstack([rgb, bad]), tmp_path / "cand.png")
    out = tmp_path / "out"
    res = guard.release(src, cand, out, method="birefnet", print_width_mm=280)
    assert res.blocked
    assert not (out / "output.png").exists()
    assert (out / "candidate_birefnet.png").is_file() and (out / "loss_overlay.png").is_file()
    g = json.loads((out / "guard.json").read_text())
    assert g["status"] == guard.BLOCKED and g["released_as_output"] is False and g["findings"]
    assert g["source"]["sha256"] and g["candidate"]["sha256"]
    with pytest.raises(ValueError, match="who and why"):
        guard.override(out, method="birefnet", who="", why="x", accepted=res.blocking_ids())
    with pytest.raises(ValueError, match="every blocking finding"):
        guard.override(out, method="birefnet", who="founder", why="test", accepted=res.blocking_ids()[:1])
    assert not (out / "output.png").exists()
    p = guard.override(out, method="birefnet", who="founder", why="customer confirmed", accepted=res.blocking_ids())
    assert p.is_file() and json.loads((out / "override.json").read_text())["status"] == "RELEASED_BY_OVERRIDE"


def test_clean_result_is_released_and_folders_are_never_reused(tmp_path):
    rgb, gt, _ = geek_like()
    src = _write(rgb, tmp_path / "src.png")
    cand = _write(gt, tmp_path / "mask.png")  # a mask candidate: output = source RGB + this alpha
    out = tmp_path / "out"
    res = guard.release(src, cand, out, method="r2", print_width_mm=280)
    assert res.status == guard.NO_LOSS_FOUND and (out / "output.png").is_file()
    assert not (out / "candidate_r2.png").exists()
    with pytest.raises(ValueError, match="fresh folder"):
        guard.release(src, cand, out, method="r2", print_width_mm=280)
    with pytest.raises(ValueError, match="only to a BLOCKED"):
        guard.override(out, method="r2", who="a", why="b", accepted=[])


def test_cli_exit_code_reflects_blocking(tmp_path):
    from kana_engine.cli import main

    rgb, gt, _ = geek_like()
    src = _write(rgb, tmp_path / "src.png")
    bad = gt.copy()
    bad[:300, 300:] = 0
    cand = _write(np.dstack([rgb, bad]), tmp_path / "cand.png")
    args = ["guard", "check", "--source", str(src), "--candidate", str(cand), "--print-width-mm", "280"]
    assert main([*args, "--out", str(tmp_path / "o1")]) == 1
    good = _write(np.dstack([rgb, gt]), tmp_path / "good.png")
    args[5] = str(good)
    assert main([*args, "--out", str(tmp_path / "o2")]) == 0


# ------------------------------------------------------------------------------------------- independence


def test_guard_depends_on_no_method():
    tree = ast.parse((REPO / "src" / "kana_engine" / "guard.py").read_text(encoding="utf-8"))
    mods = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            mods |= {a.name for a in n.names}
        elif isinstance(n, ast.ImportFrom):
            mods.add(n.module or "")
    assert not {m for m in mods if m.startswith("kana_engine")}, mods  # nothing from the engine at all
    assert not mods & {"onnxruntime", "torch", "spandrel"}


# ------------------------------------------------------------------------------------------- calibration


def test_calibration_refuses_held_out_sets(tmp_path):
    with pytest.raises(ValueError, match="held-out"):
        calibrate.run("holdout_syn_v1", tmp_path)


@pytest.mark.slow
def test_tuning_suite_results(tmp_path):
    """Provisional thresholds on the TUNING suite: no false block or alarm on correct alphas (incl. JPEG and
    1-px erosion); every applicable loss caught, except semi-transparency of dark artwork on a dark background,
    which colour cannot prove (documented limit); every small detail blocked or flagged at its location."""
    sets.generate("tuning_v1", tmp_path)
    res = calibrate.run("tuning_v1", tmp_path)
    s = res["summary"]
    assert s["pass"].get("false_block", 0) == 0 and s["pass"].get("false_alarm", 0) == 0
    assert set(s["block_or_located_review"]) <= {"correct", "not_applicable"}
    assert s["not_guard_scope"].get("false_block", 0) == 0
    missed = [x for x in res["problems"] if x["verdict"] == "missed"]
    assert all(x["case"] == "semi_transparent" for x in missed), missed
    assert s["block"]["correct"] >= 50
    assert res["seconds_per_check"]["max"] < 2.0

"""Deterministic exterior background extraction, R2 (T-410, issue #30). Synthetic designs only."""

from __future__ import annotations

import ast
from pathlib import Path

import numpy as np
import pytest
import pyvips

from kana_engine import extract, guard
from kana_engine.lab.evalset import compare_extract, sets
from kana_engine.lab.evalset import render as r

REPO = Path(__file__).resolve().parents[1]
WHITE, NEAR_WHITE, RED, GREY = (255, 255, 255), (253, 253, 253), (228, 0, 0), (106, 106, 106)


def geek_like(h: int = 600, w: int = 600):
    """r05-type: red disc, white outline lettering and a white brush stroke inside, near-white outside."""
    st = r.Stack(h, w)
    disc = r.disc(h, w, w / 2, h / 2, w * 0.45)
    st.over(disc, RED)
    letters = np.zeros((h, w))
    for i in range(4):
        x0 = 90 + i * 110
        letters = np.maximum(
            letters, np.clip(r.rect(h, w, x0, 200, x0 + 90, 300) - r.rect(h, w, x0 + 8, 208, x0 + 82, 292), 0, 1)
        )
    st.over(letters, WHITE)
    st.over(r.line(h, w, (180, 420), (430, 360), 18), WHITE)
    return st.compose(NEAR_WHITE), st.alpha8(), letters


def jpeg(rgb: np.ndarray, q: int) -> np.ndarray:
    im = pyvips.Image.new_from_buffer(
        pyvips.Image.new_from_array(rgb).copy(interpretation="srgb").jpegsave_buffer(Q=q), ""
    )
    return np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, 3)).copy()


def iou(a: np.ndarray, b: np.ndarray) -> float:
    x, y = a >= 128, b >= 128
    return float((x & y).sum()) / float((x | y).sum())


def test_geek_dj_type_logo_is_extracted_exactly():
    rgb, gt, letters = geek_like()
    before = rgb.copy()
    res = extract.extract(rgb, lossless=True)
    assert np.array_equal(rgb, before)  # the source is only read
    assert res.status == extract.EXTRACTED and res.rgba is not None
    a = res.rgba[..., 3]
    assert iou(a, gt) > 0.999
    assert (a[letters > 0.9] == 255).all()  # the enclosed white lettering stays opaque
    op = a == 255
    assert (res.rgba[..., :3][op] == rgb[op]).all()  # opaque pixels: source RGB bit for bit
    assert (a[:20, :20] == 0).all()  # exterior removed
    assert guard.check(rgb, a, 280, lossless=True).status == guard.NO_LOSS_FOUND
    assert res.decisions and all(d["kept"] == "opaque" and d["status"] == "unresolved" for d in res.decisions)
    assert res.metrics["operator_decisions_required"] == len(res.decisions)
    assert any("UNRESOLVED" in n for n in res.notes)
    kept = extract.apply_suggestions(res)
    assert (kept[..., 3][letters > 0.9] == 255).all()  # thick red walls: not suggested transparent


def test_enclosed_regions_are_kept_and_listed_never_cut():
    h, w = 300, 900
    st = r.Stack(h, w)
    small = r.place(h, w, r.text("Օdoaeg", 30), 20, 20)  # small text: thin-walled counters
    st.over(small, (20, 20, 20))
    box = np.clip(r.rect(h, w, 20, 150, 400, 250) - r.rect(h, w, 21, 151, 399, 249), 0, 1)  # hairline frame
    st.over(box, (20, 20, 20))
    rgb = st.compose(WHITE)
    res = extract.extract(rgb, lossless=True)
    assert res.status == extract.EXTRACTED
    assert res.rgba[200, 200, 3] == 255  # the frame interior is kept (a decision), not cut
    frame = [d for d in res.decisions if d["bbox_px"][0] <= 25 and d["area_px"] > 30000]
    assert frame and frame[0]["suggestion"] == "transparent"
    assert all(d["suggestion"] in ("transparent", "unknown") for d in res.decisions)
    assert extract.apply_suggestions(res)[200, 200, 3] == 0  # what the (unapproved) rule would do


def test_white_outline_next_to_colour_is_kept_as_drawn():
    """Regression: an edge pixel that is not a mix of the background and the nearby colour (a thin white
    outline around red on grey) must stay opaque, not be 'un-mixed' away."""
    h, w = 400, 400
    st = r.Stack(h, w)
    st.over(r.disc(h, w, 200, 200, 150), WHITE)
    st.over(r.disc(h, w, 200, 200, 148), RED)  # a 2-px white outline
    rgb = st.compose(GREY)
    res = extract.extract(rgb, lossless=True)
    assert res.status == extract.EXTRACTED
    a = res.rgba[..., 3]
    ring = (r.disc(h, w, 200, 200, 149.5) > 0.99) & (r.disc(h, w, 200, 200, 148.5) < 0.01)
    assert ring.any() and (a[ring] >= 250).mean() > 0.95
    assert guard.check(rgb, a, 100, lossless=True).status == guard.NO_LOSS_FOUND


def test_dark_detail_keeps_its_own_colour_next_to_bright_artwork():
    """Regression: a darker element near bright artwork of the same hue is not turned into the bright colour
    at low opacity (that would print pale on a white shirt)."""
    h, w = 300, 500
    st = r.Stack(h, w)
    st.over(r.rect(h, w, 50, 50, 250, 250), (240, 0, 16))
    st.over(r.rect(h, w, 290, 120, 300, 130), (110, 0, 8))  # small dark red element, 40 px away
    rgb = st.compose((0, 0, 0))
    res = extract.extract(rgb, lossless=True)
    assert res.status == extract.EXTRACTED
    assert res.rgba[125, 295, 3] == 255 and tuple(res.rgba[125, 295, :3]) == tuple(rgb[125, 295])


@pytest.mark.parametrize("q", [75, 90])
def test_jpeg_noise_is_handled_without_halo_or_loss(q):
    rgb, gt, _ = geek_like()
    j = jpeg(rgb, q)
    res = extract.extract(j, lossless=False)
    assert res.status == extract.EXTRACTED
    a = res.rgba[..., 3]
    assert iou(a, gt) > 0.99
    far = r.disc(600, 600, 300, 300, 0.45 * 600 + 12) < 0.01  # well outside the artwork
    assert (a[far] == 0).all()  # no leftover compression specks
    assert guard.check(j, a, 280, lossless=False).status == guard.NO_LOSS_FOUND


def test_refusals():
    rng = np.random.default_rng(0)
    noisy = r.value_noise(rng, 300, 400, 8)
    assert extract.extract(noisy, lossless=True).status == extract.REFUSED
    rgb, _, _ = geek_like()
    edge = rgb.copy()
    edge[:, :30] = RED  # artwork touching the edge
    res = extract.extract(edge, lossless=True)
    assert res.status == extract.REFUSED and extract.R_BG_NOT_UNIFORM in res.reasons
    h, w = 400, 400
    st = r.Stack(h, w)
    st.over(r.blur(r.disc(h, w, 200, 200, 120), 12), (255, 230, 80), 0.8)  # glow
    st.over(r.disc(h, w, 200, 200, 100), RED)
    res = extract.extract(st.compose(WHITE), lossless=True)
    assert res.status == extract.REFUSED and extract.R_SOFT_EDGES in res.reasons
    st = r.Stack(h, w)
    st.over(r.rect(h, w, 50, 50, 350, 350), (60, 60, 60))
    st.over(r.place(h, w, r.text("Սևան Ninja", 40), 60, 10), (22, 22, 22))  # near-black text on black
    res = extract.extract(st.compose((0, 0, 0)), lossless=True)
    assert res.status == extract.REFUSED and extract.R_LOW_CONTRAST_EDGE in res.reasons
    assert res.rgba is None  # refused: no output at all


def test_input_validation_and_determinism():
    with pytest.raises(ValueError):
        extract.extract(np.zeros((10, 10), np.uint8), lossless=True)
    rgb, _, _ = geek_like()
    one, two = extract.extract(rgb, lossless=True), extract.extract(rgb, lossless=True)
    assert np.array_equal(one.rgba, two.rgba) and one.decisions == two.decisions
    assert one.config["provisional"] and one.config["sha256"] == extract.DEFAULT.sha256()


def test_extraction_depends_on_no_method_and_not_on_the_guard():
    tree = ast.parse((REPO / "src" / "kana_engine" / "extract.py").read_text(encoding="utf-8"))
    mods = {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    mods |= {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    assert not {m for m in mods if m.startswith("kana_engine")}, mods
    assert not mods & {"onnxruntime", "torch", "spandrel"}


def test_cli_writes_output_only_when_extracted(tmp_path):
    from kana_engine.cli import main

    rgb, _, _ = geek_like()
    src = tmp_path / "logo.png"
    pyvips.Image.new_from_array(rgb).copy(interpretation="srgb").pngsave(str(src))
    assert main(["extract", "--source", str(src), "--out", str(tmp_path / "out.png")]) == 0
    assert (tmp_path / "out.png").is_file() and (tmp_path / "out.json").is_file()
    noisy = tmp_path / "noisy.png"
    pyvips.Image.new_from_array(r.value_noise(np.random.default_rng(1), 200, 300, 8)).copy(
        interpretation="srgb"
    ).pngsave(str(noisy))
    assert main(["extract", "--source", str(noisy), "--out", str(tmp_path / "n.png")]) == 1
    assert not (tmp_path / "n.png").exists() and (tmp_path / "n.json").is_file()


def test_comparison_refuses_held_out_sets(tmp_path):
    with pytest.raises(ValueError, match="held-out"):
        compare_extract.run("holdout_syn_v1", tmp_path)


@pytest.mark.slow
def test_tuning_set_results(tmp_path):
    """Tuning set (development only): flat categories extracted, manual-routing categories refused, nothing
    lost, opaque RGB untouched, the independent guard finds no loss, under 1 s per design."""
    sets.generate("tuning_v1", tmp_path)
    s = compare_extract.run("tuning_v1", tmp_path)["summary"]
    cat = s["extracted_by_category"]
    for c in ("flat_logo", "enclosed_holes", "fine_text", "jpeg"):
        assert cat[c][0] == cat[c][1], c
    for c in ("black_on_black", "white_on_white", "photo_complex", "soft_edges"):
        assert cat[c][0] == 0, c
    assert s["r2_elements_lost"] == {}
    assert s["r2_opaque_rgb_identical_all"]
    assert s["r2_guard"][guard.NO_LOSS_FOUND] == s["extracted"]
    assert s["r2_decisions"]["suggest_transparent_wrong"] <= 1
    assert s["r2_seconds_max"] < 1.0


def test_the_unapproved_suggestion_is_never_applied_outside_evaluation():
    """Founder decision 2026-10-30: the thin-wall rule is not approved; only the evaluation comparison may use it."""
    src = REPO / "src" / "kana_engine"
    users = sorted(
        str(p.relative_to(src))
        for p in src.rglob("*.py")
        if "apply_suggestions(" in p.read_text(encoding="utf-8") and p.name != "extract.py"
    )
    assert users == ["lab/evalset/compare_extract.py"], users


@pytest.mark.parametrize("q", [None, 80])
def test_enclosed_holes_cut_cleanly_when_the_user_chooses_transparent(q):
    """Founder's real logo on black (2026-11-02): enclosed areas made transparent after extraction kept a
    grey/brown rim. With the user's choice, R2 cuts them like the outline: no rim of the old background."""
    h = w = 300
    ring = np.clip(r.disc(h, w, 150, 150, 110) - r.disc(h, w, 150, 150, 70), 0, 1)
    rgb = np.rint(np.full((h, w, 3), 0.0) * (1 - ring[..., None]) + np.array([255, 255, 255]) * ring[..., None])
    rgb = rgb.astype(np.uint8) if q is None else jpeg(rgb.astype(np.uint8), q)
    kept = extract.extract(rgb, lossless=q is None)
    assert kept.decisions and kept.rgba[150, 150, 3] == 255  # never cut by default
    cut = extract.extract(rgb, lossless=q is None, enclosed_transparent=True)
    assert cut.status == extract.EXTRACTED and cut.rgba[150, 150, 3] == 0 and not cut.decisions
    inner_edge = (r.disc(h, w, 150, 150, 72) - r.disc(h, w, 150, 150, 68)) > 0.5
    vis = cut.rgba[inner_edge][cut.rgba[inner_edge][:, 3] > 64]
    assert (vis[:, :3].min(axis=1) > 200).mean() > 0.95  # what remains at the hole's edge is white, not grey

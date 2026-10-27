from __future__ import annotations

import numpy as np
import pytest

from kana_engine import qa
from kana_engine.core import imageops as io
from kana_engine.core.colour import ciede2000

from .conftest import write_png

# Sharma, Wu & Dalal (2005) CIEDE2000 test data: (Lab1, Lab2, expected dE)
SHARMA = [
    ((50.0, 2.6772, -79.7751), (50.0, 0.0, -82.7485), 2.0425),
    ((50.0, 3.1571, -77.2803), (50.0, 0.0, -82.7485), 2.8615),
    ((50.0, 0.0, 0.0), (50.0, -1.0, 2.0), 2.3669),
    ((50.0, 2.49, -0.001), (50.0, -2.49, 0.0011), 7.2195),
    ((50.0, 2.5, 0.0), (73.0, 25.0, -18.0), 27.1492),
    ((60.2574, -34.0099, 36.2677), (60.4626, -34.1751, 39.4387), 1.2644),
    ((90.8027, -2.0831, 1.4410), (91.1528, -1.6435, 0.0447), 1.4441),
]


def test_ciede2000_reference_pairs():
    a = np.array([p[0] for p in SHARMA])
    b = np.array([p[1] for p in SHARMA])
    np.testing.assert_allclose(ciede2000(a, b), [p[2] for p in SHARMA], atol=1e-4)


def test_identical_images_score_perfectly():
    rng = np.random.default_rng(3)
    a = rng.integers(0, 255, (64, 64, 4), dtype=np.uint8)
    a[:, :, 3] = np.where(rng.random((64, 64)) > 0.3, 255, 0)
    m = qa.fidelity_metrics(a, a.copy())
    assert m["ssim"] == pytest.approx(1.0)
    assert m["psnr_db"] is None  # identical
    assert m["alpha_iou"] == 1.0 and m["components_delta"] == 0
    assert m["deltaE2000_median"] == pytest.approx(0.0)


def test_changed_letter_lowers_edge_f1():
    from kana_engine.lab.fixtures import _text_mask

    def chart(text):
        m = _text_mask(text, 40)
        a = np.zeros((m.shape[0] + 10, m.shape[1] + 10, 4), np.uint8)
        a[5:-5, 5:-5, 3] = m
        return a

    a, b = chart("Երևան 2026"), chart("Երևան 2028")
    w = min(a.shape[1], b.shape[1])
    same = qa.fidelity_metrics(a[:, :w], a[:, :w].copy())
    diff = qa.fidelity_metrics(a[:, :w], b[:, :w])
    assert same["edge_f1"] == pytest.approx(1.0)
    assert diff["edge_f1"] < 0.99 and diff["alpha_iou"] < 0.99


def test_l1_flags_wrong_size_and_lost_alpha(tmp_path):
    out = write_png(tmp_path / "o.png", np.zeros((10, 12, 3), np.uint8), dpi=300)
    codes = {f["code"] for f in qa.l1_checks(out, 20, 20, 300, src_has_alpha=True, src_border_clear=False)}
    assert {"WRONG_DIMENSIONS", "ALPHA_LOST"} <= codes
    assert qa.status_from(qa.l1_checks(out, 20, 20, 300, True, False)) == "FAIL"


def test_l1_passes_correct_output_and_warns_on_dpi(tmp_path):
    arr = np.zeros((20, 20, 4), np.uint8)
    arr[5:15, 5:15] = 255
    good = write_png(tmp_path / "g.png", arr, dpi=300)
    assert qa.l1_checks(good, 20, 20, 300, True, True) == []
    low = write_png(tmp_path / "l.png", arr, dpi=72)
    assert qa.status_from(qa.l1_checks(low, 20, 20, 300, True, True)) == "REVIEW"


def test_l1_warns_when_art_touches_edge(tmp_path):
    arr = np.full((20, 20, 4), 255, np.uint8)
    out = write_png(tmp_path / "e.png", arr, dpi=300)
    assert "TOUCHES_EDGE" in {f["code"] for f in qa.l1_checks(out, 20, 20, 300, True, src_border_clear=True)}


def test_alpha_health_detects_fog_and_specks(tmp_path):
    a = np.zeros((300, 300, 4), np.uint8)
    a[:, :, 3] = 10                     # near-invisible fog everywhere
    a[100:200, 100:200, 3] = 255        # main shape
    a[20:23, 20:23, 3] = 255            # 9 px speck: < 0.5 mm² at 300 DPI (~70 px)
    out = write_png(tmp_path / "f.png", a, dpi=300)
    h = qa.alpha_health(out, 300)
    assert h["fog_fraction"] > 0.8
    assert h["specks_lt_0_5mm2"] == 1


def test_target_dims_helper_roundtrip():
    img = io.from_numpy(np.zeros((10, 10, 3), np.uint8))
    assert io.resize_exact(img, 33, 33).width == 33

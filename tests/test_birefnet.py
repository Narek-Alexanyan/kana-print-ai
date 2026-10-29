"""BiRefNet matte adapter (T-402, #8).

Unit tests use a fake ONNX session (no weights or onnxruntime needed). The acceptance tests at the end need
onnxruntime and the BiRefNet weights (`kana-lab models fetch birefnet-general`) and skip cleanly without them.
"""

from __future__ import annotations

import cv2
import numpy as np
import pytest

from kana_engine.adapters import birefnet as B
from kana_engine.adapters.birefnet import BiRefNet
from kana_engine.adapters.registry import ADAPTERS, MODEL_WEIGHTS
from kana_engine.core.errors import SKIP_CODES, ErrorCode, KanaError

from .conftest import MODELS_DIR
from .matte_fixtures import FakeSession, compose, flat_logo, iou


def _adapter(target: np.ndarray, **kw) -> BiRefNet:
    return BiRefNet(ADAPTERS["birefnet-general"], B.Path("unused.onnx"), session=FakeSession(target, **kw))


def _edge_band(gt: np.ndarray, px: int) -> np.ndarray:
    b = (gt >= 128).astype(np.uint8)
    k = np.ones((2 * px + 1, 2 * px + 1), np.uint8)
    return cv2.dilate(b, k).astype(bool) & ~cv2.erode(b, k).astype(bool)


# --- registry, licence, protocol ---------------------------------------------------------------------------


@pytest.mark.parametrize("aid", ["birefnet-general", "birefnet-general-512", "birefnet-lite", "birefnet-matting"])
def test_birefnet_registered_as_commercial_ok_matte(aid):
    a = ADAPTERS[aid]
    assert a.role == "matte" and a.licence == "MIT" and a.commercial_ok and a.runs == "local-cpu"
    w = MODEL_WEIGHTS[a.weights]
    assert w.url.startswith("https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/")
    assert len(w.sha256) == 64 and w.size_bytes > 100_000_000


def test_birefnet_conforms_to_matter_protocol():
    from kana_engine.adapters.protocols import ROLE_PROTOCOLS, Matter

    m = BiRefNet(ADAPTERS["birefnet-general"], B.Path("w.onnx"))
    assert isinstance(m, Matter) and isinstance(m, ROLE_PROTOCOLS[m.info.role])


def test_load_without_weights_is_skipped_not_crash(tmp_path):
    with pytest.raises(KanaError) as ei:
        BiRefNet.load("birefnet-general", tmp_path / "no-models")
    assert ei.value.code in SKIP_CODES
    assert "models fetch birefnet-general" in ei.value.message or "onnxruntime" in ei.value.message


def test_load_without_runtime_is_skipped(monkeypatch, tmp_path):
    monkeypatch.setattr(B, "matte_runtime_available", lambda: False)
    with pytest.raises(KanaError) as ei:
        BiRefNet.load("birefnet-general", tmp_path)
    assert ei.value.code == ErrorCode.ADAPTER_UNAVAILABLE and "onnxruntime" in ei.value.message


def test_load_refuses_upscaler_id(tmp_path):
    with pytest.raises(KanaError) as ei:
        BiRefNet.load("realesrgan-x4plus", tmp_path)
    assert ei.value.code == ErrorCode.INTERNAL


@pytest.mark.skipif(not B.matte_runtime_available(), reason="onnxruntime not installed")
def test_corrupt_weights_file_is_adapter_error(tmp_path):
    w = tmp_path / "bad.onnx"
    w.write_bytes(b"not an onnx model")
    m = BiRefNet(ADAPTERS["birefnet-general"], w)
    with pytest.raises(KanaError) as ei:
        m.matte(np.zeros((32, 32, 3), np.uint8), threads=1)
    assert ei.value.code == ErrorCode.ADAPTER_ERROR and "bad.onnx" in ei.value.message


# --- pre/post-processing -----------------------------------------------------------------------------------


def test_preprocess_shape_and_imagenet_normalisation():
    x = B.preprocess(np.full((300, 500, 3), 255, np.uint8))
    assert x.shape == (1, 3, 1024, 1024) and x.dtype == np.float32 and x.flags.c_contiguous
    np.testing.assert_allclose(x[0, :, 0, 0], (1 - B.MEAN) / B.STD, rtol=1e-5)


def test_matte_shape_dtype_and_rgb_untouched():
    rgb, gt = flat_logo(800)
    before = rgb.copy()
    alpha = _adapter(gt).matte(rgb, threads=1)
    assert alpha.shape == gt.shape and alpha.dtype == np.uint8
    np.testing.assert_array_equal(rgb, before)  # colours are never changed by the matte step


def test_rejects_non_rgb_input():
    with pytest.raises(KanaError):
        _adapter(np.zeros((8, 8), np.uint8)).matte(np.zeros((8, 8, 4), np.uint8), threads=1)


# --- quality: full-resolution detail, halos, soft edges ----------------------------------------------------


def test_full_resolution_refinement_recovers_thin_text():
    """A blurry low-resolution prediction is rebuilt from the full-resolution artwork, not just upscaled."""
    w = 4800
    rgb, gt = flat_logo(w)
    m = _adapter(gt, coarse=512)
    alpha = m.matte(rgb, threads=2)
    p = m.coarse(rgb, threads=2)
    naive = np.clip(cv2.resize(p, (w, gt.shape[0])) * 255, 0, 255).round().astype(np.uint8)

    s = w / 1600
    text = (slice(round(610 * s), round(680 * s)), slice(round(770 * s), round(1500 * s)))  # 34 px-scale text
    band = _edge_band(gt, round(2 * s))
    assert iou(alpha, gt) >= 0.99
    assert iou(alpha[band], gt[band]) >= 0.97
    assert iou(alpha[text], gt[text]) >= 0.93
    assert iou(alpha[text], gt[text]) > iou(naive[text], gt[text]) + 0.1


def _fringe(alpha: np.ndarray, gt: np.ndarray) -> float:
    """Share of background pixels more than 2 px from the object that get >= 5 % alpha."""
    outside = ~cv2.dilate((gt > 0).astype(np.uint8), np.ones((5, 5), np.uint8)).astype(bool)
    return float((alpha[outside] >= 13).mean())


def test_no_halo_outside_the_object():
    rgb, gt = flat_logo(1600)
    assert _fringe(_adapter(gt, coarse=1024).matte(rgb, threads=1), gt) == 0.0


def test_refinement_removes_upscaling_fringe_on_large_images():
    """A sharp 1024 prediction upscaled 4.7x leaves a soft fringe; the guided refinement removes it.

    Known limit: when the prediction itself is blurry (sharper than 1024 is not available), the guided filter
    can add a faint halo a few pixels wide. That case is measured with the real weights in test_birefnet.py.
    """
    w = 4800
    rgb, gt = flat_logo(w)
    m = _adapter(gt, coarse=1024)
    p = m.coarse(rgb, threads=2)
    naive = np.clip(cv2.resize(p, (w, gt.shape[0])) * 255, 0, 255).round().astype(np.uint8)
    assert _fringe(naive, gt) > 0.001
    assert _fringe(m.matte(rgb, threads=2), gt) == 0.0


def test_soft_alpha_edges_are_kept():
    n = 800
    yy, xx = np.mgrid[0:n, 0:n]
    glow = (255 * np.exp(-((xx - n / 2) ** 2 + (yy - n / 2) ** 2) / (2 * (n / 7) ** 2))).astype(np.uint8)
    rgb, gt = compose([(glow, (255, 120, 0))], (255, 255, 255), (n, n))
    alpha = _adapter(gt, coarse=1024).matte(rgb, threads=1)
    soft = (gt > 20) & (gt < 235)
    assert ((alpha[soft] > 10) & (alpha[soft] < 245)).mean() > 0.95  # not binarised
    assert np.abs(alpha.astype(int) - gt).mean() < 3


# --- error handling ----------------------------------------------------------------------------------------


def test_inference_error_is_adapter_error():
    rgb, gt = flat_logo(400)
    with pytest.raises(KanaError) as ei:
        _adapter(gt, fail="Non-zero status code returned while running Conv node").matte(rgb, threads=1)
    assert ei.value.code == ErrorCode.ADAPTER_ERROR and ei.value.stage == "matte"


def test_allocation_failure_is_memory_limit():
    rgb, gt = flat_logo(400)
    with pytest.raises(KanaError) as ei:
        _adapter(gt, fail="Failed to allocate memory for requested buffer of size 268435456").matte(rgb, threads=1)
    assert ei.value.code == ErrorCode.MEMORY_LIMIT


def test_unexpected_output_shape_is_adapter_error():
    rgb, gt = flat_logo(400)
    with pytest.raises(KanaError) as ei:
        _adapter(gt, shape=(1, 3, 64, 64)).matte(rgb, threads=1)
    assert ei.value.code == ErrorCode.ADAPTER_ERROR and "shape" in ei.value.message


def test_worker_recognises_onnxruntime_allocation_messages():
    from kana_engine.lab.worker import is_memory_message

    assert is_memory_message("Failed to allocate memory for requested buffer of size 1073741824")
    assert is_memory_message("std::bad_alloc")


# --- acceptance with the real weights (skipped without onnxruntime + weights) -------------------------------


def _have(aid: str) -> bool:
    return B.matte_runtime_available() and (MODELS_DIR / MODEL_WEIGHTS[ADAPTERS[aid].weights].filename).is_file()


DEFAULT = "birefnet-general-512"  # provisional default (lab/pipelines.py DEFAULT_MATTE_MODEL)
REAL = pytest.mark.skipif(not _have(DEFAULT), reason="onnxruntime or BiRefNet-512 weights missing")
REAL_FULL = pytest.mark.skipif(not _have("birefnet-general"), reason="onnxruntime or BiRefNet 1024 weights missing")


def test_default_matte_model_is_the_measured_candidate():
    from kana_engine.lab.pipelines import DEFAULT_MATTE_MODEL, MATTE_MODEL_BY_CLASS

    assert DEFAULT_MATTE_MODEL == DEFAULT and not MATTE_MODEL_BY_CLASS


@pytest.fixture(scope="module")
def real_default():
    return BiRefNet.load(DEFAULT, MODELS_DIR)


def _c2_fixture(fixtures_dir):
    from kana_engine.core import imageops as io

    rgb = np.ascontiguousarray(
        io.to_numpy(io.pyvips.Image.new_from_file(str(fixtures_dir / "c2_black_bg.png")))[..., :3]
    )
    ring = (np.abs(rgb.astype(int) - 35).max(axis=2) <= 6) & (np.hypot(*np.mgrid[-300:300, -300:300]) > 190)
    panel = np.zeros(ring.shape, bool)
    panel[215:385, 200:400] = True
    stripes = panel & (rgb.max(axis=2) <= 40)
    assert ring.sum() > 3000 and stripes.sum() > 1000  # the masks found the features
    return rgb, ring, stripes


@REAL
@pytest.mark.matte
def test_real_flat_logo_alpha_iou(real_default):
    """Acceptance: flat logo on white, alpha IoU vs ground truth >= 0.95 (threshold set before running)."""
    from kana_engine.matte import matte_opaque

    rgb, gt = flat_logo(1600)
    res = matte_opaque(rgb, real_default, threads=4)
    text = (slice(610, 680), slice(770, 1500))
    assert iou(res.alpha, gt) >= 0.95
    assert iou(res.alpha[text], gt[text]) >= 0.9  # 34 px Latin + Armenian line
    assert _fringe(res.alpha, gt) < 0.001
    assert res.background == "#ffffff"


@REAL
@pytest.mark.matte
def test_real_c2_fixture_keeps_near_black_ring_and_stripes(real_default, fixtures_dir):
    """Acceptance: on the C2 fixture the near-black ring and the black stripes stay opaque."""
    from kana_engine.matte import matte_opaque

    rgb, ring, stripes = _c2_fixture(fixtures_dir)
    res = matte_opaque(rgb, real_default, threads=4)
    assert (res.alpha[ring] >= 128).mean() > 0.99
    assert (res.alpha[stripes] >= 128).mean() > 0.99
    assert res.alpha[:30, :30].max() == 0 and res.alpha[-30:, -30:].max() == 0  # black background removed


@REAL_FULL
@pytest.mark.matte
def test_real_full_model_miss_on_c2_is_flagged_not_silent(fixtures_dir):
    """The 1024 model drops the red disc and ring of C2 (measured). The rules must not hide that: REVIEW."""
    from kana_engine.matte import matte_opaque

    rgb, ring, _ = _c2_fixture(fixtures_dir)
    res = matte_opaque(rgb, BiRefNet.load("birefnet-general", MODELS_DIR), threads=4)
    codes = {f["code"] for f in res.findings}
    if (res.alpha[ring] >= 128).mean() < 0.99:
        assert "MATTE_DROPPED_ARTWORK" in codes


@REAL
@pytest.mark.matte
@pytest.mark.slow
def test_real_20mp_matte_within_4gb_task_cap(tmp_path):
    """The matte task (its own process, as P2 runs it) handles 20 MP under the default 4 GB address-space cap.

    Measured margin on the dev workstation: passes at a 3840 MB cap, fails at 3584 MB.
    """
    from kana_engine.core import imageops as io
    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run_task

    rgb, gt = flat_logo(6326)  # 6326 x 3163 = 20.01 MP
    src = tmp_path / "rgb.png"
    io.from_numpy(rgb).pngsave(str(src), compression=1)
    del rgb
    limits = Limits()
    assert limits.mem_limit_mb == 4096
    r = run_task(
        {
            "kind": "matte",
            "rgb": str(src),
            "alpha_out": str(tmp_path / "alpha.png"),
            "matte_model": DEFAULT,
            "models_dir": str(MODELS_DIR),
            "allow_non_commercial": False,
            "limits": limits.model_dump(),
        },
        tmp_path / "task",
        "matte",
        limits,
    )
    assert r["ok"], r["error"]
    print({"peak_rss_mb": r["peak_rss_mb"], "s": r["timing_s"]})
    alpha = io.to_numpy(io.pyvips.Image.new_from_file(str(tmp_path / "alpha.png")))[..., 0]
    assert alpha.shape == gt.shape and iou(alpha, gt) >= 0.95

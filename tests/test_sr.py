"""Real-ESRGAN tiling tests. Skipped unless torch/spandrel and the weights are installed."""

from __future__ import annotations

import numpy as np
import pytest

from kana_engine.adapters.realesrgan import sr_runtime_available, upscale4x
from kana_engine.adapters.registry import weights_path

from .conftest import MODELS_DIR

W = weights_path(MODELS_DIR, "realesrgan-x4plus-anime-6b")
pytestmark = [
    pytest.mark.sr,
    pytest.mark.skipif(not (sr_runtime_available() and W.is_file()), reason="SR runtime or weights missing"),
]


def test_upscale_shape_and_tiling_seams():
    rng = np.random.default_rng(5)
    rgb = np.zeros((48, 40, 3), np.uint8)
    rgb[8:40, 6:34] = rng.integers(0, 255, 3, dtype=np.uint8)
    rgb[20:28, :] = 255
    whole = upscale4x(rgb, W, threads=2, tile=64, overlap=0)
    tiled = upscale4x(rgb, W, threads=2, tile=16, overlap=16)
    assert whole.shape == (192, 160, 3) and whole.dtype == np.uint8
    # with enough overlap, tiles match the single-pass result closely
    assert np.abs(whole.astype(int) - tiled.astype(int)).mean() < 1.0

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


def _matte_ready() -> bool:
    from kana_engine.adapters.birefnet import matte_runtime_available

    return matte_runtime_available() and weights_path(MODELS_DIR, "birefnet-general").is_file()


@pytest.mark.matte
@pytest.mark.skipif(not _matte_ready(), reason="P2 mattes opaque sources: onnxruntime or BiRefNet weights missing")
def test_p2_output_is_deterministic(fixtures_dir, tmp_path):
    """T-401/T-402: P2 (Upscaler, then BiRefNet + matte rules for this opaque JPEG) is identical run to run."""
    import pyvips
    import yaml

    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run

    m = yaml.safe_load((fixtures_dir / "manifest.yaml").read_text())
    m["items"] = [it for it in m["items"] if it["id"] == "fx-c1-logo-jpeg"]
    m["items"][0]["path"] = str(fixtures_dir / m["items"][0]["path"])
    one = tmp_path / "one.yaml"
    one.write_text(yaml.safe_dump(m))
    hashes = []
    for rid in ("a", "b"):
        res, run_dir = run(one, ["p2"], tmp_path, Limits(), MODELS_DIR, run_id=rid)
        (p,) = res.items[0].pipelines
        assert p.status == "ok" and p.output is not None, p.error
        assert [a.role for a in p.adapters] == ["upscale", "upscale", "matte"]
        assert pyvips.Image.new_from_file(str(run_dir / p.output.path)).bands == 4  # matte gave it an alpha
        hashes.append(p.output.pixel_sha256)
    assert hashes[0] == hashes[1]

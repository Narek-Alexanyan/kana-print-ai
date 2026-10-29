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


def test_p2_output_is_deterministic(fixtures_dir, tmp_path):
    """T-401 acceptance: P2 through the Upscaler protocol gives identical output run to run (one small item)."""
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
        res, _ = run(one, ["p2"], tmp_path, Limits(), MODELS_DIR, run_id=rid)
        (p,) = res.items[0].pipelines
        assert p.status == "ok" and p.output is not None, p.error
        assert [a.role for a in p.adapters] == ["upscale", "upscale"]
        hashes.append(p.output.pixel_sha256)
    assert hashes[0] == hashes[1]


def _matte_ready() -> bool:
    from kana_engine.adapters.birefnet import matte_runtime_available

    return matte_runtime_available() and weights_path(MODELS_DIR, "birefnet-general-512").is_file()


@pytest.mark.matte
@pytest.mark.skipif(not _matte_ready(), reason="onnxruntime or BiRefNet-512 weights missing")
def test_p2_with_matte_is_review_only_keeps_files_and_never_touches_the_source(fixtures_dir, tmp_path):
    """T-402: `--matte` is opt-in. The result is always REVIEW, the review files are kept, the source file is
    unchanged byte for byte, and the output is identical run to run."""
    import hashlib
    import json

    import pyvips
    import yaml

    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run

    m = yaml.safe_load((fixtures_dir / "manifest.yaml").read_text())
    m["items"] = [it for it in m["items"] if it["id"] == "fx-c1-logo-jpeg"]
    src = fixtures_dir / m["items"][0]["path"]
    m["items"][0]["path"] = str(src)
    one = tmp_path / "one.yaml"
    one.write_text(yaml.safe_dump(m))
    before = hashlib.sha256(src.read_bytes()).hexdigest()
    hashes = []
    for rid in ("a", "b"):
        res, run_dir = run(one, ["p2"], tmp_path, Limits(), MODELS_DIR, run_id=rid, matte_model="birefnet-general-512")
        (p,) = res.items[0].pipelines
        assert p.status == "ok" and p.output is not None, p.error
        assert [a.role for a in p.adapters] == ["upscale", "upscale", "matte"]
        assert p.qa is not None and p.qa.status == "REVIEW"
        assert "MATTE_APPROVAL_REQUIRED" in {f.code for f in p.qa.findings}
        assert pyvips.Image.new_from_file(str(run_dir / p.output.path)).bands == 4
        for k in ("matte_alpha", "matte_preview_black", "matte_preview_white", "matte_review"):
            assert (run_dir / p.assets[k]).is_file(), k
        review = json.loads((run_dir / p.assets["matte_review"]).read_text())
        assert review["model"] == "birefnet-general-512" and review["status"].startswith("manual approval")
        assert {"inference_s", "refine_s", "rules_s", "matte_task_s", "matte_stage_s"} <= set(review["timing"])
        assert not (run_dir / p.output.path).with_name("matte_tmp").exists()  # temporary hand-off removed
        hashes.append(p.output.pixel_sha256)
    assert hashes[0] == hashes[1]
    assert hashlib.sha256(src.read_bytes()).hexdigest() == before

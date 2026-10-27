"""Photoshop-parity regression test that runs in CI without the founder's reference TIFFs.

tests/golden/photoshop_w1_reference.json is the structure signature (tags, channel names, spot type,
polarity, resource set; no pixels) of the Photoshop files that print correctly in Maintop (gate G1).
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pytest
import pyvips

from kana_engine.prepress import white_from_alpha
from kana_engine.tiff.compare import signature
from kana_engine.tiff.encoder import SpotChannel, rgba_to_cmyk, write_spot_tiff
from kana_engine.tiff.inspect import inspect

ROOT = Path(__file__).resolve().parents[1]
GOLDEN = json.loads((ROOT / "tests/golden/photoshop_w1_reference.json").read_text(encoding="utf-8"))["signature"]
REFS = [ROOT / "dataset/reference/Kenzo dem 10x6 3 hat.tif", ROOT / "dataset/reference/Kenzo hetev 33x35 3 hat.tif"]
# The ICC hash differs in CI (no FOGRA27 profile there); everything else must match exactly.
SKIP_FIELDS = {"icc"}
REQUIRED_RESOURCES = {1005, 1006, 1045, 1077, 1053, 1067}


def _sig(path: Path) -> dict:
    rep = inspect(path)
    s = json.loads(json.dumps(signature(rep), default=list))
    s["naming_resources"] = {str(k): v for k, v in s["naming_resources"].items()}
    s["resource_ids"] = [r["id"] for r in rep["resources"]]
    return s


def test_encoder_output_matches_photoshop_signature(tmp_path):
    icc = pyvips.Image.black(2, 2, bands=3).copy(interpretation="srgb").icc_transform("cmyk").get("icc-profile-data")
    yy, xx = np.mgrid[0:90, 0:120]
    rgba = np.zeros((90, 120, 4), np.uint8)
    rgba[..., :3] = (200, 40, 30)
    rgba[..., 3] = np.clip(255 * (35 - np.hypot(yy - 45, xx - 60)) / 3, 0, 255).astype(np.uint8)
    cmyk, alpha = rgba_to_cmyk(rgba, icc)
    out = tmp_path / "ours.tif"
    write_spot_tiff(out, cmyk, alpha, [SpotChannel("W1", white_from_alpha(alpha, 2))], 300, icc)

    ours = _sig(out)
    for field, expected in GOLDEN.items():
        if field in SKIP_FIELDS or field == "resource_ids":
            continue
        assert ours[field] == expected, field
    assert set(ours["resource_ids"]) == REQUIRED_RESOURCES
    assert set(GOLDEN["resource_ids"]) >= REQUIRED_RESOURCES


@pytest.mark.parametrize("ref", REFS, ids=["white_only", "colour"])
def test_golden_signature_matches_the_founder_references(ref):
    """Local only: proves the committed golden file still describes the real Photoshop files."""
    if not ref.is_file():
        pytest.skip("reference TIFF not present (never committed)")
    assert _sig(ref) == GOLDEN

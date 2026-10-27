"""Memory-limit acceptance tests (M1 test 4) using a 50 MP synthetic input."""

from __future__ import annotations

import pytest
import pyvips

from kana_engine.core.limits import Limits
from kana_engine.lab.runner import run

from .conftest import write_manifest

pytestmark = pytest.mark.slow


@pytest.fixture(scope="module")
def big_png(tmp_path_factory):
    p = tmp_path_factory.mktemp("big") / "big50mp.png"
    w, h = 8660, 5774  # 50.0 MP
    xy = pyvips.Image.xyz(w, h)
    rgb = (xy[0] * 255 / w).bandjoin([xy[1] * 255 / h, (xy[0] + xy[1]) * 255 / (w + h)]).cast("uchar")
    alpha = ((xy[0] - w / 2) ** 2 + (xy[1] - h / 2) ** 2 < (h / 2.2) ** 2).ifthenelse(255, 0).cast("uchar")
    rgb.bandjoin(alpha).copy(interpretation="srgb").pngsave(str(p), compression=6)
    return p


def test_50mp_baseline_within_2gb(tmp_path, big_png):
    m = write_manifest(tmp_path / "m.yaml", [{"id": "big", "path": str(big_png), "class": "X", "print_width_mm": 700}])
    r, _ = run(m, ["p0"], tmp_path / "runs", Limits(mem_limit_mb=2048), tmp_path / "models", run_id="big")
    p0 = r.items[0].pipelines[0]
    assert r.items[0].status == "ok" and p0.status == "ok", (r.items[0].error, p0.error)
    assert p0.peak_rss_mb < 2048
    assert p0.output.width == round(700 / 25.4 * 300)


def test_memory_cap_fails_task_cleanly(tmp_path, big_png):
    m = write_manifest(tmp_path / "m.yaml", [{"id": "big", "path": str(big_png), "class": "X", "print_width_mm": 700}])
    # 1200 MB: imports fit, the 50 MP job does not (measured on the dev workstation)
    r, run_dir = run(m, ["p0"], tmp_path / "runs", Limits(mem_limit_mb=1200), tmp_path / "models", run_id="cap")
    it = r.items[0]
    err = it.error if it.status == "error" else it.pipelines[0].error
    assert err is not None and err.code == "MEMORY_LIMIT", err
    assert not list((run_dir / "items" / "big").glob("p0/output.png")), "partial output must be removed"


def test_memory_messages_are_classified():
    from kana_engine.lab.worker import is_memory_message

    assert is_memory_message("Unable to allocate 91.6 MiB for an array")
    assert is_memory_message("cv2.abi3.so: failed to map segment from shared object")
    assert is_memory_message("vips_tracked: out of memory -- size == 2MB")
    assert not is_memory_message("tile 3 has wrong size")

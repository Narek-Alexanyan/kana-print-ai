"""End-to-end acceptance tests for M1 (docs/IMPLEMENTATION_PLAN.md)."""

from __future__ import annotations

import json
from pathlib import Path

import jsonschema
import pytest

from kana_engine.cli import main
from kana_engine.core.limits import Limits
from kana_engine.lab.runner import run

from .conftest import write_bomb_png, write_manifest

SCHEMA = Path(__file__).resolve().parents[1] / "src/kana_engine/lab/schemas/results.schema.json"


@pytest.fixture(scope="module")
def e2e(tmp_path_factory, fixtures_dir):
    """p0 + p2 over all fixtures plus a bomb item, with an EMPTY models dir (p2 must be skipped)."""
    tmp = tmp_path_factory.mktemp("e2e")
    write_bomb_png(fixtures_dir / "bomb.png")
    import yaml

    m = yaml.safe_load((fixtures_dir / "manifest.yaml").read_text())
    m["items"].append({"id": "bomb", "path": "bomb.png", "class": "X", "print_width_mm": 100, "consent": "synthetic"})
    mpath = fixtures_dir / "manifest_e2e.yaml"
    mpath.write_text(yaml.safe_dump(m, allow_unicode=True))
    result, run_dir = run(mpath, ["p0", "p2"], tmp / "runs", Limits(), tmp / "no-models", run_id="e2e")
    return result, run_dir


def test_results_validate_against_committed_schema(e2e):
    _, run_dir = e2e
    data = json.loads((run_dir / "results.json").read_text())
    jsonschema.validate(data, json.loads(SCHEMA.read_text()))


def test_committed_schema_is_current():
    from kana_engine.lab.schema import RunResult

    assert json.loads(SCHEMA.read_text()) == RunResult.model_json_schema()


def test_baseline_outputs_have_exact_target_size(e2e):
    result, _ = e2e
    for it in result.items:
        if it.item_id == "bomb":
            continue
        p0 = next(p for p in it.pipelines if p.pipeline_id == "p0")
        assert p0.status == "ok", p0.error
        assert (p0.output.width, p0.output.height) == (it.target.width_px, it.target.height_px)
        expected_w = round(it.target.width_mm / 25.4 * it.target.dpi)
        assert abs(p0.output.width - expected_w) <= 1
        assert p0.qa.status == "PASS"
        assert p0.adapters and all(a.commercial_ok for a in p0.adapters)


def test_missing_weights_is_skipped_not_crash(e2e):
    result, _ = e2e
    for it in result.items:
        if it.status == "ok":
            p2 = next(p for p in it.pipelines if p.pipeline_id == "p2")
            assert p2.status == "skipped" and p2.error.code == "ADAPTER_UNAVAILABLE"


def test_bomb_rejected_and_other_items_continue(e2e):
    result, _ = e2e
    bomb = next(i for i in result.items if i.item_id == "bomb")
    assert bomb.status == "error" and bomb.error.code == "INPUT_TOO_MANY_PIXELS"
    assert sum(i.status == "ok" for i in result.items) == len(result.items) - 1


def test_report_written_with_relative_assets(e2e):
    result, run_dir = e2e
    html = (run_dir / "report.html").read_text()
    assert "fx-c3-text-chart" in html and "INPUT_TOO_MANY_PIXELS" in html
    for it in result.items:
        for p in it.pipelines:
            for rel in p.assets.values():
                assert (run_dir / rel).is_file(), rel


def test_lanczos_is_deterministic(tmp_path, fixtures_dir):
    mpath = write_manifest(
        tmp_path / "m.yaml",
        [
            {"id": "glow", "path": str(fixtures_dir / "c5_glow.png"), "class": "C5", "print_width_mm": 120},
            {"id": "logo", "path": str(fixtures_dir / "c1_logo.jpg"), "class": "C1", "print_width_mm": 90},
        ],
    )
    hashes = []
    for rid in ("a", "b"):
        r, _ = run(mpath, ["p0"], tmp_path / "runs", Limits(), tmp_path / "models", run_id=rid)
        hashes.append([(p.output.sha256, p.output.pixel_sha256) for it in r.items for p in it.pipelines])
    assert hashes[0] == hashes[1]


def test_unknown_pipeline_and_bad_manifest_exit_2(tmp_path, fixtures_dir):
    assert (
        main(["run", "--manifest", str(fixtures_dir / "manifest.yaml"), "--pipelines", "p9", "--out", str(tmp_path)])
        == 2
    )
    bad = tmp_path / "bad.yaml"
    bad.write_text(
        "schema_version: 1\nitems:\n  - id: 'Bad Id'\n    path: x.png\n    class: C1\n    print_width_mm: 10\n"
    )
    assert main(["run", "--manifest", str(bad), "--out", str(tmp_path)]) == 2


def test_failed_pipeline_task_leaves_no_partial_files(tmp_path):
    """Issue #3: a worker that dies after writing output (crash, OOM in QA) must not leave files behind."""
    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run_task

    out_dir = tmp_path / "items" / "x" / "p0"
    out_dir.mkdir(parents=True)
    (out_dir / "output.png").write_bytes(b"partial")
    (out_dir / "thumb.png").write_bytes(b"partial")
    task = {"kind": "pipeline", "out_dir": str(out_dir), "limits": Limits().model_dump()}
    res = run_task(task, tmp_path / "tasks" / "x", "p0", Limits(), python="/bin/false")  # exits 1, no result
    assert res["ok"] is False and res["error"]["code"] == "WORKER_CRASHED"
    assert not out_dir.exists() or not any(out_dir.iterdir())


def test_failed_source_task_keeps_other_files(tmp_path):
    from kana_engine.core.limits import Limits
    from kana_engine.lab.runner import run_task

    keep = tmp_path / "items" / "x" / "keep.png"
    keep.parent.mkdir(parents=True)
    keep.write_bytes(b"x")
    res = run_task(
        {"kind": "source", "limits": Limits().model_dump()},
        tmp_path / "tasks" / "x",
        "source",
        Limits(),
        python="/bin/false",
    )
    assert res["ok"] is False and keep.exists()

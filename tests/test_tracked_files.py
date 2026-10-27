from __future__ import annotations

import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("check_tracked_files", ROOT / "scripts/check_tracked_files.py")
assert spec and spec.loader
guard = importlib.util.module_from_spec(spec)
spec.loader.exec_module(guard)


def test_guard_blocks_customer_files_weights_and_secrets(tmp_path):
    (tmp_path / "leak.txt").write_text("token = ghp_" + "a" * 36)
    (tmp_path / "ok.py").write_text("print('hi')")
    bad = guard.problems(
        ["dataset/reference/x.tif", "art/logo.PNG", "models/w.pth", ".env", "runs/r/results.json", "leak.txt"],
        tmp_path,
    )
    assert len(bad) == 6, bad
    assert guard.problems(["ok.py", "dataset/README.md", "tests/fixtures/tiny.png", ".env.example"], tmp_path) == []

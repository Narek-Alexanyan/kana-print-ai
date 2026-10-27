"""CLI error handling and structured logging."""

from __future__ import annotations

import json
import logging

from kana_engine.cli import main
from kana_engine.core.log import JsonFormatter, configure, fields


def test_missing_input_is_a_clean_error(tmp_path, capsys):
    assert main(["tiff", "inspect", str(tmp_path / "missing.tif")]) == 2
    err = capsys.readouterr().err
    assert err.startswith("error: ") and "missing.tif" in err and "Traceback" not in err


def test_missing_icc_reference_is_a_clean_error(tmp_path, capsys):
    rc = main(["tiff", "edgetest", "--icc-from", str(tmp_path / "none.tif"), "--out", str(tmp_path)])
    assert rc == 2 and capsys.readouterr().err.startswith("error: ")


def test_json_log_lines_carry_fields():
    rec = logging.LogRecord("kana_engine.x", logging.INFO, __file__, 1, "task finished", None, None)
    rec.fields = {"task": "a/p0", "ok": True}
    line = json.loads(JsonFormatter().format(rec))
    assert line["event"] == "task finished" and line["task"] == "a/p0" and line["ok"] is True
    assert line["level"] == "info" and line["ts"].endswith("+00:00")
    assert fields(a=1) == {"fields": {"a": 1}}


def test_configure_is_idempotent():
    configure("INFO", json_format=True)
    configure("WARNING")
    root = logging.getLogger("kana_engine")
    assert len(root.handlers) == 1 and root.level == logging.WARNING

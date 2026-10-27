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


# --- T-R02 (#6): production TIFF jobs need an explicit choke ---------------------------------------------


def _icc_tiff_and_png(tmp_path):
    import numpy as np
    import pyvips

    from kana_engine.tiff.encoder import SpotChannel, rgba_to_cmyk, write_spot_tiff

    icc = pyvips.Image.black(2, 2, bands=3).copy(interpretation="srgb").icc_transform("cmyk").get("icc-profile-data")
    rgba = np.zeros((40, 60, 4), np.uint8)
    rgba[10:30, 10:50] = (200, 40, 30, 255)
    cmyk, a = rgba_to_cmyk(rgba, icc)
    ref = tmp_path / "shop.tif"
    write_spot_tiff(ref, cmyk, a, [SpotChannel("W1", a)], 300, icc)
    png = tmp_path / "art.png"
    pyvips.Image.new_from_memory(rgba.tobytes(), 60, 40, 4, "uchar").copy(interpretation="srgb").pngsave(str(png))
    return ref, png


def test_make_without_choke_is_refused_before_any_work(tmp_path, capsys):
    out = tmp_path / "job.tif"
    rc = main(["tiff", "make", "art.png", "--icc-from", "x.tif", "--width-mm", "10", "--out", str(out)])
    err = capsys.readouterr().err
    assert rc == 2 and "--choke-px" in err and "1" in err and "2" in err
    assert not out.exists()


def test_make_with_explicit_choke_records_it(tmp_path, capsys):
    from kana_engine.tiff.inspect import inspect

    ref, png = _icc_tiff_and_png(tmp_path)
    out = tmp_path / "job.tif"
    argv = [
        "tiff",
        "make",
        str(png),
        "--icc-from",
        str(ref),
        "--width-mm",
        "5.08",
        "--choke-px",
        "2",
        "--out",
        str(out),
    ]
    assert main(argv) == 0
    assert json.loads(capsys.readouterr().out)["choke_radius_px"] == 2
    assert inspect(out)["pixels"]["spots"][0]["choke"]["radius_px"] == 2


def test_make_accepts_explicit_zero_choke(tmp_path):
    ref, png = _icc_tiff_and_png(tmp_path)
    argv = ["tiff", "make", str(png), "--icc-from", str(ref), "--width-mm", "5.08", "--choke-px", "0"]
    assert main([*argv, "--out", str(tmp_path / "j.tif")]) == 0


def test_edgetest_keeps_its_previous_default_choke(tmp_path):
    """Test commands stay backward compatible: edgetest without --choke-px still uses 1 px."""
    from kana_engine.tiff.inspect import inspect

    ref, _ = _icc_tiff_and_png(tmp_path)
    assert main(["tiff", "edgetest", "--icc-from", str(ref), "--out", str(tmp_path / "F")]) == 0
    files = sorted((tmp_path / "F").glob("*.tif"))
    assert files and all(inspect(f)["pixels"]["spots"][0]["choke"]["radius_px"] == 1 for f in files)

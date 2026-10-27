from __future__ import annotations

import numpy as np
import pytest

from kana_engine.core.errors import ErrorCode, KanaError
from kana_engine.core.ingest import inspect_source, load_srgb
from kana_engine.core.limits import Limits

from .conftest import write_bomb_png, write_png


def _code(fn) -> ErrorCode:
    with pytest.raises(KanaError) as ei:
        fn()
    return ei.value.code


def test_decompression_bomb_rejected_from_header(tmp_path):
    bomb = write_bomb_png(tmp_path / "bomb.png")
    assert bomb.stat().st_size < 200
    assert _code(lambda: inspect_source(bomb, Limits())) == ErrorCode.INPUT_TOO_MANY_PIXELS


def test_file_size_limit(tmp_path):
    p = write_png(tmp_path / "a.png", np.random.default_rng(0).integers(0, 255, (300, 300, 3), dtype=np.uint8))
    assert _code(lambda: inspect_source(p, Limits(max_input_bytes=1000))) == ErrorCode.INPUT_TOO_LARGE_BYTES


def test_unsupported_format(tmp_path):
    p = tmp_path / "x.png"
    p.write_text("<svg xmlns='http://www.w3.org/2000/svg'/>")
    assert _code(lambda: inspect_source(p, Limits())) == ErrorCode.UNSUPPORTED_FORMAT


def test_missing_file(tmp_path):
    assert _code(lambda: inspect_source(tmp_path / "nope.png", Limits())) == ErrorCode.INPUT_NOT_FOUND


def test_truncated_png_is_decode_error(tmp_path, fixtures_dir):
    data = (fixtures_dir / "c5_glow.png").read_bytes()
    p = tmp_path / "trunc.png"
    p.write_bytes(data[: len(data) // 2])
    assert _code(lambda: inspect_source(p, Limits())) == ErrorCode.DECODE_ERROR


def test_valid_sources(fixtures_dir):
    jpg = inspect_source(fixtures_dir / "c1_logo.jpg", Limits())
    assert (jpg.format, jpg.has_alpha, jpg.width, jpg.height) == ("jpeg", False, 400, 200)
    png = inspect_source(fixtures_dir / "c5_glow.png", Limits())
    assert png.format == "png" and png.has_alpha
    img, _ = load_srgb(fixtures_dir / "c5_glow.png")
    assert img.bands == 4 and img.format == "uchar"


def test_grey_png_normalised_to_srgb(tmp_path):
    p = write_png(tmp_path / "g.png", np.full((20, 30), 77, np.uint8))
    img, _ = load_srgb(p)
    assert img.bands == 3 and img.interpretation == "srgb"

from __future__ import annotations

import struct
import zlib
from pathlib import Path

import numpy as np
import pytest

from kana_engine.lab.fixtures import make_fixtures

ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"


@pytest.fixture(scope="session")
def fixtures_dir(tmp_path_factory) -> Path:
    d = tmp_path_factory.mktemp("fixtures")
    make_fixtures(d)
    return d


def _chunk(kind: bytes, data: bytes) -> bytes:
    return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))


def write_bomb_png(path: Path, w: int = 20000, h: int = 20000) -> Path:
    """Tiny file whose header claims w x h RGBA pixels (400 MP by default)."""
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0)
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", ihdr)
        + _chunk(b"IDAT", zlib.compress(b"\x00" * 64))
        + _chunk(b"IEND", b"")
    )
    return path


def write_png(path: Path, arr: np.ndarray, dpi: float = 72) -> Path:
    from kana_engine.core import imageops as io

    io.save_png(io.from_numpy(arr), path, dpi)
    return path


def write_manifest(path: Path, items: list[dict]) -> Path:
    import yaml

    path.write_text(yaml.safe_dump({"schema_version": 1, "defaults": {"dpi": 300}, "items": items}))
    return path

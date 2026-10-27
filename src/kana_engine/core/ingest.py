"""Safe source loading: size and pixel limits are checked from the header *before* any decode."""

from __future__ import annotations

import hashlib
import struct
from dataclasses import dataclass, field
from pathlib import Path

import pyvips

from kana_engine.core.errors import ErrorCode, KanaError
from kana_engine.core.limits import Limits

_MAGIC = [
    (b"\x89PNG\r\n\x1a\n", "png"),
    (b"\xff\xd8\xff", "jpeg"),
    (b"II*\x00", "tiff"),
    (b"MM\x00*", "tiff"),
    (b"II+\x00", "tiff"),  # BigTIFF
    (b"MM\x00+", "tiff"),
]
ALLOWED_FORMATS = {"png", "jpeg", "webp", "tiff"}


def configure_vips(threads: int) -> None:
    """Worker-wide libvips hardening (see docs/research/memory_limits.md §3)."""
    pyvips.cache_set_max(0)
    pyvips.block_untrusted_set(True)
    pyvips.concurrency_set(max(1, threads))


def sniff_format(path: Path) -> str:
    with open(path, "rb") as f:
        head = f.read(16)
    for magic, fmt in _MAGIC:
        if head.startswith(magic):
            return fmt
    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return "webp"
    raise KanaError(ErrorCode.UNSUPPORTED_FORMAT, "not a PNG, JPEG, WebP or TIFF file", "ingest", path=path)


def png_header_dims(path: Path) -> tuple[int, int]:
    with open(path, "rb") as f:
        data = f.read(24)
    if len(data) < 24 or data[12:16] != b"IHDR":
        raise KanaError(ErrorCode.DECODE_ERROR, "PNG has no IHDR chunk", "ingest")
    return struct.unpack(">II", data[16:24])


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


@dataclass
class SourceInfo:
    path: Path
    sha256: str
    format: str
    width: int
    height: int
    has_alpha: bool
    notes: list[str] = field(default_factory=list)


def _check_pixels(w: int, h: int, limits: Limits) -> None:
    if w <= 0 or h <= 0:
        raise KanaError(ErrorCode.DECODE_ERROR, f"invalid dimensions {w}x{h}", "ingest")
    if w * h > limits.max_input_pixels:
        raise KanaError(
            ErrorCode.INPUT_TOO_MANY_PIXELS,
            f"{w}x{h} = {w * h / 1e6:.1f} MP exceeds limit {limits.max_input_pixels / 1e6:.1f} MP",
            "ingest",
        )


def _open(path: Path) -> pyvips.Image:
    # sequential + fail_on=error: stream the decode and treat truncation/corruption as an error.
    return pyvips.Image.new_from_file(str(path), access="sequential", fail_on="error")


def inspect_source(path: Path, limits: Limits) -> SourceInfo:
    """Validate a source without decoding pixels more than once. Raises KanaError on any rejection."""
    path = Path(path)
    if not path.is_file():
        raise KanaError(ErrorCode.INPUT_NOT_FOUND, f"file not found: {path}", "ingest")
    size = path.stat().st_size
    if size > limits.max_input_bytes:
        raise KanaError(
            ErrorCode.INPUT_TOO_LARGE_BYTES,
            f"{size / 1e6:.1f} MB exceeds limit {limits.max_input_bytes / 1e6:.1f} MB",
            "ingest",
        )
    fmt = sniff_format(path)
    if fmt == "png":  # our own header parse runs before libvips touches the file
        _check_pixels(*png_header_dims(path), limits)
    try:
        img = _open(path)
    except pyvips.Error as e:
        raise KanaError(ErrorCode.DECODE_ERROR, _short(e), "ingest") from e
    _check_pixels(img.width, img.height, limits)
    try:
        img.avg()  # full streamed decode: surfaces truncated/corrupt data here, in the ingest stage
    except pyvips.Error as e:
        raise KanaError(ErrorCode.DECODE_ERROR, _short(e), "ingest") from e
    return SourceInfo(path, sha256_file(path), fmt, img.width, img.height, bool(img.hasalpha()))


def load_srgb(path: Path) -> tuple[pyvips.Image, list[str]]:
    """Open (already inspected) source and normalise to 8-bit sRGB, 3 or 4 bands. Returns image + notes."""
    notes: list[str] = []
    img = _open(Path(path))
    if img.get_typeof("icc-profile-data") != 0:
        try:
            img = img.icc_transform("srgb", embedded=True, intent="relative")
            notes.append("icc: embedded profile converted to sRGB")
        except pyvips.Error:
            notes.append("icc: embedded profile unusable, assumed sRGB")
            img = _open(Path(path))
    if img.interpretation not in ("srgb",) or img.format != "uchar":
        img = img.colourspace("srgb")
    if img.format != "uchar":
        img = img.cast("uchar")
    if img.bands not in (3, 4):  # e.g. 2-band grey+alpha already handled by colourspace; guard anyway
        raise KanaError(ErrorCode.DECODE_ERROR, f"unsupported band count {img.bands}", "ingest")
    return img, notes


def _short(e: Exception) -> str:
    return " ".join(str(e).split())[:300]

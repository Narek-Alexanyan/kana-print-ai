"""Full Python path: artwork PNG/JPEG -> print size -> CMYK (shop profile) + transparency + W1 spot TIFF."""

from __future__ import annotations

from pathlib import Path

import tifffile

from kana_engine.core import imageops as io
from kana_engine.core.ingest import configure_vips, inspect_source, load_srgb
from kana_engine.core.limits import Limits
from kana_engine.prepress import white_from_alpha
from kana_engine.tiff.encoder import EncoderOptions, SpotChannel, rgba_to_cmyk, write_spot_tiff


def icc_from_tiff(path: Path) -> bytes:
    with tifffile.TiffFile(path) as t:
        pg = t.pages.first
        if 34675 not in pg.tags:
            raise ValueError(f"{path} has no embedded ICC profile")
        return pg.tags[34675].value


def make_spot_tiff(
    src: Path,
    out: Path,
    width_mm: float,
    icc: bytes,
    choke_radius_px: int,
    dpi: float = 300,
    spot_name: str = "W1",
    options: EncoderOptions | None = None,
) -> dict:
    limits = Limits()
    configure_vips(limits.threads)
    info = inspect_source(src, limits)
    tw, th = io.target_size(info.width, info.height, width_mm, dpi)
    img, notes = load_srgb(src)
    rgba = io.rgba_numpy(io.resize_exact(img, tw, th))
    cmyk, alpha = rgba_to_cmyk(rgba, icc)
    ink = white_from_alpha(alpha, choke_radius_px)
    write_spot_tiff(out, cmyk, alpha, [SpotChannel(spot_name, ink)], dpi, icc, options)
    return {
        "output": str(out),
        "width_px": tw,
        "height_px": th,
        "choke_radius_px": choke_radius_px,
        "source_has_alpha": bool(info.has_alpha),
        "notes": notes + ([] if info.has_alpha else ["source has no transparency: W1 covers the whole rectangle"]),
    }

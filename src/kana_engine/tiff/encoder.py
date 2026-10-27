"""M3: write a Photoshop-style CMYK + transparency + named spot TIFF (e.g. W1 for Maintop).

Default options mirror KANA's working Photoshop 23.1 files exactly (docs/research/reference_tiff_kenzo.md):
little-endian, uncompressed, one strip, CMYK (Photometric 5), associated alpha, spot as an unspecified
extra sample, spot data inverted (0 = full ink), names in resources 1006/1045, spot type in 1077,
IDs in 1053/1067, resolution in 1005, embedded CMYK ICC profile.

What Maintop actually requires is still unknown: tiff/matrix.py makes one-change-at-a-time variants.
Not yet streaming: the whole image is assembled in memory (fine up to ~60 MP; gang sheets need tiles).
"""

from __future__ import annotations

import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

import numpy as np
import tifffile

from kana_engine import __version__
from kana_engine.tiff import resources as rs

DEFAULT_RESOURCES = frozenset({1005, 1006, 1045, 1077, 1053, 1067})


@dataclass
class SpotChannel:
    name: str
    ink: np.ndarray  # H x W uint8, 0 = no ink, 255 = full ink
    display: rs.DisplayInfo = field(default_factory=lambda: rs.DisplayInfo(0, (65535, 0, 0, 0), 100, 2))
    alt_color: tuple[int, tuple[int, int, int, int]] = (7, (6260, 9037, 7816, 0))


@dataclass
class EncoderOptions:
    transparency_name: str = "Прозрачность"  # what Russian-UI Photoshop wrote in the references
    name_codepage: str = "cp1251"  # Pascal names use the system code page
    write_transparency: bool = True
    alpha_extra_sample: int = 1  # 1 = associated alpha (as Photoshop)
    spot_extra_sample: int = 0  # 0 = unspecified (as Photoshop)
    invert_spots: bool = True  # Photoshop stores 0 = full ink
    resources: frozenset[int] = DEFAULT_RESOURCES
    compression: str | None = None  # None | "lzw" | "zip"
    predictor: bool = False
    byteorder: Literal["<", ">"] = "<"
    first_spot_id: int = 7  # per-document IDs; references used 13 and 7
    software: str = f"KANA Print AI kana_engine {__version__}"


def _resource_blob(spots: list[SpotChannel], dpi: float, o: EncoderOptions) -> bytes:
    names = ([o.transparency_name] if o.write_transparency else []) + [s.name for s in spots]
    display = ([rs.DisplayInfo(0, (65535, 0, 0, 0), 100, 1)] if o.write_transparency else []) + [
        s.display for s in spots
    ]
    spot_ids = [o.first_spot_id + i for i in range(len(spots))]
    ids = ([0] if o.write_transparency else []) + spot_ids
    blocks = {
        1005: rs.encode_resolution_info(dpi),
        1006: rs.encode_pascal_names(names, o.name_codepage),
        1045: rs.encode_unicode_names(names),
        1077: rs.encode_display_info(display),
        1053: rs.encode_alpha_ids(ids),
        1067: rs.encode_alt_spot_colors(
            [rs.AltSpotColor(i, s.alt_color[0], s.alt_color[1]) for i, s in zip(spot_ids, spots, strict=True)]
        ),
    }
    order = [1005, 1006, 1045, 1077, 1053, 1067]  # Photoshop's order in the references
    return rs.build([rs.Resource(i, blocks[i]) for i in order if i in o.resources])


def write_spot_tiff(
    path: Path,
    cmyk: np.ndarray,
    alpha: np.ndarray | None,
    spots: list[SpotChannel],
    dpi: float,
    icc: bytes | None,
    options: EncoderOptions | None = None,
) -> Path:
    """cmyk: H x W x 4 uint8 ink (0 = none), already premultiplied by alpha if alpha is given."""
    o = options or EncoderOptions()
    h, w = cmyk.shape[:2]
    if cmyk.dtype != np.uint8 or cmyk.shape[2] != 4:
        raise ValueError("cmyk must be H x W x 4 uint8")
    planes = [cmyk]
    extras: list[int] = []
    if o.write_transparency:
        if alpha is None or alpha.shape != (h, w):
            raise ValueError("alpha required (H x W uint8) when write_transparency is set")
        planes.append(alpha[:, :, None])
        extras.append(o.alpha_extra_sample)
    for s in spots:
        if s.ink.shape != (h, w) or s.ink.dtype != np.uint8:
            raise ValueError(f"spot {s.name!r} must be H x W uint8")
        planes.append(((255 - s.ink) if o.invert_spots else s.ink)[:, :, None])
        extras.append(o.spot_extra_sample)
    data = np.ascontiguousarray(np.concatenate(planes, axis=2))

    compression = {None: None, "lzw": "lzw", "zip": "adobe_deflate"}[o.compression]
    # NewSubfileType and Orientation, as Photoshop writes them
    extratags: list[tuple[int, int, int, int | bytes, bool]] = [(254, 4, 1, 0, True), (274, 3, 1, 1, True)]
    blob = _resource_blob(spots, dpi, o)
    if o.resources:
        extratags.append((34377, 1, len(blob), blob, True))
    tifffile.imwrite(
        path,
        data,
        photometric="separated",
        planarconfig="contig",
        extrasamples=extras or None,
        compression=compression,
        predictor=(2 if o.predictor and compression else None),
        rowsperstrip=h if compression is None else None,
        resolution=(dpi, dpi),
        resolutionunit="INCH",
        iccprofile=icc,
        software=o.software,
        metadata=None,
        byteorder=o.byteorder,
        extratags=extratags,
    )
    return Path(path)


def rgba_to_cmyk(
    rgba: np.ndarray, icc: bytes, intent: str = "relative", bpc: bool = True
) -> tuple[np.ndarray, np.ndarray]:
    """sRGB(A) -> CMYK ink in the given output profile, premultiplied by alpha like Photoshop's associated alpha."""
    from kana_engine.core.imageops import from_numpy, to_numpy

    if rgba.shape[2] == 3:
        rgba = np.dstack([rgba, np.full(rgba.shape[:2], 255, np.uint8)])
    alpha = rgba[:, :, 3].copy()
    with tempfile.NamedTemporaryFile(suffix=".icc") as f:
        f.write(icc)
        f.flush()
        img = from_numpy(np.ascontiguousarray(rgba[:, :, :3]))
        cmyk = img.icc_transform(f.name, input_profile="srgb", intent=intent, black_point_compensation=bpc, depth=8)
        ink = to_numpy(cmyk.cast("uchar"))
    ink = (ink.astype(np.uint16) * alpha[:, :, None] + 127) // 255
    return ink.astype(np.uint8), alpha

"""M2: structural and pixel inspection of (Photoshop) TIFFs. Read-only; never writes to the input."""

from __future__ import annotations

import hashlib
import struct
from pathlib import Path
from typing import cast

import numpy as np
import tifffile

from kana_engine.prepress import estimate_choke
from kana_engine.tiff import resources as rs

COLOR_SAMPLES = {0: ["Gray"], 1: ["Gray"], 2: ["R", "G", "B"], 5: ["C", "M", "Y", "K"]}
EXTRA_SAMPLE_KIND = {0: "unspecified", 1: "associated alpha", 2: "unassociated alpha"}
PIXEL_ANALYSIS_MAX = 200_000_000  # samples*pixels guard for loading pixels


def icc_description(icc: bytes) -> str | None:
    """Profile description from the ICC tag table ('desc' v2 or 'mluc' v4)."""
    try:
        n = struct.unpack(">I", icc[128:132])[0]
        for k in range(n):
            sig, off, size = struct.unpack(">4sII", icc[132 + 12 * k : 144 + 12 * k])
            if sig != b"desc":
                continue
            t = icc[off : off + size]
            if t[:4] == b"desc":
                cnt = struct.unpack(">I", t[8:12])[0]
                return t[12 : 12 + cnt].rstrip(b"\x00").decode("latin-1")
            if t[:4] == b"mluc":
                (_rec_size,) = struct.unpack(">I", t[12:16])
                ln, of = struct.unpack(">II", t[16 + 4 : 16 + 12])
                return t[of : of + ln].decode("utf-16-be")
    except (struct.error, UnicodeDecodeError):
        pass
    return None


def _tag_value(tag) -> object:
    v = tag.value
    if isinstance(v, (bytes, bytearray)):
        return {"bytes": len(v), "sha256": hashlib.sha256(v).hexdigest()[:16]}
    if isinstance(v, dict):
        return {k: str(x) for k, x in v.items()}
    if isinstance(v, tuple):
        v = [int(x) if hasattr(x, "__int__") and not isinstance(x, float) else x for x in v]
        return v if len(v) <= 16 else {"count": len(v)}
    if hasattr(v, "value") and hasattr(v, "name"):  # enums
        return int(v.value)
    return v if isinstance(v, (int, float, str)) else str(v)


def inspect(path: Path, analyse_pixels: bool = True) -> dict:
    path = Path(path)
    with tifffile.TiffFile(path) as t:
        pg = t.pages.first
        tags = {str(tag.code): {"name": tag.name, "value": _tag_value(tag)} for tag in pg.tags.values()}
        photometric = int(pg.photometric)
        spp = int(pg.samplesperpixel)
        extras = [int(e) for e in (pg.extrasamples or ())]
        res_blob = pg.tags[34377].value if 34377 in pg.tags else b""
        icc = pg.tags[34675].value if 34675 in pg.tags else None
        layout = {
            "byteorder": t.byteorder,
            "bigtiff": t.is_bigtiff,
            "pages": len(t.pages),
            "width": pg.imagewidth,
            "height": pg.imagelength,
            "samples_per_pixel": spp,
            "bits_per_sample": list(pg.bitspersample) if isinstance(pg.bitspersample, tuple) else pg.bitspersample,
            "photometric": photometric,
            "compression": int(pg.compression),
            "predictor": int(pg.predictor),
            "planar": int(pg.planarconfig),
            "rows_per_strip": int(pg.rowsperstrip),
            "strips": len(pg.dataoffsets),
            "extra_samples": extras,
            "dpi": _dpi(pg),
        }
        arr = None
        if analyse_pixels and pg.imagewidth * pg.imagelength * spp <= PIXEL_ANALYSIS_MAX:
            arr = pg.asarray()

    resources = rs.parse(res_blob) if res_blob else []
    res_out = []
    decoded: dict[int, object] = {}
    for r in resources:
        d = rs.decode_known(r)
        if d is not None:
            decoded[r.id] = d
        res_out.append(
            {
                "id": r.id,
                "name": rs.RESOURCE_NAMES.get(r.id, "?"),
                "bytes": len(r.data),
                "sha256": hashlib.sha256(r.data).hexdigest()[:16],
                **({"decoded": d} if d is not None else {}),
            }
        )

    colour = COLOR_SAMPLES.get(photometric, [f"c{i}" for i in range(spp - len(extras))])
    names_u = cast(list[str], decoded.get(1045) or decoded.get(1006) or [])
    display = decoded.get(1077) or []
    channels = [{"index": i, "role": "colour", "name": n} for i, n in enumerate(colour)]
    for k, e in enumerate(extras):
        ch = {
            "index": len(colour) + k,
            "role": EXTRA_SAMPLE_KIND.get(e, f"extra {e}"),
            "extra_sample": e,
            "name": names_u[k] if k < len(names_u) else None,
        }
        if isinstance(display, list) and k < len(display) and isinstance(display[k], dict):
            ch["display_kind"] = display[k]["kind_name"]
            ch["display_color"] = display[k]["color"]
            ch["opacity"] = display[k]["opacity"]
        channels.append(ch)

    report = {
        "file": path.name,
        "bytes": path.stat().st_size,
        "sha256": _sha(path),
        "layout": layout,
        "channels": channels,
        "icc": (
            {"bytes": len(icc), "description": icc_description(icc), "sha256": hashlib.sha256(icc).hexdigest()[:16]}
            if icc
            else None
        ),
        "software": tags.get("305", {}).get("value"),
        "tags": tags,
        "resources": res_out,
        "has_layers": "37724" in tags,
    }
    if arr is not None:
        report["pixels"] = _pixel_analysis(arr, channels)
    else:
        report["pixels"] = {"skipped": "pixel analysis disabled or image too large"}
    return report


def _dpi(pg) -> float | None:
    try:
        x = pg.tags[282].value
        unit = int(pg.tags[296].value) if 296 in pg.tags else 2
        v = x[0] / x[1]
        return round(v * 2.54, 4) if unit == 3 else round(v, 4)
    except (KeyError, ZeroDivisionError, TypeError):
        return None


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _pixel_analysis(arr: np.ndarray, channels: list[dict]) -> dict:
    if arr.ndim == 2:
        arr = arr[:, :, None]
    out: dict = {"per_channel": []}
    for ch in channels:
        c = arr[..., ch["index"]]
        out["per_channel"].append(
            {
                "index": ch["index"],
                "name": ch["name"] or ch["role"],
                "min": int(c.min()),
                "max": int(c.max()),
                "mean": round(float(c.mean()), 3),
                "frac_0": round(float((c == 0).mean()), 5),
                "frac_255": round(float((c == 255).mean()), 5),
            }
        )
    alpha_ch = next((c for c in channels if c.get("extra_sample") in (1, 2)), None)
    spots = [c for c in channels if c.get("display_kind") == "spot"]
    if alpha_ch is None:
        return out
    alpha = arr[..., alpha_ch["index"]]
    colour_idx = [c["index"] for c in channels if c["role"] == "colour"]
    semi = (alpha > 0) & (alpha < 255)
    out["alpha"] = {
        "opaque": round(float((alpha == 255).mean()), 5),
        "semi": round(float(semi.mean()), 5),
        "transparent": round(float((alpha == 0).mean()), 5),
        "colour_zero_where_transparent": bool((arr[..., colour_idx][alpha == 0] == 0).all()),
        "colour_le_alpha_where_semi (premultiplied)": bool((arr[..., colour_idx][semi] <= alpha[semi][:, None]).all())
        if semi.any()
        else None,
    }
    out["spots"] = []
    for s in spots:
        raw = arr[..., s["index"]]
        # polarity: white ink follows the transparency, so whichever reading is closer to alpha is right
        a16, r16 = alpha.astype(np.int16), raw.astype(np.int16)
        inverted = bool(np.abs((255 - r16) - a16).mean() < np.abs(r16 - a16).mean())
        ink = (255 - raw) if inverted else raw
        info = {
            "name": s["name"],
            "polarity": "inverted (0 = full ink)" if inverted else "normal (255 = full ink)",
            "coverage_full_ink": round(float((ink == 255).mean()), 5),
            "ink_outside_alpha_px": int(((ink > 0) & (alpha == 0)).sum()),
        }
        info["choke"] = estimate_choke(alpha, ink.astype(np.uint8))
        if 3 in colour_idx and len(colour_idx) == 4:  # CMYK: white under heavy black?
            hk = (alpha == 255) & (arr[..., 3] > 200)
            info["white_under_high_K_mean"] = round(float(ink[hk].mean()), 2) if hk.any() else None
        out["spots"].append(info)
    return out

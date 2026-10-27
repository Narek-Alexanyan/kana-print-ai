"""Photoshop image resource blocks ("8BIM"), as stored in TIFF tag 34377.

Byte layouts follow the Adobe Photoshop File Format Specification and were checked byte-for-byte against
KANA's reference TIFFs (Photoshop 23.1, Windows, Russian UI).
"""

from __future__ import annotations

import struct
from dataclasses import dataclass

RESOURCE_NAMES = {
    1005: "ResolutionInfo",
    1006: "AlphaNames (Pascal)",
    1007: "DisplayInfo (obsolete)",
    1011: "PrintFlags",
    1013: "ColorHalftoningInfo",
    1016: "ColorTransferFunctions",
    1024: "LayerStateInfo",
    1026: "LayerGroupInfo",
    1032: "GridAndGuides",
    1036: "Thumbnail",
    1037: "GlobalAngle",
    1043: "SpotHalftone",
    1044: "DocumentIDSeed",
    1045: "AlphaNames (Unicode)",
    1049: "GlobalAltitude",
    1050: "Slices",
    1053: "AlphaIdentifiers",
    1054: "URLList",
    1057: "VersionInfo",
    1061: "CaptionDigest",
    1062: "PrintScale",
    1064: "PixelAspectRatio",
    1067: "AlternateSpotColors",
    1069: "LayerSelectionIDs",
    1072: "LayerGroupsEnabled",
    1077: "DisplayInfo",
    1082: "PrintInfo",
    1083: "PrintStyle",
    10000: "PrintFlagsInfo",
}

KIND_NAMES = {0: "alpha (selected areas)", 1: "alpha (masked areas)", 2: "spot"}
COLOR_SPACES = {0: "RGB", 1: "HSB", 2: "CMYK", 7: "Lab", 8: "Gray"}


@dataclass
class Resource:
    id: int
    data: bytes
    name: str = ""  # resource name (almost always empty)


def parse(blob: bytes) -> list[Resource]:
    out: list[Resource] = []
    i = 0
    while i + 12 <= len(blob):
        if blob[i : i + 4] != b"8BIM":
            raise ValueError(f"bad resource signature at offset {i}: {blob[i : i + 4]!r}")
        rid = struct.unpack(">H", blob[i + 4 : i + 6])[0]
        nlen = blob[i + 6]
        name = blob[i + 7 : i + 7 + nlen].decode("latin-1")
        j = i + 6 + 1 + nlen + ((1 + nlen) % 2)
        size = struct.unpack(">I", blob[j : j + 4])[0]
        out.append(Resource(rid, bytes(blob[j + 4 : j + 4 + size]), name))
        i = j + 4 + size + (size % 2)
    return out


def build(resources: list[Resource]) -> bytes:
    parts = []
    for r in resources:
        nm = r.name.encode("latin-1")
        pascal = bytes([len(nm)]) + nm
        if len(pascal) % 2:
            pascal += b"\x00"
        pad = b"\x00" if len(r.data) % 2 else b""
        parts.append(b"8BIM" + struct.pack(">H", r.id) + pascal + struct.pack(">I", len(r.data)) + r.data + pad)
    return b"".join(parts)


# ---------------------------------------------------------------- individual resources


def encode_pascal_names(names: list[str], codepage: str = "cp1251") -> bytes:
    out = b""
    for n in names:
        b = n.encode(codepage, errors="replace")[:255]
        out += bytes([len(b)]) + b
    return out


def decode_pascal_names(data: bytes, codepage: str = "cp1251") -> list[str]:
    out, i = [], 0
    while i < len(data):
        n = data[i]
        out.append(data[i + 1 : i + 1 + n].decode(codepage, errors="replace"))
        i += 1 + n
    return out


def encode_unicode_names(names: list[str]) -> bytes:
    out = b""
    for n in names:
        u = (n + "\x00").encode("utf-16-be")
        out += struct.pack(">I", len(u) // 2) + u
    return out


def decode_unicode_names(data: bytes) -> list[str]:
    out, i = [], 0
    while i + 4 <= len(data):
        n = struct.unpack(">I", data[i : i + 4])[0]
        out.append(data[i + 4 : i + 4 + 2 * n].decode("utf-16-be").rstrip("\x00"))
        i += 4 + 2 * n
    return out


@dataclass
class DisplayInfo:
    color_space: int = 0
    color: tuple[int, int, int, int] = (65535, 0, 0, 0)
    opacity: int = 100  # 0..100 ("solidity" for spot channels)
    kind: int = 2  # 0 alpha selected, 1 alpha masked, 2 spot


def encode_display_info(records: list[DisplayInfo]) -> bytes:
    out = struct.pack(">I", 1)
    for r in records:
        out += struct.pack(">H4HHB", r.color_space, *r.color, r.opacity, r.kind)
    return out


def decode_display_info(data: bytes) -> list[DisplayInfo]:
    version = struct.unpack(">I", data[:4])[0]
    if version != 1:
        raise ValueError(f"unsupported DisplayInfo version {version}")
    out = []
    for i in range(4, len(data) - 12, 13):
        cs, c0, c1, c2, c3, op, kind = struct.unpack(">H4HHB", data[i : i + 13])
        out.append(DisplayInfo(cs, (c0, c1, c2, c3), op, kind))
    return out


def encode_alpha_ids(ids: list[int]) -> bytes:
    return b"".join(struct.pack(">I", i) for i in ids)


def decode_alpha_ids(data: bytes) -> list[int]:
    return [struct.unpack(">I", data[i : i + 4])[0] for i in range(0, len(data) - 3, 4)]


@dataclass
class AltSpotColor:
    channel_id: int
    color_space: int = 7  # Lab
    color: tuple[int, int, int, int] = (6260, 9037, 7816, 0)  # as in KANA's references (a red)


def encode_alt_spot_colors(items: list[AltSpotColor]) -> bytes:
    out = struct.pack(">HH", 1, len(items))
    for it in items:
        out += struct.pack(">IH4H", it.channel_id, it.color_space, *it.color)
    return out


def decode_alt_spot_colors(data: bytes) -> list[AltSpotColor]:
    _, n = struct.unpack(">HH", data[:4])
    out = []
    for k in range(n):
        cid, cs, *col = struct.unpack(">IH4H", data[4 + 14 * k : 18 + 14 * k])
        out.append(AltSpotColor(cid, cs, tuple(col)))
    return out


def encode_resolution_info(dpi: float) -> bytes:
    fixed = round(dpi * 65536)
    # hRes(16.16) hResUnit=1 (ppi) widthUnit=2 (cm), same for vertical — as Photoshop wrote in the references
    return struct.pack(">IHHIHH", fixed, 1, 2, fixed, 1, 2)


def decode_resolution_info(data: bytes) -> dict:
    h, hu, wu, v, _vu, _hgu = struct.unpack(">IHHIHH", data[:16])
    return {"h_dpi": h / 65536, "v_dpi": v / 65536, "h_unit": hu, "width_unit": wu}


def decode_known(r: Resource) -> object | None:
    try:
        match r.id:
            case 1005:
                return decode_resolution_info(r.data)
            case 1006:
                return decode_pascal_names(r.data)
            case 1045:
                return decode_unicode_names(r.data)
            case 1053:
                return decode_alpha_ids(r.data)
            case 1067:
                return [vars(a) for a in decode_alt_spot_colors(r.data)]
            case 1077:
                return [
                    {
                        **vars(d),
                        "kind_name": KIND_NAMES.get(d.kind, "?"),
                        "color_space_name": COLOR_SPACES.get(d.color_space, "?"),
                    }
                    for d in decode_display_info(r.data)
                ]
    except (ValueError, struct.error, UnicodeDecodeError) as e:
        return {"decode_error": str(e)}
    return None

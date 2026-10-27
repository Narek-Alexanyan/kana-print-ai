# ARCHIVED EXPERIMENT (2026-10-26). Proved tifffile can write a spot channel + Photoshop resources.
# Superseded by src/kana_engine/tiff/encoder.py. Cited by docs/research/tiff_spot_maintop.md. Not imported anywhere.
"""PoC: RGB + one spot channel "W1" TIFF with Photoshop image resources (HYPOTHESIS layout; must be diffed vs a real Photoshop file)."""
import struct, sys, numpy as np, tifffile

def irb(rid, data):
    # 8BIM block: sig, id, empty pascal name (2 bytes: len 0 + pad), size, data padded to even
    out = b'8BIM' + struct.pack('>H', rid) + b'\x00\x00' + struct.pack('>I', len(data)) + data
    return out + (b'\x00' if len(data) % 2 else b'')

def pascal(s):  # 1006: series of Pascal strings (no per-name padding: UNVERIFIED)
    b = s.encode('latin-1'); return bytes([len(b)]) + b

def ustr(s):    # PSD Unicode string: 4-byte count of UTF-16 units + UTF-16BE (+ trailing NUL as Photoshop does: UNVERIFIED)
    u = (s + '\x00').encode('utf-16-be'); return struct.pack('>I', len(u)//2) + u

def display_info_1077(cs, comps, opacity, kind):
    return struct.pack('>HHHHHHB', cs, *comps, opacity, kind)

name = 'W1'
res = b''.join([
    irb(1006, pascal(name)),
    irb(1045, ustr(name)),
    # version=1, then 13-byte record: CMYK colorspace(2) white-ish (0=100% ink in PS Color struct -> all 65535 = 0% ink), opacity 100, kind 2 = spot
    irb(1077, struct.pack('>I', 1) + display_info_1077(2, (65535, 65535, 65535, 65535), 100, 2)),
])

h, w = 64, 64
rgb = np.zeros((h, w, 3), np.uint8); rgb[16:48, 16:48] = (200, 30, 30)
spot = np.full((h, w), 255, np.uint8); spot[16:48, 16:48] = 0   # HYPOTHESIS: 0 = full ink, 255 = no ink in TIFF (per photocraft PR #7415 probes)
data = np.dstack([rgb, spot])
for comp in (None, 'lzw', 'zlib'):
    fn = sys.argv[1] + f'/w1_{comp or "none"}.tif'
    tifffile.imwrite(fn, data, photometric='rgb', planarconfig='contig', extrasamples=['unspecified'],
                     compression=comp, resolution=(300, 300), resolutionunit='inch',
                     extratags=[(34377, 7, len(res), res, True)])
    with tifffile.TiffFile(fn) as t:
        p = t.pages[0]
        print(fn, 'spp', p.samplesperpixel, 'photometric', p.photometric.name, 'extrasamples', p.extrasamples,
              'compression', p.compression.name, '34377 len', len(p.tags[34377].value),
              'roundtrip ok', np.array_equal(p.asarray(), data))

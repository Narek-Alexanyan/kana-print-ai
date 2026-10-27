#!/usr/bin/env python3
# RESEARCH SCRIPT (2026-10-26). Evidence for docs/research/memory_limits.md. Not imported anywhere.
"""KANA Print AI - memory/time micro-benchmarks for large-image processing.

Each test runs in a fresh child process; the driver collects the child's peak RSS
via os.wait4() (ru_maxrss, KiB on Linux) and wall time. All images are synthetic.

Usage:
    python memtest.py --workdir DIR            # run everything
    python memtest.py --workdir DIR TEST ...   # run selected tests
"""
import argparse
import os
import subprocess
import sys
import time

# ~50 MP RGBA "customer artwork"
W50, H50 = 8660, 5774            # 50.0 MP
# DTF gang-sheet slice: 22.8" x 39.4" @300 dpi, 5 channels (CMYK + white)
WD, HD, CD = 6850, 11811, 5      # 80.9 MP, 404.5 MB uncompressed uint8
# "decompression bomb": tiny file, huge header dimensions
WB, HB = 20000, 20000            # 400 MP


def p(workdir, name):
    return os.path.join(workdir, name)


# ----------------------------------------------------------------- generators
def gen_inputs(wd):
    import pyvips
    # 50 MP RGBA PNG: gradients + gaussian noise (so it isn't trivially compressible)
    xyz = pyvips.Image.xyz(W50, H50)
    x, y = xyz[0], xyz[1]
    noise = pyvips.Image.gaussnoise(W50, H50, sigma=8, mean=0)
    r = x * (255.0 / W50) + noise
    g = y * (255.0 / H50) + noise
    b = ((x + y) % 256) + noise
    a = (x * 0 + 255)
    img = r.bandjoin([g, b, a]).cast("uchar")
    img = img.copy(interpretation="srgb")
    img.pngsave(p(wd, "art50.png"), compression=1)
    # 400 MP all-zero greyscale PNG (zip-bomb style)
    z = pyvips.Image.black(WB, HB).cast("uchar")
    z.pngsave(p(wd, "bomb400.png"), compression=9)
    for f in ("art50.png", "bomb400.png"):
        print(f, os.path.getsize(p(wd, f)) / 1e6, "MB")


# ----------------------------------------------------------------------- tests
def t_baseline(wd):
    import numpy, PIL.Image, cv2, pyvips, tifffile  # noqa: F401


def t_pil_decode(wd):
    from PIL import Image
    im = Image.open(p(wd, "art50.png"))
    im.load()
    return f"{im.size} {im.mode}"


def t_pil_float32(wd):
    import numpy as np
    from PIL import Image
    im = Image.open(p(wd, "art50.png"))
    im.load()
    a = np.asarray(im)
    f = a.astype(np.float32) / 255.0
    return f"float32 array {f.nbytes/1e6:.0f} MB"


def t_pil_bomb(wd):
    from PIL import Image
    try:
        im = Image.open(p(wd, "bomb400.png"))
        return f"opened {im.size} (no error)"
    except Image.DecompressionBombError as e:
        return f"DecompressionBombError: {str(e)[:80]}"


def t_vips_bomb_header(wd):
    import pyvips
    im = pyvips.Image.new_from_file(p(wd, "bomb400.png"), access="sequential")
    return f"header only: {im.width}x{im.height} bands={im.bands} (no pixels decoded)"


def t_cv2_blur_erode(wd):
    import cv2
    import numpy as np
    a = cv2.imread(p(wd, "art50.png"), cv2.IMREAD_UNCHANGED)
    b = cv2.GaussianBlur(a, (0, 0), 5)
    e = cv2.erode(b, np.ones((5, 5), np.uint8))
    cv2.imwrite(p(wd, "out_cv2.png"), e, [cv2.IMWRITE_PNG_COMPRESSION, 1])
    return f"{a.shape}"


def t_cv2_float32_blur(wd):
    import cv2
    import numpy as np
    a = cv2.imread(p(wd, "art50.png"), cv2.IMREAD_UNCHANGED)
    f = a.astype(np.float32) / 255.0
    b = cv2.GaussianBlur(f, (0, 0), 5)
    return f"float32 blur {b.nbytes/1e6:.0f} MB"


def t_vips_seq(wd):
    import pyvips
    im = pyvips.Image.new_from_file(p(wd, "art50.png"), access="sequential")
    im = im.gaussblur(5)
    mask = pyvips.Image.new_from_array([[255] * 5] * 5)
    im = im.erode(mask)
    im.pngsave(p(wd, "out_vips.png"), compression=1)
    return "load->gaussblur->erode->pngsave"


def t_vips_seq_resize(wd):
    import pyvips
    im = pyvips.Image.new_from_file(p(wd, "art50.png"), access="sequential")
    im = im.resize(2.0)  # 50 MP -> 200 MP
    im.tiffsave(p(wd, "out_vips_200mp.tif"), tile=True, compression="deflate",
                bigtiff=True)
    return "load->resize x2 (200 MP)->tiled deflate BigTIFF"


# ---- 5-channel DTF TIFF writes ----
def _dtf_array():
    import numpy as np
    a = np.empty((HD, WD, CD), np.uint8)
    xs = (np.arange(WD, dtype=np.uint16) * 255 // WD).astype(np.uint8)
    ys = (np.arange(HD, dtype=np.uint32) * 255 // HD).astype(np.uint8)
    a[..., 0] = xs[None, :]
    a[..., 1] = ys[:, None]
    a[..., 2] = (xs[None, :] ^ ys[:, None])
    a[..., 3] = 0
    a[..., 4] = 0
    a[2000:9000, 1000:6000, 4] = 255  # white underbase block
    rng = np.random.default_rng(0)
    for y0 in range(0, HD, 512):  # add 0..15 noise to CMY in row chunks
        sl = a[y0:y0 + 512, :, :3]
        sl += rng.integers(0, 16, sl.shape, dtype=np.uint8)
    return a


def _tifffile_write(wd, compression, name):
    import tifffile
    a = _dtf_array()
    tifffile.imwrite(p(wd, name), a, photometric="separated",
                     extrasamples=[0], planarconfig="contig",
                     compression=compression, rowsperstrip=64,
                     bigtiff=False)
    return f"{os.path.getsize(p(wd, name))/1e6:.0f} MB on disk"


def t_tf_none(wd):
    return _tifffile_write(wd, None, "dtf_tf_none.tif")


def t_tf_lzw(wd):
    return _tifffile_write(wd, "lzw", "dtf_tf_lzw.tif")


def t_tf_zlib(wd):
    return _tifffile_write(wd, "zlib", "dtf_tf_zlib.tif")


def t_tf_tiles_gen(wd):
    """tifffile writing tiles from a generator - full array never materialised."""
    import numpy as np
    import tifffile
    T = 512
    rng = np.random.default_rng(0)

    def tiles():
        for ty in range(0, HD, T):
            for tx in range(0, WD, T):
                t = np.zeros((T, T, CD), np.uint8)
                yy = np.arange(ty, ty + T)[:, None]
                xx = np.arange(tx, tx + T)[None, :]
                t[..., 0] = (xx * 255 // WD) & 255
                t[..., 1] = (yy * 255 // HD) & 255
                t[..., :3] += rng.integers(0, 16, (T, T, 3), dtype=np.uint8)
                yield t
    name = "dtf_tf_tiles.tif"
    tifffile.imwrite(p(wd, name), tiles(), shape=(HD, WD, CD), dtype=np.uint8,
                     tile=(T, T), photometric="separated",
                     extrasamples=[0], compression="zlib", maxworkers=1)
    return f"{os.path.getsize(p(wd, name))/1e6:.0f} MB on disk"


def _vips_dtf():
    import pyvips
    xyz = pyvips.Image.xyz(WD, HD)
    x, y = xyz[0], xyz[1]
    c = x * (255.0 / WD)
    m = y * (255.0 / HD)
    yel = (c.cast("uchar") ^ m.cast("uchar"))
    k = x * 0
    white = pyvips.Image.black(WD, HD).draw_rect(255, 1000, 2000, 5000, 7000, fill=True)
    nz = pyvips.Image.gaussnoise(WD, HD, sigma=4, mean=8)
    im = (c + nz).bandjoin([m + nz, yel + nz, k, white]).cast("uchar")
    return im.copy(interpretation="cmyk")


def _vips_write(wd, name, **kw):
    im = _vips_dtf()
    im.tiffsave(p(wd, name), **kw)
    return f"{os.path.getsize(p(wd, name))/1e6:.0f} MB on disk"


def t_vips_strip_none(wd):
    return _vips_write(wd, "dtf_v_strip_none.tif", compression="none")


def t_vips_strip_lzw(wd):
    return _vips_write(wd, "dtf_v_strip_lzw.tif", compression="lzw")


def t_vips_tile_deflate(wd):
    return _vips_write(wd, "dtf_v_tile_deflate.tif", compression="deflate",
                       tile=True, tile_width=512, tile_height=512)


def t_vips_tile_lzw_big(wd):
    return _vips_write(wd, "dtf_v_tile_lzw_big.tif", compression="lzw",
                       tile=True, tile_width=512, tile_height=512, bigtiff=True)


def t_vips_conv_tile(wd):
    """Realistic: existing 5ch TIFF (from tf_none) -> sequential -> tiled deflate BigTIFF."""
    import pyvips
    im = pyvips.Image.new_from_file(p(wd, "dtf_tf_none.tif"), access="sequential")
    im.tiffsave(p(wd, "dtf_conv_tile.tif"), compression="deflate", tile=True,
                tile_width=512, tile_height=512, bigtiff=True)
    return f"{im.bands} bands {im.interpretation}, {os.path.getsize(p(wd, 'dtf_conv_tile.tif'))/1e6:.0f} MB"


def t_vips_conv_strip(wd):
    import pyvips
    im = pyvips.Image.new_from_file(p(wd, "dtf_tf_lzw.tif"), access="sequential")
    im.tiffsave(p(wd, "dtf_conv_strip.tif"), compression="lzw", predictor="horizontal")
    return f"{os.path.getsize(p(wd, 'dtf_conv_strip.tif'))/1e6:.0f} MB"


TESTS = [
    ("baseline", t_baseline, "import numpy/PIL/cv2/pyvips/tifffile only"),
    ("pil_decode", t_pil_decode, "Pillow decode 50 MP RGBA PNG"),
    ("pil_float32", t_pil_float32, "Pillow decode + np float32 /255"),
    ("pil_bomb", t_pil_bomb, "Pillow open 400 MP zero PNG (bomb check)"),
    ("vips_bomb_header", t_vips_bomb_header, "pyvips header of 400 MP PNG"),
    ("cv2_blur_erode", t_cv2_blur_erode, "cv2 imread + GaussianBlur s=5 + erode 5x5 + PNG write"),
    ("cv2_float32_blur", t_cv2_float32_blur, "cv2 imread + float32 + GaussianBlur"),
    ("vips_seq", t_vips_seq, "pyvips seq load + gaussblur + erode + PNG save"),
    ("vips_seq_resize", t_vips_seq_resize, "pyvips seq load + 2x resize (200 MP) + tiled BigTIFF"),
    ("tf_none", t_tf_none, "tifffile 5ch DTF, uncompressed (full array)"),
    ("tf_lzw", t_tf_lzw, "tifffile 5ch DTF, LZW (imagecodecs)"),
    ("tf_zlib", t_tf_zlib, "tifffile 5ch DTF, zlib/deflate"),
    ("tf_tiles_gen", t_tf_tiles_gen, "tifffile 5ch DTF, tiles from generator, zlib"),
    ("vips_strip_none", t_vips_strip_none, "pyvips 5ch DTF strip, uncompressed"),
    ("vips_strip_lzw", t_vips_strip_lzw, "pyvips 5ch DTF strip, LZW"),
    ("vips_tile_deflate", t_vips_tile_deflate, "pyvips 5ch DTF tiled 512, deflate"),
    ("vips_tile_lzw_big", t_vips_tile_lzw_big, "pyvips 5ch DTF tiled 512, LZW, BigTIFF"),
    ("vips_conv_tile", t_vips_conv_tile, "pyvips seq read 5ch uncompressed TIFF -> tiled deflate BigTIFF"),
    ("vips_conv_strip", t_vips_conv_strip, "pyvips seq read 5ch LZW TIFF -> strip LZW+predictor"),
]


def child(name, wd):
    fn = dict((n, f) for n, f, _ in TESTS)[name]
    res = fn(wd)
    # VmHWM = peak RSS of *this* process image (reset at exec, unlike ru_maxrss
    # which Linux carries across fork+exec from the parent)
    hwm = [l for l in open("/proc/self/status") if l.startswith("VmHWM")][0]
    print(res or "")
    print("HWM_KB", int(hwm.split()[1]))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--workdir", required=True)
    ap.add_argument("--child")
    ap.add_argument("--gen", action="store_true")
    ap.add_argument("tests", nargs="*")
    a = ap.parse_args()
    os.makedirs(a.workdir, exist_ok=True)
    if a.child:
        return child(a.child, a.workdir)
    if a.gen or not os.path.exists(p(a.workdir, "art50.png")):
        gen_inputs(a.workdir)
    names = a.tests or [n for n, _, _ in TESTS]
    print("| test | description | wall s | peak RSS MB | note |")
    print("|---|---|---|---|---|")
    for n in names:
        desc = dict((t[0], t[2]) for t in TESTS)[n]
        t0 = time.perf_counter()
        pr = subprocess.Popen([sys.executable, "-I", os.path.abspath(__file__),
                               "--workdir", a.workdir, "--child", n],
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        raw = pr.stdout.read().decode().strip()
        status = pr.wait()
        dt = time.perf_counter() - t0
        hwm = [l for l in raw.splitlines() if l.startswith("HWM_KB")]
        rss = f"{int(hwm[0].split()[1])/1024:.0f}" if hwm else "?"
        out = " / ".join(l for l in raw.splitlines() if l and not l.startswith("HWM_KB"))
        note = out[-140:] if status == 0 else f"EXIT {status}: {out[-140:]}"
        print(f"| {n} | {desc} | {dt:.2f} | {rss} | {note} |", flush=True)


if __name__ == "__main__":
    main()

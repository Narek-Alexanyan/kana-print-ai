"""Deterministic drawing primitives for synthetic evaluation designs.

Every operation is chosen to give the same bytes on any machine with the locked dependencies:
- shapes are rasterised with integer OpenCV drawing (LINE_8) at SS x resolution and reduced with exact
  integer sums (anti-aliased coverage without floating-point reductions);
- blur is a three-pass integer box filter (cumulative sums in int64);
- noise is resampled with cv2.INTER_LINEAR_EXACT (bit-exact by design);
- text is rendered by libvips from the pinned font file in ./fonts;
- compositing uses element-wise float64 operations only.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from pathlib import Path

import cv2
import numpy as np
import pyvips

SS = 4  # supersampling factor for shape coverage
FONT_FILE = Path(__file__).parent / "fonts" / "DejaVuSans.ttf"
FONT_FAMILY = "DejaVu Sans"  # covers Armenian (incl. punctuation U+055A-U+055F, U+0589) and Latin


def font_sha256() -> str:
    return hashlib.sha256(FONT_FILE.read_bytes()).hexdigest()


# ---------------------------------------------------------------------------------------------------------
# coverage masks (float64 in 0..1)


Box = tuple[float, float, float, float]  # x0, y0, x1, y1 in final pixels


def coverage(
    h: int, w: int, draw: Callable[[np.ndarray, Callable[[float], int], Callable[[float], int]], object], box: Box
) -> np.ndarray:
    """Anti-aliased coverage of a shape inside `box` (clipped to the canvas), returned full-size.

    `draw(big, X, Y)` paints 255 on a uint8 canvas SS times larger than the box; X and Y map canvas
    coordinates into it. Lengths are scaled with `L`."""
    out = np.zeros((h, w), np.float64)
    x0, y0 = max(0, int(np.floor(box[0])) - 2), max(0, int(np.floor(box[1])) - 2)
    x1, y1 = min(w, int(np.ceil(box[2])) + 2), min(h, int(np.ceil(box[3])) + 2)
    if x1 <= x0 or y1 <= y0:
        return out
    hh, ww = y1 - y0, x1 - x0
    big = np.zeros((hh * SS, ww * SS), np.uint8)
    draw(big, lambda v: round((v - x0) * SS), lambda v: round((v - y0) * SS))
    tot = big.reshape(hh, SS, ww, SS).astype(np.int32).sum(axis=(1, 3))
    out[y0:y1, x0:x1] = tot / float(255 * SS * SS)
    return out


def L(v: float) -> int:
    """A length on the supersampled canvas."""
    return max(1, round(v * SS))


def disc(h: int, w: int, cx: float, cy: float, r: float) -> np.ndarray:
    return coverage(
        h, w, lambda b, X, Y: cv2.circle(b, (X(cx), Y(cy)), L(r), 255, -1, cv2.LINE_8), (cx - r, cy - r, cx + r, cy + r)
    )


def ring(h: int, w: int, cx: float, cy: float, r_out: float, r_in: float) -> np.ndarray:
    def d(b, X, Y):
        cv2.circle(b, (X(cx), Y(cy)), L(r_out), 255, -1, cv2.LINE_8)
        cv2.circle(b, (X(cx), Y(cy)), L(r_in), 0, -1, cv2.LINE_8)

    return coverage(h, w, d, (cx - r_out, cy - r_out, cx + r_out, cy + r_out))


def polygon(h: int, w: int, pts: list[tuple[float, float]]) -> np.ndarray:
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return coverage(
        h,
        w,
        lambda b, X, Y: cv2.fillPoly(b, [np.array([(X(x), Y(y)) for x, y in pts], np.int32)], 255, cv2.LINE_8),
        (min(xs), min(ys), max(xs), max(ys)),
    )


def rect(h: int, w: int, x0: float, y0: float, x1: float, y1: float) -> np.ndarray:
    return polygon(h, w, [(x0, y0), (x1, y0), (x1, y1), (x0, y1)])


def rounded_rect(h: int, w: int, x0: float, y0: float, x1: float, y1: float, r: float) -> np.ndarray:
    def d(b, X, Y):
        cv2.rectangle(b, (X(x0 + r), Y(y0)), (X(x1 - r), Y(y1)), 255, -1, cv2.LINE_8)
        cv2.rectangle(b, (X(x0), Y(y0 + r)), (X(x1), Y(y1 - r)), 255, -1, cv2.LINE_8)
        for cx, cy in ((x0 + r, y0 + r), (x1 - r, y0 + r), (x0 + r, y1 - r), (x1 - r, y1 - r)):
            cv2.circle(b, (X(cx), Y(cy)), L(r), 255, -1, cv2.LINE_8)

    return coverage(h, w, d, (x0, y0, x1, y1))


def star(h: int, w: int, cx: float, cy: float, r1: float, r2: float, n: int, rot: float = 0.0) -> np.ndarray:
    pts = []
    for i in range(2 * n):
        r = r1 if i % 2 == 0 else r2
        a = rot + np.pi * i / n
        pts.append((cx + r * float(np.cos(a)), cy + r * float(np.sin(a))))
    return polygon(h, w, pts)


def line(h: int, w: int, p0: tuple[float, float], p1: tuple[float, float], width: float) -> np.ndarray:
    """A stroke `width` px wide (sub-pixel widths give partial coverage: hairlines)."""
    m = width + 1
    return coverage(
        h,
        w,
        lambda b, X, Y: cv2.line(b, (X(p0[0]), Y(p0[1])), (X(p1[0]), Y(p1[1])), 255, L(width), cv2.LINE_8),
        (min(p0[0], p1[0]) - m, min(p0[1], p1[1]) - m, max(p0[0], p1[0]) + m, max(p0[1], p1[1]) + m),
    )


def ellipses(h: int, w: int, items: list[tuple[float, float, float, float, float]]) -> np.ndarray:
    """Union of ellipses (cx, cy, ax, ay, angle_deg)."""

    def d(b, X, Y):
        for cx, cy, ax, ay, ang in items:
            cv2.ellipse(b, (X(cx), Y(cy)), (L(ax), L(ay)), ang, 0, 360, 255, -1, cv2.LINE_8)

    r = max(max(e[2], e[3]) for e in items)
    return coverage(
        h,
        w,
        d,
        (
            min(e[0] for e in items) - r,
            min(e[1] for e in items) - r,
            max(e[0] for e in items) + r,
            max(e[1] for e in items) + r,
        ),
    )


def text(s: str, px: int) -> np.ndarray:
    """Coverage of `s` set in the pinned font, about `px` pixels per em (libvips/pango, anti-aliased)."""
    im = pyvips.Image.text(s, font=f"{FONT_FAMILY} {px}", fontfile=str(FONT_FILE), dpi=72)
    a = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width))
    return a.astype(np.float64) / 255.0


def place(h: int, w: int, mask: np.ndarray, x: int, y: int) -> np.ndarray:
    """Put a small mask into a full-size zero canvas at (x, y), clipped to the canvas."""
    out = np.zeros((h, w), np.float64)
    mh, mw = mask.shape
    x0, y0 = max(0, x), max(0, y)
    x1, y1 = min(w, x + mw), min(h, y + mh)
    if x1 > x0 and y1 > y0:
        out[y0:y1, x0:x1] = mask[y0 - y : y1 - y, x0 - x : x1 - x]
    return out


# ---------------------------------------------------------------------------------------------------------
# exact integer blur, noise


def _box1d(q: np.ndarray, r: int, axis: int) -> np.ndarray:
    pad = [(0, 0)] * q.ndim
    pad[axis] = (r + 1, r)
    c = np.cumsum(np.pad(q, pad, mode="edge"), axis=axis, dtype=np.int64)
    n = q.shape[axis]
    hi = np.take(c, np.arange(2 * r + 1, 2 * r + 1 + n), axis=axis)
    lo = np.take(c, np.arange(0, n), axis=axis)
    return (hi - lo) // (2 * r + 1)


def blur(a: np.ndarray, radius: int) -> np.ndarray:
    """Approximate Gaussian blur of a 0..1 mask: three integer box passes per axis (exact, portable)."""
    if radius <= 0:
        return a.copy()
    q = np.rint(a * 65535).astype(np.int64)
    for _ in range(3):
        q = _box1d(_box1d(q, radius, 0), radius, 1)
    return q / 65535.0


def value_noise(rng: np.random.Generator, h: int, w: int, cells: int, ch: int = 3) -> np.ndarray:
    """Smooth random field, uint8 HxWxch, from a coarse random grid resampled bit-exactly."""
    gh, gw = max(2, h * cells // max(h, w)), max(2, w * cells // max(h, w))
    g = rng.integers(0, 256, (gh, gw, ch), dtype=np.uint8)
    out = cv2.resize(g, (w, h), interpolation=cv2.INTER_LINEAR_EXACT)
    return out.reshape(h, w, ch)


# ---------------------------------------------------------------------------------------------------------
# layer stack with exact ground-truth alpha


class Stack:
    """Premultiplied 'over' compositing of artwork layers; `alpha` is the exact ground truth."""

    def __init__(self, h: int, w: int):
        self.h, self.w = h, w
        self.a = np.zeros((h, w), np.float64)
        self.p = np.zeros((h, w, 3), np.float64)

    def over(self, cov: np.ndarray, colour: tuple[int, int, int] | np.ndarray, opacity: float = 1.0) -> None:
        a = cov * opacity
        c = np.asarray(colour, np.float64)
        self.p = c * a[..., None] + self.p * (1.0 - a)[..., None]  # c: RGB triple or HxWx3 texture
        self.a = a + self.a * (1.0 - a)

    def cut(self, cov: np.ndarray) -> None:
        """Destination-out: make a transparent hole through everything below."""
        self.a = self.a * (1.0 - cov)
        self.p = self.p * (1.0 - cov)[..., None]

    def alpha8(self) -> np.ndarray:
        return np.clip(np.rint(self.a * 255.0), 0, 255).astype(np.uint8)

    def compose(self, bg: tuple[int, int, int] | np.ndarray) -> np.ndarray:
        b = np.asarray(bg, np.float64)
        out = self.p + b * (1.0 - self.a)[..., None]
        return np.clip(np.rint(out), 0, 255).astype(np.uint8)


def pixel_sha256(a: np.ndarray) -> str:
    """Hash of decoded pixels plus shape and dtype (independent of the file encoder)."""
    h = hashlib.sha256()
    h.update(f"{a.shape}|{a.dtype}".encode())
    h.update(np.ascontiguousarray(a).tobytes())
    return h.hexdigest()

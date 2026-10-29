"""Synthetic background-removal fixtures with exact ground-truth alpha, and a fake BiRefNet session.

Shapes are drawn with anti-aliased masks and composited over a plain background, so the true alpha of
every pixel is known. No customer artwork is involved.
"""

from __future__ import annotations

from types import SimpleNamespace

import cv2
import numpy as np
import pyvips

from kana_engine.core import imageops as io
from kana_engine.lab.fixtures import FONT


def _text(text: str, px: float, bold: bool = False) -> np.ndarray:
    font = f"{FONT}{' Bold' if bold else ''} 10"
    return io.to_numpy(pyvips.Image.text(text, font=font, dpi=round(72 * px / 10)))[:, :, 0]


def _place(canvas: np.ndarray, mask: np.ndarray, x: int, y: int) -> np.ndarray:
    out = np.zeros(canvas.shape[:2], np.uint8)
    h, w = min(mask.shape[0], out.shape[0] - y), min(mask.shape[1], out.shape[1] - x)
    out[y : y + h, x : x + w] = mask[:h, :w]
    return out


def compose(layers: list[tuple[np.ndarray, tuple[int, int, int]]], bg: tuple[int, int, int], shape: tuple[int, int]):
    """Paint (mask, colour) layers in order over nothing; return (rgb over `bg`, true alpha)."""
    h, w = shape
    premul = np.zeros((h, w, 3), np.float32)
    a = np.zeros((h, w), np.float32)
    for mask, colour in layers:
        m = mask.astype(np.float32) / 255.0
        premul = premul * (1 - m[..., None]) + np.asarray(colour, np.float32) * m[..., None]
        a = a * (1 - m) + m
    rgb = premul + np.asarray(bg, np.float32) * (1 - a[..., None])
    return np.clip(rgb.round(), 0, 255).astype(np.uint8), np.clip((a * 255).round(), 0, 255).astype(np.uint8)


def flat_logo(w: int = 1600) -> tuple[np.ndarray, np.ndarray]:
    """Flat logo on white: solid disc + square, bold and thin Latin/Armenian text. Returns (rgb, true alpha)."""
    s = w / 1600
    h = round(800 * s)
    disc = np.zeros((h, w), np.uint8)
    cv2.circle(disc, (round(400 * s), round(400 * s)), round(300 * s), 255, -1, cv2.LINE_AA)
    square = np.zeros((h, w), np.uint8)
    p0, p1 = round(320 * s), round(480 * s)
    cv2.rectangle(square, (p0, p0), (p1, p1), 255, -1, cv2.LINE_AA)
    layers = [
        (disc, (232, 93, 4)),
        (square, (20, 40, 120)),
        (_place(disc, _text("KANA", 190 * s, bold=True), round(760 * s), round(120 * s)), (20, 40, 120)),
        (_place(disc, _text("Կանա Պրինտ", 90 * s), round(770 * s), round(420 * s)), (232, 93, 4)),
        (_place(disc, _text("DTF print · Երևան", 34 * s), round(780 * s), round(620 * s)), (40, 40, 40)),
    ]
    return compose(layers, (255, 255, 255), (h, w))


def black_bg_design(w: int = 600) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """C2-style design: red disc with a near-black ring, white panel with pure-black stripes, on black.

    Returns (rgb, ring mask, stripe mask) - the ring and stripes are intentional black that must stay.
    """
    s = w / 600
    c, r = (round(300 * s), round(300 * s)), round(210 * s)
    rgb = np.zeros((w, w, 3), np.uint8)
    cv2.circle(rgb, c, r, (200, 20, 40), -1, cv2.LINE_AA)
    ring = np.zeros((w, w), np.uint8)
    cv2.circle(ring, c, r, 255, max(2, round(12 * s)), cv2.LINE_AA)
    cv2.circle(rgb, c, r, (35, 35, 35), max(2, round(12 * s)), cv2.LINE_AA)
    cv2.rectangle(rgb, (round(190 * s), round(210 * s)), (round(410 * s), round(390 * s)), (245, 245, 245), -1)
    stripes = np.zeros((w, w), np.uint8)
    for x in range(round(210 * s), round(400 * s), round(20 * s)):
        cv2.line(stripes, (x, round(220 * s)), (x + round(10 * s), round(380 * s)), 255, max(1, round(3 * s)))
    rgb[stripes > 0] = 0
    return rgb, ring, stripes


def iou(alpha: np.ndarray, gt: np.ndarray, t: int = 128) -> float:
    a, b = alpha >= t, gt >= t
    return float((a & b).sum() / max(1, (a | b).sum()))


class FakeSession:
    """Stands in for onnxruntime.InferenceSession: returns logits of a low-resolution copy of `target`.

    `coarse` controls how blurry the "model" is (pixels per side before it is scaled to 1024).
    """

    def __init__(self, target: np.ndarray, coarse: int = 512, fail: str | None = None, shape=None, size: int = 1024):
        self.target, self.coarse, self.fail, self.shape, self.size = target, coarse, fail, shape, size
        self.calls = 0

    def get_inputs(self):
        return [SimpleNamespace(name="input_image", shape=[1, 3, self.size, self.size])]

    def run(self, names, feed):
        self.calls += 1
        (x,) = feed.values()
        assert x.shape == (1, 3, self.size, self.size) and x.dtype == np.float32
        if self.fail:
            raise RuntimeError(self.fail)
        if self.shape is not None:
            return [np.zeros(self.shape, np.float32)]
        p = cv2.resize(self.target.astype(np.float32) / 255, (self.coarse, self.coarse), interpolation=cv2.INTER_AREA)
        p = cv2.resize(p, (self.size, self.size), interpolation=cv2.INTER_LINEAR)
        p = np.clip(p, 1e-4, 1 - 1e-4)
        return [np.log(p / (1 - p))[None, None].astype(np.float32)]

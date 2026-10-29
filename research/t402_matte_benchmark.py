#!/usr/bin/env python3
# RESEARCH SCRIPT (2026-10-29). Evidence for docs/research/birefnet_t402.md (T-402, #8). Not imported anywhere.
"""Held-out background-removal benchmark: synthetic artwork with exact ground-truth alpha.

None of these images was used to tune kana_engine.matte (that used tests/matte_fixtures.py: DejaVu Sans, the
lab fixtures). Different fonts (Noto Sans Armenian, DejaVu Serif), layouts, colours and backgrounds.
For each case and model it reports the raw model alpha and the final alpha after kana_engine.matte, plus the
review findings. No customer artwork is used.

Usage:
    uv run python research/t402_matte_benchmark.py --models birefnet-general-512 birefnet-general \
        --out /tmp/t402 [--save-images]
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

import cv2
import numpy as np
import pyvips

from kana_engine.core import imageops as io
from kana_engine.matte import MatteRules, _border_connected, load_matter, matte_opaque


def text(s: str, px: float, font: str) -> np.ndarray:
    return io.to_numpy(pyvips.Image.text(s, font=f"{font} 10", dpi=round(72 * px / 10)))[:, :, 0]


def place(shape: tuple[int, int], mask: np.ndarray, x: int, y: int) -> np.ndarray:
    out = np.zeros(shape, np.uint8)
    h, w = min(mask.shape[0], shape[0] - y), min(mask.shape[1], shape[1] - x)
    out[y : y + h, x : x + w] = mask[:h, :w]
    return out


def compose(layers, bg_rgb: np.ndarray, shape):
    """Layers (mask uint8, colour) painted over nothing; returns (rgb over bg_rgb, true alpha)."""
    h, w = shape
    premul = np.zeros((h, w, 3), np.float32)
    a = np.zeros((h, w), np.float32)
    for mask, colour in layers:
        m = mask.astype(np.float32) / 255.0
        premul = premul * (1 - m[..., None]) + np.asarray(colour, np.float32) * m[..., None]
        a = a * (1 - m) + m
    rgb = premul + bg_rgb.astype(np.float32) * (1 - a[..., None])
    return np.clip(rgb.round(), 0, 255).astype(np.uint8), np.clip((a * 255).round(), 0, 255).astype(np.uint8)


def plain(shape, colour) -> np.ndarray:
    return np.broadcast_to(np.asarray(colour, np.uint8), (*shape, 3)).copy()


def gauss(shape, cx, cy, sigma) -> np.ndarray:
    yy, xx = np.mgrid[0 : shape[0], 0 : shape[1]]
    return (255 * np.exp(-((xx - cx) ** 2 + (yy - cy) ** 2) / (2 * sigma**2))).astype(np.uint8)


# ---------------------------------------------------------------------------------------------- cases
# Each returns rgb, gt alpha, and named masks of what matters ("thin": small text/lines, "soft": soft alpha).


def h1_armenian_text():
    s = (900, 1800)
    lines = [
        ("Տպագրություն DTF թաղանթի վրա", 64, 60),
        ("Կանա Պրինտ · Երևան · 2026", 36, 190),
        ("Մաքուր եզրեր, ճշգրիտ գույներ, սպիտակ ներքնաշերտ", 22, 280),
        ("Փոքր տեքստ՝ 16 px — Ք Ֆ Ց Ձ Ղ Ճ", 16, 340),
        ("Кириллица: печать на ткани · Latin: small print", 18, 390),
    ]
    layers, thin = [], np.zeros(s, np.uint8)
    for t, px, y in lines:
        m = place(s, text(t, px, "Noto Sans Armenian"), 80, y)
        layers.append((m, (24, 52, 110)))
        if px <= 22:
            thin = np.maximum(thin, m)
    badge = np.zeros(s, np.uint8)
    cv2.ellipse(badge, (1500, 650), (220, 160), -15, 0, 360, 255, -1, cv2.LINE_AA)
    layers.insert(0, (badge, (190, 40, 60)))
    layers.append((place(s, text("ԿԱՆԱ", 90, "Noto Sans Armenian Bold"), 1330, 600), (250, 250, 250)))
    rgb, gt = compose(layers, plain(s, (244, 239, 225)), s)  # cream paper background
    return rgb, gt, {"thin": thin}


def h2_small_logo():
    s = (360, 360)
    ring = np.zeros(s, np.uint8)
    cv2.circle(ring, (180, 150), 110, 255, 3, cv2.LINE_AA)
    lines = np.zeros(s, np.uint8)
    for k in range(6):
        a = np.pi * k / 6
        p0 = (int(180 + 40 * np.cos(a)), int(150 + 40 * np.sin(a)))
        p1 = (int(180 + 100 * np.cos(a)), int(150 + 100 * np.sin(a)))
        cv2.line(lines, p0, p1, 255, 2, cv2.LINE_AA)
    word = place(s, text("ԿԱՆԱ print", 30, "DejaVu Serif"), 85, 290)
    rgb, gt = compose([(ring, (0, 120, 90)), (lines, (0, 120, 90)), (word, (30, 30, 30))], plain(s, (255,) * 3), s)
    return rgb, gt, {"thin": np.maximum(np.maximum(ring, lines), word)}


def h3_busy_background():
    s = (900, 1400)
    rng = np.random.default_rng(11)
    noise = cv2.GaussianBlur(rng.normal(0, 1, s).astype(np.float32), (0, 0), 25)
    noise = (noise - noise.min()) / (noise.max() - noise.min())
    yy, xx = np.mgrid[0 : s[0], 0 : s[1]] / np.array(s).reshape(2, 1, 1)
    bg = np.dstack([60 + 150 * noise, 90 + 100 * yy, 160 - 80 * xx + 40 * noise]) + rng.normal(0, 6, (*s, 3))
    star = np.zeros(s, np.uint8)
    pts = [
        (700 + (260 if k % 2 == 0 else 110) * np.cos(np.pi / 2 + k * np.pi / 5),
         380 - (260 if k % 2 == 0 else 110) * np.sin(np.pi / 2 + k * np.pi / 5))
        for k in range(10)
    ]
    cv2.fillPoly(star, [np.array(pts, np.int32)], 255, cv2.LINE_AA)
    word = place(s, text("Երևան DTF", 70, "Noto Sans Armenian Bold"), 470, 700)
    small = place(s, text("small print 20px Փոքր", 20, "DejaVu Serif"), 560, 800)
    layers = [(star, (250, 210, 40)), (word, (255, 255, 255)), (small, (255, 255, 255))]
    rgb, gt = compose(layers, np.clip(bg, 0, 255), s)
    return rgb, gt, {"thin": small}


def h4_near_black_emblem():
    s = (900, 900)
    disc = np.zeros(s, np.uint8)
    cv2.circle(disc, (450, 450), 330, 255, -1, cv2.LINE_AA)
    outline = np.zeros(s, np.uint8)
    cv2.circle(outline, (450, 450), 330, 255, 10, cv2.LINE_AA)
    inner = np.zeros(s, np.uint8)
    cv2.rectangle(inner, (300, 330), (600, 560), 255, 6, cv2.LINE_AA)
    word = place(s, text("ԿԱՆԱ", 80, "Noto Sans Armenian Bold"), 330, 380)
    layers = [(disc, (30, 30, 30)), (outline, (55, 55, 55)), (inner, (0, 0, 0)), (word, (235, 235, 235))]
    rgb, gt = compose(layers, plain(s, (0, 0, 0)), s)
    return rgb, gt, {"thin": inner, "black_detail": inner}


def h5_black_on_dark_grey():
    s = (700, 1300)
    word = place(s, text("BLACK on grey · Սև", 110, "DejaVu Serif"), 80, 200)
    rule = np.zeros(s, np.uint8)
    cv2.line(rule, (80, 520), (1200, 520), 255, 4, cv2.LINE_AA)
    rgb, gt = compose([(word, (5, 5, 5)), (rule, (5, 5, 5))], plain(s, (58, 58, 58)), s)
    return rgb, gt, {"thin": rule, "black_detail": np.maximum(word, rule)}


def h6_neon_glow_on_black():
    s = (800, 1400)
    word = place(s, text("NEON Լույս", 150, "DejaVu Serif"), 200, 250)
    glow = cv2.GaussianBlur(cv2.dilate(word, np.ones((9, 9), np.uint8)), (0, 0), 22)
    glow = (glow.astype(np.float32) * (230 / max(1, glow.max()))).astype(np.uint8)
    rgb, gt = compose([(glow, (255, 60, 200)), (word, (255, 240, 255))], plain(s, (0, 0, 0)), s)
    soft = (gt > 10) & (gt < 245)
    return rgb, gt, {"soft": soft.astype(np.uint8) * 255}


def h7_drop_shadow_on_white():
    s = (800, 1200)
    shape = np.zeros(s, np.uint8)
    cv2.rectangle(shape, (300, 200), (900, 520), 255, -1, cv2.LINE_AA)
    shadow = cv2.GaussianBlur(np.roll(shape, (25, 25), (0, 1)), (0, 0), 14)
    shadow = (shadow.astype(np.float32) * 0.55).astype(np.uint8)
    word = place(s, text("Ստվեր", 120, "Noto Sans Armenian Bold"), 430, 280)
    rgb, gt = compose([(shadow, (0, 0, 0)), (shape, (20, 110, 200)), (word, (255, 255, 255))], plain(s, (255,) * 3), s)
    soft = (gt > 10) & (gt < 245)
    return rgb, gt, {"soft": soft.astype(np.uint8) * 255}


def h8_intentional_white_on_white():
    s = (700, 1100)
    badge = np.zeros(s, np.uint8)
    cv2.rectangle(badge, (150, 150), (950, 550), 255, -1, cv2.LINE_AA)
    word = place(s, text("Սպիտակ WHITE", 64, "DejaVu Serif"), 210, 300)
    assert not (word[badge < 255] > 0).any(), "white text must sit inside the badge"
    rgb, gt = compose([(badge, (200, 30, 40)), (word, (255, 255, 255))], plain(s, (255,) * 3), s)
    return rgb, gt, {"white_detail": word}


CASES = {
    "h1_armenian_text_cream": h1_armenian_text,
    "h2_small_thin_logo": h2_small_logo,
    "h3_busy_background": h3_busy_background,
    "h4_near_black_emblem": h4_near_black_emblem,
    "h5_black_on_dark_grey": h5_black_on_dark_grey,
    "h6_neon_glow_black": h6_neon_glow_on_black,
    "h7_drop_shadow_white": h7_drop_shadow_on_white,
    "h8_white_text_on_badge": h8_intentional_white_on_white,
}


# ---------------------------------------------------------------------------------------------- metrics


def iou(a: np.ndarray, b: np.ndarray, t: int = 128) -> float:
    x, y = a >= t, b >= t
    return float((x & y).sum() / max(1, (x | y).sum()))


def metrics(a: np.ndarray, gt: np.ndarray, masks: dict) -> dict:
    far_bg = cv2.distanceTransform((gt == 0).astype(np.uint8), cv2.DIST_L2, 3) > 2.5
    far_bg &= _border_connected(gt < 128)  # open background only (enclosed counters are a separate question)
    far_fg = (cv2.distanceTransform((gt > 0).astype(np.uint8), cv2.DIST_L2, 3) > 2.5) & (gt == 255)
    m = {
        "iou": iou(a, gt),
        "mae": float(np.abs(a.astype(int) - gt).mean()),
        "halo": float((a[far_bg] >= 13).mean()),  # open background > 2.5 px from art with >= 5 % alpha
        "holes": float((a[far_fg] < 242).mean()),  # solid art > 2.5 px inside with < 95 % alpha
    }
    if "thin" in masks:
        k = cv2.dilate(masks["thin"], np.ones((7, 7), np.uint8)) > 0
        m["thin_iou"] = iou(a[k], gt[k])
    if "soft" in masks:
        k = masks["soft"] > 0
        m["soft_mae"] = float(np.abs(a[k].astype(int) - gt[k]).mean())
    for name in ("black_detail", "white_detail"):
        if name in masks:
            k = masks[name] >= 200
            m[f"{name}_kept"] = float((a[k] >= 128).mean())
    return m


class Fixed:
    """A Matter that returns a precomputed alpha (to apply the rules to the raw answer without re-running)."""

    def __init__(self, inner, alpha):
        self.info, self.alpha, self.inner = inner.info, alpha, inner

    def version(self) -> str:
        return self.inner.version()

    def matte(self, rgb, *, threads):
        return self.alpha.copy()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=["birefnet-general-512"])
    ap.add_argument("--models-dir", default="models")
    ap.add_argument("--out", required=True)
    ap.add_argument("--threads", type=int, default=4)
    ap.add_argument("--save-images", action="store_true")
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    report = {}
    for mid in a.models:
        matter = load_matter(mid, Path(a.models_dir))
        for name, make in CASES.items():
            rgb, gt, masks = make()
            t = time.perf_counter()
            raw = matter.matte(rgb, threads=a.threads)
            dt = time.perf_counter() - t
            res = matte_opaque(rgb, Fixed(matter, raw), threads=a.threads)
            opt = matte_opaque(rgb, Fixed(matter, raw), threads=a.threads, rules=MatteRules(restore_dropped=True))
            report[f"{mid}/{name}"] = {
                "seconds": round(dt, 2),
                "raw": metrics(raw, gt, masks),
                "final": metrics(res.alpha, gt, masks),
                "final_restore_dropped": metrics(opt.alpha, gt, masks),  # off by default; for comparison only
                "background": res.background,
                "findings": [f["code"] for f in res.findings],
            }
            if a.save_images:
                vis = np.hstack([rgb, np.dstack([gt] * 3), np.dstack([raw] * 3), np.dstack([res.alpha] * 3)])
                io.from_numpy(vis).pngsave(str(out / f"{name}__{mid}.png"))
            print(name, mid, json.dumps(report[f"{mid}/{name}"]), flush=True)
    (out / "t402_matte_benchmark.json").write_text(json.dumps(report, indent=1))


if __name__ == "__main__":
    main()

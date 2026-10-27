"""Synthetic, shareable test fixtures (docs/BENCHMARK_PLAN.md §1), one per input class.

They contain no customer data, so they can live in tests and be sent anywhere. Generation is deterministic.
Each low-quality input is made by degrading a clean 'ground truth' version, which is kept for later metrics.
"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np
import pyvips
import yaml

from kana_engine.core import imageops as io

FONT = "DejaVu Sans"  # covers Armenian, Cyrillic and Latin


def _text_mask(text: str, size_pt: int, bold: bool = False) -> np.ndarray:
    font = f"{FONT}{' Bold' if bold else ''} {size_pt}"
    return io.to_numpy(pyvips.Image.text(text, font=font, dpi=72))[:, :, 0]


def _paste_text(rgba: np.ndarray, mask: np.ndarray, x: int, y: int, colour: tuple[int, int, int]) -> None:
    h, w = mask.shape
    h, w = min(h, rgba.shape[0] - y), min(w, rgba.shape[1] - x)
    m = mask[:h, :w].astype(np.float32)[:, :, None] / 255.0
    region = rgba[y : y + h, x : x + w].astype(np.float32)
    region[:, :, :3] = region[:, :, :3] * (1 - m) + np.asarray(colour, np.float32) * m
    region[:, :, 3:] = np.maximum(region[:, :, 3:], m * 255)
    rgba[y : y + h, x : x + w] = region.round().astype(np.uint8)


def _downscale(rgba: np.ndarray, factor: int) -> pyvips.Image:
    img = io.from_numpy(rgba)
    return io.resize_exact(img, rgba.shape[1] // factor, rgba.shape[0] // factor)


def _logo(out: Path, gt: Path) -> None:
    a = np.zeros((800, 1600, 4), np.uint8)
    a[:] = (255, 255, 255, 255)
    cv2.circle(a, (400, 400), 300, (232, 93, 4, 255), -1, cv2.LINE_AA)
    cv2.circle(a, (400, 400), 180, (255, 255, 255, 255), -1, cv2.LINE_AA)
    cv2.rectangle(a, (330, 330), (470, 470), (20, 40, 120, 255), -1, cv2.LINE_AA)
    _paste_text(a, _text_mask("KANA", 150, bold=True), 760, 170, (20, 40, 120))
    _paste_text(a, _text_mask("Կանա Պրինտ", 72), 770, 470, (232, 93, 4))
    io.save_png(io.from_numpy(a[:, :, :3]), gt, 300)
    _downscale(a, 4)[0:3].jpegsave(str(out), Q=35, keep="none")  # heavy JPEG artefacts, no alpha


def _black_bg(out: Path, gt: Path) -> None:
    a = np.zeros((1200, 1200, 3), np.uint8)
    cv2.circle(a, (600, 600), 420, (200, 20, 40), -1, cv2.LINE_AA)
    cv2.circle(a, (600, 600), 420, (35, 35, 35), 24, cv2.LINE_AA)  # intentional near-black ring
    cv2.rectangle(a, (380, 420), (820, 780), (245, 245, 245), -1, cv2.LINE_AA)
    for x in range(420, 800, 40):  # intentional black stripes
        cv2.line(a, (x, 440), (x + 20, 760), (0, 0, 0), 6, cv2.LINE_AA)
    rgba = np.dstack([a, np.full(a.shape[:2], 255, np.uint8)])
    io.save_png(io.from_numpy(a), gt, 300)
    io.save_png(_downscale(rgba, 2)[0:3], out, 72)


def _text_chart(out: Path, gt: Path) -> None:
    a = np.zeros((1600, 3200, 4), np.uint8)
    a[:, :, :3] = 255  # hidden colour white; alpha 0
    lines = [
        ("Երևան — Հայաստան 2026", 120, True),
        ("Москва — Типография «Кана»", 96, False),
        ("KANA Print AI — The Quick Brown Fox", 88, False),
        ("Փոքր տեքստ · мелкий текст · small text 8pt", 48, False),
        ("ԱԲԳԴԵԶԷԸԹԺԻԼԽԾԿՀՁՂՃՄՅՆՇՈՉՊՋՌՍՎՏՐՑՒՓՔՕՖ", 56, False),
    ]
    y = 60
    for text, size, bold in lines:
        m = _text_mask(text, size, bold)
        _paste_text(a, m, 80, y, (10, 10, 10))
        y += m.shape[0] + 70
    a[:, :, :3] = np.where(a[:, :, 3:] > 0, a[:, :, :3], 0)
    io.save_png(io.from_numpy(a), gt, 300)
    io.save_png(_downscale(a, 4), out, 72)


def _line_grid(out: Path, gt: Path) -> None:
    n = 512
    a = np.zeros((n, n, 4), np.uint8)
    for i in range(16, n, 32):
        a[i, 16 : n - 16] = (0, 0, 0, 255)
        a[16 : n - 16, i] = (0, 0, 0, 255)
    cv2.line(a, (20, n - 20), (n - 20, 20), (200, 0, 120, 255), 1, cv2.LINE_AA)
    cv2.line(a, (20, 20), (n - 20, n - 120), (0, 120, 200, 255), 2, cv2.LINE_AA)
    x = np.linspace(0, 1, n - 64, dtype=np.float32)
    bar = np.stack([30 + 220 * x, 60 + 160 * x, 230 - 200 * x, np.full_like(x, 255)], axis=1)
    a[n - 60 : n - 30, 32 : n - 32] = bar.round().astype(np.uint8)[None, :, :]
    io.save_png(io.from_numpy(a), gt, 300)
    io.save_png(io.from_numpy(a), out, 72)  # already "low-res": the challenge is 1 px lines


def _glow(out: Path, gt: Path) -> None:
    n = 1400
    yy, xx = np.mgrid[0:n, 0:n].astype(np.float32)
    r2 = (xx - n / 2) ** 2 + (yy - n / 2) ** 2
    alpha = 255 * np.exp(-r2 / (2 * (n / 6) ** 2))
    a = np.zeros((n, n, 4), np.uint8)
    a[:, :, 0], a[:, :, 1], a[:, :, 2] = 40, 220, 255
    a[:, :, 3] = alpha.round().astype(np.uint8)
    pts = []
    for k in range(10):
        ang = np.pi / 2 + k * np.pi / 5
        rad = 300 if k % 2 == 0 else 120
        pts.append((n / 2 + rad * np.cos(ang), n / 2 - rad * np.sin(ang)))
    star = np.zeros((n, n), np.uint8)
    cv2.fillPoly(star, [np.array(pts, np.int32)], 255, cv2.LINE_AA)
    m = star.astype(np.float32)[:, :, None] / 255
    a[:, :, :3] = (a[:, :, :3] * (1 - m) + 255 * m).round().astype(np.uint8)
    a[:, :, 3] = np.maximum(a[:, :, 3], star)
    io.save_png(io.from_numpy(a), gt, 300)
    io.save_png(_downscale(a, 2), out, 72)


FIXTURES = [
    # id, class, filename, maker, print_width_mm, notes
    ("fx-c1-logo-jpeg", "C1", "c1_logo.jpg", _logo, 120, "Must not change: 'KANA', 'Կանա Պրինտ', circle geometry"),
    ("fx-c2-black-bg", "C2", "c2_black_bg.png", _black_bg, 200, "Near-black ring and black stripes are intentional"),
    (
        "fx-c3-text-chart",
        "C3",
        "c3_text_chart.png",
        _text_chart,
        250,
        "Armenian/Cyrillic/Latin text must stay identical",
    ),
    (
        "fx-c4-line-grid",
        "C4",
        "c4_line_grid.png",
        _line_grid,
        150,
        "1 px lines must stay continuous; gradient without banding",
    ),
    ("fx-c5-glow", "C5", "c5_glow.png", _glow, 200, "Soft glow alpha: halo/fog risk on dark garments"),
]


def make_fixtures(out_dir: Path) -> Path:
    out_dir = Path(out_dir)
    (out_dir / "ground_truth").mkdir(parents=True, exist_ok=True)
    items = []
    for fid, cls, fname, maker, width_mm, notes in FIXTURES:
        maker(out_dir / fname, out_dir / "ground_truth" / (Path(fname).stem + "_gt.png"))
        items.append(
            {
                "id": fid,
                "path": fname,
                "class": cls,
                "print_width_mm": width_mm,
                "garments": ["black", "white"],
                "consent": "synthetic",
                "notes": notes,
            }
        )
    manifest = out_dir / "manifest.yaml"
    manifest.write_text(
        yaml.safe_dump(
            {"schema_version": 1, "defaults": {"dpi": 300}, "items": items}, allow_unicode=True, sort_keys=False
        ),
        encoding="utf-8",
    )
    return manifest

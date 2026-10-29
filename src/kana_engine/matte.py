"""The shared matte step (T-402, #8): give an opaque source an alpha with any Matter adapter, apply only
general, measured rules, and flag uncertain results for manual review. Model-independent, so isnet-anime
(T-403) and `tiff make --matte` (T-407) reuse it.

Principle: never silently remove or invent customer artwork. A rule may change the model's alpha only where
the pixel colours prove it (anti-halo, dark guard). Where the model and the colours disagree and neither can
be proven right, the model's answer is kept and the result is flagged REVIEW.

EXPERIMENTAL: every result carries MATTE_APPROVAL_REQUIRED, so QA can never mark AI background removal PASS.
A person approves it (on black and white backgrounds) before DTF production. The specific MATTE_* flags say
what to look at first; their absence does not mean the result is correct.

Rules (each switchable in MatteRules):
1. Anti-halo (plain backgrounds only: the border background is one colour, within BG_UNIFORM_TOL).
   Next to the background, alpha cannot exceed the colour mix: how far the pixel is from the background
   colour compared with the nearest ink. For anti-aliased flat art this is the true coverage, so the faint
   outline a model leaves around letters goes, and gaps between small letters open up where the model saw
   one blob. It only lowers alpha, and never on near-black pixels (C2 rule). Pixels of exactly the background
   colour (within BG_NOISE) go to 0; graded tints keep proportional alpha. Measured on correctly kept glows
   and soft shadows on white: at most 5/255 per pixel and 1.7 % of the alpha mass are removed (only pixels
   within BG_NOISE of the background colour); on black backgrounds nothing.
2. Dark guard (every image): near-black pixels the model dropped that are enclosed by kept pixels (they do
   not reach the image border) are put back. Black that reaches the border may be background. On a plain
   background, pixels of the background colour are never put back (on a dark-grey background they are
   letter counters, not artwork; found by the held-out benchmark).
3. Dropped artwork is *reported*, not restored: non-background-coloured pixels that end up transparent away
   from the edges (a missing part, a shadow, a glow) raise MATTE_DROPPED_ARTWORK. Restoring connected pieces
   the model mostly dropped (MatteRules.restore_dropped) fixed one benchmark design but turned glows into
   opaque fog (measured), so it is off by default.

Enclosed background-coloured areas (letter counters, the white of an eye) are always left to the model.
Expects clean pixels: run it on the image that will be printed (after super-resolution).
RGB is never changed here. Colour decontamination and alpha policy for glows are M6.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from pathlib import Path

import cv2
import numpy as np

from kana_engine.adapters.protocols import Matter
from kana_engine.adapters.registry import require_adapter
from kana_engine.core.errors import ErrorCode, KanaError

# A pixel is "near-black" when its max channel is at or below this value.
DARK_MAX = 60
# The border background must be this uniform (95th percentile of the max channel difference from its median).
BG_UNIFORM_TOL = 12
# Colour distance from the background (max channel difference): at or below NOISE it is background; at or
# above CLEAR it is clearly not background.
BG_NOISE = 4
BG_CLEAR = 20
EDGE_PX = 3  # band next to the background where the colour-mix cap applies
NOISE_MEDIAN = 5  # median window used to find the background region despite isolated noisy pixels
# Rule 3: a connected non-background piece counts as "dropped" when the model kept less than this share of
# its ink (pixels weighted by distance from the background colour), and it is not a speck.
DROPPED_KEPT_MAX = 0.5
DROPPED_MIN_PX = 64
DROPPED_MIN_SHARE = 2e-6

# Review thresholds (ESTIMATES, set before the held-out benchmark; tune only with documented evidence).
REVIEW_DROPPED_SHARE = 0.002  # dropped artwork > 0.2 % of the image
REVIEW_REMOVED_SHARE = 0.02  # anti-halo removed > 2 % of what the model kept at >= 50 %
REVIEW_SOFT_SHARE = 0.05  # wide semi-transparent area (5-95 %, > 2 px from opaque and clear) > 5 % of kept area
SOFT_EDGE_PX = 2  # anti-aliased edges are this thin; softer regions are glows, shadows or haze
REVIEW_DARK_SHARE = 0.005  # dark guard restored > 0.5 % of the image


@dataclass(frozen=True)
class MatteRules:
    anti_halo: bool = True
    dark_guard: bool = True
    restore_dropped: bool = False  # rule 3 restores instead of only reporting (off: it damages glows)


@dataclass
class MatteResult:
    alpha: np.ndarray  # HxW uint8, 255 = keep
    background: str | None  # "#rrggbb" when the background was one plain colour
    removed: int = 0  # pixels the model kept (>= 50 %) that anti-halo lowered below 50 %
    dark_restored: int = 0  # enclosed near-black pixels put back
    dropped: int = 0  # non-background-coloured pixels made transparent, beyond the edge band (flag only)
    restored: int = 0  # pixels restored by rule 3 (only with MatteRules.restore_dropped)
    soft: int = 0  # final pixels with 5-95 % alpha in wide soft regions (not just anti-aliased edges)
    alpha_removed: float = 0.0  # share of the model's alpha mass the rules removed
    alpha_added: float = 0.0  # share of the model's alpha mass the rules added (dark guard, restore option)
    rules_s: float = 0.0  # time spent on the rules and checks (not the model)
    findings: list[dict] = field(default_factory=list)  # {"severity", "code", "message"}, as in kana_engine.qa

    def review(self) -> dict:
        """Everything a reviewer needs except the pixels (written as matte_review.json by P2)."""
        return {
            "status": "manual approval required (experimental AI background removal)",
            "background": self.background,
            "pixels": {
                "removed_kept": self.removed,
                "dark_restored": self.dark_restored,
                "dropped_non_background": self.dropped,
                "restored": self.restored,
                "wide_soft": self.soft,
            },
            "alpha_mass_change": {"removed": round(self.alpha_removed, 5), "added": round(self.alpha_added, 5)},
            "rules_s": round(self.rules_s, 3),
            "findings": self.findings,
        }

    def notes(self) -> list[str]:
        out = []
        if self.background:
            out.append(f"plain background {self.background}")
        else:
            out.append("background is not one plain colour: model alpha only (plus dark guard)")
        if self.removed:
            out.append(f"anti-halo removed {self.removed} background-coloured pixels the model had kept")
        if self.dark_restored:
            out.append(f"dark guard kept {self.dark_restored} enclosed near-black pixels the model had dropped")
        if self.restored:
            out.append(f"restored {self.restored} pixels of artwork the model had dropped")
        if self.dropped:
            out.append(
                f"{self.dropped} non-background-coloured pixels were made transparent (left as the model decided)"
            )
        if self.alpha_removed or self.alpha_added:
            out.append(f"rules changed the model's alpha mass by -{self.alpha_removed:.2%} / +{self.alpha_added:.2%}")
        return out


def load_matter(adapter_id: str, models_dir: Path, allow_non_commercial: bool = False) -> Matter:
    """The Matter adapter for a registered matte id (licence, role, runtime and weights checked)."""
    require_adapter(adapter_id, allow_non_commercial, role="matte")
    if adapter_id.startswith("birefnet"):
        from kana_engine.adapters.birefnet import BiRefNet

        return BiRefNet.load(adapter_id, models_dir, allow_non_commercial)
    raise KanaError(ErrorCode.INTERNAL, f"no loader for matte adapter {adapter_id}", "matte")


def _warn(code: str, message: str) -> dict:
    return {"severity": "warning", "code": code, "message": message}


def _border(x: np.ndarray) -> np.ndarray:
    return np.concatenate([x[0], x[-1], x[1:-1, 0], x[1:-1, -1]])


def colour_distance(rgb: np.ndarray, colour: np.ndarray) -> np.ndarray:
    """HxW uint8: max channel difference from `colour`."""
    d = cv2.absdiff(rgb[..., 0], np.full(rgb.shape[:2], colour[0], np.uint8))
    for c in (1, 2):
        np.maximum(d, cv2.absdiff(rgb[..., c], np.full(rgb.shape[:2], colour[c], np.uint8)), out=d)
    return d


def background_colour(rgb: np.ndarray, alpha: np.ndarray, tol: int = BG_UNIFORM_TOL) -> np.ndarray | None:
    """The plain background colour (uint8 RGB), or None when the border background is not one colour.

    Uses the border pixels the model calls background (alpha < 128).
    """
    b = _border(rgb)[_border(alpha) < 128]
    if len(b) < 16:
        return None
    med = np.median(b, axis=0)
    spread = np.percentile(np.abs(b.astype(np.int16) - med).max(axis=1), 95)
    return med.round().astype(np.uint8) if spread <= tol else None


def _border_connected(mask: np.ndarray) -> np.ndarray:
    """Pixels of `mask` connected (8-way) to the image border."""
    n, labels = cv2.connectedComponents(mask.astype(np.uint8), connectivity=8)
    touch = np.zeros(n, bool)
    touch[np.unique(_border(labels))] = True
    touch[0] = False
    return touch[labels]


def _colour_mix(d: np.ndarray, k: np.ndarray) -> np.ndarray:
    """uint8 0..255: this pixel's distance from the background relative to the nearest ink's distance."""
    d_ink = cv2.dilate(d, k)
    mix = (d.astype(np.float32) - BG_NOISE) / (np.maximum(d_ink, BG_CLEAR).astype(np.float32) - BG_NOISE)
    np.clip(mix, 0.0, 1.0, out=mix)
    out = np.rint(mix * 255).astype(np.uint8)
    return out


def anti_halo(alpha: np.ndarray, rgb: np.ndarray, d: np.ndarray) -> None:
    """Rule 1, in place."""
    k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (2 * EDGE_PX + 1, 2 * EDGE_PX + 1))
    outside = _border_connected(cv2.medianBlur(d, NOISE_MEDIAN) < BG_CLEAR)
    near_bg = cv2.dilate(outside.astype(np.uint8), k).astype(bool)
    del outside
    near_bg &= rgb.max(axis=2) > DARK_MAX
    np.minimum(alpha, _colour_mix(d, k), out=alpha, where=near_bg)


def dropped_artwork(alpha: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Rule 3: mask of connected non-background pieces the model mostly dropped."""
    n, labels = cv2.connectedComponents((d >= BG_CLEAR).astype(np.uint8), connectivity=8)
    flat = labels.reshape(-1).view(np.int32)
    ink = d.reshape(-1).astype(np.float32)
    size = np.bincount(flat, minlength=n)
    ink_total = np.bincount(flat, weights=ink, minlength=n)
    ink_kept = np.bincount(flat, weights=ink * (alpha >= 128).reshape(-1), minlength=n)
    del flat, ink
    min_px = max(DROPPED_MIN_PX, int(DROPPED_MIN_SHARE * alpha.size))
    hit = (ink_kept < DROPPED_KEPT_MAX * ink_total) & (size >= min_px)
    hit[0] = False
    return hit[labels]


def wide_soft(alpha: np.ndarray) -> np.ndarray:
    """Semi-transparent pixels (5-95 %) more than SOFT_EDGE_PX from both opaque and clear pixels."""
    k = np.ones((2 * SOFT_EDGE_PX + 1, 2 * SOFT_EDGE_PX + 1), np.uint8)
    near_opaque = cv2.dilate((alpha > 242).astype(np.uint8), k).astype(bool)
    near_clear = cv2.dilate((alpha < 13).astype(np.uint8), k).astype(bool)
    return (alpha >= 13) & (alpha <= 242) & ~near_opaque & ~near_clear


def dark_guard(alpha: np.ndarray, rgb: np.ndarray, dark_max: int = DARK_MAX, exclude: np.ndarray | None = None) -> int:
    """Rule 2, in place: put back dropped near-black regions (alpha < 50 %) that do not reach the image border.

    `exclude`: pixels never restored (the background colour, on a plain background). Returns pixels restored.
    """
    candidates = (rgb.max(axis=2) <= dark_max) & (alpha < 128)
    if not candidates.any():
        return 0
    restore = candidates & ~_border_connected(candidates)  # connectivity includes dark background pixels
    if exclude is not None:
        restore &= ~exclude
    alpha[restore] = 255
    return int(restore.sum())


DEFAULT_RULES = MatteRules()


def removed_artwork(alpha: np.ndarray, d: np.ndarray) -> np.ndarray:
    """Pixels that differ from the plain background colour but end up transparent (< 5 %), beyond the edge band.

    Anti-aliased edges (within SOFT_EDGE_PX of kept pixels) do not count; dropped shadows, glows and whole
    dropped parts of the design do.
    """
    k = np.ones((2 * SOFT_EDGE_PX + 1, 2 * SOFT_EDGE_PX + 1), np.uint8)
    near_kept = cv2.dilate((alpha >= 128).astype(np.uint8), k).astype(bool)
    return (d >= BG_CLEAR) & (alpha < 13) & ~near_kept  # < 5 %: a soft shadow kept at 30 % is not "removed"


def matte_opaque(rgb: np.ndarray, matter: Matter, *, threads: int, rules: MatteRules = DEFAULT_RULES) -> MatteResult:
    """Alpha for an opaque HxWx3 uint8 source: the model's answer, the rules above, and review findings."""
    alpha = matter.matte(rgb, threads=threads)
    t0 = time.perf_counter()
    model_alpha = alpha.copy()
    model_kept = alpha >= 128
    bg = background_colour(rgb, alpha)
    res = MatteResult(alpha, None if bg is None else "#{:02x}{:02x}{:02x}".format(*bg.tolist()))
    res.findings.append(
        _warn(
            "MATTE_APPROVAL_REQUIRED",
            "experimental AI background removal: approve on black and white backgrounds before DTF production",
        )
    )
    n_px = alpha.size
    d: np.ndarray | None = None
    if bg is None:
        res.findings.append(
            _warn("MATTE_BUSY_BACKGROUND", "background is not one plain colour: the alpha is the model's answer only")
        )
    else:
        d = colour_distance(rgb, bg)
        if rules.restore_dropped:
            dropped = dropped_artwork(alpha, d)
            res.restored = int((dropped & (alpha < 128)).sum())
            alpha[dropped] = 255
            del dropped
        if rules.anti_halo:
            anti_halo(alpha, rgb, d)
            res.removed = int((model_kept & (alpha < 128)).sum())
        kept = max(1, int(model_kept.sum()))
        if res.removed > REVIEW_REMOVED_SHARE * kept:
            res.findings.append(
                _warn(
                    "MATTE_REMOVED_KEPT_AREA",
                    f"background-coloured areas the model kept were removed ({res.removed / kept:.1%} of the kept "
                    "area); check for intentional white/background-coloured artwork",
                )
            )
    if rules.dark_guard:
        # On a plain background, enclosed background-coloured holes (letter counters) are the model's call (1c),
        # even when the background itself is near-black: only near-black *artwork* is put back.
        res.dark_restored = dark_guard(alpha, rgb, exclude=None if d is None else d < BG_CLEAR)
        if res.dark_restored > REVIEW_DARK_SHARE * n_px:
            res.findings.append(
                _warn(
                    "MATTE_DARK_RESTORED",
                    f"{res.dark_restored / n_px:.1%} of the image was enclosed near-black the model dropped and was "
                    "kept; check whether it is design or background",
                )
            )
    if d is not None:
        res.dropped = int(removed_artwork(alpha, d).sum())
        if res.dropped > REVIEW_DROPPED_SHARE * n_px:
            res.findings.append(
                _warn(
                    "MATTE_DROPPED_ARTWORK",
                    f"{res.dropped / n_px:.1%} of the image differs from the background colour but was made "
                    "transparent (missing part, shadow or glow?); check that nothing of the design is lost",
                )
            )
    res.soft = int(wide_soft(alpha).sum())
    if res.soft > REVIEW_SOFT_SHARE * max(1, int((alpha >= 128).sum())):
        res.findings.append(
            _warn(
                "MATTE_SOFT_AREA",
                "large semi-transparent area (glow, shadow or soft edge): check on black and white garments",
            )
        )
    diff = alpha.astype(np.int32) - model_alpha
    mass = max(1, int(model_alpha.sum(dtype=np.int64)))
    res.alpha_removed = float(-diff[diff < 0].sum(dtype=np.int64)) / mass
    res.alpha_added = float(diff[diff > 0].sum(dtype=np.int64)) / mass
    del diff, model_alpha
    res.rules_s = time.perf_counter() - t0
    return res

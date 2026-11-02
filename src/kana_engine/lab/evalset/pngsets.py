"""Synthetic bad-PNG sets for the J1 repair stage (T-413, issue #39).

Each item starts from a T-408 design with exact layers: premultiplied artwork colour, alpha and the original
background image. The clean, correctly cut RGBA is the ground truth. Defects typical of PNGs made with chat
assistants or quick cut-out tools are then added, each with its own exact mask:

- `halo`      background left around the cut edge (alpha fading outward, background colour);
- `fragments` detached blobs of background left anywhere, some close to the artwork;
- `fringe`    edge pixels of the artwork tinted with the background colour;
- `partial`   artwork that should be opaque stored semi-transparent (one opacity level per item);
- `checker`   no transparency at all: a grey-white checkerboard drawn into the pixels.

Items without defects (`clean`) and designs with intentional soft content (glow, shadow, feathered edges) are
negative controls: the repair must leave them as they are.

The sets follow the T-408 rules: deterministic generation, committed pixel-hash locks, a tuning set and a frozen
held-out set (refused for tuning, every evaluation open logged). Files are written to `dataset/eval/<set_id>/`,
which is git-ignored.
"""

from __future__ import annotations

import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

import cv2
import numpy as np
import pyvips

from kana_engine.lab.evalset import designs as D
from kana_engine.lab.evalset import render
from kana_engine.lab.evalset.sets import (
    ACCESS_LOG,
    DEFAULT_ROOT,
    LOCK_DIR,
    LOCK_SCHEMA,
    Purpose,
    Role,
    _canon,
    _png,
    _read,
    _seed,
    _sha,
    environment,
)

GENERATOR_VERSION = "1"

# defect bits in defects.png
HALO, FRAGMENT, FRINGE, PARTIAL, CHECKER = 1, 2, 4, 8, 16
DEFECT_BITS = {"halo": HALO, "fragments": FRAGMENT, "fringe": FRINGE, "partial": PARTIAL, "checker": CHECKER}

# (design recipe, defects): the same plan for both sets, with different seeds and words
PLAN: tuple[tuple[str, tuple[str, ...]], ...] = (
    ("flat_logo", ("halo", "fragments")),
    ("flat_logo", ("partial",)),
    ("flat_logo", ("checker",)),
    ("flat_logo", ()),
    ("flat_logo", ("halo", "fragments", "fringe", "partial")),
    ("fine_text", ("halo", "fragments", "fringe")),
    ("fine_text", ("partial",)),
    ("fine_text", ("checker",)),
    ("enclosed_holes", ("halo", "fragments")),
    ("enclosed_holes", ("partial", "fringe")),
    ("soft_edges", ()),
    ("soft_edges", ("fragments",)),
    ("photo_complex", ("halo", "fragments", "fringe")),
    ("photo_complex", ("checker",)),
    ("black_on_black", ("halo", "fragments")),
    ("white_on_white", ("partial",)),
)


@dataclass(frozen=True)
class PngSetSpec:
    set_id: str
    role: Role
    prefix: str
    vocab: D.Vocab


SETS: dict[str, PngSetSpec] = {
    s.set_id: s
    for s in (
        PngSetSpec(
            "png_tuning_v1",
            "tuning",
            "pt1",
            D.Vocab(
                armenian=("Երևան", "Արարատ", "Սևան", "Գյումրի", "Աշտարակ", "Մասիս"),
                latin=("KANA", "Print", "Studio", "Ninja", "Pixel", "jig"),
            ),
        ),
        PngSetSpec(
            "png_holdout_v1",
            "holdout",
            "ph1",
            D.Vocab(
                armenian=("Դիլիջան", "Վանաձոր", "Ջերմուկ", "Կապան", "Իջևան", "Գավառ"),
                latin=("Fijian", "Jiffy", "Orbit", "Zenith", "Lumin", "Vivid"),
            ),
        ),
    )
}


def item_plan(spec: PngSetSpec) -> list[tuple[str, str, tuple[str, ...], int]]:
    """(item_id, recipe, defects, seed) for every item, in a fixed order."""
    out = []
    for i, (recipe, defects) in enumerate(PLAN, 1):
        tag = "+".join(defects) if defects else "clean"
        out.append(
            (f"{spec.prefix}-{i:02d}-{recipe}-{tag}", recipe, defects, _seed(spec.set_id, f"{i}/{recipe}/{tag}"))
        )
    return out


# ---------------------------------------------------------------------------------------------------------
# defect models (float64 arrays; colour is straight, not premultiplied)


def _dist_outside(a: np.ndarray, thr: float = 0.5) -> np.ndarray:
    inside = (a >= thr).astype(np.uint8)
    return cv2.distanceTransform(1 - inside, cv2.DIST_L2, 5)


def _under(colour: np.ndarray, a: np.ndarray, lay_c: np.ndarray, lay_a: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Composite the artwork (colour, a) over a layer below it (straight colours)."""
    out_a = a + lay_a * (1.0 - a)
    pm = colour * a[..., None] + lay_c * (lay_a * (1.0 - a))[..., None]
    out_c = np.where(out_a[..., None] > 1e-9, pm / np.maximum(out_a, 1e-9)[..., None], 0.0)
    return out_c, out_a


def _halo(rd: D.Rnd, a: np.ndarray) -> np.ndarray:
    """Alpha of background left around the cut: fades outward over r px, a little uneven."""
    r = rd.uni(3.0, 7.0)
    peak = rd.uni(0.55, 0.9)
    d = _dist_outside(a)
    h, w = a.shape
    uneven = render.value_noise(rd.g, h, w, 10, ch=1)[..., 0].astype(np.float64) / 255.0
    lay = np.clip(peak * (1.0 - d / r) * (0.75 + 0.5 * uneven), 0.0, 1.0)
    lay[d <= 0] = 0.0
    return lay


def _fragments(rd: D.Rnd, a: np.ndarray) -> np.ndarray:
    """Alpha of detached background blobs: 6-14 blobs, 2-30 px radius, some within 3-8 px of the artwork."""
    h, w = a.shape
    d = _dist_outside(a, 0.02)
    lay = np.zeros((h, w), np.float64)
    n = rd.ri(6, 14)
    placed = 0
    for _ in range(400):
        if placed >= n:
            break
        x, y = rd.uni(0.03 * w, 0.97 * w), rd.uni(0.03 * h, 0.97 * h)
        rad = rd.uni(2.0, 30.0)
        near = placed % 3 == 0  # every third blob close to the artwork
        gap = d[int(y), int(x)] - rad
        if (near and not 3 <= gap <= 8) or (not near and gap < 12):
            continue
        cov = render.disc(h, w, x, y, rad)
        if rd.uni(0, 1) < 0.5:
            cov = render.blur(cov, max(1, int(rad / 4)))
        lay = np.maximum(lay, cov * rd.uni(0.4, 1.0))
        placed += 1
    return lay


def _checker(rd: D.Rnd, h: int, w: int) -> np.ndarray:
    cell = rd.pick([8, 10, 12, 16])
    c1 = np.asarray(rd.pick([(255, 255, 255), (254, 254, 254)]), np.float64)
    c2 = np.asarray(rd.pick([(204, 204, 204), (191, 191, 191), (230, 230, 230)]), np.float64)
    yy, xx = np.mgrid[0:h, 0:w]
    odd = ((yy // cell + xx // cell) % 2).astype(bool)
    return np.where(odd[..., None], c2, c1)


@dataclass
class BadPng:
    rgba: np.ndarray  # HxWx4 uint8, the defective input
    gt: np.ndarray  # HxWx4 uint8, the clean truth
    defects: np.ndarray  # HxW uint8 bit mask (DEFECT_BITS)
    params: dict


def make_bad(d: D.Design, defects: tuple[str, ...], seed: int) -> BadPng:
    assert d.premult is not None and d.bg_image is not None
    rd = D.Rnd(seed ^ 0x5EED)
    a0 = d.alpha.astype(np.float64) / 255.0
    c0 = np.where(a0[..., None] > 0, d.premult / np.maximum(a0, 1e-9)[..., None], 0.0)
    c0 = np.clip(c0, 0, 255)
    gt = np.dstack([np.rint(c0), d.alpha.astype(np.float64)]).astype(np.uint8)
    gt[d.alpha == 0, :3] = 0
    a, c = a0.copy(), c0.copy()
    h, w = a.shape
    mask = np.zeros((h, w), np.uint8)
    params: dict = {"defects": list(defects)}
    bg = d.bg_image
    if "partial" in defects:
        level = rd.uni(0.55, 0.9)
        wobble = render.value_noise(rd.g, h, w, 8, ch=1)[..., 0].astype(np.float64) / 255.0 - 0.5
        f = np.clip(level + 0.06 * wobble, 0.0, 1.0)
        mask[a0 > 0.02] |= PARTIAL
        a = a * f
        params["partial_level"] = round(level, 3)
    if "fringe" in defects:
        k = rd.uni(0.35, 0.65)
        band = (a0 > 0.02) & (_dist_outside(1.0 - a0, 0.5) <= 1.5)  # edge pixels of the artwork
        c[band] = c[band] * (1 - k) + bg[band] * k
        mask[band] |= FRINGE
        params["fringe_mix"] = round(k, 3)
    lay = np.zeros((h, w), np.float64)
    if "halo" in defects:
        hl = _halo(rd, a0)
        lay = np.maximum(lay, hl)
        mask[(hl > 0.02) & (a0 < 0.02)] |= HALO
    if "fragments" in defects:
        fr = _fragments(rd, a0)
        lay = np.maximum(lay, fr)
        mask[(fr > 0.02) & (a0 < 0.02)] |= FRAGMENT
    if lay.any():
        tint = render.value_noise(rd.g, h, w, 20).astype(np.float64) / 255.0 - 0.5
        c, a = _under(c, a, np.clip(bg + 8.0 * tint, 0, 255), lay)
    if "checker" in defects:
        cb = _checker(rd, h, w)
        c = c * a[..., None] + cb * (1.0 - a)[..., None]
        a = np.ones_like(a)
        mask[a0 < 0.98] |= CHECKER
    rgba = np.dstack([np.clip(np.rint(c), 0, 255), np.clip(np.rint(a * 255.0), 0, 255)]).astype(np.uint8)
    rgba[rgba[..., 3] == 0, :3] = 0
    return BadPng(rgba, gt, mask, params)


# ---------------------------------------------------------------------------------------------------------
# generation, locks, loading


def generate(set_id: str, root: Path = DEFAULT_ROOT, *, write_lock: bool = False) -> Path:
    """Generate a bad-PNG set into root/set_id (refuses to overwrite); verify against the committed lock, or
    write the lock once when the set is frozen."""
    spec = SETS[set_id]
    out = Path(root) / set_id
    if out.exists():
        raise ValueError(f"{out} already exists; use `verify`, or remove it yourself to regenerate")
    lock_path = LOCK_DIR / f"{set_id}.json"
    if write_lock and lock_path.exists():
        raise ValueError(f"{lock_path} exists: a frozen set is never re-locked (make a new version instead)")
    if not write_lock and not lock_path.exists():
        raise ValueError(f"no committed lock for {set_id}")
    (out / "items").mkdir(parents=True)
    items_lock: dict[str, dict] = {}
    metas = []
    for item_id, recipe, defects, seed in item_plan(spec):
        d = D.make(recipe, seed, spec.vocab)
        D.element_sizes(d)
        bad = make_bad(d, defects, seed)
        idir = out / "items" / item_id
        idir.mkdir()
        _png(bad.rgba, idir / "input.png")
        _png(bad.gt, idir / "gt.png")
        _png(d.labels, idir / "elements.png")
        _png(bad.defects, idir / "defects.png")
        h, w = d.alpha.shape
        meta = {
            "item_id": item_id,
            "set_id": set_id,
            "role": spec.role,
            "recipe": recipe,
            "seed": seed,
            "width": w,
            "height": h,
            "dpi": 300,
            "print_width_mm": d.print_width_mm,
            "background": d.background,
            "defects": list(defects),
            "params": bad.params,
            "files": {"input": "input.png", "gt": "gt.png", "elements": "elements.png", "defects": "defects.png"},
            "elements": d.elements,
        }
        (idir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        items_lock[item_id] = {
            "input_pixel_sha256": render.pixel_sha256(_read(idir / "input.png")),
            "gt_pixel_sha256": render.pixel_sha256(_read(idir / "gt.png")),
            "elements_pixel_sha256": render.pixel_sha256(_read(idir / "elements.png")),
            "defects_pixel_sha256": render.pixel_sha256(_read(idir / "defects.png")),
            "meta_sha256": _sha(_canon(meta)),
        }
        metas.append({k: meta[k] for k in meta if k != "elements"} | {"n_elements": len(d.elements)})
    manifest = {"set_id": set_id, "role": spec.role, "generator_version": GENERATOR_VERSION, "items": metas}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    content = {"items": items_lock}
    lock = {
        "lock_schema": LOCK_SCHEMA,
        "set_id": set_id,
        "kind": "bad_png",
        "role": spec.role,
        "generator_version": GENERATOR_VERSION,
        "font_sha256": render.font_sha256(),
        "environment_at_freeze": environment(),
        "content": content,
        "content_sha256": _sha(_canon(content)),
    }
    if write_lock:
        lock_path.write_text(json.dumps(lock, ensure_ascii=False, indent=1) + "\n")
    else:
        problems = _compare(json.loads(lock_path.read_text()), lock)
        if problems:
            raise ValueError(f"{set_id} does not match its committed lock:\n  " + "\n  ".join(problems[:20]))
    return out


def _compare(expected: dict, actual: dict) -> list[str]:
    out = []
    if expected.get("font_sha256") != actual.get("font_sha256"):
        out.append("font file differs from the one used at freeze")
    e, a = expected["content"]["items"], actual["content"]["items"]
    for item_id, h in e.items():
        g = a.get(item_id)
        if g is None:
            out.append(f"{item_id}: missing")
            continue
        out += [f"{item_id}: {k} differs" for k, v in h.items() if g.get(k) != v]
    out += [f"{i}: unexpected item" for i in a if i not in e]
    return out


def verify(set_id: str, root: Path = DEFAULT_ROOT) -> list[str]:
    lock = json.loads((LOCK_DIR / f"{set_id}.json").read_text())
    base = Path(root) / set_id
    if not base.is_dir():
        return [f"{base} not found: run `kana-lab pngset generate --set {set_id}`"]
    out = []
    for item_id, h in lock["content"]["items"].items():
        idir = base / "items" / item_id
        try:
            meta = json.loads((idir / "meta.json").read_text())
            got = {
                "input_pixel_sha256": render.pixel_sha256(_read(idir / "input.png")),
                "gt_pixel_sha256": render.pixel_sha256(_read(idir / "gt.png")),
                "elements_pixel_sha256": render.pixel_sha256(_read(idir / "elements.png")),
                "defects_pixel_sha256": render.pixel_sha256(_read(idir / "defects.png")),
                "meta_sha256": _sha(_canon(meta)),
            }
        except (OSError, KeyError, ValueError, pyvips.Error) as e:
            out.append(f"{item_id}: unreadable ({e})")
            continue
        out += [f"{item_id}: {k} differs" for k, v in h.items() if got[k] != v]
    return out


@dataclass
class OpenedPngSet:
    set_id: str
    role: Role
    root: Path
    items: list[dict]
    prior_evaluations: int = 0

    def path(self, item_id: str, key: str) -> Path:
        meta = next(m for m in self.items if m["item_id"] == item_id)
        return self.root / "items" / item_id / meta["files"][key]

    def read(self, item_id: str, key: str) -> np.ndarray:
        return _read(self.path(item_id, key))


def open_set(set_id: str, purpose: Purpose, root: Path = DEFAULT_ROOT) -> OpenedPngSet:
    """The only supported way to read a bad-PNG set: held-out sets are refused for tuning, tuning sets for
    evaluation, files must match the committed lock, and every evaluation open of a held-out set is logged."""
    if set_id not in SETS:
        raise ValueError(f"unknown bad-PNG set {set_id}; known: {sorted(SETS)}")
    spec = SETS[set_id]
    if purpose == "tuning" and spec.role == "holdout":
        raise ValueError(f"{set_id} is a held-out set: it may not be used for tuning or development")
    if purpose == "evaluation" and spec.role == "tuning":
        raise ValueError(f"{set_id} is a tuning set: acceptance is evaluated on held-out sets only")
    problems = verify(set_id, root)
    if problems:
        raise ValueError(f"{set_id} fails its lock:\n  " + "\n  ".join(problems[:20]))
    base = Path(root) / set_id
    metas = [json.loads((base / "items" / i / "meta.json").read_text()) for i, *_ in item_plan(spec)]
    prior = 0
    if spec.role == "holdout":
        from kana_engine.lab.evalset.record import git_state

        log = base / ACCESS_LOG
        prior = len(log.read_text().splitlines()) if log.is_file() else 0
        commit, dirty = git_state()
        entry = {
            "utc": datetime.now(UTC).isoformat(timespec="seconds"),
            "purpose": purpose,
            "git_commit": commit,
            "git_dirty": dirty,
            "argv": sys.argv,
        }
        with log.open("a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return OpenedPngSet(set_id, spec.role, base, metas, prior)

"""Synthetic damaged flat-art sets for J3a restoration (T-414, issue #41).

Each item starts from a clean flat design at print resolution (the ground truth). The input is that design
reduced 2-3x and damaged the way generated or re-saved artwork is:

- `blur`    soft edges (Gaussian, 0.6-1.2 input px);
- `wobble`  wavy edges (smooth displacement, 0.5-1.2 input px);
- `dirt`    grey blotches inside solid colour (up to 30 levels, toward mid-grey);
- `debris`  torn pieces of artwork colour lying in gaps and next to strokes (not in the truth);
- `smear`   narrow gaps partly filled with semi-transparent artwork colour (not in the truth).

Masks at print resolution are kept per damage, plus a `gaps` mask: background pixels that lie between two
strokes less than 4 input px apart. The repair must not close them. Clean items (reduction only) are controls.
Lock, split and purpose rules follow T-408 (a tuning set and a frozen held-out set).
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
from kana_engine.lab.evalset import render as r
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
DEBRIS, SMEAR, DIRT, GAP = 1, 2, 4, 8

PLAN: tuple[tuple[str, int, tuple[str, ...]], ...] = (
    ("flat_logo", 2, ()),
    ("flat_logo", 3, ("blur", "wobble", "dirt")),
    ("flat_logo", 2, ("blur", "debris")),
    ("fine_text", 2, ("blur", "wobble")),
    ("fine_text", 2, ("dirt", "debris")),
    ("enclosed_holes", 3, ("blur", "wobble", "dirt", "debris")),
    ("enclosed_holes", 2, ("smear",)),
    ("strokes", 3, ()),
    ("strokes", 3, ("blur", "wobble", "dirt")),
    ("strokes", 3, ("debris", "smear")),
    ("strokes", 2, ("blur", "wobble", "dirt", "debris", "smear")),
    ("white_strokes", 3, ("blur", "wobble", "dirt", "debris", "smear")),
    ("white_on_white", 2, ("blur", "dirt")),
    ("black_on_black", 2, ("blur", "wobble", "debris")),
)


@dataclass(frozen=True)
class RestoreSetSpec:
    set_id: str
    role: Role
    prefix: str
    vocab: D.Vocab


SETS: dict[str, RestoreSetSpec] = {
    s.set_id: s
    for s in (
        RestoreSetSpec(
            "restore_tuning_v1",
            "tuning",
            "rt1",
            D.Vocab(
                armenian=("Երևան", "Արարատ", "Սևան", "Գյումրի", "Աշտարակ", "Մասիս"),
                latin=("KANA", "Print", "Studio", "Ninja", "Pixel", "jig"),
            ),
        ),
        RestoreSetSpec(
            "restore_holdout_v1",
            "holdout",
            "rh1",
            D.Vocab(
                armenian=("Դիլիջան", "Վանաձոր", "Ջերմուկ", "Կապան", "Իջևան", "Գավառ"),
                latin=("Fijian", "Jiffy", "Orbit", "Zenith", "Lumin", "Vivid"),
            ),
        ),
    )
}


def item_plan(spec: RestoreSetSpec) -> list[tuple[str, str, int, tuple[str, ...], int]]:
    out = []
    for i, (recipe, f, dmg) in enumerate(PLAN, 1):
        tag = "+".join(dmg) if dmg else "clean"
        iid = f"{spec.prefix}-{i:02d}-{recipe}-x{f}-{tag}"
        out.append((iid, recipe, f, dmg, _seed(spec.set_id, f"{i}/{recipe}/{f}/{tag}")))
    return out


# ---------------------------------------------------------------------------------------------------------
# designs: T-408 flat recipes plus line-art strokes with narrow gaps (generated ornaments)


def _strokes(rd: D.Rnd, colour: tuple[int, int, int], bg: tuple[int, int, int]) -> D.Design:
    w, h, pw = 2 * rd.ri(450, 600), 2 * rd.ri(450, 600), float(rd.pick([120, 200, 280]))
    st, el = r.Stack(h, w), D.Elements(h, w, bg)
    cx, cy = w * rd.uni(0.4, 0.6), h * rd.uni(0.4, 0.6)
    rad = min(w, h) * 0.08
    for _ in range(rd.ri(4, 6)):  # concentric bands: stroke 6-14 px, gap 7-12 px at print resolution
        sw, gap = rd.uni(6, 14), rd.uni(7, 12)
        ring = np.clip(r.disc(h, w, cx, cy, rad + sw) - r.disc(h, w, cx, cy, rad), 0, 1)
        st.over(ring, colour)
        el.add(ring, "stroke", colour)
        rad += sw + gap
    for k in range(rd.ri(5, 8)):  # radial and diagonal strokes outside the bands
        ang = rd.uni(0, 2 * np.pi)
        p0 = (cx + np.cos(ang) * (rad + 10), cy + np.sin(ang) * (rad + 10))
        p1 = (cx + np.cos(ang) * (rad + rd.uni(60, 180)), cy + np.sin(ang) * (rad + rd.uni(60, 180)))
        ln = r.line(h, w, p0, p1, rd.uni(5, 12))
        st.over(ln, colour)
        el.add(ln, "stroke", colour)
        del k
    D._put_text(
        st,
        el,
        rd.pick(("KANA", "Studio", "Print")),
        max(24, int(min(w, h) * 0.035)),
        int(w * 0.06),
        int(h * 0.88),
        colour,
    )
    rgb = st.compose(bg)
    d = D.Design(
        category="strokes",
        recipe="strokes",
        rgb=rgb,
        alpha=st.alpha8(),
        labels=el.labels,
        elements=el.items,
        background={"kind": "uniform", "rgb": list(bg)},
        item_class="C1",
        flat_uniform_bg=True,
        flat_reason="line art",
        print_width_mm=pw,
    )
    return d


def make_design(recipe: str, seed: int, vocab: D.Vocab) -> D.Design:
    rd = D.Rnd(seed)
    if recipe == "strokes":
        return _strokes(rd, rd.pick([c for c in D.ART if c != (250, 200, 0)]), (255, 255, 255))
    if recipe == "white_strokes":
        return _strokes(rd, (252, 252, 252), (0, 0, 0))
    return D.make(recipe, seed, vocab)


def _straight(d: D.Design) -> tuple[np.ndarray, np.ndarray]:
    """Clean straight colour and alpha (float, 0-1) from a design on a uniform background."""
    a = d.alpha.astype(np.float64) / 255.0
    bg = np.asarray(d.background["rgb"], np.float64)
    c = np.where(a[..., None] > 1e-6, (d.rgb - bg * (1 - a[..., None])) / np.maximum(a, 1e-6)[..., None], 0.0)
    return np.clip(c, 0, 255), a


def _reduce(c: np.ndarray, a: np.ndarray, f: int) -> tuple[np.ndarray, np.ndarray]:
    h, w = a.shape
    size = (w // f, h // f)
    pm = cv2.resize(c * a[..., None], size, interpolation=cv2.INTER_AREA)
    ar = cv2.resize(a, size, interpolation=cv2.INTER_AREA)
    cr = np.where(ar[..., None] > 1e-6, pm / np.maximum(ar, 1e-6)[..., None], 0.0)
    return cr, ar


@dataclass
class Damaged:
    rgba: np.ndarray  # input, reduced and damaged
    gt: np.ndarray  # print resolution truth
    masks: np.ndarray  # print resolution bit masks
    params: dict


def make_damaged(d: D.Design, f: int, damage: tuple[str, ...], seed: int) -> Damaged:
    rd = D.Rnd(seed ^ 0xD4A6)
    c0, a0 = _straight(d)
    H, W = a0.shape
    H, W = (H // f) * f, (W // f) * f
    c0, a0 = c0[:H, :W], a0[:H, :W]
    gt = np.dstack([np.rint(c0), np.rint(a0 * 255)]).clip(0, 255).astype(np.uint8)
    gt[gt[..., 3] == 0, :3] = 0
    masks = np.zeros((H, W), np.uint8)
    # gaps: background between two strokes less than 4 input px apart
    art = (a0 >= 0.5).astype(np.uint8)
    close = cv2.morphologyEx(art, cv2.MORPH_CLOSE, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (4 * f + 1, 4 * f + 1)))
    masks[(close > 0) & (art == 0)] |= GAP
    c, a = _reduce(c0, a0, f)
    h, w = a.shape
    params: dict = {"factor": f, "damage": list(damage)}
    colour_main = np.median(c[a > 0.9], axis=0) if (a > 0.9).any() else np.array([128.0, 128.0, 128.0])
    lay_c, lay_a = np.zeros((h, w, 3)), np.zeros((h, w))
    if "debris" in damage:  # torn pieces of artwork colour in the gaps and beside strokes
        gap_small = cv2.resize((masks & GAP).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
        near = cv2.dilate((a > 0.5).astype(np.uint8), np.ones((9, 9), np.uint8)) > 0
        cand = np.argwhere(gap_small | (near & (a < 0.05)))
        deb = np.zeros((h, w))
        for _ in range(rd.ri(10, 22)) if len(cand) else ():
            y, x = cand[rd.ri(0, len(cand) - 1)]
            ang = rd.uni(0, np.pi)
            ln = rd.uni(2.0, 7.0)
            p0 = (x - np.cos(ang) * ln, y - np.sin(ang) * ln)
            p1 = (x + np.cos(ang) * ln, y + np.sin(ang) * ln)
            deb = np.maximum(deb, r.line(h, w, p0, p1, rd.uni(0.8, 1.8)) * rd.uni(0.7, 1.0))
        lay_a = np.maximum(lay_a, deb)
        lay_c = np.where((deb > 0)[..., None], colour_main, lay_c)
        up = cv2.resize(deb.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        masks[(up > 0.3) & (a0 < 0.02)] |= DEBRIS
    if "smear" in damage:  # narrow gaps partly filled
        gap_small = cv2.resize((masks & GAP).astype(np.uint8), (w, h), interpolation=cv2.INTER_NEAREST) > 0
        blob = r.value_noise(rd.g, h, w, 14, ch=1)[..., 0].astype(np.float64) / 255.0
        sm = gap_small * np.clip((blob - 0.55) * 4, 0, 1) * rd.uni(0.3, 0.6)
        lay_a = np.maximum(lay_a, sm)
        lay_c = np.where((sm > 0)[..., None], colour_main, lay_c)
        up = cv2.resize(sm.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        masks[(up > 0.1) & (a0 < 0.02)] |= SMEAR
    if lay_a.any():  # damage layer below the artwork
        out_a = a + lay_a * (1 - a)
        pm = c * a[..., None] + lay_c * (lay_a * (1 - a))[..., None]
        c = np.where(out_a[..., None] > 1e-6, pm / np.maximum(out_a, 1e-6)[..., None], 0.0)
        a = out_a
    if "dirt" in damage:
        blot = r.value_noise(rd.g, h, w, 30, ch=1)[..., 0].astype(np.float64) / 255.0
        fine = r.value_noise(rd.g, h, w, 120, ch=1)[..., 0].astype(np.float64) / 255.0
        k = np.clip((blot * 0.7 + fine * 0.3 - 0.45) * 2.2, 0, 1) * rd.uni(0.08, 0.14)
        c = c * (1 - k[..., None]) + 128.0 * k[..., None]  # toward mid-grey, up to ~30 levels
        params["dirt_max_levels"] = round(float(np.abs(k).max() * 128), 1)
        up = cv2.resize(k.astype(np.float32), (W, H), interpolation=cv2.INTER_LINEAR)
        masks[(up > 0.02) & (a0 > 0.98)] |= DIRT
    if "wobble" in damage:
        amp = rd.uni(0.5, 1.2)
        dx = (r.value_noise(rd.g, h, w, 24, ch=1)[..., 0].astype(np.float32) / 255.0 - 0.5) * 2 * amp
        dy = (r.value_noise(rd.g, h, w, 24, ch=1)[..., 0].astype(np.float32) / 255.0 - 0.5) * 2 * amp
        gx, gy = np.meshgrid(np.arange(w, dtype=np.float32), np.arange(h, dtype=np.float32))
        pm = (c * a[..., None]).astype(np.float32)
        pm = cv2.remap(pm, gx + dx, gy + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT, borderValue=0)
        a = cv2.remap(a.astype(np.float32), gx + dx, gy + dy, cv2.INTER_LINEAR, borderMode=cv2.BORDER_CONSTANT)
        a = a.astype(np.float64)
        c = np.where(a[..., None] > 1e-6, pm / np.maximum(a, 1e-6)[..., None], 0.0)
        params["wobble_px"] = round(amp, 2)
    if "blur" in damage:
        s = rd.uni(0.6, 1.2)
        pm = cv2.GaussianBlur(c * a[..., None], (0, 0), s)
        a = cv2.GaussianBlur(a, (0, 0), s)
        c = np.where(a[..., None] > 1e-6, pm / np.maximum(a, 1e-6)[..., None], 0.0)
        params["blur_sigma"] = round(s, 2)
    rgba = np.dstack([np.clip(np.rint(c), 0, 255), np.clip(np.rint(a * 255), 0, 255)]).astype(np.uint8)
    rgba[rgba[..., 3] == 0, :3] = 0
    return Damaged(rgba, gt, masks, params)


# ---------------------------------------------------------------------------------------------------------
# generation, locks, loading (same rules as T-408)


def generate(set_id: str, root: Path = DEFAULT_ROOT, *, write_lock: bool = False) -> Path:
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
    for item_id, recipe, f, damage, seed in item_plan(spec):
        d = make_design(recipe, seed, spec.vocab)
        D.element_sizes(d)
        dm = make_damaged(d, f, damage, seed)
        idir = out / "items" / item_id
        idir.mkdir()
        H, W = dm.gt.shape[:2]
        _png(dm.rgba, idir / "input.png")
        _png(dm.gt, idir / "gt.png")
        _png(d.labels[:H, :W], idir / "elements.png")
        _png(dm.masks, idir / "masks.png")
        meta = {
            "item_id": item_id,
            "set_id": set_id,
            "role": spec.role,
            "recipe": recipe,
            "seed": seed,
            "factor": f,
            "damage": list(damage),
            "params": dm.params,
            "width": W,
            "height": H,
            "dpi": 300,
            "print_width_mm": d.print_width_mm,
            "background": d.background,
            "files": {"input": "input.png", "gt": "gt.png", "elements": "elements.png", "masks": "masks.png"},
            "elements": d.elements,
        }
        (idir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        items_lock[item_id] = {
            k: render.pixel_sha256(_read(idir / f"{k}.png")) for k in ("input", "gt", "elements", "masks")
        }
        items_lock[item_id]["meta_sha256"] = _sha(_canon(meta))
        metas.append({k: meta[k] for k in meta if k != "elements"} | {"n_elements": len(d.elements)})
    (out / "manifest.json").write_text(
        json.dumps({"set_id": set_id, "role": spec.role, "items": metas}, ensure_ascii=False, indent=1)
    )
    content = {"items": items_lock}
    lock = {
        "lock_schema": LOCK_SCHEMA,
        "set_id": set_id,
        "kind": "damaged_flat_art",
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
    e, a = expected["content"]["items"], actual["content"]["items"]
    for item_id, h in e.items():
        g = a.get(item_id)
        out += (
            [f"{item_id}: missing"] if g is None else [f"{item_id}: {k} differs" for k, v in h.items() if g.get(k) != v]
        )
    out += [f"{i}: unexpected item" for i in a if i not in e]
    return out


def verify(set_id: str, root: Path = DEFAULT_ROOT) -> list[str]:
    lock = json.loads((LOCK_DIR / f"{set_id}.json").read_text())
    base = Path(root) / set_id
    if not base.is_dir():
        return [f"{base} not found: run `kana-lab restoreset generate --set {set_id}`"]
    out = []
    for item_id, h in lock["content"]["items"].items():
        idir = base / "items" / item_id
        try:
            got = {k: render.pixel_sha256(_read(idir / f"{k}.png")) for k in ("input", "gt", "elements", "masks")}
            got["meta_sha256"] = _sha(_canon(json.loads((idir / "meta.json").read_text())))
        except (OSError, KeyError, ValueError, pyvips.Error) as e:
            out.append(f"{item_id}: unreadable ({e})")
            continue
        out += [f"{item_id}: {k} differs" for k, v in h.items() if got[k] != v]
    return out


@dataclass
class OpenedRestoreSet:
    set_id: str
    role: Role
    root: Path
    items: list[dict]
    prior_evaluations: int = 0

    def read(self, item_id: str, key: str) -> np.ndarray:
        meta = next(m for m in self.items if m["item_id"] == item_id)
        return _read(self.root / "items" / item_id / meta["files"][key])


def open_set(set_id: str, purpose: Purpose, root: Path = DEFAULT_ROOT) -> OpenedRestoreSet:
    if set_id not in SETS:
        raise ValueError(f"unknown restoration set {set_id}; known: {sorted(SETS)}")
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
        with log.open("a") as fh:
            fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return OpenedRestoreSet(set_id, spec.role, base, metas, prior)

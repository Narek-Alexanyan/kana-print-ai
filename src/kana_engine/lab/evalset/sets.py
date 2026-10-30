"""Synthetic evaluation sets: definitions, generation, hash locks, verification and a purpose-checked loader.

Two synthetic sets exist (protocol section 2):
- `tuning_v1` (role tuning): free to inspect and tune on;
- `holdout_syn_v1` (role holdout): generated and hash-locked before any tuning; used once, for evaluation.

They use disjoint item ids, seeds (derived from the set id) and word lists. Images are written locally
(default `dataset/eval/<set_id>/`, git-ignored) and are never committed; the committed lock in ./locks
holds their pixel hashes, so any machine can regenerate a set and prove it is byte-identical.
"""

from __future__ import annotations

import hashlib
import json
import sys
from dataclasses import dataclass
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path
from typing import Literal

import numpy as np
import pyvips
import yaml

from kana_engine.lab.evalset import designs as D
from kana_engine.lab.evalset import render, suites

GENERATOR_VERSION = "1"
LOCK_SCHEMA = 1
LOCK_DIR = Path(__file__).parent / "locks"
DEFAULT_ROOT = Path("dataset/eval")
Role = Literal["tuning", "holdout"]
Purpose = Literal["tuning", "evaluation"]


@dataclass(frozen=True)
class SetSpec:
    set_id: str
    role: Role
    prefix: str
    vocab: D.Vocab
    per_category: int
    jpeg: tuple[tuple[str, int], ...]  # (base recipe, quality) per JPEG item


SETS: dict[str, SetSpec] = {
    s.set_id: s
    for s in (
        SetSpec(
            "tuning_v1",
            "tuning",
            "t1",
            D.Vocab(
                armenian=("Երևան", "Արարատ", "Սևան", "Գյումրի", "Աշտարակ", "Մասիս"),
                latin=("KANA", "Print", "Studio", "Ninja", "Pixel", "jig"),
            ),
            3,
            (("flat_logo", 60), ("enclosed_holes", 75), ("fine_text", 90)),
        ),
        SetSpec(
            "holdout_syn_v1",
            "holdout",
            "h1",
            D.Vocab(
                armenian=("Դիլիջան", "Վանաձոր", "Ջերմուկ", "Կապան", "Իջևան", "Գավառ"),
                latin=("Fijian", "Jiffy", "Orbit", "Zenith", "Lumin", "Vivid"),
            ),
            3,
            (("fine_text", 60), ("flat_logo", 75), ("enclosed_holes", 90)),
        ),
    )
}


def item_plan(spec: SetSpec) -> list[tuple[str, str, int, tuple[str, int] | None]]:
    """(item_id, category, seed, jpeg) for every item of a set, in a fixed order."""
    out: list[tuple[str, str, int, tuple[str, int] | None]] = []
    for cat in D.CATEGORIES:
        if cat == "jpeg":
            for i, jp in enumerate(spec.jpeg, 1):
                out.append((f"{spec.prefix}-jpeg-{i}", cat, _seed(spec.set_id, f"jpeg-{i}"), jp))
        else:
            for i in range(1, spec.per_category + 1):
                out.append((f"{spec.prefix}-{cat}-{i}", cat, _seed(spec.set_id, f"{cat}-{i}"), None))
    return out


def _seed(set_id: str, key: str) -> int:
    return int.from_bytes(hashlib.sha256(f"{set_id}/{key}".encode()).digest()[:8], "big")


def _canon(obj) -> bytes:
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def _sha(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def environment() -> dict[str, str]:
    env = {"libvips": f"{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}"}
    for pkg in ("numpy", "opencv-python-headless", "pyvips", "pyvips-binary"):
        try:
            env[pkg] = metadata.version(pkg)
        except metadata.PackageNotFoundError:
            env[pkg] = "missing"
    return env


def _png(arr: np.ndarray, path: Path) -> None:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(arr))
    if arr.ndim == 3:
        im = im.copy(interpretation="srgb")
    elif arr.dtype == np.uint16:
        im = im.copy(interpretation="grey16")
    else:
        im = im.copy(interpretation="b-w")
    im.pngsave(str(path), compression=6, keep="none")


def _read(path: Path) -> np.ndarray:
    # decode from the bytes on disk: libvips caches by file name, so a file changed during this process could
    # otherwise be served from the cache and pass verification
    im = pyvips.Image.new_from_buffer(path.read_bytes(), "")
    dt = {"uchar": np.uint8, "ushort": np.uint16}[im.format]
    a = np.ndarray(buffer=im.write_to_memory(), dtype=dt, shape=(im.height, im.width, im.bands))
    return a[..., 0].copy() if im.bands == 1 else a.copy()


def _jpeg_bytes(rgb: np.ndarray, q: int) -> bytes:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(rgb)).copy(interpretation="srgb")
    return bytes(im.jpegsave_buffer(Q=q, keep="none", optimize_coding=False, interlace=False))


def generate(set_id: str, root: Path = DEFAULT_ROOT, *, write_lock: bool = False) -> Path:
    """Generate a set into root/set_id (refuses to overwrite). Verifies against the committed lock, or
    writes the lock when `write_lock` (done once, when a set is frozen)."""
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
    (out / "suite").mkdir()
    items_lock: dict[str, dict] = {}
    suite_lock: dict[str, str] = {}
    metas, suite_rows, lab_items = [], [], []
    for item_id, cat, seed, jp in item_plan(spec):
        d = D.make(cat, seed, spec.vocab, jp)
        D.element_sizes(d)
        idir = out / "items" / item_id
        idir.mkdir()
        h, w = d.alpha.shape
        if d.jpeg_q:
            jb = _jpeg_bytes(d.rgb, d.jpeg_q)
            src_name = "source.jpg"
            (idir / src_name).write_bytes(jb)
            src_file_sha = _sha(jb)
        else:
            src_name = "source.png"
            _png(d.rgb, idir / src_name)
            src_file_sha = None
        src_pix = _read(idir / src_name)
        _png(d.alpha, idir / "gt_alpha.png")
        _png(d.labels, idir / "elements.png")
        meta = {
            "item_id": item_id,
            "set_id": set_id,
            "role": spec.role,
            "category": d.category,
            "recipe": d.recipe,
            "seed": seed,
            "width": w,
            "height": h,
            "dpi": 300,
            "print_width_mm": d.print_width_mm,
            "item_class": d.item_class,
            "background": d.background,
            "flat_uniform_bg": d.flat_uniform_bg,
            "flat_reason": d.flat_reason,
            "jpeg_q": d.jpeg_q,
            "files": {"source": src_name, "gt_alpha": "gt_alpha.png", "elements": "elements.png"},
            "elements": d.elements,
        }
        (idir / "meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=1))
        items_lock[item_id] = {
            "source_pixel_sha256": render.pixel_sha256(src_pix),
            "source_file_sha256": src_file_sha,  # JPEG bytes are the test input; PNG bytes are encoder-dependent
            "gt_alpha_pixel_sha256": render.pixel_sha256(d.alpha),
            "elements_pixel_sha256": render.pixel_sha256(d.labels),
            "meta_sha256": _sha(_canon(meta)),
        }
        sdir = out / "suite" / item_id
        sdir.mkdir()
        for c in suites.build(d, seed):
            a = c.pop("_alpha")
            _png(a, sdir / f"{c['case']}.png")
            suite_lock[f"{item_id}/{c['case']}"] = render.pixel_sha256(a)
            suite_rows.append({"item_id": item_id, "file": f"suite/{item_id}/{c['case']}.png", **c})
        metas.append({k: meta[k] for k in meta if k != "elements"} | {"n_elements": len(d.elements)})
        lab_items.append(
            {
                "id": item_id,
                "path": f"items/{item_id}/{src_name}",
                "class": d.item_class,
                "print_width_mm": d.print_width_mm,
                "consent": "synthetic",
                "notes": f"{d.category}: {d.flat_reason}",
            }
        )
    (out / "suite.json").write_text(json.dumps(suite_rows, ensure_ascii=False, indent=1))
    manifest = {"set_id": set_id, "role": spec.role, "generator_version": GENERATOR_VERSION, "items": metas}
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=1))
    (out / "lab_manifest.yaml").write_text(
        yaml.safe_dump({"schema_version": 1, "items": lab_items}, allow_unicode=True, sort_keys=False)
    )
    content = {
        "items": items_lock,
        "suite": suite_lock,
        "suite_json_sha256": _sha(_canon(_strip_files(suite_rows))),
    }
    lock = {
        "lock_schema": LOCK_SCHEMA,
        "set_id": set_id,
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
        problems = compare(json.loads(lock_path.read_text()), lock)
        if problems:
            raise ValueError(f"{set_id} does not match its committed lock:\n  " + "\n  ".join(problems[:20]))
    return out


def _strip_files(rows: list[dict]) -> list[dict]:
    return [{k: v for k, v in r.items() if k != "file"} for r in rows]


def compare(expected: dict, actual: dict) -> list[str]:
    """Differences between two locks (content only; freeze environment is informational)."""
    out = []
    if expected.get("font_sha256") != actual.get("font_sha256"):
        out.append("font file differs from the one used at freeze")
    e, a = expected["content"], actual["content"]
    for item_id, h in e["items"].items():
        g = a["items"].get(item_id)
        if g is None:
            out.append(f"{item_id}: missing")
            continue
        for k, v in h.items():
            if g.get(k) != v:
                out.append(f"{item_id}: {k} differs")
    out += [f"{i}: unexpected item" for i in a["items"] if i not in e["items"]]
    for k, v in e["suite"].items():
        if a["suite"].get(k) != v:
            out.append(f"suite {k}: differs or missing")
    out += [f"suite {k}: unexpected case" for k in a["suite"] if k not in e["suite"]]
    if e["suite_json_sha256"] != a["suite_json_sha256"]:
        out.append("suite labels (suite.json) differ")
    if out:
        env_now, env_then = environment(), expected.get("environment_at_freeze", {})
        diff = {k: (env_then.get(k), v) for k, v in env_now.items() if env_then.get(k) != v}
        if diff:
            out.append(f"environment differs from freeze (frozen, now): {diff}")
    return out


def verify(set_id: str, root: Path = DEFAULT_ROOT) -> list[str]:
    """Check files on disk against the committed lock. Returns problems (empty = identical)."""
    lock = json.loads((LOCK_DIR / f"{set_id}.json").read_text())
    base = Path(root) / set_id
    if not base.is_dir():
        return [f"{base} not found: run `kana-lab evalset generate --set {set_id}`"]
    out = []
    for item_id, h in lock["content"]["items"].items():
        idir = base / "items" / item_id
        try:
            meta = json.loads((idir / "meta.json").read_text())
            src = idir / meta["files"]["source"]
            got = {
                "source_pixel_sha256": render.pixel_sha256(_read(src)),
                "source_file_sha256": _sha(src.read_bytes()) if src.suffix == ".jpg" else None,
                "gt_alpha_pixel_sha256": render.pixel_sha256(_read(idir / "gt_alpha.png")),
                "elements_pixel_sha256": render.pixel_sha256(_read(idir / "elements.png")),
                "meta_sha256": _sha(_canon(meta)),
            }
        except (OSError, KeyError, ValueError, pyvips.Error) as e:
            out.append(f"{item_id}: unreadable ({e})")
            continue
        out += [f"{item_id}: {k} differs" for k, v in h.items() if got[k] != v]
    for key, v in lock["content"]["suite"].items():
        p = base / "suite" / f"{key}.png"
        if not p.is_file() or render.pixel_sha256(_read(p)) != v:
            out.append(f"suite {key}: differs or missing")
    try:
        rows = json.loads((base / "suite.json").read_text())
        if _sha(_canon(_strip_files(rows))) != lock["content"]["suite_json_sha256"]:
            out.append("suite.json differs")
    except OSError:
        out.append("suite.json missing")
    return out


ACCESS_LOG = "ACCESS_LOG.jsonl"


@dataclass
class OpenedSet:
    set_id: str
    role: Role
    root: Path
    items: list[dict]  # meta.json of every item
    suite: list[dict]  # suite.json rows
    prior_evaluations: int = 0  # earlier evaluation opens of a held-out set (re-runs must be reported)

    def path(self, item_id: str, key: str) -> Path:
        meta = next(m for m in self.items if m["item_id"] == item_id)
        return self.root / "items" / item_id / meta["files"][key]


def open_set(set_id: str, purpose: Purpose, root: Path = DEFAULT_ROOT) -> OpenedSet:
    """The only supported way to read a synthetic set. Held-out sets are refused for tuning, tuning sets
    are refused for evaluation, and the files must match the committed lock."""
    if set_id not in SETS:
        raise ValueError(f"unknown set {set_id}; known: {sorted(SETS)}")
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
    if spec.role == "holdout":  # every evaluation use of a held-out set is logged, so re-runs are visible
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
    suite_rows = json.loads((base / "suite.json").read_text())
    return OpenedSet(set_id, spec.role, base, metas, suite_rows, prior)


def lock_info(set_id: str) -> dict:
    p = LOCK_DIR / f"{set_id}.json"
    lock = json.loads(p.read_text())
    return {
        "set_id": set_id,
        "role": lock["role"],
        "content_sha256": lock["content_sha256"],
        "file_sha256": _sha(p.read_bytes()),
    }

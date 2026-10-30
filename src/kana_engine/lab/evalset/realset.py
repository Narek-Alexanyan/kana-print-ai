"""Private real-artwork sets: hash locks, verification, disjointness and reference-mask checks.

Read-only on customer images: files are opened for reading only; nothing is copied, converted, uploaded
or modified. The only file written is the lock JSON (by default next to the images, in a git-ignored
folder). Reference masks are the founder's manual Photoshop masks (`refs/<image stem>.png`), made from
the source alone; they are checked for size and for not being a copy of an algorithm output.
"""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

import cv2
import numpy as np
import pyvips

IMAGE_EXT = {".jpg", ".jpeg", ".png"}
LOCK_NAME = "evalset.lock.json"
NEAR_DUP_HAMMING = 6  # dHash bits (of 64)
NEAR_DUP_MAD = 10.0  # mean abs difference of 32x32 grey thumbnails (0..255)
EDGE_MIN_PX = 50  # check-refs: soft-edge pixels needed to compare edges
EDGE_SAME_SHARE = 0.95  # share of identical soft-edge pixels that marks a mask as derived from an output


def _sha(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _grey_thumb(p: Path, side: int = 64) -> np.ndarray:
    im = pyvips.Image.thumbnail(str(p), side, height=side, size="force")
    if im.hasalpha():
        im = im.flatten(background=[255, 255, 255])
    im = im.colourspace("b-w").extract_band(0).cast("uchar")
    return np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width))


def fingerprint(p: Path) -> dict:
    """Content identity (sha256) plus perceptual hashes for near-duplicate detection."""
    g = _grey_thumb(p)
    small = cv2.resize(g, (9, 8), interpolation=cv2.INTER_AREA).astype(np.int16)
    bits = (small[:, 1:] > small[:, :-1]).flatten()
    dhash = int("".join("1" if b else "0" for b in bits), 2)
    t32 = cv2.resize(g, (32, 32), interpolation=cv2.INTER_AREA)
    im = pyvips.Image.new_from_file(str(p))
    return {
        "sha256": _sha(p),
        "bytes": p.stat().st_size,
        "width": im.width,
        "height": im.height,
        "dhash64": f"{dhash:016x}",
        "thumb32": t32.tobytes().hex(),
    }


def _images(folder: Path) -> list[Path]:
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT)


def freeze(
    images: Path, role: Literal["holdout_real", "diagnostic"], lock: Path | None = None, refs: Path | None = None
) -> Path:
    """Write a lock for a real image folder (refuses to overwrite). Images are only read."""
    lock = lock or images / LOCK_NAME
    if lock.exists():
        raise ValueError(f"{lock} exists: a frozen set is never re-locked")
    files = _images(images)
    if not files:
        raise ValueError(f"no .jpg/.jpeg/.png files in {images}")
    data = {
        "lock_schema": 1,
        "role": role,
        "frozen_utc": datetime.now(UTC).isoformat(timespec="seconds"),
        "images": {p.name: fingerprint(p) for p in files},
        "refs": _refs_section(images, files, refs) if refs else None,
    }
    lock.write_text(json.dumps(data, indent=1) + "\n")
    return lock


def _refs_section(images: Path, files: list[Path], refs: Path) -> dict:
    out = {}
    for src in files:
        ref = refs / f"{src.stem}.png"
        if ref.is_file():
            out[src.name] = {"file": ref.name, "sha256": _sha(ref)}
    return out


def verify(images: Path, lock: Path | None = None, refs: Path | None = None) -> list[str]:
    """Problems if any image (or locked reference mask) changed, disappeared or was added."""
    lock = lock or images / LOCK_NAME
    data = json.loads(lock.read_text())
    out = []
    now = {p.name: p for p in _images(images)}
    for name, fp in data["images"].items():
        p = now.get(name)
        if p is None:
            out.append(f"{name}: missing")
        elif _sha(p) != fp["sha256"]:
            out.append(f"{name}: content changed since the lock")
    out += [f"{n}: added after the lock" for n in now if n not in data["images"]]
    if data.get("refs"):
        rdir = refs or images / "refs"
        for name, r in data["refs"].items():
            p = rdir / r["file"]
            if not p.is_file():
                out.append(f"reference for {name}: missing")
            elif _sha(p) != r["sha256"]:
                out.append(f"reference for {name}: changed since the lock")
    return out


def _load_fps(src: Path) -> dict[str, dict]:
    """Fingerprints from a lock JSON, a real-review provenance.json (paths read only), or a folder."""
    if src.is_dir():
        return {p.name: fingerprint(p) for p in _images(src)}
    data = json.loads(src.read_text())
    if "images" in data:
        return data["images"]
    if "sources" in data:  # research/t402_real_review.py provenance
        out = {}
        for item_id, rec in data["sources"]["before"].items():
            p = Path(rec["path"])
            out[item_id] = fingerprint(p) if p.is_file() else {"sha256": rec["sha256"]}
        return out
    raise ValueError(f"{src}: not a lock, provenance file or folder")


def _hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def _mad(a: str, b: str) -> float:
    x = np.frombuffer(bytes.fromhex(a), np.uint8).astype(np.int16)
    y = np.frombuffer(bytes.fromhex(b), np.uint8).astype(np.int16)
    return float(np.abs(x - y).mean())


def check_disjoint(holdout: Path, against: list[Path]) -> list[str]:
    """A held-out set must be previously unseen: no exact copies and no near-duplicates (re-saved, resized
    or re-compressed versions) of any image in the `against` sets (e.g. the round1 diagnostic set)."""
    mine = _load_fps(holdout)
    out = []
    for other in against:
        theirs = _load_fps(other)
        for n1, f1 in mine.items():
            for n2, f2 in theirs.items():
                if f1["sha256"] == f2["sha256"]:
                    out.append(f"{n1} is identical to {n2} in {other}")
                elif "dhash64" in f1 and "dhash64" in f2:
                    hd, mad = _hamming(f1["dhash64"], f2["dhash64"]), _mad(f1["thumb32"], f2["thumb32"])
                    if hd <= NEAR_DUP_HAMMING and mad <= NEAR_DUP_MAD:
                        out.append(f"{n1} looks like a near-duplicate of {n2} in {other} (dhash {hd}, mad {mad:.1f})")
    return out


def _alpha_of(p: Path) -> np.ndarray | None:
    """Alpha band, or the single band of a mask file; None for an opaque output image."""
    im = pyvips.Image.new_from_buffer(p.read_bytes(), "")  # bypass the libvips file-name cache
    if im.bands in (2, 4):
        band = im.extract_band(im.bands - 1)
    elif im.bands == 1:
        band = im
    else:
        return None
    band = band.cast("uchar")
    return np.ndarray(buffer=band.write_to_memory(), dtype=np.uint8, shape=(band.height, band.width))


def check_refs(images: Path, refs: Path, against_runs: list[Path] | None = None) -> list[str]:
    """Reference masks must match their source size, and must not be (near-)copies of any algorithm output
    found under `against_runs` (alpha of output.png, matte_alpha.png, candidate_*.png)."""
    out = []
    outs: list[Path] = []
    for run in against_runs or []:
        for pat in ("**/matte_alpha.png", "**/output.png", "**/candidate_*.png"):
            outs += list(run.glob(pat))
    sized: dict[tuple[int, int], list[Path]] = {}
    for p in outs:
        try:
            im = pyvips.Image.new_from_file(str(p))
            sized.setdefault((im.width, im.height), []).append(p)
        except pyvips.Error:
            continue
    for src in _images(images):
        ref = refs / f"{src.stem}.png"
        if not ref.is_file():
            continue
        s, r = pyvips.Image.new_from_file(str(src)), pyvips.Image.new_from_file(str(ref))
        if (s.width, s.height) != (r.width, r.height):
            out.append(f"{ref.name}: {r.width}x{r.height}, source is {s.width}x{s.height}")
            continue
        a = _alpha_of(ref)
        if a is None:
            out.append(f"{ref.name}: needs an alpha channel or a single grey band (the mask)")
            continue
        for p in sized.get((r.width, r.height), []):
            b = _alpha_of(p)
            if b is None:
                continue
            if float(np.abs(a.astype(np.int16) - b.astype(np.int16)).mean()) < 0.5:
                out.append(
                    f"{ref.name}: practically identical to algorithm output {p}; references must be made by hand"
                )
                continue
            # an edited copy keeps the algorithm's anti-aliasing: compare only the soft edge pixels
            band = ((a > 0) & (a < 255)) | ((b > 0) & (b < 255))
            if int(band.sum()) >= EDGE_MIN_PX and float((a[band] == b[band]).mean()) >= EDGE_SAME_SHARE:
                out.append(f"{ref.name}: its edges match algorithm output {p} pixel for pixel; looks derived from it")
    return out

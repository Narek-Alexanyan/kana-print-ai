"""Download and verify model weights (pinned URL + SHA-256). Free downloads only; no API keys."""

from __future__ import annotations

import hashlib
import urllib.request
from pathlib import Path

from kana_engine.adapters.registry import MODEL_WEIGHTS, weights_path


def status(models_dir: Path) -> dict[str, str]:
    out = {}
    for key in MODEL_WEIGHTS:
        p = weights_path(models_dir, key)
        out[key] = "present" if p.is_file() else "missing"
    return out


def verify(path: Path, sha256: str) -> bool:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest() == sha256


def fetch(models_dir: Path, key: str) -> Path:
    w = MODEL_WEIGHTS[key]
    models_dir = Path(models_dir)
    models_dir.mkdir(parents=True, exist_ok=True)
    dest = weights_path(models_dir, key)
    if dest.is_file() and verify(dest, w.sha256):
        return dest
    tmp = dest.with_suffix(".part")
    with urllib.request.urlopen(w.url, timeout=60) as r, open(tmp, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    if not verify(tmp, w.sha256):
        tmp.unlink(missing_ok=True)
        raise RuntimeError(f"checksum mismatch for {key}; file discarded")
    tmp.replace(dest)
    return dest

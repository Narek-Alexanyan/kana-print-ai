"""Fail if git tracks anything that must never be in the repository.

Customer artwork, Photoshop references, RIP test files, model weights, run outputs and secrets stay local.
Runs in CI and can be run before any commit: `python scripts/check_tracked_files.py`.
"""

from __future__ import annotations

import re
import subprocess
import sys
from pathlib import Path

MAX_BYTES = 2 * 1024 * 1024
BLOCKED_SUFFIXES = {
    ".tif",
    ".tiff",
    ".psd",
    ".psb",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
    ".pdf",
    ".eps",
    ".ai",
    ".pth",
    ".pt",
    ".ckpt",
    ".onnx",
    ".safetensors",
    ".bin",
    ".pem",
    ".key",
    ".p12",
}
BLOCKED_DIRS = ("dataset/", "models/", "runs/", "secrets/")
# generated review/evaluation artifacts: they can describe customer jobs and belong next to the run
BLOCKED_NAMES = {"review.html", "report.html", "provenance.json", "evalset.lock.json", "suite.json", "ACCESS_LOG.jsonl"}
BLOCKED_NAME_PATTERNS = (re.compile(r"^verdicts-.*\.json$"), re.compile(r"^summary.*\.md$"))
ALLOWED = {"dataset/README.md"}
ALLOWED_PREFIXES = ("tests/fixtures/",)  # small synthetic fixtures only
LARGE_OK = {"uv.lock"}
SECRET = re.compile(
    rb"(sk-[A-Za-z0-9_-]{20,}|ghp_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}|AKIA[0-9A-Z]{16}|"
    rb"-----BEGIN (RSA |EC |OPENSSH )?PRIVATE KEY-----)"
)


def problems(paths: list[str], root: Path) -> list[str]:
    out = []
    for p in paths:
        if p in ALLOWED:
            continue
        name = Path(p).name
        if p.startswith(BLOCKED_DIRS):
            out.append(f"{p}: local-only folder")
        elif name in BLOCKED_NAMES or any(r.match(name) for r in BLOCKED_NAME_PATTERNS):
            out.append(f"{p}: generated review/evaluation artifact")
        elif Path(p).suffix.lower() in BLOCKED_SUFFIXES and not p.startswith(ALLOWED_PREFIXES):
            out.append(f"{p}: image/print/weights/key file type")
        elif name == ".env" or (name.startswith(".env.") and name != ".env.example"):
            out.append(f"{p}: environment/secrets file")
        f = root / p
        if f.is_file():
            size = f.stat().st_size
            if size > MAX_BYTES and p not in LARGE_OK:
                out.append(f"{p}: {size / 1e6:.1f} MB exceeds {MAX_BYTES / 1e6:.0f} MB")
            elif SECRET.search(f.read_bytes()[:MAX_BYTES]):
                out.append(f"{p}: looks like it contains a secret")
    return out


def main() -> int:
    root = Path(subprocess.check_output(["git", "rev-parse", "--show-toplevel"], text=True).strip())
    tracked = subprocess.check_output(["git", "ls-files", "-z"], cwd=root).decode().split("\0")
    found = problems([p for p in tracked if p], root)
    for f in found:
        print(f"BLOCKED {f}", file=sys.stderr)
    print(f"checked {len([p for p in tracked if p])} tracked files: {'FAIL' if found else 'ok'}")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main())

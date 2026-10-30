"""Run record for hybrid evaluations: everything needed to reproduce and audit a result (protocol section 6).

A record ties together: the dataset lock (content hash), the protocol document hash, the git commit and
whether the checkout had changes, the method with its model versions (weight hashes, runtimes), the
processing settings and the versions of the threshold and routing configs, the environment, and the
per-item route, status, output hashes, timings, memory and review outcome.
"""

from __future__ import annotations

import hashlib
import json
import platform
import subprocess
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from kana_engine.lab.evalset.outcomes import ItemRecord
from kana_engine.lab.evalset.sets import environment

PROTOCOL_DOC = Path("docs/research/hybrid_eval_protocol.md")


class ConfigRef(BaseModel):
    name: str  # e.g. "guard-thresholds", "routing-table"
    version: str
    sha256: str


class MethodRef(BaseModel):
    method_id: str  # M0 | M1 | M2 | M3 | REF
    description: str = ""
    adapters: list[dict] = Field(default_factory=list)  # registry dicts incl. weights sha256 and runtime versions
    settings: dict = Field(default_factory=dict)  # limits, threads, enlargement choice, ...
    configs: list[ConfigRef] = Field(default_factory=list)


class ItemRun(ItemRecord):
    source_sha256: str
    outputs: dict[str, str] = Field(default_factory=dict)  # file name -> sha256
    timing_s: dict[str, float] = Field(default_factory=dict)  # per stage
    peak_rss_mb: float | None = None


class EvalRun(BaseModel):
    record_schema: Literal[1] = 1
    run_id: str
    created_utc: str = Field(default_factory=lambda: datetime.now(UTC).isoformat(timespec="seconds"))
    set_kind: Literal["synthetic", "real"]
    set_role: Literal["tuning", "diagnostic", "holdout"]
    set_id: str
    set_lock_sha256: str
    protocol_sha256: str
    git_commit: str
    git_dirty: bool
    method: MethodRef
    environment: dict[str, str]
    items: list[ItemRun]

    def frozen_ok(self) -> list[str]:
        """Conditions a held-out record must meet (protocol section 6)."""
        out = []
        if self.set_role == "holdout" and self.git_dirty:
            out.append("held-out run from a checkout with uncommitted changes")
        if self.set_role == "holdout" and not self.git_commit:
            out.append("held-out run without a git commit")
        if not self.method.configs and self.method.method_id == "M3":
            out.append("hybrid run without threshold/routing config versions")
        return out


def git_state(repo: Path = Path()) -> tuple[str, bool]:
    def g(*a: str) -> str:
        r = subprocess.run(["git", *a], capture_output=True, text=True, check=False, cwd=repo)  # noqa: S607
        return r.stdout.strip() if r.returncode == 0 else ""

    return g("rev-parse", "HEAD"), bool(g("status", "--porcelain"))


def protocol_sha256(path: Path = PROTOCOL_DOC) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def full_environment() -> dict[str, str]:
    return {"python": platform.python_version(), "platform": platform.platform(), **environment()}


def write(run: EvalRun, path: Path) -> None:
    if path.exists():
        raise ValueError(f"{path} exists: run records are never overwritten")
    path.write_text(run.model_dump_json(indent=1) + "\n")


def read(path: Path) -> EvalRun:
    return EvalRun.model_validate(json.loads(path.read_text()))

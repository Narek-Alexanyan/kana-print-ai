"""Dataset manifest (docs/BENCHMARK_PLAN.md §1). Images live outside git; the manifest holds metadata only."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Literal

import yaml
from pydantic import BaseModel, Field, ValidationError

from kana_engine.core.errors import ErrorCode, KanaError

ItemClass = Literal["C1", "C2", "C3", "C4", "C5", "X"]
Consent = Literal["local_only", "hosted_ok", "synthetic"]


class Item(BaseModel):
    id: str = Field(pattern=r"^[a-z0-9][a-z0-9_-]{0,63}$")
    path: str
    item_class: ItemClass = Field(alias="class")
    print_width_mm: float = Field(gt=0, le=3000)
    dpi: float | None = Field(None, gt=0, le=2400)
    garments: list[str] = Field(default_factory=lambda: ["black", "white"])
    consent: Consent = "local_only"
    hosted_providers: list[str] = Field(default_factory=list)
    notes: str = ""

    model_config = {"populate_by_name": True, "extra": "forbid"}


class Defaults(BaseModel):
    dpi: float = Field(300, gt=0, le=2400)
    model_config = {"extra": "forbid"}


class Manifest(BaseModel):
    schema_version: Literal[1] = 1
    defaults: Defaults = Field(default_factory=Defaults)
    items: list[Item]
    model_config = {"extra": "forbid"}


def load_manifest(path: Path) -> tuple[Manifest, str]:
    """Returns the manifest and its SHA-256. Item paths stay relative to the manifest's folder."""
    path = Path(path)
    if not path.is_file():
        raise KanaError(ErrorCode.MANIFEST_INVALID, f"manifest not found: {path}", "manifest")
    raw = path.read_bytes()
    try:
        m = Manifest.model_validate(yaml.safe_load(raw))
    except (yaml.YAMLError, ValidationError) as e:
        raise KanaError(ErrorCode.MANIFEST_INVALID, str(e), "manifest") from e
    ids = [i.id for i in m.items]
    dupes = {i for i in ids if ids.count(i) > 1}
    if dupes:
        raise KanaError(ErrorCode.MANIFEST_INVALID, f"duplicate item ids: {sorted(dupes)}", "manifest")
    return m, hashlib.sha256(raw).hexdigest()


def resolve(manifest_path: Path, item: Item) -> Path:
    return (Path(manifest_path).parent / item.path).resolve()

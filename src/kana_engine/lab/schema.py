"""results.json data model. The committed JSON Schema (schemas/results.schema.json) is generated from it.

These records are also the intended shape of the future jobs/provenance DB rows (ARCHITECTURE_PROPOSAL §3).
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from kana_engine.core.limits import Limits

SCHEMA_VERSION = 1


class ErrorInfo(BaseModel):
    code: str
    message: str
    stage: str = ""
    details: dict[str, str] = Field(default_factory=dict)


class Finding(BaseModel):
    severity: Literal["critical", "warning", "info"]
    code: str
    message: str


class QA(BaseModel):
    status: Literal["PASS", "REVIEW", "FAIL"]
    findings: list[Finding]
    calibrated: bool = Field(False, description="False until thresholds are set from print labels (ADR-08)")


class AdapterRecord(BaseModel):
    id: str
    version: str = ""
    licence: str
    commercial_ok: bool
    runs: str
    source_url: str
    licence_checked_on: str
    weights: str | None = None
    role: str = ""  # upscale | matte | vectorize (empty in results written before T-401)


class OutputFile(BaseModel):
    path: str
    sha256: str
    pixel_sha256: str
    width: int
    height: int
    bytes: int


class Cost(BaseModel):
    usd: float = 0.0
    kind: Literal["none", "estimated", "billed"] = "none"


class PipelineResult(BaseModel):
    pipeline_id: str
    status: Literal["ok", "skipped", "error"]
    error: ErrorInfo | None = None
    adapters: list[AdapterRecord] = Field(default_factory=list)
    params: dict = Field(default_factory=dict)
    notes: list[str] = Field(default_factory=list)
    output: OutputFile | None = None
    qa: QA | None = None
    metrics: dict[str, float | int | str | None] = Field(default_factory=dict)
    assets: dict[str, str] = Field(default_factory=dict, description="report images, relative to run dir")
    timing_s: float | None = None
    peak_rss_mb: float | None = None
    cost: Cost = Field(default_factory=Cost)


class SourceRecord(BaseModel):
    path: str
    sha256: str | None = None
    format: str | None = None
    width: int | None = None
    height: int | None = None
    has_alpha: bool | None = None
    notes: list[str] = Field(default_factory=list)


class TargetRecord(BaseModel):
    width_mm: float
    dpi: float
    width_px: int | None = None
    height_px: int | None = None


class ItemResult(BaseModel):
    item_id: str
    item_class: str
    consent: str
    garments: list[str]
    notes: str = ""
    source: SourceRecord
    target: TargetRecord
    status: Literal["ok", "error"]
    error: ErrorInfo | None = None
    assets: dict[str, str] = Field(default_factory=dict)
    pipelines: list[PipelineResult] = Field(default_factory=list)


class RunResult(BaseModel):
    schema_version: int = SCHEMA_VERSION
    run_id: str
    created_at: str
    tool_version: str
    manifest_path: str
    manifest_sha256: str
    pipelines: list[str]
    limits: Limits
    environment: dict[str, str]
    items: list[ItemResult]

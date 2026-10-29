"""Benchmark run orchestration. The parent process never decodes images; every task runs in a capped subprocess."""

from __future__ import annotations

import contextlib
import json
import logging
import os
import platform
import shutil
import signal
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from importlib import metadata
from pathlib import Path

from kana_engine import __version__
from kana_engine.adapters.registry import require_adapter
from kana_engine.core.errors import SKIP_CODES, ErrorCode, KanaError
from kana_engine.core.limits import Limits
from kana_engine.core.log import fields
from kana_engine.lab.manifest import Item, load_manifest, resolve
from kana_engine.lab.pipelines import PIPELINES
from kana_engine.lab.schema import ErrorInfo, ItemResult, PipelineResult, RunResult, SourceRecord, TargetRecord

log = logging.getLogger(__name__)


def environment() -> dict[str, str]:
    env = {"python": platform.python_version(), "platform": platform.platform(), "kana_engine": __version__}
    for pkg in ("numpy", "opencv-python-headless", "pyvips", "pyvips-binary", "torch", "spandrel", "onnxruntime"):
        with contextlib.suppress(metadata.PackageNotFoundError):
            env[pkg] = metadata.version(pkg)
    try:
        import pyvips

        env["libvips"] = f"{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}"
    except Exception:  # version probe only; never fail a run over it
        env["libvips"] = "unknown"
    return env


def _worker_env(limits: Limits) -> dict[str, str]:
    env = dict(os.environ)
    n = str(max(1, limits.threads))
    env.update(
        {
            "MALLOC_ARENA_MAX": "2",  # keeps virtual size sane under RLIMIT_AS with many threads
            "OMP_NUM_THREADS": n,
            "MKL_NUM_THREADS": n,
            "OPENBLAS_NUM_THREADS": n,
            "VIPS_CONCURRENCY": n,
            "PYTHONHASHSEED": "0",
        }
    )
    return env


def _run_task(task: dict, task_dir: Path, name: str, limits: Limits, python: str = sys.executable) -> dict:
    """Run one task in a subprocess. Returns {"ok", "data"|"error", "timing_s", "peak_rss_mb"}."""
    task_dir.mkdir(parents=True, exist_ok=True)
    tpath, rpath = task_dir / f"{name}.task.json", task_dir / f"{name}.result.json"
    tpath.write_text(json.dumps(task, indent=1))
    rpath.unlink(missing_ok=True)
    try:
        proc = subprocess.run(
            [python, "-m", "kana_engine.lab.worker", str(tpath), str(rpath)],
            env=_worker_env(limits),
            capture_output=True,
            text=True,
            timeout=limits.timeout_s,
        )
    except subprocess.TimeoutExpired:
        return {
            "ok": False,
            "error": {
                "code": ErrorCode.TIMEOUT.value,
                "stage": "",
                "details": {},
                "message": f"task exceeded {limits.timeout_s} s",
            },
        }
    if rpath.is_file():
        return json.loads(rpath.read_text())
    rc = proc.returncode
    sig = f" (signal {signal.Signals(-rc).name})" if rc < 0 else ""
    tail = (proc.stderr or "")[-1500:]
    from kana_engine.lab.worker import is_memory_message

    code = ErrorCode.MEMORY_LIMIT if is_memory_message(tail) else ErrorCode.WORKER_CRASHED
    hint = ""
    if code is ErrorCode.WORKER_CRASHED and rc in (-signal.SIGSEGV, -signal.SIGKILL, -signal.SIGABRT):
        hint = f"; native crash, often an allocation failure under the {limits.mem_limit_mb} MB cap"
    return {
        "ok": False,
        "error": {
            "code": code.value,
            "stage": "",
            "message": f"worker exited {rc}{sig}{hint}",
            "details": {"stderr_tail": tail},
        },
    }


def _discard_outputs(out_dir: Path) -> None:
    """A failed pipeline task must leave no files (partial output, thumbnails), whatever killed it."""
    if out_dir.is_dir():
        shutil.rmtree(out_dir)


def run_task(task: dict, task_dir: Path, name: str, limits: Limits, python: str = sys.executable) -> dict:
    """Run one task in a capped subprocess and log its outcome."""
    t0 = time.monotonic()
    res = _run_task(task, task_dir, name, limits, python)
    if not res["ok"] and task.get("kind") == "pipeline":
        _discard_outputs(Path(task["out_dir"]))
    f = fields(task=f"{task_dir.name}/{name}", ok=res["ok"], wall_s=round(time.monotonic() - t0, 2))
    if res["ok"]:
        log.info("task finished", extra=f)
    else:
        f["fields"].update(code=res["error"]["code"], message=res["error"]["message"])
        log.warning("task failed", extra=f)
    return res


def _run_item(
    item: Item,
    manifest_path: Path,
    dpi_default: float,
    pipelines: list[str],
    run_dir: Path,
    limits: Limits,
    models_dir: Path,
    allow_nc: bool,
    matte_model: str | None = None,
) -> ItemResult:
    dpi = item.dpi or dpi_default
    src = resolve(manifest_path, item)
    item_dir = run_dir / "items" / item.id
    item_dir.mkdir(parents=True, exist_ok=True)
    tasks_dir = run_dir / "tasks" / item.id
    res = ItemResult(
        item_id=item.id,
        item_class=item.item_class,
        consent=item.consent,
        garments=item.garments,
        notes=item.notes,
        source=SourceRecord(path=item.path),
        target=TargetRecord(width_mm=item.print_width_mm, dpi=dpi),
        status="ok",
    )
    sr = run_task(
        {
            "kind": "source",
            "src": str(src),
            "width_mm": item.print_width_mm,
            "dpi": dpi,
            "item_dir": str(item_dir),
            "limits": limits.model_dump(),
        },
        tasks_dir,
        "source",
        limits,
    )
    if not sr["ok"]:
        res.status, res.error = "error", ErrorInfo(**sr["error"])
        return res
    d = sr["data"]
    res.source = SourceRecord(path=item.path, **d["source"])
    res.target.width_px, res.target.height_px = d["target"]["width_px"], d["target"]["height_px"]
    res.assets = {k: f"items/{item.id}/{v}" for k, v in d["assets"].items()}

    for pid in pipelines:
        pr = run_task(
            {
                "kind": "pipeline",
                "pipeline_id": pid,
                "src": str(src),
                "out_dir": str(item_dir / pid),
                "width_px": res.target.width_px,
                "height_px": res.target.height_px,
                "dpi": dpi,
                "item_class": item.item_class,
                "models_dir": str(models_dir),
                "allow_non_commercial": allow_nc,
                "matte_model": matte_model,
                "src_has_alpha": res.source.has_alpha,
                "border_clear": d["border_clear"],
                "detail_center": d["detail_center"],
                "limits": limits.model_dump(),
            },
            tasks_dir,
            pid,
            limits,
        )
        base = {"pipeline_id": pid, "timing_s": pr.get("timing_s"), "peak_rss_mb": pr.get("peak_rss_mb")}
        if pr["ok"]:
            data = pr["data"]
            data["output"]["path"] = f"items/{item.id}/{data['assets']['output']}"
            data["assets"] = {k: f"items/{item.id}/{v}" for k, v in data["assets"].items()}
            p = PipelineResult.model_validate({**base, "status": "ok", **data})
        else:
            err = ErrorInfo(**pr["error"])
            status = "skipped" if err.code in {c.value for c in SKIP_CODES} else "error"
            p = PipelineResult.model_validate({**base, "status": status, "error": err.model_dump()})
        res.pipelines.append(p)
    return res


def run(
    manifest_path: Path,
    pipelines: list[str],
    out_root: Path,
    limits: Limits,
    models_dir: Path,
    jobs: int = 1,
    run_id: str | None = None,
    allow_non_commercial: bool = False,
    matte_model: str | None = None,
) -> tuple[RunResult, Path]:
    unknown = [p for p in pipelines if p not in PIPELINES]
    if unknown:
        raise KanaError(ErrorCode.MANIFEST_INVALID, f"unknown pipelines {unknown}; available: {sorted(PIPELINES)}")
    if matte_model is not None:
        require_adapter(matte_model, allow_non_commercial, role="matte")  # unknown id or wrong role: fail early
    manifest_path = Path(manifest_path).resolve()
    manifest, msha = load_manifest(manifest_path)
    now = datetime.now(UTC)
    run_id = run_id or f"{now:%Y%m%dT%H%M%SZ}-{msha[:8]}"
    run_dir = Path(out_root) / run_id
    if run_dir.exists():
        raise KanaError(ErrorCode.MANIFEST_INVALID, f"run directory already exists: {run_dir}")
    run_dir.mkdir(parents=True)
    log.info("run started", extra=fields(run_id=run_id, items=len(manifest.items), pipelines=pipelines, jobs=jobs))

    def one(item: Item) -> ItemResult:
        return _run_item(
            item,
            manifest_path,
            manifest.defaults.dpi,
            pipelines,
            run_dir,
            limits,
            Path(models_dir).resolve(),
            allow_non_commercial,
            matte_model,
        )

    with ThreadPoolExecutor(max_workers=max(1, jobs)) as ex:
        items = list(ex.map(one, manifest.items))

    result = RunResult(
        run_id=run_id,
        created_at=now.isoformat(),
        tool_version=__version__,
        manifest_path=str(manifest_path),
        manifest_sha256=msha,
        pipelines=pipelines,
        limits=limits,
        environment=environment(),
        items=items,
    )
    (run_dir / "results.json").write_text(result.model_dump_json(indent=2))
    from kana_engine.lab.report import write_report

    write_report(result, run_dir / "report.html")
    log.info("run finished", extra=fields(run_id=run_id, run_dir=str(run_dir)))
    return result, run_dir

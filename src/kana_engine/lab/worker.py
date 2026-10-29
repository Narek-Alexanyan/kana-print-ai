"""Isolated task runner: `python -m kana_engine.lab.worker task.json result.json`.

One task per process. The address-space limit is applied *before* heavy imports, so a runaway decode
or model fails this task only. A result file is always written unless the process is killed outright.
"""

from __future__ import annotations

import json
import resource
import sys
import time
import traceback
from pathlib import Path

MEMORY_HINTS = (
    "out of memory",
    "unable to allocate",
    "cannot allocate",
    "failed to map segment",
    "memoryerror",
    "failed to allocate",
    "bad_alloc",
)


def is_memory_message(msg: str) -> bool:
    m = msg.lower()
    return any(h in m for h in MEMORY_HINTS)


def _peak_rss_mb() -> float | None:
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1]) / 1024
    except OSError:
        pass
    return None


def _apply_limits(mem_mb: int) -> None:
    lim = mem_mb * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (lim, lim))


def _handle(task: dict) -> dict:
    from kana_engine.core.errors import ErrorCode, KanaError
    from kana_engine.core.ingest import configure_vips
    from kana_engine.core.limits import Limits

    limits = Limits.model_validate(task["limits"])
    configure_vips(limits.threads)
    if task["kind"] == "source":
        return _source_task(task, limits)
    if task["kind"] == "pipeline":
        return _pipeline_task(task, limits)
    if task["kind"] == "matte":
        return _matte_task(task, limits)
    raise KanaError(ErrorCode.INTERNAL, f"unknown task kind {task['kind']}")


def _source_task(task: dict, limits) -> dict:
    from kana_engine import qa
    from kana_engine.core import imageops as io
    from kana_engine.core.ingest import inspect_source, load_srgb

    src = Path(task["src"])
    info = inspect_source(src, limits)
    tw, th = io.target_size(info.width, info.height, task["width_mm"], task["dpi"])
    img, notes = load_srgb(src)
    cw, ch = qa.compare_size(img.width, img.height)
    rgba = io.rgba_numpy(img if cw == img.width else io.resize_exact(img, cw, ch))
    thumb = Path(task["item_dir"]) / "source_thumb.png"
    io.thumbnail(src, thumb)
    return {
        "source": {
            "sha256": info.sha256,
            "format": info.format,
            "width": info.width,
            "height": info.height,
            "has_alpha": info.has_alpha,
            "notes": notes,
        },
        "target": {"width_px": tw, "height_px": th},
        "border_clear": qa.border_clear(rgba) if info.has_alpha else False,
        "detail_center": list(qa.pick_detail_center(rgba)),
        "assets": {"source_thumb": thumb.name},
    }


def _matte_task(task: dict, limits) -> dict:
    """Background removal in its own capped process: only onnxruntime, no torch (P2 runs it after SR)."""
    import numpy as np
    import pyvips

    from kana_engine.core import imageops as io
    from kana_engine.matte import load_matter, matte_opaque

    matter = load_matter(task["matte_model"], Path(task["models_dir"]), task["allow_non_commercial"])
    rgb = np.ascontiguousarray(io.to_numpy(pyvips.Image.new_from_file(task["rgb"], access="sequential"))[..., :3])
    res = matte_opaque(rgb, matter, threads=limits.threads)
    del rgb
    pyvips.Image.new_from_array(res.alpha).pngsave(task["alpha_out"], compression=1)
    timing = {k: round(v, 3) for k, v in getattr(matter, "last_timing", {}).items()}
    timing["rules_s"] = round(res.rules_s, 3)
    return {
        "adapter": matter.info.to_dict(matter.version()),
        "notes": res.notes(),
        "findings": res.findings,
        "review": res.review(),
        "timing": timing,
    }


def _pipeline_task(task: dict, limits) -> dict:
    from kana_engine import qa
    from kana_engine.core import imageops as io
    from kana_engine.core.errors import ErrorCode, KanaError
    from kana_engine.core.ingest import sha256_file
    from kana_engine.lab.pipelines import RUNNERS

    src, out_dir = Path(task["src"]), Path(task["out_dir"])
    out_dir.mkdir(parents=True, exist_ok=True)
    out = out_dir / "output.png"
    tw, th, dpi = task["width_px"], task["height_px"], task["dpi"]
    t0 = time.perf_counter()
    try:
        outcome = RUNNERS[task["pipeline_id"]](
            src,
            out,
            tw,
            th,
            dpi,
            limits,
            item_class=task["item_class"],
            models_dir=Path(task["models_dir"]),
            allow_non_commercial=task["allow_non_commercial"],
            matte_model=task.get("matte_model"),
        )
    except BaseException:
        out.unlink(missing_ok=True)  # never leave partial outputs
        raise
    t_proc = time.perf_counter() - t0

    import pyvips

    o_img = pyvips.Image.new_from_file(str(out), access="sequential")
    pix = io.rgba_numpy(o_img) if o_img.width * o_img.height <= 60_000_000 else None
    output = {
        "path": str(out),
        "sha256": sha256_file(out),
        "pixel_sha256": io.pixel_sha256(pix) if pix is not None else "",
        "width": o_img.width,
        "height": o_img.height,
        "bytes": out.stat().st_size,
    }
    del pix

    try:
        findings = qa.l1_checks(out, tw, th, dpi, task["src_has_alpha"], task["border_clear"]) + outcome.findings
        s, o, cinfo = qa.load_compare_pair(src, out)
        metrics = qa.fidelity_metrics(s, o)
        del s, o
        metrics.update(cinfo)
        metrics.update(qa.alpha_health(out, dpi))
        io.thumbnail(out, out_dir / "thumb.png")
        qa.detail_crops(src, out, tuple(task["detail_center"]), out_dir / "detail_src.png", out_dir / "detail.png")
    except (KanaError, MemoryError):
        raise
    except Exception as e:
        raise KanaError(ErrorCode.INTERNAL, f"QA failed: {e}", "qa") from e
    metrics["process_seconds"] = round(t_proc, 3)
    rel = lambda p: str(Path(out_dir.name) / p)  # noqa: E731  (relative to item dir)
    return {
        "adapters": outcome.adapters,
        "params": outcome.params,
        "notes": outcome.notes,
        "output": output,
        "qa": {"status": qa.status_from(findings), "findings": findings, "calibrated": False},
        "metrics": metrics,
        "assets": {
            "thumb": rel("thumb.png"),
            "detail": rel("detail.png"),
            "detail_src": rel("detail_src.png"),
            "output": rel("output.png"),
            **{k: rel(v) for k, v in outcome.files.items()},
        },
    }


def main(argv: list[str]) -> int:
    task_path, result_path = Path(argv[1]), Path(argv[2])
    task = json.loads(task_path.read_text())
    _apply_limits(int(task["limits"]["mem_limit_mb"]))
    t0 = time.perf_counter()
    result: dict
    try:
        result = {"ok": True, "data": _handle(task)}
    except MemoryError as e:
        result = {
            "ok": False,
            "error": {
                "code": "MEMORY_LIMIT",
                "stage": "",
                "details": {"detail": str(e)[:300]},
                "message": f"exceeded {task['limits']['mem_limit_mb']} MB address-space cap",
            },
        }
    except BaseException as e:
        from kana_engine.core.errors import KanaError

        if isinstance(e, KanaError):
            err = e.to_dict()
        else:
            msg = " ".join(str(e).split())[:400]
            code = "MEMORY_LIMIT" if is_memory_message(msg) else "INTERNAL"
            err = {
                "code": code,
                "message": msg or type(e).__name__,
                "stage": "",
                "details": {"traceback": traceback.format_exc()[-1500:]},
            }
        result = {"ok": False, "error": err}
    result["timing_s"] = round(time.perf_counter() - t0, 3)
    result["peak_rss_mb"] = _peak_rss_mb()
    tmp = result_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(result))
    tmp.replace(result_path)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

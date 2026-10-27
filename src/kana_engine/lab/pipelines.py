"""Benchmark pipelines (docs/BENCHMARK_PLAN.md §2). M1 ships the local ones: P0 and P2."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyvips

from kana_engine.adapters.realesrgan import runtime_versions, sr_runtime_available, upscale4x
from kana_engine.adapters.registry import ADAPTERS, MODEL_WEIGHTS, require_adapter, weights_path
from kana_engine.core import imageops as io
from kana_engine.core.errors import ErrorCode, KanaError
from kana_engine.core.ingest import load_srgb
from kana_engine.core.limits import Limits


@dataclass
class Outcome:
    adapters: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True)
class PipelineDef:
    id: str
    title: str
    description: str


PIPELINES: dict[str, PipelineDef] = {
    p.id: p
    for p in [
        PipelineDef(
            "p0",
            "P0 Lanczos baseline",
            "Original resampled to target size with Lanczos3 (premultiplied alpha). The quality floor.",
        ),
        PipelineDef(
            "p2",
            "P2 Real-ESRGAN (class-routed)",
            "Real-ESRGAN 4x (anime_6B for C1/C4, x4plus otherwise) on RGB, then Lanczos to exact target; "
            "alpha resampled with Lanczos; hidden RGB bled from nearest visible pixel first.",
        ),
    ]
}

SR_MODEL_BY_CLASS = {"C1": "realesrgan-x4plus-anime-6b", "C4": "realesrgan-x4plus-anime-6b"}
DEFAULT_SR_MODEL = "realesrgan-x4plus"


def _vips_version() -> str:
    return f"libvips-{pyvips.version(0)}.{pyvips.version(1)}.{pyvips.version(2)}"


def _check_output_pixels(w: int, h: int, limits: Limits, what: str) -> None:
    if w * h > limits.max_output_pixels:
        raise KanaError(
            ErrorCode.OUTPUT_TOO_MANY_PIXELS,
            f"{what} {w}x{h} = {w * h / 1e6:.0f} MP exceeds limit {limits.max_output_pixels / 1e6:.0f} MP",
            "plan",
        )


def _resize_band(band: pyvips.Image, w: int, h: int) -> pyvips.Image:
    x = band.cast("float").resize(w / band.width, vscale=h / band.height, kernel="lanczos3")
    if x.width != w or x.height != h:
        x = x.gravity("centre", w, h, extend="copy")
    return x.rint().cast("uchar")


def run_p0(src: Path, out: Path, tw: int, th: int, dpi: float, limits: Limits, **_) -> Outcome:
    o = Outcome(params={"kernel": "lanczos3", "alpha": "premultiplied"})
    o.adapters.append(ADAPTERS["lanczos3"].to_dict(_vips_version()))
    _check_output_pixels(tw, th, limits, "target")
    img, notes = load_srgb(src)
    o.notes += notes
    if img.hasalpha():
        o.adapters.append(ADAPTERS["keep-alpha"].to_dict())
    io.save_png(io.resize_exact(img, tw, th), out, dpi)
    return o


def run_p2(
    src: Path,
    out: Path,
    tw: int,
    th: int,
    dpi: float,
    limits: Limits,
    *,
    item_class: str,
    models_dir: Path,
    allow_non_commercial: bool = False,
    **_,
) -> Outcome:
    model_id = SR_MODEL_BY_CLASS.get(item_class, DEFAULT_SR_MODEL)
    info = require_adapter(model_id, allow_non_commercial)
    if not sr_runtime_available():
        raise KanaError(
            ErrorCode.ADAPTER_UNAVAILABLE, 'torch/spandrel not installed (pip install -e ".[sr]")', "enhance"
        )
    if info.weights is None:
        raise KanaError(ErrorCode.INTERNAL, f"{model_id} has no registered weights", "enhance")
    wpath = weights_path(models_dir, info.weights)
    if not wpath.is_file():
        raise KanaError(
            ErrorCode.ADAPTER_UNAVAILABLE, f"weights missing: run `kana-lab models fetch {info.weights}`", "enhance"
        )
    _check_output_pixels(tw, th, limits, "target")

    img, notes = load_srgb(src)
    o = Outcome(notes=notes, params={"model": model_id, "routing": f"class {item_class}", "tile": 192, "overlap": 16})
    scale = tw / img.width
    if scale <= 1.0:
        o.notes.append("super-resolution skipped: target is not larger than source (Lanczos only)")
        o.adapters.append(ADAPTERS["lanczos3"].to_dict(_vips_version()))
        io.save_png(io.resize_exact(img, tw, th), out, dpi)
        return o

    src_px = img.width * img.height
    if src_px > limits.max_sr_input_pixels:
        raise KanaError(
            ErrorCode.INPUT_TOO_MANY_PIXELS,
            f"{src_px / 1e6:.1f} MP source exceeds SR input limit {limits.max_sr_input_pixels / 1e6:.0f} MP",
            "enhance",
        )
    _check_output_pixels(img.width * 4, img.height * 4, limits, "4x intermediate")

    o.adapters.append(info.to_dict(_sr_version(info.weights)))
    o.adapters.append(ADAPTERS["lanczos3"].to_dict(_vips_version()))
    has_alpha = img.hasalpha()
    arr = io.to_numpy(img)  # decode once (source is opened sequentially)
    rgb = np.ascontiguousarray(arr[:, :, :3])
    if has_alpha:
        alpha = np.ascontiguousarray(arr[:, :, 3])
        rgb = io.bleed_rgb(rgb, alpha)
        o.adapters.append(ADAPTERS["keep-alpha"].to_dict())
    del arr
    up = upscale4x(rgb, wpath, threads=limits.threads)
    del rgb
    res = io.resize_exact(io.from_numpy(up), tw, th)
    if has_alpha:
        a = _resize_band(pyvips.Image.new_from_array(alpha), tw, th)
        res = res.bandjoin(a).copy(interpretation="srgb")
    io.save_png(res, out, dpi)
    o.notes.append(f"scale needed {scale:.2f}x; model 4x then Lanczos to target")
    return o


def _sr_version(weights_key: str) -> str:
    rt = " ".join(f"{k}-{v}" for k, v in runtime_versions().items())
    return f"weights-sha256:{MODEL_WEIGHTS[weights_key].sha256[:12]} {rt}"


RUNNERS = {"p0": run_p0, "p2": run_p2}

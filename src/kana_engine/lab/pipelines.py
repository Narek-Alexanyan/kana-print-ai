"""Benchmark pipelines (docs/BENCHMARK_PLAN.md §2). M1 ships the local ones: P0 and P2."""

from __future__ import annotations

import shutil
from dataclasses import dataclass, field
from pathlib import Path

import numpy as np
import pyvips

from kana_engine.adapters.protocols import Upscaler
from kana_engine.adapters.realesrgan import RealESRGAN
from kana_engine.adapters.registry import ADAPTERS
from kana_engine.core import imageops as io
from kana_engine.core.errors import ErrorCode, KanaError
from kana_engine.core.ingest import load_srgb
from kana_engine.core.limits import Limits
from kana_engine.matte import load_matter


@dataclass
class Outcome:
    adapters: list[dict] = field(default_factory=list)
    params: dict = field(default_factory=dict)
    notes: list[str] = field(default_factory=list)
    findings: list[dict] = field(default_factory=list)  # QA findings raised while processing (kana_engine.qa format)
    files: dict[str, str] = field(default_factory=dict)  # extra files kept for review: asset name -> file name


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
            "P2 Real-ESRGAN + BiRefNet (class-routed)",
            "Real-ESRGAN 4x (anime_6B for C1/C4, x4plus otherwise) on RGB, then Lanczos to exact target; "
            "alpha resampled with Lanczos; hidden RGB bled from nearest visible pixel first. "
            "Sources without transparency get an alpha from BiRefNet-general plus the artwork-protection rules "
            "(kana_engine.matte) first; sources with transparency keep it.",
        ),
    ]
}

SR_MODEL_BY_CLASS = {"C1": "realesrgan-x4plus-anime-6b", "C4": "realesrgan-x4plus-anime-6b"}
DEFAULT_SR_MODEL = "realesrgan-x4plus"
# EXPERIMENTAL background removal for opaque sources (docs/research/birefnet_t402.md). Off unless requested:
# `kana-lab run --matte` (this default) or `--matte-model <id>`. Without it, P2 is unchanged.
# PROVISIONAL default: the 512 export is the only BiRefNet variant that fits the 4 GB task cap (full 1024:
# ~8.2 GB peak, tiny: ~7.0 GB). birefnet-matting is not used: on graphics it leaves background blobs.
DEFAULT_MATTE_MODEL = "birefnet-general-512"
PREVIEW_MAX_SIDE = 2048  # review previews on black and white are scaled to fit this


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


def _matte_at_target(
    rgb_img: pyvips.Image,
    matte_id: str,
    out: Path,
    limits: Limits,
    o: Outcome,
    models_dir: Path,
    allow_non_commercial: bool,
) -> pyvips.Image:
    """Give the final-size opaque RGB an alpha (model + kana_engine.matte rules). Returns RGBA.

    Kept next to output.png for review: matte_alpha.png (the alpha used), matte_preview_black.png and
    matte_preview_white.png (the result over black / white, scaled to PREVIEW_MAX_SIDE) and matte_review.json
    (model, flags, counts, timings). The source file is only read.

    The matte runs on the pixels that will be printed (after super-resolution), so the alpha matches them and
    JPEG noise from the source has already been cleaned. It runs as its own capped task (onnxruntime only):
    in the same process as torch, BiRefNet-512 exceeded the 4 GB address-space cap. Above the matte pixel
    limit it runs on a copy scaled down to the limit and the alpha is scaled back up with Lanczos.
    """
    import json
    import time

    from kana_engine.lab.runner import run_task  # runner imports this module

    t_stage = time.perf_counter()
    full = np.ascontiguousarray(io.to_numpy(rgb_img)[:, :, :3])  # computed once
    h, w = full.shape[:2]
    work = io.from_numpy(full)
    if w * h > limits.max_matte_input_pixels:
        f = (limits.max_matte_input_pixels / (w * h)) ** 0.5
        work = io.resize_exact(work, max(1, int(w * f)), max(1, int(h * f)))
        o.notes.append(f"matte ran at {work.width}x{work.height} (limit {limits.max_matte_input_pixels / 1e6:.0f} MP)")
    tmp = out.parent / "matte_tmp"
    tmp.mkdir(parents=True, exist_ok=True)
    try:
        work.pngsave(str(tmp / "rgb.png"), compression=1)
        r = run_task(
            {
                "kind": "matte",
                "rgb": str(tmp / "rgb.png"),
                "alpha_out": str(tmp / "alpha.png"),
                "matte_model": matte_id,
                "models_dir": str(models_dir),
                "allow_non_commercial": allow_non_commercial,
                "limits": limits.model_dump(),
            },
            tmp,
            "matte",
            limits,
        )
        if not r["ok"]:
            e = r["error"]
            raise KanaError(ErrorCode(e["code"]), f"matte task: {e['message']}", e.get("stage") or "matte")
        a = pyvips.Image.new_from_file(str(tmp / "alpha.png")).copy_memory()
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    d = r["data"]
    o.adapters.append(d["adapter"])
    o.notes += d["notes"]
    o.findings += d["findings"]
    if (a.width, a.height) != (w, h):
        a = _resize_band(a, w, h)
    rgba = io.from_numpy(full).bandjoin(a).copy(interpretation="srgb")

    # Review files. The alpha is written as used in output.png; previews are composited over black/white.
    a.pngsave(str(out.parent / "matte_alpha.png"), compression=6)
    f = min(1.0, PREVIEW_MAX_SIDE / max(w, h))
    small = rgba if f >= 1.0 else rgba.resize(f, kernel="lanczos3")
    for name, colour in (("black", [0, 0, 0]), ("white", [255, 255, 255])):
        small.flatten(background=colour).cast("uchar").pngsave(str(out.parent / f"matte_preview_{name}.png"))
        o.files[f"matte_preview_{name}"] = f"matte_preview_{name}.png"
    o.files["matte_alpha"] = "matte_alpha.png"
    stage_s = time.perf_counter() - t_stage
    timing = {
        **d["timing"],  # session_load_s, inference_s (network only), refine_s, rules_s: inside the matte task
        "matte_task_s": r.get("timing_s"),  # whole matte task process (load, decode, model, rules, write)
        "matte_stage_s": round(stage_s, 3),  # P2 side: PNG hand-off + task + previews
    }
    review = {
        "model": matte_id,
        "adapter": d["adapter"],
        "matte_size": [int(work.width), int(work.height)],
        "output_size": [w, h],
        "timing": timing,
        "matte_task_peak_rss_mb": r.get("peak_rss_mb"),
        **d["review"],
    }
    (out.parent / "matte_review.json").write_text(json.dumps(review, indent=1))
    o.files["matte_review"] = "matte_review.json"
    o.params["matte_timing"] = timing
    o.params["matte_task_peak_rss_mb"] = r.get("peak_rss_mb")
    return rgba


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
    matte_model: str | None = None,
    **_,
) -> Outcome:
    model_id = SR_MODEL_BY_CLASS.get(item_class, DEFAULT_SR_MODEL)
    upscaler: Upscaler = RealESRGAN.load(model_id, models_dir, allow_non_commercial)
    _check_output_pixels(tw, th, limits, "target")

    img, notes = load_srgb(src)
    has_alpha = img.hasalpha()
    # Background removal only when the run asked for it (matte_model set) and the source has no alpha.
    needs_matte = matte_model is not None and not has_alpha
    if needs_matte:  # cheap check (licence, runtime, weights) so a missing model skips P2 before SR runs
        assert matte_model is not None
        load_matter(matte_model, models_dir, allow_non_commercial)
    o = Outcome(
        notes=notes,
        params={
            "model": model_id,
            "routing": f"class {item_class}",
            "tile": RealESRGAN.tile,
            "overlap": RealESRGAN.overlap,
        },
    )
    if matte_model is not None:
        o.params["matte"] = matte_model if needs_matte else "keep-alpha (source has transparency)"
    matte_id = matte_model or DEFAULT_MATTE_MODEL
    scale = tw / img.width
    if scale <= 1.0:
        o.notes.append("super-resolution skipped: target is not larger than source (Lanczos only)")
        o.adapters.append(ADAPTERS["lanczos3"].to_dict(_vips_version()))
        res = io.resize_exact(img, tw, th)
        if needs_matte:
            res = _matte_at_target(res, matte_id, out, limits, o, models_dir, allow_non_commercial)
        io.save_png(res, out, dpi)
        return o

    src_px = img.width * img.height
    if src_px > limits.max_sr_input_pixels:
        raise KanaError(
            ErrorCode.INPUT_TOO_MANY_PIXELS,
            f"{src_px / 1e6:.1f} MP source exceeds SR input limit {limits.max_sr_input_pixels / 1e6:.0f} MP",
            "enhance",
        )
    s = upscaler.scale
    _check_output_pixels(img.width * s, img.height * s, limits, f"{s}x intermediate")

    o.adapters.append(upscaler.info.to_dict(upscaler.version()))
    o.adapters.append(ADAPTERS["lanczos3"].to_dict(_vips_version()))
    arr = io.to_numpy(img)  # decode once (source is opened sequentially)
    rgb = np.ascontiguousarray(arr[:, :, :3])
    if has_alpha:
        alpha = np.ascontiguousarray(arr[:, :, 3])
        rgb = io.bleed_rgb(rgb, alpha)
        o.adapters.append(ADAPTERS["keep-alpha"].to_dict())
    del arr
    up = upscaler.upscale(rgb, threads=limits.threads)
    del rgb
    res = io.resize_exact(io.from_numpy(up), tw, th)
    if has_alpha:
        a = _resize_band(pyvips.Image.new_from_array(alpha), tw, th)
        res = res.bandjoin(a).copy(interpretation="srgb")
    elif needs_matte:
        res = _matte_at_target(res, matte_id, out, limits, o, models_dir, allow_non_commercial)
    io.save_png(res, out, dpi)
    o.notes.append(f"scale needed {scale:.2f}x; model {s}x then Lanczos to target")
    return o


RUNNERS = {"p0": run_p0, "p2": run_p2}

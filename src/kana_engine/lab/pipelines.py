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
# Background removal for opaque sources (docs/research/birefnet_t402.md). PROVISIONAL default: the 512 export
# is the only BiRefNet variant that fits the 4 GB task cap (full 1024: ~8.2 GB peak, tiny: ~7.0 GB). Override
# per run with `kana-lab run --matte-model birefnet-general --mem-limit-mb 10240`. birefnet-matting is not
# routed: on graphics it leaves background blobs (logo IoU 0.25).
MATTE_MODEL_BY_CLASS: dict[str, str] = {}
DEFAULT_MATTE_MODEL = "birefnet-general-512"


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

    The matte runs on the pixels that will be printed (after super-resolution), so the alpha matches them and
    JPEG noise from the source has already been cleaned. It runs as its own capped task (onnxruntime only):
    in the same process as torch, BiRefNet-512 exceeded the 4 GB address-space cap. Above the matte pixel
    limit it runs on a copy scaled down to the limit and the alpha is scaled back up with Lanczos.
    """
    from kana_engine.lab.runner import run_task  # runner imports this module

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
    o.params["matte_peak_rss_mb"] = r.get("peak_rss_mb")
    o.params["matte_seconds"] = r.get("timing_s")
    if (a.width, a.height) != (w, h):
        a = _resize_band(a, w, h)
    return io.from_numpy(full).bandjoin(a).copy(interpretation="srgb")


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
    matte_id = matte_model or MATTE_MODEL_BY_CLASS.get(item_class, DEFAULT_MATTE_MODEL)
    needs_matte = not has_alpha
    if needs_matte:  # cheap check (licence, runtime, weights) so a missing model skips P2 before SR runs
        load_matter(matte_id, models_dir, allow_non_commercial)
    o = Outcome(
        notes=notes,
        params={
            "model": model_id,
            "routing": f"class {item_class}",
            "tile": RealESRGAN.tile,
            "overlap": RealESRGAN.overlap,
            "matte": matte_id if needs_matte else "keep-alpha",
            "matte_routing": "run option" if matte_model else f"class {item_class}",
        },
    )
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

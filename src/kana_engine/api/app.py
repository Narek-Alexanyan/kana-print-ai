"""FastAPI app for the investor demo (T-415, ADR-18). EXPERIMENTAL; local or private use only.

There are no accounts and no payments. Each upload is a job with a random id; files live in `KANA_DEMO_DIR`
(default `runs/demo-jobs`, git-ignored) and are deleted after `KANA_DEMO_TTL_HOURS` (default 24). Jobs run in a
small thread pool. TIFF + W1 needs the shop's CMYK profile, read from the reference TIFF in `KANA_ICC_FROM`;
without it, TIFF downloads answer 503.

    uvicorn kana_engine.api.app:app --port 8000
"""

from __future__ import annotations

import json
import os
import secrets
import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Annotated, Literal

import numpy as np
import pyvips
from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field

from kana_engine import pipeline
from kana_engine.core.errors import KanaError
from kana_engine.core.imageops import rgba_numpy
from kana_engine.core.ingest import inspect_source, load_srgb
from kana_engine.core.limits import Limits

ROOT = Path(os.environ.get("KANA_DEMO_DIR", "runs/demo-jobs"))
TTL_S = float(os.environ.get("KANA_DEMO_TTL_HOURS", "24")) * 3600
ICC_FROM = os.environ.get("KANA_ICC_FROM", "dataset/reference/Kenzo dem 10x6 3 hat.tif")
MAX_UPLOAD = 40 * 1024 * 1024
PREVIEW_SIDE = 1600
FILES = {"before.png", "after.png", "result.png", "result.svg"}

app = FastAPI(title="KANA Print AI — demo engine", version="0.1.0")
_pool = ThreadPoolExecutor(max_workers=int(os.environ.get("KANA_DEMO_WORKERS", "2")))
_lock = threading.Lock()


class Options(BaseModel):
    width_mm: float = Field(ge=5, le=2000)
    enhance: bool = True
    remove_background: bool = True
    enclosed: Literal["keep", "transparent"] = "keep"
    outline_mm: float = Field(default=0.0, ge=0, le=5)


def _jdir(job_id: str) -> Path:
    if not job_id.isalnum() or len(job_id) != 24:
        raise HTTPException(404, "unknown job")
    return ROOT / job_id


def _write_state(d: Path, state: dict) -> None:
    tmp = d / "state.json.tmp"
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(d / "state.json")


def _read_state(d: Path) -> dict:
    p = d / "state.json"
    if not p.is_file():
        raise HTTPException(404, "unknown job")
    return json.loads(p.read_text(encoding="utf-8"))


def _cleanup() -> None:
    if not ROOT.is_dir():
        return
    now = time.time()
    for d in ROOT.iterdir():
        if d.is_dir() and now - d.stat().st_mtime > TTL_S:
            shutil.rmtree(d, ignore_errors=True)


def _preview(rgba: np.ndarray, path: Path) -> None:
    im = pyvips.Image.new_from_array(np.ascontiguousarray(rgba)).copy(interpretation="srgb")
    im.thumbnail_image(PREVIEW_SIDE, height=PREVIEW_SIDE, size="down").pngsave(str(path), compression=6)


def _run(job_id: str) -> None:
    d = ROOT / job_id
    state = _read_state(d)
    state.update(status="running", started=time.time())
    _write_state(d, state)
    try:
        src = d / state["source"]
        img, notes = load_srgb(src)
        arr = (
            rgba_numpy(img)
            if img.hasalpha()
            else np.ndarray(
                buffer=img.write_to_memory(), dtype=np.uint8, shape=(img.height, img.width, img.bands)
            ).copy()
        )
        opts = Options(**state["options"])
        res = pipeline.run(
            arr,
            width_mm=opts.width_mm,
            lossless=state["format"] != "jpeg",
            enhance=opts.enhance,
            remove_background=opts.remove_background,
            enclosed=opts.enclosed,
            outline_mm=opts.outline_mm,
        )
        before = arr if arr.shape[2] == 4 else np.dstack([arr, np.full(arr.shape[:2], 255, np.uint8)])
        trim = next((st["box_px"] for st in res.steps if st.get("step") == "trim"), None)
        if trim:  # the original cut to the same box as the result, so the before/after halves line up
            x, y, w, h = trim
            before = before[y : y + h, x : x + w]
        _preview(before, d / "before.png")
        _preview(res.rgba, d / "after.png")
        (d / "result.png").write_bytes(pipeline.png_bytes(res.rgba))
        np.save(d / "result.npy", res.rgba)  # for TIFF on demand
        if res.svg:
            (d / "result.svg").write_text(res.svg, encoding="utf-8")
        state.update(status="done", finished=time.time(), result=res.summary(), notes=notes)
    except (KanaError, ValueError, OSError, pyvips.Error) as e:
        state.update(status="failed", finished=time.time(), error=str(e)[:300])
    except Exception as e:  # report, never crash the worker
        state.update(status="failed", finished=time.time(), error=f"internal error: {type(e).__name__}")
    _write_state(d, state)


def _start(source: Path, fmt: str, opts: Options, parent: str | None = None) -> dict:
    job_id = secrets.token_hex(12)
    d = ROOT / job_id
    d.mkdir(parents=True)
    name = "source" + source.suffix
    shutil.copyfile(source, d / name)
    state = {
        "id": job_id,
        "status": "queued",
        "created": time.time(),
        "source": name,
        "format": fmt,
        "options": opts.model_dump(),
        "parent": parent,
    }
    _write_state(d, state)
    _pool.submit(_run, job_id)
    return {"id": job_id, "status": "queued"}


@app.get("/api/health")
def health() -> dict:
    return {"ok": True, "tiff": Path(ICC_FROM).is_file(), "svg": pipeline.vector.available()}


@app.post("/api/jobs", status_code=202)
async def create_job(
    file: Annotated[UploadFile, File()],
    width_mm: Annotated[float, Form()],
    enhance: Annotated[bool, Form()] = True,
    remove_background: Annotated[bool, Form()] = True,
    enclosed: Annotated[Literal["keep", "transparent"], Form()] = "keep",
) -> dict:
    try:
        opts = Options(width_mm=width_mm, enhance=enhance, remove_background=remove_background, enclosed=enclosed)
    except ValueError as e:
        raise HTTPException(422, "print width must be between 5 and 2000 mm") from e
    data = await file.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, f"file larger than {MAX_UPLOAD // (1024 * 1024)} MB")
    with _lock:
        _cleanup()
    ROOT.mkdir(parents=True, exist_ok=True)
    tmp = ROOT / f"upload-{secrets.token_hex(8)}"
    tmp.write_bytes(data)
    try:
        info = inspect_source(tmp, Limits())
        if info.format not in ("png", "jpeg", "webp"):
            raise HTTPException(415, "upload a PNG, JPEG or WebP image")
        ext = {"png": ".png", "jpeg": ".jpg", "webp": ".webp"}[info.format]
        src = tmp.with_suffix(ext)
        tmp.rename(src)
        try:
            return _start(src, info.format, opts)
        finally:
            src.unlink(missing_ok=True)
    except KanaError as e:
        raise HTTPException(400, f"cannot read this image: {e}") from e
    finally:
        tmp.unlink(missing_ok=True)


@app.post("/api/jobs/{job_id}/variants", status_code=202)
def create_variant(job_id: str, opts: Options) -> dict:
    d = _jdir(job_id)
    state = _read_state(d)
    return _start(d / state["source"], state["format"], opts, parent=job_id)


@app.get("/api/jobs/{job_id}")
def get_job(job_id: str) -> dict:
    d = _jdir(job_id)
    state = _read_state(d)
    if state["status"] == "done":
        base = f"/api/jobs/{job_id}/files"
        state["files"] = {
            n.split(".")[0] + ("_svg" if n.endswith(".svg") else ""): f"{base}/{n}"
            for n in sorted(FILES)
            if (d / n).is_file()
        }
        state["files"]["tiff"] = f"/api/jobs/{job_id}/tiff"
    return state


@app.get("/api/jobs/{job_id}/files/{name}")
def get_file(job_id: str, name: str) -> FileResponse:
    if name not in FILES:
        raise HTTPException(404, "unknown file")
    p = _jdir(job_id) / name
    if not p.is_file():
        raise HTTPException(404, "not ready")
    media = "image/svg+xml" if name.endswith(".svg") else "image/png"
    download = name.startswith("result")
    return FileResponse(p, media_type=media, filename=f"kana-{job_id[:8]}-{name}" if download else None)


@app.get("/api/jobs/{job_id}/tiff")
def get_tiff(job_id: str, choke: int) -> Response:
    """TIFF + W1. The choke (1 or 2 px at 300 DPI) is chosen per job; it is never assumed."""
    if choke not in (1, 2):
        raise HTTPException(422, "choke must be 1 or 2 px")
    if not Path(ICC_FROM).is_file():
        raise HTTPException(503, "TIFF needs the shop CMYK profile (set KANA_ICC_FROM)")
    d = _jdir(job_id)
    cached = d / f"result-choke{choke}.tif"
    if not cached.is_file():
        if not (d / "result.npy").is_file():
            raise HTTPException(404, "not ready")
        from kana_engine.tiff.make import icc_from_tiff

        rgba = np.load(d / "result.npy")
        cached.write_bytes(pipeline.tiff_bytes(rgba, icc_from_tiff(Path(ICC_FROM)), choke))
    return FileResponse(cached, media_type="image/tiff", filename=f"kana-{job_id[:8]}-W1-choke{choke}px.tif")

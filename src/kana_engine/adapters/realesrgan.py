"""Local 4x super-resolution (Real-ESRGAN weights loaded with spandrel), tiled on CPU.

Unlike the reference Real-ESRGAN code, tiles are written straight into a uint8 output array, so the
full upscaled image is never held as float (docs/AUDIT.md S2-5).
"""

from __future__ import annotations

import importlib.util
from pathlib import Path

import numpy as np

from kana_engine.adapters.registry import MODEL_WEIGHTS, AdapterInfo, require_adapter, weights_path
from kana_engine.core.errors import ErrorCode, KanaError


def sr_runtime_available() -> bool:
    return all(importlib.util.find_spec(m) is not None for m in ("torch", "spandrel"))


def runtime_versions() -> dict[str, str]:
    out = {}
    if sr_runtime_available():
        import spandrel
        import torch

        out = {"torch": torch.__version__, "spandrel": spandrel.__version__}
    return out


def upscale4x(rgb: np.ndarray, weights: Path, threads: int = 4, tile: int = 192, overlap: int = 16) -> np.ndarray:
    """rgb: HxWx3 uint8 -> (4H)x(4W)x3 uint8."""
    import spandrel
    import torch

    torch.set_num_threads(max(1, threads))
    try:
        desc = spandrel.ModelLoader(device="cpu").load_from_file(str(weights))
    except Exception as e:  # corrupted or unexpected weights
        raise KanaError(ErrorCode.ADAPTER_ERROR, f"cannot load weights {weights.name}: {e}", "enhance") from e
    if desc.scale != 4:
        raise KanaError(ErrorCode.ADAPTER_ERROR, f"expected a 4x model, got {desc.scale}x", "enhance")
    desc.model.eval()

    h, w, _ = rgb.shape
    s = 4
    out = np.empty((h * s, w * s, 3), dtype=np.uint8)
    with torch.inference_mode():
        for y0 in range(0, h, tile):
            for x0 in range(0, w, tile):
                y1, x1 = min(y0 + tile, h), min(x0 + tile, w)
                py0, px0 = max(0, y0 - overlap), max(0, x0 - overlap)
                py1, px1 = min(h, y1 + overlap), min(w, x1 + overlap)
                patch = torch.from_numpy(np.ascontiguousarray(rgb[py0:py1, px0:px1]))
                t = patch.permute(2, 0, 1).unsqueeze(0).float().div_(255.0)
                r = desc(t).clamp_(0, 1).mul_(255.0).round_().byte()[0].permute(1, 2, 0).numpy()
                oy, ox = (y0 - py0) * s, (x0 - px0) * s
                out[y0 * s : y1 * s, x0 * s : x1 * s] = r[oy : oy + (y1 - y0) * s, ox : ox + (x1 - x0) * s]
    return out


class RealESRGAN:
    """Upscaler adapter (adapters/protocols.py) for the registered Real-ESRGAN 4x models."""

    scale = 4
    tile = 192
    overlap = 16

    def __init__(self, info: AdapterInfo, weights: Path):
        self.info = info
        self.weights = weights

    @classmethod
    def load(cls, adapter_id: str, models_dir: Path, allow_non_commercial: bool = False) -> RealESRGAN:
        """Check licence, runtime and weights; raise ADAPTER_UNAVAILABLE (reported as skipped) if missing."""
        info = require_adapter(adapter_id, allow_non_commercial, role="upscale")
        if not sr_runtime_available():
            raise KanaError(
                ErrorCode.ADAPTER_UNAVAILABLE, 'torch/spandrel not installed (pip install -e ".[sr]")', "enhance"
            )
        if info.weights is None:
            raise KanaError(ErrorCode.INTERNAL, f"{adapter_id} has no registered weights", "enhance")
        wpath = weights_path(models_dir, info.weights)
        if not wpath.is_file():
            raise KanaError(
                ErrorCode.ADAPTER_UNAVAILABLE,
                f"weights missing: run `kana-lab models fetch {info.weights}`",
                "enhance",
            )
        return cls(info, wpath)

    def version(self) -> str:
        assert self.info.weights is not None
        rt = " ".join(f"{k}-{v}" for k, v in runtime_versions().items())
        return f"weights-sha256:{MODEL_WEIGHTS[self.info.weights].sha256[:12]} {rt}"

    def upscale(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        return upscale4x(rgb, self.weights, threads=threads, tile=self.tile, overlap=self.overlap)

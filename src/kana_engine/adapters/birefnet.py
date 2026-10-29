"""BiRefNet background removal (Matter role, issue #8 / T-402), run from the author's ONNX exports.

How the alpha is made:
1. The whole image is resized to the model's fixed square input (1024 or 512, read from the ONNX file).
   BiRefNet decides what the main object is from the whole picture, so it is not tiled: a tile of plain
   background would get a random answer.
2. The model output (logits) goes through a sigmoid -> a coarse alpha on the model grid.
3. The coarse alpha is rebuilt at full source resolution with a guided filter that uses the full-resolution
   artwork as the guide. Edges and thin strokes follow the real pixels, not the coarse mask.

This is the raw model answer. The model-independent rules (anti-halo, dark guard) and the review flags live
in `kana_engine.matte`.
Only the alpha is produced. RGB is never changed here (colour decontamination is M6).
onnxruntime runs a static graph, so no third-party Python code from the model repo is executed.
"""

from __future__ import annotations

import importlib.util
import time
from pathlib import Path
from typing import Any, Protocol

import cv2
import numpy as np

from kana_engine.adapters.registry import MODEL_WEIGHTS, AdapterInfo, require_adapter, weights_path
from kana_engine.core.errors import ErrorCode, KanaError

INPUT_SIZE = 1024  # used when the model does not state its input size
MEAN = np.array([0.485, 0.456, 0.406], np.float32)
STD = np.array([0.229, 0.224, 0.225], np.float32)

# Guided-filter settings on the model grid (radius in model pixels, eps for 0..1 colour values).
GF_RADIUS = 2
GF_EPS = 1e-4


class Session(Protocol):
    """The part of onnxruntime.InferenceSession we use (a fake can stand in for it in tests)."""

    def get_inputs(self) -> list[Any]: ...

    def run(self, output_names: Any, input_feed: dict[str, np.ndarray]) -> list[np.ndarray]: ...


def matte_runtime_available() -> bool:
    return importlib.util.find_spec("onnxruntime") is not None


def runtime_versions() -> dict[str, str]:
    if not matte_runtime_available():
        return {}
    import onnxruntime

    return {"onnxruntime": onnxruntime.__version__}


def _is_alloc_failure(msg: str) -> bool:
    m = msg.lower()
    return any(h in m for h in ("failed to allocate", "bad_alloc", "unable to allocate", "out of memory"))


def preprocess(rgb: np.ndarray, size: int = INPUT_SIZE) -> np.ndarray:
    """HxWx3 uint8 -> 1x3xSxS float32, ImageNet-normalised (what the BiRefNet exports expect)."""
    h, w = rgb.shape[:2]
    interp = cv2.INTER_AREA if h * w > size * size else cv2.INTER_CUBIC
    x = cv2.resize(rgb, (size, size), interpolation=interp).astype(np.float32) / 255.0
    x = (x - MEAN) / STD
    return np.ascontiguousarray(x.transpose(2, 0, 1)[None])


def sigmoid(x: np.ndarray) -> np.ndarray:
    return (1.0 / (1.0 + np.exp(-np.clip(x, -60.0, 60.0)))).astype(np.float32)


def _box(x: np.ndarray, r: int) -> np.ndarray:
    return cv2.boxFilter(x, -1, (2 * r + 1, 2 * r + 1), normalize=True, borderType=cv2.BORDER_REFLECT)


def guided_upsample(
    coarse: np.ndarray, rgb: np.ndarray, r: int = GF_RADIUS, eps: float = GF_EPS, guide_lr: np.ndarray | None = None
) -> np.ndarray:
    """Fast guided filter (He & Sun 2015) with a colour guide.

    coarse: hxw float32 alpha in 0..1 (model grid); rgb: HxWx3 uint8 full-resolution guide.
    The linear coefficients are solved on the coarse grid, upsampled, then applied to the full-resolution
    guide, so edges come from the artwork. Peak extra memory is a few HxW float32 planes.
    Returns HxW float32 in 0..1.
    """
    h, w = coarse.shape
    H, W = rgb.shape[:2]
    if guide_lr is None:
        interp = cv2.INTER_AREA if h * w < H * W else cv2.INTER_LINEAR
        guide_lr = cv2.resize(rgb, (w, h), interpolation=interp)
    i_lr = guide_lr.astype(np.float32) / 255.0
    p = coarse.astype(np.float32)

    mean_i = _box(i_lr, r)  # h x w x 3
    mean_p = _box(p, r)
    mean_ip = _box(i_lr * p[..., None], r)
    cov_ip = mean_ip - mean_i * mean_p[..., None]

    # 3x3 colour covariance per pixel, regularised; solve a = (Sigma + eps*I)^-1 cov_ip
    sigma = np.empty((h, w, 3, 3), np.float32)
    for c1 in range(3):
        for c2 in range(c1, 3):
            v = _box(i_lr[..., c1] * i_lr[..., c2], r) - mean_i[..., c1] * mean_i[..., c2]
            sigma[..., c1, c2] = v
            sigma[..., c2, c1] = v
    sigma += eps * np.eye(3, dtype=np.float32)
    a = np.linalg.solve(sigma, cov_ip[..., None])[..., 0]  # h x w x 3
    del sigma
    b = mean_p - np.einsum("hwc,hwc->hw", a, mean_i)
    mean_a = _box(a, r)
    mean_b = _box(b, r)

    # Apply at full resolution one plane at a time to keep memory flat on 20 MP inputs.
    q: np.ndarray = cv2.resize(mean_b, (W, H), interpolation=cv2.INTER_LINEAR).astype(np.float32, copy=False)
    for c in range(3):
        ac: np.ndarray = cv2.resize(np.ascontiguousarray(mean_a[..., c]), (W, H), interpolation=cv2.INTER_LINEAR)
        ac *= rgb[..., c]
        ac *= np.float32(1.0 / 255.0)
        q += ac
        del ac
    np.clip(q, 0.0, 1.0, out=q)
    return q


class BiRefNet:
    """Matter adapter (adapters/protocols.py) for the registered BiRefNet ONNX exports."""

    def __init__(self, info: AdapterInfo, weights: Path, session: Session | None = None):
        self.info = info
        self.weights = weights
        self._session = session
        self._threads = 0
        self.last_timing: dict[str, float] = {}  # session_load_s (first call only), inference_s, refine_s

    @classmethod
    def load(cls, adapter_id: str, models_dir: Path, allow_non_commercial: bool = False) -> BiRefNet:
        """Check licence, runtime and weights; raise ADAPTER_UNAVAILABLE (reported as skipped) if missing."""
        info = require_adapter(adapter_id, allow_non_commercial, role="matte")
        if not matte_runtime_available():
            raise KanaError(ErrorCode.ADAPTER_UNAVAILABLE, "onnxruntime not installed (uv sync --extra matte)", "matte")
        if info.weights is None:
            raise KanaError(ErrorCode.INTERNAL, f"{adapter_id} has no registered weights", "matte")
        wpath = weights_path(models_dir, info.weights)
        if not wpath.is_file():
            raise KanaError(
                ErrorCode.ADAPTER_UNAVAILABLE,
                f"weights missing: run `kana-lab models fetch {info.weights}`",
                "matte",
            )
        return cls(info, wpath)

    def version(self) -> str:
        assert self.info.weights is not None
        rt = " ".join(f"{k}-{v}" for k, v in runtime_versions().items())
        return f"weights-sha256:{MODEL_WEIGHTS[self.info.weights].sha256[:12]} {rt}".strip()

    def _get_session(self, threads: int) -> Session:
        if self._session is not None and (self._threads in (0, threads)):
            return self._session
        import onnxruntime as ort

        t0 = time.perf_counter()
        so = ort.SessionOptions()
        so.intra_op_num_threads = max(1, threads)
        so.inter_op_num_threads = 1
        # Lower peak memory under the per-task address-space cap (measured on BiRefNet-512: 3.67 -> 3.42 GB
        # VmPeak, same speed): no arena, no memory-pattern pre-allocation, no pre-packed weight copies.
        so.enable_cpu_mem_arena = False
        so.enable_mem_pattern = False
        so.add_session_config_entry("session.disable_prepacking", "1")
        so.log_severity_level = 3
        try:
            sess = ort.InferenceSession(str(self.weights), sess_options=so, providers=["CPUExecutionProvider"])
        except Exception as e:
            if _is_alloc_failure(str(e)):
                raise KanaError(
                    ErrorCode.MEMORY_LIMIT, f"not enough memory to load {self.weights.name}", "matte"
                ) from e
            raise KanaError(ErrorCode.ADAPTER_ERROR, f"cannot load weights {self.weights.name}: {e}", "matte") from e
        self._session, self._threads = sess, threads
        self.last_timing["session_load_s"] = time.perf_counter() - t0
        return sess

    def coarse(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        """HxWx3 uint8 -> SxS float32 alpha in 0..1 (model grid, before refinement)."""
        sess = self._get_session(threads)
        shape = sess.get_inputs()[0].shape
        size = shape[-1] if isinstance(shape[-1], int) and shape[-1] > 0 else INPUT_SIZE
        x = preprocess(rgb, size)
        t0 = time.perf_counter()
        try:
            outs = sess.run(None, {sess.get_inputs()[0].name: x})
        except Exception as e:
            if _is_alloc_failure(str(e)):
                raise KanaError(ErrorCode.MEMORY_LIMIT, f"BiRefNet inference ran out of memory: {e}", "matte") from e
            raise KanaError(ErrorCode.ADAPTER_ERROR, f"BiRefNet inference failed: {e}", "matte") from e
        self.last_timing["inference_s"] = time.perf_counter() - t0  # the network only
        pred = np.asarray(outs[-1], dtype=np.float32)  # last output = finest prediction
        if pred.ndim != 4 or pred.shape[:2] != (1, 1):
            raise KanaError(ErrorCode.ADAPTER_ERROR, f"unexpected BiRefNet output shape {pred.shape}", "matte")
        return sigmoid(pred[0, 0])

    def matte(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        """HxWx3 uint8 -> HxW uint8 alpha (255 = keep)."""
        if rgb.ndim != 3 or rgb.shape[2] != 3 or rgb.dtype != np.uint8:
            raise KanaError(ErrorCode.INTERNAL, f"matte expects HxWx3 uint8, got {rgb.shape} {rgb.dtype}", "matte")
        cv2.setNumThreads(max(1, threads))
        p = self.coarse(rgb, threads=threads)
        t0 = time.perf_counter()
        q = guided_upsample(p, rgb)
        alpha = np.empty(q.shape, np.uint8)
        np.multiply(q, 255.0, out=q)
        np.rint(q, out=q)
        alpha[:] = q
        self.last_timing["refine_s"] = time.perf_counter() - t0  # full-resolution guided filter
        return alpha

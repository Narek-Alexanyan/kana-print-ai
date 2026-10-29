"""Adapter registry with licence metadata (docs/AUDIT.md S2-1).

Every processing step that comes from third-party code or weights is described here, so each result
records exactly what ran and under which licence. Non-commercial adapters are refused unless the run
explicitly allows them (research only).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Literal

from kana_engine.core.errors import ErrorCode, KanaError

# What an adapter does. Each role has one interface in adapters/protocols.py.
Role = Literal["upscale", "matte", "vectorize"]
ROLES: tuple[Role, ...] = ("upscale", "matte", "vectorize")


@dataclass(frozen=True)
class AdapterInfo:
    id: str
    licence: str
    commercial_ok: bool
    runs: str  # local-cpu | local-gpu | hosted
    source_url: str
    licence_checked_on: str
    weights: str | None = None  # key into MODEL_WEIGHTS
    role: Role = field(kw_only=True)

    def to_dict(self, version: str = "") -> dict:
        d = asdict(self)
        d["version"] = version
        return d


@dataclass(frozen=True)
class Weights:
    filename: str
    url: str
    sha256: str
    size_bytes: int


MODEL_WEIGHTS: dict[str, Weights] = {
    "realesrgan-x4plus": Weights(
        "RealESRGAN_x4plus.pth",
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth",
        "4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1",
        67040989,
    ),
    "realesrgan-x4plus-anime-6b": Weights(
        "RealESRGAN_x4plus_anime_6B.pth",
        "https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth",
        "f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da",
        17938799,
    ),
    # BiRefNet ONNX exports published by the author (ZhengPeng7) in GitHub release v1 (2024-05-13).
    # Input 1x3x1024x1024. SHA-256 computed on our first download (GitHub shows no digest for these assets).
    "birefnet-general": Weights(
        "BiRefNet-general-epoch_244.onnx",
        "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/BiRefNet-general-epoch_244.onnx",
        "58f621f00f5d756097615970a88a791584600dcf7c45b18a0a6267535a1ebd3c",
        972666916,
    ),
    "birefnet-matting": Weights(
        "BiRefNet-matting-epoch_100.onnx",
        "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/BiRefNet-matting-epoch_100.onnx",
        "6065d27c615ea27308f5b88598dd8db116eb07436c7a323ca40d13b2866c309e",
        972667742,
    ),
    "birefnet-lite": Weights(  # Swin-T backbone, input 1024
        "BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx",
        "5600024376f572a557870a5eb0afb1e5961636bef4e1e22132025467d0f03333",
        224005088,
    ),
    "birefnet-general-512": Weights(  # Swin-L backbone, input 512 (fp16 weights, float32 input/output)
        "BiRefNet-general-resolution_512x512-fp16-epoch_216.onnx",
        "https://github.com/ZhengPeng7/BiRefNet/releases/download/v1/BiRefNet-general-resolution_512x512-fp16-epoch_216.onnx",
        "18b64a270d3abe7d36e665500c3f24136bcaf7616771b4cb21c6e8c57fec7237",
        940526436,
    ),
}

ADAPTERS: dict[str, AdapterInfo] = {
    a.id: a
    for a in [
        AdapterInfo(
            "lanczos3",
            "LGPL-2.1-or-later (libvips)",
            True,
            "local-cpu",
            "https://github.com/libvips/libvips",
            "2026-10-26",
            role="upscale",
        ),
        AdapterInfo("keep-alpha", "own code", True, "local-cpu", "", "2026-10-26", role="matte"),
        AdapterInfo(
            "realesrgan-x4plus",
            "BSD-3-Clause",
            True,
            "local-cpu",
            "https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE",
            "2026-10-26",
            weights="realesrgan-x4plus",
            role="upscale",
        ),
        AdapterInfo(
            "realesrgan-x4plus-anime-6b",
            "BSD-3-Clause",
            True,
            "local-cpu",
            "https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE",
            "2026-10-26",
            weights="realesrgan-x4plus-anime-6b",
            role="upscale",
        ),
        # BiRefNet: code and weights MIT (github.com/ZhengPeng7/BiRefNet LICENSE; HF model cards license:mit,
        # not gated). Re-checked 2026-10-29. Never use BRIA RMBG-2.0 here: same architecture, CC BY-NC weights.
        AdapterInfo(
            "birefnet-general",
            "MIT",
            True,
            "local-cpu",
            "https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE",
            "2026-10-29",
            weights="birefnet-general",
            role="matte",
        ),
        AdapterInfo(
            "birefnet-lite",
            "MIT",
            True,
            "local-cpu",
            "https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE",
            "2026-10-29",
            weights="birefnet-lite",
            role="matte",
        ),
        AdapterInfo(
            "birefnet-general-512",
            "MIT",
            True,
            "local-cpu",
            "https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE",
            "2026-10-29",
            weights="birefnet-general-512",
            role="matte",
        ),
        AdapterInfo(
            "birefnet-matting",
            "MIT",
            True,
            "local-cpu",
            "https://github.com/ZhengPeng7/BiRefNet/blob/main/LICENSE",
            "2026-10-29",
            weights="birefnet-matting",
            role="matte",
        ),
    ]
}


def require_adapter(adapter_id: str, allow_non_commercial: bool = False, role: Role | None = None) -> AdapterInfo:
    """Look up an adapter; refuse unknown ids, the wrong role, and non-commercial licences (unless allowed)."""
    info = ADAPTERS.get(adapter_id)
    if info is None:
        raise KanaError(ErrorCode.INTERNAL, f"unknown adapter {adapter_id}", "adapter")
    if role is not None and info.role != role:
        raise KanaError(ErrorCode.INTERNAL, f"{adapter_id} is a {info.role} adapter, not {role}", "adapter")
    if not info.commercial_ok and not allow_non_commercial:
        raise KanaError(
            ErrorCode.ADAPTER_REFUSED_LICENCE,
            f"{adapter_id} is licensed '{info.licence}' (non-commercial); "
            "pass --allow-non-commercial for research runs",
            "adapter",
        )
    return info


def weights_path(models_dir: Path, key: str) -> Path:
    return Path(models_dir) / MODEL_WEIGHTS[key].filename

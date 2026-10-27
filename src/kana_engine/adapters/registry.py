"""Adapter registry with licence metadata (docs/AUDIT.md S2-1).

Every processing step that comes from third-party code or weights is described here, so each result
records exactly what ran and under which licence. Non-commercial adapters are refused unless the run
explicitly allows them (research only).
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

from kana_engine.core.errors import ErrorCode, KanaError


@dataclass(frozen=True)
class AdapterInfo:
    id: str
    licence: str
    commercial_ok: bool
    runs: str  # local-cpu | local-gpu | hosted
    source_url: str
    licence_checked_on: str
    weights: str | None = None  # key into MODEL_WEIGHTS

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
        ),
        AdapterInfo("keep-alpha", "own code", True, "local-cpu", "", "2026-10-26"),
        AdapterInfo(
            "realesrgan-x4plus",
            "BSD-3-Clause",
            True,
            "local-cpu",
            "https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE",
            "2026-10-26",
            weights="realesrgan-x4plus",
        ),
        AdapterInfo(
            "realesrgan-x4plus-anime-6b",
            "BSD-3-Clause",
            True,
            "local-cpu",
            "https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE",
            "2026-10-26",
            weights="realesrgan-x4plus-anime-6b",
        ),
    ]
}


def require_adapter(adapter_id: str, allow_non_commercial: bool = False) -> AdapterInfo:
    info = ADAPTERS.get(adapter_id)
    if info is None:
        raise KanaError(ErrorCode.INTERNAL, f"unknown adapter {adapter_id}", "adapter")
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

"""Role-typed adapter interfaces (issue #7, T-401).

Every third-party model plugs in through exactly one of these, so pipelines and the product path call any
upscaler, background remover or vectorizer the same way. Loading an adapter (`load(...)` on the concrete
class) raises `KanaError(ADAPTER_UNAVAILABLE)` when its runtime or weights are missing. Callers report that
as `skipped`, never as a crash. Arrays are uint8 numpy arrays; adapters never touch files or the network
during inference.
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

import numpy as np

from kana_engine.adapters.registry import AdapterInfo


@runtime_checkable
class Upscaler(Protocol):
    info: AdapterInfo
    scale: int

    def version(self) -> str:
        """Provenance string: weights hash + runtime versions."""
        ...

    def upscale(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        """HxWx3 uint8 -> (scale*H)x(scale*W)x3 uint8."""
        ...


@runtime_checkable
class Matter(Protocol):
    info: AdapterInfo

    def version(self) -> str: ...

    def matte(self, rgb: np.ndarray, *, threads: int) -> np.ndarray:
        """HxWx3 uint8 -> HxW uint8 alpha (255 = keep). Must never knock out intentional black."""
        ...


@runtime_checkable
class Vectorizer(Protocol):
    info: AdapterInfo

    def version(self) -> str: ...

    def trace(self, rgba: np.ndarray) -> str:
        """HxWx4 uint8 -> SVG document."""
        ...


ROLE_PROTOCOLS: dict[str, type] = {"upscale": Upscaler, "matte": Matter, "vectorize": Vectorizer}

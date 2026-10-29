"""Resource limits. Values are initial ESTIMATES from docs/ARCHITECTURE_PROPOSAL.md §4, tuned by benchmark."""

from __future__ import annotations

from pydantic import BaseModel, Field


class Limits(BaseModel):
    max_input_bytes: int = Field(
        256 * 1024 * 1024,
        description="Reject source files larger than this. Lab default; the pixel limit is the memory guard. "
        "The public upload limit is a separate Stage-C decision",
    )
    max_input_pixels: int = Field(60_000_000, description="Reject sources with more pixels (checked from header)")
    max_output_pixels: int = Field(300_000_000, description="Reject jobs whose target or intermediate exceeds this")
    max_sr_input_pixels: int = Field(16_000_000, description="Largest source fed to a 4x super-resolution model")
    max_matte_input_pixels: int = Field(
        20_000_000, description="Largest source fed to background removal (memory measured at this size)"
    )
    mem_limit_mb: int = Field(4096, description="Per-task address-space cap for the worker subprocess")
    timeout_s: int = Field(600, description="Per-task wall-clock timeout")
    threads: int = Field(4, description="Threads per worker (libvips, torch, OpenCV)")

"""Structured errors. Every failure in the engine maps to one ErrorCode so reports stay machine-readable."""

from __future__ import annotations

from enum import StrEnum


class ErrorCode(StrEnum):
    INPUT_NOT_FOUND = "INPUT_NOT_FOUND"
    INPUT_TOO_LARGE_BYTES = "INPUT_TOO_LARGE_BYTES"
    INPUT_TOO_MANY_PIXELS = "INPUT_TOO_MANY_PIXELS"
    UNSUPPORTED_FORMAT = "UNSUPPORTED_FORMAT"
    DECODE_ERROR = "DECODE_ERROR"
    OUTPUT_TOO_MANY_PIXELS = "OUTPUT_TOO_MANY_PIXELS"
    MEMORY_LIMIT = "MEMORY_LIMIT"
    TIMEOUT = "TIMEOUT"
    WORKER_CRASHED = "WORKER_CRASHED"
    ADAPTER_UNAVAILABLE = "ADAPTER_UNAVAILABLE"
    ADAPTER_REFUSED_LICENCE = "ADAPTER_REFUSED_LICENCE"
    ADAPTER_ERROR = "ADAPTER_ERROR"
    MANIFEST_INVALID = "MANIFEST_INVALID"
    INTERNAL = "INTERNAL"


# Codes that mean "not run" rather than "ran and broke".
SKIP_CODES = {ErrorCode.ADAPTER_UNAVAILABLE, ErrorCode.ADAPTER_REFUSED_LICENCE}


class KanaError(Exception):
    def __init__(self, code: ErrorCode, message: str, stage: str = "", **details: object):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.stage = stage
        self.details = details

    def to_dict(self) -> dict:
        return {
            "code": str(self.code),
            "message": self.message,
            "stage": self.stage,
            "details": {k: str(v) for k, v in self.details.items()},
        }

from __future__ import annotations

import hashlib

import pytest

from kana_engine.adapters import registry, weights
from kana_engine.adapters.registry import ADAPTERS, MODEL_WEIGHTS, AdapterInfo, require_adapter
from kana_engine.core.errors import ErrorCode, KanaError


def test_every_adapter_declares_licence_metadata():
    for a in ADAPTERS.values():
        assert a.licence and a.runs in {"local-cpu", "local-gpu", "hosted"} and a.licence_checked_on
        if a.weights:
            assert a.weights in MODEL_WEIGHTS


def test_non_commercial_adapter_refused_by_default(monkeypatch):
    nc = AdapterInfo("supir-test", "SUPIR licence (non-commercial)", False, "local-gpu", "x", "2026-10-26")
    monkeypatch.setitem(registry.ADAPTERS, nc.id, nc)
    with pytest.raises(KanaError) as ei:
        require_adapter(nc.id)
    assert ei.value.code == ErrorCode.ADAPTER_REFUSED_LICENCE
    assert require_adapter(nc.id, allow_non_commercial=True) is nc


def test_weights_checksum_verification(tmp_path):
    p = tmp_path / "w.pth"
    p.write_bytes(b"not the real weights")
    assert weights.verify(p, hashlib.sha256(b"not the real weights").hexdigest())
    assert not weights.verify(p, MODEL_WEIGHTS["realesrgan-x4plus"].sha256)

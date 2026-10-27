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
    nc = AdapterInfo(
        "supir-test", "SUPIR licence (non-commercial)", False, "local-gpu", "x", "2026-10-26", role="upscale"
    )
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


# --- T-401 (#7): role-typed adapter protocol ---------------------------------------------------------------


def test_every_adapter_has_a_known_role():
    from kana_engine.adapters.registry import ROLES

    assert all(a.role in ROLES for a in ADAPTERS.values())
    assert {a.role for a in ADAPTERS.values()} >= {"upscale", "matte"}


def test_role_mismatch_is_refused():
    with pytest.raises(KanaError) as ei:
        require_adapter("realesrgan-x4plus", role="matte")
    assert ei.value.code == ErrorCode.INTERNAL and "upscale" in ei.value.message
    assert require_adapter("realesrgan-x4plus", role="upscale").id == "realesrgan-x4plus"


@pytest.mark.parametrize("role", ["upscale", "matte", "vectorize"])
def test_non_commercial_refused_for_every_role(monkeypatch, role):
    nc = AdapterInfo(f"nc-{role}", "CC BY-NC 4.0", False, "local-cpu", "x", "2026-10-27", role=role)
    monkeypatch.setitem(registry.ADAPTERS, nc.id, nc)
    with pytest.raises(KanaError) as ei:
        require_adapter(nc.id, role=role)
    assert ei.value.code == ErrorCode.ADAPTER_REFUSED_LICENCE


def test_realesrgan_conforms_to_upscaler_protocol(tmp_path):
    from kana_engine.adapters.protocols import ROLE_PROTOCOLS, Upscaler
    from kana_engine.adapters.realesrgan import RealESRGAN

    up = RealESRGAN(ADAPTERS["realesrgan-x4plus"], tmp_path / "w.pth")
    assert isinstance(up, Upscaler) and isinstance(up, ROLE_PROTOCOLS[up.info.role]) and up.scale == 4


def test_realesrgan_load_reports_unavailable_not_crash(tmp_path):
    """Missing runtime or weights -> ADAPTER_UNAVAILABLE, which the lab reports as `skipped`."""
    from kana_engine.adapters.realesrgan import RealESRGAN
    from kana_engine.core.errors import SKIP_CODES

    with pytest.raises(KanaError) as ei:
        RealESRGAN.load("realesrgan-x4plus", tmp_path / "no-models")
    assert ei.value.code == ErrorCode.ADAPTER_UNAVAILABLE and ei.value.code in SKIP_CODES


def test_adapter_role_is_recorded_in_results():
    rec = ADAPTERS["realesrgan-x4plus"].to_dict("v")
    assert rec["role"] == "upscale" and rec["version"] == "v"

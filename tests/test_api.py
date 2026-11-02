"""Demo engine API (T-415): upload, job, previews, downloads, limits."""

from __future__ import annotations

import importlib
import time

import numpy as np
import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient

from kana_engine.lab.evalset import render as r


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("KANA_DEMO_DIR", str(tmp_path / "jobs"))
    monkeypatch.setenv("KANA_ICC_FROM", str(tmp_path / "missing.tif"))
    import kana_engine.api.app as appmod

    appmod = importlib.reload(appmod)
    return TestClient(appmod.app)


def _logo_png() -> bytes:
    import pyvips

    h = w = 240
    disc = r.disc(h, w, 120, 120, 80)
    rgb = np.full((h, w, 3), 255, np.float64)
    rgb = rgb * (1 - disc[..., None]) + np.array([220, 20, 30]) * disc[..., None]
    img = pyvips.Image.new_from_array(np.rint(rgb).astype(np.uint8)).copy(interpretation="srgb")
    return bytes(img.pngsave_buffer())


def _wait(client: TestClient, job_id: str) -> dict:
    for _ in range(200):
        st = client.get(f"/api/jobs/{job_id}").json()
        if st["status"] in ("done", "failed"):
            return st
        time.sleep(0.05)
    raise AssertionError("job did not finish")


def test_upload_runs_the_pipeline_and_serves_files(client):
    res = client.post("/api/jobs", files={"file": ("logo.png", _logo_png(), "image/png")}, data={"width_mm": "50"})
    assert res.status_code == 202
    st = _wait(client, res.json()["id"])
    assert st["status"] == "done", st
    assert st["result"]["route"] == "R2_extract"
    assert st["result"]["width_px"] == round(50 / 25.4 * 300)
    for key in ("before", "after", "result"):
        f = client.get(st["files"][key])
        assert f.status_code == 200 and f.content[:8] == b"\x89PNG\r\n\x1a\n"


def test_variant_reuses_the_source(client):
    res = client.post("/api/jobs", files={"file": ("logo.png", _logo_png(), "image/png")}, data={"width_mm": "50"})
    first = _wait(client, res.json()["id"])
    v = client.post(f"/api/jobs/{first['id']}/variants", json={"width_mm": 80, "enhance": False})
    st = _wait(client, v.json()["id"])
    assert st["status"] == "done" and st["parent"] == first["id"]
    assert st["result"]["width_px"] == round(80 / 25.4 * 300)


def test_tiff_needs_an_explicit_choke_and_the_profile(client):
    res = client.post("/api/jobs", files={"file": ("logo.png", _logo_png(), "image/png")}, data={"width_mm": "50"})
    st = _wait(client, res.json()["id"])
    assert client.get(f"/api/jobs/{st['id']}/tiff", params={"choke": 3}).status_code == 422
    assert client.get(f"/api/jobs/{st['id']}/tiff", params={"choke": 1}).status_code == 503  # no ICC configured


def test_rejects_bad_uploads(client):
    assert (
        client.post("/api/jobs", files={"file": ("x.txt", b"hello", "text/plain")}, data={"width_mm": "50"}).status_code
        == 400
    )
    bad = client.post("/api/jobs", files={"file": ("logo.png", _logo_png(), "image/png")}, data={"width_mm": "1"})
    assert bad.status_code == 422
    assert client.get("/api/jobs/not-a-job").status_code == 404
    assert client.get("/api/jobs/" + "a" * 24 + "/files/../../etc").status_code == 404

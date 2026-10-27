"""M2/M3 tests. Synthetic tests always run; reference tests run only when KANA's Photoshop files are present
in dataset/reference/ (they are not in git). Reference files are opened read-only and checked unchanged."""

from __future__ import annotations

import hashlib
from pathlib import Path

import numpy as np
import pytest
import pyvips
import tifffile

from kana_engine.prepress import choke_px, disk, estimate_choke, white_from_alpha
from kana_engine.tiff import resources as rs
from kana_engine.tiff.compare import compare, equivalent
from kana_engine.tiff.encoder import EncoderOptions, SpotChannel, rgba_to_cmyk, write_spot_tiff
from kana_engine.tiff.inspect import inspect
from kana_engine.tiff.matrix import build_matrix, variant_ids

REF_DIR = Path(__file__).resolve().parents[1] / "dataset" / "reference"
REF_WHITE = REF_DIR / "Kenzo dem 10x6 3 hat.tif"      # white-only design, choke 1 px
REF_COLOUR = REF_DIR / "Kenzo hetev 33x35 3 hat.tif"  # coloured design, choke 2 px

# Exact resource bytes from KANA's Photoshop 23.1 references (structure only, no image content).
REF_1005 = "012c000000010002012c000000010002"
REF_1006 = "0ccff0eee7f0e0f7edeef1f2fc025731"
REF_1045 = "0000000d041f0440043e0437044004300447043d043e04410442044c000000000003005700310000"
REF_1077 = "000000010000ffff0000000000000064010000ffff000000000000006402"
REF_1053_ID7 = "0000000000000007"
REF_1067_ID7 = "000100010000000700071874234d1e880000"


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


@pytest.fixture(scope="module")
def cmyk_icc() -> bytes:
    img = pyvips.Image.black(2, 2, bands=3).copy(interpretation="srgb").icc_transform("cmyk")
    return img.get("icc-profile-data")


@pytest.fixture(scope="module")
def synthetic(tmp_path_factory, cmyk_icc):
    """A small Photoshop-like file made by our encoder: art with soft edges, W1 choked by 2 px."""
    h, w = 120, 160
    yy, xx = np.mgrid[0:h, 0:w]
    alpha = np.clip(255 * (40 - np.hypot(yy - 60, xx - 80)) / 3, 0, 255).astype(np.uint8)
    alpha[10:30, 10:150] = 255
    rgba = np.zeros((h, w, 4), np.uint8)
    rgba[..., 0], rgba[..., 1], rgba[..., 2], rgba[..., 3] = 200, 40, 30, alpha
    rgba[10:30, 10:150, :3] = 10  # near-black bar: white must stay underneath
    cmyk, a = rgba_to_cmyk(rgba, cmyk_icc)
    ink = white_from_alpha(a, 2)
    path = tmp_path_factory.mktemp("syn") / "syn.tif"
    write_spot_tiff(path, cmyk, a, [SpotChannel("W1", ink)], 300, cmyk_icc)
    return path, cmyk, a, ink


# ------------------------------------------------------------ resources

def test_encoders_reproduce_photoshop_resource_bytes():
    names = ["Прозрачность", "W1"]
    assert rs.encode_resolution_info(300).hex() == REF_1005
    assert rs.encode_pascal_names(names).hex() == REF_1006
    assert rs.encode_unicode_names(names).hex() == REF_1045
    assert rs.encode_display_info([rs.DisplayInfo(0, (65535, 0, 0, 0), 100, 1),
                                   rs.DisplayInfo(0, (65535, 0, 0, 0), 100, 2)]).hex() == REF_1077
    assert rs.encode_alpha_ids([0, 7]).hex() == REF_1053_ID7
    assert rs.encode_alt_spot_colors([rs.AltSpotColor(7)]).hex() == REF_1067_ID7


def test_resource_block_roundtrip():
    blocks = [rs.Resource(1006, b"\x02W1"), rs.Resource(1077, bytes.fromhex(REF_1077)), rs.Resource(1053, b"\0" * 8)]
    parsed = rs.parse(rs.build(blocks))
    assert [(r.id, r.data) for r in parsed] == [(r.id, r.data) for r in blocks]
    assert rs.decode_unicode_names(bytes.fromhex(REF_1045)) == ["Прозрачность", "W1"]
    assert [d.kind for d in rs.decode_display_info(bytes.fromhex(REF_1077))] == [1, 2]


# ------------------------------------------------------------ prepress

def test_disk_and_choke_conversion():
    assert disk(1).tolist() == [[0, 1, 0], [1, 1, 1], [0, 1, 0]]
    assert disk(2).sum() == 13
    assert choke_px(0.0847, 300) == 1 and choke_px(0.17, 300) == 2 and choke_px(0, 300) == 0


def test_white_from_alpha_contracts_and_treats_outside_as_transparent():
    a = np.full((9, 9), 255, np.uint8)
    w = white_from_alpha(a, 1)
    assert w[0].max() == 0 and w[:, 0].max() == 0 and w[1:-1, 1:-1].min() == 255
    assert np.array_equal(white_from_alpha(a, 0), a)
    soft = np.zeros((9, 9), np.uint8)
    soft[2:7, 2:7] = 128
    assert white_from_alpha(soft, 1).max() == 128  # soft values preserved, not thresholded


# ------------------------------------------------------------ encoder + inspector (synthetic)

def test_synthetic_file_structure(synthetic):
    path, cmyk, a, ink = synthetic
    rep = inspect(path)
    lay = rep["layout"]
    assert (lay["photometric"], lay["samples_per_pixel"], lay["extra_samples"]) == (5, 6, [1, 0])
    assert (lay["byteorder"], lay["compression"], lay["strips"], lay["dpi"]) == ("<", 1, 1, 300.0)
    names = [(c["name"], c.get("display_kind")) for c in rep["channels"][4:]]
    assert names == [("Прозрачность", "alpha (masked areas)"), ("W1", "spot")]
    spot = rep["pixels"]["spots"][0]
    assert spot["polarity"].startswith("inverted")
    assert spot["choke"]["radius_px"] == 2 and spot["choke"]["byte_identical"]
    assert spot["ink_outside_alpha_px"] == 0
    assert spot["white_under_high_K_mean"] is not None
    assert ink[13:27, 13:147].min() == 255  # full white under the black bar's interior (no black knockout)
    assert rep["pixels"]["alpha"]["colour_le_alpha_where_semi (premultiplied)"]
    raw = tifffile.imread(path)
    assert np.array_equal(raw[..., :4], cmyk) and np.array_equal(raw[..., 4], a)
    assert np.array_equal(raw[..., 5], 255 - ink)


@pytest.mark.parametrize("compression", ["lzw", "zip"])
def test_compressed_variants_are_pixel_identical(tmp_path, synthetic, cmyk_icc, compression):
    path, cmyk, a, ink = synthetic
    out = tmp_path / f"{compression}.tif"
    write_spot_tiff(out, cmyk, a, [SpotChannel("W1", ink)], 300, cmyk_icc, EncoderOptions(compression=compression))
    assert np.array_equal(tifffile.imread(out), tifffile.imread(path))
    assert inspect(out)["layout"]["compression"] == {"lzw": 5, "zip": 8}[compression]


def test_libvips_can_read_our_file(synthetic):
    path = synthetic[0]
    img = pyvips.Image.new_from_file(str(path))
    assert img.bands == 6 and img.width == 160


def test_matrix_on_synthetic_reference(tmp_path, synthetic):
    rows = build_matrix(synthetic[0], tmp_path / "m")
    assert [r["variant"] for r in rows] == variant_ids()
    by = {r["variant"]: r for r in rows}
    for v in ("v00_mirror", "v02_python_w1"):
        assert equivalent(by[v]["structural_diffs_vs_reference"]), by[v]
    assert {d["field"] for d in by["v10_lzw"]["structural_diffs_vs_reference"]} == {"compression"}
    assert {d["field"] for d in by["v03_lowercase_w1"]["structural_diffs_vs_reference"]} == {"channels", "naming_resources"}
    assert (tmp_path / "m" / "maintop_checklist.csv").is_file()
    for r in rows:
        assert tifffile.imread(tmp_path / "m" / r["file"]).shape[:2] == (120, 160)


def test_estimate_choke_finds_radius():
    rng = np.random.default_rng(0)
    a = (rng.random((50, 50)) > 0.3).astype(np.uint8) * 255
    assert estimate_choke(a, white_from_alpha(a, 3))["radius_px"] == 3


# ------------------------------------------------------------ KANA references (skipped if absent)

needs_refs = pytest.mark.skipif(not (REF_WHITE.is_file() and REF_COLOUR.is_file()),
                                reason="KANA reference TIFFs not present in dataset/reference/")


@pytest.fixture(scope="module")
def ref_hashes():
    if not (REF_WHITE.is_file() and REF_COLOUR.is_file()):
        pytest.skip("references absent")
    before = {p: _sha(p) for p in (REF_WHITE, REF_COLOUR)}
    yield before
    assert {p: _sha(p) for p in before} == before, "reference files were modified!"


@needs_refs
@pytest.mark.parametrize("ref,radius", [(REF_WHITE, 1), (REF_COLOUR, 2)])
def test_reference_inspection(ref_hashes, ref, radius):
    rep = inspect(ref)
    assert rep["layout"]["photometric"] == 5 and rep["layout"]["extra_samples"] == [1, 0]
    assert rep["icc"]["description"] == "Coated FOGRA27 (ISO 12647-2:2004)"
    assert [c["name"] for c in rep["channels"][4:]] == ["Прозрачность", "W1"]
    spot = rep["pixels"]["spots"][0]
    assert spot["polarity"].startswith("inverted") and spot["ink_outside_alpha_px"] == 0
    assert spot["choke"]["radius_px"] == radius and spot["choke"]["byte_identical"]


@needs_refs
@pytest.mark.parametrize("ref", [REF_WHITE, REF_COLOUR])
def test_mirror_matches_reference(ref_hashes, tmp_path, ref):
    with tifffile.TiffFile(ref) as t:
        pg = t.pages[0]
        arr, icc = pg.asarray(), pg.tags[34675].value
        ref_res = {r.id: r.data for r in rs.parse(pg.tags[34377].value)}
    ink = 255 - arr[..., 5]
    out = tmp_path / "mirror.tif"
    write_spot_tiff(out, arr[..., :4], arr[..., 4], [SpotChannel("W1", ink)], 300, icc)
    assert np.array_equal(tifffile.imread(out), arr)                     # every pixel of every channel
    assert equivalent(compare(inspect(out), inspect(ref)))                # every RIP-relevant field
    with tifffile.TiffFile(out) as t:
        ours = {r.id: r.data for r in rs.parse(t.pages[0].tags[34377].value)}
    for rid in (1005, 1006, 1045, 1077):
        assert ours[rid] == ref_res[rid], rid                              # byte-identical naming/spot resources
    assert np.array_equal(white_from_alpha(arr[..., 4], 1 if ref == REF_WHITE else 2), ink)


# ------------------------------------------------------------ round-2 diagnostics (crop/margin/edge test)

def test_matrix_margin_and_only(tmp_path, synthetic):
    path, cmyk, a, ink = synthetic
    import json

    rows = build_matrix(path, tmp_path / "m", crop_mm=8, pad_mm=2, only=["v00_mirror", "v02_python_w1"])
    assert [r["variant"] for r in rows] == ["v00_mirror", "v02_python_w1"]
    meta = json.loads((tmp_path / "m" / "variants.json").read_text())
    b, p = meta["crop_box_px_in_reference"], meta["pad_px"]
    assert p == round(2 / 25.4 * 300) and set(meta["art_on_canvas_edge_fraction"].values()) == {0.0}
    out = tifffile.imread(tmp_path / "m" / "v00_mirror.tif")
    src = tifffile.imread(path)
    assert np.array_equal(out[p:-p, p:-p], src[b["y"]:b["y"] + b["height"], b["x"]:b["x"] + b["width"]])
    assert (out[:p, :, :5] == 0).all() and (out[:p, :, 5] == 255).all()   # margin: transparent, no white ink
    assert "CROPPED" in (tmp_path / "m" / "README.txt").read_text()


def test_edge_test_files(tmp_path, cmyk_icc):
    from kana_engine.tiff.diagnostics import edge_test

    touching, margin = edge_test(tmp_path, cmyk_icc, size_mm=20, margin_mm=2)
    t, m = tifffile.imread(touching), tifffile.imread(margin)
    assert all((e > 0).all() for e in (t[0, :, 4], t[-1, :, 4], t[:, 0, 4], t[:, -1, 4]))
    assert not any((e > 0).any() for e in (m[0, :, 4], m[-1, :, 4], m[:, 0, 4], m[:, -1, 4]))
    pad = round(2 / 25.4 * 300)
    assert np.array_equal(m[pad:-pad, pad:-pad, :5], t[..., :5])          # same art, only the margin differs
    spot = inspect(touching)["pixels"]["spots"][0]
    assert spot["polarity"].startswith("inverted") and spot["choke"]["byte_identical"]

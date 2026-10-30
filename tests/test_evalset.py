"""T-408 evaluation infrastructure (issue #25): frozen synthetic sets, separation, suites, outcomes, real-set tools.

Regenerating both synthetic sets and comparing them with the committed locks proves the frozen held-out set
is reproducible byte for byte (pixels; JPEG sources also as file bytes) on this machine.
"""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import numpy as np
import pytest
import pyvips

from kana_engine.lab.evalset import designs as D
from kana_engine.lab.evalset import outcomes as O
from kana_engine.lab.evalset import realset, record, sets, suites

MINOR = O.Defect(type="halo_fringe", severity="MINOR", where="rim")

REPO = Path(__file__).resolve().parents[1]
PROTOCOL = REPO / "docs" / "research" / "hybrid_eval_protocol.md"
HOLD, TUNE = "holdout_syn_v1", "tuning_v1"


@pytest.fixture(scope="module")
def root(tmp_path_factory) -> Path:
    r = tmp_path_factory.mktemp("eval")
    for sid in sets.SETS:
        sets.generate(sid, r)  # raises if anything differs from the committed lock
    return r


# ----------------------------------------------------------------------------------------------- frozen sets


@pytest.mark.slow
def test_both_sets_regenerate_identically_to_committed_locks(root):
    for sid in sets.SETS:
        assert sets.verify(sid, root) == []


def test_lock_hashes_are_recorded_in_the_protocol():
    doc = PROTOCOL.read_text(encoding="utf-8")
    for sid in sets.SETS:
        info = sets.lock_info(sid)
        assert info["content_sha256"] in doc, f"{sid} content hash missing from the protocol"
        assert info["file_sha256"] in doc, f"{sid} lock file hash missing from the protocol"


def test_design_generation_is_deterministic():
    v = sets.SETS[TUNE].vocab
    a, b = D.make("fine_text", 123, v), D.make("fine_text", 123, v)
    assert np.array_equal(a.rgb, b.rgb) and np.array_equal(a.alpha, b.alpha) and np.array_equal(a.labels, b.labels)
    assert a.elements == b.elements


def test_generate_refuses_overwrite_and_relocking(root):
    with pytest.raises(ValueError, match="already exists"):
        sets.generate(HOLD, root)
    with pytest.raises(ValueError, match="never re-locked"):
        sets.generate(HOLD, root / "other", write_lock=True)


def test_tampering_is_detected(root, tmp_path):
    copy = tmp_path / HOLD
    shutil.copytree(root / HOLD, copy)
    item = next((copy / "items").iterdir())
    gt = item / "gt_alpha.png"
    im = pyvips.Image.new_from_file(str(gt))
    a = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width)).copy()
    a[0, 0] = 255 - a[0, 0]
    pyvips.Image.new_from_array(a).pngsave(str(gt))
    problems = sets.verify(HOLD, tmp_path)
    assert any("gt_alpha" in p for p in problems)


# ------------------------------------------------------------------------------------------------ separation


def test_tuning_and_holdout_are_disjoint(root):
    t, h = sets.open_set(TUNE, "tuning", root), sets.open_set(HOLD, "evaluation", root)
    assert not {m["item_id"] for m in t.items} & {m["item_id"] for m in h.items}
    assert not {m["seed"] for m in t.items} & {m["seed"] for m in h.items}
    tv, hv = sets.SETS[TUNE].vocab, sets.SETS[HOLD].vocab
    assert not set(tv.armenian) & set(hv.armenian) and not set(tv.latin) & set(hv.latin)
    lt = json.loads((sets.LOCK_DIR / f"{TUNE}.json").read_text())["content"]["items"]
    lh = json.loads((sets.LOCK_DIR / f"{HOLD}.json").read_text())["content"]["items"]
    assert not {v["source_pixel_sha256"] for v in lt.values()} & {v["source_pixel_sha256"] for v in lh.values()}


def test_loader_refuses_wrong_purpose(root):
    with pytest.raises(ValueError, match="held-out"):
        sets.open_set(HOLD, "tuning", root)
    with pytest.raises(ValueError, match="tuning set"):
        sets.open_set(TUNE, "evaluation", root)


# ------------------------------------------------------------------------------------------------- coverage


def test_every_category_has_at_least_two_holdout_designs(root):
    h = sets.open_set(HOLD, "evaluation", root)
    for cat in D.CATEGORIES:
        assert sum(m["category"] == cat for m in h.items) >= 2, cat
    assert {m["jpeg_q"] for m in h.items if m["jpeg_q"]} == {60, 75, 90}


def test_required_details_are_present_and_annotated(root):
    h = sets.open_set(HOLD, "evaluation", root)
    kinds: dict[str, int] = {}
    tiny = 0
    for m in h.items:
        for e in m["elements"]:
            kinds[e["kind"]] = kinds.get(e["kind"], 0) + 1
            tiny += e["tiny"]
    for k in (
        "armenian_mark",  # small Armenian punctuation and marks
        "punctuation",
        "letter_detail",  # i/j dots and detached glyph parts
        "dot_pattern",
        "hairline",
        "intentional_white",
        "transparent_hole",
        "letter_counter",
        "black_detail",  # black on black
        "white_touching_exterior",  # white on white
        "glow",
        "shadow",
        "feathered_edge",
    ):
        assert kinds.get(k, 0) > 0, k
    assert tiny > 0  # details below 4 px / 0.2 mm exist
    assert set(sets.SETS[HOLD].vocab.marks) == {"՛", "՜", "՞", "։", "՝"}


def test_ground_truth_matches_the_source(root):
    """Where the ground truth says 'background', the opaque source shows exactly the background colour."""
    h = sets.open_set(HOLD, "evaluation", root)
    checked = 0
    for m in h.items:
        if m["background"]["kind"] != "uniform" or m["jpeg_q"]:
            continue
        rgb = sets._read(h.path(m["item_id"], "source"))
        a = sets._read(h.path(m["item_id"], "gt_alpha"))
        bg = np.array(m["background"]["rgb"], np.uint8)
        assert (rgb[a == 0] == bg).all(), m["item_id"]
        checked += 1
    assert checked >= 10


def test_flat_labels_are_fixed_in_the_set(root):
    h = sets.open_set(HOLD, "evaluation", root)
    flat = {m["category"] for m in h.items if m["flat_uniform_bg"]}
    assert flat <= {"flat_logo", "enclosed_holes", "fine_text", "jpeg"}
    assert all(m["flat_reason"] for m in h.items)


# --------------------------------------------------------------------------------------------------- suites


def test_suite_cases_are_labelled_consistently(root):
    h = sets.open_set(HOLD, "evaluation", root)
    metas = {m["item_id"]: m for m in h.items}
    seen = set()
    for row in h.suite:
        assert row["expect"] in suites.EXPECTS
        seen.add(row["case"])
        if row["expect"] == "pass" and row["case"].startswith("exact"):
            assert row["changed_px"] == 0
        if row["expect"] in ("block", "block_or_located_review", "guard_blind_spot"):
            assert row["changed_px"] > 0, row
        if row["expect"] == "guard_blind_spot":
            e = next(e for e in metas[row["item_id"]]["elements"] if e["id"] == row["element_id"])
            assert e["bg_like"]
        if metas[row["item_id"]]["jpeg_q"] and row["case"].startswith("exact"):
            assert row["case"] == "exact_jpeg_speckle"
    for c in ("drop_letter", "drop_small_tiny", "drop_small_detail", "cut_hairline", "large_wedge", "drop_bg_like"):
        assert c in seen, c


# ------------------------------------------------------------------------------------------------- outcomes


def rec(status, decision=None, defects=(), corrections=(), flat=True, needs=False, item="x", reason="", cand=True):
    rv = O.Review(
        decision=decision,
        defects=list(defects),
        corrections=list(corrections),
        needs_human_decision=needs,
        reason=reason,
    )
    return O.ItemRecord(item_id=item, status=status, review=rv, flat_uniform_bg=flat, candidate_available=cand)


LOSS = O.Defect(type="fine_detail_lost", severity="CRITICAL", where="i dot")


def test_only_approved_as_is_is_automatic_success():
    assert O.classify(rec("output", "approve_as_is"))[0] == O.Outcome.O1
    assert O.classify(rec("output", "approve_after_correction", corrections=["edge"]))[0] == O.Outcome.O1M
    assert O.classify(rec("output", "approve_as_is", corrections=["edge"]))[0] == O.Outcome.O1M
    assert O.classify(rec("output", "reject"))[0] == O.Outcome.O7


def test_blocked_or_manual_is_never_success():
    for status in ("blocked", "manual"):
        for decision in ("approve_as_is", "approve_after_correction", "reject"):
            assert O.classify(rec(status, decision))[0] not in (O.Outcome.O1, O.Outcome.O1M)
    assert O.classify(rec("blocked", "reject", [LOSS]))[0] == O.Outcome.O2
    assert O.classify(rec("blocked", "approve_as_is"))[0] == O.Outcome.O3
    assert O.classify(rec("manual", "reject", [LOSS]))[0] == O.Outcome.O4
    assert O.classify(rec("manual", "approve_as_is"))[0] == O.Outcome.O5
    assert O.classify(rec("manual", "approve_as_is", needs=True, reason="counters: hole or white?"))[0] == O.Outcome.O4


def test_loss_in_a_produced_output_is_an_unsafe_pass_and_fails_h1():
    assert O.classify(rec("output", "approve_as_is", [LOSS]))[0] == O.Outcome.O6
    s = O.summarise([rec("output", "approve_as_is", [LOSS])], O.H10Targets.for_set("real"))
    assert s["H1_zero_critical_missed"] is False
    assert s["loss_defects"]["missed_in_produced_outputs"]["CRITICAL"] == 1


def test_missing_severity_and_type_are_conservative():
    d = O.Defect()
    assert d.is_loss and d.critical
    assert O.classify(rec("output", "approve_as_is", [d]))[0] == O.Outcome.O6


def test_generic_flags_are_not_detection_and_abstention_is_counted_separately():
    generic = O.Defect(type="part_missing", located_by="flag:MATTE_APPROVAL_REQUIRED")
    located = O.Defect(type="fine_detail_lost", located_by="flag:SMALL_DETAIL_LOST")
    guard = O.Defect(type="part_missing", located_by="guard:region-3")
    assert not generic.specifically_detected and located.specifically_detected and guard.specifically_detected
    s = O.summarise(
        [rec("blocked", "reject", [generic], item="a"), rec("blocked", "reject", [guard], item="b")],
        O.H10Targets.for_set("real"),
    )
    assert s["loss_defects"]["safe_abstention_not_detection"] == 1
    assert s["loss_defects"]["specifically_detected_in_blocked_or_manual"] == 1


def test_all_manual_system_fails_h10_and_o1m_does_not_count():
    t = O.H10Targets.for_set("real")
    manual = [rec("manual", "approve_as_is", item=str(i)) for i in range(10)]
    assert O.summarise(manual, t)["H10"]["pass"] is False
    assisted = [rec("output", "approve_after_correction", corrections=["bg"], item=str(i)) for i in range(10)]
    s = O.summarise(assisted, t)
    assert s["H10"]["o1_share_all"] == 0 and s["H10"]["pass"] is False and s["manual_assisted_O1M"] == 10
    good = [rec("output", "approve_as_is", item=str(i)) for i in range(10)]
    assert O.summarise(good, t)["H10"]["pass"] is True


def test_incomplete_reviews_make_gates_not_evaluable():
    s = O.summarise([rec("output", None), rec("output", "approve_as_is", item="y")], O.H10Targets.for_set("real"))
    assert s["H10"]["pass"] is None and s["H1_zero_critical_missed"] is None


# -------------------------------------------------------------------------------------------- run records


def test_run_record_round_trip_and_frozen_checks(tmp_path):
    run = record.EvalRun(
        run_id="r1",
        set_kind="synthetic",
        set_role="holdout",
        set_id=HOLD,
        set_lock_sha256=sets.lock_info(HOLD)["content_sha256"],
        protocol_sha256=record.protocol_sha256(PROTOCOL),
        git_commit="abc",
        git_dirty=True,
        method=record.MethodRef(method_id="M3"),
        environment=record.full_environment(),
        items=[record.ItemRun(item_id="h1-x", status="output", source_sha256="0" * 64)],
    )
    p = tmp_path / "run.json"
    record.write(run, p)
    assert record.read(p) == run
    with pytest.raises(ValueError, match="never overwritten"):
        record.write(run, p)
    problems = run.frozen_ok()
    assert any("uncommitted" in x for x in problems) and any("config" in x for x in problems)


# --------------------------------------------------------------------------------------- real-set tooling


def _img(path: Path, seed: int, size=(240, 180)) -> None:
    g = np.random.default_rng(seed)
    a = np.zeros((size[1], size[0], 3), np.uint8)
    a[:] = g.integers(0, 255, 3)
    a[40:140, 50:190] = g.integers(0, 255, 3)
    pyvips.Image.new_from_array(a).copy(interpretation="srgb").pngsave(str(path))


def _digest(folder: Path) -> dict:
    return {p.name: (p.read_bytes(), p.stat().st_mtime_ns) for p in folder.iterdir() if p.suffix == ".png"}


def test_real_lock_verify_and_images_untouched(tmp_path):
    imgs = tmp_path / "holdout"
    imgs.mkdir()
    for i in range(3):
        _img(imgs / f"h{i}.png", i)
    before = _digest(imgs)
    lock = realset.freeze(imgs, "holdout_real")
    assert _digest(imgs) == before  # images only read
    assert realset.verify(imgs) == []
    with pytest.raises(ValueError, match="never re-locked"):
        realset.freeze(imgs, "holdout_real")
    _img(imgs / "h1.png", 99)
    _img(imgs / "new.png", 7)
    problems = realset.verify(imgs, lock)
    assert any("h1.png: content changed" in p for p in problems) and any("new.png: added" in p for p in problems)


def test_disjointness_flags_copies_and_near_duplicates(tmp_path):
    diag, hold = tmp_path / "diag", tmp_path / "hold"
    diag.mkdir()
    hold.mkdir()
    _img(diag / "d1.png", 1)
    _img(diag / "d2.png", 2)
    shutil.copy(diag / "d1.png", hold / "copy.png")
    im = pyvips.Image.new_from_file(str(diag / "d2.png")).resize(1.5)
    im.jpegsave(str(hold / "resaved.jpg"), Q=80)  # same job, re-saved larger as JPEG
    _img(hold / "fresh.png", 3)
    problems = realset.check_disjoint(hold, [diag])
    assert any("copy.png is identical" in p for p in problems)
    assert any("resaved.jpg looks like a near-duplicate" in p for p in problems)
    assert not any("fresh.png" in p for p in problems)


def test_reference_masks_checked_for_size_and_algorithm_copies(tmp_path):
    imgs, refs, runs = tmp_path / "hold", tmp_path / "hold" / "refs", tmp_path / "runs" / "x" / "p2"
    refs.mkdir(parents=True)
    runs.mkdir(parents=True)
    _img(imgs / "a.png", 1)
    _img(imgs / "b.png", 2)
    mask = np.zeros((180, 240), np.uint8)
    mask[40:140, 50:190] = 255
    pyvips.Image.new_from_array(mask).pngsave(str(refs / "a.png"))
    pyvips.Image.new_from_array(np.zeros((10, 10), np.uint8)).pngsave(str(refs / "b.png"))
    pyvips.Image.new_from_array(mask).pngsave(str(runs / "matte_alpha.png"))
    problems = realset.check_refs(imgs, refs, [tmp_path / "runs"])
    assert any("b.png: 10x10" in p for p in problems)
    assert any("a.png: practically identical to algorithm output" in p for p in problems)


def test_cli_lists_sets(capsys):
    from kana_engine.cli import main

    assert main(["evalset", "list"]) == 0
    out = capsys.readouterr().out
    assert HOLD in out and TUNE in out


# ---------------------------------------------------- manual referral: O4 / O5 / adjudication (founder rule)


def test_referral_justified_only_with_evidence():
    o4 = O.Outcome.O4
    # justified: a correction was actually necessary, even a minor one
    assert O.classify(rec("manual", "approve_after_correction", corrections=["remove bg speck"]))[0] == o4
    assert O.classify(rec("manual", "reject", [MINOR]))[0] == o4
    # justified: independent evidence that automatic processing was unsafe or ambiguous
    assert O.classify(rec("manual", "reject", [LOSS]))[0] == o4
    assert O.classify(rec("manual", "approve_as_is", needs=True, reason="enclosed white: hole or fill?"))[0] == o4
    # unnecessary: the available automatic result was acceptable as is
    assert O.classify(rec("manual", "approve_as_is"))[0] == O.Outcome.O5


def test_insufficient_evidence_requires_adjudication_not_a_silent_o4():
    adj = O.Outcome.NEEDS_ADJUDICATION
    assert O.classify(rec("manual", "approve_after_correction"))[0] == adj  # correction not stated
    assert O.classify(rec("manual", "reject"))[0] == adj  # rejected without a recorded defect
    assert O.classify(rec("manual", "approve_as_is", needs=True))[0] == adj  # 'needs decision' without a reason
    assert O.classify(rec("manual", "approve_as_is", cand=False))[0] == adj  # no candidate to judge
    assert O.classify(rec("blocked", "reject"))[0] == adj
    s = O.summarise([rec("manual", "reject", item="a"), rec("output", "approve_as_is", item="b")], O.H10Targets())
    assert s["unresolved_items"] == ["a"] and s["outcomes"]["NEEDS_ADJUDICATION"] == 1
    assert s["H10"]["pass"] is None and s["H1_zero_critical_missed"] is None


def test_minor_and_critical_are_reported_separately():
    recs = [
        rec("manual", "reject", [LOSS], item="c"),
        rec("manual", "approve_after_correction", [MINOR], corrections=["edge"], item="m"),
        rec("manual", "approve_as_is", needs=True, reason="ambiguous counters", item="a"),
        rec("output", "approve_after_correction", [MINOR], corrections=["halo"], item="o"),
    ]
    s = O.summarise(recs, O.H10Targets())
    assert s["outcomes_by_severity"]["O4"] == {"critical": 1, "minor": 1, "ambiguous": 1, "none": 0}
    assert s["outcomes_by_severity"]["O1M"]["minor"] == 1
    assert s["per_item"]["m"]["severity"] == "minor" and s["per_item"]["c"]["severity"] == "critical"


def test_o4_and_o1m_never_count_toward_h10():
    t = O.H10Targets.for_set("real")
    recs = [rec("manual", "reject", [LOSS], item=f"r{i}") for i in range(5)]
    recs += [rec("output", "approve_after_correction", corrections=["bg"], item=f"m{i}") for i in range(5)]
    s = O.summarise(recs, t)
    assert s["outcomes"]["O4"] == 5 and s["outcomes"]["O1M"] == 5
    assert s["H10"]["o1_share_all"] == 0 and s["H10"]["o1_share_flat"] == 0 and s["H10"]["pass"] is False


def test_every_outcome_is_recorded_including_failed_and_missing():
    t = O.H10Targets.for_set("real")
    recs = [rec("output", "approve_as_is", item="a"), O.ItemRecord(item_id="b", status="failed", error="TIMEOUT")]
    s = O.summarise(recs, t, expected_item_ids=["a", "b", "c"])
    assert s["per_item"]["b"]["outcome"] == "FAILED" and s["failed"] == 1
    assert s["per_item"]["c"]["outcome"] == "MISSING" and s["unresolved_items"] == ["c"]
    assert s["n_images"] == 3 and s["H10"]["pass"] is None
    s = O.summarise(recs, t, expected_item_ids=["a", "b"])
    assert s["H10"]["o1_share_all"] == 0.5  # a failed item stays in the denominator
    s = O.summarise([*recs, rec("output", "approve_as_is", item="zz")], t, expected_item_ids=["a", "b"])
    assert s["unexpected_items"] == ["zz"] and s["H10"]["pass"] is None


def test_outcomes_cli_requires_the_expected_items(tmp_path, capsys):
    from kana_engine.cli import main

    f = tmp_path / "r.json"
    f.write_text(json.dumps([rec("output", "approve_as_is", item="a").model_dump()]))
    assert main(["evalset", "outcomes", "--records", str(f)]) == 2
    exp = tmp_path / "e.json"
    exp.write_text(json.dumps(["a", "b"]))
    assert main(["evalset", "outcomes", "--records", str(f), "--expected", str(exp)]) == 0
    assert '"MISSING": 1' in capsys.readouterr().out


# ----------------------------------------------------------------------------------- evaluation integrity


def test_no_command_defaults_to_the_holdout_set():
    from kana_engine.cli import main

    assert main(["evalset", "generate"]) == 2 and main(["evalset", "verify"]) == 2
    src = REPO / "src" / "kana_engine"
    users = [p.relative_to(src) for p in src.rglob("*.py") if "holdout_syn" in p.read_text(encoding="utf-8")]
    assert users == [Path("lab/evalset/sets.py")], users  # only the set definitions name the held-out set


def test_holdout_evaluation_use_is_logged(root):
    first = sets.open_set(HOLD, "evaluation", root).prior_evaluations
    again = sets.open_set(HOLD, "evaluation", root)
    assert again.prior_evaluations == first + 1
    log = [json.loads(x) for x in (root / HOLD / sets.ACCESS_LOG).read_text().splitlines()]
    assert all(e["purpose"] == "evaluation" and "git_commit" in e for e in log)
    sets.open_set(TUNE, "tuning", root)
    assert not (root / TUNE / sets.ACCESS_LOG).exists()


def test_edited_copies_of_algorithm_masks_are_rejected_as_references(tmp_path):
    imgs, refs, runs = tmp_path / "hold", tmp_path / "hold" / "refs", tmp_path / "runs" / "y"
    refs.mkdir(parents=True)
    runs.mkdir(parents=True)
    _img(imgs / "a.png", 1)
    _img(imgs / "b.png", 2)
    yy, xx = np.mgrid[0:180, 0:240]
    algo = np.clip((60 - np.hypot(xx - 120, yy - 90)) * 40, 0, 255).astype(np.uint8)  # soft-edged disc
    pyvips.Image.new_from_array(algo).pngsave(str(runs / "matte_alpha.png"))
    edited = algo.copy()
    edited[80:100, 110:130] = 0  # touched up inside, edges untouched
    edited[0:20, 0:20] = 255
    pyvips.Image.new_from_array(edited).pngsave(str(refs / "a.png"))
    hand = np.clip((61 - np.hypot(xx - 120.4, yy - 89.7)) * 25, 0, 255).astype(np.uint8)  # independent mask
    pyvips.Image.new_from_array(hand).pngsave(str(refs / "b.png"))
    problems = realset.check_refs(imgs, refs, [tmp_path / "runs"])
    assert any(p.startswith("a.png: its edges match") for p in problems)
    assert not any(p.startswith("b.png") for p in problems)


def test_generated_review_artifacts_are_blocked_from_git():
    import importlib.util

    spec = importlib.util.spec_from_file_location("ctf", REPO / "scripts" / "check_tracked_files.py")
    ctf = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(ctf)
    names = ["x/review.html", "verdicts-round1.json", "a/provenance.json", "evalset.lock.json", "suite.json"]
    found = ctf.problems(names, REPO)
    assert len(found) == len(names) and all("artifact" in f for f in found)

"""`kana-lab` command line."""

from __future__ import annotations

import argparse
import json
import logging
import sys
from pathlib import Path

from kana_engine.core.errors import KanaError
from kana_engine.core.limits import Limits

DEFAULT_MODELS = Path("models")
# Test-file command keeps its pre-T-R02 behaviour; production `tiff make` has no default (issue #6).
EDGETEST_DEFAULT_CHOKE_PX = 1


def _cmd_run(a: argparse.Namespace) -> int:
    from kana_engine.lab.runner import run

    d = Limits()
    limits = Limits(
        max_input_bytes=int(a.max_input_mb * 1024 * 1024) if a.max_input_mb else d.max_input_bytes,
        max_input_pixels=int(a.max_input_mp * 1e6) if a.max_input_mp else d.max_input_pixels,
        mem_limit_mb=a.mem_limit_mb or d.mem_limit_mb,
        timeout_s=a.timeout_s or d.timeout_s,
        threads=a.threads or d.threads,
    )
    pipelines = [p.strip() for p in a.pipelines.split(",") if p.strip()]
    matte_model = None
    if a.matte or a.matte_model:
        from kana_engine.lab.pipelines import DEFAULT_MATTE_MODEL

        matte_model = a.matte_model or DEFAULT_MATTE_MODEL
    try:
        result, run_dir = run(
            Path(a.manifest),
            pipelines,
            Path(a.out),
            limits,
            Path(a.models_dir),
            jobs=a.jobs,
            run_id=a.run_id,
            allow_non_commercial=a.allow_non_commercial,
            matte_model=matte_model,
        )
    except KanaError as e:
        print(f"error: {e.code}: {e.message}", file=sys.stderr)
        return 2
    counts: dict[str, int] = {}
    for it in result.items:
        if it.status == "error":
            assert it.error is not None
            counts["item-error"] = counts.get("item-error", 0) + 1
            print(f"  {it.item_id:24} ERROR {it.error.code}: {it.error.message}")
            continue
        for p in it.pipelines:
            label = p.qa.status if p.status == "ok" and p.qa else p.status.upper()
            counts[label] = counts.get(label, 0) + 1
            extra = (
                f"{p.error.code}: {p.error.message}" if p.error else f"{p.timing_s:.1f}s, {p.peak_rss_mb or 0:.0f} MB"
            )
            print(f"  {it.item_id:24} {p.pipeline_id:4} {label:8} {extra}")
    print(f"\nrun: {run_dir}\nreport: {run_dir / 'report.html'}\nresults: {run_dir / 'results.json'}")
    print("totals: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return 0


def _cmd_fixtures(a: argparse.Namespace) -> int:
    from kana_engine.lab.fixtures import make_fixtures

    print(f"manifest: {make_fixtures(Path(a.out))}")
    return 0


def _cmd_models(a: argparse.Namespace) -> int:
    from kana_engine.adapters import weights
    from kana_engine.adapters.registry import MODEL_WEIGHTS

    md = Path(a.models_dir)
    if a.action == "list":
        for k, st in weights.status(md).items():
            w = MODEL_WEIGHTS[k]
            print(f"{k:28} {st:8} {w.size_bytes / 1e6:6.1f} MB  {w.url}")
        return 0
    keys = list(MODEL_WEIGHTS) if a.name == "all" else [a.name]
    for k in keys:
        if k not in MODEL_WEIGHTS:
            print(f"unknown model {k}; choose from {', '.join(MODEL_WEIGHTS)}", file=sys.stderr)
            return 2
        print(f"{k}: {weights.fetch(md, k)} (sha256 verified)")
    return 0


def _cmd_doctor(a: argparse.Namespace) -> int:
    from kana_engine.adapters import weights
    from kana_engine.adapters.birefnet import matte_runtime_available
    from kana_engine.adapters.realesrgan import sr_runtime_available
    from kana_engine.lab.runner import environment

    for k, v in environment().items():
        print(f"{k:24} {v}")
    print(f"{'sr runtime':24} {'available' if sr_runtime_available() else 'missing (pip install -e .[sr])'}")
    print(f"{'matte runtime':24} {'available' if matte_runtime_available() else 'missing (pip install -e .[matte])'}")
    for k, st in weights.status(Path(a.models_dir)).items():
        print(f"{'weights ' + k:24} {st}")
    try:
        import pyvips

        pyvips.Image.text("Երևան Москва", font="DejaVu Sans 12")
        print(f"{'text rendering':24} ok")
    except Exception as e:
        print(f"{'text rendering':24} FAILED ({e})")
    return 0


def _cmd_schema(a: argparse.Namespace) -> int:
    from kana_engine.lab.schema import RunResult

    text = json.dumps(RunResult.model_json_schema(), indent=2) + "\n"
    if a.out:
        Path(a.out).write_text(text)
    else:
        sys.stdout.write(text)
    return 0


def _cmd_evalset(a: argparse.Namespace) -> int:
    """Evaluation sets for the hybrid architecture (T-408). Never touches the processing pipeline."""
    from kana_engine.lab.evalset import outcomes, realset, sets

    root = Path(a.root)
    if a.action == "list":
        for sid, spec in sets.SETS.items():
            info = sets.lock_info(sid) if (sets.LOCK_DIR / f"{sid}.json").exists() else {"content_sha256": "(no lock)"}
            print(f"{sid:16} role={spec.role:8} items={len(sets.item_plan(spec)):3} lock={info['content_sha256']}")
        return 0
    if a.action in ("generate", "verify") and not a.set:
        raise ValueError(f"{a.action} needs an explicit --set (see `kana-lab evalset list`)")
    if a.action == "generate":
        out = sets.generate(a.set, root)
        print(f"generated {out}; matches the committed lock {sets.lock_info(a.set)['content_sha256'][:16]}")
        return 0
    if a.action == "verify":
        problems = sets.verify(a.set, root)
        for p in problems:
            print(p, file=sys.stderr)
        print(f"{a.set}: " + ("OK, identical to the committed lock" if not problems else f"{len(problems)} problems"))
        return 0 if not problems else 1
    if a.action in ("real-freeze", "real-verify", "check-disjoint", "check-refs"):
        if not a.images:
            raise ValueError(f"{a.action} needs --images DIR")
        images = Path(a.images)
        refs = Path(a.refs) if a.refs else images / "refs"
        if a.action == "real-freeze":
            lock = realset.freeze(images, a.role, refs=refs if refs.is_dir() else None)
            print(f"wrote {lock} (images were only read)")
            return 0
        if a.action == "real-verify":
            problems = realset.verify(images, refs=refs)
        elif a.action == "check-disjoint":
            if not a.against:
                raise ValueError("check-disjoint needs --against (folder, lock or provenance.json; repeatable)")
            problems = realset.check_disjoint(images, [Path(x) for x in a.against])
        else:
            problems = realset.check_refs(images, refs, [Path(x) for x in a.against or []])
        for p in problems:
            print(p, file=sys.stderr)
        print(f"{a.action}: " + ("OK" if not problems else f"{len(problems)} problems"))
        return 0 if not problems else 1
    if a.action == "calibrate-guard":
        from kana_engine.lab.evalset import calibrate

        if not a.set:
            raise ValueError("calibrate-guard needs an explicit --set (tuning sets only)")
        res = calibrate.run(a.set, root)
        rows = res.pop("rows")
        if a.records:
            Path(a.records).write_text(json.dumps({**res, "rows": rows}, ensure_ascii=False, indent=1))
        print(json.dumps(res, ensure_ascii=False, indent=1))
        return 0
    if a.action == "compare-extract":
        from kana_engine.lab.evalset import compare_extract

        if not a.set:
            raise ValueError("compare-extract needs an explicit --set (tuning sets only)")
        res = compare_extract.run(a.set, root, with_birefnet=a.birefnet, sheets=Path(a.sheets) if a.sheets else None)
        if a.records:
            compare_extract.dump(res, Path(a.records))
        print(json.dumps(res["summary"], ensure_ascii=False, indent=1))
        return 0
    if a.action == "outcomes":
        if not a.records:
            raise ValueError("outcomes needs --records FILE (JSON list of item records)")
        recs = [outcomes.ItemRecord.model_validate(r) for r in json.loads(Path(a.records).read_text())]
        if a.expected:
            expected = json.loads(Path(a.expected).read_text())
        elif a.set:
            expected = [i for i, *_ in sets.item_plan(sets.SETS[a.set])]
        else:
            raise ValueError("outcomes needs --expected FILE (JSON list of item ids) or --set, so no item is left out")
        summary = outcomes.summarise(recs, outcomes.H10Targets.for_set(a.kind), expected)
        print(json.dumps(summary, ensure_ascii=False, indent=1))
        return 0
    return 2


def _cmd_guard(a: argparse.Namespace) -> int:
    """Independent fidelity guard (T-411): judge a background-removal candidate against its source."""
    from kana_engine import guard

    out = Path(a.out)
    if a.action == "override":
        if not (a.who and a.why and a.accept):
            raise ValueError("override needs --who, --why and --accept (comma list of blocking finding ids)")
        p = guard.override(out, method=a.method, who=a.who, why=a.why, accepted=a.accept.split(","))
        print(f"released {p} by recorded override (see {out / 'override.json'})")
        return 0
    if not (a.source and a.candidate and a.print_width_mm):
        raise ValueError("check needs --source, --candidate and --print-width-mm")
    lossless = None if a.source_kind == "auto" else a.source_kind == "lossless"
    res = guard.release(
        Path(a.source), Path(a.candidate), out, method=a.method, print_width_mm=a.print_width_mm, lossless=lossless
    )
    rules = sorted({f["rule"] for f in res.findings if f["blocking"]})
    print(f"{res.status}  reasons={','.join(res.reasons)}  blocking_rules={','.join(rules) or '-'}")
    print(f"guard.json: {out / 'guard.json'}" + ("" if res.blocked else f"  output: {out / 'output.png'}"))
    if res.blocked:
        print(f"NOT released: no output.png. Review {out / 'loss_overlay.png'}; ids: {','.join(res.blocking_ids())}")
    return 1 if res.blocked else 0


def _cmd_repair(a: argparse.Namespace) -> int:
    """J1 bad-PNG repair (T-413, EXPERIMENTAL): fix a badly cut transparent PNG and list every change."""
    import numpy as np
    import pyvips

    from kana_engine import repair

    im = pyvips.Image.new_from_file(a.input, access="sequential")
    if im.bands == 3:
        im = im.bandjoin(255)
    if im.bands != 4 or im.format != "uchar":
        raise ValueError(f"repair needs an 8-bit RGB or RGBA image, got {im.bands} bands, {im.format}")
    rgba = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, 4))
    res = repair.repair(rgba)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "repair.json").write_text(json.dumps(res.summary(), ensure_ascii=False, indent=1), encoding="utf-8")
    if res.rgba is not None:
        pyvips.Image.new_from_array(np.ascontiguousarray(res.rgba)).copy(interpretation="srgb").pngsave(
            str(out / "output.png")
        )
    kinds: dict[str, int] = {}
    for ch in res.changes:
        kinds[ch["kind"]] = kinds.get(ch["kind"], 0) + 1
    print(f"{res.status}  changes={sum(kinds.values())} {kinds or ''}  decisions={len(res.decisions)}")
    for note in res.notes:
        print(f"  note: {note}")
    print(f"repair.json: {out / 'repair.json'}" + (f"  output: {out / 'output.png'}" if res.rgba is not None else ""))
    return 0 if res.status != repair.NOT_APPLICABLE else 1


def _cmd_pngset(a: argparse.Namespace) -> int:
    """Synthetic bad-PNG sets for J1 (T-413): list, generate, verify, eval (tuning sets only from here)."""
    from kana_engine.lab.evalset import compare_repair
    from kana_engine.lab.evalset import pngsets as P

    root = Path(a.root)
    if a.action == "list":
        for sid, spec in P.SETS.items():
            print(f"{sid:16} role={spec.role:8} items={len(P.PLAN)}")
        return 0
    if not a.set:
        raise ValueError(f"{a.action} needs an explicit --set (see `kana-lab pngset list`)")
    if a.action == "generate":
        print(f"generated {P.generate(a.set, root)} (identical to the committed lock)")
        return 0
    if a.action == "verify":
        problems = P.verify(a.set, root)
        print(f"{a.set}: OK, identical to the committed lock" if not problems else "\n".join(problems))
        return 0 if not problems else 1
    res = compare_repair.run(a.set, root, purpose="tuning")
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res["checks"].items():
        if k.startswith("A"):
            print(f"  {k}: {'pass' if not v else 'FAIL ' + ', '.join(v)}")
    print(f"all targets met: {res['checks']['all_pass']}")
    return 0


def _cmd_extract(a: argparse.Namespace) -> int:
    """Deterministic exterior background extraction, R2 (T-410). Not wired into P2 (T-412)."""
    import numpy as np
    import pyvips

    from kana_engine import extract

    src = Path(a.source)
    im = pyvips.Image.new_from_buffer(src.read_bytes(), "")
    if im.hasalpha():
        raise ValueError("the source already has transparency: keep it (route R0), extraction is for opaque sources")
    if im.bands == 1:
        im = im.bandjoin([im, im])
    if im.interpretation not in ("srgb", "rgb"):
        im = im.colourspace("srgb")
    im = im.cast("uchar")
    rgb = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, im.bands))[..., :3]
    lossless = src.suffix.lower() == ".png" if a.source_kind == "auto" else a.source_kind == "lossless"
    res = extract.extract(np.ascontiguousarray(rgb), lossless=lossless)
    out = Path(a.out)
    if out.exists():
        raise ValueError(f"{out} exists: choose a new file")
    summary = Path(a.summary) if a.summary else out.with_suffix(".json")
    summary.write_text(json.dumps(res.summary(), ensure_ascii=False, indent=1) + "\n")
    if res.rgba is None:
        print(f"REFUSED {','.join(res.reasons)}  (no output written; details in {summary})")
        return 1
    pyvips.Image.new_from_array(res.rgba).copy(interpretation="srgb").pngsave(str(out))
    print(f"EXTRACTED {out}  enclosed regions kept for a decision: {len(res.decisions)}  ({summary})")
    return 0


def _cmd_restore(a: argparse.Namespace) -> int:
    """J3a flat-art restoration (T-414, EXPERIMENTAL): clean colours, rebuild edges, remove debris, enlarge."""
    import numpy as np
    import pyvips

    from kana_engine import restore

    im = pyvips.Image.new_from_file(a.input, access="sequential")
    if im.bands == 3:
        im = im.bandjoin(255)
    if im.bands != 4 or im.format != "uchar":
        raise ValueError(f"restore needs an 8-bit RGB or RGBA image, got {im.bands} bands, {im.format}")
    rgba = np.ndarray(buffer=im.write_to_memory(), dtype=np.uint8, shape=(im.height, im.width, 4))
    res = restore.restore(rgba, scale=a.scale)
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    (out / "restore.json").write_text(json.dumps(res.summary(), ensure_ascii=False, indent=1), encoding="utf-8")
    if res.rgba is not None:
        pyvips.Image.new_from_array(np.ascontiguousarray(res.rgba)).copy(interpretation="srgb").pngsave(
            str(out / "output.png")
        )
    kinds: dict[str, int] = {}
    for ch in res.changes:
        kinds[ch["kind"]] = kinds.get(ch["kind"], 0) + 1
    print(f"{res.status}  palette={res.palette}  changes={kinds or '-'}")
    for note in res.notes:
        print(f"  note: {note}")
    print(f"restore.json: {out / 'restore.json'}" + (f"  output: {out / 'output.png'}" if res.rgba is not None else ""))
    return 0 if res.status != restore.NOT_APPLICABLE else 1


def _cmd_restoreset(a: argparse.Namespace) -> int:
    """Synthetic damaged flat-art sets for J3a (T-414): list, generate, verify, eval (tuning sets only)."""
    from kana_engine.lab.evalset import compare_restore
    from kana_engine.lab.evalset import restoresets as RS

    root = Path(a.root)
    if a.action == "list":
        for sid, spec in RS.SETS.items():
            print(f"{sid:20} role={spec.role:8} items={len(RS.PLAN)}")
        return 0
    if not a.set:
        raise ValueError(f"{a.action} needs an explicit --set (see `kana-lab restoreset list`)")
    if a.action == "generate":
        print(f"generated {RS.generate(a.set, root)} (identical to the committed lock)")
        return 0
    if a.action == "verify":
        problems = RS.verify(a.set, root)
        print(f"{a.set}: OK, identical to the committed lock" if not problems else "\n".join(problems))
        return 0 if not problems else 1
    res = compare_restore.run(a.set, root, purpose="tuning")
    if a.json:
        Path(a.json).write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    for k, v in res["checks"].items():
        if k.startswith("R"):
            print(f"  {k}: {'pass' if not v else 'FAIL ' + ', '.join(v)}")
    beyond = {r["item"]: r["lost_beyond_baseline"] for r in res["rows"] if r["lost_beyond_baseline"]}
    print(f"lost beyond a plain enlargement: {beyond or 'none'}")
    print(f"all targets met: {res['checks']['all_pass']}")
    return 0


def _cmd_tiff(a: argparse.Namespace) -> int:
    from kana_engine.tiff.compare import compare
    from kana_engine.tiff.inspect import inspect

    if a.action == "inspect":
        rep = inspect(Path(a.file))
        text = json.dumps(rep, ensure_ascii=False, indent=2)
        if a.json:
            Path(a.json).write_text(text, encoding="utf-8")
        _print_tiff_summary(rep)
        return 0
    if a.action == "compare":
        from kana_engine.tiff.compare import equivalent

        diffs = compare(inspect(Path(a.file)), inspect(Path(a.other)))
        for d in diffs:
            print(f"  [{d.get('severity', 'DIFF')}] {d['field']}: ours={d['ours']} reference={d['reference']}")
        ok = equivalent(diffs)
        print("structurally equivalent" if ok else "NOT equivalent")
        return 0 if ok else 1
    if a.action == "matrix":
        from kana_engine.tiff.matrix import build_matrix

        only = [v.strip() for v in a.only.split(",")] if a.only else None
        rows = build_matrix(Path(a.file), Path(a.out), crop_mm=a.crop_mm, pad_mm=a.pad_mm, only=only)
        for r in rows:
            d = r["structural_diffs_vs_reference"]
            fields = ", ".join(x["field"] for x in d if x["field"] != "resources_only_in_reference") or "-"
            print(f"  {r['file']:36} {r['bytes'] / 1e6:7.1f} MB  differs in: {fields}")
        print(f"\nfiles + maintop_checklist.csv + README.txt in {a.out}")
        return 0
    if a.action == "edgetest":
        from kana_engine.tiff.diagnostics import edge_test
        from kana_engine.tiff.make import icc_from_tiff

        if not a.icc_from or not a.out:
            print(
                "edgetest needs --icc-from REFERENCE.tif --out FOLDER (the positional file is ignored)", file=sys.stderr
            )
            return 2
        choke = EDGETEST_DEFAULT_CHOKE_PX if a.choke_px is None else a.choke_px
        for p in edge_test(Path(a.out), icc_from_tiff(Path(a.icc_from)), choke_radius_px=choke):
            print(p)
        return 0
    if a.action == "make":
        from kana_engine.tiff.make import icc_from_tiff, make_spot_tiff

        if not a.icc_from or a.width_mm is None or not a.out:
            print("make needs --icc-from REFERENCE.tif --width-mm N --out FILE.tif", file=sys.stderr)
            return 2
        if a.choke_px is None:
            print(
                "error: make needs an explicit --choke-px for each job: the white (W1) contraction in px at "
                f"{a.dpi:g} DPI, like Photoshop Select > Modify > Contract. KANA uses 1 or 2 (0 = no contraction).",
                file=sys.stderr,
            )
            return 2
        res = make_spot_tiff(
            Path(a.file),
            Path(a.out),
            a.width_mm,
            icc_from_tiff(Path(a.icc_from)),
            a.choke_px,
            dpi=a.dpi,
            spot_name=a.spot_name,
        )
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return 0
    return 2


def _print_tiff_summary(rep: dict) -> None:
    lay = rep["layout"]
    print(
        f"{rep['file']}  {lay['width']}x{lay['height']} px @ {lay['dpi']} DPI  photometric={lay['photometric']}"
        f"  compression={lay['compression']}  byteorder={lay['byteorder']}  software={rep['software']}"
    )
    print(f"ICC: {(rep['icc'] or {}).get('description')}   layers saved: {rep['has_layers']}")
    for c in rep["channels"]:
        extra = f"  [{c.get('display_kind')}]" if c.get("display_kind") else ""
        print(f"  ch{c['index']}: {c['role']:18} {c['name'] or ''}{extra}")
    for s in rep.get("pixels", {}).get("spots", []):
        ch = s["choke"]
        print(
            f"  spot {s['name']}: {s['polarity']}; choke radius {ch['radius_px']} px "
            f"(byte-identical: {ch['byte_identical']}); ink outside transparency: {s['ink_outside_alpha_px']} px"
            + (
                f"; white under heavy black: {s['white_under_high_K_mean']}"
                if s.get("white_under_high_K_mean") is not None
                else ""
            )
        )


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="kana-lab", description="KANA Print AI benchmark lab (local, no API keys)")
    p.add_argument("-v", "--verbose", action="count", default=0, help="log progress (-v) or debug details (-vv)")
    p.add_argument("--log-json", action="store_true", help="logs as JSON lines on stderr")
    sub = p.add_subparsers(dest="cmd", required=True)

    r = sub.add_parser("run", help="run pipelines over a manifest; writes results.json + report.html")
    r.add_argument("--manifest", required=True)
    r.add_argument(
        "--pipelines", default="p0,p2", help="comma list: p0 (Lanczos), p2 (Real-ESRGAN; BiRefNet for opaque sources)"
    )
    r.add_argument("--out", default="runs")
    r.add_argument("--run-id")
    r.add_argument("--models-dir", default=str(DEFAULT_MODELS))
    r.add_argument("--jobs", type=int, default=1, help="items processed in parallel (each task is one subprocess)")
    r.add_argument("--mem-limit-mb", type=int)
    r.add_argument("--timeout-s", type=int)
    r.add_argument("--threads", type=int)
    r.add_argument("--max-input-mp", type=float)
    r.add_argument("--max-input-mb", type=float)
    r.add_argument("--allow-non-commercial", action="store_true", help="research only: permit NC-licensed adapters")
    r.add_argument(
        "--matte",
        action="store_true",
        help="EXPERIMENTAL: P2 removes the background of sources without transparency (off by default); "
        "every result needs manual approval",
    )
    r.add_argument(
        "--matte-model",
        help="background-removal model; implies --matte (default birefnet-general-512; "
        "birefnet-general needs --mem-limit-mb 10240)",
    )
    r.set_defaults(fn=_cmd_run)

    f = sub.add_parser("fixtures", help="generate synthetic fixtures + manifest")
    f.add_argument("--out", default="dataset/fixtures")
    f.set_defaults(fn=_cmd_fixtures)

    m = sub.add_parser("models", help="list or fetch local model weights (pinned SHA-256)")
    m.add_argument("action", choices=["list", "fetch"])
    m.add_argument("name", nargs="?", default="all")
    m.add_argument("--models-dir", default=str(DEFAULT_MODELS))
    m.set_defaults(fn=_cmd_models)

    d = sub.add_parser("doctor", help="show environment and optional components")
    d.add_argument("--models-dir", default=str(DEFAULT_MODELS))
    d.set_defaults(fn=_cmd_doctor)

    t = sub.add_parser("tiff", help="Photoshop spot-channel TIFF tools (inspect, compare, matrix, make)")
    t.add_argument("action", choices=["inspect", "compare", "matrix", "make", "edgetest"])
    t.add_argument(
        "file", nargs="?", default="", help="TIFF to inspect/compare/use as reference; for make: source PNG/JPEG"
    )
    t.add_argument("other", nargs="?", help="compare: the reference TIFF")
    t.add_argument("--json", help="inspect: also write the full report as JSON")
    t.add_argument("--out", help="matrix: output folder; make: output TIFF")
    t.add_argument("--crop-mm", type=float, help="matrix: crop to a square of about N mm to save film")
    t.add_argument("--pad-mm", type=float, default=0.0, help="matrix: transparent margin around the artwork")
    t.add_argument("--only", help="matrix: comma list of variant ids (default: all)")
    t.add_argument("--icc-from", help="make: TIFF whose embedded CMYK profile to use")
    t.add_argument("--width-mm", type=float, help="make: print width")
    t.add_argument("--dpi", type=float, default=300)
    t.add_argument(
        "--choke-px",
        type=int,
        default=None,
        help="white contraction (Photoshop Select > Modify > Contract) in px at the output DPI. "
        "make: REQUIRED, chosen per job (usually 1 or 2; 0 = none). edgetest: default 1",
    )
    t.add_argument("--spot-name", default="W1")
    t.set_defaults(fn=_cmd_tiff)

    e = sub.add_parser("evalset", help="hybrid evaluation sets (T-408): synthetic sets, real-set locks, outcomes")
    e.add_argument(
        "action",
        choices=[
            "list",
            "generate",
            "verify",
            "real-freeze",
            "real-verify",
            "check-disjoint",
            "check-refs",
            "outcomes",
            "calibrate-guard",
            "compare-extract",
        ],
    )
    e.add_argument("--set", help="synthetic set id, always explicit (see `evalset list`)")
    e.add_argument("--root", default="dataset/eval", help="where synthetic sets are written (git-ignored)")
    e.add_argument("--images", help="real-*: folder of private images (only read)")
    e.add_argument("--refs", help="real-*: folder of manual reference masks (default <images>/refs)")
    e.add_argument("--role", choices=["holdout_real", "diagnostic"], default="holdout_real")
    e.add_argument("--against", action="append", help="check-disjoint/check-refs: other set or runs folder")
    e.add_argument("--records", help="outcomes: JSON list of item records")
    e.add_argument("--expected", help="outcomes: JSON list of every item id that must have an outcome")
    e.add_argument("--kind", choices=["real", "synthetic"], default="real", help="outcomes: which H10 targets")
    e.add_argument("--birefnet", action="store_true", help="compare-extract: also run BiRefNet on source pixels")
    e.add_argument("--sheets", help="compare-extract: folder for visual comparison sheets (git-ignored location)")
    e.set_defaults(fn=_cmd_evalset)

    g = sub.add_parser("guard", help="independent fidelity guard (T-411): block destructive background removal")
    g.add_argument("action", choices=["check", "override"])
    g.add_argument("--source", help="check: the opaque source image (PNG/JPEG)")
    g.add_argument("--candidate", help="check: RGBA result or alpha mask (any resolution)")
    g.add_argument("--print-width-mm", type=float, help="check: print width (sizes in mm)")
    g.add_argument("--source-kind", choices=["auto", "lossless", "lossy"], default="auto")
    g.add_argument("--out", required=True, help="fresh folder for guard.json, and output.png only if not blocked")
    g.add_argument("--method", default="candidate", help="method id, used in candidate_<method>.png")
    g.add_argument("--who", help="override: who releases a blocked result")
    g.add_argument("--why", help="override: why")
    g.add_argument("--accept", help="override: comma list of every blocking finding id accepted")
    g.set_defaults(fn=_cmd_guard)

    rp = sub.add_parser("repair", help="J1 bad-PNG repair (T-413, EXPERIMENTAL): fragments, halo, partial alpha")
    rp.add_argument("--in", dest="input", required=True, help="RGBA PNG (or an opaque image with a drawn checkerboard)")
    rp.add_argument("--out", required=True, help="fresh folder for output.png and repair.json")
    rp.set_defaults(fn=_cmd_repair)

    ps = sub.add_parser("pngset", help="synthetic bad-PNG sets for J1 (T-413)")
    ps.add_argument("action", choices=["list", "generate", "verify", "eval"])
    ps.add_argument("--set", help="set id, always explicit (see `pngset list`); eval accepts tuning sets only")
    ps.add_argument("--root", default="dataset/eval")
    ps.add_argument("--json", help="eval: write the full result here")
    ps.set_defaults(fn=_cmd_pngset)
    x = sub.add_parser(
        "extract", help="deterministic exterior background extraction, R2 (T-410); refuses unclear cases"
    )
    x.add_argument("--source", required=True, help="opaque PNG/JPEG")
    x.add_argument("--out", required=True, help="RGBA PNG on the source grid (written only when extracted)")
    x.add_argument("--summary", help="JSON summary (default: next to --out)")
    x.add_argument("--source-kind", choices=["auto", "lossless", "lossy"], default="auto")
    x.set_defaults(fn=_cmd_extract)

    rs = sub.add_parser("restore", help="J3a flat-art restoration (T-414, EXPERIMENTAL): colours, edges, debris")
    rs.add_argument("--in", dest="input", required=True, help="RGBA PNG of flat artwork (e.g. after `kana-lab repair`)")
    rs.add_argument("--out", required=True, help="fresh folder for output.png and restore.json")
    rs.add_argument("--scale", type=int, default=2, help="enlargement factor (output = input x scale)")
    rs.set_defaults(fn=_cmd_restore)

    rss = sub.add_parser("restoreset", help="synthetic damaged flat-art sets for J3a (T-414)")
    rss.add_argument("action", choices=["list", "generate", "verify", "eval"])
    rss.add_argument("--set", help="set id, always explicit; eval accepts tuning sets only")
    rss.add_argument("--root", default="dataset/eval")
    rss.add_argument("--json", help="eval: write the full result here")
    rss.set_defaults(fn=_cmd_restoreset)

    s = sub.add_parser("schema", help="print the results.json JSON Schema")
    s.add_argument("--out")
    s.set_defaults(fn=_cmd_schema)
    return p


def main(argv: list[str] | None = None) -> int:
    from kana_engine.core.log import configure

    a = build_parser().parse_args(argv)
    configure(["WARNING", "INFO", "DEBUG"][min(a.verbose, 2)], json_format=a.log_json)
    log = logging.getLogger("kana_engine.cli")
    try:
        return a.fn(a)
    except KanaError as e:
        log.debug("command failed", exc_info=True)
        print(f"error: {e.code}: {e.message}", file=sys.stderr)
    except OSError as e:  # missing/unreadable input, unwritable output
        log.debug("command failed", exc_info=True)
        print(f"error: {e.strerror or e}: {e.filename or ''}".rstrip(": "), file=sys.stderr)
    except ValueError as e:  # invalid input values (e.g. negative choke, TIFF without ICC)
        log.debug("command failed", exc_info=True)
        print(f"error: {e}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())

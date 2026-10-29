#!/usr/bin/env python3
# RESEARCH SCRIPT (2026-10-29). Real-artwork review for T-402b (#18): docs/research/t402_real_review_protocol.md.
# Not imported anywhere. Runs the product path (`kana-lab run --pipelines p2 --matte`) unchanged.
# ruff: noqa: E501  (embedded CSS/HTML/JS and Markdown table rows)
"""Batch review of BiRefNet background removal on real customer artwork. Everything stays local.

The customer files are only read. Their SHA-256 is checked before and after the run, and the script stops
with an error if any of them changed. Nothing is uploaded: the review page has no external links, scripts or
fonts. No ground-truth IoU is computed, because real artwork has no verified reference mask. Every result
stays "manual approval required"; the page only records what a person saw.

Usage (from the repository root):
    uv run python research/t402_real_review.py init    --images dataset/real_review [--print-width-mm 280]
    uv run python research/t402_real_review.py run     --images dataset/real_review [--run-id ID] [--jobs 1]
                                                       [--set diagnostic|holdout]
    uv run python research/t402_real_review.py page    --run runs/real-review/ID
    uv run python research/t402_real_review.py summary --run runs/real-review/ID --verdicts verdicts.json
"""

from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import os
import re
import statistics
import subprocess
import sys
from html import escape
from pathlib import Path
from urllib.parse import quote

import pyvips

from kana_engine.lab.manifest import load_manifest, resolve

REPO = Path(__file__).resolve().parent.parent
PROTOCOL_DOC = "docs/research/t402_real_review_protocol.md"
IMAGE_EXT = {".jpg", ".jpeg", ".png"}
PREVIEW_SIDE = 1600
DEFAULT_OUT = Path("runs/real-review")

# Flags that point at a specific kind of problem. MATTE_APPROVAL_REQUIRED is on every result and
# MATTE_BUSY_BACKGROUND only says "no colour rule applied", so neither counts as having detected a defect.
SPECIFIC_FLAGS = ["MATTE_DROPPED_ARTWORK", "MATTE_REMOVED_KEPT_AREA", "MATTE_SOFT_AREA", "MATTE_DARK_RESTORED"]
GENERIC_FLAGS = ["MATTE_APPROVAL_REQUIRED", "MATTE_BUSY_BACKGROUND"]
FLAG_HELP = {
    "MATTE_APPROVAL_REQUIRED": "On every result: experimental, a person must approve it.",
    "MATTE_BUSY_BACKGROUND": "Background is not one plain colour, so no colour check ran: the alpha is the model's "
    "answer only (generic, not a specific defect).",
    "MATTE_DROPPED_ARTWORK": "Pixels that differ from the background colour were made transparent: a missing part, "
    "shadow or glow?",
    "MATTE_REMOVED_KEPT_AREA": "Background-coloured areas the model kept were removed: intentional white or "
    "background-coloured artwork?",
    "MATTE_SOFT_AREA": "Large semi-transparent area: glow, shadow, soft edge, or a blotchy patch.",
    "MATTE_DARK_RESTORED": "Enclosed near-black areas the model dropped were put back: design or background?",
}
# Defect types the reviewer can tick. The first group is loss of artwork (what T-402b counts as a "loss").
LOSS_DEFECTS = {
    "part_missing": "Part of the design removed",
    "fine_detail_lost": "Thin lines / small text lost or broken",
    "faded": "Design made semi-transparent (should be solid)",
    "white_artwork_removed": "Intentional white / background-coloured artwork removed",
    "glow_shadow_cut": "Glow or shadow cut or lost (M6 topic)",
}
OTHER_DEFECTS = {
    "background_left": "Unwanted background left (incl. filled letter counters)",
    "halo_fringe": "Halo / fringe visible on black or white",
    "other": "Other (see notes)",
}
SEVERITY = {
    "CRITICAL": "missing text, logo elements, important lines or intentional details, or a substantial transparency error",
    "MINOR": "small edge defect that does not materially change the artwork",
}
# The page loads nothing from the network: only local files (file:), inline styles/scripts and generated blobs.
CSP = (
    "default-src 'none'; img-src file: data: blob:; style-src 'unsafe-inline'; script-src 'unsafe-inline'; "
    "connect-src 'none'; font-src 'none'; form-action 'none'; base-uri 'none'; frame-src 'none'"
)
RESULTS = {"approve": "Approve as is", "touchup": "Approve after a small manual fix", "reject": "Reject (redo by hand)"}


# ----------------------------------------------------------------------------------------------- init


def _slug(stem: str, used: set[str]) -> str:
    s = re.sub(r"[^a-z0-9_-]+", "-", stem.lower()).strip("-_") or "img"
    s = ("r-" + s if not s[0].isalnum() else s)[:56]
    base, n = s, 2
    while s in used:
        s, n = f"{base}-{n}", n + 1
    used.add(s)
    return s


def cmd_init(images: Path, width_mm: float) -> int:
    manifest = images / "manifest.yaml"
    if manifest.exists():
        print(f"error: {manifest} already exists; edit it instead (nothing was changed)", file=sys.stderr)
        return 2
    files = sorted(p for p in images.iterdir() if p.is_file() and p.suffix.lower() in IMAGE_EXT)
    if not files:
        print(f"error: no .jpg/.jpeg/.png files in {images}", file=sys.stderr)
        return 2
    used: set[str] = set()
    lines = [
        "# Real-artwork review manifest (docs/research/t402_real_review_protocol.md).",
        "# Edit before the run, then do not change it after seeing results:",
        "#   print_width_mm  intended print width of this job",
        "#   class           C1 logo | C2 black-bg | C3 typography | C4 illustration | C5 photo/glow | X other",
        '#   notes           what must survive, e.g. "white star inside the logo is intentional"',
        "schema_version: 1",
        "defaults:",
        "  dpi: 300",
        "items:",
    ]
    for p in files:
        alpha = pyvips.Image.new_from_file(str(p)).hasalpha()
        lines += [
            f"  - id: {_slug(p.stem, used)}",
            f"    path: {json.dumps(p.name, ensure_ascii=False)}",
            "    class: X",
            f"    print_width_mm: {width_mm:g}",
            "    garments: [black, white]",
            "    consent: local_only",
            '    notes: ""' + ("  # source already has transparency: background removal will NOT run" if alpha else ""),
        ]
    manifest.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"wrote {manifest} with {len(files)} items; set print_width_mm, class and notes per item")
    return 0


# ------------------------------------------------------------------------------------------------ run


def _hash(p: Path) -> str:
    h = hashlib.sha256()
    with p.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _source_state(manifest_path: Path) -> dict[str, dict]:
    m, _ = load_manifest(manifest_path)
    out = {}
    for it in m.items:
        p = resolve(manifest_path, it)
        st = p.stat()
        out[it.id] = {"path": str(p), "sha256": _hash(p), "bytes": st.st_size, "mtime_ns": st.st_mtime_ns}
    return out


def _git_state() -> dict:
    def git(*a: str) -> str:
        r = subprocess.run(["git", *a], capture_output=True, text=True, check=False, cwd=REPO)  # noqa: S607
        return r.stdout.strip() if r.returncode == 0 else ""

    # Untracked files are ignored: the private image folders and run outputs are git-ignored anyway.
    return {"commit": git("rev-parse", "HEAD"), "dirty": bool(git("status", "--porcelain", "--untracked-files=no"))}


def cmd_run(
    images: Path, out_root: Path, run_id: str | None, jobs: int, models_dir: str | None, review_set: str
) -> int:
    manifest = images / "manifest.yaml"
    m, manifest_sha = load_manifest(manifest)  # validates before anything runs
    hosted = [i.id for i in m.items if i.consent == "hosted_ok"]
    if hosted:
        print(f"note: consent hosted_ok on {hosted}; this review is local only and never uploads", file=sys.stderr)
    git = _git_state()
    if review_set == "holdout" and (git["dirty"] or not git["commit"]):
        print("error: a held-out run needs a clean, committed checkout (frozen tool and criteria)", file=sys.stderr)
        return 2
    run_id = run_id or dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    run_dir = out_root / run_id
    if run_dir.exists():
        print(f"error: {run_dir} exists; choose another --run-id", file=sys.stderr)
        return 2
    before = _source_state(manifest)
    cmd = [str(Path(sys.executable).parent / "kana-lab"), "run", "--manifest", str(manifest), "--pipelines", "p2"]
    cmd += ["--matte", "--out", str(out_root), "--run-id", run_id, "--jobs", str(jobs)]
    if models_dir:
        cmd += ["--models-dir", models_dir]
    print("running:", " ".join(cmd), flush=True)
    rc = subprocess.run(cmd, check=False).returncode
    after = _source_state(manifest)
    changed = [k for k in before if before[k]["sha256"] != after[k]["sha256"]]
    (run_dir / "review").mkdir(parents=True, exist_ok=True)
    protocol = REPO / PROTOCOL_DOC
    provenance = {
        "set": review_set,
        "git": git,
        "command": cmd,
        "manifest_sha256": manifest_sha,
        "protocol_doc": {"path": PROTOCOL_DOC, "sha256": _hash(protocol) if protocol.is_file() else None},
        "sources": {"before": before, "after": after},
        "unchanged": not changed,
    }
    (run_dir / "review" / "provenance.json").write_text(json.dumps(provenance, indent=1))
    if changed:
        print(f"ERROR: source files changed during the run: {changed}", file=sys.stderr)
        return 1
    print(f"sources unchanged: {len(before)} files, SHA-256 identical before and after")
    if not (run_dir / "results.json").is_file():
        print(f"error: kana-lab exited {rc} without results.json", file=sys.stderr)
        return rc or 1
    build_page(run_dir)
    return 0


# ----------------------------------------------------------------------------------------------- page


def _thumb(src: Path, dst: Path) -> tuple[int, int]:
    """Preview at most PREVIEW_SIDE px; keeps alpha. Returns the source size."""
    full = pyvips.Image.new_from_file(str(src))
    if not dst.exists():
        dst.parent.mkdir(parents=True, exist_ok=True)
        pyvips.Image.thumbnail(str(src), PREVIEW_SIDE, height=PREVIEW_SIDE, size="down").pngsave(str(dst))
    return full.width, full.height


def _url(path: Path, base: Path) -> str:
    return quote(os.path.relpath(path, base).replace(os.sep, "/"))


def _item_data(run_dir: Path, it: dict, manifest_dir: Path) -> dict:
    rid = it["item_id"]
    rv = run_dir / "review" / rid
    src = manifest_dir / it["source"]["path"]  # stored relative to the manifest; absolute paths pass through
    d: dict = {
        "id": rid,
        "class": it["item_class"],
        "notes": it.get("notes", ""),
        "source": {
            "w": it["source"].get("width"),
            "h": it["source"].get("height"),
            "alpha": it["source"].get("has_alpha"),
        },
        "target": {
            "w": it["target"].get("width_px"),
            "h": it["target"].get("height_px"),
            "mm": it["target"]["width_mm"],
            "dpi": it["target"].get("dpi"),
        },
        "sha256": it["source"].get("sha256"),
        "adapters": [],
        "settings": {},
        "state": "ok",
        "error": None,
        "flags": [],
        "timing": {},
        "img": {},
    }
    if src.is_file():
        _thumb(src, rv / "original.png")
        d["img"]["original"] = _url(rv / "original.png", run_dir)
        d["img"]["original_full"] = _url(src, run_dir)
    if it["status"] == "error":
        d["state"], d["error"] = "error", it.get("error")
        return d
    p2 = next((p for p in it["pipelines"] if p["pipeline_id"] == "p2"), None)
    if p2 is None or p2["status"] != "ok":
        d["state"], d["error"] = (p2 or {}).get("status", "missing"), (p2 or {}).get("error")
        return d
    pdir = run_dir / "items" / rid / "p2"
    review_json = pdir / "matte_review.json"
    d["adapters"] = [f"{a['id']} ({a.get('version', '')})" for a in p2.get("adapters", [])]
    d["settings"] = {k: v for k, v in p2.get("params", {}).items() if not k.startswith("matte_")}
    d["timing"]["p2_total_s"] = p2.get("timing_s")
    d["timing"]["p2_peak_rss_mb"] = p2.get("peak_rss_mb")
    if not review_json.is_file():
        d["state"] = "not_matted"  # source already had transparency: background removal did not run
        return d
    rev = json.loads(review_json.read_text())
    t = rev.get("timing", {})
    d["timing"].update(
        inference_s=t.get("inference_s"),
        matte_stage_s=t.get("matte_stage_s"),
        matte_task_s=t.get("matte_task_s"),
        matte_peak_rss_mb=rev.get("matte_task_peak_rss_mb"),
    )
    d["model"] = rev.get("model")
    d["background"] = rev.get("background")
    d["alpha_mass_change"] = rev.get("alpha_mass_change")
    d["flags"] = [{"code": f["code"], "message": f["message"]} for f in rev.get("findings", [])]
    d["qa"] = (p2.get("qa") or {}).get("status")
    _thumb(pdir / "output.png", rv / "transparent.png")
    _thumb(pdir / "matte_alpha.png", rv / "alpha.png")
    for k, f in {
        "transparent": rv / "transparent.png",
        "transparent_full": pdir / "output.png",
        "black": pdir / "matte_preview_black.png",
        "white": pdir / "matte_preview_white.png",
        "alpha": rv / "alpha.png",
        "alpha_full": pdir / "matte_alpha.png",
    }.items():
        d["img"][k] = _url(f, run_dir)
    return d


def build_page(run_dir: Path) -> Path:
    res = json.loads((run_dir / "results.json").read_text())
    manifest_dir = Path(res["manifest_path"]).parent
    items = [_item_data(run_dir, it, manifest_dir) for it in res["items"]]
    meta = {
        "run_id": res["run_id"],
        "created_at": res["created_at"],
        "tool_version": res["tool_version"],
        "mem_limit_mb": res["limits"].get("mem_limit_mb"),
        "environment": res.get("environment", {}),
    }
    meta["limits"] = res.get("limits", {})
    meta["manifest_sha256"] = res.get("manifest_sha256")
    prov = run_dir / "review" / "provenance.json"
    if prov.is_file():
        pv = json.loads(prov.read_text())
        meta |= {"sources_unchanged": pv.get("unchanged"), "set": pv.get("set"), "git": pv.get("git")}
        meta["protocol_doc_sha256"] = (pv.get("protocol_doc") or {}).get("sha256")
    (run_dir / "review" / "data.json").write_text(json.dumps({"meta": meta, "items": items}, indent=1))
    page = run_dir / "review.html"
    page.write_text(_html(meta, items), encoding="utf-8")
    print(f"review page: {page.resolve()}")
    return page


def _fmt(v: float | None, unit: str, nd: int = 1) -> str:
    return "–" if v is None else f"{v:.{nd}f} {unit}"


def _item_html(d: dict) -> str:
    rid = escape(d["id"])
    src, tgt, t = d["source"], d["target"], d["timing"]
    head = (
        f'<h2>{rid} <span class="muted">· {escape(d["class"])}</span></h2>'
        f'<div class="muted">source {src["w"]}×{src["h"]} px{" (has transparency)" if src["alpha"] else ""} → '
        f"print {tgt['w']}×{tgt['h']} px ({tgt['mm']:g} mm)</div>"
    )
    if d["notes"]:
        head += f'<div class="must"><b>Must survive:</b> {escape(d["notes"])}</div>'
    if d["state"] != "ok":
        msg = {
            "not_matted": "Source already has transparency: background removal did not run. Excluded from counts.",
            "error": "Processing failed",
        }.get(d["state"], f"Pipeline status: {d['state']}")
        err = d.get("error") or {}
        if err:
            msg += f" — <code>{escape(str(err.get('code', '')))}</code> {escape(str(err.get('message', '')))}"
        orig = d["img"].get("original")
        img = (
            f'<div class="tiles"><figure class="tile"><img src="{orig}" loading="lazy"></figure></div>' if orig else ""
        )
        return f'<section class="item" data-id="{rid}" data-state="{d["state"]}">{head}<p class="err">{msg}</p>{img}</section>'

    flags = "".join(
        f'<li><code>{escape(f["code"])}</code> <span class="muted">{escape(FLAG_HELP.get(f["code"], ""))}</span>'
        f'<div class="small">{escape(f["message"])}</div></li>'
        for f in d["flags"]
    )
    amc = d.get("alpha_mass_change") or {}
    facts = (
        f"<tr><th>QA</th><td><b class='REVIEW'>{escape(str(d.get('qa')))}</b> (manual approval required)</td></tr>"
        f"<tr><th>Model</th><td>{escape(str(d.get('model')))}; background {escape(str(d.get('background') or 'busy'))}</td></tr>"
        f"<tr><th>BiRefNet inference</th><td>{_fmt(t.get('inference_s'), 's')}</td></tr>"
        f"<tr><th>Background-removal stage</th><td>{_fmt(t.get('matte_stage_s'), 's')}</td></tr>"
        f"<tr><th>Complete P2</th><td>{_fmt(t.get('p2_total_s'), 's')}</td></tr>"
        f"<tr><th>Peak memory</th><td>matte {_fmt(t.get('matte_peak_rss_mb'), 'MB', 0)} · P2 {_fmt(t.get('p2_peak_rss_mb'), 'MB', 0)}</td></tr>"
        f"<tr><th>Rules changed alpha</th><td>−{100 * amc.get('removed', 0):.2f}% / +{100 * amc.get('added', 0):.2f}% of mass</td></tr>"
    )
    img = d["img"]
    tiles = [
        ("Original", img.get("original"), img.get("original_full"), "orig"),
        ("Transparent PNG", img["transparent"], img["transparent_full"], "trans"),
        ("On black", img["black"], img["transparent_full"], "black"),
        ("On white", img["white"], img["transparent_full"], "white"),
        ("Alpha mask", img["alpha"], img["alpha_full"], "alpha"),
    ]
    tiles_html = "".join(
        f'<figure class="tile {cls}"><figcaption>{name} <a href="{full}" target="_blank">full size</a></figcaption>'
        f'<div class="img"><img src="{prev}" loading="lazy" data-full="{full}"></div></figure>'
        for name, prev, full, cls in tiles
        if prev
    )
    present = [f["code"] for f in d["flags"]]
    # "Pointed to by" choices: only the specific flags this image actually has, plus the generic busy flag.
    by = [("none", "no flag (missed)")] + [(c, c) for c in present if c in SPECIFIC_FLAGS]
    if "MATTE_BUSY_BACKGROUND" in present:
        by.append(("MATTE_BUSY_BACKGROUND", "MATTE_BUSY_BACKGROUND (generic: counts as missed)"))
    by_opts = '<option value="">— pointed to by —</option>' + "".join(
        f'<option value="{k}">{v}</option>' for k, v in by
    )
    type_opts = (
        '<option value="">— defect type —</option><optgroup label="Artwork loss">'
        + "".join(f'<option value="{k}">{escape(v)}</option>' for k, v in LOSS_DEFECTS.items())
        + '</optgroup><optgroup label="Other">'
        + "".join(f'<option value="{k}">{escape(v)}</option>' for k, v in OTHER_DEFECTS.items())
        + "</optgroup>"
    )
    sev_opts = '<option value="">— severity —</option>' + "".join(
        f'<option value="{k}" title="{escape(v)}">{k}</option>' for k, v in SEVERITY.items()
    )
    defect_tpl = (
        f'<template><div class="defect"><select name="type">{type_opts}</select>'
        f'<select name="severity">{sev_opts}</select><select name="flagged_by">{by_opts}</select>'
        '<input name="where" placeholder="where / what (e.g. small text under logo)">'
        '<button type="button" class="del" title="Remove this defect">✕</button></div></template>'
    )
    flag_verdicts = "".join(
        f'<label class="fv"><code>{c}</code> <select name="flag-{c}"><option value="">—</option>'
        f'<option value="correct">points to a real problem</option><option value="false_alarm">false alarm</option></select></label>'
        for c in present
        if c not in ("MATTE_APPROVAL_REQUIRED",)
    )
    results = "".join(
        f'<label><input type="radio" name="result-{rid}" value="{k}"> {escape(v)}</label>' for k, v in RESULTS.items()
    )
    form = (
        '<form class="verdict" onsubmit="return false">'
        f'<div class="row"><b>Your decision</b> {results}</div>'
        "<div class='row'><b>Defects you see</b> <span class='muted'>(one row per defect: type, severity, which "
        "flag points to it, where)</span>"
        f"<div class='defects'></div>{defect_tpl}<button type='button' class='add'>+ Add defect</button></div>"
        + (f"<div class='row'><b>Flags</b> {flag_verdicts}</div>" if flag_verdicts else "")
        + '<div class="row"><textarea name="notes" rows="2" placeholder="Notes (no customer names)"></textarea></div>'
        "</form>"
    )
    return (
        f'<section class="item" data-id="{rid}" data-state="ok">{head}'
        f'<div class="tiles">{tiles_html}</div>'
        f'<div class="loupe" hidden></div>'
        f'<div class="cols"><div><h3>QA flags</h3><ul class="flags">{flags}</ul></div>'
        f'<div><h3>Processing</h3><table class="facts">{facts}</table></div></div>{form}</section>'
    )


CSS = """
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1b;--muted:#6b6a66;--line:#e2e0da;--review:#a8650a;--fail:#b3261e;
--accent:#2c4bd1}
@media (prefers-color-scheme:dark){:root{--bg:#151514;--card:#1f1f1d;--ink:#ecebe7;--muted:#a3a19b;--line:#34332f;
--review:#e0a447;--fail:#f0877f;--accent:#8fa4ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,sans-serif}
main{max-width:1500px;margin:0 auto;padding:16px 16px 80px}h1{font-size:20px;margin:0 0 4px}h2{font-size:17px;margin:0}
h3{font-size:13px;margin:12px 0 4px;color:var(--muted)}.muted{color:var(--muted)}.small{font-size:12px;color:var(--muted)}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:8px 0;display:flex;
gap:14px;flex-wrap:wrap;align-items:center}button{font:inherit;padding:4px 10px;cursor:pointer}
.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px;margin:18px 0}
.item.done{border-color:var(--accent)}.must{margin-top:6px;padding:4px 8px;border-left:3px solid var(--review)}
.tiles{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-top:10px}
.tile{margin:0;border:1px solid var(--line);border-radius:8px;overflow:hidden}
.tile figcaption{font-size:12px;padding:5px 8px;display:flex;justify-content:space-between;border-bottom:1px solid var(--line)}
.img{aspect-ratio:1/1;display:flex;align-items:center;justify-content:center;padding:4px;cursor:crosshair}
.img img{max-width:100%;max-height:100%}
.trans .img{background:repeating-conic-gradient(#bbb 0 25%,#fff 0 50%) 0 0/16px 16px}
body.t-black .trans .img{background:#000}body.t-white .trans .img{background:#fff}body.t-grey .trans .img{background:#808080}
.black .img{background:#000}.white .img{background:#fff}.alpha .img{background:#000}.orig .img{background:#888}
.loupe[hidden]{display:none}.loupe{display:grid;grid-template-columns:repeat(auto-fill,minmax(220px,1fr));gap:10px;margin-top:10px}
.loupe div{height:260px;border:1px solid var(--line);border-radius:8px;background-repeat:no-repeat;image-rendering:pixelated;
position:relative}.loupe span{position:absolute;left:4px;top:2px;font-size:11px;background:#0008;color:#fff;padding:0 4px;border-radius:3px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:16px}@media (max-width:800px){.cols{grid-template-columns:1fr}}
.flags{margin:0;padding-left:18px}.flags li{margin-bottom:4px}
.facts th{text-align:left;font-weight:500;color:var(--muted);padding:1px 10px 1px 0;font-size:12px}.facts td{font-size:13px}
.verdict{margin-top:12px;border-top:1px solid var(--line);padding-top:10px}.verdict .row{margin:6px 0}
.verdict label{margin-right:14px;display:inline-block}.defects{margin:6px 0}
.defect{display:flex;flex-wrap:wrap;gap:6px;align-items:center;margin:4px 0;padding:4px;border-radius:6px}
.defect.crit{background:color-mix(in srgb,var(--fail) 10%,transparent)}.defect input[name=where]{flex:1;min-width:200px}
.defect select,.defect input{font:inherit;font-size:13px}textarea{width:100%;font:inherit}
.status{font-size:12px}.status .warn{color:var(--fail);font-weight:600}.status .ok{color:var(--muted)}
#jsonbox{width:100%;height:160px;font:12px monospace}
.REVIEW{color:var(--review)}.err{color:var(--fail)}code{font-size:12px}
"""

JS = r"""
const META = JSON.parse(document.getElementById('meta').textContent);
const KEY = 'kana-real-review:' + META.run_id;
const FORMAT = 'kana-real-review-verdicts';
let state = {}, storageOk = true, dirty = false, lastExport = null;
try { state = JSON.parse(localStorage.getItem(KEY) || '{}').items || {}; lastExport = JSON.parse(localStorage.getItem(KEY) || '{}').last_export || null; }
catch (e) { storageOk = false; state = {}; }
function persist() {
  try { localStorage.setItem(KEY, JSON.stringify({ items: state, last_export: lastExport })); storageOk = true; }
  catch (e) { storageOk = false; }
}
function status() {
  const el = document.getElementById('status');
  el.innerHTML = (storageOk ? '<span class="ok">autosave on (this browser only)</span>'
                            : '<span class="warn">autosave UNAVAILABLE: export often</span>')
    + ' · last export: ' + (lastExport ? new Date(lastExport).toLocaleString() : '<span class="warn">never</span>')
    + (dirty ? ' · <span class="warn">changes not exported</span>' : '');
}
function payload() {
  return { format: FORMAT, version: 2, run_id: META.run_id, set: META.set || null, tool_version: META.tool_version,
           exported_at: new Date().toISOString(), items: state };
}

function addDefect(sec, v) {
  const box = sec.querySelector('.defects');
  const row = sec.querySelector('template').content.firstElementChild.cloneNode(true);
  if (v) ['type', 'severity', 'flagged_by', 'where'].forEach(k => row.querySelector('[name=' + k + ']').value = v[k] || '');
  row.classList.toggle('crit', row.querySelector('[name=severity]').value === 'CRITICAL');
  row.querySelector('.del').addEventListener('click', () => { row.remove(); changed(sec); });
  box.appendChild(row);
}
function read(sec) {
  const f = sec.querySelector('form');
  const r = f.querySelector('input[type=radio]:checked');
  const defects = [...f.querySelectorAll('.defect')].map(row => {
    const o = {}; ['type', 'severity', 'flagged_by', 'where'].forEach(k => o[k] = row.querySelector('[name=' + k + ']').value);
    row.classList.toggle('crit', o.severity === 'CRITICAL'); return o; });
  const flags = {};
  f.querySelectorAll('select[name^="flag-"]').forEach(s => { if (s.value) flags[s.name.slice(5)] = s.value; });
  return { result: r ? r.value : '', defects, flags, notes: f.querySelector('textarea').value };
}
function write(sec, v) {
  const f = sec.querySelector('form');
  v = v || {};
  f.querySelectorAll('input[type=radio]').forEach(r => r.checked = r.value === v.result);
  sec.querySelector('.defects').innerHTML = '';
  (v.defects || []).forEach(d => addDefect(sec, d));
  f.querySelectorAll('select[name^="flag-"]').forEach(s => s.value = (v.flags || {})[s.name.slice(5)] || '');
  f.querySelector('textarea').value = v.notes || '';
}
function changed(sec) { state[sec.dataset.id] = read(sec); dirty = true; persist(); progress(); status(); }
function progress() {
  const secs = [...document.querySelectorAll('.item[data-state=ok]')];
  let n = 0;
  secs.forEach(s => { const v = state[s.dataset.id]; const done = !!(v && v.result); s.classList.toggle('done', done); n += done; });
  document.getElementById('progress').textContent = n + ' / ' + secs.length + ' reviewed';
}
const SECS = [...document.querySelectorAll('.item[data-state=ok]')];
SECS.forEach(sec => {
  write(sec, state[sec.dataset.id]);
  const f = sec.querySelector('form');
  f.addEventListener('input', () => changed(sec));
  f.addEventListener('change', () => changed(sec));
  sec.querySelector('.add').addEventListener('click', () => { addDefect(sec); changed(sec); });
});
progress(); status();
window.addEventListener('beforeunload', e => { if (dirty) { e.preventDefault(); e.returnValue = ''; } });

document.getElementById('bg').addEventListener('change', e => {
  document.body.className = e.target.value === 'checker' ? '' : 't-' + e.target.value; });
document.getElementById('export').addEventListener('click', () => {
  const text = JSON.stringify(payload(), null, 1);
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([text], { type: 'application/json' }));
  a.download = 'verdicts-' + META.run_id + '.json'; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  lastExport = new Date().toISOString(); dirty = false; persist(); status();
});
document.getElementById('showjson').addEventListener('click', () => {
  const box = document.getElementById('jsonbox');
  box.hidden = !box.hidden; box.value = JSON.stringify(payload(), null, 1); box.select();
});
document.getElementById('import').addEventListener('change', async e => {
  const file = e.target.files[0]; if (!file) return;
  let data;
  try { data = JSON.parse(await file.text()); } catch (err) { alert('Not a valid JSON file: ' + err.message); return; }
  if (data.format !== FORMAT || typeof data.items !== 'object' || data.items === null) {
    alert('This is not a verdicts file exported from this review page.'); return; }
  if (data.run_id !== META.run_id && !confirm('Verdicts are from run ' + data.run_id + ', this page is ' + META.run_id + '. Load anyway?')) return;
  if (Object.keys(state).length && !confirm('Replace the verdicts currently in this page with the file (exported ' + data.exported_at + ')?')) return;
  state = data.items; persist(); dirty = false; lastExport = data.exported_at || lastExport; persist();
  SECS.forEach(sec => write(sec, state[sec.dataset.id])); progress(); status();
  e.target.value = '';
});

// Loupe: hover any image of an item to see the same spot at 1:1 in the original, on black, on white and alpha.
SECS.forEach(sec => {
  const loupe = sec.querySelector('.loupe');
  const spec = [['orig', 'Original (source px)', '#888'], ['black', 'On black', '#000'], ['white', 'On white', '#fff'],
                ['alpha', 'Alpha', '#000']];
  const cells = spec.map(([cls, label, bg]) => {
    const img = sec.querySelector('.tile.' + cls + ' img');
    const d = document.createElement('div'); d.innerHTML = '<span>' + label + ' · 1:1</span>';
    d.style.backgroundColor = bg; loupe.appendChild(d);
    return { d, url: img ? img.dataset.full : null, w: 0, h: 0 };
  });
  let loaded = false;
  const load = () => { if (loaded) return; loaded = true; loupe.hidden = false;
    cells.forEach(c => { if (!c.url) return; const im = new Image();
      im.onload = () => { c.w = im.naturalWidth; c.h = im.naturalHeight; }; im.src = c.url;
      c.d.style.backgroundImage = 'url("' + c.url + '")'; }); };
  sec.querySelectorAll('.tile img').forEach(img => {
    img.addEventListener('mouseenter', load);
    img.addEventListener('mousemove', e => {
      const r = img.getBoundingClientRect(); const fx = (e.clientX - r.left) / r.width, fy = (e.clientY - r.top) / r.height;
      cells.forEach(c => { if (!c.w) return; const W = c.d.clientWidth, H = c.d.clientHeight;
        c.d.style.backgroundPosition = (W / 2 - fx * c.w) + 'px ' + (H / 2 - fy * c.h) + 'px'; });
    });
  });
});
"""


def _html(meta: dict, items: list[dict]) -> str:
    ok = sum(d["state"] == "ok" for d in items)
    unchanged = meta.get("sources_unchanged")
    src_note = (
        "originals verified unchanged (SHA-256)"
        if unchanged is True
        else "ORIGINALS CHANGED — see review/provenance.json"
        if unchanged is False
        else "originals not verified (run via this script)"
    )
    body = "".join(_item_html(d) for d in items)
    git = meta.get("git") or {}
    lim = meta.get("limits") or {}
    env = meta.get("environment") or {}
    prov = (
        f"<details><summary>Provenance and settings ({escape(str(meta.get('set') or 'unlabelled'))} set)</summary>"
        f'<div class="small">git {escape(str(git.get("commit", "?"))[:12])}{" (uncommitted changes)" if git.get("dirty") else ""}'
        f" · manifest sha256 {escape(str(meta.get('manifest_sha256'))[:12])} · protocol doc sha256 "
        f"{escape(str(meta.get('protocol_doc_sha256'))[:12])} · memory cap {lim.get('mem_limit_mb')} MB · threads "
        f"{lim.get('threads')} · onnxruntime {escape(env.get('onnxruntime', '?'))} · torch {escape(env.get('torch', '?'))}"
        "</div></details>"
    )
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Real Artwork Review</title>
<meta http-equiv="Content-Security-Policy" content="{CSP}">
<meta name="referrer" content="no-referrer"><style>{CSS}</style></head><body><main>
<h1>Real artwork review · BiRefNet background removal (experimental)</h1>
<div class="muted">Run <code>{escape(meta["run_id"])}</code> · {escape(meta["created_at"])} · kana {escape(meta["tool_version"])}
 · {ok} of {len(items)} items background-removed · {src_note}. Local file only: nothing here is uploaded.
 Every result needs manual approval; this page records what you see, it does not approve anything.</div>
<div class="bar"><span id="progress"></span>
<label>Transparent tile on <select id="bg"><option value="checker">checkerboard</option><option value="black">black</option>
<option value="white">white</option><option value="grey">grey</option></select></label>
<button id="export">Export verdicts (JSON)</button><button id="showjson">Show JSON (copy)</button>
<label>Import <input type="file" id="import" accept=".json,application/json"></label><span id="status" class="status"></span>
<span class="small">Hover an image for a 1:1 loupe. Autosave is only a convenience: export the verdicts file and keep it.</span>
<textarea id="jsonbox" hidden readonly></textarea></div>
{prov}{body}</main><script type="application/json" id="meta">{json.dumps(meta)}</script><script>{JS}</script></body></html>"""


# -------------------------------------------------------------------------------------------- summary


def _classify(d: dict, v: dict, checks: list[str]) -> list[dict]:
    """One record per defect. Missing answers take the conservative reading and are listed in `checks`."""
    out = []
    for i, x in enumerate(v.get("defects", []), 1):
        typ, sev, by = x.get("type", ""), x.get("severity", ""), x.get("flagged_by", "")
        tag = f"{d['id']} defect {i}"
        if typ not in LOSS_DEFECTS and typ not in OTHER_DEFECTS:
            checks.append(f"{tag}: no defect type (counted as artwork loss)")
        if sev not in SEVERITY:
            checks.append(f"{tag}: no severity (counted as CRITICAL)")
        if not by:
            checks.append(f"{tag}: 'pointed to by' not answered (counted as missed)")
        elif by == "MATTE_BUSY_BACKGROUND":
            checks.append(f"{tag}: only the generic busy-background flag points to it (counted as missed)")
        out.append(
            {
                "item": d["id"],
                "n": i,
                "type": typ or "unspecified",
                "loss": typ not in OTHER_DEFECTS,
                "severity": sev if sev in SEVERITY else "CRITICAL",
                "flagged_by": by,
                "detected": by in SPECIFIC_FLAGS,
                "where": x.get("where", ""),
            }
        )
    return out


def summarise(data: dict, verdicts: dict) -> str:
    meta = data["meta"]
    v_items = verdicts.get("items", {})
    rows: list[str] = []
    defects: list[dict] = []
    checks: list[str] = []
    excluded: list[str] = []
    prov_rows: list[str] = []
    times: list[tuple] = []
    mems: list[float | None] = []
    img = {"ok": 0, "reviewed": 0, "approve": 0, "touchup": 0, "reject": 0, "success": 0, "missed": 0, "missed_crit": 0}
    fa_flags = fa_items = 0
    for d in data["items"]:
        tg = d["target"]
        prov_rows.append(
            f"| {d['id']} | {str(d.get('sha256'))[:16]} | {d['source']['w']}×{d['source']['h']} | "
            f"{tg['w']}×{tg['h']} ({tg['mm']:g} mm @ {tg.get('dpi') or '?'} dpi) | "
            f"{'; '.join(d.get('adapters', [])) or '—'} |"
        )
        if d["state"] != "ok":
            err = d.get("error") or {}
            excluded.append(f"{d['id']}: {d['state']}{' ' + str(err.get('code')) if err else ''}")
            continue
        img["ok"] += 1
        t = d["timing"]
        times.append((t.get("inference_s"), t.get("matte_stage_s"), t.get("p2_total_s")))
        mems.append(t.get("matte_peak_rss_mb"))
        v = v_items.get(d["id"]) or {}
        flags = [f["code"].removeprefix("MATTE_") for f in d["flags"] if f["code"] != "MATTE_APPROVAL_REQUIRED"]
        if not v.get("result"):
            rows.append(f"| {d['id']} | {d['class']} | {', '.join(flags) or '—'} | not reviewed | | | |")
            continue
        img["reviewed"] += 1
        img[v["result"]] += 1
        ds = _classify(d, v, checks)
        defects += ds
        fa = sorted(k.removeprefix("MATTE_") for k, s in v.get("flags", {}).items() if s == "false_alarm")
        both = {x["flagged_by"].removeprefix("MATTE_") for x in ds if x["detected"]} & set(fa)
        if both:
            checks.append(f"{d['id']}: {', '.join(sorted(both))} marked false alarm but also pointing to a defect")
        if v["result"] == "approve" and any(x["loss"] and x["severity"] == "CRITICAL" for x in ds):
            checks.append(f"{d['id']}: approved as is although a CRITICAL artwork loss is recorded")
        missed = [x for x in ds if x["loss"] and not x["detected"]]
        img["success"] += v["result"] == "approve" and not ds
        img["missed"] += bool(missed)
        img["missed_crit"] += any(x["severity"] == "CRITICAL" for x in missed)
        fa_flags += len(fa)
        fa_items += bool(fa)

        def fmt(xs: list[dict]) -> str:
            return ", ".join(
                f"{x['type']} [{x['severity']}] ({x['flagged_by'].removeprefix('MATTE_') or 'unanswered'})" for x in xs
            )

        rows.append(
            f"| {d['id']} | {d['class']} | {', '.join(flags) or '—'} | {v['result']} | "
            f"{fmt([x for x in ds if x['detected']]) or '—'} | {fmt([x for x in ds if not x['detected']]) or '—'} | "
            f"{', '.join(fa) or '—'} |"
        )

    def count(loss: bool, sev: str, detected: bool | None = None) -> int:
        return sum(
            x["loss"] == loss and x["severity"] == sev and (detected is None or x["detected"] == detected)
            for x in defects
        )

    def stat(xs: list[float | None]) -> str:
        ys = sorted(x for x in xs if x is not None)
        return "–" if not ys else f"median {statistics.median(ys):.1f}, max {ys[-1]:.1f}"

    git = meta.get("git") or {}
    lim = meta.get("limits") or {}
    env = meta.get("environment") or {}
    out = [
        f"Run `{meta['run_id']}` · set: **{meta.get('set') or 'unlabelled'}** · {img['ok']} images background-removed"
        f" · {img['reviewed']} reviewed · originals unchanged: {meta.get('sources_unchanged')}",
        "",
        f"Settings: git `{str(git.get('commit', '?'))[:12]}`{' (uncommitted changes)' if git.get('dirty') else ''}"
        f" · kana {meta.get('tool_version')} · manifest sha256 `{str(meta.get('manifest_sha256'))[:12]}` · protocol"
        f" doc sha256 `{str(meta.get('protocol_doc_sha256'))[:12]}` · pipeline p2 --matte · memory cap"
        f" {lim.get('mem_limit_mb')} MB · threads {lim.get('threads')} · onnxruntime {env.get('onnxruntime')}"
        f" · torch {env.get('torch')}",
        "",
        "**Defects (counted one by one)** | CRITICAL | MINOR",
        "|---|---|---|",
        f"| Artwork loss detected by a specific flag | {count(True, 'CRITICAL', True)} | {count(True, 'MINOR', True)} |",
        f"| **Artwork loss missed (no specific flag)** | **{count(True, 'CRITICAL', False)}** |"
        f" **{count(True, 'MINOR', False)}** |",
        f"| Other defect detected | {count(False, 'CRITICAL', True)} | {count(False, 'MINOR', True)} |",
        f"| Other defect missed | {count(False, 'CRITICAL', False)} | {count(False, 'MINOR', False)} |",
        "",
        "| Images | Count |",
        "|---|---|",
        f"| Success (approve as is, no defect) | {img['success']} |",
        f"| Approve as is / after small fix / reject | {img['approve']} / {img['touchup']} / {img['reject']} |",
        f"| Images with ≥ 1 missed artwork loss (of which CRITICAL) | {img['missed']} ({img['missed_crit']}) |",
        f"| False alarms: flags marked false (images) | {fa_flags} ({fa_items}) |",
        "",
        f"Time per image (s): inference {stat([t[0] for t in times])}; background-removal stage "
        f"{stat([t[1] for t in times])}; complete P2 {stat([t[2] for t in times])}. Matte task peak RSS (MB): "
        f"{stat(mems)}.",
        "",
        "| Image | Class | Flags (besides APPROVAL_REQUIRED) | Decision | Detected defects | Missed defects | False alarms |",
        "|---|---|---|---|---|---|---|",
        *rows,
        "",
        "| Defect | Type | Severity | Pointed to by | Result | Where |",
        "|---|---|---|---|---|---|",
        *[
            f"| {x['item']} #{x['n']} | {x['type']} | {x['severity']} | {x['flagged_by'] or 'unanswered'} | "
            f"{'detected' if x['detected'] else 'MISSED' if x['loss'] else 'missed (other)'} | {x['where']} |"
            for x in defects
        ],
        "",
        "| Image | Source SHA-256 (first 16) | Source px | Print px | Models (revision) |",
        "|---|---|---|---|---|",
        *prov_rows,
    ]
    if excluded:
        out += ["", "Excluded (not background-removed): " + "; ".join(excluded)]
    if checks:
        out += ["", "**Check these answers:**", *[f"- {c}" for c in checks]]
    return "\n".join(out)


def cmd_summary(run_dir: Path, verdicts_path: Path) -> int:
    data_path = run_dir / "review" / "data.json"
    if not data_path.is_file():
        build_page(run_dir)
    data = json.loads(data_path.read_text())
    verdicts = json.loads(verdicts_path.read_text())
    if verdicts.get("format") != "kana-real-review-verdicts":
        print("error: not a verdicts file exported from the review page", file=sys.stderr)
        return 2
    if verdicts.get("run_id") != data["meta"]["run_id"]:
        print(f"warning: verdicts are for run {verdicts.get('run_id')}, not {data['meta']['run_id']}", file=sys.stderr)
    print(summarise(data, verdicts))
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("init", help="write a draft manifest.yaml for a folder of images")
    a.add_argument("--images", type=Path, required=True)
    a.add_argument("--print-width-mm", type=float, default=280)
    a = sub.add_parser("run", help="run P2 --matte on the folder and build the review page")
    a.add_argument("--images", type=Path, required=True)
    a.add_argument("--out", type=Path, default=DEFAULT_OUT)
    a.add_argument("--run-id")
    a.add_argument("--jobs", type=int, default=1)
    a.add_argument("--models-dir")
    a.add_argument(
        "--set",
        choices=["diagnostic", "holdout"],
        default="diagnostic",
        help="diagnostic: guides development; holdout: frozen evaluation (needs a clean checkout)",
    )
    a = sub.add_parser("page", help="(re)build review.html for an existing run")
    a.add_argument("--run", type=Path, required=True)
    a = sub.add_parser("summary", help="print the Markdown summary from exported verdicts")
    a.add_argument("--run", type=Path, required=True)
    a.add_argument("--verdicts", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "init":
        return cmd_init(args.images, args.print_width_mm)
    if args.cmd == "run":
        return cmd_run(args.images, args.out, args.run_id, args.jobs, args.models_dir, args.set)
    if args.cmd == "page":
        build_page(args.run)
        return 0
    return cmd_summary(args.run, args.verdicts)


if __name__ == "__main__":
    raise SystemExit(main())

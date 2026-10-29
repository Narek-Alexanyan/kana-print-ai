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


def cmd_run(images: Path, out_root: Path, run_id: str | None, jobs: int, models_dir: str | None) -> int:
    manifest = images / "manifest.yaml"
    m, _ = load_manifest(manifest)  # validates before anything runs
    hosted = [i.id for i in m.items if i.consent == "hosted_ok"]
    if hosted:
        print(f"note: consent hosted_ok on {hosted}; this review is local only and never uploads", file=sys.stderr)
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
    (run_dir / "review" / "sources.json").write_text(
        json.dumps({"before": before, "after": after, "unchanged": not changed}, indent=1)
    )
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
        },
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
    sources = run_dir / "review" / "sources.json"
    if sources.is_file():
        meta["sources_unchanged"] = json.loads(sources.read_text()).get("unchanged")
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
    flag_opts = "".join(f'<option value="{c}">{c}</option>' for c in present if c in SPECIFIC_FLAGS)
    if "MATTE_BUSY_BACKGROUND" in present:
        flag_opts += '<option value="MATTE_BUSY_BACKGROUND">MATTE_BUSY_BACKGROUND (generic)</option>'
    defect_rows = "".join(
        f'<label class="defect"><input type="checkbox" name="defect" value="{k}"> {escape(v)}'
        f'<select name="by-{k}" title="Which flag points to this?"><option value="">— pointed to by —</option>'
        f'<option value="none">no flag (missed)</option>{flag_opts}</select></label>'
        for k, v in {**LOSS_DEFECTS, **OTHER_DEFECTS}.items()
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
        f"<div class='row'><b>Defects you see</b> <span class='muted'>(tick each; say which flag points to it)</span>"
        f"<div class='defects'>{defect_rows}</div></div>"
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
.verdict label{margin-right:14px;display:inline-block}.defects{display:grid;grid-template-columns:repeat(auto-fill,minmax(440px,1fr));gap:4px 24px;margin-top:4px}
.verdict label.defect{display:flex;justify-content:space-between;align-items:center;gap:8px;margin:0}.defect select{font-size:12px;width:210px}textarea{width:100%;font:inherit}
.REVIEW{color:var(--review)}.err{color:var(--fail)}code{font-size:12px}
"""

JS = r"""
const META = JSON.parse(document.getElementById('meta').textContent);
const KEY = 'kana-real-review:' + META.run_id;
let state = {};
try { state = JSON.parse(localStorage.getItem(KEY) || '{}'); } catch (e) { state = {}; }
const save = () => { try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} progress(); };

function read(sec) {
  const f = sec.querySelector('form'); if (!f) return null;
  const r = f.querySelector('input[type=radio]:checked');
  const defects = [...f.querySelectorAll('input[name=defect]:checked')].map(c => ({
    type: c.value, flagged_by: f.querySelector('select[name="by-' + c.value + '"]').value || '' }));
  const flags = {};
  f.querySelectorAll('select[name^="flag-"]').forEach(s => { if (s.value) flags[s.name.slice(5)] = s.value; });
  return { result: r ? r.value : '', defects, flags, notes: f.querySelector('textarea').value };
}
function write(sec, v) {
  const f = sec.querySelector('form'); if (!f || !v) return;
  f.querySelectorAll('input[type=radio]').forEach(r => r.checked = r.value === v.result);
  f.querySelectorAll('input[name=defect]').forEach(c => {
    const d = (v.defects || []).find(x => x.type === c.value);
    c.checked = !!d; f.querySelector('select[name="by-' + c.value + '"]').value = d ? d.flagged_by : '';
  });
  f.querySelectorAll('select[name^="flag-"]').forEach(s => s.value = (v.flags || {})[s.name.slice(5)] || '');
  f.querySelector('textarea').value = v.notes || '';
}
function progress() {
  const secs = [...document.querySelectorAll('.item[data-state=ok]')];
  let n = 0;
  secs.forEach(s => { const v = state[s.dataset.id]; const done = !!(v && v.result); s.classList.toggle('done', done); n += done; });
  document.getElementById('progress').textContent = n + ' / ' + secs.length + ' reviewed';
}
document.querySelectorAll('.item[data-state=ok]').forEach(sec => {
  write(sec, state[sec.dataset.id]);
  sec.querySelector('form').addEventListener('input', () => { state[sec.dataset.id] = read(sec); save(); });
});
progress();

document.getElementById('bg').addEventListener('change', e => {
  document.body.className = e.target.value === 'checker' ? '' : 't-' + e.target.value; });
document.getElementById('export').addEventListener('click', () => {
  const out = { run_id: META.run_id, exported_at: new Date().toISOString(), items: state };
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([JSON.stringify(out, null, 1)], { type: 'application/json' }));
  a.download = 'verdicts-' + META.run_id + '.json'; a.click(); URL.revokeObjectURL(a.href);
});
document.getElementById('import').addEventListener('change', async e => {
  const file = e.target.files[0]; if (!file) return;
  const data = JSON.parse(await file.text());
  if (data.run_id !== META.run_id && !confirm('Verdicts are from run ' + data.run_id + '. Load anyway?')) return;
  state = data.items || {}; save();
  document.querySelectorAll('.item[data-state=ok]').forEach(sec => write(sec, state[sec.dataset.id]));
});

// Loupe: hover any image of an item to see the same spot at 100 % in the original, on black, on white and alpha.
document.querySelectorAll('.item[data-state=ok]').forEach(sec => {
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
        else "ORIGINALS CHANGED — see review/sources.json"
        if unchanged is False
        else "originals not verified (run via this script)"
    )
    body = "".join(_item_html(d) for d in items)
    return f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>Real Artwork Review</title>
<meta name="referrer" content="no-referrer"><style>{CSS}</style></head><body><main>
<h1>Real artwork review · BiRefNet background removal (experimental)</h1>
<div class="muted">Run <code>{escape(meta["run_id"])}</code> · {escape(meta["created_at"])} · kana {escape(meta["tool_version"])}
 · {ok} of {len(items)} items background-removed · {src_note}. Local file only: nothing here is uploaded.
 Every result needs manual approval; this page records what you see, it does not approve anything.</div>
<div class="bar"><span id="progress"></span>
<label>Transparent tile on <select id="bg"><option value="checker">checkerboard</option><option value="black">black</option>
<option value="white">white</option><option value="grey">grey</option></select></label>
<button id="export">Export verdicts (JSON)</button><label>Import <input type="file" id="import" accept=".json"></label>
<span class="small">Hover an image for a 1:1 loupe (original, black, white, alpha). Verdicts autosave in this browser; export when done.</span></div>
{body}</main><script type="application/json" id="meta">{json.dumps(meta)}</script><script>{JS}</script></body></html>"""


# -------------------------------------------------------------------------------------------- summary


def summarise(data: dict, verdicts: dict) -> str:
    v_items = verdicts.get("items", {})
    rows, counts = [], {"ok_items": 0, "reviewed": 0, "approve": 0, "touchup": 0, "reject": 0, "success": 0}
    counts |= {"detected": 0, "missed_loss": 0, "missed_other": 0, "false_alarm_items": 0, "false_alarms": 0}
    excluded, times, mems, checks = [], [], [], []
    for d in data["items"]:
        if d["state"] != "ok":
            err = d.get("error") or {}
            excluded.append(f"{d['id']}: {d['state']}{' ' + str(err.get('code')) if err else ''}")
            continue
        counts["ok_items"] += 1
        t = d["timing"]
        times.append((t.get("inference_s"), t.get("matte_stage_s"), t.get("p2_total_s")))
        mems.append(t.get("matte_peak_rss_mb"))
        v = v_items.get(d["id"]) or {}
        flags = [f["code"].removeprefix("MATTE_") for f in d["flags"] if f["code"] != "MATTE_APPROVAL_REQUIRED"]
        if not v.get("result"):
            rows.append(f"| {d['id']} | {d['class']} | {', '.join(flags) or '—'} | not reviewed | | | |")
            continue
        counts["reviewed"] += 1
        counts[v["result"]] += 1
        defects = v.get("defects", [])
        detected = [x for x in defects if x["flagged_by"] in SPECIFIC_FLAGS]
        missed_loss = [x for x in defects if x["type"] in LOSS_DEFECTS and x["flagged_by"] not in SPECIFIC_FLAGS]
        missed_other = [x for x in defects if x["type"] in OTHER_DEFECTS and x["flagged_by"] not in SPECIFIC_FLAGS]
        fa = [k.removeprefix("MATTE_") for k, s in v.get("flags", {}).items() if s == "false_alarm"]
        # Inconsistent or incomplete answers are listed, never silently resolved. An unanswered "pointed to by"
        # counts as missed (the conservative reading).
        both = {x["flagged_by"].removeprefix("MATTE_") for x in detected} & set(fa)
        if both:
            checks.append(f"{d['id']}: {', '.join(sorted(both))} marked false alarm but also pointing to a defect")
        unanswered = [x["type"] for x in defects if not x["flagged_by"]]
        if unanswered:
            checks.append(f"{d['id']}: 'pointed to by' not answered for {', '.join(unanswered)} (counted as missed)")
        if v["result"] == "approve" and any(x["type"] in LOSS_DEFECTS for x in defects):
            checks.append(f"{d['id']}: approved as is although an artwork loss is ticked")
        counts["success"] += v["result"] == "approve" and not defects
        counts["detected"] += bool(detected)
        counts["missed_loss"] += bool(missed_loss)
        counts["missed_other"] += bool(missed_other)
        counts["false_alarm_items"] += bool(fa)
        counts["false_alarms"] += len(fa)

        def fmt(xs: list[dict]) -> str:
            return ", ".join(f"{x['type']} ({x['flagged_by'].removeprefix('MATTE_') or 'unanswered'})" for x in xs)

        rows.append(
            f"| {d['id']} | {d['class']} | {', '.join(flags) or '—'} | {v['result']} | {fmt(detected) or '—'} | "
            f"{fmt(missed_loss + missed_other) or '—'} | {', '.join(fa) or '—'} |"
        )

    def stat(xs: list[float | None]) -> str:
        ys = sorted(x for x in xs if x is not None)
        return "–" if not ys else f"median {statistics.median(ys):.1f}, max {ys[-1]:.1f}"

    n = counts["reviewed"]
    out = [
        f"Run `{data['meta']['run_id']}` · {counts['ok_items']} items background-removed · {n} reviewed · "
        f"originals unchanged: {data['meta'].get('sources_unchanged')}",
        "",
        "| Outcome (items) | Count |",
        "|---|---|",
        f"| Success (approve as is, no defect) | {counts['success']} |",
        f"| Approve as is / after small fix / reject | {counts['approve']} / {counts['touchup']} / {counts['reject']} |",
        f"| Defect detected by a specific flag | {counts['detected']} |",
        f"| **Artwork loss with no specific flag (missed)** | **{counts['missed_loss']}** |",
        f"| Other defect with no specific flag | {counts['missed_other']} |",
        f"| Items with a false alarm (flags marked false) | {counts['false_alarm_items']} ({counts['false_alarms']} flags) |",
        "",
        f"Time per item (s): inference {stat([t[0] for t in times])}; background-removal stage "
        f"{stat([t[1] for t in times])}; complete P2 {stat([t[2] for t in times])}. Matte task peak RSS (MB): "
        f"{stat(mems)}.",
        "",
        "| Item | Class | Flags (besides APPROVAL_REQUIRED) | Decision | Detected defects (flag) | Missed defects | False alarms |",
        "|---|---|---|---|---|---|---|",
        *rows,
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
    a = sub.add_parser("page", help="(re)build review.html for an existing run")
    a.add_argument("--run", type=Path, required=True)
    a = sub.add_parser("summary", help="print the Markdown summary from exported verdicts")
    a.add_argument("--run", type=Path, required=True)
    a.add_argument("--verdicts", type=Path, required=True)
    args = ap.parse_args()
    if args.cmd == "init":
        return cmd_init(args.images, args.print_width_mm)
    if args.cmd == "run":
        return cmd_run(args.images, args.out, args.run_id, args.jobs, args.models_dir)
    if args.cmd == "page":
        build_page(args.run)
        return 0
    return cmd_summary(args.run, args.verdicts)


if __name__ == "__main__":
    raise SystemExit(main())

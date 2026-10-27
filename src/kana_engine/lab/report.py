"""Static before/after HTML report. One self-contained file next to results.json; images by relative path."""

from __future__ import annotations

from html import escape
from pathlib import Path

from kana_engine.lab.pipelines import PIPELINES
from kana_engine.lab.schema import ItemResult, PipelineResult, RunResult

METRICS = [
    ("ssim", "SSIM", 3),
    ("psnr_db", "PSNR dB", 1),
    ("edge_f1", "Edge F1", 3),
    ("deltaE2000_median", "ΔE00 median", 2),
    ("deltaE2000_p95", "ΔE00 p95", 2),
    ("alpha_iou", "Alpha soft IoU", 3),
    ("components_delta", "Components Δ", 0),
    ("fog_fraction", "Fog fraction", 4),
    ("semi_transparent_fraction", "Semi-transparent share", 3),
    ("specks_lt_0_5mm2", "Specks < 0.5 mm²", 0),
    ("process_seconds", "Process s", 1),
]

CSS = """
:root{--bg:#f6f5f2;--card:#fff;--ink:#1d1d1b;--muted:#6b6a66;--line:#e2e0da;--pass:#1f7a4d;--review:#a8650a;
--fail:#b3261e;--skip:#6b6a66;--accent:#2c4bd1}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){--bg:#151514;--card:#1f1f1d;--ink:#ecebe7;
--muted:#a3a19b;--line:#34332f;--pass:#5cc493;--review:#e0a447;--fail:#f0877f;--skip:#a3a19b;--accent:#8fa4ff}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:14px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:1280px;margin:0 auto;padding:24px 16px 64px}h1{font-size:22px;margin:0 0 4px}
h2{font-size:17px;margin:0}.muted{color:var(--muted)}code{font-size:12px}
.bar{position:sticky;top:0;z-index:5;background:var(--bg);border-bottom:1px solid var(--line);padding:10px 0;
display:flex;gap:16px;flex-wrap:wrap;align-items:center}
.bar label{cursor:pointer;margin-right:10px}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:4px 8px;border-bottom:1px solid var(--line);
vertical-align:top}th{font-weight:600;color:var(--muted);font-size:12px}
.wrap{overflow-x:auto}
.item{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:16px;margin:20px 0}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(260px,1fr));gap:14px;margin-top:12px}
.tile{border:1px solid var(--line);border-radius:8px;overflow:hidden;display:flex;flex-direction:column}
.tile h3{font-size:13px;margin:0;padding:8px 10px;border-bottom:1px solid var(--line);display:flex;
justify-content:space-between;gap:8px}
.img{aspect-ratio:1/1;display:flex;align-items:center;justify-content:center;padding:6px}
.img img{max-width:100%;max-height:100%;image-rendering:auto}
.crop img{image-rendering:pixelated;width:100%}
.tile .body{padding:8px 10px;font-size:12px}
.badge{font-size:11px;font-weight:700;padding:1px 7px;border-radius:99px;border:1px solid currentColor;white-space:nowrap}
.PASS,.ok{color:var(--pass)}.REVIEW{color:var(--review)}.FAIL,.error{color:var(--fail)}.skipped{color:var(--skip)}
.err{color:var(--fail);font-size:12px;word-break:break-word}
body.bg-checker .img,body.bg-checker .crop{background:repeating-conic-gradient(#ccc 0 25%,#fff 0 50%) 0 0/16px 16px}
body.bg-black .img,body.bg-black .crop{background:#000}body.bg-white .img,body.bg-white .crop{background:#fff}
body.bg-grey .img,body.bg-grey .crop{background:#808080}
.crops{display:grid;grid-template-columns:repeat(auto-fill,minmax(200px,1fr));gap:10px;margin-top:12px}
.crops figure{margin:0}.crops figcaption{font-size:12px;color:var(--muted);padding:4px 0}
details{margin-top:10px}summary{cursor:pointer;color:var(--accent)}
"""

JS = """
for (const r of document.querySelectorAll('input[name=bg]')) r.addEventListener('change', e => {
  document.body.className = 'bg-' + e.target.value; });
"""


def _fmt(v, nd: int) -> str:
    if v is None:
        return "—"
    if isinstance(v, (int, float)):
        return f"{v:.{nd}f}" if nd else f"{int(v)}"
    return escape(str(v))


def _badge(p: PipelineResult) -> str:
    label = p.qa.status if p.status == "ok" and p.qa else p.status
    cls = label
    return f'<span class="badge {cls}">{escape(label)}</span>'


def _summary(run: RunResult) -> str:
    head = "".join(f"<th>{escape(PIPELINES[p].title)}</th>" for p in run.pipelines)
    rows = []
    for it in run.items:
        cells = []
        if it.status == "error":
            assert it.error is not None
            cells = [
                f'<td colspan="{len(run.pipelines)}" class="err">{escape(it.error.code)}: '
                f"{escape(it.error.message)}</td>"
            ]
        else:
            for p in it.pipelines:
                t = f" · {p.timing_s:.1f}s" if p.timing_s else ""
                cells.append(f"<td>{_badge(p)}<span class='muted'>{t}</span></td>")
        rows.append(
            f"<tr><td><a href='#{escape(it.item_id)}'>{escape(it.item_id)}</a></td>"
            f"<td>{escape(it.item_class)}</td>{''.join(cells)}</tr>"
        )
    return (
        f"<div class='wrap'><table><thead><tr><th>Item</th><th>Class</th>{head}</tr></thead>"
        f"<tbody>{''.join(rows)}</tbody></table></div>"
    )


def _pipeline_tile(p: PipelineResult) -> str:
    title = escape(PIPELINES[p.pipeline_id].title) if p.pipeline_id in PIPELINES else escape(p.pipeline_id)
    if p.status != "ok":
        assert p.error is not None
        return (
            f"<div class='tile'><h3>{title}{_badge(p)}</h3><div class='body'>"
            f"<div class='err'>{escape(p.error.code)}: {escape(p.error.message)}</div></div></div>"
        )
    assert p.qa is not None and p.output is not None  # status ok => both set
    rows = "".join(
        f"<tr><td>{lbl}</td><td>{_fmt(p.metrics.get(k), nd)}</td></tr>" for k, lbl, nd in METRICS if k in p.metrics
    )
    rows += f"<tr><td>Peak RAM MB</td><td>{_fmt(p.peak_rss_mb, 0)}</td></tr>"
    findings = "".join(
        f"<li class='{'FAIL' if f.severity == 'critical' else 'REVIEW' if f.severity == 'warning' else ''}'>"
        f"{escape(f.code)}: {escape(f.message)}</li>"
        for f in p.qa.findings
    )
    notes = "".join(f"<li>{escape(n)}</li>" for n in p.notes)
    adapters = ", ".join(f"<code>{escape(a.id)}</code> ({escape(a.licence)})" for a in p.adapters)
    return (
        f"<div class='tile'><h3>{title}{_badge(p)}</h3>"
        f"<a class='img' href='{escape(p.assets['output'])}'><img loading='lazy' src='{escape(p.assets['thumb'])}' alt=''></a>"
        f"<div class='body'><div class='muted'>{p.output.width}×{p.output.height} px · "
        f"{p.output.bytes / 1e6:.1f} MB</div>"
        f"<table>{rows}</table>"
        + (f"<ul>{findings}</ul>" if findings else "")
        + f"<details><summary>Provenance</summary><div>{adapters}</div><ul>{notes}</ul>"
        f"<div><code>{escape(p.output.sha256[:16])}…</code></div></details></div></div>"
    )


def _item(it: ItemResult) -> str:
    head = (
        f"<div id='{escape(it.item_id)}'><h2>{escape(it.item_id)} <span class='muted'>· {escape(it.item_class)}</span></h2>"
        f"<div class='muted'>{escape(it.source.path)} · "
    )
    if it.status == "error":
        assert it.error is not None
        return (
            f"<section class='item'>{head}</div></div>"
            f"<p class='err'>{escape(it.error.code)}: {escape(it.error.message)}</p></section>"
        )
    s, t = it.source, it.target
    assert t is not None and t.width_px is not None and s.width  # set for items that did not error
    head += (
        f"{s.width}×{s.height} px {escape(s.format or '')}{' + alpha' if s.has_alpha else ''} → "
        f"{t.width_mm:g} mm @ {t.dpi:g} DPI = {t.width_px}×{t.height_px} px "
        f"({t.width_px / s.width:.2f}×) · garments: {escape(', '.join(it.garments))}</div>"
        + (f"<div class='muted'>{escape(it.notes)}</div>" if it.notes else "")
        + "</div>"
    )
    src_tile = (
        f"<div class='tile'><h3>Source<span class='badge'>input</span></h3>"
        f"<div class='img'><img loading='lazy' src='{escape(it.assets.get('source_thumb', ''))}' alt=''></div>"
        f"<div class='body muted'>{'; '.join(escape(n) for n in s.notes) or 'sRGB'}</div></div>"
    )
    tiles = src_tile + "".join(_pipeline_tile(p) for p in it.pipelines)
    oks = [p for p in it.pipelines if p.status == "ok"]
    crops = ""
    if oks:
        figs = [
            f"<figure><div class='crop'><img loading='lazy' src='{escape(oks[0].assets['detail_src'])}' alt=''></div>"
            f"<figcaption>Source pixels (nearest-neighbour)</figcaption></figure>"
        ]
        figs += [
            f"<figure><div class='crop'><img loading='lazy' src='{escape(p.assets['detail'])}' alt=''></div>"
            f"<figcaption>{escape(PIPELINES[p.pipeline_id].title)} at 100 %</figcaption></figure>"
            for p in oks
        ]
        crops = f"<h3 style='font-size:13px;margin:16px 0 0'>Detail (densest edges)</h3><div class='crops'>{''.join(figs)}</div>"
    return f"<section class='item'>{head}<div class='grid'>{tiles}</div>{crops}</section>"


def write_report(run: RunResult, path: Path) -> None:
    bgs = "".join(
        f"<label><input type='radio' name='bg' value='{v}'{' checked' if v == 'checker' else ''}> {lbl}</label>"
        for v, lbl in [("checker", "Checker"), ("black", "Black garment"), ("white", "White garment"), ("grey", "Grey")]
    )
    env = " · ".join(f"{escape(k)} {escape(v)}" for k, v in run.environment.items())
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>KANA lab run {escape(run.run_id)}</title>
<style>{CSS}</style></head><body class="bg-checker"><main>
<h1>KANA Print AI · benchmark run</h1>
<div class="muted">Run <code>{escape(run.run_id)}</code> · {escape(run.created_at)} · manifest
<code>{escape(run.manifest_sha256[:12])}</code> · <a href="results.json">results.json</a></div>
<p class="muted">QA status comes from Level-1 technical checks only. Fidelity metrics are reported but
<strong>not calibrated</strong>: no metric threshold decides PASS/FAIL until print labels exist (ADR-08).</p>
<div class="bar"><strong>Background:</strong> {bgs}</div>
<h2 style="margin-top:16px">Summary</h2>{_summary(run)}
{"".join(_item(it) for it in run.items)}
<p class="muted" style="margin-top:32px">{env}</p>
</main><script>{JS}</script></body></html>"""
    Path(path).write_text(html, encoding="utf-8")

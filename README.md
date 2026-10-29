# KANA Print AI

DTF print-preparation engine for KANA. It has two parts:
- a **Photoshop/Maintop-compatible spot-channel TIFF** path (CMYK + transparency + `W1` white, with Photoshop's
  "Contract 1–2 px");
- a **benchmark lab** that compares enhancement pipelines with machine-readable metrics and an HTML report.

It is local only: no API keys, no paid calls. A web app comes later and only after the gates in `docs/BENCHMARK_PLAN.md`.

| Read | For |
|---|---|
| `SPEC.md` | product specification (canonical) |
| `docs/ARCHITECTURE.md` | how it is built; module boundaries |
| `docs/ROADMAP.md` · `docs/BACKLOG.md` | status, gates, next tasks |
| `docs/ADRS.md` | decisions |
| `docs/DEVELOPMENT.md` · `CLAUDE.md` | workflow, data protection, rules for AI agents |

## Install (Linux, Python ≥ 3.12)

Locked (recommended; the same as CI):

```bash
uv sync --locked --extra dev                 # add --extra sr for Real-ESRGAN (torch CPU)
uv run kana-lab doctor
```

With pip:

```bash
cd "KANA Print AI"
virtualenv .venv          # or: python3 -m venv .venv  (needs the python3-venv package)
.venv/bin/pip install -e ".[dev]"

# Optional: local Real-ESRGAN (CPU, ~200 MB download) for pipeline p2
.venv/bin/pip install -e ".[sr]" --extra-index-url https://download.pytorch.org/whl/cpu
.venv/bin/kana-lab models fetch realesrgan-x4plus      # ~67 MB, SHA-256 verified
.venv/bin/kana-lab models fetch realesrgan-x4plus-anime-6b

# Optional: local background removal (BiRefNet ONNX, onnxruntime CPU) for opaque sources in p2
.venv/bin/pip install -e ".[matte]"
.venv/bin/kana-lab models fetch birefnet-general-512   # ~940 MB, provisional default (fits the 4 GB cap)
.venv/bin/kana-lab models fetch birefnet-general       # ~973 MB, optional 1024 model (needs ~10 GB cap)
# `models fetch all` also downloads the evaluation-only variants (birefnet-lite, birefnet-matting): ~3.2 GB in total

.venv/bin/kana-lab doctor                # shows versions, SR runtime, weights, Armenian text rendering
```

## Run

```bash
# 1. Synthetic fixtures (one per class C1–C5, no customer data)
.venv/bin/kana-lab fixtures --out dataset/fixtures

# 2. Benchmark run: p0 = Lanczos baseline, p2 = Real-ESRGAN (skipped cleanly if not installed)
.venv/bin/kana-lab run --manifest dataset/fixtures/manifest.yaml --pipelines p0,p2

# 3. Open the report printed at the end, e.g.
xdg-open runs/<run-id>/report.html
```

Useful options for `run`:

| Option | Default | Meaning |
|---|---|---|
| `--pipelines` | `p0,p2` | Comma-separated pipeline ids |
| `--out` | `runs` | Parent folder for run directories |
| `--run-id` | timestamp + manifest hash | Fixed name for the run folder (must not already exist) |
| `--jobs` | 1 | Items processed in parallel. Each task is its own subprocess; on a 12-core / 30 GB machine, 2–3 is safe |
| `--mem-limit-mb` | 4096 | Address-space cap per task. Below ~1200 MB even library imports fail |
| `--timeout-s` | 600 | Wall-clock limit per task |
| `--threads` | 4 | Threads per task (libvips, torch, OpenCV) |
| `--max-input-mp` / `--max-input-mb` | 60 / 256 | Source rejection limits, checked from the header before decoding |
| `--matte` | off | **EXPERIMENTAL.** P2 also removes the background of sources without transparency. Without it P2 is unchanged. Every result is REVIEW (manual approval before DTF production) |
| `--matte-model` | `birefnet-general-512` | Background-removal model; implies `--matte`. `birefnet-general` (1024) peaks at ~8.2 GB: use it with `--mem-limit-mb 10240` |

Global options: `-v` (progress logs), `-vv` (debug), `--log-json` (JSON lines on stderr). Errors print one
`error:` line and exit with code 2.

## Test and lint

```bash
.venv/bin/pytest -q                 # everything (~25 s; SR test runs only if weights are present)
.venv/bin/pytest -q -m "not slow"   # skip the 50 MP memory tests
.venv/bin/ruff check . && .venv/bin/ruff format --check . && .venv/bin/mypy
python scripts/check_tracked_files.py
```

Tests that use the founder's Photoshop references run only when `dataset/reference/` exists. CI uses the
committed structure signature in `tests/golden/` instead.

## Photoshop spot-channel TIFF (W1) tools

```bash
# Inspect any TIFF: channels, names, spot type, polarity, ICC, choke radius (read-only)
.venv/bin/kana-lab tiff inspect "dataset/reference/Kenzo hetev 33x35 3 hat.tif" --json report.json

# Compare our file with a Photoshop reference (exit 0 = structurally equivalent)
.venv/bin/kana-lab tiff compare ours.tif "dataset/reference/Kenzo hetev 33x35 3 hat.tif"

# Maintop test set: 13 one-change-at-a-time variants + checklist (crop keeps test prints small)
.venv/bin/kana-lab tiff matrix "dataset/reference/Kenzo hetev 33x35 3 hat.tif" --out dataset/maintop_test/B --crop-mm 100

# Same, with a transparent margin and only some variants (crop edges are straight cuts, not lost data)
.venv/bin/kana-lab tiff matrix "dataset/reference/Kenzo hetev 33x35 3 hat.tif" --out out/D --crop-mm 100 \
    --pad-mm 5 --only v00_mirror,v02_python_w1

# RIP edge-clipping test: art touching all canvas edges vs the same art inside a 5 mm margin
.venv/bin/kana-lab tiff edgetest --icc-from "dataset/reference/Kenzo hetev 33x35 3 hat.tif" --out out/F

# Full Python path: PNG -> print size -> CMYK (profile taken from a reference) + transparency + W1.
# --choke-px = Photoshop Select > Modify > Contract (1 or 2 px at 300 DPI, per job; W1 only, soft edges kept).
# It is REQUIRED for `make` (no silent default). Test commands keep their defaults: edgetest = 1 px; matrix
# detects the radius from the reference.
.venv/bin/kana-lab tiff make art.png --icc-from "dataset/reference/Kenzo hetev 33x35 3 hat.tif" \
    --width-mm 100 --choke-px 2 --out out.tif
```

Status: Photoshop recognises the `W1` spot channel and Maintop prints these files with correct CMYK and white
(gate G1: only the formal side-by-side comparison is pending; see `docs/ROADMAP.md`). No automatic margins are added (ADR-15).

Findings behind these tools: `docs/research/reference_tiff_kenzo.md`.

## Your own artwork

Put images in `dataset/kana/` (git-ignored) with a `manifest.yaml` next to them. See `dataset/README.md`.

## Repository layout

```text
src/kana_engine/   core/ adapters/ prepress.py qa.py tiff/ lab/ cli.py   (see docs/ARCHITECTURE.md)
tests/             unit + regression tests; tests/golden/ = Photoshop structure signature (no pixels)
scripts/           repository checks (tracked-file guard)
research/          archived experiments (not product code)
docs/              architecture, decisions, roadmap, backlog, research write-ups, archive/
dataset/ models/ runs/   local only, git-ignored (customer files, weights, outputs)
```

## Run output layout

```text
runs/<run-id>/
  results.json            # schema: src/kana_engine/schemas/results.schema.json
  report.html             # static; open locally
  items/<item>/source_thumb.png
  items/<item>/<pipeline>/{output.png, thumb.png, detail.png, detail_src.png}
  tasks/<item>/*.json     # exact task inputs and raw worker results, for debugging
```

## What the QA status means (lab)

- **PASS / REVIEW / FAIL** comes only from Level-1 technical checks and background-removal review flags:
  - FAIL: wrong size, alpha lost, unreadable output, wrong pixel format.
  - REVIEW: missing ICC, wrong DPI tag, art touching the edge.
  - REVIEW, always, for P2 with `--matte` on a source without transparency (`MATTE_APPROVAL_REQUIRED`). AI
    background removal is never PASS. Extra `MATTE_*` flags point at what to check first: busy background
    (model-only alpha), dropped artwork, removed kept area, wide semi-transparent area (glow/shadow), large
    enclosed near-black area kept. Their absence does not mean the result is right. Review files sit next to
    `output.png`: `matte_alpha.png`, `matte_preview_black.png`, `matte_preview_white.png`, `matte_review.json`.
- Fidelity metrics (SSIM, PSNR, edge F1, ΔE2000, alpha soft-IoU, component delta, fog, specks) are **reported but not used to decide status**. They are not calibrated against print results yet (ADR-08).

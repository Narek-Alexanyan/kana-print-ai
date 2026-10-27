# KANA Print AI — benchmark lab (M1)

A local Python CLI that runs image pipelines over a dataset manifest and writes **machine-readable
metrics (`results.json`)** plus an **HTML before/after report**. It needs no API keys and makes no paid calls.

Planning documents: `SPEC.md` (unchanged), `docs/AUDIT.md`, `docs/BENCHMARK_PLAN.md`, `docs/IMPLEMENTATION_PLAN.md`.

## Install (Linux, Python ≥ 3.12)

```bash
cd "KANA Print AI"
virtualenv .venv          # or: python3 -m venv .venv  (needs the python3-venv package)
.venv/bin/pip install -e ".[dev]"

# Optional: local Real-ESRGAN (CPU, ~200 MB download) for pipeline p2
.venv/bin/pip install -e ".[sr]" --extra-index-url https://download.pytorch.org/whl/cpu
.venv/bin/kana-lab models fetch all      # ~85 MB, SHA-256 verified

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

## Test

```bash
.venv/bin/pytest -q                 # everything (~20 s; SR test runs only if weights are present)
.venv/bin/pytest -q -m "not slow"   # skip the 50 MP memory tests
```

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

# Full Python path: PNG -> print size -> CMYK (profile taken from a reference) + transparency + W1
.venv/bin/kana-lab tiff make art.png --icc-from "dataset/reference/Kenzo hetev 33x35 3 hat.tif" \
    --width-mm 100 --choke-px 2 --out out.tif
```

Findings behind these tools: `docs/research/reference_tiff_kenzo.md`.

## Your own artwork

Put images in `dataset/kana/` (git-ignored) with a `manifest.yaml` next to them. See `dataset/README.md`.

## Output layout

```text
runs/<run-id>/
  results.json            # schema: src/kana_engine/schemas/results.schema.json
  report.html             # static; open locally
  items/<item>/source_thumb.png
  items/<item>/<pipeline>/{output.png, thumb.png, detail.png, detail_src.png}
  tasks/<item>/*.json     # exact task inputs and raw worker results, for debugging
```

## What the QA status means (M1)

- **PASS / REVIEW / FAIL** comes only from Level-1 technical checks:
  - FAIL: wrong size, alpha lost, unreadable output, wrong pixel format.
  - REVIEW: missing ICC, wrong DPI tag, art touching the edge.
- Fidelity metrics (SSIM, PSNR, edge F1, ΔE2000, alpha soft-IoU, component delta, fog, specks) are **reported but not used to decide status**. They are not calibrated against print results yet (ADR-08).

# KANA Print AI — Implementation Plan (6–8 weeks)

**Date:** 2026-10-26 · **Status:** awaiting founder approval. No product code has been written. Gates are defined in `BENCHMARK_PLAN.md` §7.

---

## First coding milestone (smallest useful): **M1 — Lab harness skeleton** (≈ 3–4 days)

A local Python CLI that turns a folder of images plus a manifest into machine-readable metrics and an HTML before/after report, **without any API keys**.

**Scope:**
- `pyproject.toml` (uv), Python 3.12+, package `kana_engine`, CLI `kana-lab`
- `kana-lab run --manifest dataset/manifest.yaml --pipelines p0,p2 --out runs/<timestamp>/`
- **Modules:**
  - `ingest` (header-first limits, pyvips decode, sRGB)
  - adapters `lanczos` and `realesrgan` (local, CPU)
  - `matte.keep_alpha`
  - `qa.l1`
  - `qa.metrics`: LPIPS, DISTS, SSIM, ΔE, edge F1
  - `report.html` (static, no JS framework)
- **Outputs:** `results.json` (one record per item × pipeline with provenance), `report.html`, output images.
- Memory guard: every item runs in a subprocess with an rlimit.

**Acceptance tests:**
1. `pytest` passes on the 3 synthetic fixtures. Lanczos output dimensions equal target mm × DPI / 25.4 ± 1 px.
2. Running twice on the same input gives identical output hashes for `lanczos` (determinism).
3. A crafted "decompression bomb" PNG (small file, 400 MP header) is rejected *before* decode with a clear reason, and the run continues with the other items.
4. A 50 MP synthetic input finishes P0 under a 2 GB memory cap.
5. If `realesrgan` weights are missing, it is reported as `skipped`, not a crash.
6. `results.json` validates against its JSON Schema.

**Why first:** it produces benchmark evidence immediately, every later task plugs into it, and it touches no money, accounts or customer exposure.

---

## Milestones

| # | Week | Milestone | Depends on | Key tests / acceptance |
|---|---|---|---|---|
| M1 | 1 | Lab harness skeleton (above) | approval | M1 acceptance tests |
| M2 | 1–2 | **TIFF inspector**: `kana-lab tiff inspect` (tags, 8BIM resources incl. 1006/1045/1053/1077 decoded, sample stats, polarity probe) | M1 package | Golden test on a synthetic tifffile file; reads the founder's reference without error; output diffable (JSON) |
| M3 | 2 | **Spot TIFF encoder** + ablation generator (`kana-lab tiff make --profile maintop-w1 --variant …`) | M2 + reference file (Q1) | Round-trip: our file → inspector → identical resources to the spec'd structure; matrix files generated for G1.5 |
| — | 2–4 | **Experiment E2** at the RIP PC (founder) | M3 | Gate **G1** |
| M4 | 2 | Remaining local adapters: HAT/DAT, BiRefNet, isnet-anime, VTracer; class routing table | M1 | Each adapter has a licence record; pinned rembg model; skip-if-missing works |
| M5 | 2 | Dataset manifest + consent fields + 20 items ingested | founder data (Q3) | `local_only` items are never passed to hosted adapters (unit test with a fake hosted adapter) |
| — | 2 | **Gate G0** | M1, M4, M5 | See BENCHMARK_PLAN §7 |
| M6 | 3 | **Prepress module**: W from alpha (threshold, halftone, as-is), mm choke via distance transform, RGB decontamination, garment previews, swatch card generator | M1 | Choke test: 0.17 mm at 300 DPI erodes a disc by 2 ± 0.5 px on all angles; swatch card matches spec layout |
| — | 3 | **Experiment E3** swatch print (founder) | M6 (+M3 if TIFF) | Profile values chosen and written to YAML |
| M7 | 3 | **QA L2**: OCR adapters (Tesseract local; Google Vision opt-in), DINOv2, alpha health, component deltas, findings → PASS/REVIEW/FAIL | M1 | Synthetic text-chart with one letter changed → REVIEW; fog-pixel fixture → finding |
| M8 | 3–4 | **Opt-in hosted adapters** with cost logging + budget cap (Recraft/Topaz; one generative editor) | M1, founder approval of spend | With no keys, all skipped; with a mocked provider, cost recorded and cap aborts the run |
| M9 | 4 | Blind HTML rating page (static file + local JSON export of scores) | M1 | Pipeline labels hidden and shuffled; scores export |
| — | 4–5 | Screen review + **print round E6** | M4–M9 | Gate **G2** |
| M10 | 5–6 | **Internal tool mode**: `kana-lab process <file> --mode preserve --width-mm 250 --profile maintop-w1` → PNG/TIFF + QA report for daily KANA jobs | G1/G2 results | Used on ≥ 20 real KANA jobs; operator minutes logged |
| — | 6–7 | E7 interviews, E8 adviser (founder) | — | Gate **G3** |
| M11 | 7–8 | *Only if G3 passes*: Stage C design spike: DB schema (jobs, ledger, purchase), vPOS **test-environment** integration in isolation, idempotency tests | G3, founder approval | Double-callback test credits once; amount mismatch rejected; reconciliation marks stale pending purchases; tenant A cannot sign tenant B's download |

If G3 fails, weeks 7–8 go to hardening the internal tool (M10) and more classes instead.

## Testing approach

- **Test-driven development** for prepress, encoder, ledger and limits code: the logic where a silent bug costs money or prints.
- **Golden files** for TIFF structure (the inspector JSON is committed; images are synthetic only).
- No customer images in the repo or in CI.
- Benchmarks are not unit tests. They are reproducible runs with recorded config and a manifest hash.

## Explicit non-goals (this plan)

- Web UI, user accounts, production payments, a public deployment (before G3 and explicit approval)
- Automatic gang sheets, BigTIFF, PDF/PSD/SVG export, SAi Flexi profile
- Subscriptions, mobile apps, B2B API
- Custom model training or fine-tuning; training on customer uploads
- Persistent GPU servers; Redis/BullMQ; NestJS; Kubernetes; monorepo tooling
- Photoshop automation (only via ADR if G1 fails)
- Any paid provider account creation or billable call without explicit founder approval per run

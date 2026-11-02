# KANA Print AI — Technical Backlog

**Last updated:** 2026-10-27 · **Order:** `ROADMAP.md` · **Format:** each card becomes one GitHub Issue (template `.github/ISSUE_TEMPLATE/feature_task.yml`). Once the repository exists, **Issues own the status**; this file keeps the card text.

## Definition of Done (applies to every card)

1. Acceptance criteria met and demonstrated (command output or test).
2. Automated tests added; `uv run pytest`, `ruff check`, `ruff format --check`, `mypy` and the tracked-file guard pass locally and in CI.
3. No customer images, reference TIFFs, weights or secrets committed; no paid API call made.
4. Every new third-party model or library has a licence record (`adapters/registry.py` or `pyproject.toml` comment) with `commercial_ok` checked against `docs/research/models_pricing.md`.
5. The TIFF/W1 regression tests (`test_tiff.py`, `test_choke.py`, `test_golden_tiff.py`) still pass.
6. Docs updated where behaviour or decisions changed (README command table, ARCHITECTURE as-built, ADR if a decision was made).
7. Merged through a PR with the template filled in.

---

## Open items outside milestones

### T-G1 — Close gate G1: formal side-by-side print (founder) · [#5](https://github.com/Narek-Alexanyan/kana-print-ai/issues/5)
- **Goal / value:** turns "printing passed" into the formal "Maintop-tested" label for the TIFF export.
- **Scope:** print `dataset/maintop_test/A_white_only_10x6cm/v00_mirror.tif` next to the Photoshop original `Kenzo dem 10x6 3 hat.tif` (both 10×6 cm), transfer to a black garment, and have 2 people compare white coverage and position.
- **Acceptance:** "no visible difference" from both raters, recorded in `docs/research/reference_tiff_kenzo.md` (G1 table); Maintop version and printer model recorded (QUESTIONS Q5).
- **Dependencies:** none. **Owner:** founder; Claude records the result.

### T-R01 — Create GitHub Issues and labels from this backlog · **Done 2026-10-27** (#5–#13)
- **Goal:** one tracker for task status once the private repository exists.
- **Scope:** labels `milestone:M4`… (and similar), `area:*`, `gate:*`, `needs-founder`; one Issue per open card; then link each Issue number here.
- **Non-goals:** GitHub Projects boards (add only if the Issue list becomes hard to follow).
- **Acceptance:** every open card has an Issue; this file links them.
- **Dependencies:** R0 push (founder login + approval).

### T-R02 — Require `--choke-px` for `tiff make` (approved by the founder 2026-10-27; issue #6) · [#6](https://github.com/Narek-Alexanyan/kana-print-ai/issues/6)
- **Goal:** avoid silently printing with 1 px when the job needed 2 px.
- **Scope:**
  - `tiff make` without `--choke-px` exits 2 with a message explaining Contract and 1/2 px; it does this before reading any file;
  - `0` stays allowed as an explicit "no contraction";
  - test commands are unchanged: `edgetest` defaults to 1 px; `matrix` detects the radius from the reference.
- **Non-goals:** a per-printer default from a profile (revisit with printer profiles in M6).
- **Acceptance:** tests prove that a missing value errors, that explicit 0/2 work, and that `edgetest` keeps 1 px.

---

## M4 — Remaining local adapters and class routing

**Milestone goal:** every local pipeline from BENCHMARK_PLAN §2 (P2 with matte, P3, P4) runs from `kana-lab run` with licence-checked, pinned, skip-if-missing adapters, so the G0 harness gate can be evaluated. The product path gains background removal for inputs without transparency.

**Constraints for all M4 cards:**
- Local CPU only.
- Weights are pinned by SHA-256 and downloaded by `kana-lab models fetch`.
- A missing runtime or missing weights → status `skipped` with a reason, never a crash.
- No non-commercial weights (never rembg's default BRIA RMBG-2.0).

### T-401 — Role-typed adapter protocol · [#7](https://github.com/Narek-Alexanyan/kana-print-ai/issues/7)
- **Goal / value:** one way to plug in upscalers, background removers and vectorizers, so M4/M8 adapters do not each invent their own call shape.
- **Scope:**
  - add a `role` field to `AdapterInfo` (`upscale | matte | vectorize`);
  - add small `Protocol`s per role (`Upscaler.upscale(rgb) -> rgb`, `Matter.matte(rgb) -> alpha`, `Vectorizer.trace(rgba) -> svg`);
  - move Real-ESRGAN behind `Upscaler` with **no output change**.
- **Non-goals:** hosted adapters, cost accounting (M8), a plugin system or entry points.
- **Requirements:** typed; `require_adapter` checks role and licence; skip semantics unchanged.
- **Acceptance:** P2 output hashes on the M1 fixtures are identical before and after.
- **Tests:** protocol conformance for each registered adapter; P2 determinism test; licence refusal per role.
- **Dependencies:** none.

### T-402 — BiRefNet background removal (matte) adapter · [#8](https://github.com/Narek-Alexanyan/kana-print-ai/issues/8)
- **Goal / value:** customer JPGs and PNGs without transparency can get an alpha automatically. That alpha is the selection W1 is contracted from.
- **Scope:**
  - BiRefNet General plus a soft-edge variant (Matting / HR-matting), weights from HF `ZhengPeng7/BiRefNet*` (MIT, verified 2026-10-26; re-check at implementation);
  - CPU inference via onnxruntime or torch, whichever pins cleanly;
  - tiling or the model's native resolution, with no downscaling of typography before masking;
  - a matte step in P2 when the source has no alpha.
- **Non-goals:**
  - colour decontamination (M6);
  - interactive selection (SAM);
  - hosted fallback (M8).
- **Requirements:** never auto-remove intentional black (C2 rule); peak memory within the 4 GB task cap at 20 MP; licence record.
- **Acceptance:**
  - on the C2 fixture, the near-black ring and stripes stay opaque;
  - on a flat logo on white, the alpha IoU vs ground truth is ≥ 0.95 (the threshold is an ESTIMATE, set before running);
  - the run is skipped cleanly without weights.
- **Tests:** synthetic fixtures with known ground-truth alpha; memory test; skip test.
- **Dependencies:** T-401.
- **As delivered (PR for #8, 2026-10-29):** see ADR-16 and `docs/research/birefnet_t402.md`. Changes from this card:
  - ONNX exports from the author's GitHub release instead of Hugging Face (no remote code);
  - the whole image at the model's input size plus a full-resolution guided filter, no tiling (tiles break BiRefNet's whole-image object decision);
  - the matting variant is registered but not routed (worse on graphics);
  - provisional default `birefnet-general-512`, the only variant under 4 GB;
  - C2 acceptance **open**: the ring and stripes stay opaque with the default model on the source-size fixture, but in the end-to-end P2 output at print size the ring is only 85% kept (flagged REVIEW). Follow-up: T-402b ([#18](https://github.com/Narek-Alexanyan/kana-print-ai/issues/18)). The 1024 model misses C2 too.
  - Background removal is **opt-in and experimental** (`kana-lab run --matte`); without it P2 is unchanged. Every result is REVIEW (manual approval before DTF production).

### T-402b — BiRefNet quality gaps · [#18](https://github.com/Narek-Alexanyan/kana-print-ai/issues/18)
- **Why:** T-402 ships as experimental, and these gaps are **open**:
  - in the end-to-end P2 output at print size, BiRefNet-512 keeps only 85% of the C2 near-black ring (stripes 100%);
  - black-on-black and fine artwork are lost (h4 IoU 0.029; h5 6% holes in letters; h3 small text on a busy background);
  - some losses get no specific QA flag (only the general approval flag);
  - nothing has been checked on real customer artwork.
- **Scope:**
  - find where the C2 ring is lost: model input, guided-filter refinement or the rules;
  - preserve black-on-black and fine artwork without making glows foggy;
  - add specific loss flags and calibrate them on a new held-out set;
  - add end-to-end `-m matte` regression tests;
  - validate on real artwork from `dataset/` with the founder (read-only, nothing committed).
- **Non-goals:**
  - glow and soft-shadow alpha recovery (M6) unless a smaller fix is strictly necessary;
  - production readiness, or dropping manual approval;
  - raising the memory limit automatically;
  - adding PyTorch for matting.
- **Acceptance (proposed; the founder confirms before work starts):**
  - C2 ring ≥ 99% kept and stripes 100% at print size;
  - h4 IoU ≥ 0.95; h5 letter holes ≤ 1%;
  - no held-out regression (within 0.01) and glow/shadow rule bounds unchanged;
  - every artwork loss gets a specific flag;
  - **0 missed losses** in the founder's real-artwork review.

  The full list is in the issue.
- **Dependencies:** T-402 (PR #16) merged as experimental.

### T-403 — isnet-anime matte adapter · [#9](https://github.com/Narek-Alexanyan/kana-print-ai/issues/9)
- **Goal / value:** better masks for anime and illustration artwork (class C4), common in KANA jobs.
- **Scope:** SkyTNT anime-segmentation `isnet-anime` (Apache-2.0), pinned ONNX weights; selected by the routing table for C4.
- **Non-goals:** character-only extraction tuning; props/effects recovery.
- **Acceptance:** runs on the C4 fixture inside the memory cap; recorded in provenance; skipped cleanly without weights.
- **Tests:** shape/dtype/range contract; skip test; licence record test.
- **Dependencies:** T-401 (T-402 provides the shared matte step).

### T-404 — Transformer upscaler (HAT or DAT) for P3 · [#10](https://github.com/Narek-Alexanyan/kana-print-ai/issues/10)
- **Goal / value:** the fidelity comparison for ADR-02 (does a transformer beat Real-ESRGAN on text and line art?).
- **Scope:** one of HAT / DAT (Apache-2.0), real-world-degradation weights, via spandrel if supported; tiled CPU inference; pipeline `p3`.
- **Non-goals:** GPU or serverless execution; choosing a winner (that is G2).
- **Requirements:** the 4× intermediate respects `max_output_pixels`; the tile seam test passes.
- **Acceptance:** `kana-lab run --pipelines p0,p2,p3` completes on the fixtures; P3 is skipped cleanly without torch or weights.
- **Tests:** tiling seam test on a synthetic gradient; skip test; determinism.
- **Dependencies:** T-401.

### T-405 — VTracer vectorize pipeline (P4) for C1/C4 · [#11](https://github.com/Narek-Alexanyan/kana-print-ai/issues/11)
- **Goal / value:** clean edges for flat logos where raster upscalers wobble.
- **Scope:** VTracer (MIT) Python bindings; raster → SVG → render at target size with pyvips; pipeline `p4`, only for classes C1/C4 (others → `skipped: not applicable`).
- **Non-goals:** Potrace (GPL, server-side decision later); SVG export to customers.
- **Acceptance:** the C1 fixture renders at target size with alpha; the edge F1 is reported; the colour count is preserved within the palette ΔE limit (reported, not gating).
- **Tests:** render-size test; not-applicable skip for C2/C3/C5.
- **Dependencies:** T-401.

### T-406 — Class routing table as data · [#12](https://github.com/Narek-Alexanyan/kana-print-ai/issues/12)
- **Goal / value:** which model runs for which input class becomes a reviewable, versioned table, not code branches.
- **Scope:**
  - move `SR_MODEL_BY_CLASS` and the new matte/vectorize choices into a small YAML/pydantic table;
  - record the chosen route in `results.json` per item;
  - validate the table at load (unknown adapter → error).
- **Non-goals:** automatic class detection (`classify`, later).
- **Acceptance:** changing the table changes the routing without code changes; the results schema is updated and validated.
- **Tests:** table validation; route recorded; schema test.
- **Dependencies:** T-401 … T-405 (can start in parallel with T-402).

### T-407 — Product path: `tiff make --matte <adapter>` for inputs without transparency · [#13](https://github.com/Narek-Alexanyan/kana-print-ai/issues/13)
- **Goal / value:** a customer JPG → Maintop TIFF with W1 in one command (the daily KANA job).
- **Scope:** an optional `--matte birefnet|isnet-anime` in `tiff make`. Without it, behaviour is unchanged (an input without alpha → W1 covers the whole rectangle, as today, with a warning).
- **Non-goals:** automatic adapter choice; decontamination (M6).
- **Requirements:**
  - contraction (`--choke-px`) applies to the matte alpha exactly as today;
  - CMYK and transparency come from the matte result;
  - the golden structure is unchanged.
- **Acceptance:**
  - a synthetic JPG with a known background → TIFF whose transparency matches the ground truth (IoU ≥ 0.95, ESTIMATE);
  - W1 = Contract(alpha, r);
  - `test_golden_tiff.py` passes.
- **Tests:** end-to-end synthetic; golden; skip/error when weights are missing (clear message, exit 2).

### T-408 — Evaluation workflow and frozen test datasets (hybrid, ADR-17) · [#25](https://github.com/Narek-Alexanyan/kana-print-ai/issues/25)
- **Status:** done (PR #26, merged 2026-10-30).
- **Scope:**
  - `kana_engine.lab.evalset`: deterministic synthetic designs (8 categories, exact alpha, annotated small details);
  - `tuning_v1` and frozen `holdout_syn_v1` (hash locks committed, images git-ignored);
  - guard candidate suites;
  - outcome classification (O1 = approved as is; O1M separate);
  - H1/H10 arithmetic;
  - run records;
  - read-only real-set locks, disjointness and reference-mask checks;
  - `kana-lab evalset`.
- **Protocol:** `docs/research/hybrid_eval_protocol.md`.
- **Not touched:** the production processing pipeline.

### T-411 — Independent fidelity guard and blocking (hybrid, ADR-17) · [#27](https://github.com/Narek-Alexanyan/kana-print-ai/issues/27)
- **Status:** done (PR #28, merged 2026-10-30). Residual risks: #29.
- **Scope:**
  - `kana_engine.guard`: colour-proven artwork loss, rules G1 to G6 (provisional), blocking contract (no `output.png` when BLOCKED; recorded override);
  - `kana-lab guard`;
  - calibration on the tuning set only (`evalset calibrate-guard`).
- **Not wired** into P2 or production.
- **Doc:** `docs/research/fidelity_guard.md`.

### T-410 — Deterministic exterior background extraction, R2 (hybrid, ADR-17) · [#30](https://github.com/Narek-Alexanyan/kana-print-ai/issues/30)
- **Status:** EXPERIMENTAL standalone component (merge approved 2026-10-30); acceptance targets not all met: #32. Grouped enclosed-region decisions: #33. T-409 and T-412 are not started.
- **Scope:**
  - `kana_engine.extract`: border-connected background removal on the source grid;
  - enclosed regions kept and listed, with an unapproved thin-wall suggestion;
  - edge un-mixing with bit-identical opaque RGB;
  - JPEG ringing and speck handling;
  - refusal codes;
  - `kana-lab extract` and `evalset compare-extract` (tuning only);
  - `research/t410_round1_compare.py` (diagnostic).
- **Not wired** into P2.
- **Doc:** `docs/research/deterministic_extraction.md`.
- **Dependencies:** T-402.

### T-413 — J1: repair of badly cut transparent PNGs · [#39](https://github.com/Narek-Alexanyan/kana-print-ai/issues/39)
- **Status:** EXPERIMENTAL, tuning done; held-out run awaits the founder. This is the first feature of the product direction approved in #37 (D3).
- **Scope:**
  - `kana_engine.repair`: fake checkerboard, old-background estimate, fragments, halo/fringe un-mixing, hardening of semi-transparent artwork; every change located, ambiguous cases listed as decisions;
  - `kana-lab repair`;
  - synthetic bad-PNG sets `png_tuning_v1` / `png_holdout_v1` (`kana-lab pngset`), locked before any run;
  - targets A1–A8, pre-registered.
- **Not wired** into P2 or production.
- **Doc:** `docs/research/png_repair.md`.
### T-414 — J3a: deterministic restoration of damaged flat artwork · [#41](https://github.com/Narek-Alexanyan/kana-print-ai/issues/41)
- **Status:** EXPERIMENTAL, tuning done; held-out run awaits the founder. Own resources only (founder, 2026-11-01).
- **Scope:**
  - `kana_engine.restore`: palette from cluster modes with a flatness check; smear clearing in narrow gaps; per-colour edge rebuild at print resolution; rescue of thin features; debris removal with text-like protection; sub-pixel pinholes only;
  - `kana-lab restore`;
  - synthetic damaged-art sets `restore_tuning_v1` / `restore_holdout_v1` (`kana-lab restoreset`), locked before the method existed;
  - targets R1–R8, pre-registered.
- **Not wired** into P2 or production.
- **Doc:** `docs/research/flat_restore.md`.

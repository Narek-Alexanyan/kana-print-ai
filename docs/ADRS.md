# KANA Print AI — Architecture Decision Records

**Date:** 2026-10-26 · **Updated:** 2026-10-27 (ADR-03, ADR-04 status; ADR-13–15 added), 2026-10-30 (ADR-17 proposed) · Each ADR states its status, decision or recommendation, rationale, unknowns and the experiment that settles it.

Statuses:
- **Accepted**: decided and in effect.
- **Proposed**: recommended, awaiting founder approval.
- **Open**: needs an experiment.
- **Deferred**: not needed before the beta.

---

### ADR-01 — Application stack
- **Status:** Proposed (Stage A/B); Deferred (Stage C framework choice)
- **Decision:**
  - Stages A–B are a Python package plus CLI only.
  - Stage C is one TypeScript web app plus a Python worker. Use **Next.js** if server-rendered Armenian/English marketing pages matter, otherwise a **Vite SPA** with a small Node API (Hono/Fastify). Nuxt is not recommended unless the founder prefers Vue.
  - **No NestJS** at the start.
- **Rationale:**
  - The founder's strength is TS; the money and tenancy logic should be in the language they review best.
  - Image work requires Python.
  - One backend per language avoids duplicated auth and business logic.
- **Unknown:** the founder's framework preference (QUESTIONS Q9 — non-blocking).

### ADR-02 — Preservation enhancement models
- **Status:** Open
- **Shortlist:** all licences VERIFIED 2026-10-26; prices VERIFIED unless noted (`research/models_pricing.md`).

| Role | Candidates |
|---|---|
| Baseline | Lanczos (pyvips), plus the operator's manual Photoshop |
| Fidelity SR, local | Real-ESRGAN x4plus and x4plus_anime_6B (BSD-3); HAT or DAT (Apache-2.0) or DRCT (MIT) as the transformer comparison |
| Fidelity SR, hosted (opt-in) | Recraft Crisp (~$0.004/call); Topaz via fal (~$0.08) as the premium reference |
| Generative SR (photos only, opt-in, text masked) | SeedVR2-3B (Apache-2.0; ~$0.001/MP on fal) |
| Vectorization for flat logos | VTracer (MIT), potrace (GPL-2, server-side only); hosted Vectorizer.AI ($0.05–0.20) as a reference |

- **Excluded:** SUPIR/HYPIR, StableSR, InvSR, CodeFormer, DiT4SR, FLUX.1-dev-based upscalers (non-commercial licences), and Clarity/Magnific-style creative upscalers (they repaint text).
- **Settled by:** the benchmark (G2) per input class. The choice may differ per class (e.g. anime_6B for flat art, Lanczos+sharpen for type).

### ADR-03 — Alpha, white-mask and choke policy
- **Status:** Open (partly settled 2026-10-27)
- **Settled so far:** KANA's current Photoshop rule is reproduced exactly. W1 = transparency contracted by a round element of **1 or 2 px at 300 DPI, chosen per job** (`--choke-px`, required for `tiff make` since 2026-10-27), soft edges kept, white only. It is byte-identical to Photoshop's W1 in both references (`research/reference_tiff_kenzo.md`). The swatch card still decides presets for other content types.
- **Decision (structure):**
  - Artwork alpha, RGB and the W mask are separate arrays.
  - W is derived from alpha with a preset: `threshold` (crisp-graphic), `halftone/dither` (soft-artwork) or `alpha-as-is` (only for RIPs that handle soft white).
  - Choke is in **mm at final output resolution**, using a Euclidean distance transform, applied after resampling.
  - RGB decontamination (un-premultiply plus colour bleed into transparent areas) happens before preview and export.
- **Unknown:** which preset/parameters print best on KANA's printer, film and ink.
- **Settled by:** the printed swatch card (BENCHMARK_PLAN §5). The presets become numbers stored in the printer profile.

### ADR-04 — Photoshop-compatible spot TIFF (W1/w1) for Maintop
- **Status:** **Accepted** (2026-10-27): implemented in `kana_engine.tiff`. Photoshop recognises the spot channel and Maintop prints our files with correct CMYK and W1. The "Maintop-tested" label waits only for the formal G1.6 side-by-side comparison (ROADMAP, G1 status).
- **As built:** CMYK + associated alpha + W1, `ExtraSamples (1, 0)`, uncompressed, little-endian, 300 DPI, shop ICC (FOGRA27 here). W1 is stored inverted (0 = full ink). Resources 1005/1006/1045/1077/1053/1067 are written; the Photoshop structure signature is pinned in `tests/golden/`.
- **Decision (encoder approach):**
  - Use `tifffile` (BSD-3) to write contiguous RGB or CMYK + N spot samples.
  - Set `ExtraSamples = 0` (unspecified) for spot samples, matching the reference.
  - Write tag 34377 with 8BIM resources 1006 (Pascal names), 1045 (Unicode names) and 1077 DisplayInfo (version 1; per channel: colour space, colour, opacity, kind = 2 spot). Add any other resource found in the reference (e.g. 1053) **only after the diff shows it**.
  - The spot name and case come from the printer profile and are never normalised.
  - Compression is per profile: none, LZW or ZIP (Predictor 2 optional), whichever Maintop accepts.
- **Rationale:**
  - Adobe ignores `ExtraSamples` "except for count" and takes channel identity from tag 34377 (VERIFIED, Adobe spec).
  - pyvips forces `ExtraSamples = 2`; Pillow cannot write RGB + named spot.
- **Unknowns:**
  - polarity (ANECDOTAL: inverted, 0 = full ink);
  - the exact resource set in KANA's files;
  - whether RGB or CMYK is used;
  - case sensitivity in KANA's Maintop (ANECDOTAL: uppercase required);
  - which compressions are supported;
  - the maximum dimensions.
- **Settled by:** the reference TIFF diff plus the one-variable matrix plus the Maintop import and print (BENCHMARK_PLAN §6, gate G1).
- **Fallback if G1 fails:** (a) automate Photoshop via an action/droplet on the KANA PC (needs its own ADR: licensing, Windows dependency); (b) deliver PNG/RGB TIFF and let the operator add W1 manually, which still saves the enhancement time.

### ADR-05 — SAi Flexi PNG/PDF export
- **Status:** Deferred
- **Reason:** KANA does not use Flexi. A dealer KB confirms Flexi can derive white from PNG alpha ("Use alpha channel data for white"), but nobody has validated it on any printer.
- **Revisit:** when a print-shop customer with Flexi is signed. The generic PNG profile probably covers it.

### ADR-06 — Gang sheets
- **Status:** Deferred
- **Recorded constraints:**
  - The layout is JSON with mm units.
  - Compositing uses streamed tiles: pyvips plus the tifffile tiled writer, measured at ≤ 225 MB peak for a 200 MP output.
  - Classic TIFF tops out at 4 GB, and a 58×300 cm sheet (1.21 GB uncompressed) fits under it. BigTIFF is not needed and is not promised.
- **Unknown:** Maintop's maximum dimensions and compression for very large files (test it when the feature is prioritised).

### ADR-07 — Pricing, charge timing and credits
- **Status:** Proposed (mechanism); Open (prices)
- **Decision:**
  - **Free:** preflight and a low-resolution watermarked preview.
  - **Paid:** one-stage purchase of credit packs through Ameriabank vPOS.
  - The ledger records hold → capture/release per job.
  - Unused credits are refundable.
  - No card pre-auth per image and no subscriptions.
- **Unknowns:** the prices (490–1,990 AMD is an ASSUMPTION), whether B2B shops want invoices instead of cards, fiscal receipt duties, and the 14-day withdrawal applicability.
- **Settled by:** shop interviews, the accepted-job cost from the benchmark, and adviser review.

### ADR-08 — QA gating and OCR
- **Status:** Open
- **Decision (structure):**
  - L1 deterministic checks are blocking.
  - L2 metrics produce *findings*, not scores, and use thresholds calibrated against print labels.
  - Any critical finding → FAIL.
  - Uncertain text → REVIEW.
- **OCR:**
  - Google Cloud Vision (`hy` supported; $1.50/1k after 1k free) as an opt-in hosted check.
  - Tesseract `hye`/`rus`/`eng` locally as the default. It is weak on degraded text, so OCR results may only *raise* REVIEW and never certify PASS.
- **Metrics:**
  - LPIPS (BSD-2), DISTS (MIT) and DINOv2 (Apache) as standalone packages; not pyiqa (non-commercial).
  - Compare at source resolution after downscaling the output.
  - Edge/contour IoU, alpha IoU, ΔE2000 on co-registered regions, connected-component counts.
- **Settled by:** benchmark labels (false PASS rate target in G2).

### ADR-09 — Data retention, licences, cloud and legal
- **Status:** Proposed
- **Decision:**
  - Images are deleted after 7 days by default.
  - Provenance is kept without images.
  - No training on uploads.
  - Benchmark consent names the hosted providers, and `local_only` images never leave the machine.
  - A licence allowlist is enforced by the harness.
  - Personal data and fiscal questions go to an Armenian adviser before Stage C.
- **Unknown:** whether the US is on the agency's adequacy list (UNVERIFIED); hosting region (EU likely, at 50–100 ms latency to Armenia).

### ADR-10 — Local CPU vs hosted API vs serverless GPU vs persistent GPU
- **Status:** Proposed
- **Decision:**
  - Stage A: local CPU (12 cores is enough for 20 images with Real-ESRGAN/BiRefNet; slow but free), plus opt-in hosted APIs.
  - Stage C: serverless GPU (RunPod/Modal) or hosted endpoints per adapter.
  - No persistent GPU. It only beats serverless at roughly 150–250k images/month (ESTIMATE from `research/models_pricing.md` §4), far above beta volume.
- **Metric:** **fully loaded cost per accepted image** = (all provider charges incl. failed and retried calls + compute + storage + payment fee) / accepted outputs.

### ADR-11 — Job queue
- **Status:** Proposed
- **Decision:**
  - Stage A/B: no queue; the CLI processes sequentially, or with `ProcessPoolExecutor(max_tasks_per_child=1)` for isolation.
  - Stage C: a Postgres `jobs` table claimed with `FOR UPDATE SKIP LOCKED`, written as a small custom loop (~100 lines) or with Procrastinate (Python, Postgres ≥ 13).
  - No Redis.
- **Rationale:** one fewer service; the jobs table is also the audit trail.

### ADR-12 — Image I/O libraries
- **Status:** Proposed
- **Decision:**
  - **pyvips** (libvips LGPL-2.1 via dynamic linking) for decode, resampling and streaming.
  - **tifffile + imagecodecs** (BSD) for spot TIFF writing.
  - **OpenCV** (Apache-2.0) for morphology/distance transforms inside tiles.
  - **Pillow** only where needed, with explicit limits.
- **Measured:** pyvips streaming 50 MP at 121 MB peak, vs Pillow + float32 at 1.94 GB.

---

### ADR-13 — Repository and package structure
- **Status:** Accepted (R0, 2026-10-27)
- **Decision:**
  - One Python distribution `kana-engine` (src layout), split into `core` / capability packages (`adapters`, `prepress`, `qa`, `tiff`) / `lab` / `cli`.
  - One-way imports, enforced by a test.
  - A capability gets a package only when it has code.
  - Feature-Sliced Design is reserved for the future TS frontend.
  - Experiments live in `research/`; superseded docs in `docs/archive/`.
- **Rationale:** keeps the reusable engine (what a SaaS worker imports) free of benchmark infrastructure without adding layers that hold no code. See `R0_ARCHITECTURE_AUDIT.md`.

### ADR-14 — Engineering workflow and tooling
- **Status:** Accepted (R0, 2026-10-27)
- **Decision:**
  - `uv` + `uv.lock` for reproducible installs; Ruff (lint + format); mypy with the pydantic plugin; pytest.
  - GitHub Actions on Python 3.12 and 3.14, with no secrets.
  - A tracked-file guard blocks images, TIFF/PSD, weights, dataset/runs and secrets.
  - Conventional Commits; one task = one branch = one squash-merged PR; no force-push or history rewriting.
  - Stdlib logging with an optional JSON formatter.
- **Rationale:** cheap, standard tools; CI must prove the TIFF/W1 behaviour without customer files (golden signature).

### ADR-15 — No automatic transparent margins
- **Status:** Accepted (founder, 2026-10-27)
- **Decision:** exports do not add a transparent margin. `--pad-mm` exists only for test files and defaults to 0.
- **Evidence:** the Maintop edge test (art touching all canvas edges vs a 5 mm margin) printed identically. The round-1 "missing top-right" was caused by a test crop.
- **Revisit:** only if a print shows edge loss on another printer or profile.

### ADR-16 — Background removal for opaque sources (T-402)
- **Status:** Proposed (2026-10-29). The founder confirms the default model after tests on real customer artwork.
- **Decision:**
  - **EXPERIMENTAL and opt-in:** P2 removes backgrounds only with `kana-lab run --matte` / `--matte-model`. Without it P2 is unchanged: output pixels are identical to `main` on all fixtures.
  - **Manual approval always:** every AI background-removal result carries `MATTE_APPROVAL_REQUIRED` (QA REVIEW, never PASS). The review files (`matte_alpha.png`, previews on black/white, `matte_review.json`) are kept next to the output. Sources are only read.
  - **Runtime:** BiRefNet from the author's ONNX exports (GitHub release `v1`, MIT), on onnxruntime CPU. Weights are pinned by URL, size and SHA-256. No torch and no model-repo Python code (the Hugging Face repos need `trust_remote_code`).
  - **Provisional default `birefnet-general-512`:** it is the only BiRefNet variant measured under the 4 GB task cap. The 4 GB cap stays.
    - `birefnet-general` (1024) peaks at ~8.2 GB, so it is an opt-in run option (`--matte-model`, with `--mem-limit-mb 10240`), not a default.
    - The tiny variant (~7.0 GB) and the matting variant (logo IoU 0.25) are evaluation-only.
  - **Isolated matte task:** P2 runs the matte as its own capped subprocess after super-resolution, on the print-size pixels. With torch in the same process, the 512 model exceeded the 4 GB address-space cap.
  - **Model-independent rules, with flags instead of silent fixes** (`kana_engine.matte`):
    - The rules may only change alpha where the colours prove it: anti-halo on plain backgrounds, and the dark guard for enclosed near-black artwork.
    - Everything uncertain is kept as the model decided and raises a `MATTE_*` warning, so the item goes to REVIEW: dropped artwork, removed kept area, busy background, wide soft area, large dark restore.
    - Restoring dropped artwork automatically is off: it turned glows into opaque fog.
- **Evidence:** `docs/research/birefnet_t402.md` (memory, speed, tuning fixtures, held-out set).
- **Revisit:**
  - after the first real customer artwork batch (default model, review thresholds);
  - if a memory-efficient export of BiRefNet's deformable-convolution decoder becomes available (it is what needs 6+ GB at 1024);
  - when T-403 (isnet-anime) adds a second matte model.
- **Revisited (2026-10-30):** after the first real batch, ADR-17 (approved by the founder on 2026-10-30) supersedes this ADR **in part** (see ADR-17, "Supersedes"). The text above is kept unchanged as the record of the decision taken on 2026-10-29.

### ADR-17 — Hybrid, fidelity-first background removal (revisits ADR-16)
- **Status:**
  - **Approved by the founder on 2026-10-30** (architecture, direction, task split, evaluation plan). Refinements and clarifications are recorded in proposal rev 3 (issue #23).
  - **Guard thresholds are PROVISIONAL**, not production-approved.
  - **Implementation is not authorised yet;** evaluation-workflow preparation is authorised.
  - P2 and the approved T-402b criteria (#18) are unchanged.
- **Context:**
  - The first real-artwork batch (round1, commit 4e28396) included r05, a flat logo: a red disc with white lettering on a near-white background.
  - The ADR-16 path (Real-ESRGAN, then BiRefNet-512 on the print-size pixels, then the rules) made **32.7% of the disc transparent**: the red inside the letters, a wedge of the disc, and a distorted outline.
  - Stage isolation:
    - the **model's raw output** causes it (32.3%); the refinement and rules change ~0.02%;
    - running the model on the original pixels still loses **14.8%**, so SR doubles the damage and also shifts colours (p99 75 levels);
    - `MATTE_DROPPED_ARTWORK` fired, but the output was still written.
  - A deterministic prototype (remove only border-connected background, un-mix a 3-px edge band, Lanczos to print size) kept **99.93% of the red and 99.94% of the white lettering**, changed opaque RGB by ≤ 1 level (p99) and took **0.25 s**, against ~126 s.
  - Single image; other limits are in the proposal.
  - Full evidence: `docs/research/hybrid_prepress_proposal.md` §1.
- **Decision (approved; details per proposal rev 3):**
  - **Route background removal per job** from measured signals (alpha, frame background model on all four sides, narrow-neck leaks, edge profile, enclosed regions, flatness, low contrast, compression). Routes:
    - **R0** keep the existing alpha;
    - **R1** keep the background;
    - **R2** deterministic exterior removal for qualifying flat art;
    - **R3** AI matting for complex images;
    - **R4** manual/guided for anything uncertain.
  - Mode B reconstruction stays a separate, explicit choice (SPEC §4). **An uncertain route never produces a result marked successful.**
  - **Background removal runs on the source grid:** the original pixels at their original resolution, after decode, orientation and sRGB.
    - Opaque pixels keep their source RGB bit-for-bit **on that grid, before any resizing**.
    - Edge decontamination and enlargement (Lanczos, SR on RGB with the alpha resized separately, vectorising) are separate layers, each evaluated on its own.
    - The alpha is never re-estimated from SR output.
  - **A method-independent fidelity guard** (proposal §3.5):
    - **Where it measures:** on the source grid, against the certainly-artwork mask K (denominator |K|), with 8-connected elements and lost regions.
    - **Blocking rules G1–G5:** overall loss, region area, **region size in mm at print size**, element/skeleton damage, semi-transparency. A small but critical detail (a letter, a dot, a diacritic, a hairline) blocks regardless of pixel count.
    - **Losses below 4 px / 0.2 mm are not dismissed by size:** G6 judges them on evidence (contrast, context, lossless source). The result is BLOCK, a located `SMALL_DETAIL_LOST` review, or a listing; JPEG speckle is calibrated as a must-pass case.
    - **The guard cannot reliably detect loss of artwork indistinguishable from the background** (white on white, near-black on black, faint rims). Routing to R4 and human review are the only protections there.
    - **What BLOCKED means:** no `output.png`, diagnostics kept, routed to R4, released only by another method, an edited mask, or a recorded override.
    - REVIEW alone is not a safeguard.
    - **Thresholds are provisional,** calibrated only on the tuning set, frozen in a versioned config before held-out runs.
  - **Enclosed background-coloured regions** are kept and listed. They are filled or cut only by an explicit, validated, versioned rule approved by the founder, or by an operator decision, each recorded.
  - **Manual approval** before DTF production for every background-removal result stays.
  - **Useful automation is required:** blocked or manual results are safe abstentions, not successes.
    - The evaluation reports outcomes O1, O1M and O2–O7 separately.
    - **Only O1 (approved as is, without manual correction) counts as automatic success and toward H10.** O1M (approved after manual correction) is a valid manual-assisted workflow, reported separately.
    - H10 fails a system that sends everything to manual.
- **Supersedes from ADR-16 (in part; ADR-16 kept as the record):**
  - "matte after super-resolution on print-size pixels";
  - BiRefNet as the default for every opaque source.
- **Keeps from ADR-16:**
  - onnxruntime without torch;
  - pinned weights and licence records;
  - the isolated capped matte task and the 4 GB cap;
  - flags instead of silent fixes;
  - opt-in;
  - manual approval.
  - BiRefNet remains an R3 method.
- **Alternatives considered:**
  - BiRefNet-first with more flags;
  - BiRefNet on source pixels as universal;
  - larger or other models as universal;
  - deterministic only;
  - automatic AI + certainty fusion (fogs glows);
  - hosted APIs;
  - manual-only.
  - All are rejected as universal: proposal §5.
- **Trade-offs:**
  - **fidelity:** preserved on flat art where R2 applies; ambiguity asked, not guessed;
  - **speed:** R2 is sub-second (measured once), and SR leaves the background-removal path;
  - **memory:** R2 is small (to be measured); R3 unchanged;
  - **maintenance:** more deterministic code of our own (signals, router, guard, R4 flow), all unit-testable;
  - **operator effort:** R4 questions add work; their share is measured.
- **Unknowns:**
  - the signal ranges and guard thresholds;
  - the R4 share and the automation level actually achievable (H10);
  - the halo behaviour of Lanczos alpha;
  - how often background-coloured artwork touches the exterior (the guard's blind spot, which must route to R4).
- **Settled by:** the controlled evaluation in the proposal §6:
  - tuning set separate from synthetic and real held-out sets;
  - categories: flat logos, near-black on black, white on white, intentional holes, fine Armenian/Latin text, photos, gradients/shadows/glow, JPEG artefacts;
  - M0 current vs M1 BiRefNet on source vs M2 deterministic vs M3 router vs manual references;
  - thresholds frozen before the held-out run;
  - ground truth never comes from an evaluated method. Manual Photoshop references are made from the source alone and kept private.
  - Acceptance: H-criteria v1 rev 3 (proposal §7, including H10 useful automation on O1 only), plus #18 Amendment 1 rev 3 (proposal §8), which leaves the approved #18 criteria unweakened.
- **Implementation tasks (proposed, none started):**
  - T-408 evaluation workflow (prerequisite);
  - T-409 inspection and routing;
  - T-410 deterministic extraction;
  - T-411 fidelity guard and blocking;
  - T-412 integration and real-artwork evaluation.
  - Each is one PR with its own acceptance criteria and tests (proposal §11).

### ADR-18 — Investor demo web app before G3 (T-415)
- **Status:** approved by the founder on 2026-11-02 (issue #43).
- **Context:**
  - The founder's strategy is to build a working product with real UI/UX on free tools now, show it to investors, then add paid AI tools.
  - CLAUDE.md rule 4 forbids a web app before gate G3 without explicit approval. The founder gave that approval for a demo within the limits below.
- **Decision:**
  - **Limits:**
    - no accounts, no payments or subscriptions, no public deployment (local, or behind a private link);
    - uploaded files and results are kept locally and deleted automatically;
    - no paid API calls.
  - **Engine:** `kana_engine.pipeline` orchestrates the existing free steps:
    - J1 repair (T-413);
    - R2 extraction checked by the guard (T-410, T-411);
    - J3a restoration (T-414);
    - VTracer SVG output;
    - TIFF + W1. The choke stays an explicit per-job choice (1 or 2 px) and is never assumed.
  - **API:** `kana_engine.api` (FastAPI) is served by `services/engine-api`. Nothing in the engine imports it.
  - **Web:** `apps/web`, built with Next.js 16, React 19, TypeScript, Tailwind CSS 4, shadcn/ui, Motion, next-intl (hy/en), TanStack Query, Zustand and Zod.
    - The stack was checked against Context7 docs on 2026-11-02.
    - Uploads use `/api/*` rewrites to the engine API, so the 10 MB Next.js proxy body limit does not apply.
  - **Design:** inspired by photoroom.com (upload-first, clean, before/after), with KANA's own brand and no copied assets.
- **Consequences:**
  - The demo is not the SaaS. Accounts, payments, queues, storage and deployment remain Stage C (ROADMAP) after G3.
  - Results stay EXPERIMENTAL, with every change shown to the user (product proposal P2/P3).
  - VTracer 1.0.0a3 is a pinned pre-release because 0.6.x crashes on Python 3.14. Replace it when a stable 1.x exists.

## Required experiments (index)

| ID | Experiment | Settles | Cost | Owner |
|---|---|---|---|---|
| E1 | Reference TIFF structural diff | ADR-04 encoding | $0, 30 min operator | Founder supplies files; code diff |
| E2 | Python W1 matrix in Photoshop + Maintop (+ PNG import check) | ADR-04, AUDIT S1-1/S1-3 | $0 + ~1 h at the RIP PC | Founder |
| E3 | Printed swatch card (choke × preset × garment colour) | ADR-03 | Materials (founder data) | Founder |
| E4 | 20-image benchmark, local models | ADR-02, ADR-08 | ~$0 | Code |
| E5 | Hosted adapter runs (opt-in) | ADR-02, ADR-10 | $15–60 (ESTIMATE) | Code + founder approval |
| E6 | Print round of top-2 pipelines vs baseline | G2 | Materials | Founder |
| E7 | 5 print-shop interviews | ADR-07, demand | Time | Founder |
| E8 | Adviser consult: HDM receipt, withdrawal, data transfer | ADR-07/09 | Adviser fee (unknown) | Founder |

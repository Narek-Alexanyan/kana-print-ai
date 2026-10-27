# KANA Print AI — Architecture Decision Records

**Date:** 2026-10-26 · Each ADR states its status, decision or recommendation, rationale, unknowns and the experiment that settles it.

Statuses:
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
- **Status:** Open
- **Decision (structure):**
  - Artwork alpha, RGB and the W mask are separate arrays.
  - W is derived from alpha with a preset: `threshold` (crisp-graphic), `halftone/dither` (soft-artwork) or `alpha-as-is` (only for RIPs that handle soft white).
  - Choke is in **mm at final output resolution**, using a Euclidean distance transform, applied after resampling.
  - RGB decontamination (un-premultiply plus colour bleed into transparent areas) happens before preview and export.
- **Unknown:** which preset/parameters print best on KANA's printer, film and ink.
- **Settled by:** the printed swatch card (BENCHMARK_PLAN §5). The presets become numbers stored in the printer profile.

### ADR-04 — Photoshop-compatible spot TIFF (W1/w1) for Maintop
- **Status:** Open — **BLOCKER for the "Maintop-ready" label**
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

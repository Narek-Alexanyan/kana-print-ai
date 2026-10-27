# KANA Print AI — Audit of SPEC.md v0.2-draft

> **Historical document (2026-10-26, before any code).** Current state: `ARCHITECTURE.md`, `ROADMAP.md`, `ADRS.md`. Findings S1-1 (PNG in Maintop) and the TIFF questions are tracked there.

**Date:** 2026-10-26 · **Scope:** audit only, no product code · **Spec status:** unchanged (not modified)

**Evidence tags** (from SPEC §15): `VERIFIED` (source + date in `docs/research/`), `USER-CONFIRMED WORKFLOW`, `ASSUMPTION`, `ESTIMATE`, `EXPERIMENT NEEDED`, `BLOCKER`.
**Sources:** every `VERIFIED` claim below has its URL and access date (2026-10-26) in one of these notes:

| Note | Topic |
|---|---|
| `research/tiff_spot_maintop.md` | Photoshop spot TIFF encoding, Maintop/PrintExp, Flexi, choke practice |
| `research/models_pricing.md` | Model licenses, hosted API prices, OCR, GPU hosting |
| `research/payments_armenia.md` | Ameriabank vPOS, ArCa, Idram, Telcell, tax/consumer/privacy law, domain |
| `research/memory_limits.md` | Measured RAM peaks, decompression bombs, libtiff CVEs, BigTIFF, queues |
| `research/poc_w1.py`, `research/memtest.py` (moved to the repository root `research/` in R0) | Research scripts (not product code) |

Prices and model availability change monthly. Re-check every price before you rely on it.

---

## Verdict

**The project is viable as an internal KANA tool first, and only conditionally viable as a paid public product.**

The strongest, cheapest value is already inside KANA's own workflow: cut operator minutes per job, and generate a correct W1 TIFF automatically. Both can be measured within weeks for close to $0.

The public retail product ("pay 490–1,990 AMD to fix your image") has three open risks:
- **Unproven demand.**
- **Payment and compliance overhead.** This is large relative to the expected revenue.
- **A hard technical ceiling on Armenian text.** No generator renders Armenian reliably, and OCR for it is weak.

**Do not build web/payment code until Gates G1–G3 in `BENCHMARK_PLAN.md` pass.**

The spec is unusually self-aware. It already labels most claims as hypotheses, and Phase 0 is correctly scoped. Most findings below sharpen, correct or reorder it, rather than reject it.

---

## Findings by severity

### S1 — Blocking or likely to change the product shape

**S1-1. KANA's own RIP may not accept PNG, yet PNG is the spec's default output.** `EXPERIMENT NEEDED`
- A dealer FAQ lists Maintop import formats as JPG, TIFF, EPS, PS and PDF, with no PNG. This is `ANECDOTAL`; see `research/tiff_spot_maintop.md` §4.
- The spec makes "Generic PNG" the recommended profile (§5, profile 1). If Maintop 6.x cannot import RGBA PNG with usable transparency, then KANA's internal pilot depends entirely on the TIFF+W1 path.

*Correction:* treat **TIFF+W1 as the critical path for the internal pilot**. Treat PNG as the path for *other* shops' RIPs. Confirm Maintop's PNG behaviour on KANA's PC in the same session as the TIFF test (5 minutes).

**S1-2. The Maintop TIFF claim is unverified until KANA's reference file arrives.** `BLOCKER` for the "Maintop-ready" label only.

The spec is correct here, and the research narrows the unknowns.

- *Verified from Adobe's spec and three independent readers (GIMP, ExifTool, tifffile):*
  - Photoshop names and types extra channels through **TIFF tag 34377** (Photoshop image resources), not through `ExtraSamples`. Adobe says it ignores `ExtraSamples` "except for count".
  - The resources that matter are 1006 (Pascal names), 1045 (Unicode names) and **1077 DisplayInfo**.
  - In DisplayInfo, kind = 2 means spot. Each channel record is 13 bytes: colour space, 4×uint16 colour, opacity and kind.
  - The spec is therefore **right that a "generic fifth TIFF channel is not enough"**. A file without tag 34377 shows up in Photoshop as an unnamed alpha channel.
- *Proof of concept:* `tifffile` (BSD-3) wrote RGB+W1 files with a 1006/1045/1077 block, uncompressed, LZW and ZIP. All three read back byte-exact (`research/poc_w1.py`). Nobody has opened them in Photoshop or Maintop yet. `EXPERIMENT NEEDED`.
- *Unknown:*
  - **Polarity.** One third-party reverse-engineering source reports that spot data is stored *inverted* (0 = full ink) in Photoshop 27.x files.
  - Whether Photoshop's TIFF also writes 1053 or other resources.
  - Whether KANA's file is RGB or CMYK.
  - Which compression Maintop accepts.
- *Tool limits:* pyvips can write tag 34377, but it forces `ExtraSamples = 2` and cannot write 0. Pillow cannot write RGB+named spot at all. **Use tifffile for the encoder**, and pyvips for the processing pipeline.

**S1-3. "W1 or w1 depending on printer" is contradicted by community sources.** `USER-CONFIRMED WORKFLOW` vs `ANECDOTAL`
- A Signs101 thread (2025) and a DTF vendor guide both say Maintop needs an uppercase **W1**, and that lowercase fails. W2–W4 are reported for extra white passes.
- The founder's statement that both cases occur may reflect different printer or profile configurations. This must be tested, not resolved by argument.
- *Correction:* the spot name is a per-printer-profile string. Never normalise its case (the spec already says this). Add a Maintop test that loads both `W1` and `w1` files.

**S1-4. Armenian text cannot be reconstructed by any current generator, and OCR for it is weak.** `VERIFIED` (absence of evidence plus engine language lists)
- I found no benchmark showing reliable Armenian glyph generation by gpt-image-2, Nano Banana or FLUX.
- **OCR options for Armenian:**
  - Google Cloud Vision supports `hy` ($1.50 per 1,000 after 1,000 free each month).
  - Tesseract `hye` exists but is weak on degraded print.
  - Azure only detects Armenian; it does not extract the text.
  - PaddleOCR and official EasyOCR lack Armenian.
  - Calfa's Armenian OCR is non-commercial.
- *Consequence:* the "typography-heavy Armenian" class (4/20 of the dataset) is the most likely to fail in Reconstruction mode. In Preserve mode, OCR can only *warn*; it cannot certify text.
- *Correction:*
  - Never let a generator write Armenian (or any) text in Preserve mode.
  - In Reconstruction mode, text regions are masked and preserved or re-typeset with real fonts after the user confirms. Otherwise the job goes to REVIEW.
  - Drop "OCR-verified text" from any marketing claim.

**S1-5. The paying customer is undefined, and the retail price hypothesis is fragile.** `ASSUMPTION`
- Three user groups are listed, but the economics differ sharply between them:
  - **KANA internal:** value = operator minutes saved × wage, plus fewer reprints.
  - **Print shops/designers:** value = the same, at volume; they may resist a per-image fee.
  - **Retail:** a one-off 490–1,990 AMD purchase, through a site that must meet Ameriabank's onboarding rules, with consumer-law withdrawal rights.
- Retail customers of a print shop usually send files *to the shop*. Why would they pre-process them elsewhere? The spec never explains.
- *Correction:*
  - Make **KANA internal minutes-saved the primary Phase 1–2 success metric**.
  - Interview 5 Armenian print shops before building any payment code.
  - Treat retail as a later channel, possibly bundled into KANA's own order flow, which may not need a separate wallet at all.

### S2 — Major correctness or risk issues

**S2-1. Licence traps among likely candidate models.** `VERIFIED` (`research/models_pricing.md`)

| Category | What is affected | Constraint |
|---|---|---|
| Non-commercial | SUPIR/HYPIR (licence explicitly bans paid-server use); StableSR, InvSR and CodeFormer (S-Lab); DiT4SR; BRIA RMBG-1.4/2.0 weights (CC BY-NC); MatAnyone; ZIM; Calfa OCR; anything built on FLUX.1-dev | Cannot be used in the paid product without a commercial licence |
| Defaults that change silently | rembg now defaults to RMBG-2.0 (non-commercial) | Always pin `-m birefnet-general`, `isnet-anime` or `u2net` |
| Non-commercial metrics library | `pyiqa` is PolyForm Noncommercial | Use the standalone LPIPS (BSD-2), DISTS (MIT) and DINOv2 (Apache) packages |
| Copyleft | potrace (GPL-2) | Fine server-side; a problem only if you ship on-prem or desktop builds |
| Copyleft | APISR (GPL-3), Clarity Upscaler (AGPL-3) | Licence obligations apply |

*Correction:* add a licence allowlist to the harness config. Every adapter declares `{licence, commercial_ok, source_url, checked_on}`, and the report flags any non-commercial model used in a "production candidate" run.

**S2-2. Model volatility.** `VERIFIED`
In the last month alone:
- gpt-image-1 was shut down (2026-10-23).
- Gemini 2.5 Flash Image was shut down (2026-10-02).
- The remove.bg API moves to Leonardo.Ai on 2026-12-01.

The spec's adapter abstraction is right. Also:
- Pin the model or version string in provenance.
- Run the benchmark again whenever a provider version changes.
- Never hard-code a price in the code. Log the billed amount.

**S2-3. Blanket alpha thresholding is wrong, but so is passing soft alpha straight into W1.** `VERIFIED` (vendor docs) + `EXPERIMENT NEEDED`
- RIPs differ:
  - Flexi derives white from PNG alpha.
  - CADlink chokes 2–3 px (up to 5 px on black).
  - Caldera has "Smart Choke".
- If KANA builds W1 itself, **KANA owns the threshold, choke and soft-edge policy**, because Maintop is hypothesised to print W1 as given.
- Soft edges (glow, smoke, fur) need either (a) a hard-cut white with RGB fading over the garment, or (b) halftoned/dithered white. Which works depends on the printer, ink and powder, so only a print test can decide.
- *Correction:* the presets `crisp-graphic` and `soft-artwork` become **parameter sets measured on printed swatch cards**, not code constants. See `BENCHMARK_PLAN.md` §5.

**S2-4. Choke must be expressed in mm at output resolution, and applied after final resampling.** `ESTIMATE` (arithmetic checked)
- The spec's arithmetic is correct: at 300 DPI, 1 px ≈ 0.0847 mm and 2 px ≈ 0.169 mm.
- But customer files arrive at arbitrary pixel density. A "2 px" choke on a 72-DPI file scaled to print size equals ~0.7 mm, which is a visible gap.
- Rules:
  - The choke is a physical value in mm.
  - Apply it to the final-resolution W1 only.
  - Use a round structuring element or a distance transform, not a 3×3 square, which chokes diagonals by √2 more.
- Photoshop's "Contract" behaviour on anti-aliased selections must be matched empirically against the reference file.

**S2-5. Memory figures and limits need concrete numbers.** `VERIFIED` (measured on the dev workstation)

| Operation | Peak RAM |
|---|---|
| Pillow decode, 50 MP RGBA | 211 MB |
| …plus `float32` conversion | **1.94 GB** |
| pyvips streaming pipeline, same image | 121 MB |
| pyvips → 200 MP tiled BigTIFF | 225 MB |
| tifffile, full 405 MB 5-channel sheet in memory | ~500 MB |
| tifffile, tiles fed from a generator | 48 MB |

- **4× super-resolution of 12 MP produces 192 MP.** In Real-ESRGAN's reference code, tiling only limits model memory; the *full output tensor* is still allocated (~2.3 GB as float32 RGB), and RGBA runs the model twice.
- **Pillow's default bomb limit** warns at 89 MP and errors at 179 MP. Real 200 MP outputs would trip it, and `MAX_IMAGE_PIXELS=None` would be the wrong fix.
- **libvips has no pixel limit by default, and `fail_on` defaults to `none`.**

*Correction:*
- Use explicit limits: input ≤ 60 MP and output ≤ 300 MP initially, both as `ESTIMATE`s to tune.
- Use `fail_on="error"`, block untrusted libvips loaders, and set `TMPDIR` on disk, not tmpfs.
- Run one job per subprocess with an rlimit/cgroup memory cap.
- Write a custom tile-to-disk wrapper for super-resolution.
- Track a decision rule: "**never upscale more than needed for target size at target DPI**". Most jobs need 2× or less, not 4×.

**S2-6. Payment design assumptions need correcting for Ameriabank.** `VERIFIED` (`research/payments_armenia.md`)
- **Return parameters:** the URL Ameriabank redirects to carries `orderID` and `paymentID`, and they are **not signed**. Finality must come from server-side `GetPaymentDetails`, checking the order ID, amount and status.
- **Webhooks:** none found. Plan for a polling/reconciliation job.
- **Two-stage payments** (pre-auth → `ConfirmPayment`) must be enabled separately by the bank. Default test setups are single-stage plus refund/cancel.
- **Onboarding requirements:**
  - An Armenian resident company.
  - An Armenian-language site, prices in AMD.
  - About, address, phone and email pages.
  - Refund, privacy and cookie policies.
  - Card logos; refunds only back to the card; 3-year transaction records.
- **Fees:** published standard rates are 1.5% (ArCa) and 2.7% (Visa/Mastercard), negotiable (terms ed. 9, effective 2026-04-27).
- **Stripe** does not support Armenia.
- **Legal points that may force design changes** (confirm with an adviser):
  - Fiscal e-receipt (HDM) obligations for online card payments are ambiguous.
  - The EU-aligned consumer law in force since 2026-07-01 gives a 14-day withdrawal right for distance contracts.
- *Correction:* see `ARCHITECTURE.md` (formerly `ARCHITECTURE_PROPOSAL.md`) §6. In short:
  - Use one-stage payments that buy credits, not card pre-auth per image.
  - Credit holds are internal ledger entries.
  - Unused credits are refundable.
  - Get explicit "start processing now" consent before each paid job.

**S2-7. Overengineering in the proposed stack.** `ASSUMPTION` in the spec
- The spec proposes, before any evidence:
  - a Next.js/Nuxt app plus a NestJS API;
  - a contracts package with OpenAPI;
  - Redis+BullMQ;
  - S3;
  - Docker compose;
  - a Python service.
- That is two backend runtimes and a broker for a product with zero users. The spec itself says "simplify aggressively", which is right.
- *Correction:*
  - Phases 1–2 are a **single Python CLI package** and nothing else.
  - For the beta, one TypeScript web app owns users, payments and the ledger, and a Python worker processes images.
  - The two communicate **only through a Postgres jobs table and object-storage keys**, with no Redis and no RPC.
  - See `ADRS.md` ADR-01 and ADR-11.

### S3 — Gaps in acceptance criteria and ambiguities

**S3-1. Conflicting deliverable names.** SPEC §14 asks for `ARCHITECTURE.md`, `DECISIONS.md` and `TASKS.md`. The audit prompt asks for `docs/AUDIT.md`, `ARCHITECTURE_PROPOSAL.md`, `ADRS.md`, `BENCHMARK_PLAN.md`, `IMPLEMENTATION_PLAN.md` and `QUESTIONS.md`. I followed the prompt. A revised `SPEC.md` is **proposed, not written**; see "What changes from v0.2" below.

**S3-2. "Outperform a PrintGo-like competitor" has no definition.** The competitor, how to access it, and the scoring method are all unspecified, and the competitor may not be legitimately accessible. *Correction:* make it optional in G2. The mandatory baselines are (a) Lanczos plus manual Photoshop by a KANA operator, and (b) a generic chatbot workflow.

**S3-3. Acceptance thresholds are missing everywhere.** The spec rightly says thresholds must be calibrated empirically, but gives no rule for *how* they get set. *Correction:* `BENCHMARK_PLAN.md` defines the gates numerically as *initial proposals*, to be revised with founder sign-off after the first print round.

**S3-4. "Black knockout" is undefined.** The spec warns that black may be intentional, but never says what happens to black areas on dark garments. *Correction:*
- The default is no knockout.
- Knockout ("treat near-black as garment") is an explicit per-job option with a preview.
- It never runs automatically in Preserve mode.

**S3-5. The colour pipeline is unspecified for TIFF.** Is KANA's Photoshop TIFF RGB or CMYK, and which ICC profile does it use? Maintop's colour handling of RGB vs CMYK TIFF is unknown. *Correction:* record this in `QUESTIONS.md` Q2. Until it is answered, the encoder supports both RGB+W1 and CMYK+W1 and makes no colour-accuracy claim.

**S3-6. Physical evaluation protocol is under-specified.** "Blind human ratings" has no rater count, scale or tie-break rule. *Correction:* `BENCHMARK_PLAN.md` §4 sets 2 raters minimum, a 1–5 scale on 6 criteria, and a critical-defect veto.

**S3-7. Privacy of the benchmark dataset.** Sending consented customer art to US-hosted APIs (Replicate, fal, OpenAI, Google) is a cross-border transfer under Armenian law HO-49-N. Consent covers it, but the consent form must name the destination. Whether the US is on the agency's adequacy list is `UNVERIFIED`. *Correction:* the consent form lists the providers by name, and the harness refuses to send any image flagged `local_only`.

### S4 — Minor or editorial

- **S4-1. Arithmetic is correct.**
  - The 58×100 cm sheet: 6,850×11,811 px; 5 channels ≈ 404.5 MB.
  - The 58×300 cm sheet ≈ 1.21 GB.
  - Choke conversions are correct.
- **S4-2. BigTIFF.** Classic TIFF caps out at 4 GB. Photoshop reportedly never writes BigTIFF, and Maintop's BigTIFF support is unknown. A 1.2 GB sheet does *not* need BigTIFF, so defer the question until gang sheets.
- **S4-3. Domain.** `kanaprint.ai` returned RDAP 404 on 2026-10-26, so it is probably unregistered. `.ai` requires a 2-year minimum (~$160 at Cloudflare). Trademark is not checked. Defer this cost; it is not needed before beta.
- **S4-4. Budget line.** The $100/month Claude subscription is a coding cost and is not inference credit (the spec already says so). Keep the two in separate ledger lines.

---

## Distinguishing evidence classes (summary table)

| Claim in SPEC | Class | Status after audit |
|---|---|---|
| KANA uses Maintop + PrintExp; Photoshop W1/w1 spot TIFF workflow | USER-CONFIRMED WORKFLOW | Accepted |
| Maintop and PrintExp are separate products: RIP vs printer control | VERIFIED (vendor/dealer) | Spec conflates them slightly in wording |
| TIFF file sizes 50–100 MB, gang sheets ~1 GB | USER-CONFIRMED | Accepted |
| Photoshop spot channel = tag 34377 resources 1006/1045/1077 (kind 2) | VERIFIED (Adobe spec + GIMP/ExifTool source) | New fact |
| Spot data polarity is inverted in TIFF | ANECDOTAL | EXPERIMENT NEEDED |
| Python can write a Photoshop-style spot TIFF | VERIFIED (round-trip read) / EXPERIMENT NEEDED (Photoshop + Maintop) | Promising |
| Maintop W1 must be uppercase | ANECDOTAL | Conflicts with founder; test both |
| Maintop imports PNG | ANECDOTAL "no" | EXPERIMENT NEEDED, high priority |
| Flexi makes white from PNG alpha | VERIFIED (dealer KB) for the feature; not for KANA hardware | Hypothesis for KANA |
| 300 DPI ≠ print quality | Correct | Accepted |
| Learned SR can invent texture | VERIFIED (literature + model notes) | Accepted |
| 490–1,990 AMD price range | ASSUMPTION | Unvalidated; needs interviews |
| $15–30/month CPU server | ESTIMATE | Plausible; not needed until beta |
| Month-1 budget $200–250 | ESTIMATE | Revised: see below |

---

## Top 10 risks (ranked)

| # | Risk | Likelihood | Impact | Mitigation |
|---|---|---|---|---|
| 1 | Python W1 TIFF not accepted by KANA's Maintop (polarity, resources, case, compression) | Medium | High (removes the internal-pilot value) | Reference-file diff, then a one-variable-at-a-time matrix (G1). Fallback: Photoshop droplet/action automation via ADR |
| 2 | No paying demand beyond KANA itself | Medium–High | High | 5 print-shop interviews before payment code; minutes-saved metric |
| 3 | Preserve mode alters text/logos (Armenian especially) | High without guards | High (brand damage, refunds) | Fidelity-first models, text masking, OCR diff → REVIEW, never generate text |
| 4 | White halos / underbase peek from soft alpha or a wrong choke | High at first | Medium–High | Printed swatch cards, measured presets, per-printer profiles |
| 5 | Licence violation via a non-commercial model or the rembg default | Medium | High (legal) | Allowlist + adapter metadata + CI check |
| 6 | Payment/legal compliance (HDM receipts, 14-day withdrawal, site requirements) delays launch | Medium | Medium | Adviser consult in weeks 4–6; credit-pack design; Armenian-language site |
| 7 | Provider churn and price changes break the pipeline or margin | High | Medium | Pinned versions, adapters, logged billed cost, local fallbacks |
| 8 | OOM / decompression bomb / malformed TIFF crashes or a CVE | Medium | Medium | Header-first limits, subprocess isolation, memory caps, pinned libtiff ≥ 4.7.2 |
| 9 | Founder time split between running the print business and coding | High | Medium | Narrow milestones with hard gates; CLI before UI |
| 10 | Benchmark too small or biased (20 images, 1 printer) → false confidence | Medium | Medium | Report per-class results; label claims "on KANA's Maintop + film + ink only" |

---

## What changes from v0.2 (proposed; SPEC.md not edited)

1. **Critical path reordered.**
   - TIFF+W1 compatibility (Phase 2 in the spec) runs **in parallel with Phase 1 from week 1**. It is the cheapest and highest-value experiment.
   - PNG is the output for *other* RIPs, pending the Maintop PNG test.
2. **Primary metric.** KANA operator minutes saved per accepted job, plus reprint rate. Retail revenue is a later hypothesis.
3. **Text policy.** Generators never write text. Text regions are preserved or re-typeset after confirmation, or the job goes to REVIEW.
4. **Stack.**
   - A Python CLI only, through Phase 3.
   - Beta: one TS app plus one Python worker sharing Postgres.
   - No Redis, no NestJS and no monorepo tooling until there is a demonstrated need.
5. **Payments.** One-stage credit-pack purchase via vPOS, server-side verification through `GetPaymentDetails` plus reconciliation polling, an internal ledger for holds, and refundable unused credits.
6. **Limits.** Explicit pixel and RAM limits; one job per subprocess; never upscale beyond target size.
7. **Licence allowlist** is a hard requirement.
8. **Spot name** is configurable per printer profile and case-sensitive; test both cases.
9. **Choke** is in mm at final resolution with a round kernel; presets are calibrated by printed swatches.
10. **Deferred:** auto gang sheets, BigTIFF, Flexi export, subscriptions, mobile, the custom domain, ML training, and the PrintGo comparison (optional).

## Proposed MVP boundary (after gates pass)

**In scope:**
- Upload of PNG/JPG only, ≤ 60 MP, ≤ 50 MB.
- Preflight report.
- Two modes, with Preserve as the default.
- Physical size input.
- Light/dark garment preview.
- QA report with PASS/REVIEW/FAIL.
- Outputs:
  - transparent PNG;
  - Maintop TIFF+W1, **only if G1 passed**, and labelled for the tested printer profile.
- AMD credit packs through vPOS, signed short-lived downloads, 7-day retention, and Armenian/English UI.

**Out of scope:** gang sheets, PDF/PSD/SVG export, Flexi, subscriptions, a public API, mobile, accounts for teams, and automatic retries beyond 1.

## Month-one budget (revised)

| Item | Range (USD) | Tag |
|---|---|---|
| Claude coding subscription | 100 | ASSUMPTION (founder to confirm billing) |
| Hosted model benchmark calls | 15–60 | ESTIMATE: ~20 images × ~8 hosted configs × ≤3 attempts; most calls $0.002–0.05, generative up to ~$0.24 |
| Serverless GPU experiments (optional; local CPU covers most fidelity models at 20 images) | 0–20 | ESTIMATE |
| Hosting | 0 | Local only in month one |
| Domain | 0 (deferred) | — |
| **Cash total, software** | **115–180** | ESTIMATE, medium confidence |
| Print materials (film, ink, powder, garments for ~3 swatch cards + 20 test prints) | Founder data | Not estimated; see QUESTIONS Q6 |
| Operator/founder time | Not cash | Largest real cost |

The spec's $200–250 ceiling is comfortable for software. **The main uncertainty is generative-API spend if Reconstruction is benchmarked broadly**, so the harness enforces a per-run budget cap (default $25).

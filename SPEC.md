# KANA Print AI — Product & Engineering Specification

**Version:** 0.2-draft  
**Date:** 2026-10-26  
**Owner:** KANA Group  
**Status:** **AUDIT FIRST — NOT APPROVED FOR IMPLEMENTATION**  
**Product:** KANA Print AI — by KANA Group  
**Domain candidate:** `kanaprint.ai` (availability/trademark NOT verified); possible staging `ai.kana-store.am` (subject to DNS control).

> **Document contract:** This is a requirements and assumptions document, not a statement that features already work. Treat competitor and provider assertions as unverified until sourced. Do not begin full app development before performing the audit, resolving blockers and documenting accepted architectural decisions (ADRs).

## 1. Executive goal

Build an Armenia-first, later internationally scalable paid web application that turns low-quality customer artwork into *measurably more reliable* print-preparation files for DTF and ultimately UV DTF/other printing. This must be substantially more valuable to customers than manually asking a generic image chatbot to upscale or remove a background. The differentiator is **design fidelity + controlled reconstruction + RIP-specific, empirically validated prepress + QA + reliable production workflow**, not a model brand or guaranteed perfection.

Primary user groups: (1) occasional Armenian retail customers; (2) DTF print shops/designers preparing repeated customer artwork; (3) KANA Group as the first internal pilot. Initial region: Armenia, currency AMD, Armenian/English UI; design core abstractions for later localization, other currencies and payment methods. Future iOS/Android via React Native/Expo, **not MVP scope**.

### Required proof of value

- On predeclared supported input classes, outperform a documented simple-chatbot/manual baseline and an accessible PrintGo-like competitor **on actual print outcomes, time saved and accepted-job cost**.
- Never silently rewrite logos, branded text, or important objects in preserve mode.
- Clearly expose uncertainty; human review and honest failure are valid outcomes.
- Do not claim physical print quality based solely on 300-DPI metadata, visual similarity scores or AI marketing claims.

## 2. Confirmed user workflow (critical evidence)

KANA currently prints DTF using **Maintop / HosonSoft PrintExp**, with a Photoshop preparation workflow:

1. Receive customer's often-poor JPG/PNG/artwork.
2. Manually repair/enhance; prepare artwork and select relevant pixels.
3. Contract selection / white mask by around **1–2 px** (exact Photoshop sequence and physical intent to confirm using reference files).
4. Add Photoshop **spot channel**, named `W1` or `w1` depending on target printer/configuration; names and case must be configurable, **never assumed equivalent**.
5. Save **TIFF with spot channel preserved**; RIP imports that TIFF.
6. Existing individual TIFFs are typically **50–100 MB**; manually built multi-design gang sheets can approach **1 GB**.

User is aware that **SAi Flexi** may import PNG/PDF and generate underbase using its RIP capabilities, but **has not personally validated Flexi with their printer/settings**. Therefore PNG/PDF-to-Flexi support is a **test hypothesis**, not a confirmed compatibility claim.

**Critical test artifacts to collect:** same design's raw source and Photoshop-made TIFF that actually imports/prints with correct W1/w1; screenshot of Photoshop channel panel; sample RIP import/preview and printed test; saved Photoshop TIFF export/compression settings. Without these, **do not assert a Python-created TIFF is Maintop-compatible**.

## 3. Product scopes / non-goals

### Phase 0: feasibility laboratory (build FIRST)

Small CLI-based reproducible harness, 20 consented real artworks, baseline image pipelines, printer-specific alpha/choke + TIFF feasibility experiments, offline QA and printed comparison cards. **No payment integration, user accounts, marketing site or mobile UI needed.**

### MVP after empirical validation

Responsive web; original upload; preflight; mode selection; physical output width/height; suitable artwork processing; light/dark garment preview; QA report (PASS/REVIEW/FAIL, meaningful explanations); final transparent PNG; experimental Maintop TIFF+spot only after import/print validation; secure temporary downloads; AMD payments/credits; limited retry/refund logic. Auto gang-sheet is later unless strong business evidence changes priority.

### Explicit non-goals in v1

No universal RIP compatibility; no guaranteed exact AI recovery from information absent in original; no universal CMYK/white color guarantee; no unlimited subscriptions or unlimited free heavy previews; no homegrown foundation model; no permanent GPU allocation by default; no Photoshop dependency in production unless a measured compatibility blocker forces an explicit ADR; no mobile app yet.

## 4. User modes

### Mode A — Preserve Original (DEFAULT)

Goal: protect relative layout, text, logos, art identity and colors as much as the source permits. Preferred stages: inspect source -> color-managed orientation/normalization -> classify logo/text/flat illustration/photo/anime/gradient -> route to deterministic cleanup, optionally vectorization for genuinely suitable flat art, conservative restoration/upscale, segmentation/background masking as requested -> alpha/matte refinement -> fidelity QA -> export.

A learned super-resolution model (including GAN/CNN/transformer) can invent high-frequency texture; **do not call any model “0% hallucination.”** Compare against simple high-quality interpolation for fidelity. Preserve input separately. For unreadable text require user confirmation or REVIEW; never silently guess content. Output physical resolution must be accurately labelled as target pixel density, not genuine recovered detail.

### Mode B — AI Reconstruction (EXPLICIT OPT-IN)

Goal: attempt to recover severe damage using a stronger generative image editor while explicitly acknowledging changes. Choose suitable reference-based, localized edits *only if evidenced by benchmarks*. Text protection/overlay is difficult on curved/stylized lettering; do not prescribe automatic cut-and-paste as a universal solution. Inspect semantic, layout, typography and identity changes; cap generations/retries; route uncertain results to REVIEW or manual correction. Do not guarantee exact text/brand preservation.

### Common mode requirements

Each job has provenance: source hash, target print dimensions, mode, model/provider/version, prompt/config (where permitted), stages, estimated and actual costs, result hashes, QA findings and operator/consent status. Protect customer artwork privacy. Both pipelines support no-background-removal choice: black pixels may be intentional graphic details, not discardable background.

## 5. DTF prepress pipeline (core domain-specific module)

The print-oriented engine must **separate artwork alpha, color RGB, white underbase mask and RIP export encoding**. They are not interchangeable. White ink mask is a printer/RIP profile concern; generic PNG source must remain reusable.

- Proper straight/premultiplied alpha handling, RGB decontamination to avoid bright fringe contamination and support on black/white garment previews.
- Detect near-transparent pixel fog, isolated components, small holes, edge contamination, thin details and masks; report risks, not universal pass/fail physical standards.
- White underbase mask optionally derived from artwork alpha, with **separately adjustable choke** and threshold/coverage transform. Avoid blind alpha hardening of gradients, fur, smoke or glow.
- Define explicit DTF presets: `crisp-graphic`, `soft-artwork`, optionally `halftone-experimental`; calibrate target RIP/printer through real prints.
- Convert choke to physical units (mm) at target DPI. At 300 DPI, 1 px ≈0.0847 mm, 2 px ≈0.1693 mm. 3×3 erosion is not guaranteed equivalent to Photoshop Contract Selection.
- Do not assume one RIP's interpretation of semi-transparent white agrees with another; printer underbase behavior and head alignment can cause similar white halos.
- All output claims bounded to tested material/ink/RIP/ICC and print process combinations; document test settings.

### Output profiles

1. **Generic PNG**: transparent sRGB RGBA PNG, correct pixel width/height and explicit ICC/profile metadata where supported; NO named white spot channel. Recommended for typical users and RIPs that correctly generate underbase.
2. **Maintop Photoshop-compatible TIFF + W1/w1**: experimental until byte-structure AND real RIP test confirm true Photoshop-style spot channel compatibility. Must preserve separate named spot, correct sample structure, color mode, channel ordering, polarity and any Adobe metadata expected by user's RIP. Generic 'fifth TIFF channel' is **not enough**. Compare with actual Photoshop fixture. TIFF LZW/ZIP/PackBits must be independently validated for RIP compatibility. No quality-losing JPEG compression for hard-edge art.
3. **SAi Flexi PNG/PDF**: research exact version/printer profile support, underbase controls and required export; validate using physical or at least known-correct RIP test. Not marketed as supported before validated.
4. **PDF/PSD/PSB/SVG**: may preserve specific types of separations depending on structure/app; not equivalent to arbitrary named TIFF spot. Not automatic Maintop substitutes. Future research.

**Key feasibility gate:** Python-created TIFF import must display the correct CMYK/color artwork and separate `W1`/`w1` underbase in Maintop, and must print comparably to Photoshop reference. Failure means `Maintop TIFF export` stays disabled / experimental, not launched.

## 6. Gang Sheet Builder (valuable later feature, cost-sensitive)

Motive: many graphics must fit within a roll, typically a configurable **580 mm usable width** (do not assume every printer has same margins). Use physical-mm placement, copies, spacing, nesting constraints, no accidental overlap/cropping. Design layout stored as a small JSON/DB object referencing original asset IDs—not flattened as a giant file until an export job is requested.

### Large file challenges

- 58×100 cm at 300 DPI is ~6,850×11,811 px; 5×8-bit CMYK+W is ~405 MB **uncompressed**; 58×300 cm approaches ~1.2 GB (decimal MB). Actual compressed sizes vary greatly with imagery and spot/mask encoding.
- Output must support server-side streaming/tiled compositing, worker RAM limits, asynchronous export, progress and cancellation, short-lived object storage download, optional TIFF lossless compression proven to work in RIP.
- Candidate delivery paths: segmented TIFF jobs (but total bytes not automatically reduced), individual optimized artworks for **RIP-side nesting if verified**, transparent PNG for compatible RIP, and optimized flattened TIFF when feasible. Segmenting MUST avoid splitting an artwork and preserve print order/spacing.
- Explore BigTIFF support, TIFF strip/tile/compression compatibility, and max dimension constraints of exact RIP build before implementing very long sheets. Do not promise RIP support for BigTIFF.
- ZIP of multiple already-compressed files is not guaranteed to substantially shrink transfer size.
- Future: storage caching, only export final when requested, configurable TTL, size estimates before processing.

## 7. Quality control framework

### Level 1 — deterministic technical checks

Image decode; MIME/header safety; image dimensions/declared physical dimensions/DPI; alpha presence; output integrity; color profile; unexpected bounds/clipping; valid spot structure for tested exports; maximum supported size; process trace and no cross-user leakage.

### Level 2 — fidelity and print-risk checks

Coregister/normalize source vs output before comparison. Evaluate recognized text **with confidence and explicit uncertain review** (Armenian/Russian/English, stylized type), contour structure / drift, transparent mask IoU, RGB differences only in comparable and color-managed regions, perceptual feature signals and local artifact detectors. SSIM alone is unsuitable as acceptance score after restoration; LPIPS/DINO-like semantic similarity alone cannot certify typography or shape. All metric thresholds **experimental, empirically calibrated**; no unvalidated hard-coded ΔE or edge-pixel limits. Show problematic regions and confidence.

### Level 3 — physical DTF print validation

Use same print settings/substrate where possible. Grade on dark/light textile: white halo or underbase peek, fine-line retention, readability and logo geometry, color and gradients, powder adhesion, transfer and basic wash durability, hand-feel where meaningful. Use blind human ratings with notes and machine profile. Do not generalize one XP600 profile's settings to all printers.

**States:** `PASS`, `REVIEW`, `FAIL`. A score cannot override a critical failure. Never claim print-ready for unknown, unvalidated RIP export. Capture benchmark false PASSs, false FAILs, successful-job cost, rework, and subjective appearance. Acknowledge REVIEW/FAIL is part of honest product value.

## 8. Reference validation experiment (mandatory)

### Pilot dataset: 20 explicitly consented customer artworks

- 4 heavily compressed logos
- 4 black-background designs with **intentional** black details
- 4 typography-heavy Armenian/Russian/English graphics
- 4 illustrations/anime/gradient artwork
- 4 low-res photo/glow/smoke-heavy artwork

Document source format, original px, intended print cm and target garment colors; don't include personal/customer data in model public uploads without consent.

### Benchmarks

Use original + baseline Lanczos/manual Photoshop + candidate API enhancement + candidate GPU/open-model (if useful) + ordinary generative chatbot workflow + PrintGo (only if legitimately accessible). Keep identical test inputs/targets. Measure output quality, text mutation, source similarity, hand-cleanup time, real physical print and fully loaded cost per accepted image (including retries/failed outputs). Record model/version and exact billed amount rather than assuming per-image provider prices.

### Maintop TIFF compatibility test matrix

Source PNG + known-working Photoshop TIFF; compare photometric interpretation, channel names, spot metadata, color mode, ICC, compression, pixel polarity, white coverage. Build minimal Python prototype and test `W1`/`w1`, no compression, LZW and ZIP **only if user RIP supports them**. Verify in Photoshop and Maintop, then test small swatches physically at 0/1/2px white choke. Exact TIFF Photoshop channel encoding must be researched from reliable specifications/reference files, not guessed.

## 9. Architecture (proposed, subject to audit)

Use owner's strength: TypeScript business/application tier + narrowly scoped Python image processing.

```text
/apps/web              Next.js or Nuxt 3, TypeScript, accessible responsive UI
/apps/api              NestJS/TypeScript OR simpler server layer after audit
/packages/contracts    Types, OpenAPI-generated client, validation schemas
/services/image-worker Stateless Python: pyvips/libvips, OpenCV, OCR,
                       preserve/reconstruct/alpha/spot TIFF prototype, QC
/infra                 Docker local compose, deployment, secrets templates
```

Postgres for identities/jobs/financial ledger/audit, Redis + BullMQ (or chosen queue) for async jobs, S3-compatible object storage for binary artifacts, presigned uploads/downloads. Worker should process large files in bounded RAM with streaming/tiles, resource caps, max pixel and file size, concurrency control. Do not keep every 22+MP RGBA/float32 stage in RAM. No permanent GPU required; compare external image APIs and serverless GPU. Provider-adapter abstraction and per-job cost limits. Server-verified payment finality + idempotent credit reservation/capture/release. No secrets in client. No automatic training on user uploads.

**Simplify aggressively** for Phase 0; no enterprise monorepo setup before benchmark unless needed. Prefer Python CLI harness and fixtures first; app framework choice via ADR after audit.

## 10. Business and billing

Country-first rollout: Armenia, AMD, Armenian/English. KANA Group as first user; expand to Armenian print shops. Launch likely prepaid credits + optional pay-per-image. Subscription only after usage evidence. Candidate bank integration: **Ameriabank vPOS**, but verify current merchant onboarding, API operation, payment finality, recurring/binding requirements, refunds and actual pricing with bank documents; do NOT assume automatic subscriptions or fixed commission. Other payment rails (Idram/Telcell) may be evaluated after validation. Provider-neutral payment abstraction for later USD/EUR/global gateway. Mobile app-store billing remains later policy research.

Price hypotheses, NOT validated: 490 AMD basic; 500–990 AMD Preserve; 1,200–1,990+ AMD reconstruction depending on complexity; B2B credit packs priced after buyer interviews. Keep expected margin dependent on **fully-loaded cost per paid/accepted export**, payment fee, support, user acquisition and tax, not only provider's cheapest inference cost. Credit holds before expensive generation; proper reservation and no double capture; communicate refund/retry policy.

## 11. Costs and infrastructure constraints

Month-1 **planning ceiling** around USD 200–250 with user-selected **Claude coding subscription $100/mo** as an assumption to confirm in current account billing. Illustration: $100 coding tool; ~$70 API model benchmarks; ~$15 spot GPU experiments; ~$0 initial local hosting; ~$35 contingency = $220. Physical print tests, film/ink/powder/materials, bank/API setup, taxes, domain, operator time and dedicated deployment may add cost. Do not equate API subscription for coding with image processing inference credits. Current model/provider fees, licensing and domain availability all require fresh official verification.

Start local development on owner's workstation; CPU server only for beta (~$15–30/mo planning range, not a binding quote); no 24/7 GPU until empirical break-even. Cold starts, VRAM, data transfer, retries and image quality count in GPU/API comparison. Workloads >20MP can cause OOM; use pyvips and memory profiling, tile where correct, avoid assuming `del/gc.collect()` cures all peaks.

**Do not assert 4 AMD or 20 AMD fully loaded cost** without a reproducible test and invoiced API data. Failed jobs and multiple steps matter.

## 12. Security / privacy / compliance

Verify true bytes + header and pixel limits **before full decode**; timeouts, decompression bomb policy, malware scanning as warranted, per-user quotas, rate limits, private storage with signed URLs and strict tenant authorization, metadata stripping with controlled ICC conversion, short retention policy. Logs should exclude original art and secrets. Use user consent for benchmarking and no training without explicit separate consent. Threat-model remote fetched URLs, malformed TIFFs, cross-user download links, webhook replay, credit double-spend, queue retry duplication, malicious content, unsupported artwork/IP infringement. Check Armenian tax/business/payment rules with qualified advisors before selling.

## 13. Decision register (open ADRs)

- ADR-01: stack: Next.js vs Nuxt; NestJS vs simpler TS API after Phase-0 scope.
- ADR-02: chosen preservation enhancement models based on dataset, fidelity and licensed commercial availability.
- ADR-03: alpha postprocessor: source alpha vs white mask, three presets, RIP-specific calibration.
- ADR-04: Photoshop-compatible named spot TIFF encoding and W1/w1 case sensitivity, real Maintop compatibility.
- ADR-05: SAi Flexi PNG/PDF underbase import validation for actual printer/profile.
- ADR-06: gang-sheet: internal JSON layout, RIP-side nesting vs TIFF segments vs PNG; physical size and max file safety.
- ADR-07: cost/payment: free preflight vs charge timing, price/credit units, reservation/refund policy.
- ADR-08: QA gating and OCR confidence calibrated by real physical print labels.
- ADR-09: data retention, licenses, cloud provider, legal safeguards.
- ADR-10: when to rent GPU, use image APIs or operate dedicated GPU based on quality+economics.

## 14. Acceptance criteria / phase plan

**Phase 0 — Audit & evidence (now):** critique this doc; enumerate blocking ambiguities; verify technical and vendor facts with sources; produce risk-ranked ADR recommendations; implement NO product code until audit accepted. Produce an actionable revised `SPEC.md`, `ARCHITECTURE.md`, `DECISIONS.md` and `TASKS.md` proposal; **do not overwrite original without explicit approval**.

**Phase 1 — image CLI lab:** 20-case dataset, manifest, scripts, baseline, provider cost tracking and side-by-side HTML report. Reproducible fixtures with no customer secrets. Minimal Python environment, not payment system.

**Phase 2 — print engineering:** alpha/white mask/choke variants and Maintop TIFF spot feasibility; physical RIP verification with user-provided Photoshop reference. If export fails, stay PNG-first and make TIFF experimental.

**Phase 3 — Preserve mode:** selective image processing, manual mask fallback, calibrated fidelity QA.

**Phase 4 — Reconstruction:** opt-in generative variants, reliable review/uncertainty messaging, bounded retries.

**Phase 5 — beta web/product:** upload, asynchronous process, report, confirmed export profile, AMD credits/purchase, secure downloads and small pilot with real users.

**Phase 6 — scale:** print shop B2B workflow, gang-sheet optimizations, subscriptions, internationalization, mobile.

### Release hard gates

- Paid outputs only for validated promise/supported input classes.
- Cross-tenant security and payment replay tests pass.
- RIP-specific label 'Maintop-ready' ONLY after real fixture import and physical output tests.
- Measured unit economics and refunds, with cost limits.
- No silent brand/text substitution in benchmark's documented Preserve-supported subset.

## 15. Required external AI agent audit report

The independent reviewer must NOT blindly implement this document or treat any named AI service or recent price as guaranteed. Analyze:

1. What requirements conflict, remain ambiguous, or are implausible?
2. Which DTF assumptions (especially alpha, underbase, choke, TIFF spot, black knockout, Flexi) are wrong or version-specific?
3. What is the minimal reproducible experiment to confirm Python-made spot TIFF in user's Maintop?
4. What architecture avoids premature TS/Python complexity and memory crashes?
5. What image models/approaches should be benchmarked *today* (licensing, API availability, official verified prices)?
6. What QA can realistically detect and what will remain unprovable?
7. What is the conservative project budget + cost/accepted image, including failures?
8. What to eliminate/defer for a 6–8-week focused build?
9. How to ensure startup can eventually add Flexi, gang sheets, new printers and mobile without rewriting the engine?
10. Provide precise P0 tasks with acceptance tests and a safe first coding milestone.

**Response taxonomy:** `VERIFIED` (with sources/date), `USER-CONFIRMED WORKFLOW`, `ASSUMPTION`, `ESTIMATE`, `EXPERIMENT NEEDED`, `BLOCKER`. Separate opinion from evidence and challenge any confident cost/quality claim.

## 16. Needed inputs from owner (do NOT stall basic audit)

- Working Photoshop TIFF containing named `W1` or `w1`, plus original design file; exact Photoshop save settings.
- Maintop/PrintExp build/profile screenshot (and optional Flexi build later).
- A set of 20 customer-artwork test cases with rights/permission and desired print size.
- Choke action details: whether Photoshop contraction is applied to artwork selection or white-only mask.
- Local developer machine specs and whether printer is available for repeatable physical tests.

Audit can proceed immediately without these, but implementation of *validated Maintop-ready TIFF* cannot be signed off without real fixture and RIP test.

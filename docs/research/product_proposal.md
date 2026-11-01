# KANA Print AI: product proposal for an automated print-file designer

**Status: DIRECTION APPROVED.** Proposed 2026-11-01; the founder approved decisions D1–D7 (§13) on 2026-11-01. Issue #37.
- The approval covers direction and priorities. Each implementation item in §12 still gets its own issue and PR.
- Estimates (E) remain estimates; approving the direction does not turn them into measured costs.
- This document does not edit `SPEC.md`. Section 14 lists the SPEC changes it would need; those are proposed separately (CLAUDE.md rule 5).
- Web app, accounts and payments stay gated by G3 and explicit approval (`docs/ROADMAP.md`). Sections 7–11 are design input for that later stage, not a plan to build them now.
- Sources of numbers:
  - **(F)** founder statement, 2026-11-01;
  - **(M)** measured in this repository;
  - **(V)** vendor documentation, checked 2026-10-31 or 2026-11-01;
  - **(E)** estimate. SPEC §11 forbids presenting estimates as costs until they are measured with invoices.

## 0. Summary

A print shop often tells a customer that their image is too poor to print and that a designer must fix it in Photoshop or CorelDRAW. That costs **5,000 AMD or more (F)**. KANA Print AI does that routine fix automatically and cheaply. The user uploads the bad image, chooses a print size and gets a print-ready file they can take to **any** print shop. Print shops use the same tool to stop spending staff time on bad files, and so does KANA's own shop.

Three changes follow from this:
1. **No dead ends.** A refusal from one method sends the image to the next method. It never ends with "no file".
2. **The user approves the result.** No KANA operator sits in the loop. Every change and every risky area is shown before payment.
3. **Enhancement is core.** Cleaning, vectorising and upscaling are what the user pays for. Background removal is one step among them.

## 1. Problem and users

**A real case (F).**
- The customer made a transparent PNG with ChatGPT. The edges were cut badly, background fragments were left in places, and the edges were semi-transparent.
- The shop's designer removed the leftover fragments, firmed and re-cut the edges, and made the semi-transparent parts fully opaque.
- Semi-transparent pixels print badly in DTF. The white underbase prints weakly under them, which leaves halos and blotches.

| User | Today | With KANA Print AI |
|---|---|---|
| **Individual** | Rejected by the shop; pays a designer 5,000+ AMD (F) and waits | Fixes the file for **1,000–2,000 AMD (F, to refine)** in minutes, then takes it to any shop |
| **Print shop** | Staff spend hours on bad files; **100+ bad files per month** per shop (F) | Faster and cheaper per file |
| **KANA** | The same problem | First user |

## 2. Product principles

- **P1. No dead ends.** Each method that refuses passes the image on: R2 → AI matting → alternative candidates → user tools. Even the last step gives the user something to work with.
- **P2. No silent errors.** Every automatic change is visible in a before/after view. Areas the guard flags are highlighted. A BLOCKED result is never shown as a success.
- **P3. The user approves.**
  - When the guard blocks a candidate, the user may still choose it after seeing the highlighted loss.
  - That choice is recorded as the override that ADR-17 already allows (who, when, which findings).
  - A paid "ask a human" option can come later.
- **P4. Their artwork, not a similar one.**
  - Fidelity rules stay (ADR-17, SPEC §4 Mode A): original colours and no invented text, with Armenian lettering protected above all.
  - Generative changes are offered only as an explicit, previewed choice (SPEC Mode B).
- **P5. A file the print shop accepts.** The universal output comes first (§6).
- **P6. Cheap to run and safe to retry.** The architecture makes regeneration nearly free (§9–10) and survives load (§11).

## 3. Job types

| Job | What the user brings | Method | Cost driver |
|---|---|---|---|
| **J1 Bad PNG repair** | An AI-made or badly cut PNG: stray fragments, semi-transparent areas, background-coloured fringe; possibly a "fake transparency" checkerboard drawn into the pixels (E) | **Deterministic** (new R0-repair stage): remove detached fragments, harden alpha, defringe, detect checkerboards | CPU only |
| **J2 Background removal** | An opaque image | R2 for flat art and AI matting (R3, Photoroom) for complex images, run as an ensemble (§5) | $0.02 per AI mask (V) |
| **J3 Low quality** | Small, blurry or JPEG-damaged art | Vectorise flat art; super-resolution for photos; generative restoration only as Mode B. Always previewed before/after | $0.004–0.10 (V) |
| **J4 Already good** | Clean art | Size and export (R0/R1) | CPU only |

**J1 is the proposed first feature.**
- It is the founder's most concrete case and likely common, since customers now make images with chat assistants.
- It needs no AI and can be built and evaluated without accounts or payments.

Its risks:
- Removing "fragments" can delete a letter's dot, a diacritic or punctuation. The guard's evidence rules (G6) and the element logic must protect them.
- Hardening alpha can destroy an intentional shadow or glow. Show the user and offer a toggle.

## 4. Flow

```
1. Upload + print size (mm) + "remove background?" (yes / no / auto)
2. Decode, orientation, sRGB; source-quality check (resolution vs size, blur, JPEG damage, alpha quality)
3. Job type: J1 repair | J2 removal | J3 enhancement offer | J4 pass-through
4. Background work on the SOURCE grid (ADR-17):
      R0 keep alpha (+ J1 repair) | R1 keep background | R2 deterministic | R3 Photoroom mask | candidates
5. Guard on every candidate -> select / restore / offer 2 candidates with highlighted risks
6. User preview on a garment mockup; simple controls:
      enclosed areas transparent/white, harden edges, restore/erase brush, keep background
7. Crop to the artwork, no added margins (ADR-15); enlarge to the print size at 300 DPI only if needed
      (flat art: Lanczos or vector; photos: SR on RGB, alpha resized separately)
8. Pay -> full-resolution export: PNG (+ SVG/PDF for vectors) and/or CMYK TIFF + W1 (choke 1 or 2 px)
```

The crop rule in step 7 is open (decision D5).

## 5. Engine: from single route to ensemble

ADR-17 picks one route per image. The proposal keeps the routes but runs the cheap ones together when the route is uncertain.

- **Ensemble.**
  - R2 (free, about 0.2 s (M)) and Photoroom ($0.02 (V), 0.4–1.2 s (M)) both produce a mask, and the guard scores both.
  - If they agree, the result is automatic. If one loses elements, the other is used. If both are doubtful, the user sees two candidates.
- **Guard-driven restore (research).**
  - The guard already locates lost regions with colour evidence: pixels that differ from the background but were cut.
  - Those regions could be put back into an AI mask automatically, for example a caption that Photoroom dropped.
  - This must be measured. It cannot recover artwork the same colour as the background, which is the guard's blind spot.
- **J1 repair stage.** New and deterministic. It is evaluated on its own set: synthetic bad PNGs plus consented real ones.
- **Enhancement stage.** It is evaluated separately from background removal, as ADR-17 already requires.

**Evidence so far.** All of it is on the 25-item synthetic tuning set, so it is not proof (M):

| Method | Guard NO_LOSS | BLOCKED | NOT_APPLICABLE | Elements lost |
|---|---|---|---|---|
| Photoroom | 13 | 9 | 3 | 104 |
| BRIA | 11 | 11 | 3 | 236 |
| withoutBG | 10 | 12 | 3 | 105 |
| R2 (flat designs only) | 12/12 extracted | n/a | n/a | 0 |

- Photoroom's NO_LOSS count includes white-on-white cases that lost elements the guard cannot see.
- Photoroom removed an entire grey card on one image (IoU 0.04).
- A best-of ensemble is **estimated** at about 18/25 good results, against about 10/25 for Photoroom alone (E). This is the first experiment to run (§12).

## 6. Outputs

| Output | For whom | Status |
|---|---|---|
| Transparent PNG at the print size, 300 DPI | Any shop; most RIPs build the white layer themselves (E, to verify) | In SPEC MVP |
| SVG / PDF (vector) | Vectorised flat art; any size | New |
| CMYK TIFF + W1 spot channel | Shops on Maintop / PrintExp | Proven at print (G1) |

Open question: which formats and RIPs do Armenian shops actually accept? Ask in the shop interviews (E7).

## 7. Preview and download protection

Concern (F): users take the watermarked preview, remove the watermark with an AI tool and never pay.

**The main defence is that the preview is useful to the eye and useless for print.** A 25 cm print needs about 3,000 px at 300 DPI. A preview of about 800 px, even with the watermark removed, is the same bad image the user started with.

- Preview **size**: about 800 px on the long side.
- Preview **form**: flattened onto a garment mockup, with no alpha channel.
- **Zoom**: the server returns small crops for inspecting edges, never the full-resolution image.
- **Watermark**: across the artwork, not in a corner.
- **Limits**: free previews per account per day; an account is required, for example by phone number.

**Residual risk is accepted.** At 1,000–2,000 AMD, removing the watermark, upscaling and re-cutting costs a user more effort than paying. Those users would probably not pay anyway.

## 8. Pricing (draft)

- **Unit: one exported file.** Users do not see tokens. Internally, heavier jobs cost us more.
- **Previews are free within limits**, so users pay only when satisfied (P1). SPEC §3 already rules out unlimited free heavy previews.
- **Individuals**: 1,000–2,000 AMD per file (F), with prepaid credit packs.
- **Print shops**: 100+ files per month (F).
  - Start with **bulk prepaid packs**. SPEC §10 allows subscriptions only after usage evidence.
  - A later subscription might be priced around 300–500 AMD per file, for example 100 files for 30,000–50,000 AMD (E). This needs validation in interviews.
- **KANA**: internal use, no charge.
- **Credits** are reserved when a job starts, captured on download and released on failure or abandonment (SPEC §9). This is idempotent, so a user is never charged twice.
- **Payment rails**: see `docs/research/payments_armenia.md` (Ameriabank vPOS first; Idram/Telcell later).

## 9. Cost model (estimates, not measured)

All figures assume USD 1 ≈ 390 AMD (E).

**Fixed costs, per month (E)**

| Item | Estimate |
|---|---|
| CPU server(s) | $30–60 |
| Photoroom plan floor | $20 (V) |
| Storage and backup | $5–15 |
| Domain, email, monitoring | $5–10 |
| **Total** | **about $60–105 (25,000–40,000 AMD)** |

This excludes the founder's time, support and marketing.

**Variable costs, per attempt**

| Item | Cost |
|---|---|
| AI mask | $0.02 (V) |
| Vectorise | $0.01 (V) |
| Upscale | $0.004–0.10 (V) |
| Payment fee | about 2–3% of the price (E, to confirm with the bank) |
| Large files: a 25×30 cm TIFF is about 50 MB; posters are 400 MB or more (SPEC §6) | storage and traffic |

**Example (E).** Assume 300 exports a month and three previewed images for each export.

| Item | Per export |
|---|---|
| Share of fixed costs | 100–130 AMD |
| AI calls, with cache | about 60 AMD |
| Payment fee | about 45 AMD |
| **Cost** | **about 200–250 AMD** |

At **100 exports a month**, the fixed share alone is about 300 AMD per file. At **1,000 exports**, it is about 30 AMD. Early on, volume matters more than API prices.

## 10. Regeneration and abuse risks

| Risk | Who | Impact |
|---|---|---|
| Endless previews without export | Individuals | We pay the AI calls and earn nothing |
| The same image regenerated 20 times | Subscribers | Cost per file multiplied |
| Bots and abuse | Anyone | Unbounded spend |

**Mitigations, built into the engine from the start:**
1. **Content-addressed cache.** Every stage result is keyed by (input hash, stage, parameters, provider/model version). The same request never calls an API twice. Twenty "regenerates" of the same image cost one AI mask.
2. **Expensive once, cheap many times.** User controls (enclosed areas, edge hardening, size, choke) are deterministic code that runs on cached masks. They cost almost nothing and are unlimited.
3. **AI previews at preview size.** Upscale and vectorise previews run on small images; full resolution only after payment.
4. **Caps on new variants.** Only generative variants produce a new image. Individuals pay for them with credits, which count toward the export price. Subscribers get a fixed number per file, for example 3 (E).
5. **Spend controls.** Each provider has a daily spend cap and a kill switch. Two metrics are watched: cost per export, and the ratio of previews to exports. Alerts fire on unusual users.

## 11. Architecture for load

The founder's requirement (F): the server must withstand many simultaneous uploads and generations. This fits SPEC §9 (async jobs, object storage, stateless workers, provider adapters).

1. **Uploads go straight to object storage** through presigned URLs. The API server never carries image bytes.
2. **The API is stateless.** It creates a job record, returns at once and reports progress by polling or server-sent events. Nothing heavy runs inside a web request.
3. **A job queue with priorities** orders work as paid export > subscriber preview > free preview.
4. **Separate worker pools**, scaled on their own:
   - **fast CPU**: decode, routing, R2, guard, previews;
   - **heavy CPU/RAM**: full-resolution export and TIFF, with bounded memory through tiles and streaming (`docs/research/memory_limits.md`) and pixel and file-size caps;
   - **external calls**: I/O-bound and asynchronous, so many calls wait at once without using CPU.
5. **Autoscaling on queue depth.** Workers are stateless containers. More jobs means more workers, up to a cost ceiling.
6. **Global rate limiter per provider.** A token bucket in Redis keeps calls within each provider's limit (Photoroom 60 per minute (V)). The queue absorbs bursts. A **fallback provider** (BRIA) and a **circuit breaker** take over when a provider is slow or down.
7. **Single-flight deduplication.** Identical requests in flight share one job, keyed by content hash and parameters.
8. **Fairness.** Each user has a concurrency limit, so one user or bot cannot fill the queue.
9. **Backpressure, never silent drops.** When the queue is long, free previews wait with an estimated time while paid work continues.
10. **Idempotency keys** on job creation and on every payment step.
11. **Observability.** Queue depth, p95 latency, error rate, cost per hour and spend caps, with alerts.
12. **Load test before launch.** Targets are to be set with the founder, for example 50 concurrent users and 500 jobs an hour (E).

**Capacity notes.**
- R2 takes at most 0.16 s per design and 1.45 s at 20 MP (M). One 8-vCPU worker should handle thousands of light jobs an hour (E).
- The likely bottlenecks are **full-resolution export** (RAM and file size) and **provider rate limits**, not our own algorithms.
- At 60 calls per minute, Photoroom caps out at about 3,600 masks an hour, which is enough for the start. Higher plans or a second provider can raise it.

**Open technical choice.** SPEC §9 lists a TypeScript API with a Python image worker, so the queue must be readable from both languages. Options are a Redis queue with a plain JSON job protocol, or a Postgres-backed queue. This is decided by an ADR when Stage C is approved.

## 12. What can start before G3

This is engine work only, with no web app, accounts or payments. Each item gets its own issue and PR and needs approval.

1. **J1 bad-PNG repair stage.** Deterministic, with an evaluation set of synthetic bad PNGs plus consented real ones, including the founder's GPT case if the customer agrees.
2. **Ensemble experiment.** R2 + Photoroom + guard selection, plus guard-driven restore, on the synthetic tuning set. About $0.50 from the existing Photoroom plan.
3. **Stage cache.** Content-addressed keys for every stage. The engine is already deterministic, which makes this cheap.
4. **Provider adapter.** Cache, rate limit, spend cap and fallback. Mask-only output stays the rule.
5. **Paired data.** Collect customer originals together with the designer's fixed files, with consent. These are the best ground truth for "as good as a designer".

## 13. Decisions (all approved by the founder on 2026-11-01)

| # | Decision |
|---|---|
| D1 | Approve the positioning: an automated designer for individuals and print shops |
| D2 | The user is the approver. They may choose a guard-flagged candidate, and the choice is recorded as an override (P3) |
| D3 | J1 bad-PNG repair is the first feature |
| D4 | Outputs: PNG first, plus SVG/PDF and the Maintop TIFF |
| D5 | Crop rule: trim fully transparent borders before sizing (approved: yes) |
| D6 | Run the ensemble experiment (§12.2, about $0.50) |
| D7 | Pricing direction: per-file credits; shop packs first, subscription later |

## 14. SPEC changes this would need (proposed separately, not made here)

- **§1 and §3**: the positioning; the PNG/SVG/TIFF outputs; the user as approver.
- **§4**: J1 repair as part of Mode A; enhancement offered with before/after.
- **§7 and the evaluation protocol**: a new outcome next to O1, "the user accepted a candidate without editing". O1 stays the only fully automatic success.
- **§10**: pricing units and the preview policy.

## 15. Open questions

- Which file formats do other shops' RIPs accept, and do they build the white layer themselves?
- Are 1,000–2,000 AMD (individuals) and the shop pack prices right? Validate in interviews (E7).
- Should individuals ever see choke or W1? Proposal: hide them behind output profiles.
- Who handles disputes and refunds when a shop rejects a file we produced?

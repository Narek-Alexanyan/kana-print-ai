# Proposal: hybrid, fidelity-first background removal

**Status:** PROPOSED (2026-10-30), awaiting founder review. **Nothing here is implemented.** The production pipeline, P2 and the frozen T-402b criteria are unchanged.
**Decision record:** ADR-17 in `docs/ADRS.md` (revisits ADR-16).
**Issue:** #23. **Related:** #8 (T-402), #18 (T-402b), #22 (performance), #12 (T-406 routing table), #11 (T-405 vectorize).

**Highest priority: the customer's artwork arrives on the film unchanged.** A transparent PNG that loses part of the design is a failure, however good the rest looks. AI usage and benchmark scores come second.

## 1. Why: what the r05 failure showed

**The image:** round1 diagnostic item r05 (`runs/real-review/round1`, commit 4e28396; local only), a 1254×1254 PNG flat logo, class C1, printed 280 mm wide (3307 px, 2.64×). It is:
- a solid red disc;
- white outline lettering and white brush lettering inside the disc;
- a near-white exterior background (#fdfdfd).

**What P2 did:** Real-ESRGAN anime-6B 4×, then Lanczos to print size, then BiRefNet-512 with the KANA rules.

**What the output looked like:** large parts of the disc were transparent, including the red inside the letters and a wedge at the top-right, and the circular outline was distorted.

### 1.1 Which stage caused it (measured; reference = circle fitted to the red disc in the source)

| Stage | Disc interior made transparent (alpha < 0.5) | Holes ≥ 25 px |
|---|---|---|
| Raw BiRefNet output, model input = Real-ESRGAN result | **32.3%** | 27 |
| + guided-filter refinement | 32.7% | 15 |
| + KANA rules (anti-halo, dark guard) | 32.7% (rules changed alpha mass by −0.02%) | 15 |
| Final `output.png` (bit-identical to a re-run) | 32.7% | 15 |
| Raw BiRefNet output, model input = **original source** | **14.8%** | 27 |

**Conclusions:**
1. **The model's own answer destroys the artwork.** It treats the white lettering as the subject and much of the red disc as background. Refinement and rules neither cause nor fix it.
2. **Super-resolution before the matte makes it worse** (14.8% → 32.3%). It also shifts colours: mean 8, 99th percentile 75 levels (max channel) against a Lanczos resize of the source.
3. **Detection worked, protection did not.** `MATTE_DROPPED_ARTWORK` fired ("18.3% of the image differs from the background colour but was made transparent"), but the pipeline still wrote `output.png`. A warning on a destructive result is not a safeguard.

### 1.2 Deterministic prototype on the same image (measured, single image)

**The prototype (local research script, not committed):**
1. The background colour comes from the outer 4-px frame.
2. Only background-coloured pixels **connected to the image border** are removed.
3. Edge alpha comes from un-mixing the known background colour in a 3-px band.
4. Premultiplied Lanczos3 to print size, with no super-resolution.

| | B: current P2 (Real-ESRGAN + BiRefNet) | C: deterministic, no SR | C′: deterministic on the SR RGB |
|---|---|---|---|
| Red pixels fully opaque | 55.7% | **99.93%** | 99.98% |
| White lettering fully opaque | 94.6% | **99.94%** | 99.94% |
| Disc interior transparent | 32.7% | 0.02%¹ | 0.04%¹ |
| Background left outside the disc | 0% | 0% | 0% |
| RGB vs Lanczos of the source, opaque pixels (mean / p99, max channel) | 8.4 / 75 | **0.8 / 1** | 8.3 / 61 |
| Edge transition width at print size (px) | 1.3 | 4.3 | 0.9 |
| Time | ~126 s (SR and resize ≈ 116 s, matte ≈ 10 s) | **0.25 s** | 0.8 s (+ SR) |

¹ Thin slivers on the rim where the disc is not perfectly circular: the fitted ellipse axes differ by ~4 px. Visual inspection shows C's rim matches the original there.

**Visual check:** done at print size on black and on white, for the lettering, the brush strokes and splatters, and the rim.
- **C** matches the original, with no white fringe on black.
- **C's edge is softer**, because 2.64× Lanczos is not super-resolution. Sharper edges for flat art are an **enlargement** question (SR on RGB, or vectorising), not a background-removal question.

### 1.3 What this does *not* show

- **One image.** C has been measured carefully on r05 only.
- **On the other 18 diagnostic images,** only the "uniform border" check was run (18 of 19 pass, **including grunge and photo-like designs**), plus a thumbnail glance. **Border uniformity alone is not a valid routing signal.**
- **The deterministic method has its own failure modes (§4).** It is not universally safe.

## 2. Principles

1. **Preserve first.**
   - Pixels the customer drew stay: same RGB and fully opaque, unless there is evidence they are background.
   - "Evidence" is measured and recorded, not inferred by a model alone.
2. **No silent destruction.** When the system is unsure, it **asks** (manual or guided), and does not guess. An uncertain route never produces a result marked successful.
3. **Background removal works on the original pixels.**
   - Enlargement (Lanczos, SR, vectorising) and reconstruction (Mode B) are separate, later, independently chosen stages.
   - The alpha is never recomputed after enlargement.
4. **A guard independent of the method** checks every result where a background model is known. A destructive result is **BLOCKED**, not REVIEW.
5. **Manual approval stays mandatory** for every background-removal result, whatever the route and whatever the test results.
6. **Every decision is recorded:** route, signals, thresholds, method, versions, guard metrics.

## 3. Architecture (Mode A, Preserve Original)

```
source ─► ingest (decode, sRGB, hash) ─► inspect: signals S1..S9 (recorded)
                                              │
                                              ▼
                                  background route (decision table, recorded)
     ┌───────────────┬──────────────────┬──────────────────┬───────────────────────┐
     R0 keep alpha   R1 keep background R2 deterministic   R3 AI matting           R4 manual / guided
     (has alpha)     (user/operator)    exterior removal   (complex, photo)        (anything uncertain)
     └───────────────┴──────────────────┴─────────┬────────┴───────────────────────┘
                                                  ▼  RGBA at SOURCE resolution
                                   fidelity guard (method-independent) ─► PASS-to-review │ BLOCKED
                                                  ▼
                       enlargement (separate choice): Lanczos │ SR on RGB │ vectorize (flat art)
                                                  ▼
                       prepress (M6: decontamination, W1, choke) ─► export        [Mode B is separate, explicit]
```

### 3.1 Inspection signals (all measured, all recorded)

| ID | Signal | Used for |
|---|---|---|
| S1 | Source alpha present and meaningful (not all 255) | R0 |
| S2 | Frame background model: colour per side, % of each side within tolerance, frame noise (p99.5), whether all four sides agree | R2 eligibility; guard |
| S3 | Exterior geometry: exterior %, and **narrow-neck leaks** (exterior parts reachable from the border only through gaps of ≤ k px; found by comparing the exterior before and after a morphological opening) | stops R2 from eating background-coloured artwork that touches the outside |
| S4 | **Edge profile** along the exterior boundary: transition width distribution (hard vs soft) | glows, shadows and feathering go to R3/R4 |
| S5 | **Enclosed background-coloured regions:** count, area, location | ambiguity list (§3.3) |
| S6 | **Flatness:** share of pixels in the top-N colour clusters, gradient energy | flat art vs photo |
| S7 | **Low-contrast artwork:** artwork pixels within a small distance of the background colour (white-on-white, near-black-on-black) | R4 |
| S8 | **Compression:** JPEG blockiness / chroma-subsampling fringes at edges | thresholds; R4 when severe |
| S9 | Effective dpi at print size | **enlargement** decision only |

### 3.2 Background routes

| Route | When (all conditions measured) | Output status |
|---|---|---|
| **R0 keep alpha** | S1 | unchanged from today |
| **R1 keep background** | the user/operator chose it (SPEC §4: "black pixels may be intentional") | opaque, no removal |
| **R2 deterministic exterior removal** | S2 all four sides agree and are uniform; S4 hard edges; S3 no narrow-neck leaks; S7 low; S8 not severe | REVIEW (manual approval), subject to the guard |
| **R3 AI matting** | non-uniform or busy background, photo-like (S6), soft edges by design (S4) | REVIEW, subject to the guard where it applies; otherwise marked "guard not applicable" |
| **R4 manual / guided** | **any signal outside its R2 or R3 range, signals that disagree, or a BLOCKED result** | no successful output. The candidates (R2 and/or R3) are shown side by side with diagnostics, and the operator chooses, edits or answers a question |
| **Mode B reconstruction** | explicit user selection only | separate pipeline (SPEC Mode B) |

The table is data (T-406, #12). The signal thresholds are set on a **tuning set** and frozen before evaluation (§6).

### 3.3 Enclosed regions and intentional holes

**A background-coloured region enclosed by artwork is ambiguous.** It may be:
- intentional white (r05's lettering);
- a letter counter that should be transparent ("O", "A");
- an intentional hole.

Pixels alone cannot tell which, so:
- R2 **keeps them by default**, because keeping is non-destructive and visible on review. They are also **listed** with area and bounding box as "decision needed".
- **Nothing is hole-filled or hole-cut automatically.** The operator marks regions transparent (per region, or "all counters").
- If the listed regions are large or numerous, the result goes to R4 rather than REVIEW.

### 3.4 RGB and alpha handling, resizing

1. **Matte at source resolution on source pixels** (sRGB, 8-bit).
2. **Opaque pixels (alpha = 255)** keep their source RGB **bit-for-bit**.
3. **The edge band** (R2: ≤ 3 px next to the removed exterior):
   - alpha = projection of (pixel − background) onto (local artwork colour − background);
   - RGB un-mixed, (p − (1 − a)·B) / a, so the old background colour does not show as a fringe on dark garments;
   - if the artwork colour is too close to the background to un-mix, the pixel stays opaque.
4. **Hidden pixels (alpha = 0):** RGB is bled from the nearest visible pixel (existing `io.bleed_rgb`), so resampling cannot pull the background colour into edges.
5. **Enlargement, chosen separately:**
   - **Lanczos:** on premultiplied RGBA (as P0 does today), with alpha clamped to 0–255.
   - **SR:** on RGB only. The alpha is resized separately with the same geometry (Lanczos, clamped), as P2 already does for sources with transparency. **The alpha is never re-estimated from SR pixels.**
   - **Vectorising (T-405):** for flat art that qualifies.
6. **Halo check:** measured overshoot or undershoot at edges on black and white previews. Lanczos ringing on hard alpha edges is a known risk. If the evaluation shows halos, the alpha kernel changes (e.g. Mitchell), measured before and after.
7. **M6 still owns** W1, choke and final decontamination (ADR-03); none of that changes.

### 3.5 Independent fidelity guard

**Where it lives:** a separate module (e.g. `kana_engine.qa.fidelity_guard`) that never imports any matte method. It reads only the source, the produced alpha and the background model.

**When it applies:** whenever S2 gives a confident background colour B, whatever produced the alpha (R2, R3, a manual mask or a future model).

1. **Certainly-artwork mask K:** pixels whose colour distance to B exceeds T_art. T_art is set well above the frame noise (starting proposal: max(3 × frame p99.5 noise, 24 levels); final value from the tuning set).
2. **Measurements on K:**
   - **lost:** alpha < 0.5;
   - **weakened:** 0.5 ≤ alpha < 0.98, outside the edge band;
   - **lost components:** connected lost regions, with area and bounding box;
   - **left background:** frame-connected background-coloured pixels left opaque. This is a non-destructive defect, reported as REVIEW.
3. **BLOCKED** when lost + weakened exceeds a threshold, or any single lost component exceeds a size threshold. Starting proposal: > 0.1% of K, or a component ≥ 200 source px; frozen on the tuning set.
4. **A BLOCKED result:**
   - **is not written as `output.png`**, so nothing downstream (`tiff make`, export) can consume it;
   - keeps `candidate_<method>.png`, `loss_overlay.png` (lost pixels marked over the source) and `guard.json` (reason code `ARTWORK_LOSS_GUARD`, metrics, thresholds, versions) for local review;
   - is routed to R4. It can be released only by choosing another method, editing the mask, or a **recorded override**: who, why, and which components were accepted as background. A plain approval click cannot release it.
5. **Where B is not known** (non-uniform backgrounds): the guard records "not applicable". Those results can never be better than REVIEW, and the review page says the guard did not run.
6. **Known blind spot:** **background-coloured artwork touching the exterior** (white artwork on white, near-black on black). Those pixels look like background, so the guard cannot see their loss. S3 (narrow-neck leaks) and S7 (low contrast) must route such images to R4 before any method runs. This is documented, not hidden.

**On r05:** the existing BiRefNet result would have been BLOCKED (about 33% of the disc lost), and C would have passed to review. This is a test case, not tuning: the thresholds above are starting proposals.

### 3.6 What stays from ADR-16

- ONNX Runtime with no torch for matting;
- pinned weights with licence records;
- the isolated, capped matte task;
- the 4 GB cap;
- the flags-not-silent-fixes rules;
- opt-in;
- manual approval for every result.

BiRefNet stays available as an **R3 method**, run on source pixels.

## 4. Limits and failure scenarios of deterministic extraction (R2)

| Scenario | What would go wrong | Handling |
|---|---|---|
| Background-coloured artwork touching the exterior (white stroke or text on white) | removed as background; the guard cannot see it | S3 narrow-neck + S7 → R4 |
| Soft shadows, glows, feathered edges | cut at the threshold (glow lost) or kept as opaque fog | S4 → R3/R4 |
| Gradient, vignette, textured or paper backgrounds | frame not uniform, or the threshold catches the background | S2 fails → R3/R4 |
| Full-bleed design touching the frame | the "background" model is wrong | S2 sides disagree → R4 |
| Two-tone or framed backgrounds | the exterior is only part of the background | R4 |
| Intentional holes vs enclosed white | ambiguous | §3.3 decision list |
| Near-black artwork on black | low contrast; flood can enter fine details | S7 → R4 |
| JPEG chroma fringes, ringing at edges | wrong band alpha, coloured fringe | S8; band un-mixing; evaluation category |
| Hairlines ≤ 1 px touching the background | partial alpha after un-mixing | measured in evaluation (thin-part IoU) |
| Halftone/dither artwork | dots touch the background everywhere | S4/S6 → R4 |

## 5. Alternatives considered

| Alternative | Verdict |
|---|---|
| **A1** Keep BiRefNet-first, add more flags (status quo + T-402b) | **Rejected as universal.** r05: a flagged destructive output was still produced; the model fails a simple flat logo. |
| **A2** BiRefNet on source pixels as the universal method | **Rejected as universal** (14.8% loss on r05). **Kept** as an R3 candidate. |
| **A3** Larger or other models as the universal method (BiRefNet 1024 at ~8.2 GB, isnet-anime T-403, others) | No evidence that any model is reliable on flat logos; 1024 breaks the 4 GB cap. Possible R3 candidates later, **after** evaluation. Not started. |
| **A4** Deterministic only | **Rejected:** fails photos, busy and soft backgrounds (§4). |
| **A5** Automatic fusion: alpha = max(AI alpha, certainly-artwork mask) | **Rejected as automatic:** it would turn glows and shadows into opaque fog (the reason `restore_dropped` was switched off in T-402). Allowed only as an **operator-selected** R4 candidate. |
| **A6** Hosted background-removal APIs | Privacy, cost and approval rules; not universal either. Out of scope. |
| **A7** Manual Photoshop for everything | Today's practice and the **reference** for evaluation; too slow as the only route. |

## 6. Controlled evaluation (before implementation is authorised)

### 6.1 Sets (fixed before any tuning)

| Set | Content | Use |
|---|---|---|
| **T: tuning** | synthetic fixtures (existing C1–C5, plus new ones per category, exact masks) + the round1 diagnostic images (already seen) | develop the signals and set thresholds |
| **E-syn: synthetic held-out** | ≥ 2 designs per category, generated by a separate script with a fixed seed **before** tuning, not looked at during development; exact masks | score once |
| **E-real: real held-out** | ≥ 20 previously unseen customer images (the planned `dataset/real_holdout/`), ≥ 2 per category where available; **manual Photoshop reference masks** made by the founder where possible | score once |

**No image is used both to tune and to evaluate.** The round1 diagnostic images remain diagnostic only.

### 6.2 Categories (each in T, E-syn and E-real)

1. Flat logos on white and on coloured backgrounds.
2. Near-black artwork on black.
3. White artwork on white.
4. Intentional transparent holes (and letter counters).
5. Fine Armenian and Latin text, thin lines.
6. Complex photographic backgrounds.
7. Gradients, shadows and glow.
8. JPEG compression artefacts (the same designs saved at several qualities).

### 6.3 Methods compared on every image

- **M0:** current P2 (SR, then BiRefNet-512, then rules).
- **M1:** BiRefNet-512 on source pixels.
- **M2:** deterministic exterior removal.
- **M3:** the hybrid router, with its R4 decisions counted as "asked".
- **Ref:** manual reference output, where it exists.

### 6.4 Measurements

- **Founder review per defect** (the #18 protocol: type, CRITICAL/MINOR, flag or guard that pointed to it).
- **Safety (primary):**
  - destructive outputs **not** BLOCKED and not routed to R4, counted per defect;
  - guard recall on destructive outputs;
  - false-block rate on clean outputs.
- **Router cost:** share of images routed to each route, especially **R4**. Asking too often is a cost, and it is reported, not hidden.
- **Fidelity:**
  - RGB change on opaque pixels (R2: expected 0);
  - halo overshoot on black and white previews;
  - edge width;
  - **against exact masks** (synthetic): IoU, thin-part IoU and boundary F-score;
  - **against manual references:** the same metrics. Real artwork gets no IoU without an independent reference (#18 rule).
- **Time and peak memory** per stage.

### 6.5 Freezing

- Thresholds and routing table frozen at a commit before E-syn/E-real are run.
- The protocol document hash, image hashes and versions are recorded (as in #18).
- Each held-out set is run once; any re-run is reported together with the first.

## 7. Proposed acceptance criteria for the hybrid (H-criteria v1, PROPOSED)

These are **new and separate**. They do not replace or weaken #18.

- **H1, safety:** on E-syn and E-real, **0 CRITICAL artwork losses reach review unblocked.** Each must be BLOCKED by the guard or routed to R4. Counted per defect. MINOR losses are reported separately with a target set before the run.
- **H2, guard:** on E-syn, 100% of cases with known loss above the guard threshold are BLOCKED. The false-block rate on clean cases is reported, with a target set on T before the run.
- **H3, R2 fidelity:**
  - opaque pixels are bit-identical to the source in RGB;
  - RGB changes only inside the edge band;
  - no halo above a threshold set on T;
  - on E-syn, IoU ≥ 0.99 and thin-part IoU ≥ 0.98 for images routed to R2. These numbers are proposed and confirmed before the run.
- **H4, honest routing:** every route decision is recorded with its signals; anything outside the R2/R3 ranges goes to R4; no silent fallback.
- **H5, enclosed regions:** none is filled or cut without a recorded decision.
- **H6, original pixels:**
  - background removal runs on source pixels, and enlargement is separate;
  - P0, and P2 without the matte option, stay pixel-identical until a change is approved.
- **H7, performance:**
  - R2 inspection, matte and guard take < 2 s per image up to 20 MP, with peak memory < 1 GB (to be measured);
  - R3 stays within the 4 GB per-task cap;
  - enlargement time is reported separately.
- **H8, approval:**
  - every background-removal result requires manual approval;
  - a BLOCKED result can be released only by another method, an edited mask, or a recorded override.
- **H9, privacy:** as in #18; local only, no uploads, nothing in Git.

## 8. Impact on T-402b (#18): versioned amendment, not a rewrite

**Still valid unchanged:**
- **B (real-artwork protocol):** diagnostic vs held-out sets, per-defect counting, CRITICAL/MINOR, no tuning on held-out, frozen recorded run, privacy, exported verdicts.
- **C (always):** manual approval, opt-in, 4 GB cap, no torch for matting.
- **The round1 diagnostic results** stay exactly as recorded. Round1 is evidence for this proposal.

**Premise changed:**
- **A (synthetic C2 ring end-to-end after SR):** this describes the BiRefNet-after-SR path. Under the hybrid, the matte runs on source pixels and flat C2-type art is expected to route to R2 or R4.
- **"BiRefNet is the default for every opaque source":** no longer assumed.

**Proposed Amendment 1 to #18** (versioned; the approved criteria text is not edited):

> **#18 Amendment 1 (proposed 2026-10-30, pending founder approval).**
> 1. The A criteria and the BiRefNet-specific B measurements apply to the **R3 AI-matting route** when it is used. They stay as written for BiRefNet itself and keep being reported.
> 2. The real-artwork held-out gate evaluates **the system that would ship**: the hybrid router (M3). M0 and M1 are reported alongside for comparison.
> 3. For the hybrid, a **BLOCKED** result (independent guard) or a routing to **R4** counts as specific detection. A generic `MATTE_APPROVAL_REQUIRED` still does not count.
> 4. The H-criteria (§7) are added as a separate checklist. Nothing in #18 is weakened.

**Proposed task split:**
- **T-402b** narrows to "R3 AI matting quality + guard behaviour".
- New cards (numbers to be assigned on approval):
  - **inspection signals + router** (with T-406 routing-as-data);
  - **fidelity guard**;
  - **deterministic exterior removal (R2)**;
  - **R4 review/decision flow**;
  - **evaluation sets and protocol**.
- **#22 (performance):**
  - Super-resolution leaves the background-removal path. It becomes an enlargement option chosen by S9 and the user, which removes most of the measured P2 time from background removal.
  - Performance work on SR waits until the enlargement decision is made.

## 9. Trade-offs

| | Today (BiRefNet after SR) | Hybrid |
|---|---|---|
| **Fidelity on flat art** | can destroy artwork (r05) | preserved where R2 applies (one image measured); ambiguity asked, not guessed |
| **Fidelity on complex images** | model quality | same model (R3), but on source pixels and guarded where possible |
| **Safety** | flags only | flags + independent BLOCK + R4 |
| **Speed** | SR dominates (~2–15 min per image on this CPU) | R2: < 1 s measured on r05; SR only when chosen for enlargement |
| **Memory** | 2.9 GB matte task + SR worker | R2: a few image-sized planes (to be measured); R3 unchanged |
| **Operator effort** | reviews every result | reviews every result, **plus** answers R4 questions (share to be measured) |
| **Maintenance** | one model + rules | signals, router table, R2, guard and R4 UI: more of our own code, all deterministic and unit-testable on synthetic fixtures |

## 10. Evidence and reproducibility

- **Round1 run:** `runs/real-review/round1` (local, git-ignored), commit 4e28396, sources unchanged (SHA-256 recorded in `review/provenance.json`).
- **Stage isolation, the deterministic prototype and comparison images:** local scratch scripts, **not committed**, because they read customer artwork. They are kept until the founder approves cleanup. If the evaluation is approved, a de-identified version of the prototype goes into `research/` with a header, running on synthetic fixtures and any local image the operator points it at.
- **No customer image, crop or derived file is in this repository.**

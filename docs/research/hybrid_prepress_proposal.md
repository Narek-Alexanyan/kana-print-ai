# Proposal: hybrid, fidelity-first background removal

**Status:**
- **Rev 3 (2026-10-30).** On 2026-10-30 the founder **approved the architecture, the ADR-17 direction, the task split and the evaluation plan**, subject to two clarifications made in this revision: H10 counts only images approved as is, and small details are judged on evidence. See §12, revision history.
- **Guard thresholds are PROVISIONAL**, not production-approved.
- **Implementation is not authorised yet.** **Preparation of the evaluation workflow is authorised** (§6.0).
- The production pipeline, P2 and the frozen T-402b criteria (#18) are unchanged.

**Decision record:** ADR-17 in `docs/ADRS.md` (partly supersedes ADR-16; ADR-16 is kept as the historical record).
**Issue:** #23. **Related:** #8 (T-402), #18 (T-402b), #22 (performance), #12 (T-406 routing table), #11 (T-405 vectorize).

**Highest priority: the customer's artwork arrives on the film unchanged.** A transparent PNG that loses part of the design is a failure, however good the rest looks.

**The goal is useful automation that is safe,** not safe rejection of every difficult image. AI usage and benchmark scores come second.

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
| RGB vs Lanczos of the source, opaque pixels, measured **after** resizing to print size (mean / p99, max channel) | 8.4 / 75 | **0.8 / 1** | 8.3 / 61 |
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
3. **Useful automation is part of the goal.**
   - Asking or blocking is a *safe abstention*, not a success, and not artwork recovery.
   - It is counted and has a limit (§6.4, H10). A system that sends every image to manual fails.
4. **Background removal works on the original pixels.**
   - Enlargement (Lanczos, SR, vectorising) and reconstruction (Mode B) are separate, later, independently chosen stages.
   - The alpha is never recomputed after enlargement.
5. **A guard independent of the method** checks every result where a background model is known. A destructive result is **BLOCKED**, not REVIEW.
6. **Manual approval stays mandatory** before DTF production, for every background-removal result, whatever the route and whatever the test results.
7. **Every decision is recorded:** route, signals, thresholds and their version, method, versions, guard metrics.

## 3. Architecture (Mode A, Preserve Original)

```
source ─► ingest (decode, orientation, sRGB, hash) ─► inspect: signals S1..S9 (recorded)
                                              │
                                              ▼
                                  background route (decision table, recorded)
     ┌───────────────┬──────────────────┬──────────────────┬───────────────────────┐
     R0 keep alpha   R1 keep background R2 deterministic   R3 AI matting           R4 manual / guided
     (has alpha)     (user/operator)    exterior removal   (complex, photo)        (anything uncertain)
     └───────────────┴──────────────────┴─────────┬────────┴───────────────────────┘
                                                  ▼  RGBA on the SOURCE GRID (original resolution)
                                   fidelity guard (method-independent) ─► to review │ BLOCKED → R4
                                                  ▼
                       enlargement (separate choice): Lanczos │ SR on RGB │ vectorize (flat art)
                                                  ▼
                       prepress (M6: decontamination, W1, choke) ─► export        [Mode B is separate, explicit]
```

**The source grid:**
- what it is: the decoded source after EXIF orientation and conversion to 8-bit sRGB, at its **original pixel resolution**;
- what it is not: anything after resizing, SR or vectorising;
- every background-removal method, every guard measurement and every "bit-identical" claim refers to this grid.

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

The table is data (T-406, #12). The signal thresholds are set on the **tuning set only** and frozen before evaluation (§6).

### 3.3 Enclosed regions and intentional holes

**A background-coloured region enclosed by artwork is ambiguous.** It may be:
- intentional white (r05's lettering);
- a letter counter that should be transparent ("O", "A");
- an intentional hole.

Pixels alone cannot tell which, so:
- **Default (no rule applies):** R2 **keeps the region** (non-destructive, visible on review) and **lists** it with area, bounding box and size in mm as "decision needed".
- **Nothing is filled or cut automatically unless an explicit, validated rule applies.** Any automatic rule must be:
  - named and versioned;
  - validated on the tuning set with its measured error rate;
  - approved by the founder before it runs.
  
  Example: "a counter of a recognised letter shape is transparent". No such rule is proposed yet.
- **Uncertain regions** (no approved rule matches confidently) are never decided automatically. They stay listed.
- **If the listed regions are large or numerous,** the result goes to R4 rather than REVIEW.
- **Every region decision is recorded:** rule id and version, or operator.

### 3.4 RGB and alpha handling, resizing

Three layers, each **specified and evaluated separately**:

**Layer 1: background removal on the source grid** (the fidelity claim lives here).
1. Matte at the original source resolution, on source pixels.
2. **Every pixel with alpha = 255 keeps its source RGB bit-for-bit,** measured on the source grid **before any resizing**.
3. **Hidden pixels (alpha = 0):** RGB is bled from the nearest visible pixel (existing `io.bleed_rgb`), so later resampling cannot pull the background colour into edges. This never touches visible pixels.

**Layer 2: edge decontamination** (R2: the ≤ 3-px band next to the removed exterior; source grid).
- alpha = projection of (pixel − background) onto (local artwork colour − background);
- RGB un-mixed, (p − (1 − a)·B) / a, so the old background colour does not show as a fringe on dark garments;
- if the artwork colour is too close to the background to un-mix, the pixel stays opaque;
- **only band pixels (0 < alpha < 255) may change RGB.** Evaluated separately: composites over black and white compared with the reference.

**Layer 3: enlargement** (separate choice, after the guard).
- **Lanczos:** on premultiplied RGBA, with alpha clamped to 0–255.
- **SR:** on RGB only. The alpha is resized separately with the same geometry (Lanczos, clamped). **The alpha is never re-estimated from SR pixels.**
- **Vectorising (T-405):** for flat art that qualifies.
- **Evaluated separately** against a reference premultiplied Lanczos of the exact source-grid RGBA, for:
  - interior colour change;
  - halo overshoot or undershoot on black and white previews;
  - edge width.
- If halos appear, the alpha kernel changes (e.g. Mitchell), measured before and after.

**M6 still owns** W1, choke and final decontamination for the RIP (ADR-03); none of that changes.

### 3.5 Independent fidelity guard

**Where it lives:** a separate module (e.g. `kana_engine.qa.fidelity_guard`) that never imports any matte or extraction method. It reads only:
- the source;
- the produced alpha;
- the background model;
- the job's print width.

**When it applies:** whenever S2 gives a confident background colour B, whatever produced the alpha (R2, R3, a manual mask or a future model).

#### 3.5.1 Definitions

All measurements are on the **source grid**.

- **Alpha from another resolution:** it is resampled to the source grid before measuring (area averaging when shrinking, bilinear when enlarging). The resampling is recorded.
- **Pixel distance:**
  - areas are in **source pixels**;
  - lengths are also expressed **in mm at print size** (source px × print width mm / source width px), because whether a detail matters depends on its printed size.
- **Colour distance:** d(p) = max over R, G, B of |p − B| (0–255).
- **Frame noise n:** the 99.5th percentile of d over the 4-px frame.
- **Certainly-artwork mask K:** pixels with d > T_art, where T_art = max(3·n, 24) (provisional).
  - **Denominator for every percentage = |K|**, the number of K pixels in the whole image.
  - Pixels at or below T_art (anti-aliased rims, near-background artwork) are **not** in K. Their loss is the guard's blind spot (§3.5.4).
- **Artwork elements:** connected components of K, with **8-connectivity**. Per element we record:
  - area;
  - bounding box (px and mm);
  - stroke width (2 × the maximum of the distance transform inside the element);
  - skeleton length.
- **Lost pixel:** a K pixel with alpha < 128.
- **Weakened pixel:** a K pixel with 128 ≤ alpha < 250, at least 2 px inside the element's boundary (anti-aliasing excluded).
- **Lost regions:** connected components of lost pixels (8-connectivity).
- **Rim-only region:** a lost region lying entirely within 1 px of the boundary of an element whose stroke width is > 3 px (a slight erosion of a thick shape, not a missing detail).

#### 3.5.2 Blocking rules (any one blocks; all values PROVISIONAL)

| Rule | Blocks when | Provisional value | Catches |
|---|---|---|---|
| G1 overall | lost pixels / \|K\| > p_lost | 0.1% | widespread loss (r05: ~33% of the disc) |
| G2 region area | any lost region ≥ A_reg source px | 200 px | a large missing part |
| G3 region printed size | any lost region that is not rim-only, with its larger dimension at print size ≥ L_mm | 0.5 mm | **a missing letter, dot, diacritic or logo detail, however few pixels it has** |
| G4 element damage | any element above the noise floor that loses ≥ f_el of its pixels, **or** ≥ f_sk of its skeleton | 20% / 10% | a broken thin line, a missing letter inside a joined word |
| G5 semi-transparency | weakened pixels / \|K\| > p_weak, or any element ≥ 20% weakened | 0.5% | design made semi-transparent |

**Why size alone is not the test:** G3 and G4 measure printed size and structure, not pixel count. A lost "i" dot, an Armenian diacritic or a cut hairline blocks even when it is 10 source pixels.

**Small elements (area < 4 source px, or larger dimension < 0.2 mm at print size)** are **not dismissed as noise because of their size.** A tiny Armenian character detail, a punctuation mark (e.g. ՛ ՜ ՞ ։ . ,), an "i" dot, a hairline fragment or an intentional dot can be critical. A lost small element is judged on **evidence**, rule G6 (provisional, like every rule here):

| Evidence that a small element is real artwork (from the source alone) | Evidence that it is compression noise |
|---|---|
| strong contrast to the background (e.g. d ≥ 2·T_art) and uniform colour inside the element | contrast just above T_art, colour that varies inside the element |
| **context:** near larger artwork in a typical relation (above or beside a letter stem, on a text baseline, continuing a line or dotted pattern) | isolated, far from other artwork |
| similar small elements elsewhere were kept (a repeated dotted pattern) | sits on JPEG 8×8 block edges or ringing next to strong edges (S8) |
| lossless source (PNG), or a high-quality JPEG with low measured noise | heavily compressed source with high frame noise |

- **G6 BLOCK:** strong evidence (contrast **and** context). Example: a punctuation dot next to text that the alpha removed.
- **G6 REVIEW with a specific, located flag** (`SMALL_DETAIL_LOST`): some evidence. The flag points to the exact location, so if it overlaps the defect it counts as specific detection (§6.4). It is not a generic REVIEW.
- **No evidence:** the element is **listed** with its position ("n tiny elements lost") on the review page and in `guard.json`. It is never silently ignored, and never reported as a pass for that element.
- **Calibration and reporting:**
  - The evidence thresholds are calibrated on the tuning set: small artwork details in the must-block suite, and JPEG speckle in the must-pass suite (§3.5.5).
  - G6's own block rate, review rate and false-alarm rate are reported separately from G1–G5.
  - G6 is provisional and must be evaluated before any production use.

#### 3.5.3 What BLOCKED means

- **No `output.png` is written,** so nothing downstream (`tiff make`, export) can consume it.
- **Kept for local review:**
  - `candidate_<method>.png`;
  - `loss_overlay.png`: lost and weakened pixels marked over the source, with every triggering region outlined;
  - `guard.json`: reason code `ARTWORK_LOSS_GUARD`, the triggering rule(s), every lost region with bbox (px, mm), the metrics, the threshold-config version and hash, and the software versions.
- **Routed to R4.** It can be released only by:
  - choosing another method;
  - editing the mask;
  - a **recorded override**: who, why, and which listed regions were accepted as background.
- **A plain approval click cannot release it.**
- **A generic REVIEW flag is never treated as the safeguard.**

#### 3.5.4 Limits

- **No background colour (B) known** (non-uniform background): the guard records "not applicable". Those results can never be better than REVIEW, and the review page says the guard did not run.
- **The guard cannot reliably detect loss of artwork that is indistinguishable from the background.** This covers:
  - artwork in the background colour, or close to it, especially where it touches the exterior (white on white, near-black on black);
  - anti-aliased rims below T_art;
  - very faint glows.
  
  Such pixels are not in K, so their loss is **invisible** to the guard. **A guard result says nothing about them.** The only protections are routing (S3 narrow-neck, S7 low contrast → R4, before any method runs) and human review. This limitation is shown on the review page whenever S7 finds low-contrast artwork.

#### 3.5.5 Calibration (no tuning on held-out sets)

Thresholds are set **only on the tuning set T** (§6.1):
1. **Must-block suite:** losses injected programmatically from exact synthetic masks, at graded sizes:
   - remove one letter (Latin and Armenian, several sizes);
   - remove a dot or diacritic;
   - cut a 0.3–1 mm segment of a hairline;
   - remove a small logo element;
   - make a region 50% transparent;
   - an r05-type large loss;
   - **small critical details below 4 px / 0.2 mm,** at several source resolutions and JPEG qualities:
     - Armenian punctuation and marks (՛ ՜ ՞ ։);
     - small hooks or tails of Armenian letters;
     - periods, commas, "i"/"j" dots;
     - 1-px hairline fragments;
     - intentional single dots in a pattern.
     
     These must reach **G6 BLOCK or a located `SMALL_DETAIL_LOST` REVIEW**; their outcomes are reported per type.
2. **Must-pass suite:**
   - correct alphas from exact masks;
   - the same after JPEG (q 60–95) and resample round-trips;
   - a 1-px anti-alias erosion of thick shapes;
   - **JPEG speckle and ringing removed by a correct alpha** (must not block; any `SMALL_DETAIL_LOST` raised is counted as a false alarm);
   - R2 outputs on T.
3. **Choosing values:** the **most lenient** values that block **100% of the must-block suite** are chosen (for small details, block **or** a located review). The resulting false-block and false-alarm rates on the must-pass suite are reported. If they are too high, the founder decides the trade-off, documented, **before freezing**.
4. **Freezing:** values go into a **versioned threshold config** (version + SHA-256 recorded in every `guard.json`), frozen at a commit before E-syn and E-real run.
5. **After the held-out runs:** any change after seeing held-out results needs documented founder approval, a new config version, and a **fresh** held-out set.
6. The round1 diagnostic images and their founder verdicts may be used for development checks (they are tuning-side), never for final acceptance.

**On r05:** the existing BiRefNet result would be BLOCKED by G1, G2 and G3, and C would go to review. This is an observation, not calibration.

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
| Intentional holes vs enclosed white | ambiguous | §3.3 |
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

## 6. Controlled evaluation

### 6.0 Authorisation (founder, 2026-10-30)

- **Preparation of the evaluation workflow is authorised:** protocol, synthetic generators, tuning fixtures, frozen synthetic held-out set, review-tool support for the outcome taxonomy. Work starts only after PR #24 is merged and the task is opened (§11, T-408).
- **Images:**
  - the round1 diagnostic images for diagnostic analysis;
  - synthetic tuning fixtures;
  - a separately frozen synthetic held-out set;
  - **≥ 20 unseen real artwork examples** for final evaluation.
- **Manual Photoshop reference masks** are authorised for selected test images where feasible. They are private and outside Git.
- **No upload** of customer images or derived outputs to external services.

### 6.1 Sets (fixed before any tuning)

| Set | Content | Use |
|---|---|---|
| **T: tuning** | synthetic fixtures (existing C1–C5, plus new ones per category, exact masks) + the guard's injected-loss and clean suites (§3.5.5) + the round1 diagnostic images (already seen) | develop the signals; set every threshold |
| **E-syn: synthetic held-out** | ≥ 2 designs per category, generated by a separate script with a fixed seed **before** tuning starts; frozen by SHA-256; not looked at during development; exact masks | score once |
| **E-real: real held-out** | ≥ 20 previously unseen customer images (`dataset/real_holdout/`, git-ignored), ≥ 2 per category where available | score once |

**Rules:**
- **No image is used both to tune and to evaluate.** The round1 diagnostic images remain diagnostic only.
- **Ground truth is never the output of an evaluated method.**
  - Synthetic exact masks come from the generator.
  - Real references are made **by hand in Photoshop from the source alone, without opening or editing any candidate output** (so they are not anchored to an algorithm's answer). They are stored privately (e.g. `dataset/real_holdout/refs/`, git-ignored), with their SHA-256 recorded.
- **Real images without a reference:** founder judgement per defect only, with no IoU (#18 rule).
- **Fixed before the E-real run:** the founder labels each E-real image's category and whether it is "flat artwork on a uniform background", so automation targets are not judged after the fact.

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
- **M3:** the hybrid router with the guard.
- **Ref:** manual reference output, where it exists.

**In evaluation mode, the R2 and R3 candidates are produced for every image,** even when M3 routes to R4 or blocks, so the reviewer can judge whether the referral or block was necessary.

### 6.4 Outcomes (reported separately, never merged into one "success" number)

**Each image gets exactly one outcome for M3:**

| Outcome | Definition |
|---|---|
| **O1 Automatic success** | M3 produced an output (R0/R2/R3), not blocked, and the founder approves it **as is, with no manual correction of any kind**. **Only O1 counts as automatic processing success** |
| **O1M Approved after manual correction** | output produced and not blocked, with no artwork-loss defect, but approved only **after a manual correction** (e.g. removing leftover background, editing an edge, deciding an enclosed region by hand). A valid **manual-assisted** workflow, reported separately; **never counted as automatic success** |
| **O2 Correctly blocked** | the guard blocked it, and the founder confirms the blocked candidate has ≥ 1 CRITICAL defect |
| **O3 False-positive block** | the guard blocked it, but the founder would approve the candidate as is, or with MINOR defects only |
| **O4 Correctly routed to manual** | routed to R4 by the signals, and the founder confirms that the best automatic candidate has a CRITICAL defect, or that the case needs a human decision (e.g. ambiguous enclosed regions) |
| **O5 Unnecessary manual referral** | routed to R4, but the candidate of the route that would otherwise apply would be approved as is |
| **O6 Unsafe pass** | an output was produced and not blocked, with ≥ 1 artwork-loss defect. **Missed artwork losses are counted per defect**, by severity (#18 definition) |
| **O7 Passed with other defects** | an output was produced with background left, halo or other non-loss defects only, and the founder would **not** approve it even after a small manual correction |

**Precedence for produced, unblocked outputs:**
1. any artwork-loss defect makes it **O6**;
2. otherwise, approved as is makes it **O1**;
3. otherwise, approved after manual correction makes it **O1M** (what was corrected is recorded);
4. otherwise it is **O7**.

**The report groups:**
- **automatic success** (O1);
- **manual-assisted** (O1M);
- **correctly blocked** (O2) and **false block** (O3);
- **sent to manual**: correctly (O4) and unnecessarily (O5);
- **unsafe pass** (O6, per defect);
- **other defects** (O7).

**Detection vs abstention (per defect):**
- **Specifically detected:** a specific flag or the guard's lost-region list **identifies the defect**, meaning the listed region overlaps the defect's location.
- **Safe abstention:** a BLOCK or R4 routing that does not identify the defect. It counts as safe (the defect cannot reach production) but **not** as detection, and **not** as successful processing or artwork recovery.
- **Manual assistance** (O1M, O4, O5) is a valid workflow, but never automatic processing success.
- `MATTE_APPROVAL_REQUIRED` never counts as detection.

**Also reported:**
- per-route counts;
- the guard's recall on candidates with losses;
- the false-block rate;
- **time and peak memory per stage and per route**;
- fidelity metrics per layer (§3.4): source grid, edge band, enlargement;
- against exact masks and manual references: IoU, thin-part IoU, boundary F-score.

### 6.5 Freezing

- Thresholds, routing table and guard config are frozen at a commit before E-syn and E-real are run.
- The protocol document hash, image hashes, reference hashes and versions are recorded (as in #18).
- Each held-out set is run once. Any re-run is reported together with the first, never instead of it.

## 7. Acceptance criteria for the hybrid (H-criteria v1 rev 3, PROPOSED)

These are **new and separate**. They do not replace or weaken #18. **All numeric values are provisional** and must be confirmed by the founder **before** the held-out runs.

- **H1, safety:** on E-syn and E-real, **0 CRITICAL artwork losses in O6** (unsafe pass), counted per defect. MINOR losses in O6 are reported separately, with a target set before the run.
- **H2, guard:**
  - on E-syn, 100% of candidates with injected or known losses that match a G-rule are BLOCKED (small details under G6: BLOCK or a located `SMALL_DETAIL_LOST` review);
  - this criterion says nothing about loss of artwork indistinguishable from the background (§3.5.4), which is covered only by routing (H4) and review;
  - the false-block rate (O3) is reported against a target set on T before the run.
- **H3, R2 fidelity, per layer:**
  - **H3a source grid, before any resizing:** every pixel with alpha = 255 is bit-identical to the source RGB;
  - **H3b edge band:** RGB changes only where 0 < alpha < 255; composites over black and white within a tolerance set on T;
  - **H3c enlargement:** compared with the reference premultiplied resize of the source-grid RGBA, with no halo above a threshold set on T;
  - on E-syn, images routed to R2 reach IoU ≥ 0.99 and thin-part IoU ≥ 0.98 (on the source grid).
- **H4, honest routing:** every route decision is recorded with its signals. Anything outside the R2/R3 ranges goes to R4. No silent fallback.
- **H5, enclosed regions:** none is filled or cut except by an approved, validated, versioned rule (§3.3) or an operator decision, each recorded.
- **H6, original pixels:**
  - background removal runs on the source grid, and enlargement is separate;
  - P0, and P2 without the matte option, stay pixel-identical until a change is approved.
- **H7, performance:**
  - R2 inspection, matte and guard take < 2 s per image up to 20 MP, with peak memory < 1 GB (to be measured);
  - R3 stays within the 4 GB per-task cap;
  - enlargement time is reported separately.
- **H8, approval:**
  - every background-removal result requires manual approval before DTF production;
  - a BLOCKED result can be released only by another method, an edited mask, or a recorded override.
- **H9, privacy:** as in #18. Local only, no uploads; images, references and outputs are kept out of Git.
- **H10, useful automation** (an all-manual or all-blocking system fails). **Only O1, approved as is with no manual correction, counts toward these targets.** O1M (approved after manual correction), blocked and manual-routed images do not count, however good the final result:
  - **E-syn:** O1 ≥ 80% of images in the categories meant for R2 (flat artwork on a uniform background);
  - **E-real:** O1 ≥ 50% of all images, and O1 ≥ 70% of the images the founder labelled "flat artwork on a uniform background" before the run;
  - O1M is reported next to O1 but is not added to it;
  - **O5 (unnecessary manual) ≤ 15%** of images and **O3 (false blocks) ≤ 10%**;
  - provisional numbers, confirmed before the run.

## 8. Impact on T-402b (#18): versioned amendment, not a rewrite

**The approved #18 criteria text is not edited.** Amendments are recorded as dated comments on #18 and here.

**Still valid unchanged:**
- **B (real-artwork protocol):** diagnostic vs held-out sets, per-defect counting, CRITICAL/MINOR, no tuning on held-out, frozen recorded run, privacy, exported verdicts.
- **C (always):** manual approval, opt-in, 4 GB cap, no torch for matting.
- **The round1 diagnostic results** stay exactly as recorded. Round1 is evidence for this proposal.

**Premise changed:**
- **A (synthetic C2 ring end-to-end after SR):** this describes the BiRefNet-after-SR path. Under the hybrid, the matte runs on source pixels and flat C2-type art is expected to route to R2 or R4.
- **"BiRefNet is the default for every opaque source":** no longer assumed.

**Proposed Amendment 1, rev 3** (replaces the rev 1 and rev 2 *proposals* posted on #18 on 2026-10-30, before any approval; all stay on record):

> **#18 Amendment 1 rev 3 (proposed 2026-10-30, pending founder approval).**
> 1. The A criteria and the BiRefNet-specific B measurements apply to the **R3 AI-matting route** when it is used. They stay as written for BiRefNet itself and keep being reported.
> 2. The real-artwork held-out gate evaluates **the system that would ship**: the hybrid router with the guard (M3). M0 and M1 are reported alongside. Results use the outcome categories O1, O1M and O2–O7 (proposal §6.4). **Automatic success means O1 only:** approved as is, with no manual correction. Approval after manual correction (O1M) is reported separately as manual-assisted.
> 3. **Detection vs abstention:**
>    - A defect counts as **specifically detected** only if a specific flag or the guard's lost-region list identifies it (location overlap).
>    - A BLOCK or R4 routing that does not identify the defect is **safe abstention**. It does not count as detection, success or artwork recovery, and is reported separately.
>    - "Missed artwork loss" (#18 B.2) means a loss in an output that was produced and not blocked (O6).
>    - `MATTE_APPROVAL_REQUIRED` still never counts.
> 4. The H-criteria v1 rev 3 (proposal §7), including **H10 useful automation, counted on O1 only**, are added as a separate checklist. Nothing in #18 is weakened.

## 9. Trade-offs

| | Today (BiRefNet after SR) | Hybrid |
|---|---|---|
| **Fidelity on flat art** | can destroy artwork (r05) | preserved where R2 applies (one image measured); ambiguity asked, not guessed |
| **Fidelity on complex images** | model quality | same model (R3), but on source pixels and guarded where possible |
| **Safety** | flags only | flags + independent BLOCK + R4 |
| **Automation** | every result needs review | every result still needs approval; a share must be approvable as is (H10) |
| **Speed** | SR dominates (~2–15 min per image on this CPU) | R2: < 1 s measured on r05; SR only when chosen for enlargement |
| **Memory** | 2.9 GB matte task + SR worker | R2: a few image-sized planes (to be measured); R3 unchanged |
| **Operator effort** | reviews every result | reviews every result, **plus** answers R4 questions (O4 + O5 share, measured and limited) |
| **Maintenance** | one model + rules | signals, router table, R2, guard and R4 flow: more of our own code, all deterministic and unit-testable on synthetic fixtures |

## 10. Evidence and reproducibility

- **Round1 run:** `runs/real-review/round1` (local, git-ignored), commit 4e28396, sources unchanged (SHA-256 recorded in `review/provenance.json`).
- **Stage isolation, the deterministic prototype and comparison images:** local scratch scripts, **not committed**, because they read customer artwork.
  - They are kept until the founder approves cleanup.
  - A de-identified version of the prototype goes into `research/` with a header as part of T-408 or T-410, running on synthetic fixtures and any local image the operator points it at.
- **No customer image, crop or derived file is in this repository.**

## 11. Implementation tasks (proposed; none started)

Each task is one branch and one PR, with its own tests, and is opened as an issue only after approval.
- **Recommended order:** T-408, then T-411, then T-410, then T-409, then T-412.
- **Why T-408 first:** E-syn must be frozen before any tuning.
- **Why T-411 early:** the guard also protects the existing experimental `--matte` path.

### T-408: Evaluation workflow (prerequisite; preparation authorised 2026-10-30)
- **Scope:**
  - evaluation protocol document;
  - category generator for synthetic fixtures with exact masks;
  - the guard's must-block / must-pass suites (data only);
  - **E-syn generated and frozen (SHA-256) before tuning;**
  - review-tool support for outcomes O1, O1M and O2–O7 (including what was manually corrected), candidate display and reference-mask comparison;
  - the small-detail must-block items and the JPEG-speckle must-pass items (§3.5.5).
- **Out of scope:** any change to `src/` processing.
- **Acceptance:**
  - generators are deterministic (same seed → byte-identical files);
  - E-syn hashes are committed in the protocol (the images are not committed);
  - the review tool exports outcome-coded verdicts;
  - no customer data in Git.
- **Tests:** generator determinism; mask/image consistency; review-tool export and import round-trip; tracked-file guard.

### T-409: Image inspection and route selection
- **Scope:**
  - signals S1–S9 on the source grid;
  - versioned routing table as data (absorbs T-406 / #12);
  - a recorded route plan (JSON schema);
  - `kana-lab inspect` to print plans.
- **Not wired** into P2 or `tiff make`.
- **Acceptance:**
  - each signal is correct on synthetic fixtures with known answers (uniform vs gradient frame, narrow neck, hard vs soft edge, enclosed regions, flatness, low contrast, JPEG severity);
  - signals that disagree or fall outside a range route to R4;
  - the same input gives a byte-identical plan;
  - < 1 s and < 1 GB at 20 MP;
  - thresholds are tuned on T only;
  - P0/P2 outputs are unchanged.
- **Tests:** a unit test per signal; route-table tests; "uncertain → R4" property tests; architecture import rules; existing P0/P2 tests green.

### T-410: Deterministic background extraction (R2)
- **Scope:**
  - R2 on the source grid: border-connected exterior, edge-band un-mixing, hidden-RGB bleed;
  - enclosed-region listing (§3.3);
  - **refusal with a reason code** when preconditions fail;
  - review files.
- **Not wired** into P2.
- **Acceptance:**
  - H3a (bit-identical opaque RGB on the source grid) and H3b;
  - IoU ≥ 0.99 / thin-part IoU ≥ 0.98 on T fixtures;
  - enclosed regions never filled or cut, only listed;
  - refuses non-uniform frames, narrow-neck leaks and low-contrast cases;
  - < 1 s at 20 MP; peak memory measured.
- **Tests:**
  - an r05-like synthetic (coloured disc with enclosed white lettering on near-white);
  - letter counters;
  - white artwork touching the exterior → refusal;
  - JPEG noise;
  - hairlines;
  - the bit-identical property.

### T-411: Independent fidelity guard and blocking
- **Scope:**
  - `kana_engine.qa.fidelity_guard` implementing §3.5 (G1–G6 including the small-detail evidence rule and the located `SMALL_DETAIL_LOST` flag, listing of unexplained tiny losses, versioned threshold config);
  - BLOCK semantics in the lab worker: no `output.png`, plus `candidate_*.png`, `loss_overlay.png` and `guard.json`;
  - the override record format.
  - Applied to the existing experimental `p2 --matte` path; P2 **without** `--matte` is unchanged.
- **Acceptance:**
  - 100% of the must-block suite blocked (including a single small letter, a dot or diacritic, a hairline segment);
  - small details below 4 px / 0.2 mm reach G6 BLOCK or a located `SMALL_DETAIL_LOST` review, reported per type;
  - the JPEG-speckle false-alarm rate reported;
  - the must-pass false-block rate reported;
  - an r05-type synthetic loss is blocked;
  - deterministic;
  - never writes `output.png` when blocked;
  - the review page shows BLOCKED distinctly from REVIEW.
- **Tests:**
  - injected-loss suite;
  - clean suite;
  - an import-isolation test (the guard imports no matte or extraction module);
  - worker tests for the blocked-output contract;
  - TIFF/W1 tests untouched and green.

### T-412: Integration and real-artwork evaluation
- **Scope:**
  - a new opt-in lab pipeline (e.g. `p5`, "hybrid"): inspect, then route, then R2/R3 on the source grid, then the guard, then an enlargement option. **P2 is unchanged.**
  - Then run E-syn once and E-real once from a clean committed checkout (`--set holdout`).
  - Write a results document.
- **Acceptance:**
  - H1–H10 evaluated and reported with outcomes O1, O1M and O2–O7, where automatic success is O1 only;
  - time and memory per stage and route;
  - re-runs reported together with the first run;
  - privacy rules held.
- **Tests:** end-to-end on synthetic fixtures; the pipeline is reproducible; existing P0/P2 tests green.

**T-402b (#18)** narrows to "R3 AI matting quality". **#22** (SR performance) waits for the enlargement decision.

## 12. Revision history

- **Rev 1 (2026-10-30, commit 45ba5c4):** first proposal; H-criteria v1; #18 Amendment 1 rev 1 (posted on #18).
- **Rev 2 (2026-10-30):** the founder approved the direction and asked for these refinements:
  - **Guard:** thresholds marked provisional, plus:
    - the coordinate space (source grid);
    - the denominator (|K|);
    - 8-connectivity;
    - rules for small but critical details (G3 printed size, G4 element and skeleton damage, a listed noise floor);
    - calibration on T only.
  - **Evaluation:**
    - outcome categories O1–O7 reported separately;
    - detection vs safe abstention;
    - **H10 useful automation**, so an all-manual system fails.
  - **Fidelity:** bit-identical opaque RGB defined on the source grid before resizing; edge band and enlargement evaluated as separate layers.
  - **Enclosed regions:** only explicit, validated, versioned rules may decide them.
  - **Evaluation authorisation:** recorded, including the rule that reference masks are made by hand from the source and never from an evaluated method's output.
  - **Tasks:** split into T-408 (evaluation workflow) and T-409 to T-412.
  - **#18:** Amendment 1 rev 2.
- **Rev 3 (2026-10-30):** the founder approved the architecture, the ADR-17 direction, the task split and the evaluation plan, with two clarifications:
  - **H10 counts only images approved as is.** A new outcome, O1M ("approved after manual correction"), is a valid manual-assisted workflow but never automatic success. O1 is now as-is only, and there are precedence rules for produced outputs.
  - **Small critical details are judged on evidence:**
    - G6 replaces "tiny losses never block": contrast, context and lossless-source evidence lead to BLOCK, or to a located `SMALL_DETAIL_LOST` review;
    - losses with no evidence are listed;
    - small-detail must-block items (Armenian marks and punctuation, dots, hairlines) and JPEG-speckle must-pass items are added.
  - **Limits, stated explicitly:** the guard cannot detect loss of artwork that is indistinguishable from the background.
  - **#18:** Amendment 1 rev 3.
  - **All thresholds stay provisional** until evaluated.

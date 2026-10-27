# KANA Print AI — Benchmark Plan

**Date:** 2026-10-26 · **Purpose:** produce the evidence that decides whether to build. All thresholds below are **initial proposals** (`ESTIMATE`). The founder may revise them **before** results are seen, never after.

---

## 1. Dataset (20 consented artworks)

| Class | n | What to include | Primary risk |
|---|---|---|---|
| C1 Compressed logos | 4 | JPEG-artifacted, small (< 800 px wide), flat colours | Edge wobble, colour shift, shape change |
| C2 Black-background designs with intentional black | 4 | Black details that must print (outlines, shadows) | Wrongly removed black, lost details on dark garments |
| C3 Typography-heavy (hy/ru/en) | 4 | ≥ 2 Armenian, ≥ 1 Cyrillic, small and stylized text | Letter mutation, unreadable text |
| C4 Illustration/anime/gradient | 4 | Line art, smooth gradients | Banding, line breakage, texture invention |
| C5 Low-res photo/glow/smoke | 4 | Soft alpha edges, glow on transparent background | Halos, underbase peek, fog pixels |

**Manifest (`dataset/manifest.yaml`), per item:**
- id, class, source format, px dimensions, file hash;
- intended print width in mm and garment colours;
- consent scope: `local_only` | `hosted_ok:[provider list]`;
- notes on what must not change (e.g. "text: 'Երևան 2800'").

Customer names and personal data are kept out of filenames and the manifest. Images stay outside git (`dataset/` is in `.gitignore`); only the manifest with hashes is versioned.

Also add **3 synthetic fixtures** (generated, shareable): a vector-rendered text chart (hy/ru/en at 6/8/12/18 pt-equivalent print size), a soft-glow gradient on transparency, and a 1 px line grid. Their ground truth is exact, so pixel metrics mean something on them.

## 2. Pipelines compared (same inputs, same target size)

| ID | Pipeline | Runs | Required? |
|---|---|---|---|
| P0 | Original, resampled to target with Lanczos | local | yes (floor) |
| P1 | KANA operator's manual Photoshop result (record minutes) | manual | yes (reference) |
| P2 | Real-ESRGAN (x4plus or anime_6B by class) + BiRefNet/keep-alpha + prepress | local CPU | yes |
| P3 | HAT or DAT + same matte/prepress | local CPU/GPU | yes |
| P4 | Vectorize (VTracer) → render at target (C1/C4 only) | local | yes for C1/C4 |
| P5 | Hosted fidelity upscale (Recraft Crisp or Topaz) | hosted, opt-in | optional |
| P6 | Generic chatbot workflow (ask a current image chatbot to "upscale and remove background", 1 attempt, record the exact model) | hosted, manual | yes (spec's baseline) |
| P7 | Reconstruction: generative edit (Nano Banana 2.1 or gpt-image-2) with text masked, then fidelity upscale | hosted, opt-in | only for items flagged "severely damaged" |
| P8 | PrintGo-like competitor | — | optional, only if legitimately accessible |

Every run records `adapter@version`, parameters, wall time, peak RSS, billed cost (from the provider response or invoice; otherwise marked `estimated`) and output hash.

## 3. Automatic metrics (computed by the harness)

| Metric | How | Used for |
|---|---|---|
| L1 checks | decode, dimensions = target, alpha present, ICC, no clipping at bounds, file integrity, spot structure (TIFF) | FAIL if violated |
| Fidelity vs source | Downscale the output to source size (area), then LPIPS, DISTS, SSIM (reported only), ΔE2000 median/p95 on opaque co-registered pixels | Detect drift; never a sole pass criterion |
| Semantic drift | DINOv2 cosine (source vs downscaled output) | Flag object/identity change |
| Shape/edge | Canny edge F1 at source scale; alpha IoU (if matte applied); connected-component count delta | Detect broken lines, merged letters, new blobs |
| Text | OCR (Tesseract hye/rus/eng locally; Google Vision opt-in) on source and output; character edit distance; any change → REVIEW | Text mutation flag |
| Alpha health | Fraction of 1–254 alpha pixels ("fog"), isolated specks < 0.5 mm², holes | Print-risk findings |
| Cost/time | wall time, peak RSS, billed USD | Economics |

Synthetic fixtures add exact-truth metrics: PSNR on the text chart, line continuity on the grid, and banding (histogram gap count) on the gradient.

## 4. Human and print evaluation

- **Screen review (all 20 × pipelines):** 2 raters (founder plus one operator), blind to pipeline (randomised labels in the HTML report). Score 1–5 on fidelity, text correctness, edge quality and artefacts, plus a **critical defect** checkbox (changed text, changed logo shape, missing intended detail, visible invented texture).
- **Print round (top 2 automated pipelines + P0 + P1, ~10 items chosen to cover all classes):**
  - Print on KANA's printer with the same film, ink, powder and settings.
  - Transfer to one black and one white garment.
  - Score halo/underbase peek, fine-line retention, readability, colour/gradients and edge cleanliness (1–5), plus the critical defect flag.
  - Photograph each print under the same light with a mm ruler.
  - Wash durability: optional, 1 wash cycle on 3 items. Not a gate.
- Record the **operator minutes** to finish each output to "would ship" (0 if shippable as-is).

## 5. Prepress swatch card (ADR-03)

One A4-sized test sheet generated by the harness, in one TIFF (or PNG if Maintop imports it):

- **Rows:** presets: `threshold@128`, `threshold@200`, `halftone`, `alpha-as-is`.
- **Columns:** choke 0 / 0.08 / 0.17 / 0.25 / 0.35 mm.
- **Content per cell:** 0.3/0.5/1.0 mm lines, small Armenian text (2 mm cap height), a glow blob and a gradient bar.
- Printed on black and on a mid-colour garment.
- **Output:** for each printer profile, the chosen preset and choke per content type (crisp vs soft), written into `profiles/<printer>.yaml`.

## 6. Maintop TIFF compatibility matrix (gate G1)

**Inputs from the founder** (QUESTIONS Q1): a source PNG plus the Photoshop TIFF that prints correctly, made from it with the founder's usual save settings. Ideally also one CMYK and one RGB variant, a `w1` variant, and a W1 patch at 100/75/50/25/0 % ink.

| Step | Action | Pass |
|---|---|---|
| G1.1 | `kana-lab tiff inspect ref.tif` dumps all tags plus decoded 8BIM resources (1006/1045/1053/1077/…), sample layout and W1 statistics | Report produced; polarity determined from the patch file |
| G1.2 | Generate `ours_full.tif` mirroring the reference structure; byte-compare the tag sets and resources | Same tags/resources (values may differ only in expected fields) |
| G1.3 | Open in Photoshop | Channels panel shows a **Spot** channel named exactly `W1`, same colour/solidity as the reference |
| G1.4 | Import in Maintop on the KANA PC | White channel recognised; preview matches the reference |
| G1.5 | Ablations (one change each): no 34377; 1006 only; no 1077; ExtraSamples 2 vs 0; inverted W1; `w1`; LZW; ZIP; none | Learn which elements Maintop really needs (keep the minimal working set + reference parity) |
| G1.6 | Print reference vs ours side by side (small design, black garment) | No visible difference in white coverage/position (2 raters) |
| G1.7 | Same session: import a transparent PNG into Maintop | Record yes/no and white behaviour (decides AUDIT S1-1) |

**G1 PASS** = G1.3, G1.4 and G1.6 pass for at least the founder's normal configuration. Then label the profile "Maintop-tested (printer/profile X)". **FAIL** → TIFF export stays disabled; ADR-04 fallback.

## 7. Go/no-go gates

| Gate | When | PASS condition (initial proposal) | If FAIL |
|---|---|---|---|
| **G0 Harness** | end of week 2 | 20 items × P0/P2/P3/P4 run reproducibly from one command; metrics JSON + HTML; reruns give identical hashes for deterministic pipelines; zero crashes on 20 MP inputs within a 4 GB cap | Fix before any hosted spend |
| **G1 TIFF** | week 2–4 (depends on reference file) | §6 | TIFF disabled; PNG + manual W1 |
| **G2 Quality/value** | week 5 | For ≥ 3 of 5 classes the best automated pipeline: (a) median operator finish time ≤ 50 % of P1's manual time, **and** (b) zero critical defects in the Preserve mode print round, **and** (c) screen-score median ≥ P1 − 0.5. False PASS (harness PASS but rater critical defect) ≤ 1 of 20 | Narrow the supported classes to those passing; if < 2 classes pass → stop the public-product track, keep the internal tool only |
| **G3 Economics/demand** | week 7–8 | Fully loaded cost per accepted image ≤ 30 % of the lowest hypothesised price (≈ 150 AMD at 490 AMD) for supported classes, **and** ≥ 2 of 5 interviewed shops say they would prepay at a stated price | No payment/web build; continue as an internal tool |

## 8. Estimated benchmark costs

| Item | Estimate | Confidence |
|---|---|---|
| Local runs (P0–P4) | ~$0 (electricity); CPU time hours | High |
| Hosted fidelity (P5): 20 × ≤ 2 attempts × ~$0.004–0.08 | $0.2–3.2 | Medium (prices VERIFIED 2026-10-26) |
| Chatbot baseline (P6): manual via the founder's existing chatbot plan | $0 marginal (if plan exists) | Medium |
| Reconstruction (P7): ≤ 8 items × ≤ 3 attempts × $0.05–0.24 | $1.2–5.8 | Medium |
| OCR Google Vision: < 1k calls | $0 (free tier) | Medium |
| Serverless GPU for HAT/SeedVR2 (optional) | $0–20 | Low |
| Re-runs after fixes (×3 buffer) | — | Included below |
| **Total API/GPU** | **$15–60** with buffer | Medium-low |
| Print materials | Founder data (Q6) | — |

Hard limits: per-run budget cap (default $25) and per-call cost logging. The harness aborts when the cap is reached.

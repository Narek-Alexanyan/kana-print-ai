# Deterministic exterior background extraction, route R2 (T-410)

**Status:**
- **EXPERIMENTAL standalone component.** Not production-ready. The T-410 acceptance targets are **not all met** (§7).
- Implemented in `src/kana_engine/extract.py` (issue #30; ADR-17; proposal `docs/research/hybrid_prepress_proposal.md` §3.2–§3.4 and §4).
- **All thresholds are PROVISIONAL** (config `x1-provisional`). They were developed on the tuning set and the round1 diagnostic images only.
- **Not wired into P2 or any production path** (integration is T-412).
- The frozen held-out sets were not used.

**What it does:**
- Removes **only** the background connected to the image border.
- Keeps everything the customer drew.
- **Refuses** any image that doesn't fit that model.

It works on the source grid (original pixels and resolution). There is no model, resizing, super-resolution or reconstruction. It imports nothing from the engine (architecture rule), and the independent guard (T-411) judges its output from outside.

## 1. Method

1. **Background from the 4-px frame.**
   - Every side must be ≥ 98% uniform and the sides must agree.
   - The noise level is measured there; the tolerance is max(6, 2 × noise + 4), capped at 24.
2. **Exterior** = background-coloured pixels connected to the border.
   - 4-connectivity, so a one-pixel diagonal gap cannot leak.
   - Nothing else is removed.
3. **JPEG sources only:**
   - **ringing** (faint pixels within 16 px of the exterior, at most 48 levels from the background and at most 25% of the nearby edge contrast) joins the exterior;
   - **isolated specks** (≤ 6 px, ≤ 48 levels) are returned to it.
   - If this removes an unusual amount (> 8 px per boundary pixel), R2 refuses.
4. **Enclosed background-coloured regions are kept opaque and listed as decisions.** Examples: r05's white lettering, letter counters, intentional white or black.
   - They are **never filled or cut automatically**. Each is marked `status: unresolved`, and the result reports `operator_decisions_required`.
   - Each carries a **proposed classification** from the thin-wall rule, "transparent" when the surrounding artwork is a letter stroke or a hairline frame.
   - **The rule is NOT approved** (founder, 2026-10-30): 100 correct and 1 wrong on the tuning set is not enough evidence for destructive edits. No production path applies it; only the evaluation comparison shows what it would do (enforced by a test).
   - **An output with unresolved, print-relevant enclosed regions is never "approved as is"** (never O1).
   - Grouped operator review is proposed in #33.
5. **Edge band** (≤ 3 px next to the exterior):
   - alpha = projection of (pixel − background) onto (artwork colour − background);
   - RGB = the artwork colour, decontaminated so no background fringe shows on dark garments.
   - **Where the artwork colour comes from:**
     - the nearest solid pixel **of the same shape**;
     - or, for thin strokes, a full-strength colour of the same colour family nearby, borrowed only when the stroke reaches at least 50% of it, so darker details keep their own colour;
     - or the shape's strongest pixel.
   - **Pixels that are not a mix** of the background and that colour (a white outline next to red) first try a strong colour of their own family within 2 px. Otherwise they are kept **exactly as drawn**.
   - Alpha below 0.1 becomes 0.
6. **Every opaque pixel keeps its source RGB bit for bit.**
   - Hidden pixels near the artwork get the nearest artwork colour, so later resampling cannot pull the background colour in.
   - **Enlargement is a separate stage.**

## 2. Refusals (status `REFUSED`, no output)

| Code | When |
|---|---|
| `R2_BG_NOT_UNIFORM` / `R2_BG_SIDES_DISAGREE` | frame not uniform, sides differ, or artwork touches the edge |
| `R2_BG_NOISY` | frame noise above 10 (photos, textured backgrounds) |
| `R2_SOFT_EDGES` | glow, shadow or feather: > 2.5 faint pixels per boundary pixel next to the exterior |
| `R2_LOW_CONTRAST_EDGE` | > 8% of the exterior boundary is artwork within 40 levels of the background (near-black on black, light grey on white) |
| `R2_EDGES_NOT_SEPARABLE` | > 15% of edge pixels are faint and unexplainable (compression halos, low-contrast texture) |
| `R2_JPEG_NOISE_AMBIGUOUS` | too much would be removed as compression noise |
| `R2_TOO_MANY_ENCLOSED_REGIONS` | > 500 enclosed regions (line art, mosaics) |
| `R2_NO_ARTWORK` | nothing but background |

A source with transparency is not R2's job (route R0); the CLI refuses it.

## 3. Results on the tuning set (`tuning_v1`; development only)

Command: `kana-lab evalset compare-extract --set tuning_v1 --birefnet`. M1 is BiRefNet-512 on the source pixels with the KANA rules.

| | R2 deterministic | M1 BiRefNet on source |
|---|---|---|
| Extracted | **12 of 12** flat designs (flat logos, enclosed holes, fine text, JPEG q60/75/90) | always produces something |
| Refused | **12 of 12** meant for manual routing (black-on-black, white-on-white, soft edges, photo backgrounds) | — |
| Artwork elements lost (less than half the opacity left) | **0** | **582**, in 17 of 24 designs |
| Elements softened (50–90% left; JPEG-blurred dots and lines) | 117 (t1-jpeg-3: 103, t1-jpeg-1: 12, fine text: 2) | — |
| Opaque RGB bit-identical to the source | **yes, all 12** | — |
| Independent guard | **NO_LOSS_FOUND on all 12** | BLOCKED 11, not applicable 3, no loss 10 |
| IoU outside decision regions (alpha ≥ 128) | 0.948–1.000 (flat logos ≥ 0.99999; fine text 0.97–0.99; JPEG q90 fine text 0.948) | 0.566–0.999 |
| Time per design (about 1–1.7 MP) | **≤ 0.16 s** | 5.0 s mean |

- **Below the provisional target** (issue #30: IoU ≥ 0.99, thin-part IoU ≥ 0.98):
  - JPEG q90 fine text (0.948), JPEG-softened dots;
  - thin parts next to **undecided holes** (0.81–0.90 on enclosed-holes designs, where the hole's anti-aliased rim counts against R2 while the hole is kept).
  - These are reported, not hidden.
- **Enclosed-region decisions:** 208 in total.
  - The thin-wall suggestion says "transparent" for 101: **100 correct, 1 wrong**. That one wrong answer is why it stays unapproved.
  - The other 107 are "unknown" (74 meant opaque, 33 meant transparent).
- **Speed:** 1.45 s on a 20 MP image.

## 4. Real artwork: round1 diagnostic set (local check, ids only; never acceptance)

Command: `research/t410_round1_compare.py`. Customer images are only read; results go to `runs/t410-round1/` (git-ignored).

| Image | R2 | Guard on R2 | R2 time | Current P2 (Real-ESRGAN + BiRefNet) | Guard on P2 | P2 time |
|---|---|---|---|---|---|---|
| r01 | extracted | no loss | 0.12 s | output | no loss | 67 s |
| r02 | extracted | no loss | 0.06 s | output | **BLOCKED** | 113 s |
| r03 | refused: low-contrast edge | — | 0.09 s | output | **BLOCKED** | 346 s |
| r04 | refused: low-contrast edge | — | 0.09 s | output | **BLOCKED** | 352 s |
| **r05 (GEEK DJ)** | **extracted** | **no loss** | 0.13 s | output | **BLOCKED** | 126 s |
| r06 | refused: background not uniform / noisy | — | 0.003 s | output | not applicable | 353 s |
| r07 | refused: low contrast, too many enclosed regions | — | 0.10 s | output | **BLOCKED** | 129 s |
| r08 | extracted | no loss | 0.10 s | output | no loss | 354 s |
| r09 | refused: low-contrast edge (distressed dark specks) | — | 0.09 s | output | **BLOCKED** | 350 s |
| r10 | refused: low-contrast edge | — | 0.07 s | output | **BLOCKED** | 352 s |
| r11 | extracted | no loss | 0.47 s | output | **BLOCKED** | 321 s |
| r12 | refused: too many enclosed regions (line art) | — | 0.46 s | TIMEOUT | — | > 600 s |
| r13 | refused: background noisy | — | 0.004 s | TIMEOUT | — | > 600 s |
| r14 | refused: too many enclosed regions (mosaic) | — | 0.39 s | output | **BLOCKED** | 256 s |
| r15 | refused: background noisy | — | 0.006 s | TIMEOUT | — | > 600 s |
| r16 | extracted | no loss | 0.12 s | output | no loss | 72 s |
| r17 | extracted | no loss | 0.14 s | output | no loss | 101 s |
| r18 | extracted | no loss | 0.07 s | output | **BLOCKED** | 129 s |
| r19 | refused: background not uniform (photo) | — | 0.008 s | output | not applicable | 11 s |

**Summary:**
- **R2 extracted 8 of 19** and refused 11, each with a stated reason. It produced no visibly damaged output.
- **Every extraction was checked by eye** on black and white previews. All 8 are correct, including r05 (red disc and white lettering intact, where P2 destroyed it) and r08 and r16 (eye white and ape face whites kept, where P2 lost them).
- **The r11/r18 caption has a white outline around black letters in the source.** R2 keeps it, as designed.
- **The visible open issue is the undecided enclosed regions:**
  - letter counters show as black dots on BMW's white preview and white specks in BAPE's black-preview caption;
  - many small background-coloured specks inside brush strokes and splatter are listed as decisions (r01: 172, r05: 169).
  - Keeping them is the safe default and looks right for r05, but **so many questions per image is not reviewable by hand**. How decisions are grouped and answered belongs to T-409/T-412.

**Diagnostic, not proof.** 19 images seen during development cannot show that R2 is safe in general. Acceptance is on the frozen held-out sets (T-412).

## 5. Limits

- **Background-coloured artwork touching the exterior** (a white shape on white reaching the outside) is indistinguishable from background and is removed. The guard cannot see it either (#29). Routing and review must cover it.
- **Faint artwork right next to strong edges, in JPEG sources:** artwork fainter than 25% of the edge contrast and within 16 px of the exterior can be taken for ringing.
- **Undecided enclosed regions** are kept opaque until decided:
  - holes, counters and frame interiors print as background colour if not decided;
  - the thin-wall suggestion is not approved.
- **Thin JPEG detail:** strokes and dots softened by compression keep their softened opacity (no reconstruction).
- **Refusals cost automation:**
  - distressed type (r09);
  - gold gradients with shadows (r03/r04);
  - near-black backgrounds with JPEG noise (r13/r15);
  - line art and mosaics with hundreds of enclosed regions (r12/r14).

  These go to AI matting or manual (T-409).
- **Provisional thresholds:** tuned on synthetic data and the diagnostic images; evaluated once on held-out sets in T-412.

## 6. Commands

```bash
kana-lab extract --source logo.png --out logo_r2.png          # exit 1 and no PNG when refused; logo_r2.json always
kana-lab evalset compare-extract --set tuning_v1 [--birefnet] [--sheets runs/t410-tuning/sheets] [--records cmp.json]
.venv/bin/python research/t410_round1_compare.py --images dataset/real_review --run runs/real-review/round1
```

## 7. Acceptance status (not fully accepted)

The T-410 targets (issue #30) **stay as written**. These cases do **not** meet them, and they are not presented as passed:

| Gap | Measured | Target | Follow-up |
|---|---|---|---|
| JPEG q90 fine text | IoU **0.948** | IoU ≥ 0.99, thin-part IoU ≥ 0.98 | #32 |
| Thin elements next to undecided holes | thin-part IoU **0.81–0.90** | ≥ 0.98 | #32 |
| Unresolved enclosed regions | kept opaque and listed; many on real images (r01: 172, r05: 169); no automatic decision | an approved decision path | #32, #33 |
| Artwork touching a same-coloured exterior | removed as background; invisible to R2 and the guard | routed to manual before R2 | #32, #29 |
| Refusals on the diagnostic set | **11 of 19** refused | coverage reported on E-real; refused images routed to R3/R4 | #32 |

**What was met:**
- 0 elements lost on the tuning set;
- opaque RGB bit-identical;
- the guard finds no loss on any extraction;
- flat categories extracted and manual-routing categories refused;
- speed;
- P2 unchanged.

**Merged as EXPERIMENTAL** (founder, 2026-10-30): standalone, not wired into P2, no automatic destructive enclosed-region decisions, frozen held-out sets untouched. Issue #30 stays open until the founder approves its acceptance status.

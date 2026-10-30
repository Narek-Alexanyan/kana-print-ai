# Independent fidelity guard (T-411)

**Status:**
- Implemented in `src/kana_engine/guard.py` (issue #27; ADR-17; proposal `docs/research/hybrid_prepress_proposal.md` §3.5, rev 3).
- **All thresholds are PROVISIONAL** (config `g1-provisional`), calibrated on the tuning set only.
- **Not wired into P2 or any production path** (founder instruction). The held-out sets were not used; formal evaluation is T-412.

**Purpose:**
- **A destructive background-removal result is BLOCKED.** It is not released as `output.png` and never merely marked REVIEW.
- **A correct result passes without noise,** so automatic processing stays useful.

## 0. What a guard result means (read this first)

- **`NO_LOSS_FOUND` (a "pass") means only this:** the guard found no artwork removal that **it can detect**. It does **not** mean the artwork is correct, complete or print-ready.
- **`NOT_APPLICABLE` or any inconclusive result is never proof of safety.** It means the guard could not check.
- **What the guard checks:** artwork **removal** only (§5). It does not check for:
  - holes that were wrongly filled;
  - background left behind;
  - colour changes;
  - print quality.
- **Manual approval** before DTF production stays mandatory for every background-removal result.
- **Remaining risks** are recorded as acceptance criteria for T-412 in **issue #29**.

## 1. Independence

- The guard imports **nothing** from the engine: no matte, extraction, adapter, lab or model code. Only numpy, OpenCV and pyvips.
- **Enforced by:**
  - `tests/test_architecture.py`: area `guard` may not import adapters, matte, prepress, qa, tiff, lab or cli;
  - `tests/test_guard.py`: no `kana_engine` import at all, and no onnxruntime or torch.
- **Same judgement for every method:** BiRefNet, the future deterministic extraction (T-410) and a manual mask are all judged the same way.

## 2. Inputs and outputs

**Inputs** (`check(rgb, alpha, print_width_mm, lossless=…)`):
- the opaque source RGB on the **source grid** (decoded, sRGB, original resolution);
- the candidate alpha at any resolution. If it is not on the source grid, it is resampled (area when shrinking, bilinear when enlarging), and this is noted. A P2 print-size candidate is judged the same way;
- the print width in mm, so sizes are reported in mm at print size;
- whether the source is lossless (PNG) or lossy (JPEG). This matters for compression ringing and for the small-detail evidence.

**Background model:** computed by the guard itself from the 4-px frame.
- **Applies only when** each of the four sides is ≥ 95% within 12 levels of the median, and the sides agree.
- **Otherwise the result is `NOT_APPLICABLE`.** The guard did not run, and the result can be no better than REVIEW.

**Output** (`GuardResult`, written as `guard.json` by `release`):

| Status | Meaning | Reason codes |
|---|---|---|
| `BLOCKED` | provable artwork loss; **not released** | `ARTWORK_LOSS_GUARD` |
| `REVIEW_SMALL_DETAIL` | small details lost, flagged **at their location** | `SMALL_DETAIL_LOST` |
| `NO_LOSS_FOUND` | the guard found no provable loss; **manual approval is still required** | — |
| `NOT_APPLICABLE` | no uniform background; the guard did not run | `GUARD_NOT_APPLICABLE` |

Every result also carries:
- `GUARD_BLIND_SPOT` and the blind-spot note (§5);
- every finding: id, rule, whether it blocks, bbox in px and mm, area, element, and the evidence for G6;
- small losses without enough evidence (listed, not ignored);
- transparent regions enclosed by artwork (holes, or lost background-coloured artwork: decide on review);
- metrics;
- the config version and SHA-256.

**Invalid input** (wrong shape or dtype, print width ≤ 0, a source that already has transparency) raises an error. It never passes.

## 3. Evidence and rules

**Colour evidence.** On a uniform background B, a source pixel p is a composite p = a·F + (1−a)·B, so its true alpha is at least

  `a_min = max over channels |p_c − B_c| / max(B_c, 255 − B_c)`.

- **The deficit** is `a_min − candidate alpha`. It only counts on clearly-artwork pixels: colour distance > max(3 × frame noise, 24).
- **Lost:** deficit ≥ max(0.25, ½·a_min).
- **Weakened:** deficit ≥ 0.25 but not lost (opaque artwork made partly transparent).
- **Fully removed:** candidate alpha < 0.1 although the colour is clearly not background.
- **Noise does not trigger:** low-contrast noise, JPEG ringing and faint glow tails give a small `a_min`. Correct alphas, including soft glows and shadows, have no deficit.

**Rim exclusion.** A 1-px erosion of the **outer** edge of thick shapes, next to real background, is not a loss. It is excluded and reported (`rim_excluded_px`).
- **Interior holes are never rim.**
- **On JPEG sources,** "real background" means colour proving less than 0.25 alpha, because ringing makes the background next to edges look like artwork.

| Rule | Blocks when (PROVISIONAL) | Catches |
|---|---|---|
| G1 | lost share of all clearly-artwork pixels > 0.1% | widespread loss (r05) |
| G2 | a lost region ≥ 200 source px; **or** a fully removed low-contrast region still ≥ 200 px after a 1-px erosion | large missing parts; dark-grey artwork removed from black |
| G3 | a lost region whose larger side is ≥ 0.5 mm **at print size** | a missing letter or logo detail, **however few pixels it has** |
| G4 | an element above the noise floor loses ≥ 20% of its pixels, or ≥ 10% of its skeleton | broken thin lines; a letter missing from a joined word |
| G5 | weakened share > 0.5%, or an element ≥ 20% weakened | artwork made semi-transparent |
| G6 | a small lost detail (or a fully removed small element) judged on **evidence** | dots, Armenian marks (՛ ՜ ՞ ։ ՝), punctuation, hairline fragments |

**G6 evidence.** Small details are **not dismissed because they are small**. The guard looks for:
- **contrast:** colour proves alpha ≥ 0.6;
- **context:** kept artwork within max(3 px, 0.6 mm);
- **repetition:** ≥ 3 similar kept elements, such as a dotted pattern;
- **a lossless source.**

Decisions:
- contrast **and** (context **or** repetition) → **BLOCK**;
- ≥ 2 kinds of evidence (with contrast or a lossless source), or a kept pattern of ≥ 6 similar elements → **located `SMALL_DETAIL_LOST` review**;
- otherwise the loss is **listed**;
- a detail whose colour proves less than 0.25 alpha cannot be told from compression noise, so it is listed only.

## 4. The blocking contract (`release`, `override`)

- **Always:** `guard.json` is written: result, method, source and candidate SHA-256, and `released_as_output`.
- **BLOCKED:**
  - **no `output.png`;**
  - `candidate_<method>.png` (the candidate, unchanged) and `loss_overlay.png` are kept for local review. In the overlay, lost pixels are magenta, weakened orange, blocking findings red boxes, located flags cyan and listed losses yellow.
- **Not blocked:**
  - `output.png` = the candidate unchanged (RGBA), or the source RGB plus the candidate alpha (mask);
  - `REVIEW_SMALL_DETAIL` also writes the overlay.
- **No folder reuse:** `release` refuses a folder that already holds an `output.png`.
- **Releasing a blocked result:** only by `override(…, who, why, accepted)`, which must accept **every** blocking finding id. It writes `override.json` (who, why, accepted ids, guard.json and candidate hashes, `RELEASED_BY_OVERRIDE`), and only then `output.png`. `guard.json` is not changed.
- **Approval is still needed:** any released result still needs manual approval before DTF production (ADR-17).

## 5. Limits (stated in every result)

- **Blind spot:** artwork whose colour is the background colour or close to it has `a_min ≈ 0`, so **its loss is invisible**. Examples:
  - white on white (including white touching the exterior);
  - near-black on black;
  - faint glow tails.

  Routing (T-409: low contrast or narrow-neck → manual) and human review must cover it. Transparent regions enclosed by artwork are listed so a reviewer can check them.
- **Semi-transparency needs strong contrast:** colour proves opacity only up to `a_min`. Artwork whose colour is close to the background (dark grey on black, a dark gradient on blue) can be made 50% transparent **without proof**. These are the only `block` cases missed on the tuning set (4 of 54).
- **Blind-spot result on the tuning set:** **13 of 13** cases where artwork matching the background was removed were **not detected**. This is expected and documented, never counted as caught.
- **Filled holes and background left behind are not detected.** The guard detects artwork **removal** only.
  - An intended transparent hole that a method fills: **4 of 4** `fill_hole` cases were not blocked, which is correct for this guard but means it does not catch them.
  - Exterior background left opaque: also not caught.
  - Both need a separate check (enclosed-region rules H5; issue #29).
- **Rim width:** a removal up to about 2.5 px deep along the **outer** edge of thick shapes is treated as edge erosion. Narrower real losses there are not reported.
- **Photographic and textured backgrounds:** the guard is `NOT_APPLICABLE` (photos, textures, gradients, frames that are not uniform). Such results are REVIEW at best and are never counted as checked.
- **Soft transparency** (glows, shadows, feathered edges):
  - correct soft alphas pass;
  - cutting faint tails (proven alpha < 0.25) is **not detected**;
  - making soft artwork more transparent is often unprovable (see semi-transparency above).
- **Thresholds are provisional:** they are tuned on synthetic data only and must be evaluated (T-412) before any production use.

## 6. Calibration on the tuning set (`tuning_v1`; held-out never used)

Command: `kana-lab evalset calibrate-guard --set tuning_v1` (it refuses held-out sets). Config `g1-provisional` (SHA-256 `278c31d4…06ee`).

| Expected | Result (applicable cases) | Not applicable (textured background) |
|---|---|---|
| pass (exact, exact on JPEG q60/75/90, 1-px erosion of thick shapes) | **38 / 38 correct**: 0 false blocks, 0 false alarms | 6 |
| block | **50 / 54 blocked**; **4 missed**: `semi_transparent` on t1-black_on_black-1/2/3 (dark grey on black) and t1-soft_edges-1 (dark gradient on blue). Colour cannot prove the opacity there (§5) | 9 |
| block or located review (small details incl. tiny ones) | **16 / 16** blocked or flagged at the element | 3 |
| not guard scope (intended hole filled) | 4 / 4 not blocked: **hole filling is not detected by this guard** (§5) | — |
| guard blind spot (background-coloured artwork removed) | **13 / 13 not detected**, as documented (§5) | — |

**Speed** on the tuning items (~1–1.7 MP): 0.07 s mean and 0.13 s max per check. On a 20 MP synthetic image: 1.4–1.6 s.

**Changes made during tuning:**
- the rim widened to 2.5 px, outer edge only;
- JPEG-aware "near background" for the rim;
- "kept" = not reduced below the colour-proven alpha;
- details proving < 0.25 alpha are listed only;
- the fully-removed low-contrast path (G2 solid area, G6 evidence).

Every change was driven by tuning cases and is recorded here.

## 7. Real-artwork check (local diagnostic, numbers only)

On the round1 diagnostic item **r05** (GEEK DJ, 1254 px source, 280 mm). Inputs only read; outputs in a private scratch folder:

| Candidate | Status | Detail |
|---|---|---|
| Current P2 output (Real-ESRGAN + BiRefNet, 3307 px, resampled to the source grid) | **BLOCKED** (G1, G2, G4, G5) | 35% of clearly-artwork pixels lost (345,953 px), 10 lost regions; **no output.png written** |
| Deterministic prototype (local, ADR-17 evidence) | **NO_LOSS_FOUND** | 0 lost, 107 rim pixels excluded; output released |

This is development evidence on the diagnostic set, not acceptance.

## 8. Commands

```bash
kana-lab guard check --source SRC.png --candidate CANDIDATE.png --print-width-mm 280 --out DIR --method birefnet
#   exit 1 and no DIR/output.png when BLOCKED; guard.json + loss_overlay.png + candidate_birefnet.png kept
kana-lab guard override --out DIR --method birefnet --who "…" --why "…" --accept F1,F2,…
kana-lab evalset calibrate-guard --set tuning_v1 [--records cal.json]
```

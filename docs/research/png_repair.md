# J1: repair of badly cut transparent PNGs (T-413)

**Status: EXPERIMENTAL.** Issue #39 (task). The founder approved J1 as the first feature on 2026-11-01 (D3, issue #37). The configuration is `r1-provisional`. **Held-out evaluation has not been run.**

## 1. Problem

Customers now make print images with chat assistants or quick cut-out tools. In the founder's real case, a ChatGPT-made "transparent" PNG had:
- badly cut edges;
- leftover background fragments;
- semi-transparent edges and areas.

A shop designer fixed it by hand. Semi-transparent pixels print badly in DTF: the white underbase is weak under them, which leaves halos and blotches.

J1 is the deterministic repair of such files. It needs no AI and no API.

## 2. Synthetic sets (`kana_engine.lab.evalset.pngsets`)

Clean ground truth comes from T-408 designs with exact layers (premultiplied artwork and background image; `designs.Design.premult`, `bg_image`).

**Defects added, each with its own mask** (`defects.png` bits):

| Defect | Model |
|---|---|
| `halo` | Background left around the cut, fading outward over 3–7 px, uneven, background colour |
| `fragments` | 6–14 detached background blobs, 2–30 px radius, alpha 0.4–1, half of them blurred, every third one 3–8 px from the artwork |
| `fringe` | Edge pixels (≤ 1.5 px from the outside) tinted 35–65% toward the background colour, alpha unchanged |
| `partial` | All artwork alpha × one level 0.55–0.9 (±3% smooth wobble) |
| `checker` | Fully opaque; the artwork composited over a drawn grey/white checkerboard (cell 8–16 px) |

**Sets**
- **`png_tuning_v1`** (16 items) and **`png_holdout_v1`** (16 items) use the same plan with different seeds and words.
- The plan includes clean controls (a flat logo, a glow/shadow design), soft content combined with fragments, a textured-background photo, black-on-black and white-on-white.
- **Both locks were committed before the repair ran on any set** (commit 191093a). The held-out set is refused for tuning, and every evaluation open of it is logged.
- Files are in `dataset/eval/<set>/` (git-ignored).
- Commands:

```
kana-lab pngset generate --set png_tuning_v1   # regenerate locally (verified against the lock)
kana-lab pngset eval --set png_tuning_v1 --json result.json
kana-lab repair --in bad.png --out folder/      # output.png + repair.json (changes and decisions)
```

## 3. Algorithm (`kana_engine.repair`)

1. **Fake transparency.** The image is fully opaque and a two-colour checkerboard covers the frame:
   - the cell size and phase are taken from the transitions along the top and left edges;
   - a pixel becomes transparent when it matches the pattern and both tile colours are matched nearby;
   - edges are un-mixed against the local tile colour.
2. **Old background colour B.** B is taken from the outermost pixels of real artwork components. All of the following must hold:
   - the pixels are below the component's own solid level;
   - one colour dominates them;
   - the B-coloured band is **1.5–10 px wide** (a tinted 1-px edge is narrower; a glow is wider);
   - B-coloured pixels near the edge are mostly below the solid level (an intended outline in colour B is solid).

   Without this evidence, nothing is un-mixed or removed.
3. **Fragments.**
   - **Removed:** detached pieces in colour B without solid artwork, when they are faint (relative to their own level) or tiny.
   - **Kept and listed as a decision:** solid pieces in colour B, because they may be intended.
   - **Without a halo:** at least 3 faint detached pieces of one colour, rare in the artwork, are treated as fragments.
4. **Halo and fringe.** Pixels near the transparent area are un-mixed between F and B:
   - F is the purest artwork colour within 3 px (the colour furthest from B), or the nearest one within 12 px.
   - **Below opaque:** B's share leaves the alpha, and the colour becomes F.
   - **Opaque pixels on the outer 2 px:** only recoloured.
   - **Opaque pixels deeper inside:** never changed, so B-coloured artwork inside a shape (white letters on a red disc) is safe.
   - The step runs twice, so the edge that was under the halo is treated too.
5. **Semi-transparent artwork.**
   - **Hard-edged components** are scaled back to full opacity, keeping the anti-aliasing.
   - **Soft content** (a long ramp: glow, shadow, feathering) is kept and listed as a decision.
   - **Whole image semi-transparent** (nothing reaches opaque): one shared level also applies to thin strokes. Clean fine text is never thickened.
6. **Report.** Every change is a located region with its kind:
   - `checkerboard_removed`;
   - `fragment_removed`;
   - `halo_fringe_unmixed`;
   - `alpha_hardened`.

   Decisions list what was kept on purpose, so the user approves the result (principle P2/P3 of the product proposal).

## 4. Targets (pre-registered, commit 191093a)

`compare_repair.TARGETS` A1–A8 were written down before the first run. They are provisional until the founder approves them and are not changed after held-out results:

| Target | Requirement |
|---|---|
| A1 | No protected detail lost: letter dots, Armenian marks, punctuation, tiny or fine elements |
| A2 | No element lost (background-like elements reported separately) |
| A3 | Halo and fragments ≥ 95% fixed; fringe colour p95 ≤ 16 levels (uniform old background) |
| A4 | Partial alpha ≥ 95% fixed (hard-edged designs) |
| A5 | Checkerboard ≥ 98% fixed and IoU ≥ 0.99 |
| A6 | Clean controls untouched; glow and shadow not hardened |
| A7 | ≤ 0.2% of artwork newly wrong outside the defect masks |
| A8 | ≤ 2 s per item |

## 5. Tuning results (`png_tuning_v1`, config `r1-provisional`)

**Passing: A1, A2, A4, A6, A7 and A8.** Specifically:
- no element and no detail was lost;
- clean controls (flat and glow) are untouched;
- there was no collateral damage;
- every item took 0.3–1.8 s.

**Failing on tuning: A3 and A5.** The causes are understood:

| Item | Before → after (share of defect pixels correct) | Why it misses |
|---|---|---|
| 06 fine text, halo + fragments + fringe | halo 0.17→0.88, fragments 0.15→1.00 | Halo between closely spaced thin strokes is partly kept. **Fringe colour cannot be recovered when a whole thin stroke is tinted:** the image holds no untinted colour for it, so the text stays pinkish instead of red. Searching for the colour further away was tried and reverted, because it would "correct" intended light tints. |
| 05 all four defects | halo 0.99, fragments 0.98, partial 0.99 | Fringe colour on a small, entirely tinted caption: same limit as 06 |
| 10 partial + fringe | fringe alpha 1.00, partial 1.00 | No halo, so B cannot be estimated and fringe colour is not fixed (by design: no evidence, no change) |
| 12 glow + fragments | fragments 0.18→0.69 | A solid blue piece is **kept as a decision** (it may be intended), and pieces touching the glow are part of it |
| 15 black-on-black | halo 0.37→0.77, fragments 1.00 | The artwork is near-black on an old black background, so F and B are too close to un-mix (the same blind spot as the guard) |
| 08 fine text, checkerboard | checker 0.00→1.00 (alpha) | IoU 0.93: 1-px lines are anti-aliased, so their 0.5 threshold flips; alpha is correct on 99.6% of pixels |

**Also measured**
- **Photo with a textured old background (13):** B cannot be estimated, so the halo is not changed. This is a known limit, outside A3.
- **Fully fixed:** 01, 02, 03, 04, 09, 10 (partial), 11, 14 and 16.

## 6. Limits

- **Fringe colour on strokes thinner than about 3 px** is not recovered when the whole stroke is tinted.
- **Halo needs a uniform old background.** On textured or photo backgrounds, nothing is changed.
- **Old background ≈ artwork colour** (black on black, white on white): no un-mixing.
- **Solid left-over pieces in colour B** are listed for the user, not removed.
- **The synthetic defects are models.** Real chat-assistant PNGs must calibrate them; consented real cases are the next step.

## 7. Next steps (founder decisions)

1. **Approve targets A1–A8**, or change them before the held-out run.
2. **One held-out run** on `png_holdout_v1` with the frozen `r1-provisional` config. It is used once, and the result is reported as is.
3. **Real cases.** The founder's ChatGPT PNG and other consented real files, local only.

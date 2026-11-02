# J3a: deterministic restoration of damaged flat artwork (T-414)

**Status: EXPERIMENTAL.** Issue #41 (task). The founder asked on 2026-11-01 for restoration with our own resources: no paid APIs, and paid or AI options only if this is not good enough. Configuration: `f1-provisional`. **Held-out evaluation has not been run.**

## 1. Problem

The first real case was the founder's ChatGPT PNG. J1 (#39) removed its drawn checkerboard. The artwork itself is damaged:
- grey dirt inside the white strokes (DTF prints it as grey);
- wavy edges;
- torn white debris in the dark gaps;
- smeared gaps;
- 1024×1536 pixels, too small for most print sizes.

A shop designer fixes this by flattening the colours, redrawing the edges, cleaning the debris and enlarging the file to print size.

## 2. Synthetic sets (`kana_engine.lab.evalset.restoresets`)

**Ground truth.** A clean flat design at print resolution: T-408 flat recipes plus line art with narrow gaps (`strokes`, `white_strokes`).

**Input.** The design is reduced 2× or 3×, then damaged. Each damage has its own mask:

| Damage | What it does |
|---|---|
| `blur` | σ 0.6–1.2 px |
| `wobble` | wavy edges, 0.5–1.2 px |
| `dirt` | grey blotches up to about 30 levels |
| `debris` | torn pieces in gaps and beside strokes |
| `smear` | semi-transparent fill in narrow gaps |

**Gaps mask.** Background narrower than 4 input px between strokes; these gaps must stay open.

**Sets and locks**
- `restore_tuning_v1` and `restore_holdout_v1`, 14 items each.
- **The locks and targets R1–R8 were committed in 48d5a82, before `kana_engine.restore` existed.**
- The held-out set is refused for tuning, and every evaluation open is logged.

```
kana-lab restoreset eval --set restore_tuning_v1
kana-lab restore --in repaired.png --out folder/ --scale 3     # output.png + restore.json
```

## 3. Algorithm (`kana_engine.restore`)

1. **Palette.** k-means in CIE Lab. Each cluster's clean colour is its *most frequent* colour, not its mean. Clusters within ΔE 14 merge.
   - **Flatness:** at least 85% of solid pixels must lie near a palette colour **and** near their cluster's mode (ΔE ≤ 6).
   - Measured: flat art 0.98–1.0, a gradient 0.58, a photo 0.05. Non-flat input is NOT_APPLICABLE.
2. **Smear.** Semi-transparent, low-gradient patches of at least 30 source px inside narrow gaps between solid strokes are cleared. Strokes of small text are plateaus too, hence the patch size.
3. **Edges.**
   - Each palette colour's coverage is enlarged (cubic) and smoothed. σ = 0.3–0.7 source px, capped by the narrowest stroke or gap.
   - Each pixel takes the strongest colour.
   - Alpha is a signed distance to the 0.5 level, which gives a ~1 px anti-aliased edge.
4. **Rescue.** A feature that a plain cubic enlargement shows (≥ 0.15) but that the restoration covers less than 60% of is taken from the plain enlargement. Thin hairlines and small letters are therefore never lost to smoothing.
5. **Debris.** Small pieces (< 0.4% of the artwork) within 5 source px of large artwork are removed. **Text-like pieces are protected:**
   - a component of similar height on the same line close by (letters);
   - anything within a letter height of such a letter (dots, Armenian marks, punctuation).

   Isolated decorations far from other artwork are kept.
6. **Pinholes.** Enclosed holes of at most about 1 source px are filled. Larger holes are never filled (letter counters).
7. **Report.** Every change is listed for the before/after review (proposal P2):
   - `gap_smear_cleared`;
   - `debris_removed`, with boxes;
   - `pinholes_filled`;
   - `colours_flattened`;
   - `edges_rebuilt`.

## 4. Targets (pre-registered, 48d5a82)

| Target | Requirement |
|---|---|
| R1 | No protected detail lost |
| R2 | No element lost |
| R3 | ≥ 90% of debris removed |
| R4 | ≤ 5% of gaps closed, and ≥ 80% of smear cleared |
| R5 | Colour p95 ≤ 12 levels |
| R6 | IoU ≥ 0.95 (fine text reported, not judged) |
| R7 | Clean controls: IoU ≥ 0.98 and colour p95 ≤ 8 |
| R8 | ≤ 5 s per item |

**Added after the first tuning run, as a report, not a target:** `lost_beyond_baseline`, the elements the restoration loses that a plain cubic enlargement of the same input keeps.
- **Why it was added:** the reduced and damaged inputs already destroy much of the fine detail. A plain enlargement fails R1, R2, R4 and R6 on the same items, so the absolute targets cannot separate "the input lost it" from "the restoration lost it".
- **The absolute targets are unchanged.**

## 5. Tuning results (`restore_tuning_v1`, `f1-provisional`)

Each cell shows plain cubic enlargement → restoration. Debris, smear and gap columns are the share of those pixels left transparent.

| Item | IoU | Colour p95 | Debris clear | Smear clear | Gaps open | Lost beyond plain |
|---|---|---|---|---|---|---|
| 01 flat logo ×2, clean | 1.00 → 1.00 | 0 → 0 | — | — | 0.92 → 0.92 | 0 |
| 02 flat logo ×3, blur + wobble + dirt | 1.00 → 1.00 | 12 → **0** | — | — | 1.00 → 1.00 | 0 |
| 03 flat logo ×2, blur + debris | 1.00 → 1.00 | 3 → 0 | 0.53 → **0.82** | — | 1.00 → 1.00 | 0 |
| 04 fine text ×2, blur + wobble | 0.01 → 0.01 (NOT_APPLICABLE: no solid pixels left) | — | — | — | 1.00 → 1.00 | 0 |
| 05 fine text ×2, dirt + debris | 0.57 → 0.57 | — | 0.28 → 0.27 | — | 0.92 → 0.92 | **15** |
| 06 enclosed holes ×3, four damages | 0.97 → 0.97 | 7 → 0 | 0.48 → 0.65 | — | 0.59 → 0.55 | 0 |
| 07 enclosed holes ×2, smear | 1.00 → 1.00 | 0 → 0 | — | — | 0.86 → 0.75 | 0 |
| 08 strokes ×3, clean | 0.97 → 0.98 | 21 → **0** | — | — | 0.99 → 0.99 | 0 |
| 09 strokes ×3, blur + wobble + dirt | 0.80 → 0.80 | 7 → 0 | — | — | 0.91 → 0.91 | 0 |
| 10 strokes ×3, debris + smear | 0.87 → 0.89 | 13 → 0 | 0.27 → 0.43 | 0.85 → 0.88 | 0.88 → 0.89 | 0 |
| 11 strokes ×2, all five | 0.81 → 0.83 | 6 → 0 | 0.83 → 0.85 | 0.28 → **0.93** | 0.52 → **0.86** | 0 |
| 12 white strokes ×3, all five (like the real case) | 0.82 → 0.82 | 10 → 0 | 0.71 → 0.78 | 0.80 → 0.85 | 0.84 → 0.87 | 0 |
| 13 white on white ×2, blur + dirt | 1.00 → 1.00 | 11 → 0 | — | — | 0.98 → 0.97 | 0 |
| 14 black on black ×2, blur + wobble + debris | 0.99 → 0.99 | 18 → 14 | 0.85 → 0.85 | — | 0.44 → 0.39 | 0 |

**Targets on tuning**
- **Pass:** R7 (clean controls) and R8 (0.1–0.4 s per item).
- **Fail:**
  - R1, R2, R4 and R6 fail mostly where the plain enlargement fails too;
  - R3: debris is cleared 0.27–0.85, not 0.9;
  - R5: black on black, 14 levels.

**What the restoration clearly adds**
- **Colour:** grey dirt goes to 0 levels of error in 12 of 13 items with solid colour.
- **Smear:** cleared, for example 0.28 → 0.93.
- **Narrow gaps re-opened:** 0.52 → 0.86 in item 11.
- **Debris:** partly removed.
- **Losses:** no element is lost beyond what plain enlargement already loses, **except item 05.** That is the finest text at 2×: 15 punctuation marks, Armenian marks and dot-pattern dots smaller than a source pixel.

## 6. Real case (local only)

Input: the founder's ChatGPT PNG after J1 (`runs/j1-real/output.png`), restored at 3× to 3072×4608.
- **Palette:** one colour, white.
- **Changes:** 33 debris pieces removed, smear cleared in gaps, 1 pinhole filled, colour flattened, edges rebuilt.
- **Time:** about 2.7 s.

**Visual review**
- The dirt is gone.
- Edges are smooth.
- The torn debris in the gaps that the founder pointed out is removed.
- The ornament is intact on black and on red.

Files: `runs/j1-real/final_compare.png` (git-ignored).

**What remains:** where the generator smeared several strokes into one, the restoration cannot know the intended drawing. A few small notches and merges remain there.

## 7. Limits

- **Detail below one source pixel:** fine punctuation, marks and dot patterns in ×2-reduced fine text cannot be recovered. They are kept no worse than a plain enlargement in all but one tuning item.
- **Debris touching a stroke** merges with it and is not removed.
- **Colour boundaries inside the artwork** are hard (no anti-aliasing between two palette colours).
- **Gradients and photos** are refused, by design.
- **Black on black:** the near-black details and the background are too close to separate.

## 8. Next steps

1. **Founder:** review the real result, and approve or revise targets R1–R8 (and the added baseline view) before the held-out run.
2. **One held-out run** on `restore_holdout_v1` with frozen `f1-provisional`, with approval.
3. **If the result is not good enough** for generator-smeared areas: vectorisation or AI redraw (Mode B), as the founder decides. These are paid options.

## 9. `f2-provisional` (2026-11-02, T-415)

The demo's first real logo with intended paint splatter was r05 (GEEK DJ, local only). `f1` removed 101 of its splatter dots as "debris".
- **Change:** a piece is now removed only when at least half of it lies **in a gap between strokes**: inside the morphological closing of the large artwork, outside the artwork itself. Small pieces outside the outline (splatter, sparkles, dots around a brush stroke) are design and are kept.
- **Effect:**
  - r05: 101 → 12 pieces removed;
  - the founder's ChatGPT ornament: 34 → 25, so the debris in its gaps is still cleaned;
  - tuning set: nothing is lost beyond a plain enlargement in any item (`f1` had 15 marks in item 05);
  - R7 and R8 still pass. Debris lying beside a stroke but outside the outline is no longer removed.
- **Held-out set:** still not run.

## 10. `f3-provisional` (2026-11-02): founder's multi-colour logo on black

The founder uploaded a JPEG logo, AZAT MARD (white, green, gold, brown, purple on black), and found the result poor.

**What `f2` did wrong**
- Gold berries and a purple flower (each under 3% of the artwork) were **recoloured brown**: small clusters were dropped from the palette.
- White strokes over transparency got a **brown edge**: edge pixels mixing white with the old black were matched to the nearest palette colour by their own colour.

**Changes in `f3`**
- k-means k = 12.
- A smaller cluster stays a palette colour when it is at least 0.2% of the artwork, at least ΔE 14 from every chosen colour, and **not a blend** of two chosen colours (an anti-aliased boundary is not a colour of its own).
- Pixels below solid alpha take the **colour label of the nearest solid pixel**.
- Enclosed gaps that a plain enlargement keeps open are reopened when smoothing closed them.

**Effect**
- The real logo keeps its colours and shows no edge rings.
- A regression test covers both defects.
- On the tuning set: R7 and R8 pass, and nothing is lost beyond a plain enlargement. Item 14 (black on black) is unchanged at 14 levels.

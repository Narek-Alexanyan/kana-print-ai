# Hybrid prepress evaluation protocol (T-408)

**Status:**
- Evaluation infrastructure, issue #25. Authorised by the founder on 2026-10-30.
- **Implements** the evaluation design in `docs/research/hybrid_prepress_proposal.md` §6 and §7 (rev 3) and ADR-17.
- **Does not implement** routing, deterministic extraction, the guard or integration (T-409 to T-412).
- **No production processing code changed.**

**Code:** `src/kana_engine/lab/evalset/` (lab only). **CLI:** `kana-lab evalset …`. **Tests:** `tests/test_evalset.py`.

**Priority:** measurable artwork fidelity and practical automatic processing success.
- Blocking and manual referral are safe abstentions, never success.
- **O1 is the only automatic success.**

## 1. Sets and their roles

| Set | Role | Content | Where | Allowed use |
|---|---|---|---|---|
| `tuning_v1` | tuning / development | 24 synthetic designs, 143 labelled candidate cases | generated to `dataset/eval/tuning_v1/` (git-ignored); hashes in `src/kana_engine/lab/evalset/locks/tuning_v1.json` | inspect freely, tune every threshold |
| round1 | diagnostic (real) | 19 customer images | `dataset/real_review/`, run `runs/real-review/round1` (unchanged) | diagnosis and development guidance only; **never acceptance** |
| `holdout_syn_v1` | **held-out (synthetic)** | 24 synthetic designs, 143 labelled candidate cases | generated to `dataset/eval/holdout_syn_v1/`; hashes in `locks/holdout_syn_v1.json` | **evaluation only, once,** with frozen thresholds |
| real held-out | **held-out (real)** | ≥ 20 previously unseen customer images + optional manual Photoshop reference masks | `dataset/real_holdout/` and `dataset/real_holdout/refs/` (git-ignored, private) | **evaluation only, once** |

### 1.1 Separation rules (enforced where code can enforce them)

- **Disjoint construction** (tested):
  - **item ids:** `t1-…` vs `h1-…`;
  - **seeds:** each derived from SHA-256 of the set id and item key;
  - **word lists:** different Armenian and Latin words;
  - **image content:** no pixel hash shared between the sets.
- **Purpose-checked loader:** `sets.open_set(set_id, purpose)` is the supported way to read a synthetic set.
  - It refuses a held-out set for `purpose="tuning"`, and a tuning set for `purpose="evaluation"`.
  - It refuses any set whose files do not match the committed lock.
  - T-409 to T-411 must load data only through it, with `purpose="tuning"`.
- **Not looked at:** the held-out images were generated once at freeze time and have not been viewed. Development uses `tuning_v1` and round1 only.
- **No accidental use through normal commands:**
  - every `evalset` command that touches a synthetic set needs an explicit `--set` (no default);
  - only the set definitions (`sets.py`) name the held-out set (a test enforces it);
  - every evaluation open of a held-out set appends a line to `ACCESS_LOG.jsonl` in the set folder (time, git commit, dirty flag, command), and `open_set` reports `prior_evaluations`, so a re-run is visible and is reported together with the first run.
- **Real held-out set:**
  - it must not contain any round1 image, nor a re-saved, resized or re-compressed version of one;
  - checked by `kana-lab evalset check-disjoint` (exact SHA-256 plus perceptual dHash and thumbnail difference).
- **No tuning on held-out results.** Any threshold change after a held-out run needs documented founder approval, a new config version and a **new** held-out set (proposal §3.5.5).

### 1.2 What the synthetic held-out set can and cannot show

Different seeds, ids and words **do not make a different artwork distribution**:
- `holdout_syn_v1` is drawn from the **same recipe families** as `tuning_v1`;
- it tests generalisation to unseen parameter draws (sizes, colours, shapes, words, glyph shapes, JPEG pairings) and gives **exact** answers;
- it cannot show how a method behaves on artwork unlike the recipes.

So:
- passing on `holdout_syn_v1` is **necessary but not sufficient**;
- **acceptance also requires the real held-out set** (≥ 20 unseen customer images), which is the test of distribution shift;
- synthetic and real results are reported separately and never pooled;
- a synthetic result alone never authorises production use.

## 2. Synthetic designs (exact ground truth)

Each design is drawn as artwork layers over a known background.
- **The source** is the exact composite of the artwork over the background, so the **ground-truth alpha is exact** everywhere, including anti-aliased edges, glows and shadows.
- **Determinism:** rendering is byte-deterministic across machines:
  - integer-supersampled shapes;
  - integer box blur;
  - bit-exact resampling for noise;
  - element-wise float64 compositing;
  - text from the committed font `fonts/DejaVuSans.ttf` (Bitstream Vera licence, `fonts/LICENSE-DejaVu.txt`).

**Categories** (each with 3 designs per set; JPEG at q 60, 75 and 90):

| Category | What it tests | Flat label (H10) |
|---|---|---|
| `flat_logo` | flat shape with lettering on white or coloured backgrounds; small caption with an Armenian mark and punctuation | yes |
| `black_on_black` | dark-grey shape with **pure-black stripes in the background colour**, near-black text, near-black ring | no (manual routing expected) |
| `white_on_white` | coloured badge with **white lettering**, a white star crossing into the white exterior, light-grey caption | no (manual routing expected) |
| `enclosed_holes` | ring with a transparent centre, disc with **intentional white** fill, square with a cut-out star, glyphs with counters | yes |
| `fine_text` | Armenian and Latin text from 9 to 26 px with ՛ ՜ ՞ ։ ՝ . , ; :, i/j dots, hairlines (0.5, 1 and 1.5 px; diagonal; 1-px box), dotted patterns (dot radius 0.6–1.5 px) | yes |
| `photo_complex` | textured, photo-like background and a textured object with text | no |
| `soft_edges` | gradient fill, outer glow, drop shadow, feathered edge (on white, black or colour) | no |
| `jpeg` | flat, holes and fine-text designs saved as JPEG | yes only at q ≥ 85 |

**Per item** (`items/<id>/`):
- `source.png` or `source.jpg`;
- `gt_alpha.png`;
- `elements.png` (16-bit element ids);
- `meta.json`.

**Each element in `meta.json` records:**
- kind;
- bbox (px and mm at the item's print width);
- area;
- colour and **colour distance to the background**;
- `bg_like` (≤ 24 levels: indistinguishable from the background, the guard's blind spot);
- `tiny` (< 4 px or < 0.2 mm);
- `fine` (< 0.5 mm).

**Element kinds:**
- letters and letter details (i/j dots, detached parts);
- `armenian_mark`, `punctuation`, `dot_pattern`, `hairline`;
- `intentional_white`, `black_detail`, `near_black_line`, `white_touching_exterior`;
- `glow`, `shadow`, `feathered_edge`, `gradient_fill`, `object`, `logo_shape`;
- non-artwork `transparent_hole` and `letter_counter`.

**Flat label:** `flat_uniform_bg` and its reason are fixed per item **now**, before any method exists. This is the H10 "flat artwork" subset. `lab_manifest.yaml` lets `kana-lab run` process a set (consent `synthetic`).

## 3. Candidate suites (for the future guard; data only)

`suite/<item>/<case>.png` holds candidate alphas derived from the exact ground truth, labelled in `suite.json`. Each label gives the expected guard result, the rule family, the element and the number of changed pixels.

| Expect | Cases |
|---|---|
| `pass` | `exact`; `exact_jpeg_speckle` (correct alpha on a JPEG source: compression speckle must not raise alarms); `erode_thick_1px` |
| `block` | `drop_letter`, `cut_hairline` (a segment of max(3 px, 0.5 mm)), `semi_transparent`, `large_wedge` (r05-type), `drop_intentional_white` (when distinguishable) |
| `block_or_located_review` | `drop_small_tiny` (an element below the 4 px / 0.2 mm floor), `drop_small_detail` (Armenian mark, punctuation, i/j dot, dot of a pattern): G6 BLOCK or a located `SMALL_DETAIL_LOST` review |
| `guard_blind_spot` | `drop_bg_like`: artwork indistinguishable from the background removed. **The guard cannot see this.** Only routing (S3/S7 → manual) and human review can. Reported, never required from the guard |
| `not_guard_scope` | `fill_hole`: an intended hole filled (background left; enclosed-region rules, H5) |

Per set: 44 pass, 63 block, 19 block-or-located-review, 13 blind-spot and 4 out-of-scope cases.

**How they are used:**
- **T-411** calibrates on the `tuning_v1` suite only.
- The `holdout_syn_v1` suite is scored once (H2).

## 4. Freezing and reproducibility

**What a lock holds (committed, JSON):**
- per item: **pixel** SHA-256 of the source, ground-truth alpha and element map, plus the SHA-256 of `meta.json`;
- for JPEG sources: also the **file** SHA-256, because the encoded bytes are the test input;
- the pixel SHA-256 of every suite case and of the suite labels;
- the font SHA-256;
- the generator version;
- the environment at freeze (informational).

**Never committed:** the images.

**What verification does:**
- `kana-lab evalset generate` regenerates a set and **fails unless it is identical to the lock**;
- `kana-lab evalset verify` checks files on disk;
- `tests/test_evalset.py` regenerates both sets in CI and compares them;
- a frozen lock is never rewritten. A change means a new set version, e.g. `holdout_syn_v2`.

**Frozen locks (2026-10-30, generator version 1).** A test asserts these values match the committed locks:

| Set | Content SHA-256 | Lock file SHA-256 |
|---|---|---|
| `tuning_v1` | `af248e03d5880a2dca929e720223f36502b5cfd41cee70833af0e142f0a7bf1f` | `a7d4292e16f8c5bf68396b39b3a340515b1f2443315f1191dfaf7a8b8195a687` |
| `holdout_syn_v1` | `06dd06bd061f8bce5b3c1034e33aed2d5eea1962aab814110f0af7b9b64d3978` | `df6e571abca28f37c519db1a6358885a3a7d82e162477566ae821dca22b998cc` |

**Real sets:** `kana-lab evalset real-freeze` writes `evalset.lock.json` next to the images. It records, per image:
- SHA-256;
- size;
- dimensions;
- perceptual hashes;

plus the SHA-256 of each reference mask present at freeze time. `real-verify` reports changed, missing or added files.

**Run records** (`evalset/record.py`, `EvalRun`) carry:
- the set lock hash;
- the SHA-256 of **this protocol document**;
- the git commit and whether the checkout had changes;
- the method id with its adapters (weight hashes, runtime versions) and settings;
- the threshold and routing config versions and hashes;
- the environment;
- per item: route, status, output hashes, stage timings, peak memory and the review.

**For a held-out run** (`frozen_ok()`): there must be no uncommitted changes, a commit must be recorded, and an M3 (hybrid) run must name its config versions. A record is never overwritten.

## 5. Real artwork: privacy and reference masks

- **Privacy:** customer images, reference masks, previews, verdicts and locks stay in git-ignored folders on this computer. `scripts/check_tracked_files.py` (run in CI) also blocks generated review artefacts by name (`review.html`, `report.html`, `provenance.json`, `evalset.lock.json`, `suite.json`, `ACCESS_LOG.jsonl`, `verdicts-*.json`, `summary*.md`). Nothing is uploaded; there are no external services, analytics or paid APIs. The tools **only read** images and write only the lock JSON.
- **Reference masks:**
  - made **by hand in Photoshop from the source alone**, without opening or editing any algorithm output;
  - saved as `refs/<image stem>.png` (single grey band, or alpha channel), same size as the source.
- **`check-refs`:**
  - rejects a mask whose size differs from its source;
  - rejects a mask that is practically identical (mean difference < 0.5 levels) to any algorithm output found under the given runs folders (`matte_alpha.png`, the alpha of `output.png`, `candidate_*.png`);
  - rejects a mask whose soft edge pixels match such an output pixel for pixel (≥ 95% identical), which catches touched-up copies of an algorithm mask;
  - masks are hash-locked at `real-freeze` time; `real-verify` reports any later change.
  - **The ground truth is never an evaluated method's output.**
- **Real images without a reference:** founder judgement per defect only, with no IoU (#18 rule).
- **Before the real held-out run,** the founder labels each image's category and whether it is "flat artwork on a uniform background", so the H10 subsets are fixed in advance.

## 6. Outcomes (`evalset/outcomes.py`)

Every expected item gets exactly one outcome. Nothing is left out of coverage: pass `--expected` or `--set` to `kana-lab evalset outcomes`.

| Outcome | Meaning | Counts as automatic success? |
|---|---|---|
| **O1** | output produced, not blocked, approved **as is with no manual correction** | **yes, the only one** |
| **O1M** | output produced, no artwork loss, approved **after a manual correction** (what was corrected is recorded) | no (manual-assisted) |
| O2 | blocked, and the candidate has a CRITICAL defect | no (correct safe abstention) |
| O3 | blocked, but the candidate was approvable (as is, or with MINOR problems only) | no (false block) |
| **O4** | **justified manual referral**: the candidate genuinely needed a manual correction (even a minor one, if it was necessary for print acceptance), or had a CRITICAL defect, or needed a human decision **for a stated reason** | no |
| **O5** | **unnecessary manual referral**: the available automatic candidate was acceptable as is, without correction | no |
| O6 | output produced and not blocked, **with an artwork loss** (counted per defect) | no (**unsafe pass**) |
| O7 | output produced with non-loss defects only, not approvable even after a small correction | no |
| **NEEDS_ADJUDICATION** | reviewed, but the evidence does not decide the outcome | no; **unresolved** |
| FAILED | processing failed (error recorded) | no; it is a result and stays in every denominator |
| INCOMPLETE | no review decision | no; **unresolved** |
| MISSING | expected item without any record | no; **unresolved** |

**Insufficient evidence requires adjudication.** It is never a silent O4 and never dropped. Cases:
- referred with "approve after correction" but no correction stated;
- rejected without a recorded defect;
- "needs a human decision" without a reason;
- no automatic candidate was produced to judge;
- blocked with neither a CRITICAL defect nor a stated correction.

**Unresolved items** (NEEDS_ADJUDICATION, INCOMPLETE, MISSING), unlabelled items or unexpected records make H1 and H10 **"not evaluable"** until they are resolved. They are all listed by id.

**Minor and critical are reported separately:** every outcome is split into critical, minor, ambiguous (a human decision) and none (`outcomes_by_severity`), and every item carries its severity.

**Only O1 counts toward H10.** O1M, O4, O5, blocked and failed items never do.

**Precedence and conservative readings:**
- A loss makes the result O6 even if it was marked "approve as is".
- Corrections recorded with "approve as is" make it O1M.
- A missing severity counts as CRITICAL; a missing type counts as a loss.

**Detection vs abstention, per loss defect:**
- **Specifically detected:** located by `guard:<region>` or by a specific flag (e.g. `flag:SMALL_DETAIL_LOST`).
- `MATTE_APPROVAL_REQUIRED` and `MATTE_BUSY_BACKGROUND` never count.
- A block or referral without a location is **safe abstention**, reported separately.

## 7. How the acceptance criteria are computed

| Criterion | Computed by | Ready now |
|---|---|---|
| H1: 0 CRITICAL losses in produced, unblocked outputs | `outcomes.summarise` → `H1_zero_critical_missed` | yes (given reviews) |
| H2: guard blocks the must-block cases; false-block rate | `kana_engine.guard` (T-411) over `suite.json`: `evalset calibrate-guard` (tuning only); held-out scoring in T-412 | guard ready; held-out run is T-412 |
| H3: source-grid bit-identity, edge band, enlargement | exact `gt_alpha.png` + sources | data ready; metrics with T-410/T-412 |
| H4–H5: routing honesty, enclosed regions | route plans (T-409); `transparent_hole`, `letter_counter` and `intentional_white` elements | data ready |
| H6–H8: original pixels, performance, approval | run records (`EvalRun`: timings, memory, configs) | format ready |
| H9: privacy | §5; tracked-file guard | yes |
| **H10: useful automation** | `outcomes.summarise` with `H10Targets.for_set("real" or "synthetic")`, **O1 only** | yes (targets provisional) |

## 8. Commands (from the repository root)

```bash
kana-lab evalset list                                   # sets, roles, item counts, lock hashes
kana-lab evalset generate --set tuning_v1               # → dataset/eval/tuning_v1 (fails unless identical to the lock)
kana-lab evalset verify --set holdout_syn_v1            # check the frozen held-out copy on disk

# real held-out (private; images are only read)
kana-lab evalset check-disjoint --images dataset/real_holdout --against runs/real-review/round1/review/provenance.json
kana-lab evalset check-refs     --images dataset/real_holdout --against runs     # refs/ masks: size, not algorithm copies
kana-lab evalset real-freeze    --images dataset/real_holdout                    # writes dataset/real_holdout/evalset.lock.json
kana-lab evalset real-verify    --images dataset/real_holdout

# outcome arithmetic over reviewed item records (JSON list)
kana-lab evalset outcomes --records reviews.json --expected item_ids.json --kind real   # every expected id gets an outcome
```

## 9. Limits

- **Synthetic designs are not customer artwork,** and the synthetic held-out set shares the tuning set's recipe families (§1.2). It tests known failure types with exact answers; only the real held-out set tests a different distribution.
- **Byte determinism** is guaranteed for the locked dependency versions (`uv.lock`) and the committed font. A different libvips, OpenCV or NumPy build may fail verification. The failure message lists the environment differences; it never passes silently.
- **The near-duplicate check** catches re-saved, resized and re-compressed copies, not heavily edited versions of a design. The founder still chooses held-out images that are different jobs.
- **H10 targets and every guard threshold are provisional,** to be confirmed before any held-out run.

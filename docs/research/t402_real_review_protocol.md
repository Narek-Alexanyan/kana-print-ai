# T-402b real-artwork review: protocol (written before any results)

**Issue:** #18 (T-402b). **Feature under test:** experimental, opt-in BiRefNet background removal in P2 (`kana-lab run --pipelines p2 --matte`, default model `birefnet-general-512`, 4 GB cap per task). **Tool:** `research/t402_real_review.py`.

This round is a **diagnostic baseline**. It does not pass or fail anything, does not change code and does not approve any result for production. It records what the current version does on real KANA artwork, so T-402b can target real failures.

## 1. Rules for this round

- **Privacy:**
  - originals are copied by the founder into `dataset/real_review/`, which git ignores;
  - the tool only reads them and checks their SHA-256 before and after the run;
  - outputs go to `runs/real-review/<run-id>/`, also ignored;
  - nothing is uploaded: the review page is a local file with no external scripts, fonts or links;
  - the page and its images are customer data, so do not share or publish them.
- **No ground-truth IoU:** real artwork has no verified reference mask. Only the founder's visual judgement and the tool's own measurements (flags, alpha-mass change, time, memory) are recorded.
- **Manual approval stays mandatory:** every result is QA REVIEW (`MATTE_APPROVAL_REQUIRED`). The page records judgements; it approves nothing.
- **Fixed set:**
  - choose the images and fill in the manifest (print width, class, "must survive" notes) **before** the run;
  - do not add, remove or swap images, or change their notes, after seeing results;
  - every image is reported, including failures and images that were skipped because they already have transparency.
- **No code changes** to `src/` during this round. T-402b code work starts only after the founder has reviewed the results.

## 2. Choosing the images (10–20)

Use real past jobs whose customer sent a JPG/PNG **without transparency** that needed background removal. Aim for a mix, and include the hard cases KANA actually gets:
- logos on white or plain colour;
- designs on black (near-black details, black-on-black);
- text-heavy artwork (Armenian, small text, thin lines);
- illustrations with intentional white;
- glows and soft shadows;
- photos;
- busy backgrounds.

Also include some easy ones, so the result is not only failures.

Use neutral file names: no customer names, phone numbers or order numbers. Images that already have transparency are reported as "not processed" and do not count.

## 3. What gets recorded per image

The tool shows, for each image:
- the original, the transparent PNG, the result on black, on white, and the alpha mask;
- a 1:1 loupe that shows the same spot in each view;
- the QA flags, with an explanation of each;
- BiRefNet inference time, background-removal stage time and complete P2 time;
- peak memory, and how much the rules changed the alpha.

The founder records:

| Field | Values |
|---|---|
| Decision | approve as is · approve after a small manual fix · reject (redo by hand) |
| Defects seen (tick each) | **artwork loss:** part missing · thin lines/small text lost · design made semi-transparent · intentional white removed · glow/shadow cut. **Other:** background left (incl. filled counters) · halo/fringe · other |
| For each defect: "pointed to by" | a specific flag on that image, `MATTE_BUSY_BACKGROUND` (generic), or "no flag" |
| For each flag | points to a real problem · false alarm |
| Notes | free text, no customer names |

## 4. Definitions (fixed now, before results)

- **Specific flags:** `MATTE_DROPPED_ARTWORK`, `MATTE_REMOVED_KEPT_AREA`, `MATTE_SOFT_AREA`, `MATTE_DARK_RESTORED`.
  - `MATTE_APPROVAL_REQUIRED` is on every result.
  - `MATTE_BUSY_BACKGROUND` only says that no colour check ran.
  - Neither of those two counts as detecting a defect.
- **Success:** decision "approve as is" and no defect ticked.
- **Detected defect:** a ticked defect that a specific flag points to.
- **Missed artwork loss:** a ticked artwork-loss defect (incl. glow/shadow cut) with no specific flag pointing to it. Restoring glows is M6, but *detecting* their loss is in scope.
- **Missed other defect:** background left, a halo, or other, with no specific flag.
- **False alarm:** a flag the founder marks "false alarm".
- **Unanswered or contradictory entries** are listed by the summary, never silently resolved. An unanswered "pointed to by" counts as missed.

## 5. Proposed adjustments to the #18 acceptance criteria (pending founder approval)

These are proposed **before** any real result is seen. Nothing is changed in #18 until the founder approves.

1. **Separate diagnosis from acceptance.**
   - This round is diagnostic: it guides the fixes.
   - The T-402b real-artwork criterion is then checked on a **fresh set of ≥ 10 images** (≥ 20 preferred), never used during development and reviewed with this same protocol.
   - Otherwise the fixes would be tuned to the images they are judged on.
2. **Define "missed loss" as in §4.** In #18, "≥ 0.2% of the artwork" only applies to the synthetic sets, because real artwork has no reference mask.
3. **Keep the target of "0 missed artwork losses" on the fresh set, and state its strength.**
   - 0 of 10 only shows, at 95% confidence, that the true miss rate is below about 26%; 0 of 20, below about 14%.
   - So it is a gate for T-402b, not evidence of production safety.
4. **Add false alarms as a measured quantity.**
   - This round reports them only.
   - A target for the fresh set (for example a maximum share of reviewed items with a false-alarm flag) is set **after this round and before the fresh set is run**.
5. **Add robustness:** every image either completes under the 4 GB cap or fails with a clear error code (for example `MEMORY_LIMIT`), with no crash and no silent output. Time and peak memory are reported per image.
6. **Unchanged:**
   - manual approval for every result;
   - opt-in only;
   - P2 without `--matte` unchanged;
   - no automatic raising of the memory limit;
   - no PyTorch for matting.

## 6. Limits of this review

- **Screen only:** this is not a print validation. Print effects (white underbase, halo on a garment) need a separate print test.
- **One reviewer:** results depend on the founder's judgement. A second reviewer for disputed images is recommended for the acceptance set.
- **Small sample:** 10–20 images are enough to find failure types, not to measure rates precisely (see §5.3).
- **Calibration:** flags are not calibrated (`QA.calibrated = false`).

## 7. Steps

See the commands in §8. After the review:
1. The founder exports `verdicts-<run-id>.json` from the page.
2. `summary` prints a Markdown table that contains only image IDs, classes, flags, decisions and timings, with no images and no customer names.
3. With the founder's approval, that table goes into `docs/research/t402_real_review_results.md`.

## 8. Commands

Run from the repository root:

```bash
# 1. Copy (do not move) the chosen images into the private folder, then make them read-only
mkdir -p dataset/real_review
cp /path/to/chosen/*.jpg /path/to/chosen/*.png dataset/real_review/
find dataset/real_review -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' \) -exec chmod a-w {} +

# 2. Draft the manifest, then edit print_width_mm, class and notes per image (before running)
uv run python research/t402_real_review.py init --images dataset/real_review --print-width-mm 280

# 3. Run (all local; about 20 s to 2 min per image; 4 GB per item)
uv run python research/t402_real_review.py run --images dataset/real_review --run-id round1

# 4. Open runs/real-review/round1/review.html in a browser, review each image, click "Export verdicts (JSON)"

# 5. Print the summary
uv run python research/t402_real_review.py summary --run runs/real-review/round1 --verdicts ~/Downloads/verdicts-round1.json
```

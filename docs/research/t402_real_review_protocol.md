# T-402b real-artwork review: protocol (written before any results)

**Issue:** #18 (T-402b). **Feature under test:** experimental, opt-in BiRefNet background removal in P2 (`kana-lab run --pipelines p2 --matte`, default model `birefnet-general-512`, 4 GB cap per task). **Tool:** `research/t402_real_review.py`.

**Status:** the acceptance criteria in §5 were **approved by the founder on 2026-10-29, before any real result was seen**. They are frozen. Any later change needs documented founder approval and must be made before the held-out set is run.

Two separate image sets are used:

| Set | Folder | Purpose |
|---|---|---|
| **Diagnostic** (10–20 images) | `dataset/real_review/` | Finds failure types and guides T-402b development. It never decides acceptance. |
| **Held-out** (≥ 10 images, 20 preferred) | `dataset/real_holdout/` | Previously unseen. It is evaluated **once**, with frozen criteria and a frozen tool, to decide T-402b acceptance. |

## 1. Rules (both sets)

- **Privacy:**
  - originals, previews, review pages and verdict files stay on this computer, in git-ignored folders (`dataset/`, `runs/`);
  - nothing goes into Git;
  - no external uploads, analytics, CDN resources or paid APIs.
- **Read-only originals:** the tool only reads them, and records and checks their SHA-256 before and after every run. It stops with an error if any of them changed.
- **Offline:**
  - the review page is one local file;
  - it carries a Content-Security-Policy that blocks every network request (`default-src 'none'`, `connect-src 'none'`); only local images and its own inline code run;
  - it loads no fonts, scripts or styles from anywhere else.
- **No ground-truth IoU:** real artwork has no independently verified reference mask, so only the founder's judgement and the tool's own measurements (flags, alpha-mass change, time, memory) are recorded.
- **Manual approval stays mandatory:**
  - every background-removal result is QA REVIEW (`MATTE_APPROVAL_REQUIRED`), **regardless of test performance**;
  - the review page records judgements and approves nothing.
- **Fixed set:**
  - choose the images and fill in the manifest (print width, class, "must survive" notes) **before** the run;
  - do not add, remove or swap images, or change their notes, after seeing results;
  - every image is reported, including failures and images skipped because they already have transparency.
- **Verdicts are kept as files:**
  - browser autosave is only a convenience;
  - the founder exports `verdicts-<run-id>.json` and keeps it next to the run (`runs/real-review/<run-id>/`);
  - the page shows "changes not exported" until the latest state is exported, and warns before closing with unexported changes;
  - "Show JSON" gives a copyable fallback;
  - "Import" restores verdicts into any browser.

## 2. Choosing the images

Use real past jobs whose customer sent a JPG/PNG **without transparency** that needed background removal. Cover the hard cases KANA gets:
- logos on white or plain colour;
- designs on black (near-black details, black-on-black);
- text-heavy artwork (Armenian, small text, thin lines);
- illustrations with intentional white;
- glows and soft shadows;
- photos;
- busy backgrounds.

Include some easy ones too. Use neutral file names: no customer names, phone numbers or order numbers.

The **held-out** images must be different jobs from the diagnostic ones, and must not be looked at with the tool during development.

## 3. What gets recorded per image

The tool shows, for each image:
- the original, the transparent PNG, the result on black, on white, and the alpha mask;
- a 1:1 loupe that shows the same spot in each view;
- the QA flags, with explanations;
- BiRefNet inference time, background-removal stage time, complete P2 time and peak memory.

**Provenance** is recorded per run and per image:
- the source SHA-256, source size, print size (mm, dpi, px);
- the model revisions (weight hashes, runtime versions) and the P2 settings;
- the memory cap and threads;
- the git commit (and whether the checkout had changes);
- the manifest SHA-256 and the SHA-256 of this protocol document.

The founder records **one entry per defect** (an image can have several):

| Field | Values |
|---|---|
| Type | **artwork loss:** part missing · thin lines/small text lost · design made semi-transparent · intentional white removed · glow/shadow cut. **Other:** background left (incl. filled counters) · halo/fringe · other |
| Severity | **CRITICAL:** missing text, logo elements, important lines, intentional details, or a substantial transparency error. **MINOR:** a small edge defect that does not materially change the artwork |
| Pointed to by | a specific flag on that image · `MATTE_BUSY_BACKGROUND` (generic) · "no flag (missed)" |
| Where / what | short text, e.g. "small text under logo" |

Per image, the founder also records:
- **Decision:** approve as is · approve after a small manual fix · reject (redo by hand). This records the reviewer's opinion, not a production approval.
- **Each flag:** points to a real problem · false alarm.
- **Notes:** free text, no customer names.

## 4. Definitions

- **Specific flags:** `MATTE_DROPPED_ARTWORK`, `MATTE_REMOVED_KEPT_AREA`, `MATTE_SOFT_AREA`, `MATTE_DARK_RESTORED`.
  - `MATTE_APPROVAL_REQUIRED` is on every result.
  - `MATTE_BUSY_BACKGROUND` only says that no colour check ran.
  - **Neither counts as specific detection.**
- **Detected defect:** a defect that a specific flag points to.
- **Missed artwork loss:** an artwork-loss defect (incl. glow/shadow cut) with no specific flag pointing to it. Counted **per defect**, and reported by severity. Restoring glows is M6, but *detecting* their loss is in scope.
- **Missed other defect:** background left, a halo, or other, with no specific flag.
- **False alarm:** a flag the founder marks "false alarm". Reported per flag and per image.
- **Success:** decision "approve as is" with no defect recorded.
- **Incomplete or contradictory entries take the conservative reading and are listed by the summary:**
  - a missing severity counts as CRITICAL;
  - a missing "pointed to by" counts as missed;
  - a missing type counts as artwork loss;
  - also listed: a flag marked false alarm while pointing to a defect, and "approve as is" with a CRITICAL loss.

## 5. Acceptance criteria for the real-artwork part of T-402b (approved 2026-10-29)

1. **Diagnosis and acceptance are separate:**
   - the 10–20 diagnostic images are used only for diagnosis and development guidance;
   - acceptance is decided on the previously unseen held-out set (≥ 10 images, 20 preferred).
2. **"Missed artwork loss"** is defined as in §4, counted per defect. In #18, "≥ 0.2% of the artwork" applies only to the synthetic sets, which have exact masks.
3. **Target on the held-out set: 0 missed artwork losses**, counted per defect, at any severity. CRITICAL and MINOR are reported separately.
   - **Statistical strength:** 0 of 10 images only shows, at 95% confidence, that the true per-image miss rate is below about 26% (0 of 20: below about 14%).
   - It is a gate for T-402b, not evidence of production safety.
4. **False alarms and severities are recorded:**
   - a false-alarm target for the held-out set may be set after the diagnostic round, but before the held-out run;
   - **no threshold is tuned on the held-out set.**
5. **Robustness:** every image either completes under the 4 GB cap or fails with a clear error code (e.g. `MEMORY_LIMIT`), with no crash and no silent output. Time and peak memory are reported per image.
6. **Freezing the held-out run:**
   - the criteria are frozen before the run;
   - the tool refuses a held-out run (`--set holdout`) on a checkout with uncommitted changes;
   - the git commit, the protocol document's SHA-256, each image's SHA-256, the print size, the model revision and the processing settings are recorded.
   - The held-out set is run once. A re-run (for example after a crash) is reported together with the first run, not instead of it.
7. **Privacy and offline operation** as in §1.
8. **Every background-removal result keeps requiring manual approval**, regardless of test performance.

**Unchanged:**
- opt-in only;
- P2 without `--matte` unchanged;
- no automatic raising of the memory limit;
- no PyTorch for matting;
- the synthetic criteria in #18.

## 6. Limits of this review

- **Screen only:** this is not a print validation. Print effects (white underbase, halo on a garment) need a separate print test.
- **One reviewer:** results depend on the founder's judgement. A second reviewer for disputed images is recommended for the held-out set.
- **Small sample:** 10–20 images find failure types; they do not measure rates precisely (§5.3).
- **Calibration:** flags are not calibrated (`QA.calibrated = false`).

## 7. After a review

1. The founder exports `verdicts-<run-id>.json` and moves it into `runs/real-review/<run-id>/`.
2. `summary` prints Markdown with:
   - per-defect and per-image counts by severity;
   - timings;
   - the provenance table (hashes, print sizes, model revisions);
   - IDs only, with no images and no customer names.
3. With the founder's approval, the summary goes into `docs/research/t402_real_review_results.md`.

## 8. Commands (from the repository root)

**Diagnostic round:**

```bash
# 1. Copy (do not move) the chosen images into the private folder, then make them read-only
mkdir -p dataset/real_review
cp /path/to/chosen/*.jpg /path/to/chosen/*.png dataset/real_review/
find dataset/real_review -maxdepth 1 -type f \( -iname '*.jpg' -o -iname '*.jpeg' -o -iname '*.png' \) -exec chmod a-w {} +

# 2. Draft the manifest; edit print_width_mm, class and notes per image before running
.venv/bin/python research/t402_real_review.py init --images dataset/real_review --print-width-mm 280

# 3. Run (all local; about 20 s to 2 min per image; 4 GB per item)
.venv/bin/kana-lab doctor            # should show "matte runtime available"
.venv/bin/python research/t402_real_review.py run --images dataset/real_review --run-id round1

# 4. Open runs/real-review/round1/review.html, review each image, click "Export verdicts (JSON)"
mv ~/Downloads/verdicts-round1.json runs/real-review/round1/

# 5. Summary
.venv/bin/python research/t402_real_review.py summary --run runs/real-review/round1 \
    --verdicts runs/real-review/round1/verdicts-round1.json
```

**Held-out evaluation** (later, after T-402b development, from a clean committed checkout):

```bash
.venv/bin/python research/t402_real_review.py init --images dataset/real_holdout --print-width-mm 280   # then edit
.venv/bin/python research/t402_real_review.py run --images dataset/real_holdout --run-id holdout1 --set holdout
```

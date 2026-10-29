# T-402 — BiRefNet background removal: measurements, decisions, limits

**Status:** evidence for ADR-16 (Proposed) · **Date:** 2026-10-29 · **Issue:** #8
**Scope:** opaque sources (JPG/PNG without transparency) in lab pipeline P2, **only when requested** (`kana-lab run --matte`). **EXPERIMENTAL, not production-ready:**
- every result needs manual approval (QA is always REVIEW);
- no real customer artwork has been tested and nothing has been printed;
- the C2 acceptance criterion is **open** at print size (§4.1, follow-up T-402b in `BACKLOG.md`).

All results below come from synthetic images with exact ground-truth alpha.

## 1. Summary

- **Opt-in:** without `--matte`, P2 is unchanged (output pixels identical to `main` on all five fixtures, §3.3).
- **Manual approval always:** every result carries `MATTE_APPROVAL_REQUIRED`. The `MATTE_*` flags only say what to check first; no flag does not mean correct.
- **Review files** are kept next to `output.png`: `matte_alpha.png`, `matte_preview_black.png`, `matte_preview_white.png`, `matte_review.json` (model, flags, pixel counts, alpha-mass change, timings, peak memory). The source file is only read; a test checks it byte for byte.

- **Provisional default:** `birefnet-general-512`, the author's 512 px export. It is the only BiRefNet variant that runs under the 4 GB per-task cap.
- `birefnet-general` (1024) is better on some cases and much worse on others. It needs about 8.2 GB, so it is a run option only.
- The matte runs as its **own capped task** after super-resolution. In the same process as torch, even the 512 model exceeded 4 GB.
- `kana_engine.matte` changes the model's alpha only where the pixel colours prove it:
  - anti-halo next to a plain background;
  - near-black artwork enclosed by the design (dark guard).
- Everything uncertain is **flagged REVIEW and left as the model decided**. On the held-out set, every case with a real quality problem was flagged. There were 2 false alarms (§5).
- Glows, soft shadows, small text on busy backgrounds and near-black art on black are **not solved**; they are flagged (§6).
- **The C2 ring:** fully kept on the source-size fixture, but only 85% kept in the end-to-end P2 output at print size. That item is flagged REVIEW (§4.1).

## 2. Model source and licence

| Adapter id | File (GitHub `ZhengPeng7/BiRefNet` release `v1`) | Size | Input | Role in P2 |
|---|---|---|---|---|
| `birefnet-general-512` | `BiRefNet-general-resolution_512x512-fp16-epoch_216.onnx` | 940.5 MB | 512² | **default (provisional)** |
| `birefnet-general` | `BiRefNet-general-epoch_244.onnx` | 972.7 MB | 1024² | `--matte-model` option, needs `--mem-limit-mb 10240` |
| `birefnet-lite` | `BiRefNet-general-bb_swin_v1_tiny-epoch_232.onnx` | 224.0 MB | 1024² | evaluation only |
| `birefnet-matting` | `BiRefNet-matting-epoch_100.onnx` | 972.7 MB | 1024² | evaluation only |

- **Licence:** code and weights are MIT (repo `LICENSE`; Hugging Face model cards `license: mit`, not gated). Re-checked 2026-10-29. Never use BRIA RMBG-2.0 here: it is the same architecture with CC BY-NC weights.
- **Why ONNX from GitHub:** the Hugging Face repos need `trust_remote_code` (about 92 KB of model-repo Python). The ONNX files run on onnxruntime (MIT) as a static graph, with no torch.
- **Pinning:** URL, size and SHA-256 are in `adapters/registry.py`. GitHub publishes no digest for these 2024 assets, so each SHA-256 was computed on our first download. That is trust on first use. File sizes match GitHub's listing exactly.

## 3. Memory and speed (dev workstation: 12 cores, 30 GB, onnxruntime 1.31.1 CPU, 4 threads)

### 3.1 Per inference, standalone

The input size is fixed per model, so the image size does not matter here.

| Model | Peak RSS | Peak virtual | Time |
|---|---|---|---|
| full 1024 | 7.7 GB (7.45 GB without weight pre-packing) | 8.7 GB | 14.5–16 s |
| tiny 1024 | 6.7 GB | 7.4 GB | 8.2 s |
| **512** | **2.8 GB** (pre-packing off) | **3.42 GB** | **3.9 s** |

- **Why 1024 is so heavy:** the decoder's deformable convolution (`decoder_block1 … aspp_deforms.2`) is exported as gather/reshape ops. Each one creates intermediate tensors of 784 MB, a dozen of them, at 1024². The full and tiny models share that decoder.
- **Settings that did not help:** onnxruntime optimisation levels (disabled / basic / extended), memory arena on/off, memory pattern on/off, thread count (1/2/4), and the device allocator for initialisers.
- **What did help:** turning off weight pre-packing saves about 0.25 GB on every model at the same speed. The adapter now does this.

### 3.2 Time: model vs background-removal stage vs whole P2 (512 model, `--matte`, default limits)

Three different things are measured. They are recorded per item in `matte_review.json` → `timing`.

| Measure | What it includes | C1 logo (1417×708) | C2 design (2362×2362) | 20 MP opaque (6325×3162) |
|---|---|---|---|---|
| **BiRefNet inference** (`inference_s`) | the network only, fixed 512² input | 6.2 s | 5.9 s | 6.4 s |
| model load (`session_load_s`) | onnxruntime session, once per matte task | 4.2 s | 4.2 s | 4.1 s |
| refinement (`refine_s`) | full-resolution guided filter | 0.1 s | 0.2 s | 0.4 s |
| rules and checks (`rules_s`) | `kana_engine.matte` | 0.1 s | 0.5 s | 1.8 s |
| **matte task** (`matte_task_s`) | separate process: start, load, decode, all of the above, write alpha | 10.9 s | 11.2 s | 13.1 s |
| **background-removal stage** (`matte_stage_s`) | P2 side: PNG hand-off + matte task + previews + review files | 11.2 s | 11.7 s | 14.1 s |
| **complete P2** (`timing_s`) | everything, including Real-ESRGAN | 21.3 s | 116.0 s | 18.0 s (no SR: source larger than target) |

- Inference is 3.7–3.9 s in an idle standalone benchmark (§3.1), and 5.9–6.4 s inside these pipeline runs (same machine, same 4 threads). Plan on about 6 s.
- Inference time does not depend on image size. The refinement and rules do.
- Real-ESRGAN dominates P2 when the source needs upscaling (C2: about 104 of 116 s).

### 3.3 Memory and headroom under the 4 GB cap (per task, address space)

| Process | Peak RSS | Under the 4096 MB virtual cap? |
|---|---|---|
| **matte task** (512 model), 1.0–20 MP | **2.85–2.90 GB**; nearly flat, the model dominates | yes. At 20 MP it passes at 3840 MB and fails at 3584 MB, so the **headroom is 256–512 MB of address space** (about 1.2 GB in RSS terms, but the cap counts virtual memory) |
| P2 worker during the same job (Real-ESRGAN, resize, previews) | 0.64–1.18 GB | yes, with wide margin |
| 512 matte inside the P2 process (before the split) | 2.7 GB RSS | **no** (`MEMORY_LIMIT`): torch reserves address space |
| full 1024, P2 with a 10240 MB cap | 8.2–8.3 GB | needs about 10 GB; an 8192 MB cap fails |

- **Host RAM:** the P2 worker waits while its matte task runs, so one P2 item uses about 0.6–1.2 GB plus about 2.9 GB, roughly **4 GB at once**. With `--jobs N`, plan on about N × 4 GB.
- Images above `Limits.max_matte_input_pixels` (20 MP) are matted on a copy scaled down to 20 MP, and the alpha is scaled back up with Lanczos.

**Hosting implication (ESTIMATE):** a CPU matte worker needs about 3 GB of RAM per concurrent job with the 512 model, or about 9 GB with 1024. A GPU or hosted run would change this (M8).

### 3.4 P2 baseline preserved

Without `--matte`, P2 output pixels are **identical to `main`** on all five lab fixtures. Same pixel SHA-256, same QA status (PASS) and same adapters. Measured by running `main` and this branch on the same manifest and weights.

## 4. Tuning fixtures

These images were used while building the rules, so the numbers are optimistic.

Final alpha after the rules. Values are full 1024 / tiny / **512**; IoU is at 50% alpha.

| Case | IoU | Small-text IoU | Halo | Notes |
|---|---|---|---|---|
| Flat logo on white, 1600 px | 0.999 / 0.999 / 0.998 | 0.991 / 0.977 / 0.976 | 0 | raw small text before the rules: 0.95 / 0.83 / 0.89 |
| Flat logo on white, 4800 px | 1.000 / 1.000 / 1.000 | 0.994 / 0.990 / 0.990 | 0 | |
| Same logo, busy background (model only) | 0.997 / 0.996 / 0.996 | **0.955** / 0.851 / 0.926 | ≤ 0.01 | the tiny model loses small text |
| C2 design: ring / stripes / disc kept | 0 / 0.22 / 0.19 · 1 / 0.06 / 0.94 · **1 / 1 / 1** | | | the 1024 model drops the disc and ring; it is flagged |
| Glow on black / white (soft-zone MAE) | ≈ 74.6 for all models, same as raw | | | no model recovers glow alpha |

The matting variant scores IoU 0.25 on the flat logo (it keeps blobs of white background) and is worse on glows, so it is not routed.

### 4.1 End to end: P2 on the lab fixtures (CLI, default limits)

`kana-lab run --pipelines p2 --matte` on the two opaque fixtures (Real-ESRGAN, then print size, then the matte task with the 512 model). **Both items are REVIEW, as every matte result is. Their specific flags point at real defects:**

| Item | Flag | What is wrong |
|---|---|---|
| C1 logo (JPEG) | `MATTE_SOFT_AREA` | The white disc inside the orange ring came out as a blotchy semi-transparent patch. The model cannot tell whether it is a hole or intentional white |
| C2 black-background design | `MATTE_DROPPED_ARTWORK` | At print size (2362 px) the model dropped part of the near-black ring's lower-left edge. The ring is 85% kept (78% fully opaque); the stripes are 100% kept |

So the issue's C2 criterion ("ring and stripes stay opaque") stays **OPEN**. It **is met on the source-size fixture** (`test_real_c2_fixture_keeps_near_black_ring_and_stripes`). It is **not fully met in the end-to-end P2 output**, where the loss is flagged REVIEW instead of being silent. Follow-up: T-402b (proposed in `BACKLOG.md`).

## 5. Held-out set (`research/t402_matte_benchmark.py`)

These are eight synthetic designs that were never used for tuning:
- different fonts (Noto Sans Armenian, DejaVu Serif);
- different layouts and backgrounds.

512 vs 1024. "final" is the default rules. "restore" is the switched-off `restore_dropped` option, shown for comparison.

| Case | 512 final IoU (thin parts) | 1024 final IoU (thin parts) | Flags (512) | Real problem? |
|---|---|---|---|---|
| h1 Armenian/Cyrillic/Latin text 16–64 px on cream | 0.978 (0.971) | 0.996 (0.969) | REMOVED_KEPT_AREA | no (false alarm). Raw thin IoU was 0.45 / 0.59; the anti-halo rule fixes it |
| h2 360 px logo, 2–3 px lines | 0.973 (0.973) | 0.950 (0.950) | REMOVED_KEPT_AREA | no (false alarm) |
| h3 star + text on a busy background | 0.965 (**0.000**) | 0.935 (0.000) | BUSY_BACKGROUND | **yes**: 20 px text lost by both models |
| h4 near-black emblem on black | **0.029** | 0.359 | DROPPED_ARTWORK, SOFT_AREA | **yes**: with restore, 0.992 / 0.999 |
| h5 black text on dark grey (#3a3a3a) | 0.984 | 0.985 | SOFT_AREA | partly: holes inside the 512 model's letters 6% (1024: 0.4%) |
| h6 neon glow on black | 0.366, soft-zone MAE 89 | 0.365, 90 | DROPPED_ARTWORK | **yes**: glow lost. Restore makes it worse (MAE 137, fog) |
| h7 drop shadow on white | 0.975, shadow MAE 70 | 0.976, 70 | DROPPED_ARTWORK | **yes**: shadow lost |
| h8 white text inside a red badge on white | 1.000 (white kept 100%) | 1.000 | — | no |

Speed per inference: 512 takes 3.9–5.9 s; 1024 takes 16–21 s.

**Honesty notes:**
- Two rules were changed **after** the first held-out run, because it exposed them:
  1. The dark guard filled letter counters when the background itself was near-black (h5: IoU 0.98 → 0.83). It now never restores background-coloured pixels.
  2. The dropped-artwork check missed the dropped shadow (h7). It now flags any non-background-coloured pixels made transparent beyond a 2 px edge band.
- The h5 and h7 numbers above are therefore not fully independent.
- The review thresholds (`REVIEW_*` in `matte.py`) were set before the held-out run and were **not** retuned. That is why the REMOVED_KEPT_AREA false alarms remain.

## 6. Known limitations (all flagged REVIEW unless stated)

1. **Glows and soft shadows** come out cut hard by every BiRefNet variant (`MATTE_DROPPED_ARTWORK` / `MATTE_SOFT_AREA`). Recovering glow alpha (for example "black as transparency" for glows on black) is an alpha-policy decision for M6.
2. **Near-black artwork on a black background:** the 512 model drops most of it (h4). The 1024 model and the `restore_dropped` option recover it, but that option damages glows (h6). It needs a per-job choice or a better model.
3. **The C2 ring at print size:** in the P2 output the 512 model keeps only 85% of the near-black ring (§4.1). It is flagged REVIEW.
4. **Pure-black details on a pure-black background** (the C2 stripes) have exactly the background colour. Like letter counters, the model decides them. The 512 model keeps C2's stripes; the 1024 model drops 78% of them, and that item is flagged because of the dropped disc. **No specific flag for it** (the item is still REVIEW, like every matte result).
5. **Small text on busy backgrounds** is lost by both models (h3). No colour rule applies on a busy background.
6. **White on white:** a white contour touching a white background cannot be recovered by any pixel rule (measured: lost before any rule runs). Supply a transparent PNG.
7. **Enclosed background-coloured areas** (counters vs intentional white) are decided by the model. h8 was correct. On the C1 fixture the white disc inside the ring came out semi-transparent (flagged `MATTE_SOFT_AREA`).
8. **What the anti-halo rule can remove, measured when the model's answer is already correct:**
   - glows and soft shadows on white: at most 5/255 per pixel and 1.7% (glow) / 2.4% (soft shadow) of the alpha mass. Only pixels within 4 levels of the background colour lose alpha, i.e. true alpha below about 2%;
   - text and logos: 0.01–0.25% of the alpha mass;
   - black backgrounds, black details, enclosed counters: nothing.

   The first merge review found that an earlier version erased a correct glow's tail on white (−7.8% alpha mass, up to 22/255), with no flag. That clause was removed. `matte_review.json` reports the alpha-mass change for every item.
9. **`MATTE_REMOVED_KEPT_AREA` is noisy:** 2 of 2 false alarms on clean text. Calibrate on real artwork before relying on it.
10. **Small 20 MP margin** (256–512 MB of address space).
11. The 512 checkpoint (epoch 216, fp16 weights) is a different training snapshot from the 1024 general model (epoch 244).
12. CI has no weights. The real-model tests (`-m matte`) run locally only.

## 7. Reproduce

```bash
uv sync --locked --extra dev --extra sr --extra matte
uv run kana-lab models fetch birefnet-general-512
uv run kana-lab models fetch birefnet-general
uv run pytest -m matte -q                                   # acceptance + 20 MP memory test
uv run python research/t402_matte_benchmark.py --models birefnet-general-512 birefnet-general --out /tmp/t402
uv run kana-lab run --manifest dataset/fixtures/manifest.yaml --pipelines p2 --matte
uv run kana-lab run --manifest dataset/fixtures/manifest.yaml --pipelines p2 --matte-model birefnet-general --mem-limit-mb 10240
```

## 8. Next steps (for the founder to decide)

- Run P2 on a batch of real customer JPGs (local only). Review each REVIEW flag on black and white backgrounds, and record whether each flag was right.
- Then confirm or change the default model. Consider a per-job "near-black on black" option (`restore_dropped`) and a 1024 high-quality option with a separate budget, if the real artwork shows it is worth it.
- Print validation (G1/G2) is separate and has not been done for any matted output.

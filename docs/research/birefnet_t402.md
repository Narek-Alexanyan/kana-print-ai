# T-402 — BiRefNet background removal: measurements, decisions, limits

**Status:** evidence for ADR-16 (Proposed) · **Date:** 2026-10-29 · **Issue:** #8
**Scope:** opaque sources (JPG/PNG without transparency) in lab pipeline P2. **Not** production-ready: no real customer artwork has been tested and nothing has been printed. All results below come from synthetic images with exact ground-truth alpha.

## 1. Summary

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

### 3.2 In the pipeline (default 4096 MB address-space cap per task)

| Case | Result |
|---|---|
| 512 matte in the same process as torch/Real-ESRGAN | **fails** (`MEMORY_LIMIT`), although RSS was only 2.7 GB: torch reserves address space |
| 512 matte as its own task, 20 MP image | ok: peak RSS 2.9 GB, about 10 s. Passes at a 3840 MB cap, fails at 3584 MB, so the **margin is 256–512 MB** |
| P2 on C1/C2 fixtures, default limits | ok. P2 worker 0.97 / 1.23 GB, matte task 2.86 GB. 12 s / 71 s in total |
| full 1024 P2 with a 10240 MB cap | ok, peak 8.2–8.3 GB |
| full 1024 P2 with an 8192 MB cap | fails |

Images above `Limits.max_matte_input_pixels` (20 MP) are matted on a copy scaled down to 20 MP, and the alpha is scaled back up with Lanczos.

**Hosting implication (ESTIMATE):** a CPU matte worker needs about 3 GB of RAM per concurrent job with the 512 model, or about 9 GB with 1024. A GPU or hosted run would change this (M8).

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

`kana-lab run --pipelines p2` on the two opaque fixtures (Real-ESRGAN, then print size, then the matte task with the 512 model). **Both items are REVIEW, and both flags point at real defects:**

| Item | Flag | What is wrong |
|---|---|---|
| C1 logo (JPEG) | `MATTE_SOFT_AREA` | The white disc inside the orange ring came out as a blotchy semi-transparent patch. The model cannot tell whether it is a hole or intentional white |
| C2 black-background design | `MATTE_DROPPED_ARTWORK` | At print size (2362 px) the model dropped part of the near-black ring's lower-left edge. The ring is 85% kept (78% fully opaque); the stripes are 100% kept |

So the issue's C2 criterion ("ring and stripes stay opaque") **is met on the source-size fixture** (`test_real_c2_fixture_keeps_near_black_ring_and_stripes`). It is **not fully met in the end-to-end P2 output**, where the loss is flagged REVIEW instead of being silent.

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
4. **Pure-black details on a pure-black background** (the C2 stripes) have exactly the background colour. Like letter counters, the model decides them. The 512 model keeps C2's stripes; the 1024 model drops 78% of them, and that item is flagged because of the dropped disc. **Not flagged by itself.**
5. **Small text on busy backgrounds** is lost by both models (h3). No colour rule applies on a busy background.
6. **White on white:** a white contour touching a white background cannot be recovered by any pixel rule (measured: lost before any rule runs). Supply a transparent PNG.
7. **Enclosed background-coloured areas** (counters vs intentional white) are decided by the model. h8 was correct. On the C1 fixture the white disc inside the ring came out semi-transparent (flagged `MATTE_SOFT_AREA`).
8. **`MATTE_REMOVED_KEPT_AREA` is noisy:** 2 of 2 false alarms on clean text. Calibrate on real artwork before relying on it.
9. **Small 20 MP margin** (256–512 MB of address space).
10. The 512 checkpoint (epoch 216, fp16 weights) is a different training snapshot from the 1024 general model (epoch 244).
11. CI has no weights. The real-model tests (`-m matte`) run locally only.

## 7. Reproduce

```bash
uv sync --locked --extra dev --extra sr --extra matte
uv run kana-lab models fetch birefnet-general-512
uv run kana-lab models fetch birefnet-general
uv run pytest -m matte -q                                   # acceptance + 20 MP memory test
uv run python research/t402_matte_benchmark.py --models birefnet-general-512 birefnet-general --out /tmp/t402
uv run kana-lab run --manifest dataset/fixtures/manifest.yaml --pipelines p2
uv run kana-lab run --manifest dataset/fixtures/manifest.yaml --pipelines p2 --matte-model birefnet-general --mem-limit-mb 10240
```

## 8. Next steps (for the founder to decide)

- Run P2 on a batch of real customer JPGs (local only). Review each REVIEW flag on black and white backgrounds, and record whether each flag was right.
- Then confirm or change the default model. Consider a per-job "near-black on black" option (`restore_dropped`) and a 1024 high-quality option with a separate budget, if the real artwork shows it is worth it.
- Print validation (G1/G2) is separate and has not been done for any matted output.

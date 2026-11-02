# research/

One-off experiments that produced evidence for a decision. They are **not** product code: nothing in
`src/` imports them, CI does not run them, and they are not maintained.

| Script | What it proved | Cited by |
|---|---|---|
| `poc_w1.py` | tifffile can write an extra sample plus Photoshop 8BIM resources (1006/1045/1077); superseded by `kana_engine.tiff.encoder` | `docs/research/tiff_spot_maintop.md` |
| `memtest.py` | Peak memory/time of pyvips, Pillow, tifffile and OpenCV on large images | `docs/research/memory_limits.md` |
| `t402_matte_benchmark.py` | Held-out background-removal benchmark (8 synthetic designs with exact alpha): BiRefNet 512 vs 1024, raw vs `kana_engine.matte` rules, review flags | `docs/research/birefnet_t402.md` |
| `t402_real_review.py` | Local batch review of the experimental background removal on real KANA artwork. It runs the unchanged `p2 --matte` path, verifies that the originals are unchanged, builds an offline review page and summarises the founder's verdicts (no ground-truth IoU) | `docs/research/t402_real_review_protocol.md` |
| `t410_round1_compare.py` | Diagnostic comparison of deterministic extraction (R2) with the current P2 output on the round1 real images: status and refusal reasons, guard verdicts, timings and visual sheets, written to a git-ignored folder (originals only read) | `docs/research/deterministic_extraction.md` |

Rule: a new experiment goes here with a header (date, question, result, citing doc). If it turns into a
feature, it is rewritten under `src/` with tests, and the script is kept or deleted with founder approval.

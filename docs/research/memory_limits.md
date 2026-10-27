# KANA Print AI: memory, limits and queue research notes

Date: 2026-10-26. Researcher: subagent for the architecture audit.
Measurement script: `/tmp/claude-1000/-home-aram-Desktop-KANA-Print-AI/b9a4012c-a530-4466-96cd-c1b78a283e7c/scratchpad/research/memtest.py`.
A small helper probe, `vips_probe.py`, sits in the same directory.

## 0. Environment (dev workstation)

- **Machine:** 12 cores, 30 GB RAM, Linux 7.0, Python 3.14.4.
- **Python 3.14 wheels:** every package installed from wheels on 3.14, so no uv or 3.12 fallback was needed:
  - numpy 2.5.4
  - Pillow 13.0.0
  - opencv-python-headless 5.0.0
  - pyvips 3.2.0 with bundled libvips 8.18.7 (`pyvips[binary]`)
  - tifffile 2026.10.15
  - imagecodecs 2026.10.10
- **venv blocker:** `python3.14 -m venv` failed because the Debian `python3.14-venv` package (ensurepip) is missing. The workaround was `python3.14 -m venv --without-pip` followed by `get-pip.py`. The production Docker image should use the official python image or uv, so this does not affect it.
- **Method:**
  - Each test runs in a fresh child process (`python -I`).
  - Peak RSS is `VmHWM` from `/proc/self/status`, read at the end of the child.
  - **Gotcha:** `ru_maxrss` obtained through `os.wait4()` was *wrong*. Linux carries the parent's high-water mark across fork+exec, so every test reported the parent's 508 MB. Use VmHWM, cgroup `memory.peak`, or `/usr/bin/time -v` on a fresh exec.
- **Data:** all synthetic, with no customer files.
  - 50 MP RGBA PNG: 8660×5774 pixels, gradients plus gaussian noise σ=8, zlib level 1, 212 MB on disk.
  - DTF slice: 6850×11811×5 uint8, which is 22.8"×39.4" at 300 dpi, 80.9 MP, and 404.5 MB uncompressed. Content is CMY gradients plus 0–15 noise, an empty K channel, and a block on the white channel.
  - "Bomb" PNG: 20000×20000 all-zero greyscale, 0.39 MB on disk, 400 MB decoded.
- **Concurrency:** libvips default `VIPS_CONCURRENCY` is 12, which equals the core count.

## 1. Measurements

| Test | What | Wall s | Peak RSS MB | Note |
|---|---|---|---|---|
| baseline | import numpy, PIL, cv2, pyvips, tifffile | 0.16 | 61 | |
| pil_decode | Pillow decode 50 MP RGBA PNG | 0.79 | 211 | ≈ 200 MB pixel buffer plus about 10 MB |
| pil_float32 | Pillow decode, then `astype(float32)/255` | 1.20 | **1941** | final array is 800 MB; the temporary from `/255` doubles it |
| pil_bomb | Pillow `Image.open` on 400 MP zero PNG | 0.05 | 20 | `DecompressionBombError` (limit 178,956,970 px) raised at open, before decode |
| vips_bomb_header | pyvips `new_from_file` of the same PNG | 0.05 | 28 | header only (20000×20000); nothing decoded, so the app must check dimensions itself |
| cv2_blur_erode | cv2 imread, GaussianBlur σ=5, erode 5×5, PNG write (uint8) | 3.19 | 625 | about 3 full-frame buffers |
| cv2_float32_blur | cv2 imread, float32, GaussianBlur | 1.37 | 1778 | |
| vips_seq | pyvips sequential load, gaussblur 5, erode 5×5, pngsave | 0.85 | **121** (57 with VIPS_CONCURRENCY=1) | streaming |
| vips_seq_resize | pyvips sequential load, 2× resize to **200 MP**, tiled deflate BigTIFF | 20.5 | **225** | 200 MP output is 800 MB RGBA uint8, never fully in RAM |
| tf_none | tifffile 5-ch DTF, uncompressed, full numpy array | 1.42 | 497 | 405 MB file; RSS ≈ the array |
| tf_lzw | tifffile 5-ch DTF, LZW through imagecodecs | 1.85 | 498 | 218 MB |
| tf_zlib | tifffile 5-ch DTF, zlib/deflate | 2.70 | 497 | 188 MB |
| tf_tiles_gen | tifffile 5-ch DTF, 512² tiles from a Python generator, zlib, 1 worker | 11.56 | **48** | 200 MB; the full array is never built |
| vips_strip_none | pyvips 5-ch, *synthetic generator pipeline*, strip, uncompressed | 1.07 | 550* | 405 MB |
| vips_strip_lzw | same, LZW | 4.61 | 436* | 140 MB |
| vips_tile_deflate | same, tiled 512, deflate | 13.59 | 409* | 127 MB |
| vips_tile_lzw_big | same, tiled 512, LZW, BigTIFF | 5.55 | 560* | 153 MB |
| vips_conv_tile | pyvips sequential read of the *existing* 5-ch uncompressed TIFF, tiled deflate BigTIFF | 7.21 | **142** (77 with VIPS_CONCURRENCY=1) | 215 MB; interpretation=cmyk, 5 bands preserved |
| vips_conv_strip | pyvips sequential read of the 5-ch LZW TIFF, strip LZW with predictor | 4.90 | **131** | 222 MB |

\* **The synthetic pyvips generator inflates the high rows.** Those numbers come from the generator pipeline (`xyz` plus `gaussnoise` referenced three times plus math), not from TIFF writing. A lazy-mask variant still peaked at 358 MB. The realistic file-to-file conversion rows (`vips_conv_*`) are the numbers to use: 77–142 MB for a 405 MB image.

### Additional checks

- **libvips writes BigTIFF on its own for an uncompressed file over 4 GB.** A test wrote a 70000×62000 uchar image (4.34 GB) without `bigtiff=True`. Its header was `II+\0` (version 43) and tifffile reported `is_bigtiff=True`. Whether this also happens for compressed output is UNVERIFIED, so pass `bigtiff=True` explicitly.
- **tifffile only switches to BigTIFF automatically when data is uncompressed and larger than `2**32 - 2**25` bytes.** This is in the `imwrite` source in tifffile.py:

  ```python
  bigtiff = datasize > 2**32 - 2**25 and not imagej and not truncate and compression in {None, ...}
  ```

  Compressed output that turns out larger than 4 GB will fail or be invalid unless `bigtiff=True` is passed. Recommendation: always pass `bigtiff=True` for gang sheets.

### Takeaways

1. **float32 conversion is the RAM killer.**
   - The naive `a.astype(np.float32)/255` path peaked at about 9.7× the uint8 image (1.94 GB for 50 MP).
   - Use `np.multiply(a, 1/255, out=f, dtype=np.float32)` or `cv2.convertScaleAbs`, or stay in uint8 and process in tiles.
2. **OpenCV whole-image work costs about 3× the image per step** (input, intermediate and output buffers).
3. **libvips sequential streaming is cheap.** It stays at about 60–230 MB regardless of image size, including 200 MP output. It is also the fastest option and is the natural choice for load → resize/erode/blur → save.
4. **tifffile can write without a full array** by using a tile generator: 48 MB peak, but slower because tiles are generated in Python. A full-array tifffile write costs RAM roughly equal to the array.
5. **50 MP fits comfortably on an 8–16 GB server** if the float32 and OpenCV full-frame steps are bounded. **1.2 GB DTF sheets** (6850×35000×5) need streaming or tiled processing; float32 of that sheet is 4.8 GB.

## 2. Memory math

Bytes = W·H·C·bytes-per-sample. MB below means 10^6 bytes.

| Pixels | RGBA uint8 | RGBA float32 | RGB float32 | Notes |
|---|---|---|---|---|
| 20 MP | 80 MB | 320 MB | 240 MB | |
| 50 MP | 200 MB | 800 MB | 600 MB | measured Pillow decode 211 MB; naive float32 path 1.94 GB |
| 192 MP (4× of 12 MP) | 768 MB | 3.07 GB | 2.30 GB (fp16 1.15 GB) | |
| 200 MP | 800 MB | 3.2 GB | 2.4 GB | |
| DTF 6850×35000×5 (239.75 MP) | 1.20 GB (5 ch) | 4.8 GB (5 ch) | | |

### Why a 4× upscale of 12 MP gives 192 MP

The scale applies to *each* axis: 4000×3000 = 12 MP becomes 16000×12000 = 192 MP, which is 16× the pixels. A 2× model gives 4× the pixels.

### Real-ESRGAN tiling

Source: https://github.com/xinntao/Real-ESRGAN/blob/master/realesrgan/utils.py.

- **Tiling only limits activation memory.** `RealESRGANer.tile_process` allocates `self.output = self.img.new_zeros((B, C, H*scale, W*scale))`: the *entire* upscaled output tensor, on the same device as the input (GPU or CPU), as float32 or as fp16 when `half=True`. So for 12 MP RGB at 4×:
  - The output tensor alone is 2.3 GB in fp32 (1.15 GB in fp16).
  - Post-processing to uint8 numpy adds more on the CPU: about a 2.3 GB float copy plus 576 MB uint8.
- **RGBA costs a second pass.** The alpha channel is passed through the model a second time, as a grey-to-RGB pass with the default `alpha_upsampler='realesrgan'`, so RGBA roughly doubles the work.
- **Tile flags.** In `inference_realesrgan.py`, `--tile` defaults to 0 (no tiling), `--tile_pad` to 10 and `--pre_pad` to 0. fp16 is the default unless `--fp32` is passed. On a `RuntimeError` the script prints "If you encounter CUDA out of memory, try to set --tile with a smaller number."
  - Source: https://github.com/xinntao/Real-ESRGAN/blob/master/inference_realesrgan.py
- **Error-handling bug.** When a tile errors, `tile_process` only `print`s it and continues. It may paste a stale tile or hit an unbound variable, so the wrapper must treat errors as job failure.
- **VRAM per tile.** It scales with tile² × feature channels (64) × the 23 RRDB blocks' activations. Community reports put tile 512 at a few GB and tile 256 under about 2 GB in fp16. These figures are UNVERIFIED and must be measured on the target GPU.
- **CPU-only.** RRDBNet ×4 on a 12 MP image is very slow (likely tens of minutes; UNVERIFIED).
- **Recommendation:** write a custom tiler that streams output tiles straight to a libvips or tifffile tiled writer rather than allocating the full output tensor. Otherwise budget at least 4–6 GB RAM per 4× job on 12 MP input.

## 3. Decompression bombs and untrusted input

### Pillow

Sources: `PIL/Image.py::_decompression_bomb_check` (verified in the installed 13.0.0); https://pillow.readthedocs.io/en/stable/reference/Image.html (Image.open warning).

- **Default limit.** `Image.MAX_IMAGE_PIXELS = 89,478,485`, which is about 0.25 × 2^32 / 3 ≈ a 1024 MB 24-bit image.
  - **Above MAX:** `DecompressionBombWarning` (a warning only; make it an error with `warnings.simplefilter('error', Image.DecompressionBombWarning)`).
  - **Above 2×MAX (178,956,970 px):** `DecompressionBombError`.
  - The check runs at `open()` (header), before decode, as measured above. `MAX_IMAGE_PIXELS = None` disables it.
- **Impact for KANA.** 200 MP SR outputs and DTF sheets (240 MP) exceed both thresholds. Set an explicit app-level limit, for example 300 MP, rather than `None`.
- **PNG text chunks:** `PngImagePlugin.MAX_TEXT_CHUNK = 1 MiB`, `MAX_TEXT_MEMORY = 64 MiB` (verified locally). `ImageFile.LOAD_TRUNCATED_IMAGES = False` by default.

### libvips

Verified from the installed 8.18.7 operation introspection.

- **Loader options.** The loaders `pngload`, `tiffload`, `jpegload`, `heifload` and `svgload` take:
  - `fail_on`: `none` (default), `truncated`, `error` or `warning`. **Default `none` means libvips tolerates corrupt or truncated data**, so use `fail_on="error"` for print-critical input.
  - `unlimited` (default False): "Remove all denial of service limits". For SVG it is "Allow SVG of any size". Keep it False. With libspng, the PNG limits include caps on text-chunk counts and sizes. The exact numbers are UNVERIFIED; the SVG 10 MB file limit is UNVERIFIED.
  - `memory`: "Force open via memory".
  - `access`: `random` (default) or `sequential`.
  - `revalidate`.
- **Header without decode.** `new_from_file` reads only the header, as measured (28 MB RSS for a 400 MP PNG). libvips does **not** apply a pixel-count limit by default. The developer checklist says to "check image dimensions first to guard against decompression bombs". Source: https://www.libvips.org/API/current/developer-checklist.html
- **Restrict loaders.** `VIPS_BLOCK_UNTRUSTED` env, or `pyvips.block_untrusted_set(True)` (8.13+), blocks loaders not fuzzed or considered safe, such as ImageMagick/magickload, matload and others. `pyvips.operation_block_set("VipsForeignLoad", True)` then unblocking only `VipsForeignLoadPng`, `Tiff` and `Jpeg` gives an allowlist. Same source.
- **Disc threshold.** Random-access decode of a non-random-access format (for example PNG or JPEG opened with `access=random`) decompresses to memory if the image is under **100 MB** decoded. Above that it goes to a temp file in `TMPDIR`. Change it with `VIPS_DISC_THRESHOLD` (e.g. `500m`) or `--vips-disc-threshold`.
  - Sources: https://www.libvips.org/API/current/how-it-opens-files.html and https://www.libvips.org/API/8.17/func.get_disc_threshold.html
  - **Implication:** a 1.2 GB DTF opened with random access writes a 1.2 GB temp file, so size `/tmp` and make sure it is not RAM-backed tmpfs.
- **Operation cache.** Measured defaults on 8.18.7: `cache_max = 100` ops, `cache_max_mem = 100 MiB`, `cache_max_files = 100`. For a worker processing distinct images, the docs recommend `pyvips.cache_set_max(0)`.
  - Source: https://www.libvips.org/API/8.17/func.cache_set_max_mem.html
- **`VIPS_MAX_MEM` does not exist.** It is not a libvips environment variable (UNVERIFIED; I found no such variable). Cache memory is set via the API, and names like `VIPS_MAX_CACHE_MEM` belong to wrappers such as imagor, not libvips core.
- **Total memory cap.** libvips has no global allocation cap, so use OS limits (below). `VIPS_CONCURRENCY` controls the thread count and roughly scales RSS: 121 → 57 MB at 1 thread in the test above.

### PNG-specific risks

- **Header dimensions.** IHDR allows up to 2^31−1 per side. A tiny zlib stream of zeros can expand to gigabytes: a 0.39 MB file became 400 MB here, and reaching 4 GB+ is trivial.
  - Mitigations: check `w*h*channels*bytes` against a budget before decode, using Pillow's open-time check or pyvips header access.
  - Use sequential or streaming decode.
  - Enforce `RLIMIT_AS` or a cgroup memory cap.
- **Ancillary chunks.** Large or many ancillary chunks (iTXt/zTXt/iCCP, a compressed ICC profile) are a second zip-bomb vector. Pillow caps text at 1 MiB per chunk and 64 MiB total; libvips/libspng apply limits unless `unlimited=True`.
- **APNG** can carry many frames. Load only the first page.

### libtiff: recent memory-safety history

- **CVE-2025-9900** ("write-what-where" or buffer underflow) is in `TIFFReadRGBAImageOriented` with a crafted, abnormally large image height. CVSS 8.8 per Amazon Linux. It is fixed in libtiff **4.7.1** (released 2025-09-18 per reporting; upstream commit 3e0dcf0, issue #704).
  - https://www.wiz.io/vulnerability-database/cve/cve-2025-9900
  - https://openwall.com/lists/oss-security/2025/09/26/3
  - https://alas.aws.amazon.com/AL2/ALAS2-2025-3020.html
  - https://libtiff.gitlab.io/libtiff/releases/v4.7.1.html
- **libtiff 4.7.2** (latest listed; release date UNVERIFIED) fixes a long list of OSS-Fuzz and issue-tracker bugs:
  - out-of-bounds read/write in TIFFAppendToStrip, YCbCr 4:2:0, and PixarLog heap overflow (#824)
  - integer overflow in TIFFReadRGBAImage leading to heap overflow (#787)
  - use-after-free in TIFFGrowStrips
  - excessive allocation in TIFFFillStrip/TIFFFillTile (#831)
  - OJPEG infinite loop
  - IFD loop detection (#788)
  - uninitialised JPEG buffer disclosure (#826, #892)
  - Source: https://libtiff.gitlab.io/libtiff/releases/v4.7.2.html
- **Older:**
  - CVE-2023-52356 (TIFFReadRGBATileExt heap overflow or DoS)
  - CVE-2023-6228 (tiffcp heap overflow)
  - CVE-2023-25433, CVE-2022-48281 and CVE-2022-3570 (tiffcrop heap overflows)
  - Many of these are in the CLI *tools* (tiffcp, tiffcrop), not the library, but library bugs like the RGBA ones are real. Source: https://advisories.gitlab.com/pkg/conan/libtiff
- **Takeaways.**
  - TIFF is the highest-risk input format. The bundled libvips wheel ships its own libtiff, Pillow wheels bundle libtiff, and imagecodecs bundles its own.
  - **Pin and track wheel versions.** Rebuild the image on CVE releases and run `pip-audit`, or Trivy/Grype on the container.

### Mitigations: defence in depth

1. **Validate before decoding.**
   - Check magic bytes, an allowlist of formats, and file-size caps.
   - Check header dimensions, page count, bands and bit depth against a pixel budget, for example 300 MP and less than X GB decoded.
   - Reject multi-page or odd photometrics unless expected.
2. **Decode in a separate, disposable process**, one job per process, or `max_tasks_per_child=1`. A crash, segfault or leak then kills only that job. `concurrent.futures` raises `BrokenProcessPool` if a worker dies (https://docs.python.org/3/library/concurrent.futures.html).
3. **Set resource limits in the child:**
   - `resource.setrlimit(RLIMIT_AS, …)`, which caps virtual memory; numpy/OpenBLAS and thread arenas inflate VSZ, so leave headroom or prefer a cgroup memory limit.
   - `RLIMIT_CPU`, `RLIMIT_FSIZE` (caps output or temp file size) and `RLIMIT_NOFILE`.
   - Plus a wall-clock timeout from the parent.
4. **Contain the job.**
   - Container or cgroup v2: `memory.max`, `memory.swap.max=0`, `pids.max`, `cpu.max`. For example, `docker run --memory 6g --memory-swap 6g --pids-limit 256 --read-only --network none --cap-drop ALL --security-opt no-new-privileges`, or a systemd `MemoryMax=`.
   - The OOM killer then kills the worker, not the host. Read `memory.peak` for accounting.
5. **Sandbox (optional, higher assurance):** a seccomp profile, gVisor (`runsc`), nsjail or bubblewrap. Keep the decoder process with no network and a read-only FS except the job directory.
6. **libvips settings:**
   - `block_untrusted_set(True)` plus an allowlist of loaders
   - `fail_on="error"` (or "warning" for strictness)
   - `access="sequential"` where possible
   - `cache_set_max(0)`
   - `VIPS_CONCURRENCY` sized per worker
   - `TMPDIR` on a sized disk
7. **Pillow:** keep `MAX_IMAGE_PIXELS` set to an explicit number and turn the warning into an error.

## 4. BigTIFF

- **The 4 GB limit.** Classic TIFF uses 32-bit offsets, which caps files at 4 GiB. BigTIFF changes the header version from 42 to 43, makes offsets 64-bit, uses 20-byte IFD entries, and adds LONG8/SLONG8/IFD8 types. Extensions are `.tif`, `.tf8` or `.btf`. Source: https://libtiff.gitlab.io/libtiff/specification/bigtiff.html
- **libtiff support.** libtiff ≥ 4.0 (2011) supports BigTIFF: write it with the open mode `"w8"`. This is from knowledge and the version is UNVERIFIED on that page.
- **tifffile.** `imwrite(..., bigtiff=True)` writes BigTIFF. The automatic switch applies only to uncompressed data above 4 GiB − 32 MiB, as verified in the source above, so set it explicitly for compressed output.
- **libvips.** `tiffsave(bigtiff=True)` is documented as "attempt to write a bigtiff". Uncompressed output over 4 GB switched automatically in the test (8.18.7). tiffload reads BigTIFF.
  - Source: https://www.libvips.org/API/current/method.Image.tiffsave.html
  - Defaults: strips, 128×128 tiles when `tile=True`, compression none, predictor horizontal for lzw, deflate and zstd.
- **Impact for KANA.** A 6850×35000×5 uncompressed sheet is 1.2 GB, which is under 4 GB, so classic TIFF works. 16-bit, alpha-plus-spot, or wider sheets cross 4 GB fast.
  - **Recommendation:** always write BigTIFF for intermediates.
  - Check that the downstream RIP (e.g. the DTF RIP software) reads BigTIFF. Many RIPs do, but some older ones don't (UNVERIFIED; check per RIP).
  - Use classic TIFF with LZW or deflate for the delivered file if the RIP requires it.
- **5-channel CMYK+spot.** Both tifffile (`photometric='separated'`, `extrasamples=[0]`) and libvips (5-band `interpretation=cmyk`) round-tripped the 5 bands in the tests.
  - How a given RIP interprets the 5th channel (ExtraSample vs InkSet/InkNames) is RIP-specific (UNVERIFIED).
  - Note: tifffile 2026.10.15 `imwrite` does not accept an `inkset=` keyword. Use `extratags` for InkSet (332) and InkNames (333) if needed.

## 5. Job queue options for Phase 1

| Option | Infra | Pros | Cons |
|---|---|---|---|
| **Local `ProcessPoolExecutor` / `multiprocessing` + SQLite or a jobs table** | none | Simplest; fits a single server. 3.11+ `max_tasks_per_child` (recycle after N jobs; uses spawn). 3.14 adds `terminate_workers()` / `kill_workers()`, and the default start method is no longer fork on Linux. `BrokenProcessPool` on a crashed worker. | Not durable: an in-flight job is lost on restart unless state is kept in a DB. Single host. Retries, timeouts and visibility are DIY. Per-task memory limits need a custom child (`setrlimit` in an initializer). |
| **RQ** (https://python-rq.org/docs/) | Redis ≥5 / Valkey ≥7.2 | Very simple. `job_timeout`, retries, `depends_on`. Its work-horse model forks a process per job (fork required; UNVERIFIED on the page fetched), which isolates crashes. | Needs Redis. Linux/WSL only. Result TTL is 500 s by default. Less featureful scheduling. |
| **Celery** (https://docs.celeryq.dev/en/stable/userguide/optimizing.html) | RabbitMQ or Redis | Mature. `worker_max_memory_per_child`, `worker_max_tasks_per_child`, `acks_late` + `prefetch_multiplier=1` for long jobs. | Heavy config surface. Long tasks need `acks_late` and idempotency. Redis visibility-timeout pitfalls with very long tasks (UNVERIFIED detail). Overkill for Phase 1. |
| **BullMQ** (https://docs.bullmq.io/python/introduction) | Redis | Good if the API/back office is Node. A Python package `bullmq` (asyncio) exists with Flows, schedulers and rate limits. | Python port is a subset of Node features. asyncio-based, so CPU-heavy image work still needs a process boundary. |
| **Procrastinate** (https://procrastinate.readthedocs.io/en/stable/) | PostgreSQL ≥13, Python ≥3.10 | Postgres-only and transactional with the app DB: enqueue in the same transaction as the order row. Retries, locks, queueing locks, periodic tasks, priorities, cancellation, sync and async. Uses LISTEN/NOTIFY for wake-up and `SELECT … FOR UPDATE` row locks (https://procrastinate.readthedocs.io/en/stable/discussions.html). | Throughput lower than Redis (irrelevant at print-shop volume). You still wrap CPU work in a subprocess for isolation and memory limits. |
| **pg-boss** (https://github.com/timgit/pg-boss), **graphile-worker** (https://github.com/graphile/worker) | PostgreSQL | Mature Postgres queues using `SKIP LOCKED`. | **Node.js libraries**: only relevant if the orchestrator is Node. Python workers would have to poll the tables or be called by a Node worker. |

### Recommendation for Phase 1

- If the stack already has Postgres, use **Procrastinate**, or a minimal hand-rolled `jobs` table with `SELECT … FOR UPDATE SKIP LOCKED`.
- Each job runs in a **fresh subprocess** (`subprocess.run([python, -I, worker.py, job_id])`) with a cgroup or `setrlimit` memory cap, wall timeout and `max 1–2` concurrent heavy jobs on an 8–16 GB box.
- This gives durability, retries and crash isolation without Redis.
- If no Postgres exists, use a local process pool plus a SQLite jobs table.
- Move to Celery or RQ only when there are multiple worker hosts.

## 6. Sizing guidance (8–16 GB server)

- **Rule of thumb per heavy job:**
  - libvips streaming: about 0.1–0.3 GB.
  - OpenCV/numpy full-frame uint8 at 50 MP: about 0.6–1 GB.
  - Float32 full-frame at 50 MP: about 2 GB.
  - 4× SR of 12 MP with stock Real-ESRGAN: 4–6 GB+ (estimate).
  - DTF 1.2 GB sheet: stream with libvips; never float32 full-frame (4.8 GB plus temporaries).
- **Concurrency:** on 8 GB, run 1 SR job or 2–3 normal jobs concurrently. On 16 GB, run 1 SR job plus 2 normal, or about 4 normal.
- **Enforce it** with a semaphore or queue concurrency per job class, not only total workers.

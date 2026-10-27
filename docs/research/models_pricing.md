# KANA Print AI — Models, Licenses & Pricing Research
Access date for all sources: 2026-10-26. Tags: VERIFIED (seen on an official page, repo or LICENSE today) / UNVERIFIED (could not confirm, third-party only) / STALE? (source older than ~6 months).
Compiled from 4 parallel research passes. Sections: 1) Super-resolution + quality metrics, 2) Background removal + vectorization, 3) Generative editing + Armenian OCR, 4) Hosting/GPU pricing.

## Key license traps (summary)
- NON-COMMERCIAL: SUPIR/HYPIR (SupPixel, explicitly bans paid server use); StableSR, InvSR, CodeFormer (S-Lab); DiT4SR (Pi-Lab); BRIA RMBG-1.4/2.0 weights (CC BY-NC); MatAnyone (S-Lab); ZIM (CC BY-NC); FLUX.1 [dev]/Kontext [dev]/FLUX.2 [dev]/[klein] 9B (BFL NC: outputs OK, serving paying users not OK); pyiqa toolbox (PolyForm Noncommercial); OmniSVG 1.0 (Qwen research base); Calfa Armenian OCR (CC BY-NC); Flux-dev-based upscalers (LucidFlux, jasperai ControlNet upscaler).
- DEFAULT-CHANGE TRAP: rembg now defaults to BRIA RMBG-2.0 (NC) — always pin `-m birefnet-general`/`isnet-*`/`u2net`.
- COPYLEFT: potrace/autotrace GPL-2 (OK server-side; not for on-prem/desktop distribution without Icosasoft commercial license); APISR GPL-3; Clarity Upscaler repo AGPL-3 (+ 4x-UltraSharp reportedly CC BY-NC-SA, UNVERIFIED).
- CUSTOM: SAM 3/3.1 "SAM License" (commercial OK, but sanctions/trade clauses, gated); DINOv3 custom gated (DINOv2 is Apache-2.0).
- DEPRECATIONS: gpt-image-1 shut down 2026-10-23; gpt-image-1-mini removal 2026-12-01; Gemini 2.5 Flash Image shut down 2026-10-02; remove.bg API migrates to Leonardo.Ai 2026-12-01; Hetzner GEX44/GEX130 delisted (GEX45/GEX63/GEX131 now).
- CLEAN: Real-ESRGAN (BSD-3), SwinIR/HAT/DAT (Apache-2.0), DRCT (MIT), SeedVR2 (Apache-2.0), BiRefNet (MIT), SAM 2.1 (Apache-2.0), VTracer (MIT), isnet-anime (Apache), LPIPS (BSD-2), DISTS (MIT), DINOv2 (Apache-2.0), Qwen-Image-Edit-2511 (Apache-2.0), FLUX.2 [klein] 4B (Apache-2.0), Tesseract hye (Apache-2.0).

---

<!-- source: parts/part1_sr_metrics.md -->
# Part 1 — Super-resolution / restoration + fidelity metrics (KANA Print AI)

Access date for every source below: **2026-10-26**.
Confidence tags: **VERIFIED** = seen on official page/repo LICENSE today; **UNVERIFIED** = third-party or could not load the official page; **STALE?** = may have changed / source undated or older.

Method: code licenses read from the GitHub API (`api.github.com/repos/OWNER/REPO/license`) and, for every non-SPDX ("NOASSERTION") license, the raw LICENSE text from `raw.githubusercontent.com`. Weight licenses read from the Hugging Face model API (`huggingface.co/api/models/...`) where weights live on HF. Prices from official pricing/docs pages where they rendered.

> Not legal advice. "Commercial OK" = permissive license text allows commercial use; still keep attribution/NOTICE files and check any base model the weights were fine-tuned from.

---

## A1. Open-source SR / restoration models

| Name | Type | Code license / commercial use | Weights license (if different) | Risk notes for DTF (logos, Armenian/Cyrillic/Latin text, anime, photos) | Source URL | Confidence |
|---|---|---|---|---|---|---|
| **Real-ESRGAN** (RealESRGAN_x4plus, **x4plus_anime_6B**, realesr-general-x4v3) | GAN, fidelity-leaning | **BSD-3-Clause** — commercial OK | Weights released in the same repo's GitHub Releases, no separate license → treated as BSD-3 | Fast, cheap, deterministic. Over-smooths fine strokes, can "paint" and wobble thin glyphs, creates waxy texture on photos. anime_6B is very good for flat-color art/logos. Low hallucination of *new content*, but can merge or deform small letters. | https://github.com/xinntao/Real-ESRGAN/blob/master/LICENSE | VERIFIED |
| **BasicSR** (training/inference framework under most of these) | library | **Apache-2.0** — commercial OK | — | Repo moved from xinntao → XPixelGroup | https://github.com/XPixelGroup/BasicSR/blob/master/LICENSE.txt | VERIFIED |
| **SwinIR** | Transformer, fidelity (has PSNR and "real-world GAN" variants) | **Apache-2.0** — commercial OK | Weights are GitHub release assets, under the same license | PSNR models are very faithful but soft. Real-SR GAN variants behave like Real-ESRGAN. Slow at high resolution. | https://github.com/JingyunLiang/SwinIR | VERIFIED |
| **HAT** (Hybrid Attention Transformer, incl. Real_HAT_GAN) | Transformer, fidelity | **Apache-2.0** — commercial OK | Weights on Google Drive/HF, linked from the README; no separate license | Top PSNR on classic benchmarks. Heavy VRAM. The GAN variant is good on real-world input. | https://github.com/XPixelGroup/HAT | VERIFIED |
| **DAT** (Dual Aggregation Transformer) | Transformer, fidelity | **Apache-2.0** — commercial OK | same | Lighter than HAT. Bicubic-trained models need a degradation-aware variant for JPEG/messenger images. | https://github.com/zhengchen1999/DAT | VERIFIED |
| **DRCT** | Transformer, fidelity | **MIT** — commercial OK | same | Similar class to HAT. Real-world variant available. | https://github.com/ming053l/DRCT | VERIFIED |
| **APISR** | GAN, anime-specific | **GPL-3.0** — commercial use allowed, but copyleft: modified code you *distribute* must be released under GPL. Running it only on your own server (SaaS) does not trigger GPL source disclosure. | Weights in the same repo's GitHub Releases | Excellent for anime/cartoon line art and compression artifacts. GPL is a mild trap only if you ship a desktop/on-prem build. | https://github.com/Kiteretsu77/APISR | VERIFIED |
| **SUPIR** | Diffusion (SDXL-based), generative | **TRAP: custom "SUPIR Software License Agreement" (SupPixel Pty Ltd)**. Code and proprietary weights are **non-commercial only**. The license names "deploying on a server to provide a service for a fee" and "processing images intended for sale" as commercial use. A commercial license is required (jinjin.gu@suppixel.ai). | Proprietary weights, non-commercial. SDXL base: CreativeML OpenRAIL++-M. | **Strongly hallucinates** texture and text. Changes letterforms and invents detail. Unsuitable for logos/text even if licensed. | https://github.com/Fanghua-Yu/SUPIR/blob/master/LICENSE | VERIFIED |
| **HYPIR** (XPixelGroup / SupPixel, 2025) | Diffusion-prior one-step restoration | **TRAP: same SupPixel custom license as SUPIR**, non-commercial | same | Generative | https://github.com/XPixelGroup/HYPIR/blob/main/LICENSE | VERIFIED |
| **StableSR** | Diffusion (SD 2.1-based) | **TRAP: S-Lab License 1.0**, use and redistribution for **non-commercial purpose only**; contact the authors for commercial use | Weights under the same S-Lab terms | Generative; hallucination risk | https://github.com/IceClear/StableSR/blob/main/LICENSE.txt | VERIFIED |
| **InvSR** (2025, diffusion inversion SR) | Diffusion (SD-Turbo), 1–5 steps | **TRAP: S-Lab License 1.0**, non-commercial | same; SD-Turbo base also has a non-commercial / Stability community license | Generative | https://github.com/zsyOAOA/InvSR/blob/master/LICENSE | VERIFIED |
| **DiT4SR** (2025) | Diffusion Transformer (SD3-based) | **TRAP: "Pi-Lab License 1.0"**, same wording as S-Lab, non-commercial | SD3 base: Stability license | Generative | https://github.com/Adam-duan/DiT4SR/blob/main/LICENSE | VERIFIED |
| **CodeFormer** (face restoration) | Transformer + codebook (faces) | **TRAP: S-Lab License 1.0**, non-commercial | same | Commonly bundled in "AI enhance" pipelines. Avoid it, or license it. | https://github.com/sczhou/CodeFormer/blob/master/LICENSE | VERIFIED |
| **GFPGAN** (face restoration) | GAN (faces) | **Apache-2.0** with listed third-party components (some e.g. StyleGAN2 CUDA ops are NVIDIA-licensed) | — | Changes facial identity. Use only on small faces in photos; opt-in. | https://github.com/TencentARC/GFPGAN/blob/master/LICENSE | VERIFIED |
| **OSEDiff** (one-step diffusion SR) | Diffusion (SD 2.1 + LoRA), 1 step | **Apache-2.0** (file named `LICENCE`) | SD 2.1 base: CreativeML OpenRAIL++-M (commercial OK with use restrictions) | Generative but fairly faithful for diffusion. Still risky on text. | https://github.com/cswry/OSEDiff | VERIFIED |
| **SeeSR** | Diffusion (SD 2.1) | Apache-2.0 | SD 2.1 OpenRAIL++ | Semantic-prompted; can invent things | https://github.com/cswry/SeeSR | VERIFIED |
| **DiffBIR** | Diffusion restoration | Apache-2.0 | SD 2.1 OpenRAIL++ | Generative | https://github.com/XPixelGroup/DiffBIR | VERIFIED |
| **S3Diff** | One-step diffusion (SD-Turbo) | Apache-2.0 | **SD-Turbo base is non-commercial / Stability community license**: check before use | Generative | https://github.com/ArcticHare105/S3Diff | VERIFIED (code) / UNVERIFIED (base terms) |
| **TSD-SR** | One-step diffusion (SD3) | Apache-2.0 | SD3-medium base: Stability Community License (free under $1M revenue, as last known) | Generative | https://github.com/Microtreei/TSD-SR | VERIFIED (code) / STALE? (SD3 terms) |
| **DreamClear** | DiT restoration (PixArt-based) | Apache-2.0 | PixArt-α base: OpenRAIL++-style | Generative, heavy | https://github.com/shallowdream204/DreamClear | VERIFIED |
| **SeedVR2** (ByteDance-Seed, 2025; one-step video/image restoration, 3B & 7B) | Diffusion Transformer, one-step | **Apache-2.0** | **HF weights `ByteDance-Seed/SeedVR2-3B` and `-7B` tagged apache-2.0**. Community ComfyUI node (numz) is Apache-2.0. | The strongest *commercially clean* generative upscaler found. Heavy (needs a big GPU). Like all generative models, it can alter tiny text. Restrict it to photos and textures, or mask text regions. | https://github.com/ByteDance-Seed/SeedVR ; https://huggingface.co/ByteDance-Seed/SeedVR2-3B | VERIFIED |
| **Chain-of-Zoom** | Extreme-zoom framework | MIT | Depends on the backbone SR and VLM used | Research-grade | https://github.com/bryanswkim/Chain-of-Zoom | VERIFIED |
| **LucidFlux** (2025, FLUX-based universal restoration) | Diffusion (FLUX.1-dev) | **TRAP: repo LICENSE is the FLUX.1 [dev] Non-Commercial License v1.1.1** | FLUX.1-dev weights are non-commercial | Generative | https://github.com/W2GenAI-Lab/LucidFlux/blob/main/LICENSE | VERIFIED |
| **Flux.1-dev ControlNet Upscaler** (jasperai) and other "flux upscalers" | Diffusion ControlNet | — | **TRAP: HF license = `flux-1-dev-non-commercial-license`**. Commercial use needs a BFL commercial license or hosted BFL/partner API. | Generative; hallucination | https://huggingface.co/jasperai/Flux.1-dev-Controlnet-Upscaler | VERIFIED |
| **Clarity Upscaler** (open-source cog repo) | SD1.5 MultiDiffusion + ControlNet tile, generative | **AGPL-3.0**. Commercial use is allowed, but if you modify it and expose it as a network service you must offer users the source. | Pipeline uses Juggernaut-Reborn (SD1.5, CreativeML OpenRAIL-M) plus **4x-UltraSharp**, which is widely reported as **CC BY-NC-SA 4.0** (non-commercial) | Highly creative. Repaints text and faces. README: Flux upscaling is now "only via my app and API". | https://github.com/philz1337x/clarity-upscaler | VERIFIED (AGPL) / UNVERIFIED (UltraSharp NC) |
| **Community ESRGAN/Compact models** (OpenModelDB, e.g. 4x-UltraSharp, Phhofm models) | GAN | Per model: many are CC BY-NC-SA, some CC0/CC-BY | — | Check each model card. Do not bulk-download from OpenModelDB without a license filter. | https://openmodeldb.info | UNVERIFIED (per model) |
| **spandrel** (model loader used by ComfyUI/chaiNNer) | library | MIT (as last known) | — | Note: spandrel's "extra" package contains non-commercial architectures | https://github.com/chaiNNer-org/spandrel | UNVERIFIED (GitHub API rate-limited today) |

### Note on Stable Diffusion base models
Every diffusion SR model inherits its base model's license: SD 1.5 (CreativeML OpenRAIL-M), SD 2.1 (OpenRAIL++-M) and SDXL (OpenRAIL++-M) allow commercial use with use-based restrictions. **SD-Turbo / SDXL-Turbo and FLUX.1-dev do not, without a paid license.** SD3/3.5 use the Stability Community License (revenue threshold). Tag: **STALE?** Re-verify on the respective HF model cards before shipping.

---

## A2. Hosted upscale APIs (official prices)

| Service | Mode | Official price (as seen) | Fidelity / risk | Source URL | Confidence |
|---|---|---|---|---|---|
| **Recraft — Crisp upscale** | Fidelity (non-generative-ish) | **$0.004 / request** (4 API units; $1 = 1,000 units) | Good cheap baseline for graphics | https://www.recraft.ai/docs/api-reference/pricing | VERIFIED |
| **Recraft — Creative upscale** | Generative | **$0.25 / request** (250 units) | Hallucinates detail | same | VERIFIED |
| Recraft — Vectorize | Raster→SVG | **$0.01 / request** | Very relevant for logos (separate topic) | same | VERIFIED |
| Recraft — Remove background | — | $0.01 / request | — | same | VERIFIED |
| Recraft — Enhance details (V4.1 Pro) | Generative | $0.21 / request | — | same | VERIFIED |
| **Topaz Labs Enhance API** (Gigapixel = "Precision Upscale", Wonder = "Generative", Bloom = "Creative") | Precision = fidelity GAN; Wonder/Bloom = generative | Website plans: **Starter $0.12/credit (pay-per-use, "coming soon")**, **Developer $50/mo = 500 credits ($0.10)**, **Scale $240/mo = 3,000 credits ($0.08)**, Enterprise custom. Developer docs list output MP per credit: **Precision/Gigapixel 24 MP, Generative/Wonder 4 MP, Creative/Bloom 2 MP**, Sharpen GAN 24 MP, Denoise 24 MP. Billing is on output resolution. → A 24 MP precision upscale costs about $0.08–0.12. | Precision (Gigapixel) is the strongest commercial *fidelity* option. Generative modes alter text. | https://www.topazlabs.com/enhance-api ; https://developer.topazlabs.com/getting-started/pricing | VERIFIED (both pages read today). The website's "up to 24 MP = 1 credit … 512 MP = 16 credits" ladder differs slightly from the docs' linear per-MP model → treat the exact credit math as UNVERIFIED and use the official credit calculator. |
| **Magnific API — Creative upscaler** | Generative | Priced by output area. Official doc examples: 640×480→2× **€0.10**, →4× **€0.20**, →8× **€0.50**; 1280×720→2× €0.10, →4× €0.40; 1920×1080→2× (4K) **€0.20** | Strong hallucination by design ("creativity" slider). Bad for text/logos. | https://docs.magnific.com/api-reference/image-upscaler-creative/image-upscaler | VERIFIED |
| **Magnific API — Precision / Precision V2** | Fidelity ("without hallucinations", per docs) | Official page did not show a price. Third parties report the same area-based scale (1080p→4K ≈ €0.20). Freepik rebranded to Magnific in April 2026. | Recommended Magnific mode for print | https://docs.magnific.com/api-reference/image-upscaler-precision-v2 ; https://www.myarchitectai.com/blog/magnific-ai-pricing | UNVERIFIED (price) |
| **Clarity AI (clarityai.co) API** | Generative (SD/Flux-based; "Crystal" for portraits) | Official pricing page did not render. Third-party hosts: fal.ai Clarity Upscaler **~$0.03/MP**; fal Crystal Upscaler ~$0.016/MP; Segmind Crystal from $0.0625 (≤4 MP) | High hallucination; repaints text | https://clarityai.co/api ; https://fal.ai/models/fal-ai/clarity-upscaler/llms.txt ; https://www.segmind.com/models/clarityai-crystal-upscaler/pricing | UNVERIFIED |
| **Ideogram — Upscale API** | Generative (up to 2×) | Official API pricing tab (ideogram.ai/pricing/?pricing_tab=api) loads prices dynamically and did not render. The page shows "1¢ per credit" pay-as-you-go and a default limit of 10 in-flight requests. Third parties (fal.ai, MindStudio) list **$0.06/image**. | Generative; re-renders text (Ideogram is good at text, but it may *re-spell* or restyle it) | https://ideogram.ai/pricing/?pricing_tab=api ; https://fal.ai/models/fal-ai/ideogram/upscale/llms.txt | UNVERIFIED |

---

## A3. Hallucination / text-damage taxonomy (for routing)

| Class | Examples | Text and logo safety | Use in KANA |
|---|---|---|---|
| Deterministic classic | Lanczos/bicubic, potrace/vectorization | Safe; no new content | Always-available fallback; vector route for logos |
| Fidelity CNN/GAN | Real-ESRGAN, anime_6B, APISR, Topaz Precision, Recraft Crisp, Magnific Precision | Mostly safe. Risk of stroke thinning or merging and ringing on small glyphs. | **Default route** for logos, typography, anime |
| Fidelity transformer (PSNR) | SwinIR, HAT, DAT, DRCT | Safest neural option; soft output | Text-heavy art when the input is not heavily degraded |
| One-step diffusion | OSEDiff, SeedVR2, TSD-SR, S3Diff, InvSR | Moderate hallucination. Can "redraw" small Armenian or Cyrillic glyphs as Latin-like shapes. | Photos/textures only; mask text regions |
| Multi-step diffusion / creative | SUPIR, StableSR, Clarity, Magnific Creative, Topaz Bloom/Wonder, Recraft Creative, Flux upscalers | **High.** Invents textures and changes letterforms, faces and logos. | Opt-in "creative" mode only, with a fidelity gate (Part B) and customer approval |

Armenian script is under-represented in diffusion training data, so generative models are likely to "normalize" Armenian glyphs toward Latin/Cyrillic shapes. This is an inference from the training-data argument, not something measured. Treat any generative pass over Armenian text as needing an OCR diff check.

---

## B. Fidelity / quality metrics (input vs output)

| Name | Type | License / commercial use | Fit for KANA's input→output fidelity check | Source URL | Confidence |
|---|---|---|---|---|---|
| **PSNR / SSIM / MS-SSIM** | Full-reference pixel/structural | Algorithms are free. Implementations: scikit-image (BSD-3), OpenCV (Apache-2.0), torchmetrics (Apache-2.0). | Compute on the **output downscaled back to input size** (or the input upscaled bicubically). Catches gross color shift and geometry change. Blind to perceptual quality; penalizes legitimate denoising. Use as a guardrail, not a quality score. | https://scikit-image.org ; https://github.com/Lightning-AI/torchmetrics | UNVERIFIED (licenses well known; not re-fetched today) |
| **LPIPS** (richzhang/PerceptualSimilarity; `lpips` pip) | Learned perceptual FR | **BSD-2-Clause**, commercial OK. AlexNet/VGG backbones from torchvision (BSD). | Good for "did the content change?" on the downscaled output vs the input. Weak on thin text. | https://github.com/richzhang/PerceptualSimilarity | VERIFIED |
| **DISTS** | Learned perceptual FR, texture-tolerant | **MIT**, commercial OK | Tolerates texture resampling, so it penalizes legitimate sharpening less than LPIPS. Good complement. | https://github.com/dingkeyan93/DISTS | VERIFIED |
| **DINOv2** (embedding cosine similarity) | Semantic FR | **Apache-2.0** (code repo and HF weights e.g. facebook/dinov2-base) — commercial OK | Coarse semantic drift check (e.g. a face or object swapped). Insensitive to letter-level changes. | https://github.com/facebookresearch/dinov2 ; https://huggingface.co/facebook/dinov2-base | VERIFIED |
| **DINOv3** (Meta, 2025) | Semantic | **Custom "DINOv3 License"**, gated on HF. Not Apache. Review the terms before commercial use. | Same role as DINOv2. Stick with DINOv2 unless the license is reviewed. | https://ai.meta.com/resources/models-and-libraries/dinov3-license | VERIFIED (custom/gated); terms not reviewed |
| **pyiqa / IQA-PyTorch** (chaofengc) | Toolbox of ~100 FR/NR metrics (LPIPS, DISTS, MUSIQ, CLIP-IQA, TOPIQ, NIQE…) | **TRAP: PolyForm Noncommercial 1.0.0**, plus the NTU S-Lab License for applicable components. The **entire toolbox** is non-commercial, not just some parts. | Fine for offline R&D benchmarking. **Do not ship it in production** without permission. Use the standalone originals instead (lpips BSD-2, DISTS MIT, torchmetrics, skimage). Re-check individual NR metrics (MUSIQ, MANIQA, TOPIQ…) against their original repos. | https://github.com/chaofengc/IQA-PyTorch/blob/main/LICENSE (README "License" section) | VERIFIED |
| **OCR text check: PaddleOCR** | OCR (det+rec), multilingual | **Apache-2.0** | Run OCR on input and output and compare strings (CER/Levenshtein) plus box IoU. Armenian support in PaddleOCR rec models is not confirmed; check. Cyrillic and Latin are supported. | https://github.com/PaddlePaddle/PaddleOCR | VERIFIED (license) / UNVERIFIED (Armenian) |
| **OCR: Tesseract** | OCR | Apache-2.0 (as last known) | **Has an Armenian (`hye`) traineddata** plus rus and eng. Probably the most practical Armenian OCR for a diff check. Weak on stylized logos. | https://github.com/tesseract-ocr/tesseract ; https://github.com/tesseract-ocr/tessdata | UNVERIFIED (GitHub API rate-limited today) |
| **OCR: EasyOCR** | OCR | **Apache-2.0** | Cyrillic and Latin supported. Armenian not in the supported language list as last known. | https://github.com/JaidedAI/EasyOCR | VERIFIED (license) / UNVERIFIED (Armenian) |
| **OCR: docTR** | OCR | Apache-2.0 (as last known) | Latin-focused | https://github.com/mindee/doctr | UNVERIFIED |
| **Edge/structure checks** (Canny/Sobel edge-map IoU, connected-component counts, palette ΔE2000) | Classical | OpenCV Apache-2.0 / scikit-image BSD | Cheap and very relevant for logos and DTF: check that glyph counts are preserved, no holes or bridges appear, and the colour palette stays within ΔE tolerance | — | — |

### Recommended fidelity gate (sketch)
1. Downscale the output to input resolution (area or Lanczos). Compute **SSIM** (luma) + **LPIPS** + **DISTS** vs the input. Set thresholds per route (fidelity routes strict, creative routes loose).
2. **OCR diff**: Tesseract `hye+rus+eng` (and/or PaddleOCR) on the input (2× bicubic) vs the output. Flag any CER increase or changed tokens. On fail, fall back to the fidelity route or the vector route.
3. **Structure**: connected-component count and edge IoU on binarized text/logo masks. **ΔE2000** palette drift.
4. **DINOv2** cosine similarity as a coarse semantic-drift alarm for photos.
5. Keep pyiqa for internal benchmarking only, if at all.

---

## Top picks (commercially clean as of 2026-10-26)
- **Default fidelity route (self-host):** Real-ESRGAN x4plus / **anime_6B** (BSD-3) and **HAT/DAT/SwinIR/DRCT** (Apache/MIT). APISR (GPL-3) is fine for SaaS anime.
- **Generative photo route (self-host):** **SeedVR2** (Apache-2.0 code + weights). OSEDiff (Apache + SD2.1 OpenRAIL++) as a lighter alternative.
- **Hosted:** **Recraft Crisp $0.004** (cheapest baseline) and Recraft Vectorize $0.01; **Topaz Precision** (~$0.08–0.12/credit, 24 MP/credit) for premium fidelity; Magnific Precision (€-priced, area-based) as an alternative.
- **Metrics:** lpips (BSD-2), DISTS (MIT), DINOv2 (Apache-2.0), skimage/torchmetrics SSIM/PSNR, Tesseract `hye` OCR diff.

## License traps (do not ship without a commercial agreement)
SUPIR and HYPIR (SupPixel; NC; SaaS use explicitly named as commercial) · StableSR, InvSR, CodeFormer (S-Lab NC) · DiT4SR (Pi-Lab NC) · LucidFlux and any FLUX.1-dev upscaler (BFL NC) · SD-Turbo-based models (S3Diff, InvSR) · **pyiqa (PolyForm Noncommercial, whole toolbox)** · 4x-UltraSharp and many OpenModelDB models (CC BY-NC-SA) · Clarity open-source (AGPL + NC sub-models) · DINOv3 (custom gated license).

---

<!-- source: parts/part2_bg_vector.md -->
# Part 2 — Background removal / matting / segmentation & Vectorization (KANA Print AI)

Access date for all sources: **2026-10-26**. Confidence tags: **VERIFIED** = seen on the official page/repo/HF API today. **UNVERIFIED** = third-party source or inference. **STALE?** = source older than ~6 months.
GitHub licenses were checked via `api.github.com/repos/<repo>` (SPDX field) or raw `LICENSE` files. Hugging Face licenses were checked via `huggingface.co/api/models/<id>` (license tags and cardData).

> General rule: the **code** license and the **weights** license are separate. Many repos are MIT/Apache, but their weights, base model or training data come with NC/custom terms. KANA is a commercial SaaS, so every self-hosted model needs a weights license that allows commercial use.

---

## A. Background removal / matting / segmentation

### A1. Self-hosted models

| Name | Type | License / commercial use | Hosted API & official price | Risk notes | Source URL | Confidence |
|---|---|---|---|---|---|---|
| **BiRefNet** (ZhengPeng7) | Dichotomous segmentation / BG removal; variants General, Lite, Lite-2K, HR, **HR-matting**, Matting, Portrait, Dynamic (256–2304px) | Code **MIT** (GitHub SPDX). HF weights `ZhengPeng7/BiRefNet` and `BiRefNet_HR-matting` are tagged **license:mit** and are not gated → commercial use OK | fal.ai `fal-ai/birefnet/v2` (tagged "Commercial use"). The page showed "$0 per compute second", so the price could not be read (see A2) | Best open commercial-safe default. General models output near-binary masks. Use the **Matting / HR-matting** variants for soft alpha (hair, glow). Repo active (last push 2026-10-25). Trained on DIS5K/HRSOD etc., so check dataset terms if the risk appetite is very low | https://github.com/ZhengPeng7/BiRefNet ; https://huggingface.co/ZhengPeng7/BiRefNet ; https://huggingface.co/ZhengPeng7/BiRefNet_HR-matting | VERIFIED |
| **BRIA RMBG-1.4** | BG removal (IS-Net based) | HF `license: other` → "bria-rmbg-1.4". Card says "source-available model for **non-commercial use**"; "Commercial use is subject to a commercial agreement with BRIA" | Use BRIA API (below) | **License trap**: NC unless you buy a license | https://huggingface.co/briaai/RMBG-1.4 ; https://bria.ai/bria-huggingface-model-license-agreement/ | VERIFIED |
| **BRIA RMBG-2.0** | BG removal (BiRefNet architecture, trained on BRIA's licensed data) | HF `license: other`, license_link = **CC BY-NC 4.0**. Gated. The gate states "open source for non commercial use only … Personal use / Academy / Non profit (direct or indirect)". Commercial self-hosting needs a BRIA agreement (Enterprise tier, custom price) | **BRIA API**: $0.018/image ($0.025 with prompt). Guided BG removal $0.025. Free tier 100 generations. Enterprise = custom price, includes "Commercial use rights for open-source models". **fal** `fal-ai/bria/background/remove`: $0.018/image ($0.03 with prompt), same price at any resolution. Replicate `bria/remove-background`: no price shown on the page | Very good quality and legally clean training data (indemnity angle). **Do not self-host without a contract.** Paying per image via API is commercially fine | https://huggingface.co/briaai/RMBG-2.0 ; https://bria.ai/pricing ; https://fal.ai/models/fal-ai/bria/background/remove ; https://replicate.com/bria/remove-background | VERIFIED (Replicate price: not shown) |
| **rembg** (danielgatis) | Python lib/CLI/server wrapping many ONNX models | Lib **MIT**. Each model carries its own license. **The README now marks `bria-rmbg` (RMBG-2.0) as "The default"** and itself warns that RMBG-2.0 "requires a paid agreement for commercial use" | Self-host only. The README also offers cloud backends (withoutbg, atlascloud) | **BIG TRAP**: `rembg` with no `-m` flag now uses a non-commercial model. Always pin `-m birefnet-general` / `birefnet-massive` / `isnet-general-use` / `isnet-anime` / `u2net`. Includes `-dc` (decontaminate colors) and alpha-matting options, which help with fringes | https://github.com/danielgatis/rembg (README lines on bria-rmbg) | VERIFIED |
| **U²-Net / u2netp / silueta** | Salient-object segmentation (2020) | **Apache-2.0** (repo) | — | Old. Blocky edges, poor on fine detail and glow. Repo inactive since 2024-06 | https://github.com/xuebinqin/U-2-Net | VERIFIED (repo STALE? but license stable) |
| **IS-Net (DIS)** / `isnet-general-use` | Dichotomous segmentation | **Apache-2.0** (raw LICENSE) | — | Better than U²-Net. Still a mask, not true matting | https://github.com/xuebinqin/DIS | VERIFIED |
| **isnet-anime** (SkyTNT anime-segmentation) | Anime character segmentation | **Apache-2.0** | — | Useful for KANA's anime artwork. Character-focused (may drop props or effects) | https://github.com/SkyTNT/anime-segmentation | VERIFIED |
| **InSPyReNet / transparent-background** | SOD/BG removal; pip package `transparent-background` | Both repos **MIT** (GitHub SPDX). Weights download from the author's links; their license is not separately stated, so assume MIT per repo | — | Good high-resolution edges. InSPyReNet repo last push 2025-05. transparent-background still maintained (2026-07) | https://github.com/plemeri/InSPyReNet ; https://github.com/plemeri/transparent-background | VERIFIED (weights terms UNVERIFIED) |
| **BEN2** (PramaLLC) | BG removal with confidence-guided matting refiner | **Base** model **MIT** (repo + HF). The **full/commercial** model is closed (sales@backgrounderase.com / their API) | Vendor API (price not checked) | Open Base is weaker than the paid full model | https://huggingface.co/PramaLLC/BEN2 ; https://github.com/PramaLLC/BEN2 | VERIFIED |
| **SAM 2 / SAM 2.1** (Meta) | Promptable segmentation (image + video) | **Apache-2.0** (code + HF `sam2.1-hiera-large` weights) | Many hosts (fal/Replicate) | Segmentation masks, not alpha mattes. Good for interactive "click to keep this object" in an editor UI. Pair with a matting refiner | https://github.com/facebookresearch/sam2 ; https://huggingface.co/facebook/sam2.1-hiera-large | VERIFIED |
| **SAM 3 / SAM 3.1** (Meta) | Text-promptable concept segmentation + tracking. SAM 3.1 "Object Multiplex" released 2026-03-27 | **Custom "SAM License"** (last updated 2025-11-19). GitHub SPDX = NOASSERTION. HF `facebook/sam3` and `sam3.1` are **gated (manual)**. Grants a worldwide, **royalty-free** license to use, modify and distribute → **commercial use allowed**. Conditions: ship the Agreement with any redistribution; comply with **Trade Controls/Sanctions** (licensee must not be a sanctions target; no ITAR, military, nuclear, weapons or espionage uses); no reverse-engineering clause; acknowledge use in publications | — | Commercial OK but needs legal review. Armenia is not sanctioned, but KANA should screen users and not resell to sanctioned parties. Manual HF gating can delay access. Output is still masks, not alpha | https://github.com/facebookresearch/sam3/blob/main/LICENSE ; https://huggingface.co/facebook/sam3 | VERIFIED |
| **ViTMatte** (hustvl) | Trimap-based natural image matting (true alpha) | Code **MIT**. HF `hustvl/vitmatte-base-composition-1k` **Apache-2.0** | — | Needs a trimap. Generate one from a BiRefNet/SAM mask (erode/dilate). Trained on Composition-1k (Adobe DIM dataset, research-only terms); weights are Apache but there is dataset-provenance risk. Repo last push 2025-08 | https://github.com/hustvl/ViTMatte ; https://huggingface.co/hustvl/vitmatte-base-composition-1k | VERIFIED (dataset risk UNVERIFIED) |
| **MatAnyone** (pq-yang) | Video human matting | **S-Lab License 1.0 = non-commercial only** | — | **Trap**: NC. MatAnyone2 (Dec 2025) is also video/human only. Its license could not be read (LICENSE not at the raw path), so assume NC like v1 | https://github.com/pq-yang/MatAnyone ; https://github.com/pq-yang/MatAnyone2 | VERIFIED (v1) / UNVERIFIED (v2) |
| **ZIM** (naver-ai) | Zero-shot image matting (SAM-style prompts) | **CC BY-NC 4.0** (raw LICENSE) | — | **Trap**: non-commercial | https://github.com/naver-ai/ZIM | VERIFIED |
| **SDMatte** (vivo) | Interactive diffusion-based matting (SD2 backbone) | Repo LICENSE **MIT** (copyright line says SHI Labs). Built on Stable Diffusion 2 weights (CreativeML OpenRAIL++-M use restrictions) | — | Heavy (diffusion). Good on transparent objects in the paper. License chain needs review | https://github.com/vivoCameraResearch/SDMatte ; https://arxiv.org/abs/2508.00443 | VERIFIED (code) / UNVERIFIED (weights chain) |
| **PyMatting** | Classical alpha matting (closed-form, KNN…) + foreground estimation (color decontamination) | **MIT** | — | CPU. Good final step: trimap → alpha → `estimate_foreground` to remove halo/fringe colour | https://github.com/pymatting/pymatting | UNVERIFIED (from search summary) |

### A2. Hosted background-removal APIs

| Name | License / commercial use | Official price (per image) | Risk notes | Source URL | Confidence |
|---|---|---|---|---|---|
| **remove.bg API** (Canva/Kaleido) | Commercial | Official per-credit price not visible (page rendered without numbers). 50 free API calls/month. 50MP output = 1 credit (since 2024-03). PNG max 10MP, JPG/WebP up to 50MP. Third-party figures: ~$0.18–0.23/image on subscriptions (UNVERIFIED) | **🚨 Being shut down.** The page says "Starting December 1, 2026, background removal moves to Leonardo.Ai, also part of Canva." Third-party guides say the self-service API stops on 2026-12-01 09:00 CET and Enterprise contracts are unaffected (UNVERIFIED). **Do not build on remove.bg** | https://www.remove.bg/api ; https://www.leonardo.ai/news/removebg-api-leonardo | VERIFIED (shutdown notice) / UNVERIFIED (prices) |
| **Leonardo.Ai remove-bg** (successor) | Commercial | **$0.1047/image** (Leonardo migration docs). Sizes preview/auto/full/50MP. Input ≤25MB | Expensive vs BRIA/Photoroom. JSON API with Bearer auth. Standard limit reportedly 100 img/min | https://docs.leonardo.ai/docs/migrate-from-the-removebg-api-to-leonardoai | VERIFIED |
| **Photoroom Remove Background API** | Commercial | **$0.02/image** on the Basic plan (e.g. $20 = 1,000 images, $40 = 2,000). Monthly subscriptions. Image Editing API (Plus) $0.10/image. Enterprise: annual, 200K-image minimum. 10 free non-watermarked calls. Sandbox 1,000 watermarked calls/month | Strong quality on products/logos. Cheap | https://www.photoroom.com/api/pricing | VERIFIED |
| **BRIA API** (RMBG 2.0) | Commercial, licensed training data | **$0.018/image** ($0.025 with prompt/guided). 100 free | Good legal posture. See A1 | https://bria.ai/pricing | VERIFIED |
| **fal.ai bria/background/remove** | Commercial | **$0.018/image** ($0.03 with prompt), resolution-independent | Same model as BRIA API, different billing | https://fal.ai/models/fal-ai/bria/background/remove | VERIFIED |
| **fal.ai birefnet/v2** | Commercial (MIT weights) | Price not readable on the page ("$0 per compute second"). fal usually bills per MP or per compute-second | Options: model = General Light / Light 2K / Heavy / **Matting** / Portrait / Dynamic. operating_resolution 1024/2048/2304. output_mask, mask_only, refine_foreground | https://fal.ai/models/fal-ai/birefnet/v2/api | VERIFIED (options) / UNVERIFIED (price) |
| **Replicate bria/remove-background** | Commercial (official BRIA model) | Price not shown on the page | — | https://replicate.com/bria/remove-background | VERIFIED (exists) / UNVERIFIED (price) |
| **Recraft remove background** | Commercial | **$0.01/call** (10 API units; 1,000 units = $1) | Very cheap. Check the quality on soft edges | https://www.recraft.ai/docs/api-reference/pricing | VERIFIED |
| **Clipdrop API** (Jasper) | Commercial | **No public price.** The page says "Clipdrop is part of Jasper now", offers only "Contact us to get started", and points to developers.jasper.ai docs. Still lists Remove Background, Upscale (×16), Cleanup, Remove Text, Uncrop, Replace BG (beta) | Third-party tracker says API pricing was delisted ~2026-06-04 and moved to contact-sales (UNVERIFIED). **Avoid**: opaque pricing and ownership churn | https://clipdrop.co/apis ; https://usagepricing.com/blueprint/activity/clipdrop-2026-06-04-api-pricing-delisted | VERIFIED (contact-sales) |

### A3. Glow / smoke / semi-transparency (DTF-specific notes)
- Most "background removal" models (U²-Net, IS-Net, BiRefNet-General, RMBG) are **segmentation** models. They output near-binary masks. **Glow, smoke, lens flares, soft shadows and motion blur get either cut off or kept with the background colour baked in** (halo/fringe). This is the main quality risk for KANA's "photo with glow/smoke" use case.
- DTF also changes what alpha means. DTF white underbase usually cannot print smooth partial alpha. Semi-transparent pixels print as halftone/choke and look dirty. The pipeline therefore needs an explicit **alpha policy**:
  1. Get a true alpha (BiRefNet-Matting/HR-matting, or trimap + ViTMatte/PyMatting).
  2. **Decontaminate colours** (estimate foreground, e.g. PyMatting `estimate_foreground` or rembg `-dc`) so dark-background fringes don't print.
  3. Convert soft alpha for print: threshold, or halftone the glow into a printable dot pattern, or "bake" the glow onto the garment colour if it is known.
- Fine detail (hair, thin strokes in Armenian/Cyrillic glyphs, anime hair strands): run at high resolution (BiRefNet HR / Dynamic 2304) or tile. Never downscale typography before masking.
- For logos and flat artwork, background removal is often better done by **colour-key/flood-fill + vectorization** than by neural matting.

---

## B. Vectorization (raster → SVG)

| Name | Type | License / commercial use | Hosted API & official price | Risk notes | Source URL | Confidence |
|---|---|---|---|---|---|---|
| **Potrace** (Peter Selinger) | Bitmap (1-bit) tracer → smooth Bézier. Latest **1.16 (2019-09-17)** | **GPL-2.0-or-later**. **Commercial non-GPL license "Potrace Professional"** sold by **Icosasoft Software Inc.** (licensing@icosasoft.ca) | — | **Server-side SaaS use without distributing the binary does not trigger GPL copyleft** (GPLv2 has no network clause, unlike AGPL). Linking it into a downloadable/desktop/on-prem product or shipping it to customers → must GPL your code or buy Potrace Professional. Keep it as a separate CLI process for clean separation. Monochrome only, so colour logos need per-colour layer separation first. Unmaintained since 2019 but stable | https://potrace.sourceforge.net/ | VERIFIED |
| **VTracer** (visioncortex) | Full-colour raster → SVG (clustering + spline fitting). Rust, Python bindings, WASM | **MIT** (GitHub SPDX + LICENSE) | Self-host only | Best open-source colour tracer. Commercial-safe. Active (pushed 2026-10-22). Quality is below Vectorizer.AI on noisy JPEGs, so denoise/upscale/posterize first | https://github.com/visioncortex/vtracer | VERIFIED |
| **AutoTrace** | Colour/centerline tracer | **GPL-2.0** (GitHub SPDX) | — | Same GPL considerations as Potrace. Centerline mode useful for line art. Older quality | https://github.com/autotrace/autotrace | VERIFIED |
| **Vectorizer.AI API** | Commercial AI vectorizer (full colour, curve/shape fitting) | Commercial (API terms) | Monthly subscription, 1 credit per production image; **preview = 0.2 credit** (watermarked, 4× size); test mode / integration is free. Credits roll over up to 5× monthly. Tiers: 50 cr $9.99 ($0.20/img) · 100 $18.99 · 200 $34.99 · 500 $74.99 ($0.15) · 1,000 $139.99 ($0.14) · 2,000 $249.99 · 5,000 $549.99 ($0.11) · 10,000 $949.99 ($0.095) · 20,000 $1,629.99 · 50,000 $3,179.99 ($0.064) · **100,000 $4,999.99 ($0.05)** | Highest-quality hosted option for logos. Price per image is high at low volume. Use preview mode for a UI preview and production mode only on checkout/approval | https://vectorizer.ai/pricing | VERIFIED |
| **Recraft Vectorize API** | AI vectorizer | Commercial | **$0.01/call** (10 units). Also crisp upscale $0.004 | ~10× cheaper than Vectorizer.AI. Benchmark the quality on Armenian/Cyrillic text and gradients | https://www.recraft.ai/docs/api-reference/pricing | VERIFIED |
| **Adobe Illustrator API — Image Trace** (Firefly Services) | Illustrator Image Trace as an API. `POST https://illustrator-api.adobe.io/v1/trace-image`, poll `/v1/status/{jobId}`. Presets `enhanced_general`, `high_fidelity_photo` | Commercial, Adobe enterprise terms | **No public price.** Firefly Services is sold under enterprise contracts (a 2025 community reply said enterprise-only, STALE?) | Not suitable for an early-stage Armenian SaaS: needs an enterprise contract. Firefly generative "text to vector" is not in the public API (per a 2025 forum thread, STALE?) | https://developer.adobe.com/firefly-services/docs/illustrator/guides/image-trace/ | VERIFIED (endpoint) / UNVERIFIED (access & price) |
| **StarVector** (1B / 8B im2svg) | LLM-based image→SVG code (StarCoder-based) | Code **Apache-2.0**. HF weights tagged **apache-2.0**. Base StarCoder/StarCoder2 is under BigCode OpenRAIL-M (use restrictions flow down; UNVERIFIED) | — | Research quality. Good for icons and simple shapes. Weak on complex logos/text. GPU-heavy, slow | https://github.com/joanrod/star-vector ; https://huggingface.co/starvector/starvector-8b-im2svg | VERIFIED (tags) |
| **OmniSVG** (1.0 3B / **1.1 8B**) | VLM→SVG generation (text/image→SVG) | Repo + HF **Apache-2.0**, **but**: OmniSVG (1.0) base = **Qwen2.5-VL-3B-Instruct, whose HF card license is `qwen-research` (non-commercial)**. OmniSVG1.1_8B base = Qwen2.5-VL-7B-Instruct = **Apache-2.0** | — | **Trap**: the 3B checkpoint inherits a non-commercial base license. Use only 1.1_8B if needed. Generative, not a faithful tracer, so it can alter logos | https://huggingface.co/OmniSVG/OmniSVG ; https://huggingface.co/OmniSVG/OmniSVG1.1_8B ; https://huggingface.co/Qwen/Qwen2.5-VL-3B-Instruct | VERIFIED |

### B-notes
- For DTF, vector output is mostly useful for **logos/typography re-mastering** (crisp edges at any size). For photos and anime, keep raster: upscale + matte at 300 DPI.
- Practical open pipeline for logos: denoise/upscale → colour quantize (k-means/palette) → per-colour mask → **Potrace** (best curves, server-side only) or **VTracer** (MIT, colour in one step) → SVG cleanup (svgo).
- Armenian/Cyrillic typography: no tracer "knows" the glyphs. Small-text tracing degrades (counters fill in, serifs melt). Consider OCR + re-typesetting with a real font as a separate premium path.

---

## License-trap summary
1. **rembg's default model is now BRIA RMBG-2.0 (non-commercial).** Pin `-m birefnet-*`/`isnet-*`/`u2net`.
2. **BRIA RMBG-1.4 / 2.0 weights are NC** (CC BY-NC 4.0 / bria license). Use the paid BRIA/fal API ($0.018/img) or sign an Enterprise deal.
3. **MatAnyone (S-Lab NC)**, **ZIM (CC BY-NC 4.0)**: non-commercial.
4. **SAM 3/3.1**: commercial OK, but a custom license with trade-control/sanctions clauses, redistribution terms and manual gating. SAM 2.1 is plain Apache-2.0.
5. **OmniSVG 1.0 (3B)** inherits a `qwen-research` NC base. 1.1-8B (Qwen2.5-VL-7B, Apache) is fine.
6. **Potrace/AutoTrace GPL-2**: fine server-side. Distribution (desktop/on-prem/SDK) requires GPL compliance or Potrace Professional (Icosasoft).
7. **remove.bg self-service API shuts down 2026-12-01** (moves to Leonardo.Ai at $0.1047/img). **Clipdrop** API is contact-sales only under Jasper.
8. ViTMatte/SDMatte: permissive code/weights, but the training-data (Composition-1k) or base model (SD2 OpenRAIL++) chain needs a legal note.

## Top picks
- **Self-hosted BG removal (default):** BiRefNet (MIT), General/HR for masks + **BiRefNet HR-matting / Matting** for soft edges. Add `isnet-anime` (Apache) for anime and SAM 2.1 (Apache) for interactive click-select.
- **Glow/smoke:** BiRefNet-Matting or trimap + ViTMatte → PyMatting foreground estimation (decontaminate) → DTF alpha policy (threshold/halftone).
- **Hosted fallback / second opinion:** BRIA RMBG-2.0 via BRIA or fal ($0.018/img, licensed data) or Photoroom ($0.02/img). Recraft ($0.01) is worth benchmarking.
- **Vectorization:** VTracer (MIT) as the open default, Potrace server-side for 1-bit/line art. Premium: Recraft Vectorize ($0.01) for cost and Vectorizer.AI ($0.05–0.20) for best logo fidelity.

---

<!-- source: parts/part3_gen_ocr.md -->
# Part 3: Generative reconstruction models and Armenian-capable OCR

Access date for every source: **2026-10-26**. Confidence tags:
- **VERIFIED**: seen on an official vendor page today.
- **UNVERIFIED**: third-party, aggregator or press source, or the official page rendered without numbers.
- **STALE?**: the source is older than about 6 months.

No accounts, paid APIs or payments were used. All prices are list prices in USD.

---

## A. Generative image editing ("reconstruction mode")

### A.1 Landscape changes since the original brief (important)

| Change | Detail | Source | Conf. |
|---|---|---|---|
| **gpt-image-1 is shut down** | Deprecated 2026-04-22. **Shut down 2026-10-23**, three days ago. Replacement: `gpt-image-2.5-sunburst` / `gpt-image-2.5-flare`. | https://developers.openai.com/api/docs/deprecations | VERIFIED |
| **gpt-image-1-mini is being removed** | Deprecated 2026-06-02. **Removal 2026-12-01.** Do not build on it. | same | VERIFIED |
| New OpenAI models | `gpt-image-2` and `gpt-image-2.5-flare` (fast) / `gpt-image-2.5-sunburst` ("editing precision matters most"). ChatGPT Images 2.5 launched about 2026-09-08 (press). | https://developers.openai.com/api/docs/guides/image-generation ; press: https://datanorth.ai/news/openai-launches-chatgpt-images-2-5 | VERIFIED (models) / UNVERIFIED (date) |
| **Gemini 2.5 Flash Image ("Nano Banana") is shut down** | Pricing page: "deprecated, scheduled to shut down October 2, 2026". | https://ai.google.dev/gemini-api/docs/pricing | VERIFIED |
| New Gemini image models | `gemini-nano-banana-2.1` (recommended workhorse), `gemini-3.1-flash-image` (Nano Banana 2), `gemini-3.1-flash-lite-image` (NB2 Lite), `gemini-3-pro-image` (Nano Banana Pro). | https://ai.google.dev/gemini-api/docs/image-generation | VERIFIED |
| FLUX.2 released | Variants: [klein] 4B/9B, [pro], [max], [flex], [dev]. Output up to 4 MP. FLUX 3 was announced 2026-07-23 in gated early access. FLUX 3 Image is "coming", with no public API or pricing yet. | https://docs.bfl.ai/flux_2/flux2_overview ; FLUX 3: https://datanorth.ai/news/black-forest-labs-releases-flux-3 | VERIFIED / UNVERIFIED |
| Seedream 5.0 (Lite/Pro) | Seedream 5.0 Pro reportedly launched about 2026-07-08 on BytePlus ModelArk. | https://mer.vin/2026/07/seedream-5-0-pro-api-on-byteplus-precision-image-generation-and-multi-reference-editing/ | UNVERIFIED |
| Qwen-Image 2.0 / 2.0-Pro / 3.0 | 2.0 (Feb 2026) and 2.0-Pro (Apr 2026) are API-only, with no weights as of Apr 2026. A claimed 2.1 open release (2026-09-20) is under the "Qwen Research License", not Apache. | https://lilting.ch/en/articles/qwen-image-2-pro-api-release ; https://apidog.com/blog/what-is-qwen-image-2-1/ | UNVERIFIED |
| Recraft V4 / V4.1 | New V4, V4.1, V4.1 Flash and V4 Styles tiers alongside V3. | https://www.recraft.ai/docs/api-reference/pricing | VERIFIED |
| Ideogram 4.0 / 4.5 | The pricing page lists Ideogram 4.5, 4.0, 3.0, Vector and P-Image-Ideogram. The API price table loads dynamically, so no figures were readable. | https://ideogram.ai/pricing/?pricing_tab=api | VERIFIED (models) / prices UNVERIFIED |

### A.2 Master comparison table

| Name | Type | License / commercial use | API & official price | Text fidelity / resolution notes | Source URL | Confidence |
|---|---|---|---|---|---|---|
| **gpt-image-2.5-sunburst / -flare** (OpenAI) | Closed API; generate and edit (mask, multi-reference) | OpenAI API terms. You own the outputs (per OpenAI ToS; not re-checked today). | Same token rates as gpt-image-2: image input $8 / 1M, image output **$30 / 1M**, text input $5 / 1M. Batch is half. No per-image table is published; the calculator is interactive. | Sizes are multiples of 16, aspect ratio 1:3–3:1, **max edge 3840 px, max 8,294,400 px (about 4K)**. Above 2560×1440 is "experimental". Quality levels: low / medium / high / xhigh / max. Transparent background (png/webp) works on 2.5. Docs say it "can still struggle with precise text placement and clarity". Masking is prompt-guided and does not follow the mask shape exactly. | https://developers.openai.com/api/docs/pricing ; https://developers.openai.com/api/docs/guides/image-generation | VERIFIED |
| **gpt-image-2** (OpenAI) | Closed API | as above | Image input $8 / 1M, output $30 / 1M. Legacy per-image table at 1024²: **low $0.006, medium $0.053, high $0.211**. At 1024×1536: low $0.005, medium $0.041, high $0.165. `input_fidelity` is always high; the API rejects the parameter. | ImageBench ranks it first for (English) text rendering. Same size rules as above. | same + https://imagebench.ai/best-ai-image-generator-for-text | VERIFIED (price) / UNVERIFIED (benchmark) |
| gpt-image-1.5 / chatgpt-image-latest | Closed API | as above | Image input $8 / 1M, output $32 / 1M. Per image at 1024²: low $0.009, medium $0.034, high $0.133. Portrait or landscape high is $0.20. | max 1536 px edge (legacy sizes) | same | VERIFIED |
| gpt-image-1-mini | Closed API | as above | Image input $2.50 / 1M, output $8 / 1M. 1024²: low $0.005, medium $0.011, high $0.036. | **Removed 2026-12-01**: do not adopt. | same + deprecations | VERIFIED |
| gpt-image-1 | Closed API | n/a | No longer on the pricing page | **Shut down 2026-10-23** | deprecations | VERIFIED |
| **Nano Banana 2.1** (`gemini-nano-banana-2.1`) | Closed API (Gemini API / Vertex) | Google GenAI terms. **SynthID watermark on all outputs.** | Per image, standard tier: **1K $0.0336, 2K $0.0504, 4K $0.113**. Batch: 1K $0.0168, 2K $0.0252, 4K $0.0567. Output $30 / 1M tokens. | 1K / 2K / 4K output. Up to 10 high-fidelity object references. Google calls it the "primary workhorse". Advertises "advanced text rendering"; no language list is published. | https://ai.google.dev/gemini-api/docs/pricing ; https://ai.google.dev/gemini-api/docs/image-generation | VERIFIED |
| Nano Banana 2 (`gemini-3.1-flash-image`) | Closed API | as above | 0.5K $0.045, 1K $0.067, 2K $0.101, 4K $0.151 (batch about half) | Masonry's test shows good Latin text. ImageBench text score 73.3%. | same; https://masonry.so/blog/best-ai-image-model-for-text-rendering | VERIFIED (price) |
| Nano Banana 2 Lite | Closed API | as above | 1K only, $0.0336 | Not optimized for multi-turn editing | same | VERIFIED |
| **Nano Banana Pro** (`gemini-3-pro-image`) | Closed API | as above | **1K/2K $0.134, 4K $0.24** (batch $0.067 / $0.12). Output $120 / 1M tokens. | 4K. Up to 6 object references and 3 style references. Generally regarded as the strongest Google option for text and complex edits. | same | VERIFIED |
| Gemini 2.5 Flash Image ("Nano Banana") | Closed API | — | Was $0.039 per image at 1024² | **Shut down 2026-10-02** | pricing page | VERIFIED |
| **FLUX.1 Kontext [pro]** (BFL) | Closed API edit model | BFL API terms; commercial use of outputs is allowed | **$0.04 / image** (4 credits) | About 1 MP. Good at local text replacement in Latin script. | https://help.bfl.ai/articles/7986977817-what-are-the-costs-associated-with-using-your-models | VERIFIED (help center, "updated 2 months ago") |
| FLUX.1 Kontext [max] | Closed API | same | **$0.08 / image** | Better typography than [pro] | same | VERIFIED |
| **FLUX.1 Kontext [dev]** weights | Open weights, 12B | **FLUX.1 [dev] Non-Commercial License v1.1.1.** Outputs: "You may use Output for any purpose (including for commercial purposes)", but not to train competing models. **The model itself** may be used only for non-commercial purposes. Revenue-generating use or use with "impact on end users" is explicitly non-commercial-excluded. **Self-hosting in a SaaS needs a paid BFL self-hosted commercial license.** | Self-hosted licence: the BFL help center and a preview licensing page cite **$999 / month for 100k images, $0.01 per image overage** (search-snippet level). The live licensing page lists tiers (Builder 10k/mo, Platform 100k/mo, Professional, Enterprise) with no prices, and **Kontext [dev] is not listed in any tier**, so it is likely Enterprise / add-on. The terms forbid exposing the model as an API endpoint or reselling it; integrating it into a "Customer Application" is OK. Content filtering and usage reporting are mandatory. | 1 MP-class; same quality family as Kontext [pro] | https://huggingface.co/black-forest-labs/FLUX.1-Kontext-dev/blob/main/LICENSE.md ; https://bfl.ai/pricing/licensing ; https://bfl.ai/legal/self-hosted-commercial-license-terms ; https://help.bfl.ai/articles/9272590838-self-serve-dev-license-overview-pricing | VERIFIED (license text, tiers) / UNVERIFIED ($999 figure) |
| **FLUX.2 [pro]** | Closed API | BFL API terms | Text-to-image **from $0.03** (first MP). Editing **from $0.045**. Reportedly +$0.015 per additional output MP and $0.015 per MP of reference input. Megapixels round up. | **Up to 4 MP**. Up to 8 references via API. | https://docs.bfl.ai/quick_start/pricing (numbers render blank) ; https://openrouter.ai/black-forest-labs/flux.2-pro/providers | UNVERIFIED (official pages rendered without numbers) |
| FLUX.2 [max] | Closed API | same | First MP **about $0.07** | 4 MP, grounding search | aggregators | UNVERIFIED |
| FLUX.2 [flex] | Closed API | same | **About $0.05–0.06 per MP** (sources conflict) | Positioned by BFL for **typography and small details** | https://docs.bfl.ai/flux_2/flux2_overview | VERIFIED (positioning) / UNVERIFIED (price) |
| FLUX.2 [klein] 4B | Open weights and API | **Apache 2.0**: commercial self-hosting is OK | API per-MP price was not readable | Small, distilled 4-step model. Lower text fidelity. | https://docs.bfl.ai/flux_2/flux2_overview | VERIFIED (license) |
| FLUX.2 [klein] 9B / [dev] | Open weights | **FLUX Non-Commercial License.** Commercial use needs a BFL self-hosted licence (Platform / Professional tiers include FLUX.2 [dev]). | Licence prices are not shown publicly ("Purchase" / "Contact sales") | — | https://bfl.ai/pricing/licensing | VERIFIED |
| **Seedream 4.5** (ByteDance) via fal | Closed API | fal / BytePlus terms | **$0.04 / image** on fal (`fal-ai/bytedance/seedream/v4.5/edit`) | fal page conflicts on resolution: "4MP (2048²)" vs "up to 4096×4096" | https://fal.ai/models/fal-ai/bytedance/seedream/v4.5/edit | VERIFIED (fal price) |
| Seedream 5.0 Pro / Lite | Closed API (BytePlus ModelArk) | BytePlus terms | Pro **$0.045** (≤ about 2.36 MP) / **$0.09** (larger). Lite **$0.035**. Extra reference images +$0.003 each. | 2K–4K | https://www.atlascloud.ai/blog/ai-updates/seedream-5-0-pro-price ; https://higgsfield.ai/blog/best-platforms-seedream-5 ; official https://docs.byteplus.com/en/docs/modelark/model-pricing (no numbers rendered) | UNVERIFIED |
| **Qwen-Image-Edit-2511** (Alibaba) | Open weights, about 20B | **Apache 2.0**: commercial self-hosting OK | Self-host GPU cost only | Strong Chinese and English text editing (the model card lists EN/ZH). No claim for Armenian. Released Dec 2025. | https://huggingface.co/Qwen/Qwen-Image-Edit-2511 | VERIFIED (license) / STALE? (release is about 10 months old) |
| Qwen-Image 2.x / 3.0 | API (Alibaba Cloud), some weights | 2.1 is reportedly under the **Qwen Research License (non-commercial)** | not verified | — | https://apidog.com/blog/what-is-qwen-image-2-1/ | UNVERIFIED |
| **Ideogram 3.0 / 4.0 / 4.5** | Closed API (generate, edit, remix, reframe, replace background) | Ideogram terms | Third-party figures: 3.0 Turbo **$0.03**, Default $0.06, Quality $0.09. 4.5 Low $0.03, Medium $0.06, High $0.10. "Precise Edit" from $0.008. Image-to-image high about $0.22. The official table did not render. | Strong reputation for typography (Latin) | https://ideogram.ai/pricing/?pricing_tab=api ; https://developer.puter.com/tutorials/ideogram-api-pricing/ | UNVERIFIED |
| **Recraft V4 / V4.1 / V3** | Closed API; raster **and native vector (SVG)** | Recraft terms | V4.1 raster **$0.035**, vector **$0.08**, Pro raster (2K) $0.21, Pro vector $0.30. V4.1 Flash $0.007. V3 raster $0.04 / vector $0.08. V3 img2img and inpaint $0.04 / $0.08. **Vectorize $0.01**, crisp upscale $0.004, creative upscale $0.25, remove background $0.01. | Vector output is ideal for DTF logo reconstruction (resolution-independent). Pro tier is 2K raster. | https://www.recraft.ai/docs/api-reference/pricing | VERIFIED |

### A.3 Armenian (non-Latin) text fidelity: assessment

- **No published benchmark tests Armenian text generation** in any of these models (searched 2026-10-26). Text benchmarks such as ImageBench and Masonry use English or Latin prompts only. Masonry advises: "have a native speaker check non-Latin text." **UNVERIFIED / no data.**
- Practitioner consensus, which is my assessment and not sourced: diffusion and AR image models trained mostly on Latin and CJK data **regularly hallucinate glyphs in low-resource alphabets**. Armenian is especially at risk because many letterforms look alike (ո/ս/ն/ղ, բ/ը/ր, դ/գ/զ). Latin and Cyrillic quality is good on gpt-image-2 / 2.5, Nano Banana Pro / 2.1, Ideogram and FLUX.2 [flex].
- **Architecture recommendation:** never trust a generator to write Armenian text. Instead:
  1. OCR or let the user confirm the text string.
  2. Reconstruct graphics only, with text masked out or regenerated with placeholder shapes.
  3. Re-typeset the Armenian or Russian text deterministically with real fonts (e.g. Noto Sans/Serif Armenian, OFL) as vector text or SVG.
  4. Run a VLM or OCR check that compares the rendered text against the confirmed string.
- Generated pixels cap DTF output resolution: about 4K max (OpenAI 3840 px edge, Gemini 4K, FLUX.2 4 MP, Seedream up to about 4K). A 30×40 cm DTF print at 300 dpi needs about 3543×4724 px, so plan a **vector route (Recraft vector or vectorize) or an upscaler** after reconstruction.
- **Watermarks / provenance:** Gemini outputs carry SynthID (invisible). OpenAI outputs carry C2PA metadata (not re-checked today). Neither affects printing.

---

## B. OCR with Armenian script

| Name | Type | License / commercial use | API & official price | Armenian support / quality notes | Source URL | Confidence |
|---|---|---|---|---|---|---|
| **Tesseract 5 + `hye.traineddata`** | Open-source engine (LSTM) | Engine and tessdata are **Apache 2.0** (commercial OK) | Free (self-host CPU) | `hye.traineddata` is in **tessdata_best**, and the Armenian script model `armn` is listed. Quality is weak on degraded print: Calfa reports **about 29% CER** for stock `hye` on a blurry newspaper (vendor test). Tetrak reports char-similarity 0.697 on an encyclopedia sample. Poor on stylized or decorative logos. | https://github.com/tesseract-ocr/tessdata_best ; https://github.com/tesseract-ocr/tessdoc/blob/main/Data-Files-in-different-versions.md ; https://calfa.fr/blog/57 | VERIFIED (availability) / UNVERIFIED (accuracy) |
| Calfa `hye-tesseract` / `hye-paddle` | Fine-tuned Armenian models (Tesseract; PP-OCRv6-tiny) | **CC BY-NC 4.0: NOT for commercial use** without a deal with Calfa | Free for non-commercial use | Classical, Western and Eastern Armenian. Calfa reports CER of about 8.6% vs 29% for stock Tesseract on a blurry newspaper. | https://huggingface.co/calfa-ai/hye-tesseract ; https://huggingface.co/calfa-ai/hye-paddle | VERIFIED (license) |
| Tetrak `easyocr-armenian` (tetrak_hy v6) | Community EasyOCR recognizer | **Weights Apache 2.0.** Word list and dataset CC BY-SA 4.0: share-alike applies if you redistribute them. | Free | Word recall about 0.94 on some registers. Trained on books and encyclopedia pages, not logos. | https://huggingface.co/tetrak/easyocr-armenian | VERIFIED (license) / UNVERIFIED (accuracy) |
| **PaddleOCR PP-OCRv5 / v6** | Open-source (Apache 2.0) | Apache 2.0 | Free | **Armenian is NOT supported officially.** v5 covers 106 languages (Latin, Cyrillic, Arabic, Devanagari, Greek, Thai, …) but not Armenian. v6 covers 50 languages (CJK + Latin). Third-party Armenian models exist: Calfa (NC) and an Inria/kraken PP-OCRv6 variant. | https://www.paddleocr.ai/main/en/version3.x/algorithm/PP-OCRv5/PP-OCRv5_multi_languages.html ; https://www.paddleocr.ai/latest/en/version3.x/algorithm/PP-OCRv6/PP-OCRv6.html ; https://zenodo.org/records/21788405 | VERIFIED (v5) / UNVERIFIED (v6 list via search) |
| **EasyOCR** (official) | Open-source (Apache 2.0) | Apache 2.0 | Free | **Armenian is NOT in the official list** (80+ languages). Only the community Tetrak model above covers it. | https://www.jaided.ai/easyocr/ | VERIFIED |
| **Google Cloud Vision** TEXT_DETECTION / DOCUMENT_TEXT_DETECTION | Cloud API | Commercial | **First 1,000 units/month free. $1.50 per 1,000 units (1,001 to 5M/month). $0.60 per 1,000 above 5M.** | **Armenian `hy` (Armn) is listed as "Supported"** ("prioritized and regularly evaluated"), with no experimental note. It is the best managed classic-OCR option for Armenian. | https://docs.cloud.google.com/vision/docs/languages ; https://cloud.google.com/vision/pricing | VERIFIED |
| **Azure AI Vision Read (v4) / Document Intelligence Read & Layout v4** | Cloud API | Commercial | Not needed: no Armenian support. The F0 free tier is 5,000 transactions/month. S1 prices did not render (placeholders). | **Armenian is NOT supported for text extraction** (printed or handwritten). Document Intelligence lists `hy` only under *language detection*, and states explicitly that this "differs from list of languages we support extracting text from". Russian and English are supported. | https://learn.microsoft.com/en-us/azure/ai-services/computer-vision/language-support ; https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/language-support/ocr (updated 2026-10-19) | VERIFIED |
| **VLM-based OCR: Gemini** (e.g. Gemini 3.5 Flash-Lite / 3.8 Flash / Pro) | Cloud LLM API | Google GenAI terms | Per token, standard tier. **3.5 Flash-Lite: $0.30 / 1M input, $2.50 / 1M output.** **3.8 Flash: $0.75 / $3.75 until 2026-12-31, then $1.50 / $7.50.** Pro tier "Gemini 4 Argon": $2 / $10, rising to $4 / $20 on 2026-12-01. One image is a few hundred to about 1–2k tokens, roughly $0.0005–0.003 per OCR call. | Handles stylized, curved, mixed-script (hy/ru/en) logo text far better than classic OCR, and can return structured JSON (text, script, font style, bounding hints). Risks: hallucinated or "corrected" spellings, and imprecise bounding boxes. Always ask the user to confirm the text. | https://ai.google.dev/gemini-api/docs/pricing | VERIFIED (prices) / UNVERIFIED (Armenian quality) |
| Commercial Armenian OCR vendors (vs.am, i2ocr, Convertio) | SaaS | Proprietary | varies | Document-oriented, not for logos | https://vs.am/products/armenian-ocr/ | UNVERIFIED |

### B.1 Limits on stylized and decorative text (all engines)

- Classic OCR (Tesseract, Paddle, EasyOCR, Cloud Vision) is trained on document or scene text. Logos with heavy outlines, distressed textures, arcs or circles, script fonts, overlapping glyphs, or JPEG-blurred low-resolution sources (common in customer uploads) lower accuracy sharply. Armenian has extra failure modes from look-alike letters and decorative Armenian fonts (bolorgir, notrgir styles).
- Preprocessing helps: upscale ×2–4, binarize, deskew, unwarp circular text, crop per text region.
- **Recommended stack:**
  1. Google Cloud Vision for detection boxes and a first pass.
  2. A Gemini VLM pass to read and normalize stylized text, plus detect the script (hy/ru/en).
  3. **Mandatory human confirmation** in the UI: "Is this text correct?"
  4. Tesseract `hye` (Apache 2.0) as the offline / low-cost fallback.
- Avoid Calfa models (NC) unless you license them.

---

## C. Top picks (for the KANA reconstruction pipeline)

1. **Primary reconstruction (raster):** **Nano Banana 2.1** ($0.034 at 1K / $0.05 at 2K / $0.113 at 4K; batch half price). Escalate to **gpt-image-2.5-sunburst** (precision edits, transparent PNG, up to 3840 px) or **Nano Banana Pro** ($0.134 / $0.24) for hard cases.
2. **Logo or vector route:** **Recraft V4.1 vector ($0.08)** plus **Vectorize ($0.01)**. This gives resolution-independent output for DTF and avoids the 4K cap.
3. **Self-hosted / no-vendor-lock option:** **Qwen-Image-Edit-2511 (Apache 2.0)** or **FLUX.2 [klein] 4B (Apache 2.0)**. *Not* Kontext [dev], FLUX.2 [dev] or [klein] 9B without a paid BFL licence.
4. **Text:** never let generators write Armenian. Re-typeset with fonts.
5. **OCR:** Google Cloud Vision ($1.50 per 1k, `hy` supported) plus a Gemini Flash-Lite VLM pass, with Tesseract `hye` as fallback. Skip Azure, PaddleOCR (official) and EasyOCR (official) for Armenian.

## D. License and deprecation traps (summary)

- **FLUX.1 [dev] / Kontext [dev] / FLUX.2 [dev] / [klein] 9B:** outputs may be used commercially, but **running the model to serve paying users is non-commercial-excluded**. A BFL self-hosted licence is required (reportedly $999 / month for 100k images for FLUX.1 [dev]-family, UNVERIFIED). API exposure and resale are forbidden even with that licence, and usage reporting and content filtering are required.
- **Calfa Armenian OCR models are CC BY-NC.** Tetrak data and word list are CC BY-SA (share-alike).
- **Qwen-Image 2.1** (if real) is under the Qwen Research License, not Apache. Only Qwen-Image-Edit-2511 and earlier are confirmed Apache 2.0.
- **Deprecations:** gpt-image-1 (shut down 2026-10-23), gpt-image-1-mini (2026-12-01), Gemini 2.5 Flash Image (shut down 2026-10-02). Any code or docs referencing these must migrate.
- **Price changes already announced:** Gemini 3.8 Flash doubles on 2027-01-01, and Gemini 4 Argon doubles on 2026-12-01.
- **Azure does not extract Armenian.** It only detects it.

---

<!-- source: parts/part4_hosting.md -->
# Part 4: Model hosting and inference cost (KANA Print AI)

Access date for every source: **2026-10-26**. No accounts were created and no paid APIs were called.

**Confidence tags**
- **VERIFIED**: read today on the official pricing page, or in the official model page's embedded pricing JSON fetched with curl.
- **UNVERIFIED**: comes from a secondary source, is derived or assumed, or the official page showed a placeholder.
- **STALE?**: the source is older than about 6 months.

Prices are in USD unless marked otherwise and exclude VAT. Per-month figures use 730 h.

---

## 1. Replicate

**Pricing model**: per-second billing by hardware for community and public models. For "official" models (`is_official: true`, `has_special_pricing: true` in the page JSON), Replicate bills **per output** (per image, per second of video or per token). These run on "CPU" in Replicate's metadata because the provider's own backend does the work. Private deployments are billed for **all** time an instance is online, including setup and idle time. Source: https://replicate.com/pricing (VERIFIED).

### Hardware (https://replicate.com/pricing, VERIFIED)
| Provider | SKU | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| Replicate | CPU small (gpu-less) | $0.000025 | /s ($0.09/h) | replicate.com/pricing | VERIFIED | |
| Replicate | Nvidia T4 16GB (`gpu-t4`) | $0.000225 | /s ($0.81/h) | replicate.com/pricing | VERIFIED | |
| Replicate | Nvidia L40S 48GB | $0.000975 | /s ($3.51/h) | replicate.com/pricing | VERIFIED | |
| Replicate | Nvidia A100 80GB (`gpu-a100-large`) | $0.001400 | /s ($5.04/h) | replicate.com/pricing | VERIFIED | |
| Replicate | Nvidia H100 80GB | $0.001525 | /s ($5.49/h) | replicate.com/pricing | VERIFIED | H200 is the same price |
| Replicate | A100 40GB | $0.00115 | /s | replicate.com/philz1337x/clarity-upscaler | VERIFIED | Legacy SKU, shown only on that model page |

### Model run costs (model pages, embedded JSON, VERIFIED)
| Provider | Model | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| Replicate | nightmareai/real-esrgan | **$0.002** ($2 / 1,000) | per output image | https://replicate.com/nightmareai/real-esrgan | VERIFIED | Now billed per output, not per second. T4. Example run took about 2.6 s for a 2x upscale. |
| Replicate | philz1337x/clarity-upscaler | ≈ **$0.019** (52 runs/$1) | per run (≈17 s on A100 40GB at $0.00115/s) | https://replicate.com/philz1337x/clarity-upscaler | VERIFIED | Diffusion-based, so slow and costly |
| Replicate | recraft-ai/recraft-crisp-upscale | **$0.006** ($6 / 1,000) | per output image | https://replicate.com/recraft-ai/recraft-crisp-upscale | VERIFIED | Official model. Example run took about 9 s. |
| Replicate | recraft-ai/recraft-creative-upscale | $0.30 | per output image | https://replicate.com/recraft-ai/recraft-creative-upscale | VERIFIED | Generative upscale |
| Replicate | bria/remove-background | **$0.018** | per output image | https://replicate.com/bria/remove-background | VERIFIED | Official, commercially licensed (Bria RMBG). Example run took about 7 s. |
| Replicate | men1scus/birefnet | ≈ $0.0014 (714/$1) | per run (A100 80GB, about 1 s) | https://replicate.com/men1scus/birefnet | VERIFIED | Cold boots are slow: an example had a 69 s total vs 11.5 s predict |
| Replicate | 851-labs/background-remover | ≈ **$0.00045** (2,222/$1) | per run (T4, about 0.65 s predict) | https://replicate.com/851-labs/background-remover | VERIFIED | Cheapest option. Check the model licence. |
| Replicate | lucataco/remove-bg | ≈ $0.00041 (2,439/$1) | per run (T4) | https://replicate.com/lucataco/remove-bg | VERIFIED | |
| Replicate | black-forest-labs/flux-kontext-pro | **$0.04** (25/$1) | per output image | https://replicate.com/black-forest-labs/flux-kontext-pro | VERIFIED | Example run took about 4.4 s |
| Replicate | black-forest-labs/flux-kontext-max | $0.08 | per output image | https://replicate.com/black-forest-labs/flux-kontext-max | VERIFIED | |
| Replicate | topazlabs/image-upscale | $0.08 | per "unit" (scales with output MP) | https://replicate.com/topazlabs/image-upscale | VERIFIED (unit definition not checked) | |

**Caveat**: the per-second "≈$X per run" figures for community models are p50 values. Cold boots of community models are billed only for predict time on public models. They still add large **latency**, e.g. the 69 s BiRefNet example above.

---

## 2. fal.ai

**Pricing model**: Model APIs are **output-based**: per image, per **megapixel**, per second of video, or per "compute second" for some legacy open models. Serverless/Compute, where you deploy your own app, is billed **per GPU-hour**. Source: https://fal.ai/pricing (VERIFIED).

### GPU (https://fal.ai/pricing, VERIFIED)
| Provider | SKU | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| fal | H100 80GB | $4.50 list / from $2.49 | /h | fal.ai/pricing | VERIFIED | "As low as" pricing needs commitment |
| fal | H200 141GB | $6.00 / from $2.99 | /h | fal.ai/pricing | VERIFIED | |
| fal | RTX PRO 6000 96GB | $4.00 / from $1.99 | /h | fal.ai/pricing | VERIFIED | |
| fal | B200 | $7.99 / from $5.49 | /h | fal.ai/pricing | VERIFIED | |
| fal | A100 / A6000 / L4 | not listed | | fal.ai/pricing | n/a | No small GPUs are offered for custom deploys |

### Model endpoints (each model page, VERIFIED unless noted)
| Provider | Endpoint | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| fal | fal-ai/esrgan | **$0.00111** | per compute second (A6000) | https://fal.ai/models/fal-ai/esrgan | VERIFIED | 2–5 s gives ≈ $0.002–0.0056 per image |
| fal | fal-ai/birefnet (and /v2) | shown as "$0 per compute second" | per compute second (A100) | https://fal.ai/models/fal-ai/birefnet | UNVERIFIED | Public JSON shows `price: 0` with `enterprise_status: pending`, which looks like a placeholder. Expect roughly the A100 rate (~$0.001/s), so ≈$0.001 per image. Check logged in. |
| fal | fal-ai/aura-sr (4x GAN) | **$0.001** (README) | per compute second (A100) | https://fal.ai/models/fal-ai/aura-sr | UNVERIFIED (README table; the widget shows $0) | |
| fal | fal-ai/clarity-upscaler | **$0.03** | per **megapixel** (output) | https://fal.ai/models/fal-ai/clarity-upscaler | VERIFIED | 4x of a 1 MP input gives a 16 MP output, about **$0.48/image**. Expensive for print sizes. |
| fal | fal-ai/seedvr/upscale/image | **$0.001** | per megapixel | https://fal.ai/models/fal-ai/seedvr/upscale/image | VERIFIED | 16 MP output costs ≈ $0.016. 36 MP (A4 at 300 dpi ≈ 8.7 MP; A3 ≈ 17.4 MP) costs ≈ $0.036. |
| fal | fal-ai/flux-pro/kontext | **$0.04** | per image | https://fal.ai/models/fal-ai/flux-pro/kontext | VERIFIED | Same as Replicate |
| fal | fal-ai/bria/background/remove | **$0.018** (no prompt) / $0.03 (with prompt) | per image | https://fal.ai/models/fal-ai/bria/background/remove | VERIFIED | Same as Replicate |
| fal | fal-ai/recraft/upscale/crisp | **$0.004** | per image | https://fal.ai/models/fal-ai/recraft/upscale/crisp | VERIFIED | Cheaper than Replicate's $0.006 |
| fal | fal-ai/recraft/upscale/creative | $0.25 | per image | https://fal.ai/models/fal-ai/recraft/upscale/creative | VERIFIED | |
| fal | fal-ai/topaz/upscale/image | $0.08 (≤24 MP), $0.16 (≤48 MP), $0.32 (≤96 MP) | per image | https://fal.ai/models/fal-ai/topaz/upscale/image | VERIFIED | Premium upscaler for print |
| fal | fal-ai/imageutils/rembg | "$0" per compute second (A6000) | per compute second | https://fal.ai/models/fal-ai/imageutils/rembg | UNVERIFIED (placeholder) | |

---

## 3. Serverless GPU, billed per second

### Modal (https://modal.com/pricing, VERIFIED)
| Provider | SKU | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| Modal | T4 | $0.000164 | /s (≈$0.59/h) | modal.com/pricing | VERIFIED | |
| Modal | L4 | **$0.000222** | /s (≈$0.80/h) | modal.com/pricing | VERIFIED | |
| Modal | A10 | **$0.000306** | /s (≈$1.10/h) | modal.com/pricing | VERIFIED | |
| Modal | A100 40GB | $0.000583 | /s (≈$2.10/h) | modal.com/pricing | VERIFIED | |
| Modal | A100 80GB | $0.000694 | /s (≈$2.50/h) | modal.com/pricing | VERIFIED | |
| Modal | L40S | $0.000542 | /s (≈$1.95/h) | modal.com/pricing | VERIFIED | |
| Modal | H100 | $0.001097 | /s (≈$3.95/h) | modal.com/pricing | VERIFIED | |
| Modal | CPU / RAM | $0.0000131 per physical core-s; $0.00000222 per GiB-s | /s | modal.com/pricing | VERIFIED | Billed on top of the GPU price |
| Modal | Plans | Starter $0 + $30/mo credits; Team $250/mo + $100 credits | /mo | modal.com/pricing | VERIFIED | |
| Modal | Region pinning | ×1.15 for a broad region (e.g. "eu"), ×1.75 for a narrow one (e.g. "eu-west") | multiplier | https://modal.com/docs/guide/region-selection | VERIFIED | Needed for EU data residency |

### RunPod Serverless (https://www.runpod.io/pricing and https://www.runpod.io/product/serverless, VERIFIED)
The pricing page now shows **one hourly rate per tier**, which is the flex/standard rate. Per-second values below are $/h ÷ 3600. Active workers are always-on and discounted, but the docs now say active pricing is "through sales". The docs search snippet still shows the older active rate for 16GB, $0.00011/s (about 30% off flex).

| Provider | Tier (GPUs) | Flex price | Active price | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| RunPod SLS | 16GB (A4000/A4500/RTX 4000/RTX 2000) | $0.58/h = **$0.000161/s** | ~$0.00011/s | runpod.io/pricing; docs.runpod.io/serverless/pricing | Flex VERIFIED; active UNVERIFIED | |
| RunPod SLS | 24GB (L4/A5000/3090) | $0.69/h = **$0.000192/s** | sales | same | Flex VERIFIED | |
| RunPod SLS | 24GB PRO (4090) | $1.10/h = $0.000306/s | sales | same | VERIFIED | |
| RunPod SLS | 32GB (RTX PRO 4500 Blackwell) / 32GB PRO (5090) | $1.15 / $1.58 per h | sales | same | VERIFIED | |
| RunPod SLS | 48GB (A6000/A40) | $1.22/h = $0.000339/s | sales | same | VERIFIED | |
| RunPod SLS | 48GB PRO (L40/L40S/6000 Ada) | $1.75/h = $0.000486/s | sales | same | VERIFIED | |
| RunPod SLS | 80GB (A100) | $2.72/h = $0.000756/s | sales | same | VERIFIED | |
| RunPod SLS | 80GB PRO (H100) | $4.79/h = $0.001331/s | sales | same | VERIFIED | |
| RunPod SLS | Storage | container disk ~$0.10/GB-mo; network volume $0.07/GB-mo (<1 TB) | | https://docs.runpod.io/serverless/pricing | VERIFIED | Default spend cap is $80/h |

Billing runs from worker start to full stop, rounded up to the second. **Cold start**, i.e. loading the model into VRAM, is billed. The image pull and downloads of cached models are not. The default idle timeout of 5 s is also billed. FlashBoot is marketed as "sub-200ms" cold start, a vendor claim, and only helps when a recently used worker is available.

### Others (brief)
| Provider | SKU | Price | Unit | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| Cerebrium | T4 / L4 / A10 / L40S | $0.000164 / $0.000222 / $0.000306 / $0.000542 | /s | https://www.cerebrium.ai/pricing | VERIFIED | Same as Modal for these GPUs. Hobby plan is free; Standard is $100/mo. The page states no EU region. |
| Cerebrium | A100 40 / A100 80 / H100 | $0.000555 / $0.000583 / $0.000944 | /s | same | VERIFIED | |
| Beam | RTX 4090 serverless | $0.000192/s (~$0.69/h) | /s | https://www.beam.cloud/pricing | VERIFIED | Developer plan is $20/mo including $20 credits |
| Beam | H100 serverless | $0.000972/s | /s | same | VERIFIED | On-demand from $1.83/h (H100 PCIe) and $1.36/h (A100 80GB) |

### Vast.ai marketplace (public offers API snapshot, 2026-10-26, 1-GPU on-demand rentable offers; response capped at 64 offers)
| Provider | GPU | min / p25 / **median** / p75 $/h | EU-geo median | Source | Confidence | Notes |
|---|---|---|---|---|---|---|
| Vast.ai | RTX 4090 | 0.35 / 0.42 / **0.47** / 0.57 | 0.54 | https://console.vast.ai/api/v0/bundles/ (public) ; https://vast.ai/pricing | VERIFIED (live snapshot, volatile) | Aggregators (computeprices.com, Aug 2026) report ~$0.29–0.31 on-demand and ~$0.15 interruptible |
| Vast.ai | RTX 3090 | 0.12 / 0.18 / **0.22** / 0.27 | 0.26 | same | VERIFIED snapshot | |
| Vast.ai | RTX A4000 | 0.07 / 0.09 / **0.11** / 0.12 | 0.11 | same | VERIFIED snapshot | Enough for ESRGAN and BiRefNet |
| Vast.ai | L4 | 0.11 / 0.36 / **0.36** / 0.36 (n=8) | 0.36 | same | VERIFIED snapshot | |
| Vast.ai | A40 | median 0.54 (n=4) | n/a | same | VERIFIED snapshot | |
| Vast.ai | RTX 5090 | 0.40 / 0.60 / **0.72** / 0.99 | 0.91 | same | VERIFIED snapshot | |
| Vast.ai | A100 SXM4 | 0.40 / 0.60 / **0.80** / 0.99 | 1.06 | same | VERIFIED snapshot | |
| Vast.ai | H100 SXM | median 2.40 (n=5) | 3.14 | same | VERIFIED snapshot | |

Vast.ai bills per second. Interruptible instances are "50%+ cheaper". Hosts are third parties with variable reliability and security, so do not put customer PII there without encryption. Storage and bandwidth are billed per host and were not captured here.

### Cold-start caveats for this workload
- Real-ESRGAN weights are about 65 MB and BiRefNet about 0.9 GB. Loading them takes roughly 2–10 s on top of container start; on Modal or RunPod a full cold start is typically 5–30 s depending on image size (UNVERIFIED rule of thumb). On Replicate, the BiRefNet example showed a 69 s total for an 11.5 s prediction.
- **Modal**: the default `scaledown_window` is 60 s, and idle warm time is billed. `min_containers=1` on an L4 costs about $0.000222 × 2.6M s ≈ **$584/mo** (×1.15 for EU), plus CPU and RAM. Memory snapshots cut start time.
- **RunPod**: the default 5 s idle timeout is billed. One always-on 24GB flex worker costs about $0.69 × 730 ≈ **$504/mo** before any active discount. FlashBoot helps only for warm-ish workers.
- **Replicate private deployments** bill for all online time, idle included. Public models bill predict time only, but cold starts on rarely used community models can take minutes.
- Bundle upscale and background removal in **one container** so a job pays a single cold start and reuses the GPU.

---

## 4. Persistent GPUs (monthly ballpark, 730 h)

| Provider | SKU | Price | Unit | ≈ per month | Source | Confidence | Notes |
|---|---|---|---|---|---|---|---|
| RunPod Pods | RTX 4090 Community / Secure | $0.34 / $0.89 | /h | $248 / $650 | https://www.runpod.io/pricing | VERIFIED (Community rate taken from page structured data) | EU DCs exist (e.g. EU-RO, EU-SE, EU-CZ, EU-NL), but region availability was not verified today |
| RunPod Pods | L4 Community / Secure | $0.44 / $0.59 | /h | $321 / $431 | same | VERIFIED | |
| RunPod Pods | A40 Community / Secure | $0.35 / $0.59 | /h | $256 / $431 | same | VERIFIED | |
| RunPod Pods | A100 80GB PCIe Community / Secure | $1.19 / $1.79 | /h | $869 / $1,307 | same | VERIFIED | SXM is $1.39 / $1.79 |
| RunPod Pods | H100 80GB PCIe / SXM (Community) | $1.99 / $2.69 | /h | $1,453 / $1,964 | same | VERIFIED | Secure is $2.89 / $3.99 |
| Hetzner | **GEX45**: RTX PRO 4000 Blackwell SFF 24 GB, i5-13500, 64 GB | **€214/mo** + **€209 setup** (or €0.3429/h) | /mo | €214 | https://www.hetzner.com/dedicated-rootserver/matrix-gpu/ | VERIFIED | **Replaces GEX44**, which is no longer listed. Location HEL1 (Finland). |
| Hetzner | **GEX63**: RTX PRO 6000 Blackwell Max-Q 96 GB | €999/mo + €999 setup | /mo | €999 | same | VERIFIED | HEL1 |
| Hetzner | **GEX131**: RTX PRO 6000 Blackwell Max-Q 96 GB, Xeon Gold 5412U, 256 GB+ | from €1,499/mo + €1,499 setup | /mo | €1,499 | same | VERIFIED | **Replaces GEX130** (RTX 6000 Ada), which is no longer listed. FSN1 (Germany) and HEL1. |
| Hetzner | GEX44 (RTX 4000 SFF Ada 20 GB) | historically €184/mo + setup | /mo | | not on official page today | STALE? | Discontinued or not listed as of 2026-10-26 |
| Hetzner | GEX130 (RTX 6000 Ada 48 GB) | historically ~€813–940/mo | /mo | | not on official page today | STALE? | Discontinued or not listed |
| Lambda | A10 24GB 1x | $1.29 | /h | $942 | https://lambda.ai/pricing | VERIFIED | US regions only; no EU region known (UNVERIFIED) |
| Lambda | A6000 48GB 1x | $1.09 | /h | $796 | same | VERIFIED | |
| Lambda | A100 40GB 1x | $1.99 | /h | $1,453 | same | VERIFIED | |
| Lambda | H100 PCIe / SXM 1x | $3.29 / $4.29 | /h | $2,402 / $3,132 | same | VERIFIED | |
| Lambda | GH200 96GB | $2.29 | /h | $1,672 | same | VERIFIED | |
| Vast.ai | RTX 4090 median | $0.47 | /h | ≈$343 | Vast API snapshot | VERIFIED snapshot | Varies by host. Reserved terms are up to 50% off. |
| Paperspace (DO) | n/a | not checked | | | | | DigitalOcean's GPU Droplets have replaced Paperspace; Amsterdam (AMS) region exists (UNVERIFIED) |

**Data residency and latency to Armenia** (all UNVERIFIED rule of thumb; measure before deciding):
- Yerevan has the best round-trip times to Frankfurt, Vienna and Amsterdam, roughly 50–80 ms.
- Helsinki (Hetzner HEL1) is roughly 70–100 ms.
- US-East is about 150–180 ms and US-West about 220+ ms.
- GPU time is 1–6 s per job, so RTT and upload of 5–30 MB images matter less than the GPU itself. Upload bandwidth from Armenian ISPs is the real bottleneck.
- EU hosting (Hetzner FSN1/HEL1, Modal "eu" ×1.15, RunPod EU DCs) gives GDPR-grade processing. Armenia's personal data law (2015) allows cross-border transfer to countries with adequate protection.
- Replicate and fal run mostly in US datacenters, so images leave the EU/AM region. Note this in the privacy policy and DPA.

---

## 5. Worked estimate: cost per 1,000 images (4x upscale + background removal)

**Assumptions**
- 4x Real-ESRGAN takes 2–5 s per image on an L4 or A10 (1–2 MP input, 16–32 MP output). BiRefNet or RMBG takes 0.5–1 s. Total GPU time is **2.5–6 s per image** in one container.
- Overhead covers cold starts, idle timeout and failed jobs. It is modelled as +30% for serverless at moderate traffic. At very low traffic it can be +100% or more.
- Modal CPU and RAM add-on: 2 cores + 16 GiB ≈ $0.0000617/s.

| Option | Calculation | GPU-only / 1k | With ~30% overhead / 1k | Confidence |
|---|---|---|---|---|
| **RunPod Serverless 24GB flex (L4)** | $0.000192/s × 2.5–6 s | $0.48–1.15 | **$0.62–1.50** | Prices VERIFIED; timings assumed |
| RunPod Serverless 16GB flex | $0.000161 × 2.5–6 (slower GPU, likely 4–8 s) | $0.64–1.29 | $0.84–1.68 | as above |
| **Modal L4** (+CPU/RAM, EU ×1.15) | ($0.000222 + 0.0000617) × 1.15 × 2.5–6 s | $0.82–1.96 | **$1.07–2.55** | as above |
| Modal A10 (EU ×1.15) | ($0.000306 + 0.0000617) × 1.15 × 2.5–6 | $1.06–2.54 | $1.37–3.30 | as above |
| Cerebrium L4 | $0.000222 × 2.5–6 (+CPU/RAM, not modelled) | $0.56–1.33 | $0.72–1.73 | as above |
| **Replicate**: real-esrgan ($0.002/img) + 851-labs bg remover (~$0.00045) | 2.00 + 0.45 | | **≈ $2.45** | VERIFIED |
| Replicate: real-esrgan + **bria/remove-background** ($0.018) | 2.00 + 18.00 | | **≈ $20.00** | VERIFIED |
| Replicate: recraft-crisp-upscale ($0.006) + 851-labs bg | 6.00 + 0.45 | | ≈ $6.45 | VERIFIED |
| fal: esrgan ($0.00111/s × 2–5 s) + birefnet (~$0.001/s × 1 s, unverified) | 2.2–5.6 + ~1 | | **≈ $3.2–6.6** | Mixed |
| fal: recraft crisp ($0.004) + bria RMBG ($0.018) | 4 + 18 | | ≈ $22 | VERIFIED |
| fal: seedvr upscale (16 MP × $0.001) + bria | 16 + 18 | | ≈ $34 | VERIFIED |
| fal: clarity-upscaler (16 MP × $0.03 = $0.48/img) + bria | 480 + 18 | | **≈ $498** | VERIFIED (avoid for 4x print) |
| **Hetzner GEX45** (€214/mo, ~3.5 s/img, capacity ≈ 750k img/mo at 100%) | €214 ÷ volume | at 10k img/mo: **€21.4**; at 50k: €4.3; at 200k: €1.07 | (+€209 setup once) | Price VERIFIED; throughput assumed |
| Vast.ai RTX 3090 median ($0.22/h ≈ $163/mo) as always-on | $163 ÷ volume | 10k/mo: $16; 100k/mo: $1.6 | | Snapshot VERIFIED |
| RunPod pod RTX 4090 Community ($248/mo) | | 10k/mo: $24.8; 100k/mo: $2.5 | | VERIFIED |

**Takeaways**
1. Self-hosting open models on **per-second serverless** costs about **$0.6–2.6 per 1,000 images**. That is about 1–4× cheaper than Replicate's cheapest per-output bundle (≈$2.45/1k), and **10–30× cheaper** than commercial-licence APIs such as Bria RMBG ($18/1k) or Recraft upscale ($4–6/1k).
2. **Megapixel-billed upscalers** such as fal clarity ($0.03/MP) and SeedVR ($0.001/MP) scale with output size. Print outputs of 16–36 MP make clarity prohibitively expensive (≈$0.5–1.1/img). Price print-size upscales against per-image (Recraft crisp) or self-hosted options.
3. A **persistent GPU** (Hetzner GEX45 at €214/mo, EU) beats serverless only above roughly **150–250k images/month**, comparing €214 against ~$1–1.5/1k. Below that, use serverless with scale-to-zero, plus Replicate or fal as fallback and for premium or generative models (FLUX Kontext Pro $0.04/img on both).
4. **Licensing caveat**: BiRefNet is MIT. Real-ESRGAN is BSD-3. Bria RMBG-2.0 weights are non-commercial unless you pay Bria, which is why its API costs $0.018 (UNVERIFIED licence details; check before self-hosting).

---

# KANA Print AI — Questions Requiring Founder Data

**Status 2026-10-27:**
- **Answered:** Q1 (two reference TIFFs + source PNGs), Q2 (CMYK, Coated FOGRA27), Q4 (Contract 1–2 px per job, white only, soft edge; see `research/reference_tiff_kenzo.md`).
- **Partly answered:** Q5 (Maintop prints our W1 TIFFs; the Maintop version, printer model and PNG import are still needed).
- **Open:** Q3, Q6–Q10.

Only items that cannot be answered by research. None of them block the M1 harness. The blocking column says what each one gates.

| # | Question / data needed | Why | Blocks |
|---|---|---|---|
| Q1 | **Reference files:** one source PNG/JPG + the Photoshop TIFF made from it that prints correctly with W1 (and, if possible: the same as `w1`; one RGB and one CMYK version; a small W1 test patch at 100/75/50/25/0 % ink). Plus a screenshot of the Photoshop Channels panel and the TIFF save dialog (compression, byte order, "save transparency", layers). | Only these settle the spot encoding, polarity and resource set (ADR-04) | M3 completion, Gate G1 |
| Q2 | Is your normal Photoshop document **RGB or CMYK** when you save for Maintop? Which colour profile? | Encoder colour mode; colour claims | G1 |
| Q3 | **20 consented artworks** per BENCHMARK_PLAN §1, with print width (mm), garment colours and consent scope (`local_only` or which hosted providers are allowed) | Benchmark dataset | Gate G0/G2 |
| Q4 | Exact **choke procedure**: is "Contract 1–2 px" applied to the white channel only, or to the artwork selection too? At what document DPI? Do you ever halftone the white? | Prepress presets (ADR-03) | Swatch card design (M6) |
| Q5 | **Maintop version** (e.g. 6.1), printer model/head, the PrintExp version, and whether `W1` vs `w1` maps to different printers or profiles in your shop. Can Maintop import a transparent PNG on your PC (yes/no)? | Case sensitivity, PNG path (AUDIT S1-1, S1-3) | G1 |
| Q6 | Approximate **material cost per A4 test print** (film + ink + powder + garment) and how many test prints you can do in weeks 3–5 | Budget for E3/E6 | Print rounds |
| Q7 | **Operator time today:** typical minutes per customer artwork in Photoshop, and the share of jobs needing heavy repair | Baseline for G2 value metric | G2 |
| Q8 | Which entity would sell (existing KANA Group company?), and is it registered for turnover tax or VAT? Do you already have an Ameriabank merchant account or another acquiring bank? | Payments path; fiscal receipts | Stage C only |
| Q9 | Framework preference for the later web app: React/Next.js or Vue/Nuxt? (non-blocking; default Next.js) | ADR-01 | Stage C only |
| Q10 | Dev machine GPU (model/VRAM), if any | Whether HAT/SeedVR2 run locally or need serverless | M4 speed only |

Research-answered (no need to ask): Stripe is not available in Armenia; `kanaprint.ai` appeared unregistered on 2026-10-26; Ameriabank vPOS API operations and published fees; model licences. See `docs/research/`.

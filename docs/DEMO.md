# Investor demo: how to run it (T-415, ADR-18)

The demo is local or private only. There are no accounts and no payments. Uploaded files are deleted after 24 h.

## Once

```bash
# Python engine + API + SVG (from the repo root)
uv sync --extra dev --extra api --extra vector          # or: .venv/bin/uv sync --inexact ...
# Web (Node 24+ LTS; tested on Node 26.13 and pnpm 12)
pnpm install
```

## Run

```bash
pnpm dev            # engine on 127.0.0.1:8000 and web on http://localhost:3000
```

Production-like web build: `pnpm build && pnpm --filter web start` (run the engine with `pnpm dev:engine`).

- **Web:** `apps/web` (Next.js 16, Tailwind 4, shadcn/ui, next-intl hy/en). `/api/*` goes to the engine through rewrites (`ENGINE_URL`, default `http://127.0.0.1:8000`).
- **Engine API:** `services/engine-api` (FastAPI around `kana_engine.pipeline`); see its README for the settings.
- **TIFF + W1** needs the shop CMYK profile from a reference TIFF (`KANA_ICC_FROM`, default `dataset/reference/Kenzo dem 10x6 3 hat.tif`). Without it, the TIFF button explains why it is unavailable.

## What the demo does

1. **Upload** a PNG, JPEG or WebP (up to 40 MB) and choose the print width in cm. Paste with Ctrl+V also works.
2. **The engine picks the route:**
   - a transparent PNG goes to J1 repair;
   - a drawn checkerboard goes to J1;
   - a plain background goes to R2 extraction, checked by the guard;
   - otherwise the background is kept and the reason is shown.
3. **Finishing:** stray specks are removed and the empty border is trimmed.
   - **Flat artwork:** J3a restores and enlarges it.
   - **Detailed artwork** (illustrations, photos; J3a refuses): enlarged with **local Real-ESRGAN x4plus** (BSD-3, free, CPU, about 2–3 min with one thread per physical core) when the source is under 1.2 MP and needs more than 1.4×. The faster anime-6B model was dropped: it invents shapes inside small JPEG letters. Only the colours go through the model; the alpha from extraction is enlarged on its own (ADR-17).
   - **Otherwise:** Lanczos to 300 DPI.
4. **Editor:**
   - before/after slider on a transparent background or on a shirt colour;
   - size and options, with Apply making a new variant from the same upload;
   - an "enclosed areas" choice when R2 lists such areas;
   - the list of changes and warnings;
   - downloads: PNG at 300 DPI, SVG (flat art), and TIFF + W1 with an explicit 1 or 2 px choke.

## Limits shown honestly in the UI

- Complex or photo backgrounds are kept. AI background removal comes after the demo.
- Generator-smeared strokes cannot be redrawn without AI (Mode B).
- Results are EXPERIMENTAL. Every change is listed so the user can review it.

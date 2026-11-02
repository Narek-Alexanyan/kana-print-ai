# Engine API (investor demo, T-415)

This is a FastAPI wrapper around `kana_engine.pipeline`. The code lives in `src/kana_engine/api/app.py`; this folder only holds the launcher. See ADR-18 for the demo limits: no accounts, no payments, no public deployment.

```bash
uv sync --extra api --extra vector          # once
./services/engine-api/run.sh                # http://127.0.0.1:8000/api/health
```

| Variable | Default | Meaning |
|---|---|---|
| `KANA_DEMO_DIR` | `runs/demo-jobs` | job files (git-ignored), deleted after the TTL |
| `KANA_DEMO_TTL_HOURS` | `24` | how long job files are kept |
| `KANA_ICC_FROM` | `dataset/reference/Kenzo dem 10x6 3 hat.tif` | reference TIFF whose CMYK profile TIFF + W1 uses (read-only) |
| `KANA_DEMO_WORKERS` | `2` | parallel jobs |

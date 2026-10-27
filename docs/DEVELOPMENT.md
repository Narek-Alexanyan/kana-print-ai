# Development workflow

## Setup

```bash
# uv (https://docs.astral.sh/uv/) installs the exact versions from uv.lock
uv sync --locked --extra dev                 # engine + test/lint tools
uv sync --locked --extra dev --extra sr      # + torch CPU and spandrel for Real-ESRGAN (~200 MB)
uv run kana-lab models fetch all             # optional weights (~85 MB, SHA-256 verified)
uv run kana-lab doctor
```

The pip/virtualenv path in the README still works (`pip install -e ".[dev]"`), but it is not locked.

## Checks (the same as CI)

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy
uv run pytest -q
python scripts/check_tracked_files.py     # nothing that must stay local is tracked
```

Tests that need the founder's Photoshop references (`dataset/reference/`) run locally and skip in CI. CI instead checks the committed structure signature in `tests/golden/`.

## Branches, commits, pull requests

- `main` is always green and deployable as a library. Do not commit to it directly after the initial setup.
- One task card / Issue = one branch:
  - `feat/<issue>-<slug>`
  - `fix/<issue>-<slug>`
  - `docs/<slug>`
  - `chore/<slug>`
  - `refactor/<slug>`
- **Conventional Commits:**
  - format: `type(scope): summary`;
  - types: `feat fix refactor test docs chore perf`;
  - scopes: `core adapters prepress qa tiff lab cli ci deps`.
- Open a PR with the template filled in. **Squash-merge** after CI is green.
- **Never:** force-push to `main`, rewrite published history, or commit with `--no-verify` to bypass checks.
- GitHub's free plan does not enforce branch protection on private personal repositories. The rule above is followed by convention. If the account has Pro/Team, enable "require PR + passing CI" on `main`.

## Data protection (hard rules)

| Never in git | Where it lives |
|---|---|
| Customer artwork, Photoshop references, Maintop test files | `dataset/` (git-ignored) |
| Model weights | `models/` (git-ignored; fetched by checksum) |
| Benchmark outputs | `runs/` (git-ignored) |
| Secrets, API keys, tokens | environment variables / a local `.env` (git-ignored); never in code, docs or chat |

`.gitignore` denies image, TIFF, PSD, PDF and weight files everywhere except `tests/fixtures/` (small synthetic files only). `scripts/check_tracked_files.py` enforces this in CI. If a forbidden file is ever committed, stop and tell the founder. History rewriting needs explicit approval.

## Paid services

No paid API call without explicit founder approval for that run ($25/run cap, $60 month-one cap). CI has no secrets; hosted adapters must skip cleanly when their key is absent.

## Releases

Not yet. The engine version is `kana_engine.__version__`; tag `vX.Y.Z` on `main` when the internal tool (M10) is first used for real jobs.

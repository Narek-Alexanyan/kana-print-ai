# CLAUDE.md — rules for AI agents in this repository

KANA Print AI prepares customer artwork for DTF printing at KANA (Armenia). It runs on Maintop / HosonSoft PrintExp, which needs Photoshop-style CMYK TIFFs with a spot channel `W1` for white ink. Today the project is a Python engine + CLI (`kana-lab`). The web app and payments come later, and only after the gates.

## Read first

- `SPEC.md`: product spec (canonical).
- `docs/ARCHITECTURE.md`: as-built layout and import rules.
- `docs/ROADMAP.md`: status and gates.
- `docs/BACKLOG.md`: task cards.
- `docs/ADRS.md`: decisions.
- `docs/research/reference_tiff_kenzo.md`: how the Photoshop/Maintop TIFF works and what was proven.

## Hard rules

1. **Never modify, move or delete** anything in `dataset/` (customer artwork, Photoshop references, Maintop test files), `models/` or `runs/` without the founder's approval. Open reference files read-only.
2. **Never commit** images, TIFF/PSD, weights, dataset/runs content or secrets. Run `python scripts/check_tracked_files.py` before committing.
3. **No paid API calls** without explicit founder approval per run ($25/run, $60 month-one cap). Tests and CI must run without credentials.
4. **No web app, accounts, payments, subscriptions or mobile** until gate G3 and explicit approval.
5. **`SPEC.md` is not edited directly.** Propose changes in a separate document first.
6. **Gate thresholds** (`docs/BENCHMARK_PLAN.md`) are not changed after results are seen without documented approval. Report gate status accurately. G1 today: Photoshop spot recognition and Maintop printing passed; the formal side-by-side comparison is pending.
7. **No force-push, no history rewriting.** Push and create remote resources only with the founder's approval. Never ask for passwords or tokens in chat; the founder authenticates interactively (`gh auth login`).

## Domain terms (do not confuse)

- **Contract / choke / "shrink" the white:** Photoshop *Select → Modify → Contract* by 1 or 2 px before making W1.
  - In code: `prepress.white_from_alpha(alpha, r)`; CLI `--choke-px` (required for `tiff make`, never assumed).
  - It is per job and affects W1 only.
- **Compression:** LZW/ZIP *file* compression of the TIFF. It is unrelated to Contract.
- **W1:** the spot channel for white ink. It is stored inverted (0 = full ink). Its name and case come from the printer profile and are never normalised (`W1` ≠ `w1`).
- **Margins:** no automatic transparent margins (ADR-15).

## Protect the TIFF/W1 behaviour

These tests must stay green; they encode what printed correctly:
- `tests/test_tiff.py`;
- `tests/test_choke.py`;
- `tests/test_golden_tiff.py`.

Never "fix" the encoder to make a test pass without understanding why it failed. Run the reference-based tests locally when the files exist.

## Code conventions

- Python ≥ 3.12, `src/` layout, absolute imports (`from kana_engine.core.errors import …`). Respect the import rules in `tests/test_architecture.py`.
- Errors: raise `KanaError(ErrorCode.X, message, stage)` for expected failures. The CLI turns them, `OSError` and `ValueError` into one `error:` line and exit 2.
- Logging: `logging.getLogger(__name__)` with `extra=fields(...)`. Results go to stdout; logs go to stderr.
- Every third-party model has a licence record in `adapters/registry.py`; non-commercial weights are refused.
- Add a package only when it has code. Experiments go in `research/` with a header, never into `src/`.

## Workflow

- Use `uv sync --locked --extra dev`; check with `uv run ruff check . && uv run ruff format --check . && uv run mypy && uv run pytest -q`.
- One task = one branch (`feat/<issue>-<slug>`) = one PR; use Conventional Commits; squash-merge when CI is green. See `docs/DEVELOPMENT.md`.
- Run the tests after every significant refactoring step.

## Communication

The founder is a senior TypeScript developer and runs the print shop. Be concise, state results first, and report test results and anything skipped honestly.

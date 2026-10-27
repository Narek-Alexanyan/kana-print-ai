# R0 — Architecture Audit & Repository Foundation

**Date:** 2026-10-27 · **Author:** Claude (technical lead role) · **Status:** audit complete; safe steps implemented (see §7)

**Scope:** the R0 task "Repository Foundation, Architecture Refactoring & GitHub Workflow", compared against:
- the real repository;
- `SPEC.md`;
- `docs/ADRS.md`;
- M1–M3 code, CLI and tests.

> **Note on the source task:** the earlier R0 text was not available in this session; it is not in the repository or the conversation. This audit therefore critiques R0 as restated in the founder's 2026-10-27 brief: feature-first / Feature-Sliced structure, repository restructuring, GitHub workflow, docs as one source of truth, and engineering quality. If the original contained requirements not listed here, they need a separate check.

---

## 1. Current project problems

Repository state on 2026-10-27, before R0:

| Area | State |
|---|---|
| Size | ~2,800 lines of Python in `src/kana_engine` (20 modules + `tiff/` with 7), ~1,000 lines of tests (57 passing), ~2,500 lines of docs |
| Data on disk | 529 MB of `dataset/` (customer and reference files), 82 MB of model weights, 13 MB of `runs/` |

| # | Problem | Severity | Evidence |
|---|---|---|---|
| P1 | **Not a git repository.** No history, no safety net for refactoring, no CI | High | `git status` fails |
| P2 | **Undeclared runtime dependencies.** `tifffile` and `imagecodecs` are imported (TIFF encoder, inspector) but missing from `pyproject.toml`. A clean install breaks `kana-lab tiff …` | High | `src/kana_engine/tiff/*.py` vs `[project].dependencies` |
| P3 | **No lock file, no tested Python matrix.** Only `>=` bounds. Developed on Python 3.14, declared `>=3.12`, never run on 3.12 | Medium | `pyproject.toml` |
| P4 | **No linter, formatter or type checker** | Medium | no Ruff/mypy config |
| P5 | **Product engine and benchmark lab are mixed in one flat package.** `runner`, `worker`, `report`, `manifest`, `schema`, `fixtures`, `pipelines` (lab infrastructure) sit next to `ingest`, `prepress`, `tiff`, `adapters` (reusable engine). The future SaaS worker must import the engine without pulling in the lab | Medium | `src/kana_engine/` listing |
| P6 | **Model integrations are scattered.** Licence metadata in `adapters.py`, weight download in `models_store.py`, Real-ESRGAN inference in `sr.py`, class routing in `pipelines.py`. M4 adds four model families; without one home they would spread further | Medium | imports graph |
| P7 | **Docs describe the plan before any code existed.** Examples: `IMPLEMENTATION_PLAN.md` says "No product code has been written"; ADR-04 is still "Open — BLOCKER"; README is titled "(M1)". There is no `CLAUDE.md`, and a one-off `CLAUDE_AUDIT_PROMPT.md` sits in the root. SPEC §14 asks for `ARCHITECTURE.md` / `DECISIONS.md` / `TASKS.md`, which do not exist under those names | Medium | docs |
| P8 | **Research scripts live inside docs, and docs point at session scratch paths that no longer exist.** `docs/research/poc_w1.py` is superseded by `tiff/encoder.py`; `memtest.py` is evidence for `memory_limits.md` | Low | `docs/research/` |
| P9 | **No structured logging.** Progress and errors go through `print` | Low | `cli.py`, `runner.py` |
| P10 | **CI cannot see the reference TIFFs.** They must never be committed, so reference tests always skip there. Photoshop-parity regressions would only show up on the founder's machine | Medium | `tests/test_tiff.py` (`needs_refs`) |
| P11 | **`.gitignore` covers `dataset/`, `runs/` and `models/*.pth` only.** A TIFF, PSD, `.env` or weight file saved anywhere else would be committed. There is no automated guard | High (before first push) | `.gitignore` |
| P12 | **`tiff make --choke-px` silently defaults to 1 px.** The choke varies per job (1 or 2 px) | Low | `cli.py` |

What is **good** and must be preserved:
- **Typed errors:** every failure maps to an `ErrorCode`.
- **Header-first input limits.**
- **Subprocess isolation** with memory caps.
- **Licence metadata** for every adapter.
- **Deterministic runs** with a JSON Schema for `results.json`.
- **A TIFF writer that reproduces Photoshop's files** byte-for-byte in the RIP-relevant fields.
- **Tests** that pin the Photoshop resource bytes and the W1 Contract rule.

The codebase is small and coherent. **R0 is a re-organisation and hardening, not a rewrite.**

---

## 2. Critique of the R0 task

| R0 element | Assessment | Change |
|---|---|---|
| Feature-first / Feature-Sliced Design for the project | **Partly wrong for Python.** FSD is a frontend method (layers `app/pages/widgets/features/entities/shared` with one-way imports). Its layers have no counterpart in an image-processing library. Forcing them would create empty, artificial folders | Apply FSD **only to the future TS frontend** (Stage C). For the engine, use **capability packages** (spot TIFF, prepress, adapters, QA) over a small shared `core`, with an outer `lab` (benchmark) and `cli`. That keeps the FSD *principles* (cohesion, one-way imports, public entry points) |
| Create folders for future features (enhance, matte, vectorize, reconstruct, export, profiles, cost…) | **Over-engineering.** Empty packages rot and mislead | Create a package only when code arrives (M4 creates matte code inside `adapters/`; M6 turns `prepress.py` into a package) |
| Separate business logic and infrastructure (ports/adapters everywhere) | Correct principle, but full hexagonal layering is overkill for ~3k lines | Use a protocol **only where providers vary**: model adapters (upscaler / matte / vectorizer). Infrastructure (subprocess runner, report HTML, weight download) stays outside the reusable engine (`lab/`) |
| GitHub Issues **and** a technical backlog in docs | Two sources of truth for task state will diverge | Before a remote exists, `docs/BACKLOG.md` holds the task cards. Once the repo exists, each card becomes an Issue, and Issues own status. `BACKLOG.md` then keeps the card text, `ROADMAP.md` the order |
| Branch protection on `main` | GitHub's free plan does **not** enforce branch protection / rulesets on **private personal** repositories (they need Pro/Team). VERIFIED in GitHub docs as of 2025; re-check at setup | Workflow by convention (PRs + green CI); enable protection if the account has Pro/Team |
| "Locked dependencies" | Correct; missing in the repo | `uv.lock` with `uv`; CI installs with `--locked` |
| CI without paid credentials | Correct | Already true; plus a **golden Photoshop-structure signature** (no pixels) committed, so TIFF parity is checked in CI without the reference files (P10) |
| Never commit customer files, weights or secrets | Correct, but `.gitignore` alone is not protection | Default-deny `.gitignore` for images, TIFF/PSD and weights outside test fixtures, **plus a CI guard** that fails the build when such a file is tracked |
| Rename/move everything in one big step | Risky; hard to review | Stepwise moves with `git mv` after an initial snapshot commit; tests after each step |
| Missing from R0 | — | (a) **dependency declaration bug** P2; (b) Python-version matrix; (c) a recorded G1 status; (d) dependency updates (Dependabot); (e) a written rule for what counts as "research" vs product code |

---

## 3. Recommended improvements (decisions)

| ID | Decision | Why |
|---|---|---|
| D1 | Keep **one Python distribution** `kana-engine`, `src/` layout, CLI `kana-lab` with identical commands and options | No user-visible change; the SaaS worker later imports the same package |
| D2 | Split the package into `core` / capability packages / `lab` / `cli`, with **one-way imports enforced by a test** | Low coupling that stays low without a framework |
| D3 | All third-party model code under `adapters/` with a registry (licence, weights, role) | One place to audit licences; M4 plugs in here |
| D4 | `uv` for locking (`uv.lock`); Ruff for lint+format; mypy (lenient, on the package) in CI | Reproducible, fast, free |
| D5 | Stdlib `logging` with an optional JSON formatter (`--log-json`); command results still go to stdout | Structured logs without a dependency; stdout stays machine-readable |
| D6 | Golden structure signature of the Photoshop reference committed under `tests/golden/` (tags, channel names, resource bytes; **no pixels**) | TIFF/W1 regressions caught in CI |
| D7 | Docs: `SPEC.md` = product (unchanged). `docs/ARCHITECTURE.md` = how it is built (from `ARCHITECTURE_PROPOSAL.md` plus the real layout). `docs/ADRS.md` = decisions. `docs/ROADMAP.md` = order (from `IMPLEMENTATION_PLAN.md`). `docs/BACKLOG.md` = task cards. `docs/DEVELOPMENT.md` = workflow. `CLAUDE.md` = rules for AI agents | One home per kind of information; satisfies SPEC §14 by mapping |
| D8 | Superseded material moves to `docs/archive/` (never deleted without approval) | Clean root and docs without losing evidence |
| D9 | Research scripts move to `research/` at the root (outside the package and outside docs), each with a header saying what it proved and which doc cites it | Experiments stay findable and clearly not product code |

---

## 4. Final proposed repository structure

```text
kana-print-ai/
├── .github/
│   ├── workflows/ci.yml            lint + types + tests (3.12, 3.14) + data guard; no secrets
│   ├── ISSUE_TEMPLATE/             feature task, bug, config
│   ├── pull_request_template.md
│   └── dependabot.yml
├── CLAUDE.md                       rules for AI agents working in this repo
├── README.md                       install, commands, layout
├── SPEC.md                         canonical product spec (changes are proposed separately)
├── pyproject.toml + uv.lock
├── scripts/check_tracked_files.py  CI guard: no images/TIFF/weights/secrets tracked
├── src/kana_engine/
│   ├── cli.py                      `kana-lab` (thin: parse args, call features, print)
│   ├── core/                       shared kernel, imports nothing else from kana_engine
│   │   errors.py limits.py imageops.py colour.py ingest.py log.py
│   ├── adapters/                   third-party models with licence metadata
│   │   registry.py weights.py realesrgan.py        (M4: birefnet, isnet_anime, vtracer, hat/dat)
│   ├── prepress.py                 W1 from transparency (Photoshop Contract); package from M6
│   ├── qa.py                       L1 checks + fidelity metrics; package from M7
│   ├── tiff/                       Photoshop spot-channel TIFF: encode, inspect, compare, make, test matrices
│   └── lab/                        benchmark harness (not used by the product path)
│       manifest.py pipelines.py runner.py worker.py schema.py report.py fixtures.py schemas/
├── tests/                          unit + regression; golden/ for structure signatures; no customer data
├── research/                       one-off experiments that produced evidence (not imported anywhere)
├── docs/
│   ├── ARCHITECTURE.md  ADRS.md  ROADMAP.md  BACKLOG.md  DEVELOPMENT.md
│   ├── BENCHMARK_PLAN.md  QUESTIONS.md  AUDIT.md  R0_ARCHITECTURE_AUDIT.md
│   ├── research/                   evidence write-ups (Markdown only)
│   └── archive/                    superseded documents, kept for history
├── dataset/   (git-ignored)        customer artwork, Photoshop references, Maintop test files
├── models/    (git-ignored)        downloaded weights (SHA-256 verified)
└── runs/      (git-ignored)        benchmark outputs
```

**Import rules** (enforced by `tests/test_architecture.py`):
- `core` imports nothing from `kana_engine`.
- `adapters`, `prepress`, `qa` and `tiff` may import `core` (and `prepress`), never `lab` or `cli`.
- `lab` may import anything except `cli`.
- Only `cli` is the composition root.

**Future SaaS (Stage C), not built now:** a separate `web/` TypeScript app (FSD layers apply there) and a `worker` entry point in this package that claims jobs from Postgres and calls the same engine functions as the CLI. The engine API boundary is plain data (paths + pydantic models), so neither move requires changes inside `core`/`tiff`/`prepress`.

---

## 5. Migration strategy and risks

| Step | Action | Reversible by | Check |
|---|---|---|---|
| S0 | `git init` (branch `main`), hardened `.gitignore`, list what would be tracked, **local** snapshot commit of the current state | deleting `.git/` | tracked-file list reviewed; 57 tests pass |
| S1 | Declare missing deps, add Ruff/mypy/uv config, generate `uv.lock` | `git revert` | locked install in a clean venv + tests |
| S2 | Move modules with `git mv` into `core/`, `adapters/`, `lab/`; update imports; worker module path | `git revert` | tests + CLI smoke run (`fixtures`, `run`, `tiff inspect`) |
| S3 | Ruff auto-fixes + format; mypy fixes | `git revert` | tests |
| S4 | Logging module + `--log-json` | `git revert` | tests |
| S5 | Golden TIFF signature + architecture test + data guard script | `git revert` | tests |
| S6 | Docs consolidation (`git mv`), CLAUDE.md, templates, CI | `git revert` | links checked |
| S7 | Install `gh`; **pause for founder login**; show tracked files; **pause for approval**; create private repo `kana-print-ai`, push `main` | repo can be deleted by the founder | CI run green |

| Risk | Mitigation |
|---|---|
| A customer image or reference TIFF enters git history (cannot be removed without rewriting history, which is forbidden) | Default-deny `.gitignore`; tracked list reviewed before the **first** commit; CI guard; nothing pushed without approval |
| Moving modules breaks the subprocess worker (`python -m kana_engine.worker`) or package data (`schemas/*.json`) | Updated in the same step; covered by `test_runner.py` and a CLI smoke run |
| Import paths change for external scripts | None exist besides tests and `research/` scripts (which are not imported) |
| `uv.lock` with the optional `torch` extra (CPU index) is fragile | The CPU index is configured explicitly; CI installs only the `dev` extra; the SR test skips without weights |
| The local `.venv` (with torch) is disturbed | The lock is verified in a separate throwaway environment; the founder's `.venv` is only updated by `pip install -e` |
| The free GitHub plan has no branch protection on private repos | Convention + PR template; documented |

---

## 6. GitHub development workflow

- **Repository:** private `kana-print-ai`, default branch `main`. `main` is always green.
- **Branches:** `feat/<issue>-<slug>`, `fix/<issue>-<slug>`, `docs/…`, `chore/…`. One task card = one branch = one PR.
- **Commits:** Conventional Commits (`feat(tiff): …`, `fix(prepress): …`, `docs: …`, `chore(ci): …`, `refactor(lab): …`, `test: …`).
- **PRs:**
  - The template asks for the linked issue, acceptance criteria, tests run, and data/licence/cost checks.
  - Squash-merge once CI is green.
  - No force-push to `main`; no history rewriting.
- **Issues:**
  - The "Feature task" template mirrors the BACKLOG card format (goal, scope, non-goals, requirements, acceptance, tests, dependencies, DoD).
  - Labels: `milestone:M4`… (and similar for other milestones), `area:tiff|prepress|adapters|lab|qa|docs`, `gate:G1|G2`, `needs-founder`.
- **CI** (`.github/workflows/ci.yml`, on PRs and pushes to `main`):
  - Ruff lint + format check;
  - mypy;
  - pytest on Python 3.12 and 3.14;
  - tracked-file guard.
  - No secrets are used. Reference tests skip; the golden signature covers them.
- **Dependabot:** monthly, for GitHub Actions and Python dependencies.
- **Authentication:** the founder runs `gh auth login` interactively (browser flow). Tokens never pass through the conversation.

---

## 7. Implementation checklist

- [x] S0 git init, `.gitignore`, local snapshot commit
- [x] S1 dependency declaration, tooling config, `uv.lock`
- [x] S2 package restructuring with CLI compatibility
- [x] S3 Ruff/mypy clean
- [x] S4 structured logging
- [x] S5 golden TIFF signature, architecture test, tracked-file guard
- [x] S6 docs consolidation, CLAUDE.md, issue/PR templates, CI, Dependabot
- [ ] S7 GitHub: `gh` installed → founder login → founder approves file list → private repo created and pushed → CI green
- [ ] After S7: create the BACKLOG cards as GitHub Issues with labels

Each item is completed in the order above and verified by the full test suite; results are in §8 (added at the end of R0).

---

## 8. Results (2026-10-27)

**Commits** (local `main`, not pushed):
- `chore` snapshot of the pre-R0 state;
- `chore(deps)` declare deps + lock;
- `refactor` package split;
- `style` ruff/mypy;
- `feat(core)` logging + CLI errors;
- `test` golden signature + guard;
- `docs` docs + CI.

| Check | Result |
|---|---|
| Full suite, project venv (Python 3.14, torch, weights, references present) | 67 passed |
| Clean clone (only tracked files, as CI sees it), locked deps, Python 3.12 | ruff ok, format ok, mypy ok; 60 passed, 7 skipped (reference TIFFs, SR weights) |
| Locked install, Python 3.14 and 3.12 (before the restructure) | 56 passed, 1 skipped (SR) each |
| Regression: `tiff make` on the tiger PNG after the restructure | **byte-identical** (all 6 channels) to `C_python_from_png_tiger_10cm.tif`, which printed correctly in Maintop |
| Reference TIFF checksums before/after | unchanged |
| Tracked-file guard | 82 files, ok (no images, TIFF, weights, dataset, runs or secrets) |
| Mutation check of the golden test | lowercase `w1` → fails on `channels`; non-inverted W1 → fails on `spot_polarity` |

**Behaviour changes (intentional, small):**
- Missing files and invalid values print `error: …` and exit 2 instead of a traceback.
- A negative `--choke-px` is an error.
- New global options `-v`, `-vv`, `--log-json`.
- All existing commands and options are unchanged.

**Open:**
- S7: push to GitHub, after founder login and approval of the file list.
- T-R01: create Issues from `BACKLOG.md`.
- T-G1: formal G1.6 comparison.

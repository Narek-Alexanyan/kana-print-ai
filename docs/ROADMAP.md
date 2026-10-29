# KANA Print AI — Roadmap

**Last updated:** 2026-10-29 (after T-402) · **Gates:** `BENCHMARK_PLAN.md` §7 · **Task cards:** `BACKLOG.md` · **History:** replaces `IMPLEMENTATION_PLAN.md` (2026-10-26), kept unchanged in `docs/archive/`.

Order of work, status, and what each step depends on. Task-level detail lives in `BACKLOG.md` and, once the GitHub repository exists, in GitHub Issues.

## Status

| # | Milestone | Status | Evidence |
|---|---|---|---|
| M1 | Lab harness: `kana-lab run` → `results.json` + HTML report; P0 Lanczos, P2 Real-ESRGAN; subprocess memory caps | **Done** | `tests/test_runner.py`, `test_memory.py`; `runs/m1-fixtures` |
| M2 | TIFF inspector (`tiff inspect`, `compare`) | **Done** | `tests/test_tiff.py`; `docs/research/reference_tiff_kenzo.md` |
| M3 | Spot TIFF encoder + RIP test matrix (`tiff make`, `matrix`, `edgetest`), W1 = Photoshop Contract 1–2 px | **Done** | byte-identical W1 vs Photoshop; `tests/test_choke.py`, `test_golden_tiff.py` |
| E2 | Maintop experiment at the RIP PC (founder) | **Done** (rounds 1–2) | `reference_tiff_kenzo.md` §Maintop rounds |
| **G1** | TIFF gate | **Pending one formal item** (see below) | — |
| R0 | Repository foundation: git, CI, lock, restructure, docs | **Done**: private GitHub repo, CI on every PR, founder merges | `R0_ARCHITECTURE_AUDIT.md` |
| M4 | Remaining local adapters + class routing | **In progress**: T-401 merged; T-402 merged as **experimental**, opt-in (BiRefNet, provisional 512 default; manual approval for every result; Issue #8 open). Open quality gaps: T-402b (#18), starting with a real-artwork review | `BACKLOG.md` T-401 … T-406 |
| M5 | Dataset manifest with consent + 20 items | Blocked on founder data (QUESTIONS Q3) | — |
| G0 | Harness gate | After M4 + M5 | — |
| M6 | Prepress module: W presets, mm choke, decontamination, previews, swatch card | Planned | — |
| E3 | Swatch print (founder) | After M6 | — |
| M7 | QA L2: OCR, DINOv2, findings → PASS/REVIEW/FAIL | Planned | — |
| M8 | Opt-in hosted adapters with cost log and budget cap | Planned; **no paid calls without per-run approval** | — |
| M9 | Blind rating page | Planned | — |
| E6 / G2 | Screen review + print round | After M4–M9 | — |
| M10 | Internal tool mode `kana-lab process` for daily KANA jobs | After G1/G2 | — |
| E7, E8 / G3 | Shop interviews, adviser | Founder | — |
| M11 | Stage C design spike (DB, vPOS test env) | **Only if G3 passes** and founder approves | — |

### G1 status (2026-10-27)

| Requirement | Status |
|---|---|
| G1.3 Photoshop shows a Spot channel `W1` | **Passed** (founder) |
| G1.4 Maintop imports, white recognised | **Passed** |
| G1.6 print | **Printing passed**: our TIFFs printed with correct CMYK and W1 alignment; no RIP edge clipping. **Pending:** the formal side-by-side comparison against the Photoshop original on a black garment, judged by 2 raters (BENCHMARK_PLAN §6) |
| Profile label | Needs Maintop version + printer model (QUESTIONS Q5) |

G1 is closed when the pending G1.6 comparison is recorded. The thresholds are unchanged.

## Sequencing rules

- Each milestone is split into small vertical tasks in `BACKLOG.md`. One task = one branch = one PR with green CI.
- Gates are evaluated with the thresholds written **before** results are seen. Changes need documented founder approval.
- Stage C (web app, accounts, payments) does not start before G3 and explicit approval.

## Testing approach

- **Test-driven** for prepress, the encoder, limits, and (later) the ledger: the logic where a silent bug costs money or prints.
- **Golden files** for TIFF structure (`tests/golden/`; structure only, no pixels).
- No customer images in the repository or in CI. Reference-based tests run locally and skip in CI.
- Benchmarks are not unit tests. They are reproducible runs with a recorded config and manifest hash.

## Explicit non-goals (until the gates say otherwise)

- Web UI, user accounts, production payments, a public deployment (before G3 and explicit approval).
- Automatic gang sheets, BigTIFF, PDF/PSD/SVG export, the SAi Flexi profile.
- Subscriptions, mobile apps, a B2B API.
- Custom model training; training on customer uploads.
- Persistent GPU servers, Redis/BullMQ, NestJS, Kubernetes, monorepo tooling.
- Photoshop automation (only via an ADR if the TIFF path fails).
- Any paid provider account or billable call without explicit founder approval per run ($25/run cap, $60 month-one cap).
- Automatic transparent margins (ADR-15).

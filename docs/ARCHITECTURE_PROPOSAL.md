# KANA Print AI — Architecture Proposal

**Date:** 2026-10-26 · **Status:** proposal for founder approval · Related: `AUDIT.md`, `ADRS.md`

**Principle:** build the smallest thing that produces evidence, and grow it only when a measured need appears. The image engine is a Python library from day one, so every later stage (CLI → worker → web) reuses it unchanged.

---

## 1. Stages at a glance

| Stage | When | What exists | What does NOT exist |
|---|---|---|---|
| **A. Lab** | Weeks 1–4 | Python package `kana_engine` + CLI `kana-lab`; local files; JSON metrics; HTML report; TIFF inspector/encoder | Server, DB, queue, accounts, payments, UI |
| **B. Internal tool** | Weeks 5–6 (if gates G1/G2 pass) | Same CLI, plus `kana-lab process` for KANA operators (watch-folder or simple command); per-printer profiles | Web UI, payments |
| **C. Beta web** | After week 8, only if G3 passes | TS web app + Python worker + Postgres + S3-compatible storage + vPOS | Redis, microservices, mobile, gang sheets |
| **D. Scale** | Later | Gang sheets, more RIP profiles, B2B, international payments | — |

---

## 2. Engine module boundaries (Python package `kana_engine`)

Each module is a pure function or a small class over **file paths and plain data**. No web framework, DB or queue code lives inside the engine.

```text
kana_engine/
  ingest/        safe open: header sniff, size/pixel limits, decode via pyvips, ICC → sRGB, provenance hash
  classify/      cheap heuristics first (colour count, edge density, alpha stats, text-region detector), labels: logo|text|flat|anime|photo|gradient
  enhance/       adapters: lanczos (baseline), realesrgan, hat/dat, seedvr2 (opt-in), hosted (recraft/topaz/...)
  matte/         adapters: keep-alpha, birefnet, isnet-anime, sam2 (click), hosted fallback; RGB decontamination
  vectorize/     vtracer, potrace (flat art only; optional)
  reconstruct/   generative adapters (opt-in): text-masked edit → re-composite; never writes text
  prepress/      underbase W mask (from alpha, threshold/halftone policy), choke in mm (distance transform), presets
  export/        png (sRGB RGBA + ICC), tiff_spot (tifffile: RGB|CMYK + named spot, tag 34377), [later: pdf, gang]
  qa/            L1 technical checks, L2 fidelity metrics, findings → PASS/REVIEW/FAIL with reasons + heatmaps
  report/        JSON results + static HTML before/after report
  profiles/      YAML: printer/RIP profiles (spot name, polarity, compression, choke mm, preset params)
  cost/          per-call cost record (provider, model@version, billed or estimated, currency)
```

### Adapter contract (all enhance/matte/reconstruct providers)

```python
class Adapter(Protocol):
    id: str                 # "realesrgan-x4plus@0.3.0"
    licence: str            # "BSD-3-Clause"
    commercial_ok: bool
    runs: Literal["local-cpu", "local-gpu", "hosted"]
    def estimate_cost(self, job: JobSpec) -> Money | None: ...
    def run(self, src: Path, out_dir: Path, params: dict) -> AdapterResult: ...  # writes files; returns paths, timings, billed cost, raw version info
```

Hosted adapters are **opt-in per run**: they need the `--allow-hosted` flag, an API key in env and a budget cap. If the key is missing, the adapter is skipped and the report says so. The harness must never fail for lack of credentials.

---

## 3. Data flow (one job)

```text
source file
  └─ ingest ──(reject: too big / bad header / decode error → FAIL with reason)
       └─ classify ──► route plan (list of stages + params, recorded)
            ├─ enhance (only to needed size: target_mm × DPI / 25.4; scale factor ≤ needed)
            ├─ matte  (skip if user chose "keep background"; never auto-knockout black)
            ├─ [vectorize | reconstruct] (explicit, per mode)
            └─ prepress (per printer profile) → W mask + choke
                 └─ export (png | tiff_spot)
                      └─ qa (L1 always; L2 vs source) → PASS / REVIEW / FAIL
                           └─ report + provenance.json
```

**Provenance record (per job, JSON):**
- source SHA-256, target size in mm and DPI;
- mode and route plan;
- every adapter id@version and parameter;
- timings, peak RSS and costs;
- output SHA-256s, QA findings and consent flags.

This file becomes the DB row schema in Stage C, which avoids a design-time contract package.

---

## 4. Memory, safety and failure policies

These figures come from the measurements in `research/memory_limits.md`.

| Policy | Rule |
|---|---|
| Header-first limits | Read dimensions before decoding. Initial limits: input ≤ 60 MP, ≤ 50 MB file, output ≤ 300 MP (ESTIMATES, tuned in benchmark). Reject, never "try anyway" |
| Decoders | pyvips with `fail_on="error"`, untrusted loaders blocked (allowlist PNG, JPEG, TIFF, WebP), cache disabled in workers. Pillow only with an explicit `MAX_IMAGE_PIXELS` and the warning promoted to an error |
| Pixel format | uint8 end-to-end where possible. float32 only inside a tile. Never hold more than one full-resolution float buffer |
| Upscale | Compute the needed factor from the target size; cap at 4×; tile to disk for SR outputs > 50 MP (custom tiler; do not rely on Real-ESRGAN's full-output tensor) |
| Isolation | One job = one subprocess with an `RLIMIT_AS`/cgroup memory cap (initially 4 GB) and a wall-clock timeout (initially 10 min CPU, 3 min hosted). Stage C: container, no network for the local stages, read-only root |
| TMPDIR | On disk, not tmpfs (libvips spills large random-access images to disk) |
| Large TIFF writing | tifffile with tiles from a generator (measured 48 MB peak for a 405 MB sheet); `bigtiff=True` only when needed and only after RIP validation |
| Dependencies | Pin libvips and libtiff ≥ 4.7.2 (CVE-2025-9900 and later fixes) and imagecodecs; rebuild monthly |
| Failure semantics | Any stage exception → job FAIL with stage name and message. Partial outputs are deleted. QA critical finding → FAIL even if the scores are high. Uncertainty → REVIEW |
| Retries | Hosted adapters: ≤ 1 automatic retry on transport error only, never on content outcome. Stage C: retries are a new job attempt with the same idempotency key, so they cannot charge twice |

---

## 5. Stage C — beta web architecture (only after gates)

```text
Browser (TS, Next.js or Vite SPA — ADR-01)
   │ HTTPS
TS web app (single process: pages + JSON API + auth + payments + ledger)
   │ SQL                        │ presigned URLs
Postgres ◄── jobs table ──► Python worker(s) (kana_engine; claims jobs with FOR UPDATE SKIP LOCKED)
   │                             │
   └────────── S3-compatible object storage (private bucket; per-tenant prefixes) ◄─┘
```

- **Why two languages, but only one backend of each kind:**
  - The founder reviews TypeScript best, so money, auth and tenancy logic belong there.
  - Image work must be Python.
  - The **only interface** between them is a Postgres `jobs` table: `id`, `tenant_id`, `spec jsonb`, `status`, `attempt`, `result jsonb`, `idempotency_key unique`.
  - The worker reads its input by object key and writes outputs to keys under the tenant prefix.
- **No Redis/BullMQ.** Postgres `SKIP LOCKED` covers tens of jobs per minute easily. Add a broker only when queue latency is measured as a problem.
- **No NestJS** unless the API grows past ~20 endpoints or needs DI-heavy modules.
- **Contracts:** the JSON Schema of `spec` and `result`, generated from the Python pydantic models and checked in CI on both sides. No OpenAPI client generation is needed for one internal interface.
- **Tenant isolation:**
  - Every row has `tenant_id`, and every query is filtered by it. Use Postgres RLS as a second line of defence.
  - Object keys are `t/{tenant_id}/{job_id}/…`.
  - Presigned URLs live ≤ 15 min.
  - The download endpoint re-checks ownership before signing.
- **Retention:** originals and outputs are deleted after 7 days by default (ESTIMATE; founder decision). Provenance without images is kept for accounting.

---

## 6. Payments and credits (Stage C, Armenia-first)

Constraints from `research/payments_armenia.md` (VERIFIED):
- Ameriabank vPOS REST: `InitPayment`, `GetPaymentDetails`, `ConfirmPayment`, `CancelPayment`, `RefundPayment`.
- The browser return is unsigned. No webhook was found.
- Pre-auth must be enabled separately by the bank.

### Model: prepaid credit packs, internal holds

1. **Purchase.** The user picks a pack (e.g. 5/20/50 credits; prices are an ASSUMPTION).
   - The app creates `purchase(id, tenant, amount_amd, status=pending, bank_order_id unique)` and calls `InitPayment` (one-stage).
   - It then redirects the user to the bank.
2. **Verification.** On browser return **and** in a reconciliation poller (every 2 min for pending purchases < 24 h old), the app calls `GetPaymentDetails`.
   - It checks that the order ID matches, the amount equals the expected amount, the currency is AMD and the status is approved.
   - Only then, in one DB transaction: `purchase.status = paid`, and the ledger gets `+N credits` (`ledger_entry(type=purchase, ref=purchase.id)` with a unique constraint on `(type, ref)` to make it idempotent).
3. **Job hold.** When a paid job is submitted, `ledger_entry(type=hold, ref=job.id, -cost)`. It is unique per job, and the transaction fails if the available balance is less than the cost.
4. **Capture or release.**
   - Job finished with PASS/REVIEW and the user downloaded it or accepted it → `capture`.
   - Job FAIL (system fault) → `release` (+cost).
   - The user rejects a REVIEW result within 24 h → release (policy; ASSUMPTION).
   - Each entry is unique per job.
5. **Balance** = sum(ledger). No mutable balance column, or a cached column only, rebuilt from the ledger.
6. **Refunds.** Unused credits can be refunded to the card via `RefundPayment` (needed for consumer-law compliance; adviser to confirm). Use a refund ledger entry plus the bank refund id.
7. **Never retry** `ConfirmPayment`, `RefundPayment` or `CancelPayment` blindly after a timeout. Reconcile with `GetPaymentDetails` first.
8. **Before the paid job starts,** an explicit consent checkbox: "Start processing now; I understand the credit is used once results are delivered." This is for the 14-day withdrawal rule; the wording needs adviser review.

**Ledger tables (minimal):**
- `tenant`
- `purchase(bank_order_id unique, bank_payment_id, amount_amd, status, raw_details jsonb)`
- `ledger_entry(id, tenant_id, type enum[purchase,hold,capture,release,refund,grant], ref_id, delta_credits, created_at, unique(type, ref_id))`
- `job(…, credit_cost, idempotency_key unique)`

**Provider-neutral boundary:** a `PaymentProvider` interface (`init`, `details`, `refund`) so that Idram, ArCa banks or an international merchant of record can be added later without touching the ledger.

---

## 7. Future-proofing without rewriting (SPEC §15 Q9)

| Future need | Why the engine survives |
|---|---|
| New printer/RIP (Flexi, other Maintop configs) | Printer profiles are data (YAML): spot name, polarity, compression, choke, preset. New export formats are new `export/` functions; prepress is shared |
| Gang sheets | The layout is JSON (asset ids + mm positions). The compositor streams tiles with pyvips → tifffile tiled writer (both measured at low RAM). It is a new `export/gang.py` that reuses per-asset prepress |
| New models | Adapters with licence metadata; the benchmark harness re-runs on the same dataset |
| Mobile | It talks to the same JSON API; the engine is unaffected |
| Scale | More worker processes or machines claiming from the same jobs table; GPU adapters run on serverless endpoints first |

---

## 8. What is deliberately absent

- Microservices, Kubernetes, Redis, message brokers.
- NestJS, monorepo tooling, OpenAPI codegen.
- Persistent GPU servers.
- Automatic training on uploads.
- A Photoshop dependency. It may return only via an ADR if G1 fails and Photoshop automation is the only working route.

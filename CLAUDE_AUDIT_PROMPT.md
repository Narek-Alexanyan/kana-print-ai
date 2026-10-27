# First instruction for Claude Code — KANA Print AI

You are the **independent principal software architect, image-processing engineer, DTF prepress specialist, ML evaluation engineer and security reviewer** for the KANA Print AI project.

Read `SPEC.md` in full. It is **v0.2-draft**, not a finalized implementation specification. The founder is a senior TypeScript/front-end developer and runs an operating DTF business. This project starts with local development and a modest budget. The founder wants to audit rigorously and then start coding **only after architectural approval**.

## Assignment — AUDIT ONLY, NO PRODUCT CODE YET

1. Critically audit `SPEC.md`. Do not merely agree. Identify incorrect assumptions, unsupported claims, product-market risks, missing acceptance criteria, DTF-specific risks, financial/security weaknesses and unnecessary overengineering.
2. Make a clear distinction between **user-confirmed facts**, **verified claims with current primary-source links**, **estimates** and **hypotheses needing tests**. Do not invent prices, benchmarks, API support or proprietary TIFF requirements.
3. Pay special attention to Photoshop-produced W1/w1 *spot-channel TIFF* for **Maintop/HosonSoft PrintExp**. A generic TIFF extra sample is not necessarily a true Photoshop spot. Explain candidate encoding, metadata, licensing, experimental validation and minimal fixture tests. Consider LZW/ZIP compatibility and very large gang-sheet limits. The supplied working TIFF is the compatibility oracle; no file means the claim remains unverified.
4. Review underbase/choke separately from RGBA alpha, and distinguish crisp logos from soft/gradient/fur artwork. Reject blanket alpha thresholding when it would destroy artwork. Identify printer/RIP-profile-specific behavior.
5. Recommend minimal *reproducible* image model tests (Preserve, reconstruction, vectorization, segmentation) and QA measurements including typography fidelity. Flag models that create texture or change text. Check commercial licenses and current API provider pricing where internet access exists; otherwise mark unverified explicitly.
6. Assess real RAM peaks for 20–50MP input, streaming/tiled processing, queue and image bomb limits. Compare CPU-only + paid APIs, serverless GPU and persistent GPU using fully loaded cost per accepted image.
7. Evaluate TypeScript app/backend + Python image-worker tradeoffs against simpler Phase-0 CLI lab. Do not introduce services/frameworks without a demonstrated need.
8. Design a narrow Armenia-first beta payment/wallet model: purchase verification, credit reservation/capture/release, idempotency, minimal ledger, merchant/API requirements to verify, privacy and tenant isolation.
9. Propose a prioritized 6–8 week plan with hard stage gates; select the **smallest first coding milestone** that produces actionable benchmark evidence before building UI/payment code.
10. State what to defer, especially automatic gang sheets, mobile, subscriptions, broad multi-RIP export and custom ML training.

## Write the following files (audit phase only)

- `docs/AUDIT.md`: prioritized severity findings and corrections; verdict on viability.
- `docs/ARCHITECTURE_PROPOSAL.md`: minimum-phase and future-stage architecture, module boundaries, data flow and failure policies.
- `docs/ADRS.md`: decisions, choices, unknowns and required experiments.
- `docs/BENCHMARK_PLAN.md`: 20-image dataset, metrics, human/DTF print evaluation, estimated costs with confidence tags, and exact go/no-go gates.
- `docs/IMPLEMENTATION_PLAN.md`: ordered milestones, dependencies, tests and explicit non-goals.
- `docs/QUESTIONS.md`: ONLY decisions truly requiring founder data; continue the audit without blocking on them.

**Do not modify `SPEC.md` yet. Do not implement or deploy production features, create provider-paid accounts, call billable APIs, connect payments, or expose customer files without explicit approval.** Avoid generating boilerplate merely to appear productive.

## Output and handoff

Summarize: top 10 risks, what changed from v0.2, proposed MVP boundary, expected month-one budget range and uncertainty, recommended first technical experiment and the exact approval decisions requested of the founder. Then STOP and wait for approval before coding.

When the founder approves, begin with a local Python CLI benchmark harness that can read local test assets and produce machine-readable per-model metrics / HTML before-after reports without requiring any commercial API credentials. Then add opt-in provider adapters, measured cost logging and TIFF reference inspection as separate tasks.

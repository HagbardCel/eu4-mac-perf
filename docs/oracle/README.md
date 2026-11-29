# EU IV Oracle — ground-truth acquisition and reconstruction

P3 and G3a were historical synthetic agent experiments. Their sealed
results and pinned recovery commands are below. The current Oracle retains
function observations, recording and independent certification. The program's **P4/P4b** stage is **complete and on
`main`**, released as annotated tag `oracle-v2-p4b-20261018` (merge `fdf0820`,
PR #66): the function-agnostic, policy-pluggable recorder plus a synthetic target
(**P4r-A**, **P4r-B**, **P4r-C** — the record schema and immutable evidence store;
exact capture accounting, a declared capture policy, offline finalization,
concurrency and bounded capture; and the resource registry/closure verifier with
offline R0-M protocol compatibility), and the independent synthetic graphics replay
harness (**P4b**). No EU IV launch is authorized until P4/P4b pass **and the applicable
offline half-gate passes** — the synthetic replay alone does not satisfy it. The
gate is sliced **P4.9-P4.11** and specified in [P4_INTEGRATION.md](P4_INTEGRATION.md);
**P4.9** (bounded resource-content capture and the versioned observation export) is
implemented. The remaining gate is **split by acquisition scope** (2026-10-18): the
**function gate** (function-oriented **P4.10**) authorizes **P5a** — the first
real-function acquisition — and the **frame gate** (**P4.11**, or a qualified
alternative) authorizes **P5b**. The workstream is **function-first**; P4.11 does not
block P5a. The post-D work is organized as parallel offline packages **E1**, **F1**,
**G1** and **G3a** (with **E2** audit preparation), while **F2**, **G2**, **G3b**,
**G4** and **H1** remain gated; see [PLAN_OF_RECORD.md](PLAN_OF_RECORD.md). This
directory is authoritative for **capture/validation infrastructure** only; the
function-level reconstruction lifecycle stays in the reconstruction contract
[`../renderer-reconstruction-and-differential-validation.md`](../renderer-reconstruction-and-differential-validation.md)
(merged in PR #44).

## Historical agent experiments

P3-B certified a repair on the synthetic `synth:apply` slice (12 visible
and 10 held-out fixtures). The [published acceptance memo](P3B_ACCEPTANCE.md)
links the sealed receipt, pre-registration, artifact and sanitized event
summary. The receipt digest is
`39ed383b56d8e7f204fac973a75813cf47da73b9cabc3968837784f4f83af0c2`.
From a separate checkout of `4acaef48f8906ff32301901fba1a1ac9b4c30815` run:

```sh
python3 tooling/common/check_oracle_receipt.py --require-receipts
```

R5a verified the receipt and replayed both corpora at that pin with Python
3.14 and Apple Clang on arm64 macOS. The verifier uses the retrospective
source pin `8901593ccdb539fde8f9d1adf82405d71df05837`. The actual
launch driver was uncommitted, the per-tool journal and original agent
trajectory remain unavailable for verification, and case coverage is
synthetic. The [recorded-original transcript gap](../status.md#recovery-and-open-gaps)
is a separate evidence limitation.

G3a demonstrated a synthetic adapter seam on the same function package.
At `1ddd4809703f74e2060ff01033d04790b1d19cf9`, run
`python3 -m unittest discover -s tests -p 'test_oracle_function_agent_*.py'`.
R5a ran all 34 tests on the same host. This is deterministic conformance
evidence for the synthetic package. [G3a work order](work-orders/G3a.md)

## Purpose

Establish correct ground truth for automated, agent-driven C++ reconstruction of large
parts of the EU IV graphics stack. The Oracle (capture + validation infrastructure)
supplies the fixtures, comparator and service that the function-level RE0–RE3 lifecycle
consumes. The project's power/heat objective is the downstream consumer of that work.

## Documents

| Document | Role |
| --- | --- |
| [PLAN_OF_RECORD.md](PLAN_OF_RECORD.md) | Authorized P0–P5 execution sequence and gates |
| [REUSE_MAP.md](REUSE_MAP.md) | REUSE / ADAPT / REPLACE / RETAIN_HISTORICAL decisions over existing assets |
| [BASELINE_P0.md](BASELINE_P0.md) | Frozen baseline record (revision, checks, pre-existing failures) |
| [P3_SLICE.md](P3_SLICE.md) | P3 synthetic slice: trust domains, contracts and PR-A acceptance criteria |
| [P4_RECORDER.md](P4_RECORDER.md) | P4 recorder: record schema, canonicalization, evidence store and offline gates |
| [P4B_REPLAY.md](P4B_REPLAY.md) | P4b: independent synthetic graphics replay — sealed frame captures, closure and fail-closed reconstruction |
| [P4_INTEGRATION.md](P4_INTEGRATION.md) | Pre-P5 offline integration gate: resource-content capture, the versioned observation export, materialization and declared `gfx-v2` translation |
| [ACQ_DIVERSITY_V1.md](ACQ_DIVERSITY_V1.md) | Historical diversity-aware draft (`acq-diversity/v1`); superseded for future sessions |
| [EXACT_DEDUP_V1.md](EXACT_DEDUP_V1.md) | Active P5a recorder (`exact-dedup/v1`), merged in PR #94: reusable pool, exact canonical dedup, runtime `max_unique` |
| [TRACE_V1.md](TRACE_V1.md) | `execution-observation/v1`: synthetic trace-to-fixture contract. **Historical TR3 preflight gate:** at that gate TR3 was not authorized. Its preflight passed at `0a24c90`. The preflight-only work order is [work-orders/TR3.md](work-orders/TR3.md). The work order records prerequisites and a proposed later experiment. That pass authorizes no implementation, EU4 launch, injection, live trace, or replacement. The implementation scope is [work-orders/TR3-IMPL.md](work-orders/TR3-IMPL.md). Writing its named paths waits for that work order to merge. That gate left an EU4 run unauthorized |
| [GENERIC_TRACE_V1.md](GENERIC_TRACE_V1.md) | `trace-target/v1`: one preselected function, descriptor only. GEN1 is the native tracer ([work-orders/GEN1.md](work-orders/GEN1.md)). GEN2 may start from [work-orders/GEN2.md](work-orders/GEN2.md). GEN3-A may be written from [work-orders/GEN3.md](work-orders/GEN3.md); after it merges, GEN3-B may repair the launcher. One live launch stays separately authorized. No EU4 launch |
| [BLUEPRINT_PROVENANCE.md](BLUEPRINT_PROVENANCE.md) | Preserved v2 blueprint bytes, hashes and tag (historical reference) |
| [Repository audit](../repo-map.md) | Lifecycle policy, current generation and frozen P1 audit recovery |
The original blueprint and its recovery instructions are recorded in
[BLUEPRINT_PROVENANCE.md](BLUEPRINT_PROVENANCE.md). Its executable seed lives in the
`oracle/` package (`oracle/core.py`, byte-identical to the preserved prototype) with tests in
`tests/test_oracle_core.py`. See [PLAN_OF_RECORD.md](PLAN_OF_RECORD.md) for the phase sequence.

## Ownership model

| Layer | Owner document | Scope |
| --- | --- | --- |
| Overall strategy | [`../eu4_recommended_strategy.md`](../eu4_recommended_strategy.md) | Mission and priorities |
| Function lifecycle | [`../renderer-reconstruction-and-differential-validation.md`](../renderer-reconstruction-and-differential-validation.md) (merged, PR #44) | RE0–RE3 per-function reconstruction and oracle-strength comparison modes; RE3 optional |
| Tier 1 certification | [`P4_INTEGRATION.md`](P4_INTEGRATION.md) | Sealed-session admission, certification result axes, coverage and promotion boundary |
| Capture/validation infrastructure | this directory (`docs/oracle/`) | Recorder, deduplication, fixtures, comparator, service, epochs |

Oracle infrastructure produces fixtures and a comparator that **RE2** consumes; RE0–RE3
remains the per-function lifecycle and does not define the recorder.

## Reconciliation actions

1. **PR #44 — done:** the reconstruction contract was merged (PR #44, merge `b7773f9`)
   after being reconciled onto `main`: the stale "open PR #43" language now describes the
   merged measurement infrastructure, the contract acknowledges the full renderer corpus
   and the graphics-subsystem endpoint, and its metadata header is whitespace-clean. The
   contract now lives on `main`; no competing copy exists.
2. **Canonical Mission update — done:** `../eu4_recommended_strategy.md` names the gated
   RE0–RE3 workstream in its Mission, and `../status.md` records ground-truth acquisition
   plus reconstruction as the primary next-phase capability.
3. **Seed migration (P2) — done:** the prototype was copied byte-identically into
   `oracle/` and its tests joined `tests/`. See the
   [blueprint provenance](BLUEPRINT_PROVENANCE.md) and [reuse map](REUSE_MAP.md).

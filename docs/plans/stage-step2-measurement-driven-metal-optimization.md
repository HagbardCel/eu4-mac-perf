# Step 2 — Measurement-Driven Metal Optimization (Loop B)

**Status:** Proposed stage plan; begins only after a pinned faithful Metal workload exists and E.0c confirms host profiling availability on x86-64 under Rosetta.  
**Depends on:** Stage E.0c (Rosetta profiler availability) and Stage E.4 / Phase F (pinned faithful Metal baseline; a tightly scoped fixed-workload optimization may run earlier by explicit operator approval without delaying live integration).

---

## 1. Objective and Measurement-First Discipline

Optimize measured EU4 rendering performance on Apple Silicon (x86-64 EU4 under Rosetta driving native Metal) while locking every candidate to **exact (`0` mismatched pixels)** agreement against the pinned faithful Metal baseline.

- **No second renderer:** All optimizations evolve the single `renderer/metal/backend.mm` (and `renderer/live/` if submission-bound).
- **Least intrusive measurement first (Resolves R31):**
  1. Start with existing external profiling (`sample`, `xctrace` if available per E.0c) to identify real bottlenecks without modifying the renderer.
  2. Add minimal aggregate phase timing only if external profiling cannot separate CPU encode/submit vs. GPU duration.
  3. Introduce per-frame timing retention *only* if recurring automated A/B/A trials require it (see deferred design sketch in §3.2).

---

## 2. Statistical Methodology and Provenance Binding (Resolves R29 & R30)

### 2.1 Mandatory Provenance Binding (Resolves R30)
A correctness receipt is **invalid** for performance acceptance unless it is directly bound by digest/identity to the exact benchmarked artifacts:
- Baseline commit SHA + built binary SHA-256.
- Candidate commit SHA + built binary SHA-256.
- Exact benchmark workload / scene identity, shader artifact digests, and rendering configuration.
- Both the mandatory independent qualification receipt (`validation/qualify.py`, `independent: true`, `exact`) **and** the target-scope exactness receipt (`0` mismatched pixels vs. faithful Metal baseline).

### 2.2 Interleaved A/B/A Block Design and Decision Criteria (Resolves R29)
- **Experimental unit:** One independent interleaved **A/B/A block** (`A_before, B, A_after`), each run in a fresh process under matched thermal/power conditions, with recorded wall-clock order proving interleaving.
- **Cold vs. warm separation:** Exclude frames with lazy shader/PSO compilation (`cold_compilation_hit`) from steady-state metrics; report cold startup separately.
- **Primary metric & drift-adjusted block effect:** Predeclare one primary metric per experiment (e.g., per-run warm `P50` end-to-end frame time, plus `P95` tail latency). For each independent block $i$, compute the drift-adjusted relative improvement:
  $$S_i = 1 - \frac{T_{B,i}}{(T_{A,\text{before},i} + T_{A,\text{after},i}) / 2}$$
- **A/A calibration:** Run an A/A baseline (same binary as A and B) before optimization to measure the host noise floor $\sigma_{\text{AA}}$.
- **Decision rules across $N$ independent blocks (e.g., $N \ge 5$):**
  - **`accepted_improvement`:** Provenance-bound `exact` correctness holds; median $S_i$ exceeds both the predeclared minimum practically meaningful threshold (e.g., $\ge 3\%$ end-to-end or $\ge 10\%$ on the targeted subsystem) and the A/A noise floor, with its lower confidence/spread bound $> 0$ and no warm `P95` regression beyond noise.
  - **`regression`:** Upper confidence/spread bound of $S_i < 0$ (or warm `P95` regresses beyond noise).
  - **`no_significant_gain`:** Interval spans zero or falls below the practical threshold (revert complexity rather than keeping noise-level changes).
  - **`invalid_trial`:** Missing/mismatched provenance binding, non-exact correctness, broken interleaving order, thermal-abort anomaly, or sample overflow.

### 2.3 Optimization Hypotheses (Ordered Dynamically by Measured Bottleneck)
These are **hypotheses**, not a fixed checklist—measure end-to-end frame latency first (if Rosetta-side CPU engine work dominates, backend micro-optimizations will not move frame time):
1. Draw-path CPU allocations, state lookups, and PSO cache overhead in `metal_incremental_execute`.
2. Dynamic upload / constant-buffer churn (ring/staged `MTLBuffer` suballocation synchronized to completion).
3. TBDR render-pass coalescing and attachment `MTLLoadAction`/`MTLStoreAction` minimization.
4. Apple Silicon unified-memory storage modes (`MTLStorageModeShared` vs. `MTLStorageModePrivate`).
5. Multi-in-flight command buffers / draw batching (only after 1–4 and with explicit resource-lifetime proof; note that multi-command-buffer frames must aggregate GPU time across *all* frame command buffers, not just one).

---

## 3. Minimal Analysis Interface and Deferred Probe Sketch

### 3.1 Minimal Trial Analysis (No Benchmarking Platform)
Start with a minimal Python analysis script (not a maintained platform) reading existing trial JSON receipts and enforcing provenance binding:

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

@dataclass(frozen=True)
class ProvenanceBinding:
    baseline_commit: str
    baseline_binary_sha256: str
    candidate_commit: str
    candidate_binary_sha256: str
    workload_identity: str
    shader_bundle_sha256: str
    qualification_receipt: Path
    target_exactness_receipt: Path

@dataclass(frozen=True)
class AbaBlock:
    block_index: int
    a_before_receipt: Path   # includes run timestamp + binary_sha256
    b_receipt: Path
    a_after_receipt: Path

@dataclass(frozen=True)
class PerfDecision:
    verdict: Literal["accepted_improvement", "no_significant_gain", "regression", "invalid_trial"]
    provenance_verified: bool
    correctness_exact: bool
    block_count: int
    median_speedup_pct: float | None
    p95_delta_pct: float | None
    notes: tuple[str, ...]

def evaluate_aba_blocks(
    binding: ProvenanceBinding,
    blocks: list[AbaBlock],
    aa_noise_floor_pct: float,
    min_practical_gain_pct: float,
) -> PerfDecision:
    ...
```

**Expected output:** Returns `"invalid_trial"` immediately if any receipt's binary digest, workload identity, or interleaving timestamps violate `binding`, or if `qualification_receipt` / `target_exactness_receipt` is not `exact`. Otherwise computes per-block drift-adjusted warm `P50`/`P95` speedups and applies the §2.2 decision rules.

### 3.2 Deferred Opt-In Frame Timing Probe (Conditional on E.0c — See R31 Rationale)
*Not implemented ahead of E.0c.* Only if external profiling (`sample`/`xctrace`) cannot supply automated per-frame warm/cold-separated CPU encode/submit and GPU completion durations for A/B/A trials, introduce a minimal opt-in accumulator (`renderer/metal/perf_probe.h`) with:
- Pre-allocated ring capacity (explicitly acknowledging small non-zero CPU/callback overhead—never claiming "zero observer distortion").
- Explicit callback concurrency/ordering synchronization (atomic or serial completion queue) and multi-command-buffer frame aggregation (tracking `min(GPUStartTime)` to `max(GPUEndTime)` or sum of completed buffers per frame).
- Invalid/zero Metal GPU timestamps reported as `gpu_timestamp_valid = false` / `-1.0 ms`, never `0.0 ms`.

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Exact correctness lock:** Full independent qualification (`0` mismatched pixels) + target-scope exactness bound to the exact benchmarked binary SHA-256.
2. **Synchronization / hazard control:** Deterministic rapid overwrite + intermediate render-to-texture sampling test for any ring-buffer, pass-coalescing, or multi-in-flight change.
3. **A/A calibration control:** Same binary as A and B establishes noise floor before claiming any improvement.

**LOC & retirement accounting (`AGENTS.md` §8):**
- **Added:** `0` LOC until Step 2 begins; minimal A/B/A analysis script (~80–120 LOC enabling) + deferred opt-in probe only if E.0c proves external tools insufficient (~100–140 LOC). Individual optimization PRs in `renderer/metal/backend.mm` should remain small and net-neutral or net-negative where redundant work is removed.
- **Removed:** Revert any optimization that yields `no_significant_gain`; remove superseded slow paths in the same PR.

---

## 5. Compact 5-Field Work Order (Template for Each Step 2 Optimization PR)

```text
Base and objective:
  Accepted faithful Metal baseline (pinned SHA). Optimize <one measured
  bottleneck> while preserving exact 0-pixel output.
Scope and owner:
  renderer/metal/backend.mm (and renderer/live/ if submission-bound) plus
  targeted hazard control. No second renderer, no tolerance relaxation.
Evidence and resources:
  E.0c profiler report, A/A noise floor, provenance-bound interleaved A/B/A
  blocks (warm P50/P95, cold separated).
Verification:
  Provenance-bound exact 0-pixel match + full independent qualification;
  hazard regression test; A/B/A speedup above noise and practical threshold.
Stop/report:
  Revert if exactness regresses or speedup is within noise; report SHAs,
  binary digests, A/B/A receipts, exactness receipts, and added/removed/net LOC.
```

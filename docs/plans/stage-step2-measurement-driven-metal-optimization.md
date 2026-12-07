# Step 2 — Measurement-Driven Metal Optimization (Loop B)

**Status:** Proposed stage plan; begins only after a pinned faithful Metal workload exists and E.0c confirms host profiling availability on x86-64 under Rosetta.  
**Depends on:** [Stage E.0c (Rosetta profiler availability)](../knowledge/renderer/e0c-profiler-availability.md) and Stage E.4 / Phase F (pinned faithful Metal baseline; a tightly scoped fixed-workload optimization may run earlier by explicit operator approval without delaying live integration).

---

## 1. Objective and Measurement-First Discipline

Optimize measured EU4 rendering performance on Apple Silicon (x86-64 EU4 under Rosetta driving native Metal) while locking every candidate to **exact (`0` mismatched pixels)** agreement against the pinned faithful Metal baseline.

- **No second renderer:** All optimizations evolve the single `renderer/metal/backend.mm` (and `renderer/live/` if submission-bound).
- **Least intrusive measurement first (Agreed R31):**
  1. External profiling (`sample`, `xctrace` per E.0c) for hotspot attribution without modifying the renderer.
  2. Minimal aggregate phase timing only if external tools cannot separate CPU encode/submit vs. GPU duration.
  3. Conditional per-frame timing retention *only* if recurring automated A/B/A trials require it (§3.2).

---

## 2. Provenance Binding and Statistical Contract (Resolves S24, S25 & R31 Metric Clarification)

### 2.1 Split Provenance Binding (Resolves S24)
Because the trusted independent qualification executable (`validation/host.mm` linked against candidate sources) and the live injected benchmark library (`renderer/live/` inside EU4) are **distinct executable artifacts**, provenance uses two explicit bindings rather than forcing identical binary digests:
1. **Independent qualification provenance (U14):** Binds the mandatory `validation/qualify.py` receipt (full aggregate **`verdict == "pass"`** with `independent: true` and every mandatory case `status == "exact"` — **never** `"focused-exact"` or a development self-test, noting that the mandatory corpus covers both pixel rendering and function-level semantics) to the **immutable candidate source commit SHA** and trusted validator revision/build closure.
2. **Live benchmark & target-scope correctness provenance:** Binds the target-scope exactness receipt (`0` mismatched pixels vs. faithful Metal baseline) and all A/B/A trial receipts to the exact **built live renderer dylib SHA-256**, **original EU4 executable SHA-256**, **benchmark workload/scene identity**, **shader bundle SHA-256**, and **rendering/settings configuration SHA-256**.

### 2.2 Explicit 8-Quantity Statistical Contract (Resolves S25)

| Quantity | Required Predeclared Definition |
| --- | --- |
| **Primary metric** | End-to-end warm frame latency (or named subsystem metric) predeclared per experiment; **never** conflated with GPU execution time. |
| **Multi-CB GPU metric (R31 fix)** | Report **elapsed GPU span** $T_{\text{span}} = \max_i(e_i) - \min_i(s_i)$ (wall-clock GPU window; may include idle gaps) and **cumulative GPU work** $T_{\text{sum}} = \sum_i(e_i - s_i)$ (may double-count overlapping queues) as **distinct, separately labeled fields**—never interchangeable. |
| **Experimental unit** | One independent interleaved **A/B/A block** (`A_before, B, A_after`), each in a fresh process with monotonic run timestamps proving interleaving. Block count $N$ is chosen from observed variability and target effect size (not hardcoded to 5). |
| **Effect estimate** | Drift-adjusted relative speedup per block: $S_i = 1 - \frac{T_{B,i}}{(T_{A,\text{before},i} + T_{A,\text{after},i}) / 2}$, summarized by median across $N$ independent blocks. |
| **Uncertainty interval** | Predeclared nonparametric bootstrap 95% confidence interval (or exact sign/Wilcoxon interval for small $N$) around the block-level effect estimate (`ci_low_pct`, `ci_high_pct`, `interval_method`)—distinct from raw sample spread. |
| **A/A noise floor** | Predeclared 95th-percentile absolute block drift $|S^{\text{AA}}|$ (or upper 95% CI bound) measured from an A/A calibration trial on the same host/thermal state. |
| **Practical threshold** | Predeclared minimum practically meaningful gain (e.g., $\ge 3\%$ end-to-end frame time or $\ge 10\%$ targeted subsystem cost). |
| **Tail regression & validity** | Before the first experiment, explicitly predeclare whether tail-latency acceptance requires (a) no statistically established regression beyond A/A noise, or (b) conservative equivalence evidence that any P95 regression stays below `max_p95_regression_pct` (preferred for frame-time optimization — U14). Trial is `invalid_trial` on any provenance mismatch, non-`pass` qualification, non-exact target scope, broken interleaving, thermal-abort anomaly, or sample overflow. |

- **Consistent acceptance rule (T17):** Accept as `accepted_improvement` iff provenance-bound exactness holds, `median_speedup >= max(min_practical_gain_pct, aa_noise_floor_pct)` (where `aa_noise_floor_pct` is computed directly from `aa_calibration_blocks` receipts rather than an unverified float), `ci_low_pct > 0`, and warm `P95` does not regress beyond the predeclared tail-regression bound. If a particular external profiler (e.g., `xctrace`) is unavailable per E.0c, use the simplest adequate measurement mechanism rather than blocking optimization.

### 2.3 Optimization Hypotheses (Ordered Strictly by Measured Bottleneck — Resolves S25)
These are **unranked hypotheses** prioritized solely by where E.0c/Step 2 measurements show actual end-to-end frame time is spent (if submission serialization dominates, multi-in-flight frames may be investigated *first*, subject to explicit resource-lifetime proof):
- Draw-path CPU allocations, state lookups, and PSO cache overhead in `metal_incremental_execute`.
- Dynamic upload / constant-buffer churn (ring/staged `MTLBuffer` suballocation synchronized to completion).
- TBDR render-pass coalescing and attachment `MTLLoadAction`/`MTLStoreAction` minimization.
- Apple Silicon unified-memory storage modes (`MTLStorageModeShared` vs. `MTLStorageModePrivate`).
- Multi-in-flight command buffers / draw batching (with explicit synchronization & hazard proof).

---

## 3. Function Classification, Analysis Contract, and Conditional Probe Sketch

| Component | Classification | Owner / Location |
| --- | --- | --- |
| External OS profilers (`sample`, `xctrace`) | **Evidence-dependent** (verified by E.0c; simplest adequate path used if unavailable — T17) | Host OS / Xcode |
| Minimal A/B/A trial analyzer (`evaluate_aba_blocks`) | **Evidence-dependent / Deferred** (finalized before first Step 2 experiment) | `tools/` (minimal analysis script when Step 2 starts) |
| Opt-in per-frame timing accumulator (`perf_probe.h`) | **Evidence-dependent / Deferred** (implemented only if E.0c shows external tools cannot automate per-frame warm/cold & GPU timestamps) | `renderer/metal/` (only if needed) |

### 3.1 Deferred Trial Analysis Contract (Finalized Before First Step 2 Experiment — T17)

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

@dataclass(frozen=True)
class ProvenanceBinding:
    baseline_commit: str
    candidate_commit: str
    qualification_receipt: Path
    original_eu4_sha256: str
    baseline_live_binary_sha256: str
    candidate_live_binary_sha256: str
    workload_identity: str
    shader_bundle_sha256: str
    rendering_config_sha256: str
    target_exactness_receipt: Path

@dataclass(frozen=True)
class AbaBlock:
    block_index: int
    a_before_receipt: Path
    b_receipt: Path
    a_after_receipt: Path

@dataclass(frozen=True)
class ExperimentContract:
    primary_metric: str                   # e.g. "warm_p50_frame_ms"
    interval_method: str                  # e.g. "bootstrap_95_ci"
    min_blocks: int
    min_practical_gain_pct: float
    max_p95_regression_pct: float

@dataclass(frozen=True)
class PerfDecision:
    verdict: Literal["accepted_improvement", "no_significant_gain", "regression", "invalid_trial"]
    provenance_verified: bool
    correctness_exact: bool
    block_count: int
    aa_noise_floor_pct: float | None      # derived from aa_calibration_blocks
    median_speedup_pct: float | None
    ci_low_pct: float | None
    ci_high_pct: float | None
    interval_method: str
    p95_median_delta_pct: float | None
    p95_ci_high_pct: float | None
    notes: tuple[str, ...]

def evaluate_aba_blocks(
    binding: ProvenanceBinding,
    contract: ExperimentContract,
    aa_calibration_blocks: list[AbaBlock],
    blocks: list[AbaBlock],
) -> PerfDecision:
    ...
```

### 3.2 Deferred Opt-In Frame Timing Probe Sketch (Conditional on E.0c)
*Not implemented ahead of E.0c.* If E.0c shows external profiling cannot supply automated per-frame warm/cold-separated CPU encode/submit and GPU metrics for A/B/A trials, introduce a small opt-in accumulator in `renderer/metal/` that:
- Preallocates a fixed ring (explicitly acknowledging small nonzero CPU/callback overhead).
- Synchronizes completion callbacks on a dedicated serial queue / atomic ring slot.
- Separately records **elapsed GPU span** (`max(GPUEndTime) - min(GPUStartTime)`) and **cumulative GPU work** (`sum(GPUEndTime - GPUStartTime)`) across all command buffers of a frame, marking invalid/zero Metal timestamps `gpu_timestamp_valid = false` / `-1.0 ms`.

---

## 4. Verification, Negative Controls, and LOC Accounting

1. **Dual provenance-bound correctness lock (U14):** Full independent qualification (`verdict == "pass"`, `independent: true`, all mandatory rendering and function cases `status == "exact"` on the immutable candidate commit) + target-scope pixel exactness (`0` mismatched pixels on the exact benchmarked live binary).
2. **Synchronization / hazard control:** Deterministic rapid overwrite + intermediate render-to-texture sampling test for any ring-buffer, pass-coalescing, or multi-in-flight optimization.
3. **A/A calibration control:** Same binary as A and B establishes the host noise floor before claiming any speedup.

**LOC & retirement accounting (`AGENTS.md` §8):**
- **Added:** `0` LOC until Step 2 starts; minimal A/B/A analysis script (`80–120` LOC enabling) + conditional opt-in probe only if E.0c proves external tools insufficient (`100–140` LOC). Individual optimization PRs in `renderer/metal/backend.mm` target net-neutral or net-negative LOC where redundant paths are removed.
- **Removed:** Revert any candidate returning `no_significant_gain`; remove superseded slow paths in the same PR.

---

## 5. Compact 5-Field Work Order (Reusable Template for Each Step 2 Optimization PR)

```text
Base and objective:
  Accepted faithful Metal baseline (pinned SHA) + E.0c profiler note. Optimize
  <one measured dominant bottleneck> while preserving exact 0-pixel output.
Scope and owner:
  renderer/metal/backend.mm (and renderer/live/ if submission-bound) plus
  targeted hazard regression test. No second renderer, no tolerance relaxation.
Evidence and resources:
  E.0c profiler report, A/A noise-floor calibration, split provenance binding
  (qualification commit + live binary SHA-256 + EU4/config digests), interleaved
  A/B/A blocks with cold frames excluded.
Verification:
  Full independent qualification (verdict == "pass", all mandatory cases exact)
  + 0-pixel live target-scope match; hazard control; median_speedup >=
  max(min_practical_gain, aa_noise_floor) derived from A/A receipts, ci_low > 0,
  and predeclared P95 tail-latency bound satisfied.
Stop/report:
  Revert if exactness regresses or the predeclared experimental acceptance rule
  (§2.2) is not satisfied; report SHAs, binary digests, A/B/A receipts, CI
  bounds, exactness receipts, and added/removed/net LOC.
```

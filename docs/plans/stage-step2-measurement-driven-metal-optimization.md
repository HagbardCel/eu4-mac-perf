# Step 2 — Measurement-Driven Metal Optimization (Loop B)

**Status:** Proposed stage plan; begins only after a pinned faithful Metal workload (offline qualified or live Phase F accepted scope) exists and the E.0 Rosetta profiler availability report confirms the measurement path.  
**Depends on:** Stage E.0 (profiler availability report) and Stage E.4 / Phase F (pinned faithful Metal baseline; a tightly scoped fixed-workload backend optimization may run earlier only by explicit operator approval without delaying live integration).

---

## 1. Objective and Scope

Optimize measured EU4 rendering performance on macOS Apple Silicon (x86-64 EU4 under Rosetta driving native Metal) **without weakening correctness**:
- Every optimization candidate is locked to **exact (`0` mismatched pixels)** agreement against the pinned faithful Metal baseline on all mandatory and target-scope cases.
- Every optimization is **measurement-driven**, ordered conditionally on actual profiled bottlenecks rather than a mandatory checklist.
- **No speculative architectural rewrites** (no IPC `arm64` offload daemon, no second "fast" renderer alongside the faithful Metal backend, no relaxation of command-buffer/resource lifetimes before safety is proven).

---

## 2. Measurement Methodology and Ranked Hypotheses

### 2.1 Rigorous Benchmarking Protocol (Loop B)
- **Interleaved A/B/A trial blocks:** Alternate baseline (A) and candidate (B) across independent process runs (`A1, B1, A2, B2, ...`) to control for thermal throttling and background host drift.
- **Cold vs. warm separation:** Separate first-frame shader/PSO compilation cost from steady-state frame execution. Never average cold startup into steady-state frame time.
- **No pseudo-replication:** Treat each independent run's `P50` and `P95` (not autocorrelated consecutive frames within one run) as the statistical observation unit; report effect size, confidence/spread, thermal state, macOS/SDK/hardware identity, and exact scope.
- **Distinct metrics (never conflated):**
  - **CPU render/submit cost:** `sample` / `xctrace` stacks or minimal `mach_absolute_time()` phase counters (remembering inclusive stack share != exclusive time).
  - **GPU completed-work time:** `MTLCommandBuffer.GPUStartTime` / `GPUEndTime` (only when valid and completed; missing/zero timestamps are reported as unavailable, never zero GPU time).
  - **Presentation cadence / frame latency:** Actual drawable presentation timestamps (accounting for VSync, throttling, and queueing; swap calls/s != unique displayed frames).

### 2.2 Ranked Optimization Hypotheses (Conditional on Measured Bottleneck)

| Priority | Hypothesis | Target Mechanism (in `renderer/metal/backend.mm` / `renderer/live/`) | Exactness Invariant |
| --- | --- | --- | --- |
| **1** | Draw-path CPU allocation, state lookup, and PSO cache overhead | Eliminate per-draw heap allocations, hash-map/string lookups, and redundant `MTLRenderPipelineState` / `MTLDepthStencilState` lookups in `metal_incremental_execute`. | Identical PSO/state descriptors and exact pixel output. |
| **2** | Dynamic upload and constant-buffer churn | Replace per-draw buffer allocation/copy with ring/staged `MTLBuffer` suballocation synchronized to command-buffer completion. | Lifetime safety proven across submission boundaries; zero data races. |
| **3** | TBDR render-pass and attachment load/store actions | Coalesce consecutive draws targeting the same attachment into one `MTLRenderCommandEncoder` pass; avoid redundant `MTLLoadActionLoad` / `MTLStoreActionStore` when superseded by full clear or transient depth. | Provably identical attachment contents at every observable/sampled point. |
| **4** | Storage modes and resource residency | Select Apple Silicon unified-memory `MTLStorageModeShared` vs. `MTLStorageModePrivate` based on measured CPU write / GPU read frequency. | Identical readback bytes and sampling behavior. |
| **5** | Higher-level draw batching / multi-in-flight frames | Relax single-in-flight command-buffer wait or batch compatible draws *only* if steps 1–4 leave CPU/GPU serialization as the dominant measured bottleneck. | Explicit synchronization proof + exact pixel match + negative control. |

---

## 3. Complete Function Headers and Expected Outputs

### 3.1 Minimal Opt-In Phase & GPU Timing Record (`renderer/metal/perf_probe.h`)

Introduced **only** when Step 2 measurement begins (not pre-built in E.0–E.3). Zero per-draw logging or synchronous `waitUntilCompleted` inside the hot loop.

```c
#ifndef EU4_METAL_PERF_PROBE_H
#define EU4_METAL_PERF_PROBE_H

/* Bounded, opt-in timing accumulator for Step 2 A/B/A trials.
 * Uses mach_absolute_time() for CPU phase aggregation and completed
 * MTLCommandBuffer GPUStartTime/GPUEndTime callbacks for GPU duration.
 * Never alters rendering semantics or blocks the hot draw loop. */

#include <stdbool.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint64_t frame_index;
    uint32_t draw_count;
    uint32_t pass_count;
    uint64_t cpu_encode_ns;      /* monotonic CPU time spent encoding ops */
    uint64_t cpu_submit_ns;      /* monotonic CPU time in commit/present */
    double gpu_duration_ms;      /* GPUEndTime - GPUStartTime; <0 if unavailable */
    bool gpu_timestamp_valid;    /* true iff completed & GPUEndTime > GPUStartTime */
    bool cold_compilation_hit;   /* true if any shader/PSO compiled during frame */
} Eu4FrameTimingSample;

typedef struct Eu4PerfAccumulator Eu4PerfAccumulator;

/* Allocate a fixed-capacity ring/array for `max_frames` samples (no hot-path
 * reallocations). Returns NULL on invalid capacity (0) or allocation failure. */
Eu4PerfAccumulator *eu4_perf_create(uint32_t max_frames);

/* Record one completed frame sample. Drops excess frames beyond `max_frames`
 * and increments an internal dropped counter rather than reallocating. */
void eu4_perf_record_frame(Eu4PerfAccumulator *acc,
                           const Eu4FrameTimingSample *sample);

/* Emit accumulated samples and summary metadata (cold frame count, dropped
 * count, valid GPU sample count) to `json_path` after the trial ends.
 * Returns false on I/O failure without mutating captured samples. */
bool eu4_perf_write_json(const Eu4PerfAccumulator *acc, const char *json_path);

void eu4_perf_destroy(Eu4PerfAccumulator *acc);

#ifdef __cplusplus
}
#endif
#endif
```

**Expected output and postconditions:**
- **Zero observer distortion:** `eu4_perf_record_frame` performs one O(1) struct copy into pre-allocated memory; no mutex contention, no filesystem I/O, and no `waitUntilCompleted` on the hot path.
- **Honest GPU timestamp reporting:** If `MTLCommandBuffer.GPUStartTime` or `GPUEndTime` is `0.0` or `GPUEndTime <= GPUStartTime`, `gpu_timestamp_valid` is `false` and `gpu_duration_ms` is `-1.0` (never reported as `0.0 ms`).
- **Cold/warm tagging:** Any frame that triggers lazy shader/PSO compilation sets `cold_compilation_hit = true` so the analyzer excludes it from steady-state P50/P95.

### 3.2 A/B/A Trial Evaluator (`tools/perf_compare.py`)

```python
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

@dataclass(frozen=True)
class TrialSummary:
    label: str                    # "baseline" or "candidate"
    commit_sha: str
    run_count: int                # independent runs (not raw frame count)
    warm_p50_ms_median: float     # median across independent runs' warm P50
    warm_p95_ms_median: float     # median across independent runs' warm P95
    gpu_valid_run_count: int
    cold_frames_excluded: int

@dataclass(frozen=True)
class PerfDecision:
    verdict: Literal["accepted_improvement", "no_significant_gain", "regression", "invalid_trial"]
    correctness_exact: bool       # MUST be True (0 mismatched pixels) to accept
    cpu_p50_delta_pct: float
    cpu_p95_delta_pct: float
    gpu_p50_delta_pct: float | None
    notes: tuple[str, ...]

def evaluate_aba_trials(
    baseline_runs: list[Path],
    candidate_runs: list[Path],
    correctness_receipt: Path,
) -> tuple[TrialSummary, TrialSummary, PerfDecision]:
    ...
```

**Expected output and postconditions:**
- **Correctness lock first:** If `correctness_receipt` does not confirm `exact` (`0` mismatched pixels across all mandatory and target-scope cases), returns `verdict = "invalid_trial"` and `correctness_exact = False` regardless of speedup.
- **Independent-run statistics:** Computes per-run warm `P50` and `P95` after dropping `cold_compilation_hit == true` frames, then aggregates across independent runs. Fails with `"invalid_trial"` if run counts are unbalanced, interleaved order is missing, or dropped-sample overflow occurred.

---

## 4. Verification and Negative Controls

1. **Exact correctness lock:** Every optimization PR must pass full independent qualification (`validation/qualify.py`, `0` mismatched pixels) and exact pixel match against the pinned faithful Metal baseline on the benchmarked scope.
2. **Synchronization / lifetime negative control:** For ring-buffer or pass-coalescing changes, add a deterministic test with rapid buffer overwrite / intermediate target sampling to verify no hazard or stale read.
3. **Null-change A/A calibration control:** Before claiming a speedup, run an A/A trial (same binary as both A and B) to establish the host measurement noise floor.

**Estimated bottom-up LOC envelope:** ~150–250 LOC for `perf_probe.{h,mm}` + `tools/perf_compare.py` (when Step 2 starts); individual optimization PRs should be small, targeted, and often net-neutral or net-negative in `renderer/metal/backend.mm`.

---

## 5. Compact 5-Field Work Order (Template for Each Step 2 Optimization PR)

```text
Base and objective:
  Accepted faithful Metal baseline (pinned SHA). Optimize <one measured
  bottleneck from ranked hypotheses 1-5> while preserving 0-pixel exactness.
Scope and owner:
  renderer/metal/backend.mm (and renderer/live/ if submission-bound) plus
  targeted hazard/regression test. No second renderer, no tolerance relaxation.
Evidence and resources:
  E.0 profiler report, A/A noise-floor calibration, and interleaved A/B/A
  warm P50/P95 measurements on matched hardware/thermal conditions.
Verification:
  Exact 0-pixel match vs faithful Metal baseline; full independent qualification;
  interleaved A/B/A report showing reproducible warm improvement above noise.
Stop/report:
  Revert or stop if exactness regresses or measured warm improvement is within
  noise; report commit SHAs, A/B/A receipts, exactness receipt, and LOC delta.
```

# PR #341 Architectural Review Reconciliation (R01–R34)

**Reviewed PR head:** `661b68362a08c6bfc14b271685b803db2501d72d`  
**Base revision:** `origin/redevelopment` at `dd523c37`  
**Outcome:** **32 of 34 findings fully agreed and incorporated** into the stage plans; **2 findings (R31, R34) partially disagreed** with explicit technical rationales below.

---

## 1. Rationales for Partial Disagreements (R31 and R34)

### R31 — Premature Design of a Maintained Profiling Subsystem (Partial Disagreement)

**Where we agree:**
- We must **not** implement `renderer/metal/perf_probe.h` before E.0c determines what existing external tools (`sample`, `xctrace`) provide on x86-64 under Rosetta.
- Claiming *"zero observer distortion"* was too strong: even an O(1) preallocated struct copy and an asynchronous completion handler have small nonzero CPU and scheduling overhead.
- If a timing accumulator is later introduced, it must explicitly handle completion-callback concurrency/ordering and multi-command-buffer frames (one command buffer's GPU duration is not equivalent to total frame GPU time once multi-in-flight/multi-pass submissions exist).

**Where we disagree (rationale):**
- External profilers (`sample`, `xctrace`) are excellent for **hotspot attribution** (finding *where* time is spent), but they are poorly suited as the automated statistical signal for **interleaved A/B/A block trials** across many independent runs—particularly when we must separate cold shader/PSO compilation frames from steady-state warm frames and capture `MTLCommandBuffer.GPUStartTime`/`GPUEndTime` alongside CPU encode/submit phase times without manual Instruments GUI export.
- Erasing the timing-probe contract entirely would force the Step 2 execution agent to invent an ad-hoc timing format later (risking `waitUntilCompleted` distortion or `0.0 ms` invalid-timestamp bugs).
- **Resolution applied in [stage-step2-measurement-driven-metal-optimization.md](stage-step2-measurement-driven-metal-optimization.md) §1 and §3.2:** Demoted the probe to an explicitly **deferred, conditional design sketch** (zero implementation commitment ahead of E.0c), dropped the overstated "zero distortion" claim, and added explicit requirements for callback concurrency and multi-command-buffer GPU aggregation.

---

### R34 — Plans Duplicate Permanent Rules and Specify Function Headers Too Early (Partial Disagreement)

**Where we agree:**
- Repeating permanent `AGENTS.md` and `docs/architecture.md` rules across all seven plan files creates synchronization drift. Those duplicated sections have been removed from the stage plans and replaced by a single reference in [README.md](README.md).
- **Speculative** function headers and structs whose binary ABI or recurring need is *not yet verified* (`ObservedShaderProgram`, `ShaderCoverageResult`, `ProfilerProbeResult`, `GfxClearArgs`, `GfxViewport`, `tools/correspondence.py`, `ScopedEquivalencePolicy`) were premature and have been **removed** in full.

**Where we disagree (rationale):**
- The project operator explicitly requested *"the complete architectural design and function headers as well as a well-defined description of the expected function output."*
- Where the repository boundary is **already established** in `dd523c37` (`renderer/workload.h`, `renderer/metal/backend.h`, `renderer/adapter.h`, `renderer/engine/gfx_set_constant_buffer.hpp`, `docs/knowledge/gfx/metal-init-interface.md`), providing exact C/C++ function headers and postconditions in the stage plans (`gfx_draw_prepare`/`gfx_draw_commit_state`, `eu4_replay_*_incremental`, `metal_incremental_create_program`/`target`/`destroy_target`, `eu4_live_metal_*`) **reduces** implementation drift and review churn for local and autonomous DSH agents—as demonstrated by this very review, which was able to catch concrete composition bugs (R04–R07, R10–R12) *before a single line of code was written* precisely because those interfaces were stated concretely.
- **Resolution applied across all plans:** Retained concrete function headers and postconditions **strictly** for established repository boundaries, while removing all speculative unverified-ABI structs and marking unverified EU4 binary layouts as explicitly opaque/TBD pending sealed instruction-level proof.

---

## 2. Complete Reconciliation Table (R01–R34)

| ID | Stage | Disposition | Where Addressed in Updated Plans | Remaining Evidence-Dependent Decision |
| --- | --- | --- | --- | --- |
| **R01** | E.0 | **Agreed** | `README.md` (dependency graph), `stage-e0` §1 | None; E.0a unblocks E.1 immediately. |
| **R02** | E.0 | **Agreed** | `stage-e0` §2 (linked vs. draw-time `flip_v` identity; 4 artifact states) | E.0b measures actual startup/menu variant count. |
| **R03** | E.0 | **Agreed** | `stage-e0` §3 (removed permanent E.0 dataclasses; 0 source LOC) | None. |
| **R04** | E.1 | **Agreed** | `stage-e1` §2 & §3.1 (complete `Eu4DrawOperation` provenance table + `GfxDrawBindingContext`) | E.0a confirms exact per-field source for selected draw. |
| **R05** | E.1 | **Agreed** | `stage-e1` §2, §3.1, §4 (always emit complete effective state; 4-draw dirty-flag control) | None. |
| **R06** | E.1 | **Agreed** | `stage-e1` §2, §3.1, §4 (`gfx_draw_prepare` read-only; `gfx_draw_commit_state` post-`EU4_OK` only) | None. |
| **R07** | E.1 | **Agreed** | `stage-e1` §3.1 (`GfxDrawScratch` caller-owned lifetime contract) | None. |
| **R08** | E.1 | **Agreed** | `stage-e1` §3.2 (narrow incremental replay driver; no general ordered converter) | None. |
| **R09** | E.1 | **Agreed** | `stage-e1` §3.2, §3.3, §4 (2 outcomes, `compile_metal`/`compile_gl` closures, `omit_operation` single-draw control) | Operator approval of `TRUSTED_ABI` & build closure. |
| **R10** | E.2 | **Agreed** | `stage-e2` §2.1 & §4 (empty incremental seed admission; ordered `validate_initial` unchanged) | None. |
| **R11** | E.2 | **Agreed** | `stage-e2` §2.2 (runtime program/target tables in backend + `Eu4AdmissionState`) | Exact list of internal call sites audited during E.2a. |
| **R12** | E.2 | **Agreed** | `stage-e2` §2.2, §3.1, §4 (`color_texture_index` aliasing, atomic target+texture retirement, reused-address control) | `destroy_program` added when live scope demands it. |
| **R13** | E.2 | **Agreed** | `stage-e2` §3.2 & §3.3 (removed invented `GfxClearArgs`; reuse both clear prep & exec helpers) | Sealed instruction check for `_GfxClear` flags/masks/clear values. |
| **R14** | E.2 | **Agreed** | `stage-e2` §3.3 (removed invented 6-float `GfxViewport`; retain raw 24-byte ABI record) | Sealed instruction check for `_GfxSetViewPort` dword order. |
| **R15** | E.2 | **Agreed** | `stage-e2` §1 (demand-driven trigger table; GL parity only when needed for qualified ref) | Driven by E.3b/E.3c observations. |
| **R16** | E.3 | **Agreed** | `stage-e3` §2.1 (enforceable fail-stop GL symbol trap covering indirect calls; scoped zero-GL claim) | Exact trapped symbol list verified against `inventory.md`. |
| **R17** | E.3 | **Agreed** | `stage-e3` §2.2 (historical bootstrap reuse/discard inventory; no historical runtime dep) | None. |
| **R18** | E.3 | **Agreed** | `stage-e3` §2.3 (shared primitives in `adapter_metal.mm`; thin live-only `renderer/live/`) | None. |
| **R19** | E.3 | **Agreed** | `stage-e3` §2.4 (`metal-init-interface.md` authoritative by reference; thin ABI wrapper separated from layer handoff) | Unresolved fallback texture format & sample-record fields verified in sealed init body. |
| **R20** | E.3 | **Agreed** | `stage-e3` §2.5 (3-outcome table: planned stop vs. preflight refusal vs. terminal sticky failure) | None. |
| **R21** | E.3 | **Agreed** | `stage-e3` §2.6 (back-buffer identity/resize, format/color-space, `nextDrawable == nil`, multi-frame `N -> N+1` check) | Back-buffer engine identity confirmed in E.3a/E.3b. |
| **R22** | E.3/E.4 | **Agreed** | `README.md`, `stage-e3` §1 (E.3b/E.3c as milestones inside demand-driven loop; E.4 caps pulled forward if needed) | Driven by first live frame observations. |
| **R23** | E.4 | **Agreed** | `stage-e4` §1 & §4 (corrected `Eu4TextureUpdate` whole-level limit; subregion extension + outer-pixel control) | Implemented only when rectangular update is load-bearing. |
| **R24** | E.4 | **Agreed** | `stage-e4` §1 (explicit capability gap register for indexed base-vertex, mip/compressed dynamic textures, resolve) | Driven by observed original-GL gaps. |
| **R25** | F | **Agreed** | `stage-e4` §2 (removed `tools/correspondence.py` & boolean flags; provenance-derived correspondence) | None. |
| **R26** | F | **Agreed** | `stage-e4` §2 (removed `ScopedEquivalencePolicy`; exactness is sole default) | Operator approval only if a specific numerical mechanism is later proven. |
| **R27** | F | **Agreed** | `stage-e4` §2 (actual `compare_pixels()` signature + `max_channel_error`; independent 3-way pairwise table) | None. |
| **R28** | F | **Agreed** | `stage-e4` §3 (7-row representative live coverage matrix) | Operator review of matrix when scenes become reachable. |
| **R29** | Step 2 | **Agreed** | `stage-step2` §2.2 & §3.1 (interleaved A/B/A blocks, drift-adjusted $S_i$, A/A noise floor, explicit verdict rules) | Exact minimum practical gain threshold set per experiment. |
| **R30** | Step 2 | **Agreed** | `stage-step2` §2.1 & §3.1 (`ProvenanceBinding` tying commits, binary digests, workload, shaders, and receipts) | None. |
| **R31** | Step 2 | **Partially disagreed** | `stage-step2` §1 & §3.2; rationale in §1 above | E.0c determines whether external tools suffice for automated A/B/A metrics. |
| **R32** | Overall | **Agreed** | All stage docs §4 (Added/Removed/Net/Reused/Deployment-closure accounting + removed premature tooling) | Each stage LOC envelope approved individually under `AGENTS.md` §8. |
| **R33** | Overall | **Agreed** | `README.md`, `stage-e0`, `stage-e3` (aligned with `AGENTS.md` §12 bounded live-session authorization) | None. |
| **R34** | Overall | **Partially disagreed** | `README.md` + all stage docs; rationale in §1 above | None. |

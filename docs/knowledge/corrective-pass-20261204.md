# Corrective pass N01–N17 (2026-12-04)

Reviewed revision `e8b48c44`; corrected boundary `1d7d485f` (plus this delivery
commit); baseline `dac6b496`. At that boundary PR #337 was open and unmerged
(it merged on 2026-12-05); the pass performed no autonomous migration or
independent qualification and did not implement WP4–WP9.

## Findings and dispositions

| Finding | Disposition | Correction | Verification | Limitation |
| --- | --- | --- | --- | --- |
| N01 Metal completion association | Corrected (`e962d76d`) | Completion requires the cursor at an admissible interior frame boundary; implicit association only at the initial operation and only for an encodable command; after completion only `metal_frame_transition` reassociates. | Direct-host controls: completion outside a boundary, operation/readback reassociation, completed successor, sticky failure. | — |
| N02 Frame observation scheduling | Corrected (`e962d76d`) | One observation loop for frame and ordinary operations; observations scheduled at a frame boundary are refused by the shared schedule check for both backends; a frame must follow an operation. | Multi-frame controls for observations before/at/after an interior boundary on GL and Metal. | — |
| N03 Shader whole-array alias | Corrected (`3789a3af`) | Any remaining whole-array use (argument, alias, assignment) in a reachable body marks the access unproven, so an incomplete captured prefix is refused even with a direct in-prefix access. | Declared helper-`data[8]` regression refused; prior array controls retained. | No general GLSL parser; the conservative scan is intentionally textual. |
| N04 Emulation completion | Corrected (`6759d709`) | Instruction-window completion is distinct from a declared function invocation. `function_invocation` requires a declared return RVA, a normal return and the return-PC/RSP invariants; instruction-window runs report boundary or return to the engine sentinel. | Unit scope controls and both Ghidra integration windows. | The retained emulated `_GfxSetConstantBuffer` observation remains an instruction-window experiment, not a whole-function invocation. |
| N05 Executable memory and access logs | Corrected (`6759d709`) | Access classification during observation separates code reads, declared/stack reads and writes, undeclared accesses and executable writes; executable writes are refused; only bounded violation samples are retained. | Parameterized undeclared read/write and executable-write controls. | — |
| N06 Emulation admission | Corrected (`6759d709`) | Requested initial bytes and registers are verified against the observed pre-state; regions match by address, not table order; access counts reconcile; completion cannot disagree with termination or violations; the supported register domain and excluded RFLAGS/SIMD state are declared. | Unit pre-state/register/reordering/consistency controls; integration runs. | Initial RFLAGS/SIMD state is an explicit experiment condition, not established original state. |
| N07 Differential identity and scope | Corrected (`c059356e`) | Experiments declare the candidate function, resolved original function identity and comparison scope; the window must lie inside the resolved body, and whole-function comparison requires the function-invocation emulation scope. | Unit scope/identity controls; live Ghidra resolution. | — |
| N08 Full declared effects | Corrected (`c059356e`) | The set-constant comparison covers the full candidate-observed `0x130` context including offset `0x20`, excludes only role-normalised pointer bytes, compares handle/buffer preservation, and marks uncompared declared regions incomplete; offsets and payload lengths are checked. | Offset-`0x20` falsification and uncompared-region controls. | The original context region may exceed the candidate interface; the excess is reported as a scope limitation, not silently compared. |
| N09 Candidate extensibility | Corrected (`c059356e`) | Development roles, protocol construction and effect comparison live in the candidate-admitted `renderer/engine/function_experiments.py` registry; the tool is a thin executor; arbitrary object pre-state is accepted; the fixed pattern remains the trusted corpus default. | Unit registry/arbitrary-pre controls; both integrations. | A new function also needs a candidate development adapter case in `renderer/engine/function_adapters.cpp`. |
| N10 Trusted observation boundary | Corrected (`0d38c87c`) | Qualification compiles the validator-owned observation adapter against candidate function semantics; the candidate development adapter is excluded from the qualification closure and allowlist; the adapter and function headers are trusted ABI. | Tampered candidate adapter excluded; trusted-adapter corpus exact. | — |
| N11 Window placement | Corrected (`53ba26bc`) | Probe moved to shared original-process observation, Foundation JSON, actual `CGDisplayBounds` identity, one visible game window, containment, expected geometry with a documented title-bar allowance, foreground isolation and conflicting-window reporting. | Live v5: all window checks true on the `EU4 Test` display; admission negatives retained. | The title-bar allowance (64 px) is a documented calibration knob; the probe is read-only. |
| N12 Process lifecycle | Corrected (`53ba26bc`) | The owner snapshots/restores game settings, records the debuggee pid, terminates and verifies it on success/failure/timeout (zombie-aware), retains `lifecycle.json` and the LLDB log, and fails on unverified cleanup. | Live v5: debuggee terminated, settings unchanged; lifecycle unit controls. | The debuggee is terminated before its parent reaps the zombie; reaping is the OS parent's responsibility and is recorded, not claimed. |
| N13 Trace consolidation | Corrected (`53ba26bc`) | Raw capture in the LLDB script; one admission predicate in the driver; loaded-library UUIDs and supplied digests verified; probe through the shared process owner; register helpers deduplicated; debuggee pid recorded. | Trace admission/lifecycle tests; live v5. | — |
| N14 Canonical inspection | Corrected (`1d7d485f`) | Selected canonical operation returned whole, with canonical referenced resources; target-attached producers labelled inferred; one validated pagination helper shared with discovery; duplicate summary key removed. | Inspection controls: canonical fields, buffers/state, paged lists, invalid limits/offsets. | — |
| N15 Comparison correspondence | Corrected (`1d7d485f`) | Image equality is separate from experimental correspondence; only matched identities establish a verified reconstruction prefix; declared-only, undeclared and malformed identities do not. | Correspondence controls: matching images with missing/mismatched/malformed identities. | Future live streams still require an explicit correspondence mapping; the current manifests carry workload identity only. |
| N16 Evidence isolation and bounded output | Bounded output corrected (`1d7d485f`); **read isolation not established** | Tool-level path admission, symlink/tree refusal, protected-path refusal and the validator boundary are enforced; the complete emulation is retained as an artifact with a bounded stdout summary. | Evidence path controls; bounded-summary unit control; DSH integration. | The installed DSH sandbox restricts writes, not reads. The agent's shell and ordinary file tools can still read protected references; read denial requires operator-level filesystem permissions/ACL or a separate identity and is not claimed. |
| N17 Census | Corrected (this delivery) | Every maintained file is assigned once (`tools/function_differential.py` reverse engineering, `renderer/__init__.py` engine, `tools/window_probe.mm` shared); baseline, reviewed and corrected columns reproduced from the committed source. | Documented script reproduces 30,236. | The corrected boundary exceeds the 29,500 ceiling by 736; the remaining-workbench allocation is submitted for approval. |

## Corrected census

| Revision | Total | Change |
| --- | ---: | ---: |
| Baseline `dac6b496` | 24,174 | — |
| Reviewed `e8b48c44` | 29,097 | +4,923 |
| Corrected boundary | 30,236 | +1,139 |

Responsibility rows and the remaining-workbench allocation are in
[budget.md](../budget.md). The corrected boundary is over the standing ceiling;
the operator decision is recorded there.

## Verification

- Maintained Python suite with the Ghidra project provisioned:
  `python3.14 -m unittest discover -s tests` — 123 tests, all pass, 5
  evidence/host-dependent skips.
- DSH integration: `node --test dsh/plugin/tests/integration.test.js` — 6 tests,
  all pass.
- Trusted self-test: `python3.14 -m validation.qualify --candidate "$PWD"
  --commit <head> --out <fresh> --self-test` — ten mandatory cases exact; the
  aggregate verdict is `fail` by design. This is not independent qualification.
- Native controls: `eu4-direct-workload` exits 0 with the new lifecycle and
  observation controls; the live v5 trace is retained under
  `$EU4_EVIDENCE_ROOT/research/native-trace-v5-20261204` with the window checks,
  loaded-library identities and lifecycle record.
- Differential: the two Ghidra integrations agree; altered observations,
  uncompared regions and identity/scope violations are refused.

## Decisions required

1. A corrected ceiling (or at least 736 lines of further consolidation).
2. The N16 read-isolation mechanism (filesystem permissions, ACL or separate
   execution identity), or an explicit decision to keep the tool-level boundary
   with the documented limitation.
3. The remaining-workbench allocation (2,700–4,400 maintained lines; revised
   whole-workbench ceiling approximately 32,900–34,600).
4. Explicit authorization before any merge, independent qualification or
   autonomous migration session.

## Localized closure P01–P12 (reviewed `e2ee261f`)

| Finding | Correction | Verification |
| --- | --- | --- |
| P01 protocol extensibility | Shared host runner consumes serialized text; development serialization in the candidate registry; trusted qualification calls the same primitive; test-local third adapter | Third-adapter control; force corpus; trusted corpus |
| P02 correspondence | Adapters declare the original identity; checked before execution; a mismatched genuinely resolved function is refused | Real-Ghidra incomparable control |
| P03 effect accounting | Compared/pointer/guard/unobserved ranges; 0x180 mutation incomplete; interior object pointer; additional regions | Mutation/interior/pointer controls |
| P04 build provenance | Host digest and commit recorded; association classified unverified (no receipt) | Identity assertion |
| P05/P06 emulation | Return before window completion; conditional state label; actual whole-function invocation; access projection consolidated | Equal-return invocation integration; unit controls |
| P07–P10 lifecycle/trace | Unconditional finalization incl. cancellation; one deadline; identity-bound cleanup; missing identity unverified; zombie truthful; trace decode/duplicates/breakpoint/probe | Cancellation, missing-identity, settings, probe controls |
| Metal residual | Associated but non-encodable command buffers refused for operations/readbacks | Direct-host control |
| P11 correspondence | Canonical lowercase SHA-256 required; same-invalid identities do not establish a prefix | Comparison controls |
| P12 retained artifact | Emulation artifact mandatory; bounded summary | CLI/DSH controls |

Census: `dac6b496` 24,174 → `e8b48c44` 29,097 → `e2ee261f` 30,236 → this
boundary **30,691** (+455; 1,191 over 29,500). The read-isolation decision is in
[architecture.md](../architecture.md); it remains an operator gate.


## Foundation closure Q01–Q08 (reviewed `4ea0404c`)

| Finding | Correction | Verification |
| --- | --- | --- |
| Q01 | Adapters declare the supported semantic scope; internal windows are not treated as full candidate execution | Unsupported-internal-window and unsupported instruction-window controls |
| Q02 | Execution, observed agreement/divergence and completeness separated; candidate failure is an execution error | Failure and incomplete-divergence controls |
| Q03–Q05 | Generation identity (start + executable) before any signal, absence vs query failure, pid-record reconciliation, failure-independent finalization with blocked settings | Identity mismatch, query failure, pid reuse, cleanup exception, cancellation-after-acquisition controls |
| Q06/Q07 | Shared monotonic deadline and probe budget; approved library UUIDs admitted and matched against the loaded identity | Trace admission and real-Ghidra integrations |
| Q08 | Declared identity distinguished from provenance established against the admitted workload input | Identical-valid-unverified-digest control |

Census: `4ea0404c` 30,691 → this foundation **31,001** (+310; 301 over the proposed
30,700 ceiling). The increase is the mandated verification; no expansion is
approved. The architecture statement for Metal attributes/cube/RGB8 was corrected.

# Which responsibilities still earn their cost?

## 1. Decide which responsibilities still matter

**With today's knowledge, would we implement this capability again to migrate EU4 to native Metal?** Name the present scientific question, operational safeguard or regression it serves. An internal caller, a test of the tool itself or inclusion in a historical milestone establishes a dependency. None establishes a continuing need.

| Finding | Disposition |
| --- | --- |
| The underlying question is settled and no current claim or safeguard depends on rerunning the experiment. | Preserve evidence, conclusions, provenance and limitations. Retire the obsolete implementation, dedicated adapters, entry points, fixtures, tests and instructions together. No replacement is needed. |
| A narrower question remains. | Keep the smallest adequate operation. Transfer unique observations and negative controls still needed for that question, then remove the rest of the chain. |
| A current correctness claim or operating constraint still depends on the capability. | Keep it or demonstrate an equivalent simpler method before removal. A real failure that only this control detects is a reason to preserve coverage. |

Apply this test to the **whole chain**, including the final consumer. The agent may consolidate or retire obsolete responsibilities and redundant regressions without permission per case. Show which continuing claims still have coverage. A historical fixture, a dedicated host or a mandatory label alone cannot justify retention. Respect the [active validator](#3-qualification-boundaries) when a change affects its corpus.

### Scientific continuity

**Backwards compatibility is not a project objective.** Replace obsolete interfaces outright. Update continuing consumers together and keep one current representation per responsibility. Apply this to renderer and workload representations, serialization, shader associations, replay, acquisition requests and receipts, diagnostic and qualification interfaces, launchers and agent tools. Retain an adapter only for a named continuing consumer, a necessary effect and an explicit retirement condition.

Preserve useful evidence unchanged with its identity, scientific classification, provenance, conclusions, limitations and relevant producer revision and artifact identities where available. Keeping evidence creates no obligation to read every historical format in current code. Git can supply an earlier implementation for exceptional inspection if the dependencies and environment remain available.

For a continuing claim, reuse the relevant observations directly, convert once into a separate artifact with recorded source and transformation, or reacquire. Retire obligations that no longer serve a claim. Verify current behavior and preserve distinct controls. Do not retain obsolete readers, CLI shapes, execution paths or tests solely for historical acceptance. A one-time conversion supplies no reason to automate future migration.

## 2. Applying the test to the baseline

The [entry document corrections](implementation/01-mission-and-architecture.md#correct-the-entry-documents-during-adoption) belong to policy adoption. No deletion is a prerequisite. The agent may consolidate during adoption or migration based on actual use, dependencies and budget pressure. No candidate below has guaranteed savings or zero removal risk.

| Responsibility under review | Case for retirement | What could still justify code? |
| --- | --- | --- |
| Ghidra P-code emulation and offline CPU experiments | The mandatory 414-scenario constant-buffer case runs without regeneration. [`run_function`](../../validation/qualify.py) passes [frozen inputs and references](../evidence.md#constant-buffer) to [`run_corpus`](../../validation/function_compare.py). This resolves only that consumer. | Check [`_emulated_original`](../../tools/function_differential.py) and other scientific uses. If obsolete, retire [`tools/emulate.py`](../../tools/emulate.py), [`EmulateFunction.java`](../../tools/ghidra/EmulateFunction.java), [`eu4_emulate`](../../dsh/plugin/tools.js), dedicated helpers, tests and instructions together. Assess static Ghidra queries separately. |
| Specialized LLDB workflows | Remove repeated function-specific orchestration when established tools or shared observations suffice. | Actual replacement dispatch, object identity, input preservation and aliases can be consequential even before the first draw. Keep the means of establishing them where required. |
| Full GL export, offline inspection, old formats | Retire staging, browsing, conversion and dedicated tests for evidence that no longer needs executable replay. Immutable evidence can outlive a workflow. | Targeted original draw, shader, resource and pre-swap observations remain useful. [GL observation](../../tools/capture/gl_observation.c) and serialization also serve the current validator. [Workload preparation](../../tools/workload_view.py) supports admission. Separate those lasting needs from optional export. |
| Prepared shader associations and hand-written shader paths | Retire manual preparation, loaders and specialized execution paths as their purpose disappears. Avoid parallel live and replay translators. | Necessary engine-facing linkage, executable bindings and omission checks survive a translator change. A scoped historical culling assumption supplies no general rule. |
| Replay modes, fixtures and hosts | Remove duplicate setup and whole execution paths maintained solely for obsolete cases. Host count and image size are poor criteria. | A distinct architecture, causal omission, resource continuity or refusal before mutation can detect a failure that a larger final image hides. |
| Optional headless execution | Absent a concrete independent development use, retire the [`--headless` branch and overlay](../../dsh/run.py), dedicated configuration and [tests](../../tests/test_launcher.py) together. | Preserve shared web support. Retain headless only for demonstrated utility. [Interactive adoption](architecture-and-scope-gaps.md#native-goal-entry-and-continuation) requires neither repair nor removal. |
| Live supervision and legacy helpers | Consolidate overlapping settings handling and remove the runtime import of `23e8b99c` without waiting for a general runner rewrite. | Direct and debugger launches need the same lease, manual-game exclusion, display and focus isolation, deadlines, owned cleanup and restoration of both settings locations. Establish those effects with the historical checkout absent. Shared lock identity remains necessary while other launchers can own the installation. |

### Baseline findings

| Assessment | Evidence and limits at `e251536e` |
| --- | --- |
| Dead-code candidates | Source searches found only definitions for [`_DERIVATIVE`, `_read_call`, `_split_arguments`](../../tools/shader_translate.py) and [`EU4_GL_MAX_COMPONENTS`](../../tools/capture/gl_observation.c). Draw and clear both call `collect_raster_state` and `fill_target`. [`_relations`](../../tools/workload_view.py) populates `colors` without reading it. [`adapter_io.h`](../../renderer/adapter_io.h) defines an apparently unused `write_result`. The [engine](../../renderer/engine/function_adapters.cpp) calls its own implementation. |
| Duplication and conditional savings | [Draw](../../renderer/engine/gfx_draw.cpp) and [vertex binding](../../renderer/engine/gfx_set_vertex_buffers.cpp) duplicate `load_at`. Extraction may cost more than it saves. [Metal](../../renderer/metal/backend.mm) already shares `execute_draw` and `execute_clear_op`. Consolidating ordered and incremental preparation depends on preserving resource lifetimes and refusal before mutation. |
| Binary scope | [CMake](../../CMakeLists.txt) compiles [`workload.mm`](../../renderer/workload.mm) into live Metal and GL capture. The [validation host](../../validation/host.mm) calls both `eu4_workload_load` and `eu4_replay_metal_incremental`. Excluding file loading from two binaries alone saves zero maintained lines. |
| Stale capability descriptions | [Status](../status-history.md#open-workbench-and-live-integration-boundaries) denies incremental clear despite [scoped Metal support](../status-history.md#stage-e2a-incremental-metal-lifecycle-and-clear). The [texture guide](../workload.md#textures-bindings-and-samplers) excludes Metal cubes and limits uploads to RGBA8. The [backend](../../renderer/metal/backend.mm) selects `MTLTextureTypeCube` for admitted cubes. `texture_pixel_format` also maps BGRA8, RGBA16F and BC3 under [specific restrictions](../workload.md#ordered-workloads). |
| Withdrawn finding | The [renderer index](../knowledge/renderer/README.md) still attributes DXT5 nonconformance to the driver. The [corrected experiment](../knowledge/renderer/compressed_textures.md#corrected-experiment) withdrew that conclusion because the diagnostic reversed the alpha and color blocks. |
| Evidence retention conflict | The [guide](../evidence.md#retained-original-collections) excludes payloads from Git, yet the [contract](../knowledge/functions/_GfxSetConstantBuffer/contract.md) links a [tracked pilot receipt](../knowledge/functions/_GfxSetConstantBuffer/pilot/observations-2026-10-18.json). Preserve it. Verify external identity, recovery and links before deduplication. The [emulated pilot and frozen corpus](../evidence.md#_gfxsetconstantbuffer) cannot replace the 64 unavailable original-session transcripts. |

## 3. Qualification boundaries

**Separate investigation from acceptance.** The cooperative agent may inspect original observations, expected images and reference values. Preserve independently sourced, unmodified evidence. The candidate must compute the result and actually execute the recovered behavior. Case-specific answers, expected-output substitution and using candidate results to fill missing references remain prohibited.

**Review each protection by purpose.** Retain the smallest mechanisms that protect the host, original executable, data, evidence integrity, process cleanup and reproducibility. Reassess [Seatbelt compilation and execution](../../validation/worker.py), expected-output read bans, [denial tests](../../tests/test_qualification.py), redundant hashes, rigid environment pins and trust machinery individually. Retire a property aimed solely at hypothetical cheating, including its dedicated controls, without reproducing it. Separate any real write protection, input identity, platform applicability or cleanup obligation first. New adversarial controls require a demonstrated problem and explicit justification.

**Independent qualification.** Prefer transparent builds and execution under the approved clean validator. From a separate checkout, the validator independently builds the immutable candidate and controls case selection, input verification, references, observations, comparison rules and exact verdict. Preserve reproducible receipts, including toolchain and environment. Show that consequential failures such as omitted work, wrong input, wrong behavior or damaged evidence are detectable. A [missing update](architecture-and-scope-gaps.md#6-what-the-independent-gate-proves) can leave the final image unchanged.

**Authority to retire tests.** The agent may consolidate obsolete obligations without first passing the cases being retired. Preserve coverage of continuing claims and judge synthetic fixtures by the defects they detect. Material weakening of a continuing claim, changes to exactness or tolerance and substantive redefinition of qualification require explicit review and approval.

Group necessary validator updates without blocking unrelated work. Until an approved successor takes over, the current validator remains authoritative for its corpus. Identify the validator revision and corpus behind each result. Missing mandatory evidence prevents an aggregate pass under that revision.

### Proportionate verification

| Change | Evidence warranted |
| --- | --- |
| Documentation | Check accuracy, consistency, links, source references and diff scope. |
| Local diagnostic or acquisition logic | Exercise the affected path with focused positive and negative observations. |
| Renderer implementation | Run applicable authentic differentials and regressions. |
| Shared execution or resource semantics | Broaden checks across affected backends, ordering, lifetime and intermediate state. |
| Operational safeguards | Exercise affected admission, cancellation, display isolation, cleanup and restoration controls. |
| Independent qualification | Verify continuing claims and failure detection. Review material verdict changes explicitly. |

Choose the checks that could reveal a consequential failure. Use full independent qualification at meaningful milestones or when needed for an acceptance claim. Routine exploration and documentation changes do not warrant the complete build matrix and regression corpus by default.

## 4. How to read the size target

The [original component ranges](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/component-audit-and-consolidation.md#3-projected-lean-repository-budget) sum to **21,900–26,500** maintained lines. Reaching that aspiration would require a net reduction of **24,990–29,590** from 51,490. The architectural target of 29,500 requires 21,990. None of these differences is a demonstrated saving or a new allowance.

| Cost category | Example | Accounting rule |
| --- | --- | --- |
| Confirmed removal | An unreferenced helper after checking callers and controls | Credit the measured deletion once. |
| Consolidation | Shared setup in two hosts | Subtract replacement code and surviving tests. Count file moves on both sides. |
| Conditional retirement | Trace, GL acquisition, prepared associations, qualification worker | Credit measured savings when the obsolete chain retires or the narrower substitute is in place. |
| New capability | Live program linkage, active-context GL operations, trusted observation and tests | Estimate additions independently, including build integration and controls. |

The initial 400–600-line translator sketch excludes uncosted linkage, consumer compatibility, architecture and test work. The proposed 5,500–6,500 test lines assume substantial coverage transfer. Neither figure is a delivery estimate.
Use the [aggregate ceiling and reporting rules](realignment-roadmap.md#aggregate-source-allowance) for adoption. Projected savings do not finance new work.

# Component audit and consolidation options

Use the [baseline census](README.md#2-source-census) for counts and the [technical findings](architecture-and-scope-gaps.md) for evidence. The rows below identify dependencies across domains. They overlap and cannot be summed as savings. No deletion is authorized by this audit.

## 1. What can change independently?

| Component | Recommended action | What must survive |
| --- | --- | --- |
| [Shader helpers](../../tools/shader_translate.py) and [adapter I/O](../../renderer/adapter_io.h) | `_DERIVATIVE`, `_read_call`, `_split_arguments` and the header's `write_result` have no apparent call sites in the reviewed tree. Confirm with focused tests and both builds in a bounded cleanup. | Keep `_SPECIALIZED_DERIVATIVE` and the distinct function-adapter writer. Count only lines actually removed. |
| [Workload loader](../../renderer/workload.mm) | `eu4_workload_load` is called by [the replay host](../../validation/host.mm) and exported by both x86-64 Metal live and GL capture libraries. If separating I/O reduces the linked code, check the artifacts before and after. | Keep canonical validation shared. Moving parsing to another file saves no maintained source by itself. |
| [Engine](../../renderer/engine/) and [live adapters](../../renderer/live/) | Consolidate repeated ABI decoding as each replacement is exercised. Keep patching, process identity, readable-range checks and platform handoff with the adapter. | Verify retained behavior before removing a hook. The live depth object participates in the initialization witness through `eu4_live_metal_depth_state` and its device check. It cannot simply be deleted as unused. |
| [OpenGL](../../renderer/gl/backend.c) and [Metal](../../renderer/metal/backend.mm) | Extend the existing operation paths as needed. Share execution where ordered and incremental behavior coincide. Keep preparation differences that follow from future operations being unknown. | Check target switches, recreate versus update, resource identity, previously encoded reads, attachments and ordering. The live library's OpenGL framework dependency supports interception. Linkage alone does not demonstrate GL rendering. Preserve prohibited-call detection. |
| [DSH](../../dsh/plugin/tools.js), [candidate snapshots](../../tools/candidate.py) and [session](../../tools/live_session.py) | Keep the existing owners. Consolidate only repeated supervision and settings work. | Preserve the [launch and admission checks](realignment-roadmap.md#change-trusted-tools-only-for-a-demonstrated-gap) for every affected mode. |

## 2. Which removals require a replacement?

A path can retire when its consumers and distinct scientific controls have migrated, or when review establishes that it has no remaining consumer or unique scientific purpose. Remove superseded code and redundant tests together. Preserve immutable evidence and negative findings.

| Proposed retirement | Current dependency | Evidence needed before removal |
| --- | --- | --- |
| Prepared shader associations and Python translation | [Live adapter](../../renderer/live/metal_live_adapter.mm) matches digests and layout. The [qualifier](../../validation/qualify.py) materializes the candidate translator for replay. | One native implementation serves both paths with interface, bounds, orientation, failure and lifecycle controls. Preserve cold verification of retained inputs. Update the trusted source closure before removing a listed file. |
| Handwritten Sprite path and executable reflection checks | Sprite is a mandatory case with an explicit culling assumption. The backend checks the executable resources it will bind. | Reproduce the pinned input, output and omission effect. Preserve executable layout validation wherever needed, even for an in-process producer. |
| Bespoke trace and comparison paths | [Trace](../../tools/trace.py) witnesses real dispatch. [Comparison](../../validation/function_compare.py) checks returned-object identity, aliasing and input preservation. | Demonstrate the same scoped positive and defective observations with the smaller path, including the omitted count store. Keep targeted debugging and attribution under the bounded launch owner. |
| P-code tooling and offline CPU experiments | Generating new emulations differs from replaying retained evidence. The current gate imports the function comparator and builds a host for the constant-buffer corpus. | Check research and DSH consumers separately. Removing an unused generator need not invalidate a retained reference. Keep the 414 scenarios usable while mandatory. |
| Full GL workload export | [Interception](../../tools/capture/gl_interpose.mm) supplies original submissions and pre-swap observations. [`compile_gl`](../../validation/qualify.py) independently builds `gl_observation.c` and `gl_serialize.mm` into the trusted observer. | Demonstrate targeted original draw attribution, shader, state, resource and framebuffer readback, continuity, restoration and detection of incomplete capture. Retire only superseded staging or export. |
| Static viewer, v1 conversion and comparison | [`workload_view.py`](../../tools/workload_view.py) is in `TRUSTED_ABI`. Qualification imports preparation, view and attribute functions. [`compare_observations`](../../tools/compare.py) evaluates more than pixels. | Separate optional inspection from canonical admission. Verify retained inputs and consumers before removing a conversion. Keep state, ordering and restoration comparisons. |
| Incremental replay and multiple native hosts | [`eu4_replay_metal_incremental`](../../renderer/adapter_metal.mm) is called by the trusted host and [direct controls](../../tests/direct_workload.mm). The live and trace hosts exercise different process boundaries. | Consolidate shared setup where architecture, observation and trust permit. Preserve x86-64 and arm64 runs, refusal before mutation, actual patch dispatch and omission controls. Binary count alone cannot decide which hosts to combine. |
| Repeated fixtures and mock tests | Small synthetic cases can separate state changes hidden by a final image. Protocol tests detect misattribution, stale evidence and failed cleanup. | Parameterize repeated setup. Retain distinct failures and test that controls reach them. Move or remove mandatory cases only through an approved corpus change. |

## 3. Qualification boundaries

- **Build.** The clean approved validator selects the immutable candidate commit and materializes only the reviewed sources. A CMake replacement must use validator-owned definitions, toolchain, flags, adapters and observers. Exclude candidate configuration, hooks and arbitrary recipes. Verify trusted ABI equality and retain source, build, SDK, executable and environment identities.
- **Confinement.** Keep [the existing worker](../../validation/worker.py) until an approved alternative restricts compilation, translation and execution to admitted inputs, permitted tools and fresh bounded output. Preserve process cleanup and [positive and denial controls](../../tests/test_qualification.py) for real files, compiler includes and disallowed children. Plain process supervision does not supply these restrictions.
- **References.** A clean validator commit can pin source files. Retire sibling hashes only after showing that independent shader, fixture, input and expected-output identities and tampering detection survive. Preserve environment restrictions for evidence that depends on them until compatibility is demonstrated. An inapplicable case cannot silently pass.
- **Acceptance.** Keep trusted case selection, input verification, all applicable observations, exact verdicts and real negative controls. Check the current gate and proposed live cases separately before changing the approved validator. Never expose expected outputs to candidate code.

## 4. How to read the size target

The [original component ranges](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/component-audit-and-consolidation.md#3-projected-lean-repository-budget) sum to **21,900–26,500** maintained lines. Reaching that aspiration would require a net reduction of **24,990–29,590** from 51,490. The architectural target of 29,500 requires 21,990. None of these differences is a demonstrated saving or a new allowance.

| Cost category | Example | Accounting rule |
| --- | --- | --- |
| Confirmed removal | An unreferenced helper after checking callers and controls | Credit the measured deletion once. |
| Consolidation | Shared setup in two hosts | Subtract replacement code and surviving tests. Count file moves on both sides. |
| Conditional retirement | Trace, GL acquisition, prepared associations, qualification worker | Count no saving while an existing consumer still needs the old path. |
| New capability | Live program linkage, active-context GL operations, trusted observation and tests | Estimate additions independently, including build integration and controls. |

The initial 400–600-line translator sketch excludes uncosted linkage, consumer compatibility, architecture and test work. The proposed 5,500–6,500 test lines assume substantial coverage transfer. Neither figure is a delivery estimate.
Use the [growth rules](../../AGENTS.md#8-growth-approval) before implementation and [census](../budget.md#reproducing-the-census) afterward. Report gross additions, removals and net change by responsibility, including deviations. No projected retirement offsets an approval threshold.

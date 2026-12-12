# Which responsibilities still earn their cost?

## 1. Decide which responsibilities still matter

**With today's knowledge, would we implement this capability again to migrate EU4 to native Metal?** Name the present scientific question, operational safeguard or regression it serves. An internal caller, a test of the tool itself or inclusion in a historical milestone establishes a dependency. None establishes a continuing need.

| Finding | Disposition |
| --- | --- |
| The underlying question is settled and no current claim or safeguard depends on rerunning the experiment. | Preserve evidence, conclusions, provenance and limitations. Retire the obsolete implementation, dedicated adapters, entry points, fixtures, tests and instructions together. No replacement is needed. |
| A narrower question remains. | Keep the smallest adequate operation. Transfer unique observations and negative controls still needed for that question, then remove the rest of the chain. |
| A current correctness claim or operating constraint still depends on the capability. | Keep it or demonstrate an equivalent simpler method before removal. A real failure that only this control detects is a reason to preserve coverage. |

Apply this test to the **whole chain**, including the final consumer. If the sole consumer is an obsolete mandatory case, propose retiring the case and its supporting code together. Change the approved gate before removing required inputs. A pending decision constrains that removal only. Continue independent consolidation and migration.

## 2. Applying the test to the baseline

These examples explain the tradeoffs at `e251536e`. They are neither assignments nor estimates of additive savings.

| Responsibility under review | Case for retirement | What could still justify code? |
| --- | --- | --- |
| Offline CPU reconstruction and P-code emulation | A resolved ABI finding for retained engine behavior may need only its evidence. Consider the generator, DSH operation, dedicated host, adapters, comparator, 414-scenario case and associated tests together. | A recurring question concerning a replaced behavior or unique defect. Generating new emulations and reproducing an existing comparison serve different purposes. The current [qualifier](../../validation/qualify.py) still requires the constant-buffer case. |
| Specialized LLDB workflows | Remove repeated function-specific orchestration when established tools or shared observations suffice. | Actual replacement dispatch, object identity, input preservation and aliases can be consequential even before the first draw. Keep the means of establishing them where required. |
| Full GL export, offline inspection, old formats | Retire staging, browsing, conversion and dedicated tests for evidence that no longer needs executable replay. Immutable evidence can outlive a workflow. | Targeted original draw, shader, resource and pre-swap observations remain useful. [GL observation](../../tools/capture/gl_observation.c) and serialization also serve the current validator. [Workload preparation](../../tools/workload_view.py) supports admission. Separate those lasting needs from optional export. |
| Prepared shader associations and hand-written shader paths | Retire manual preparation, loaders and specialized execution paths as their purpose disappears. Avoid parallel live and replay translators. | Necessary engine-facing linkage, executable bindings and omission checks survive a translator change. A scoped historical culling assumption supplies no general rule. |
| Replay modes, fixtures and hosts | Remove duplicate setup and whole execution paths maintained solely for obsolete cases. Host count and image size are poor criteria. | A distinct architecture, causal omission, resource continuity or refusal before mutation can detect a failure that a larger final image hides. |
| Live supervision and legacy helpers | Consolidate overlapping settings handling and remove the runtime import of `23e8b99c` without waiting for a general runner rewrite. | Direct and debugger launches need the same lease, manual-game exclusion, display and focus isolation, deadlines, owned cleanup and restoration of both settings locations. Establish those effects with the historical checkout absent. |

At a smaller scale, [shader helpers](../../tools/shader_translate.py) `_DERIVATIVE`, `_read_call`, `_split_arguments` and the [adapter header](../../renderer/adapter_io.h)'s `write_result` have no apparent callers in the reviewed tree. The [workload loader](../../renderer/workload.mm) has a replay caller and is exported by the Metal live and GL capture libraries. Removing an unused helper can cut source. Separating file I/O can reduce a binary's dependencies without saving any maintained lines.

## 3. Qualification boundaries

**The agent can develop a scientific instrument without making it an independent authority.** Use diagnostic results to choose experiments and correct code. Preserve their provenance and scope. Independent acceptance uses the approved clean validator, an immutable candidate, reproducible inputs and separately selected observations, references and verdict rules.

- **Build and execution.** The validator controls the reviewed source closure, ABI, recipes, toolchain and observers. CMake is suitable only under that control. Candidate compilation, translation and execution must have no access to protected expected outputs. Keep [practical confinement](../../validation/worker.py) until an approved alternative passes [the applicable denial controls](../../tests/test_qualification.py), including an existing protected file and compiler include.
- **Scientific scope.** Retain exact comparison, reference identity, environment applicability, meaningful negative controls and reproducible receipts. Remove redundant hashes, environment restrictions or historical cases when the underlying claim no longer depends on them and the operator approves any change to the verdict. Missing mandatory evidence prevents an aggregate pass.
- **Proportionality.** The gate establishes independent execution within its documented limits. It makes no claim of agent-wide secrecy or protection against arbitrary code sharing an observer's address space. Additional adversarial controls require a demonstrated problem. No historical case defines the set of permitted investigations.

## 4. How to read the size target

The [original component ranges](https://github.com/HagbardCel/eu4-mac-perf/blob/d1c30b4f5e47bce4dcd4d15505bda51f794408e8/docs/assessment/component-audit-and-consolidation.md#3-projected-lean-repository-budget) sum to **21,900–26,500** maintained lines. Reaching that aspiration would require a net reduction of **24,990–29,590** from 51,490. The architectural target of 29,500 requires 21,990. None of these differences is a demonstrated saving or a new allowance.

| Cost category | Example | Accounting rule |
| --- | --- | --- |
| Confirmed removal | An unreferenced helper after checking callers and controls | Credit the measured deletion once. |
| Consolidation | Shared setup in two hosts | Subtract replacement code and surviving tests. Count file moves on both sides. |
| Conditional retirement | Trace, GL acquisition, prepared associations, qualification worker | Credit measured savings when the obsolete chain retires or the narrower substitute is in place. |
| New capability | Live program linkage, active-context GL operations, trusted observation and tests | Estimate additions independently, including build integration and controls. |

The initial 400–600-line translator sketch excludes uncosted linkage, consumer compatibility, architecture and test work. The proposed 5,500–6,500 test lines assume substantial coverage transfer. Neither figure is a delivery estimate.
Use the [growth rules](../../AGENTS.md#8-growth-approval) before implementation and [census](../budget.md#reproducing-the-census) afterward. Report gross additions, removals and net change by responsibility, including deviations. No projected retirement offsets an approval threshold.

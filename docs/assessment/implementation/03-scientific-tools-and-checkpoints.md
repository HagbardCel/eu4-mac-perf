# 3. Execute and checkpoint candidate scientific tools

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1 and D5 · Integration changes

**Outcome.** The agent can add a scientific scope, acquire new observations, compare them and reuse the change after a checkpoint without a privileged inventory edit. Apply the [three execution roles](../realignment-roadmap.md#authority-within-the-envelope) through the existing CLI bindings. Keep one implementation per operation. No new dispatcher, RPC, privileged shell or parallel tool family.

## Make the executing revision explicit

In [`mountTools` and `invoke`](../../../dsh/plugin/tools.js) use the roots from [`apply`](../../../dsh/plugin/index.js). Keep fixed modules, argument arrays, path checks, bounded environment, session signal, foreground guard and output validation. Change the [baseline bindings](../architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) as follows.

| Invocation | Required behavior |
| --- | --- |
| `eu4_function_compare`, `eu4_replay`, `eu4_translate` | Keep candidate execution under normal workspace write confinement. Classify candidate comparisons as diagnostic. |
| `eu4_compare`, `eu4_live_compare`, `eu4_inspect`, `eu4_research` and retained `eu4_emulate` | Run candidate diagnostics under that same confinement. Identify the executing checkout, commit and relevant dirty changes. Label results diagnostic even for `exact`. Remove trusted-verdict wording from descriptions and the [operating guide](../../../dsh/README.md#scientific-tools). Reuse existing metadata. |
| `eu4_capture` and `eu4_trace` | Keep the approved integration interpreter and operational owner. `privileged: true` bypasses normal confinement. Never redirect privileged imports to candidate Python or let requests select executables, modules or debugger scripts. |
| `eu4_qualify` | Keep the distinct clean approved validator, `qualificationTarget()`, fixed build and fresh output. Only an optional case comes from the caller. Candidate edits cannot redefine acceptance. |

## Exercise the acquisition boundary

The candidate selects the question and prepares data under confinement. The [DSH bindings](../../../dsh/plugin/tools.js) construct fixed CLI arguments and supply the operator envelope separately. At adoption reuse the current inputs, change how G selects a site and expose M selection to tracing.

| Candidate input | How the approved owner conveys it |
| --- | --- |
| [Function trace](../../../tools/trace.py) | Forward `function`, `rva`, `invocation`, `count`, `registers` and `memory` through `eu4_trace` to `observe`. Validate the address against the pinned image and enforce selector, size and count bounds. Mode `gl` observes the original and forbids a replacement. |
| G trace | For `gl-live`, bind `live.candidateGl`. Use the required `replacement` symbol as the expected export and site key in the fixed `EU4_GL_LIVE_SITE` slot. The [candidate installer](../../../renderer/live/eu4_gl_live.cpp) matches it to a compiled site and checks the original entry. Refuse an unknown site. Never call an address supplied by the request. |
| M trace | For `metal-live`, bind `live.capture.candidate` and require the expected `replacement` export. Expose [capture’s `selection`](../../../tools/capture.py) as one M-only trace argument. Pass it through the CLI into the submitted request. Reuse `metal_selection_kind` to admit only `initialization_only`, `checkpoint` or `checkpoint` with `continue`, all strictly true. The owner uses `_metal_config` to write the file named by `EU4_METAL_LIVE_CONFIG`. These controls govern run length. The [candidate](../../../renderer/live/eu4_metal_live.mm) owns site semantics. New sites use the requested invocation under continuation without a protected function lookup. |
| Rendering and prepared inputs | Pass the prepared directory to `eu4_capture`. Read `request.json` and its `selection`. Treat executable and library fields as assertions against bindings. While needed, resolve trace `prepared_association` or capture `prepared_programs` under admitted paths, snapshot the inputs and verify the association digest and closure. Check applicability by selection, independent of setter identity. |

**Admission and execution.** Replace `GL_SCOPES` and `METAL_SCOPES` lookups from request construction through verification. Allow only the bound mode, pinned original and matching artifact role. Reject mode conflicts, paths outside authorized roots and unbounded values. The candidate defines site mappings and observations within its admitted artifact. No protected table lists permitted scientific sites or replacement names. Add only inputs essential to an observed gap. No free-form environment, commands, privileged imports or experiment language.

Use [`snapshot` and `finalize`](../../../tools/candidate.py) for candidate artifacts. Derive the effective request from submitted data and admitted identities. Execute only the admitted snapshot for that role. The owner supplies config and output paths, enforces remaining time and controls lease, display, focus, processes, termination and restoration. Retain the request, mode, executable identity, process receipts and observations under the approved evidence root. For candidate runs retain both submitted and effective requests, their digests and the snapshot digest. For G and M traces verify the module UUID, [actual dispatch](../../../tools/trace/function_trace.py) from the original entry via `resolve_dispatch`, invocation and applicable return. Verify exclusive M execution. A named export or loaded library alone proves no substitution.

**Rendering when needed.** Capture currently covers O/M. Extend it for G by pairing the admitted G snapshot with the [submission or pre-swap observer](../../../tools/capture/gl_interpose.mm) on the active context. Require dispatch and corresponding O/G/M submissions, intermediate resources and output for those claims. A function trace cannot establish rendering. Unrelated work can proceed.

## Return the actual observation

Separate operational facts from scientific interpretation throughout [`run_metal_live`](../../../tools/original_process.py), capture `_acquire` and `_verify_metal`, trace `observe` and `admit_acquisition`, both CLIs and DSH. Replace the aggregate `evaluate_metal_acceptance` verdict in launch `ok` with operational checks only. Check process outcome, identity, integrity and cleanup. Report the observed boundary and scientific status separately, even if they differ from expectations. Remove `ADMITTED_METAL_BOUNDARIES` as an operational gate. Move any still-useful milestone checks in the evaluator and `_metal_report_problems` to candidate diagnostics.

| Observation | Result visible to the agent |
| --- | --- |
| Valid exact or divergent observations | Settled acquisition with receipt. Report scoped diagnostic agreement or divergence separately. |
| New guard or unsupported operation | Return the actual boundary and receipt after verified settlement. Mark unobserved behavior unsupported or incomplete. |
| Dispatch unproven or scientific data absent or malformed | Preserve available records. Identify the missing proof and withhold the substitution or equivalence claim. |
| Game crash with verified termination and restoration | Failed experiment with confirmed cleanup. |
| Malformed request or invalid identity | Refuse before launch or invalidate the acquisition if detected later. |
| Uncertain termination or restoration | Operational failure. Preserve recovery information even if outputs match. |
| Failed independent qualification | Report failure under the named validator and corpus, independently of diagnostics. |

Apply the same checks to the same current acquisition on first return and later inspection. Use `candidate.verify` and the relevant `_derive_effective` to check retained candidate requests and digests. Report any additional check of currently installed files separately. In [`compare_retained`](../../../validation/function_compare.py) check correspondence, apply `compare_depth_state` only within its scope and report unsupported effects explicitly.

Keep `invoke` returning one bounded JSON object on CLI exits 0 and 1. Use 0 when the requested operation succeeds. Use 1 for a structured negative result, including divergence, missing dispatch, unsupported observations, a game crash or failed cleanup. Do not raise `TraceError` solely for a scientific mismatch. Include the acquisition reference whenever retained. Reserve exit 2 for refusal or errors without a usable result. Interruption of the CLI itself or malformed CLI output remains a tool failure. Never infer correctness from exit status.

Use [one current contract](../component-audit-and-consolidation.md#scientific-continuity). Update continuing consumers together. Retire obsolete request derivations and digest exceptions (`historical_report`, `HISTORICAL_CHECKPOINT_WITNESSES`) unless a continuing requirement justifies them. No parallel results, version dispatch or old-format acceptance tests.

## Keep the result

Extend [`ADMITTED_TREES` and `admitted`](../../../dsh/plugin/session.js) for ordinary candidate `tools/`, `validation/`, `dsh/`, tests, associated documentation and relevant build and dependency files alongside existing paths. Remove the redundant shader exception. Editing and checkpointing an integration improvement never activates it. Keep the running integration pinned. Permanent activation requires separate adoption. [Bounded testing](02-authority-and-source-budget.md#reconcile-a-checkpoint) needs explicit authorization to change the protected integration or validator binding. Exclude logs, credentials, artifacts and private data. Preserve conflict, symlink, gitlink, branch, expected HEAD, worktree and clean-result checks. Handle [checkpoint failures](05-native-continuation.md#failure-cases) independently of [source accounting](02-authority-and-source-budget.md#reconcile-a-checkpoint).

## Acceptance

- Extend [integration](../../../dsh/plugin/tests/integration.test.js), [trace](../../../tests/test_trace.py) and [live controls](../../../tests/test_live.py) only for affected behavior. Distinguish candidate, integration and validator by actual module, directory and result. Check candidate integration edits persist without activation. Reject wrong-role or changed artifacts, conflicting mode and selector data, escaped paths and dirty qualification targets. Follow a new guard and a divergent comparison through the CLI to DSH. Check receipt access, consistent findings on reread, missing dispatch, a crash with verified cleanup and uncertain restoration.
- In the configured session use an existing read-only file operation or confined foreground shell to inspect the [constant-buffer reference](../../evidence.md#constant-buffer) at `workloads/constant-buffer/reference/reference.json` under the evidence root. Confirm its digest without copying the payload into history. If blocked, fix only read access. Keep `evidence:` relative to `research/` and preserve write protections. `eu4_live_compare` consumes retained function observations, never a rendering capture or a workspace copy presented as an original.
- Use the [interactive session](05-native-continuation.md) to demonstrate a genuine replacement scope outside both historical inventories. Show fresh acquisition, actual dispatch, diagnostic interpretation, checkpoint and reuse under the same goal with unchanged integration and validator. Verify both G and M routes against O to claim coverage of both. Report partial coverage by route. A new register on an old site proves selector handling only. Until the new scope is exercised, report broader acquisition autonomy as unproven. Let actual investigation supply the case.

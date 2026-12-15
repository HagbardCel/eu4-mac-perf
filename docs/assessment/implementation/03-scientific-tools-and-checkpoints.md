# 3. Execute and checkpoint candidate scientific tools

[Roadmap](../realignment-roadmap.md#implementation-plans) · D1, D3 and D5 · Integration changes

**Outcome.** The agent can add a scientific scope, acquire new observations, compare them and reuse the change after a checkpoint without a privileged inventory edit. Apply the [three execution roles](../realignment-roadmap.md#authority-within-the-envelope) through the existing CLI bindings. Keep one implementation per operation. No new dispatcher, RPC, privileged shell or parallel tool family.

## Make the executing revision explicit

In [`mountTools` and `invoke`](../../../dsh/plugin/tools.js) use the roots from [`apply`](../../../dsh/plugin/index.js). Keep fixed modules, argument arrays, path checks, bounded environment, session signal, foreground guard and output validation. Change the [baseline bindings](../architecture-and-scope-gaps.md#3-current-limits-on-scientific-tooling) as follows.

| Invocation | Required behavior |
| --- | --- |
| `eu4_function_compare`, `eu4_replay`, `eu4_translate` | Keep candidate execution under normal workspace write confinement. Classify candidate comparisons as diagnostic. |
| `eu4_compare`, `eu4_live_compare`, `eu4_inspect`, `eu4_research` and retained `eu4_emulate` | Run under the same confinement. Label results diagnostic even for `exact`. Remove trusted-verdict wording from descriptions and the [operating guide](../../../dsh/README.md#scientific-tools). |
| `eu4_capture` and `eu4_trace` | Keep the approved integration interpreter and operational owner. `privileged: true` bypasses normal confinement. Never redirect privileged imports to candidate Python or let requests select executables, modules or debugger scripts. |
| `eu4_qualify` | Keep the distinct clean approved validator, `qualificationTarget()`, fixed build and fresh output. Only an optional case comes from the caller. Candidate edits cannot redefine acceptance. |

Reuse [`candidate.source(workspace)`](../../../tools/candidate.py) for candidate diagnostics. Record the executing workspace, HEAD and dirty status where available. The dirty flag cannot identify uncommitted contents. Keep the build association unverified absent separate proof and identify the binary actually executed by its artifact digest.

## Exercise the acquisition boundary

The candidate selects the question, observation and scientific stop under confinement. The [DSH bindings](../../../dsh/plugin/tools.js) construct fixed CLI arguments and supply the [launch envelope](../../../dsh/run.py) separately. Reuse trace selectors and capture’s prepared `request.json`. Treat submitted paths and hashes as assertions against bindings. The owner chooses executable files and enforces time and output bounds even when a scientific stop never fires.

| Candidate input | How the approved owner conveys it |
| --- | --- |
| [Function trace](../../../tools/trace.py) | Forward `function`, `rva`, `invocation`, `count`, `registers` and `memory` through `eu4_trace` to `observe`. Validate the address against the pinned image and enforce selector, size and count bounds. Mode `gl` observes the original and forbids a replacement. |
| G trace and capture | Bind `gl-live` to `live.candidateGl`. Let the [candidate installer](../../../renderer/live/eu4_gl_live.cpp) activate a compiled substitution or coherent group and validate original entries. The trace’s required `replacement` export names the observed member. If installation needs a selector, forward a bounded value through the fixed `EU4_GL_LIVE_SITE` slot. The candidate defines its meaning and refuses unknown selections. Never invoke a supplied address. |
| M trace and capture | Bind candidate `metal-live` to `live.capture.candidate`. Require the expected `replacement` export for tracing. Use bounded execution with existing LLDB selectors or [native instrumentation](../../../renderer/live/eu4_metal_live.mm). Pass only necessary observation data through existing requests. Keep `EU4_METAL_LIVE_CONFIG` and report destinations owner-controlled. |
| Prepared M inputs while needed | Admit trace `prepared_association` or capture `prepared_programs` independently of setter identity and clear selection. Verify applicability, authorized roots, snapshot, digest and referenced files. Keep those checks through retained verification until [dynamic translation](07-autonomous-migration.md#dynamic-shader-compilation) removes the dependency. |

**Remove milestone coupling during adoption.** Replace `GL_SCOPES` and `METAL_SCOPES` lookups and the three fixed initialization/clear selections together. Cover [capture CLI and validation](../../../tools/capture.py), trace `_metal_config`, [`metal_selection_kind` and `_metal_live_config`](../../../tools/original_process.py), native parsing, execution and rereading. Keep useful clear observations as diagnostics. Reuse existing selectors without recompilation where sufficient. No privileged inventory of sites or milestones, speculative selector language, free-form environment, commands or imports.

**Admission and execution.** Allow only the bound mode, pinned original and matching artifact role. Reject mode conflicts, paths outside authorized roots and unbounded values.

Use [`snapshot` and `finalize`](../../../tools/candidate.py) for candidate artifacts. Derive the effective request from submitted data and admitted identities. Execute only the admitted snapshot for that role. The owner supplies config and output paths, enforces remaining time and controls lease, display, focus, processes, termination and restoration. Retain the request, mode, executable identity, process receipts and observations under the approved evidence root. For candidate runs retain both submitted and effective requests, their digests and the snapshot digest. For G and M traces verify the module UUID, [actual dispatch](../../../tools/trace/function_trace.py) from the original entry via `resolve_dispatch`, invocation and applicable return. Verify exclusive M execution. A named export or loaded library alone proves no substitution.

### Route reconstructed GL capture during adoption

Extend `eu4_capture` and `_acquire` to handle authorized `gl-live` explicitly. Keep O observer-only and exclusive M free of GL capture. Forward the bound G artifact separately from M. Refuse absent or conflicting bindings before launch.

For G, use `library` for the submitted candidate and replace its path with the admitted snapshot in the effective request. Derive a separate observer identity from `live.capture.files.library`. Use that identity in the [GL observer](../../../tools/capture/gl_interpose.mm), launch checks and observation verification. Bind both identities to the effective request and receipt.

Launch authentic EU4 with both libraries under the existing protections. Verify both loaded in the same process and retain the evidence for rereading. Classify G as candidate evidence even when the executable matches O. Exclude it from original-only staging.

Prove dispatch and compatible ownership for each claimed effect in a group. Loading both images, tracing one member or forwarding unchanged original GL cannot establish reconstructed rendering. Apply [active-context correspondence](07-autonomous-migration.md#decide-what-the-observations-establish) as each rendering capability is encountered.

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

Keep these meanings consistent across capture and trace. Share fields only where this simplifies interpretation. Each operation may keep its own payload. Update continuing consumers together under [one current contract per operation](../component-audit-and-consolidation.md#scientific-continuity). Retire obsolete derivations and digest exceptions (`historical_report`, `HISTORICAL_CHECKPOINT_WITNESSES`) absent a continuing requirement. No result framework or old-format acceptance tests.

## Keep the result

Extend [`ADMITTED_TREES` and `admitted`](../../../dsh/plugin/session.js) for ordinary candidate `tools/`, `validation/`, `dsh/`, tests, associated documentation and relevant build and dependency files. Remove the redundant shader exception. Permit policy proposals in ordinary documentation. Keep them out of [auto-loaded instruction files](../architecture-and-scope-gaps.md#native-goal-entry-and-continuation), including nested ones, until adoption. A checkpoint activates no policy, protected integration or validator. Keep running bindings pinned. [Bounded tests of changed bindings](02-authority-and-source-budget.md#reconcile-a-checkpoint) require explicit authorization.

Direct disposable diagnostic outputs to ignored `.build/diagnostics/` or `.build/experiments/` in tool descriptions and the guide. Keep durable acquisitions under the evidence root. [Ignore](../../../.gitignore) generated `node_modules/` at any depth. Check staged paths too. Exclude generated dependencies, binaries, disposable results, logs, credentials and private data without excluding maintained enabling source. Preserve conflict, symlink, gitlink, branch, expected HEAD, worktree and clean-result checks. Handle [checkpoint failures](05-native-continuation.md#failure-cases) independently of [source accounting](02-authority-and-source-budget.md#reconcile-a-checkpoint).

## Acceptance

- At adoption use focused [capture](../../../tests/test_capture.py), [trace](../../../tests/test_trace.py) and [live controls](../../../tests/test_live.py) to check O/G/M routing and effective launch configuration. Reject missing, swapped or altered identities, conflicting selectors, escaped paths and attempts to stage G as O. Exercise bounded M independently of the clear, including applicable prepared inputs.
- Extend [integration checks](../../../dsh/plugin/tests/integration.test.js) for affected behavior. Verify actual module, directory and result for each role. Refuse dirty qualification targets. Confirm candidate integration edits persist without activation, proposals leave active instructions unchanged, disposable outputs neither block nor enter checkpoints and staged generated files are rejected.
- Follow a new guard and a divergent comparison through CLI and DSH. Check receipt access, consistent findings on reread, missing dispatch, a crash with verified cleanup and uncertain restoration.
- Use an existing read-only operation or confined shell to confirm the digest of the [constant-buffer reference](../../evidence.md#constant-buffer) at `workloads/constant-buffer/reference/reference.json` under the evidence root without dumping it into history. Keep `evidence:` relative to `research/`. Add only the narrow read access a demonstrated diagnostic need requires. Preserve write protection. `eu4_live_compare` consumes retained function observations, never a rendering capture or a workspace copy presented as an original.
- During useful [live-enabled work](05-native-continuation.md), demonstrate a replacement scope outside both historical inventories. Show fresh acquisition, actual dispatch, diagnostic interpretation, checkpoint and reuse under the same goal with unchanged integration and validator. Verify both G and M routes against O to claim both. Report partial coverage by route. A new register on an old site proves selector handling only. Until the new scope is exercised, report broader acquisition autonomy as unproven.

# Phase 1 — Capture and replay the first real discrepancy

[Roadmap](live-shadow-replay-loop.md) · [Outer Loop](live-shadow-outer-loop.md)
· [Inner Loop](autonomous-inner-loop.md) · [Approval required](../../AGENTS.md#4-budget-and-approval)

**Deliverable.** Reproduce the first genuine live discrepancy on the unchanged
failing candidate without starting EU4. Hand the verified scenario to the
agent with the renderer defect still present. Use this same executor for
every later correction and regression check.

## Implementation (approved 2027-01-01)

The operator approved these departures from the sections below. Where they
differ, this list holds; the format and effects are described in the
[live-seams dossier](../knowledge/renderer/live-seams.md#scenario-record-and-replay).

- Replay maps recorded memory at its original addresses and runs the candidate
  adapters unchanged. Pointers are not translated.
- A small separate host replaces the planned entry point in the live host.
- Recording stops at the first issue. A later missing function is found by the
  next live run, and the rest of a corrected frame is verified only live.
- Comparisons stay in the shadow adapters. There is no operation-index
  attribution or second observation manifest.
- Constants of the engine image are not recorded. Replay loads the pinned
  executable's `__TEXT`.
- A missing or optional draw is checked by comparing the bound render target
  before and after the call.

## 1. Complete recording at the live boundary

Start from the settled Phase 0 acquisition. Reopen it through
[`capture.verify`](../../tools/capture.py) and the existing candidate and
launch checks. Establish the exact game, candidate, observer, situation,
first trigger and limits. Preserve the original evidence.

Extend the Phase 0 invocation path to retain the dependencies it consumes.
Keep a bounded recording from initialization. On detection freeze the first
trigger, continue recording O to the completed frame and seal the scenario
after settlement. Discard unneeded working data on clean completion under
the existing evidence rules. Keep the requested observations and coverage.

If the original acquisition lacks an input, add its observation at the
owning boundary and reacquire on the same approved route with the same
candidate. Bind the new scenario entirely to that acquisition. Compare the
trigger with the prior report. A newly observed earlier issue is a separate
finding. Never splice calls or expected pixels from independent runs.

### What the scenario retains

Use the existing acquisition directory, verified manifests, digests and
binary payload writers. Add a versioned description of the engine calls
the native workload cannot express. Keep one copy of each payload per
digest while retaining distinct resource identities. Avoid a new database
or a second graphics command format.

| Record | Required information | Consumer |
| --- | --- | --- |
| Acquisition | Verified launch and settlement, game and library identities, source and build, configuration, selected situation and recording limits | Trusted admission |
| Ordered call | Sequence, parent, thread, entry and caller RVAs, invocation, ABI arguments, referenced regions and external writes | Native boundary dispatcher |
| Object lifetime | Creation, logical identity and generation, references, aliases, updates and retirement | Same live and offline object mapping |
| Payload | Actual input byte ranges, extent, type and digest for external uploads, shader sources and other consumed data | Candidate input reader |
| Original effects | Observed exit state, relevant GPU contents, frame pixels and their logical boundaries | Trusted comparator only |
| Failure | First missing implementation or divergent effect, its input history, failing candidate observations and affected scope | Reproduction check and diagnostics |

Reuse [trace region interpretation](../../tools/trace/function_trace.py),
[capture serialization](../../tools/capture/gl_serialize.mm) and
[workload attribution](../../tools/workload_view.py) where they already
describe these values. Carry original source identities independently of
derived shader artifacts. Check extents, digests, membership and ordering
before exposing a bounded input view to the candidate.

## 2. Reconstruct state by execution

Begin each replay with a fresh execution context. Establish the same
admitted initial conditions as the live shadow. Run every necessary
predecessor in recorded order. For each call:

1. Resolve references to live candidate allocations. Distinguish aliases
   from newly created objects at recycled addresses. Never dereference
   recorded process pointers in the replay host.
2. Apply only external input bytes. For mixed structures, derive changes
   outside the boundary from the prior O exit and the next O entry, limited
   to documented engine-owned fields. Preserve candidate-produced fields,
   including values that disagree with O.
3. Invoke the same compiled implementation and state access used live.
   Bind returned objects to the recorded logical lifetime. Honor nested
   ownership so parent and dispatcher cannot both execute a child effect.
4. Observe the actual candidate state at the scheduled point, before later
   writes. Preserve it for subsequent calls. Only an observed external
   producer can supply new data.

For example, replay the writes producing a resolve source, execute the
candidate's destination selection and copy, then observe the destination.
Loading the captured post-copy bytes would invalidate that evidence. Treat
unknown ownership, an unrecorded callback, ambiguous ordering or a missing
producer as incomplete. A missing candidate implementation with complete
inputs is itself a reproducible result.

## 3. Add a boundary entry point to existing replay

Extend [the live host](../../validation/live_host.mm), already linked with
the reconstructed functions, with a bounded non-fixture invocation path.
Share its host-callable implementation with the live build. Keep trusted
input admission and verdicts outside candidate code. Start the new path
without live patch installation, an SDL window or a simulated EU4 process.

Extend [the offline runner](../../tools/replay.py) to select this entry
point from verified scenario input. Reuse its fresh output directory,
process bounds and host identity handling. Keep existing workload callers
and the native workload contract intact.

```mermaid
flowchart TD
  calls["Admitted engine inputs"] --> dispatch["Compiled candidate functions"]
  dispatch --> backend["Existing native backend"]
  workload["Canonical workload replay"] --> backend
  backend --> outputs["Observed candidate effects"]
  outputs --> compare["Trusted comparison"]
  original["Immutable O expectations"] --> compare
```

Use [the existing observation schedule](../architecture.md#ordered-observation-selection)
and [manifest writer](../../renderer/adapter_io.h) for ordered GPU observations.
Map actual operation indices back to their owning calls. Keep the original
invocation and effect occurrence distinct. A boundary may emit zero or
several operations. Preserve the existing CPU comparison path for calls
without GPU work. A successful workload replay alone cannot verify the
candidate's selection of operations or resources.

## 4. Admit the scenario for correction

Run the offline host with the failing source closure and corresponding build
configuration. Record separate identities for the live library and offline
host. Use the same backend and architecture for failure reproduction.
Compare through [function contracts](../../validation/function_compare.py)
and [image comparison](../../tools/compare.py). The reproduction check
requires the same ordered inputs, earliest failing boundary and effect.
Compare deterministic values or observed payload digests, beyond the count
of differing pixels.

| Live issue | Required offline evidence |
| --- | --- |
| Missing implementation | Same missing entry, occurrence and predecessor state |
| CPU discrepancy | Same object lifetime and field or register, with the corresponding differing values |
| GPU discrepancy | Same destination or presentation, interpretation and candidate discrepancy against O |

A different failure, unexpected pass, stale build or missing evidence blocks
handoff. Preserve the diagnostics and escalate to the responsible owner.
A successful reproduction means the candidate still fails. Record that
result separately from a correction pass.

After the agent edits the candidate, compare against O through the entire
retained scope. The original bad output is only a reproduction witness.
If another missing function is reached, expose the next issue in the same
scenario. Keep the full set of applicable effects open until verified.
Only return to acquisition when the retained inputs genuinely run out.

**Exit evidence.** Keep the acquisition reference, immutable scenario,
failing build, replay report and matched failure identity. Confirm repeatable
reproduction with fresh output on that same recording. Apply existing
capture, replay and comparison checks to changed owners, including refusal
of corrupt inputs and preservation of candidate state. Leave correction
and subsequent live revalidation to Phase 2.

## Cost and retirement

At `f8a2dc54` the live host spans 4,216 lines, the replay runner 232,
workload inspection 665 and the shared observation writer 114. Reuse the
host's linked functions and the runner's process handling. Budget roughly
400–800 net lines for recording and input admission, 350–700 for native
dispatch and lifetime handling, and 200–400 for reproduction and reporting.
Actual cost depends on the dependencies of the first real failure.

| Prospective net LOC | Scientific harness | Enabling | Permanent controls | Harness total |
| --- | ---: | ---: | ---: | ---: |
| Phase 1 | 350–700 | 600–1,200 | 150–350 | 1,100–2,250 |

Assume zero migration LOC. Consolidate common host setup where it moves.
Do not count removal of canonical workload replay or existing controls as
savings. Retain the full prefix until measured costs justify optimization.
Refresh estimates under the [shared budget rules](live-shadow-replay-loop.md#implementation-and-source-accounting).

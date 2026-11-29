# Scientific tool interfaces

Permanent tool families and failure semantics are defined in the
[architecture](architecture.md#5-permanent-scientific-tool-inventory).
Use the [native DSH launcher](../dsh/README.md) for autonomous work. Its tool
catalog comes from Python's argument definitions. The same operations are
available as Python functions and commands.

```sh
python3.14 -m automation.agent_tools describe
python3.14 -m automation.agent_tools eu4_re_query --help
python3.14 -m automation.agent_tools invoke eu4_session '{"op":"discover","limit":5}'
```

`automation.agent_tools.invoke(tool, arguments)` takes the same structured
arguments as DSH, with the same defaults and validation. For command-line
use, `--help` on each operation lists the flags. Use `--envelope-out` for a
separate tool report and `--replay-out` for replay artifacts.

## Knowledge and evidence

Use `eu4_re_query` for known functions, callers and ABI. Follow up with
`eu4_research` for instructions, decompilation and paginated xrefs from a
sealed snapshot. Set `EU4_RE_EXPORT` or `EU4_RE_INDEX` to use a particular
retained dataset. Discovery uses `EU4_EVIDENCE_ROOT` or explicit
`--evidence-root`. [RE inputs and corpus](../reverse_engineering/README.md)

```sh
python3.14 -m automation.agent_tools eu4_re_query function _GfxSetConstantBuffer
python3.14 -m automation.agent_tools eu4_research status
python3.14 -m automation.agent_tools eu4_session discover --query <case>
python3.14 -m automation.agent_tools eu4_case_inspect --case <case> --event <stream-index>
python3.14 -m automation.agent_tools eu4_diff_inspect --run <session> --temporal
```

Case inspection reports provenance, input resources, state, observation
gaps and divergence. Select `--frame` for a multi-frame case and `--pixel
X,Y` for a particular attachment sample. Temporal inspection compares retained
consecutive and cross-process frames. Explicit missing selections stay
missing, with the relevant payload gaps in the report. `--build-case` writes
a diagnostic package where retained evidence permits it.

## Replay

```sh
python3.14 -m automation.agent_tools eu4_replay verify --case <case>
python3.14 -m automation.agent_tools eu4_replay case --case <case> --replay-out <out>
python3.14 -m automation.agent_tools eu4_replay independent --frame <sealed-frame> --replay-out <out>
python3.14 -m automation.agent_tools eu4_replay diagnose --frame <sealed-frame> --metal <result-dir> --replay-out <out>
```

`frame` executes a captured frame. `independent` executes and compares a frame.
`diagnose` compares saved output. `sequence` runs ordered retained frames
through a persistent Metal session. `case` can replay a verified single-frame
or sequence package or compare a diagnostic legacy image pair. Complete
details remain in report artifacts. The optional `--full` output is suitable
for direct CLI use.

Read the execution status alongside the scoped verdict and evidence state.
A complete comparison can report disagreement.
Missing, invalid and unsupported observations remain explicit. Use
`automation.gfx_prefix_check` for independent sealed prefix checks and
`automation.correction_accept` for before/after acceptance with regression
evidence.

## `eu4_qualify`

Set `EU4_QUALIFICATION_POLICY` and `EU4_QUALIFICATION_POLICY_SHA256` in the
trusted checkout's environment. The deployment uses schema
`eu4-operator-qualification/v1` and names the approved `trusted_revision`,
protected `run_root`, `evidence_roots`, location overrides in `evidence`
and a workstream `qualified_ref` beneath `refs/eu4/qualified/`. An evidence
root can be marked optional for an archive that may be disconnected.
The [nine protected case requirements](../automation/qualification-policy-v1.json)
bind case rules and stable reference identities. The native tool derives the
workspace from its session. Direct callers supply it explicitly.

```sh
python3.14 -m automation.agent_tools eu4_qualify --workspace <candidate> --commit <full-sha>
```

Use `--case offscreen-273` for a focused diagnostic or omit `--case` to run
every required case. The worktree must be a clean, immutable checkpoint.
Focused, failed, incomplete and cancelled runs leave the qualified ref in
place. Passing mandatory runs recheck the candidate and policy before a
compare-and-update of the ref.

Compact responses retain the verdict, tested revision, mode and protected receipt.
The receipt holds complete case results and evidence. Reuse of a prior
execution checks source closure, recipe, environment and reference identity.
Compatible protected Metal cases within one qualification invocation reuse the
same independently built replay executable. Each case still executes its own
workload and produces its own observations, comparison and receipt.
Verify historical signed v1 receipts at `62987738` with the recorded public
key and artifacts. [Evidence retention](evidence-retention.md)

The offscreen draw establishes a color-only RGBA8 attachment scope on the
pinned Apple GL stack. Its later readback lacks sealed texture lifetime
evidence. The window draw lacks drawable equivalence and lossless initial
depth. Native observation and candidate GL share an address space. The
qualification sandbox protects the verifier and reference files across the
process boundary. [R3 evidence and scope](../plans/repository-refactor/r3-capture-preparation.md)

## Operator operations

Native `eu4_capture` exposes health, frames, dependency graphs, offline GL
transfer controls and raw BGRA comparison. Use graph inspection to identify
resources and their writers. Capture requests and probes remain available from
the Python and CLI interface. Operators also have `eu4_diff_run` and the
[operator-controlled launch, capture and measurement entry points](../automation/README.md).
Benchmark comparable workloads against the appropriate qualified revision
using the [profiler operations manual](reference/profiler-and-benchmark-operations.md).
The native catalog has no benchmark wrapper for those broader workflows.
Use the [maintained offline test runner](harness.md#focused-verification) for
regression checks.

# EU4 scientific workbench

A compact scientific workbench for faithfully replacing Europa Universalis IV's OpenGL dependency with Metal on macOS while preserving the original graphics engine wherever possible. Authentic reverse engineering, reconstructed OpenGL execution and differential qualification support continuous autonomous Metal migration. Both backends execute ordered workloads over persistent resources; a single draw is the one-operation case.

- Architecture and ownership: [docs/architecture.md](docs/architecture.md)
- Source budget: [docs/budget.md](docs/budget.md)
- Capabilities, qualified scopes and gaps: [docs/status.md](docs/status.md)
- Evidence locations, identities and recovery: [docs/evidence.md](docs/evidence.md)
- Scientific knowledge: [docs/knowledge/](docs/knowledge/)

## Layout

```
renderer/       typed workload contract, faithful GL backend, Metal backend, engine semantics
tools/          evidence, replay CLI, exact comparison and static research
validation/     independent qualification: trusted build, observation, verdict
dsh/            bounded native DSH session, scientific tools and Git checkpoint
tests/          behavioural tests for the maintained implementation
docs/           architecture, budget, status, evidence and scientific knowledge
```

## Build

The canonical development build covers both host architectures. Run both
configurations before the native controls or full test suite; missing build
artifacts are reported as explicit skips, not passes.

```
cmake -S . -B .build/arm64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Release
cmake --build .build/arm64

# The authentic original executable and live patching/trace controls are x86-64
# under Rosetta; the offscreen reference was recorded under x86-64 legacy GL.
cmake -S . -B .build/x86_64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=x86_64 -DCMAKE_BUILD_TYPE=Release
cmake --build .build/x86_64
```

The arm64 build provides the native development hosts (`eu4-gl-host`,
`eu4-metal-host`, `eu4-function-host`, `eu4-direct-workload`, `eu4-live-host`
and `eu4-window-probe`). The x86-64 build additionally provides the x86-64
live/capture artifacts (`eu4-live-host`, `eu4-trace-host*`,
`libeu4-gl-capture.dylib`, `libeu4-gl-live.dylib`,
`libeu4-metal-live.dylib`, trace fixtures and `eu4-window-probe`). The pinned
`1.37.5` original executable is x86-64; architecture-specific controls run on
their matching host and failures identify the affected architecture.

## Replay and compare

`python3.14 -m tools.replay` is the public development replay interface. It
selects the backend, enforces the shared output-admission policy, and invokes
the compiled host, so every caller supplies an already admitted fresh output
directory:

```
python3.14 -m tools.replay --backend gl|metal \
  --input <workload-input-dir> --out <fresh-or-absent-dir>

python3.14 -m tools.compare --reference <reference> --actual <result.bgra> \
  --width 864 --height 558 --reference-layout RGBA8 --reference-origin lower_left \
  --actual-layout BGRA8 --actual-origin lower_left
```

The compiled native hosts (`eu4-gl-host`, `eu4-metal-host`) are internal
executors; invoking them directly bypasses the output-admission policy. The
OpenGL path also writes the trusted observer's restoration and post-draw
observations for every draw transition in an ordered workload. Replay remains a
development tool: its result is not independent qualification.

Both backends consume the same serialized workload. An ordered workload
prepares its persistent buffers, textures, programs and targets once, executes
draws, clears and buffer updates in their declared order, and reads back the
declared output target. Metal additionally supports multiple programs in one
workload through the derived program index, 16/32-bit indexed draws, GPU-ordered
buffer updates, render-target sampling with explicit orientation, recorded
full/partial clears, and bounded depth/stencil.

Metal target-backed textures require matching minification and magnification
filters. Regenerate target-backed artifacts produced by an older translator
if Metal reports that the target sampling interface requires retranslation.

## Capture original OpenGL submissions

Capture preparation, verification and staging are operator-side operations.
A draw selector captures one submission by default. To retain an interval,
add `--submissions N --max-operations M --max-bytes B --duration-ms T`.
`--start-clear` selects a clear instead of a draw. `--frames N` chooses
presentation boundaries. `--skip-presentations N` passes over N presentations seen
through the supported Cocoa interception route before selecting a frame start. `--startup` starts a frame
request at an observed context activation. `--uniform-probe 22` records GL's location and any
observed value for element 22 of each enumerated uniform array.

```
python3.14 -m tools.capture prepare --out <fresh-dir> \
  --library .build/x86_64/libeu4-gl-capture.dylib --require-target \
  --caller-rva 0xed7ba9 --mode 5 --first 0 --count 4 \
  --expected-width 864 --expected-height 558

python3.14 -m tools.capture verify --out <acquisition-dir> [--current]

python3.14 -m tools.capture stage --input <acquisition-dir> \
  --out <fresh-staging-dir> --name <case> --acquisition-revision <full-commit>
```

`verify` binds ordered submissions and reference observations to the canonical
workload and runs native admission without a GPU context. A diagnostic
acquisition can retain useful witnesses even when verification refuses
execution. `stage` requires verified original provenance and writes separate
candidate input, validator references and an import record marked
`verified: false`.

An authentic launch uses the authorized session configuration and the maintained
BetterDisplay background isolation; routine launches within that session are
pre-authorized ([AGENTS.md](AGENTS.md#12-agent-integration-and-autonomy)). [Evidence and staging](docs/evidence.md#raw-acquisition-artifacts)
and [demonstrated acquisition scope](docs/status-history.md#continuous-rendering-acquisition).

## Translate a shader program

`python3.14 -m tools.shader_translate` translates a workload's original GLSL
programs to Metal Shading Language into a fresh derived artifact directory. It
translates each used program once and writes the program index (a one-program
index for a one-draw workload). It requires
`glslang` and `spirv-cross` (`brew install glslang spirv-cross`):

```
python3.14 -m tools.shader_translate \
  --input <workload-input-dir> --out <fresh-artifact-dir>
```

The artifact holds the original and preprocessed GLSL, the effective GLSL,
SPIR-V and MSL for each stage plus `program.json`, which records the original,
preprocessed, effective compiler-input, SPIR-V and MSL identities, the entry
points, captured attribute locations, the program-wide varying assignment,
captured sampler name/unit bindings, the derived ordinary-uniform and
uniform-array layout, the required `v = 1 - v` orientation for any sampler that
reads a render-target texture, and the resolved compiler identities and
arguments. It does not copy or amend the workload: captured original state and a
candidate executable stay distinct.
Replay the original workload on OpenGL and the same workload with the translated
program on Metal:

```
python3.14 -m tools.replay --backend gl --input <workload-input-dir> --out <fresh-dir>
python3.14 -m tools.replay --backend metal --input <workload-input-dir> \
  --program <artifact-dir>/program.json --out <fresh-dir>
```

Only the documented subset is accepted (see [docs/workload.md](docs/workload.md));
unsupported programs are refused with the construct named rather than
translated differently. Development replay alone is not qualification.

The mandatory qualification set and its case list are maintained under
[Qualify](#qualify); `validation/qualify.py` is authoritative. Independent
qualification requires an approved clean validator revision distinct from the
candidate. A development `--self-test` never produces an aggregate pass.

## Static research

`python3.14 -m tools.research` is the retrieval-first CLI over the retained
indexed EU4 corpus. Routine queries use SQLite and FTS5 only; they require
neither Ghidra nor Java, never launch EU4 and never modify, copy or rebuild the
corpus. The corpus directory defaults to the ignored `static-research/`
directory of the primary checkout, shared by all branches and linked worktrees;
`EU4_RESEARCH_CORPUS` may instead name an absolute retained export directory.
The launcher requires the resolved corpus to be an existing directory outside
the candidate workspace and temporary storage.

```
python3.14 -m tools.research resolve _GfxSetConstantBuffer
python3.14 -m tools.research search_text '"glBindFramebuffer"'
python3.14 -m tools.research decompile 0x15ec36a --limit 4000
```

The six operations, FTS5 tokenization and error handling, pagination, response
bounds, status semantics and corpus provisioning are documented in the
[native tool guide](dsh/README.md#scientific-tools). Adopted corpus identity,
measured coverage, the checkpointed WAL prerequisite and limitations are in
[docs/evidence.md](docs/evidence.md#static-reverse-engineering-corpus).
`tools.emulate` and the supplementary function differential retain bounded
Ghidra emulation; that is not part of routine retrieval.

## Native DSH session

Continuous autonomous Metal migration runs through native DSH: provision once
with `./dsh/provision.sh`. Keep the same isolated candidate and linked worktree
across authorized windows. Resume its clean checkpoint for 120 minutes or
longer with the approved validator checkout. Follow the
[handoff procedure](dsh/README.md#between-windows) when the harness changes. The canonical live-enabled
invocation, including the pinned executable, observer and evolving candidate
bindings, is in
[dsh/README.md](dsh/README.md#canonical-live-enabled-session).

The minimal invocation below is **offline-only** because it provides no live
bindings:

```
python3.14 dsh/run.py --workspace <linked-worktree> \
  --validator <clean-validator> --validator-commit <approved-sha> \
  --minutes 120 --port 0
```

The operator sets the time window. The agent chooses the scientific work.
Only live-enabled windows authorize routine live EU4 execution. DSH owns the model
and `/goal` continuation; the plugin exposes the scientific tools and checkpoints
changed rounds. Policy is in [AGENTS.md](AGENTS.md#12-agent-integration-and-autonomy);
operational details, deadline and limits are in [dsh/README.md](dsh/README.md).

## Acceptance workflow

Two commands, in this order:

1. Development behavioural regression suite:
   `python3.14 -m unittest discover -s tests`
2. One full independent scientific qualification (below). This is the only
   authoritative acceptance run; the suite does not run a second qualification.

## Qualify

Independent qualification runs from an approved, clean validator checkout that is
not the candidate checkout. The candidate supplies only the sources listed in
`validation/qualify.py`; the validator owns case selection, evidence identities,
the workload loader, the native adapters/observer, the compiler invocation, the
comparison and the verdict. Candidate sources are compiled and executed inside
the worker fence.

The qualified source closure is:

- the candidate `ALLOWLIST` in `validation/qualify.py`, including the bounded
  translator (`tools/shader_translate.py`);
- the trusted workload contract, loader and shared input primitives
  (`renderer/workload.h`, `renderer/workload.mm`, `renderer/workload_io.h`,
  `renderer/sha256.h`),
  and shared draw semantics (`renderer/draw_semantics.h`);
- the trusted native adapter headers and implementations (`renderer/adapter*.h`,
  `renderer/adapter_*.mm`), the trusted observer (`validation/gl_observer.mm`)
  and the shared observation and serialisation it compiles
  (`tools/capture/gl_observation.c`, `tools/capture/gl_serialize.mm` and their
  headers);
- the translated-program runtime closure;
- the validator implementation in `validation/`;
- `tools/process.py` (the shared process-group supervisor used by the validator),
  `tools/compare.py` and `tools/evidence.py`.

The approved validator commit identifies exactly these sources. Changes to any
of them require requalification, just like changes to candidate rendering code.

```
python3.14 -m validation.qualify \
  --candidate <candidate-worktree> --commit <full-commit-sha> \
  --validator-commit <approved-validator-sha> --out <fresh-dir>
```

The mandatory acceptance set in `validation/qualify.py` is the fourteen cases:
`synthetic-gl`, `offscreen`, `offscreen-isolated-capture`, `sprite`,
`translated-geometry`, `translated-bindings`, `constant-buffer`, `ordered-gl`,
`ordered-metal`, `offscreen-metal-translated`,
`incremental-metal-draw-x86_64`, `incremental-metal-draw-arm64`,
`incremental-metal-lifecycle` and `engine-seam-gfx-draw`. The two `ordered-*`
cases share the protected synthetic `ordered-resource-continuity` input and pin
its manifest, final and omission images, per-draw restore/post images and
reviewed import record. The translated cases run the materialized candidate
translator in confinement and pass each artifact to the same Metal runner; the
Metal cases also execute a real omission control. The validator's mandatory list
is authoritative and this list must be updated with any mandatory-set change.

`--case <name>` gives a focused diagnostic result (`focused-exact` /
`focused-fail`); a focused result never implies an aggregate pass.
`--self-test` runs the same pipeline against the current checkout for
development and never produces an aggregate pass. A focused diagnostic can still
report `focused-exact`; that is not scientific acceptance.

The output directory must be fresh. It retains the report, per-case build
recipes, source and executable identities, and the native observations that
were compared.

## Test

```
python3.14 -m unittest discover -s tests -v
```

Run focused tests during ordinary work and broaden to the full suite at
checkpoints proportionate to change scope and risk. Evidence is not part of the
repository. Point `EU4_EVIDENCE_ROOT` at the normalized evidence root described
in [docs/evidence.md](docs/evidence.md); tests that need it skip with a clear
message when it is absent. Missing toolchains, unprovisioned Ghidra/JDK,
unavailable host process state and missing build artifacts each produce
explicit skips, never a pass. The independent `test_host_controls_arm64` and
`test_host_controls_x86_64` native controls report which architecture failed. Preserve actual exit status when using shell
pipelines or background jobs; never let a final successful wrapper command
conceal a failing test. A skipped native test is not a pass.

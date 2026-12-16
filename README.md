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

```
cmake -S . -B .build/arm64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=arm64 -DCMAKE_BUILD_TYPE=Release
cmake --build .build/arm64   # eu4-gl-host, eu4-metal-host, eu4-direct-workload, eu4-function-host

# The authentic offscreen reference was recorded under x86-64 legacy GL.
cmake -S . -B .build/x86_64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=x86_64 -DCMAKE_BUILD_TYPE=Release
cmake --build .build/x86_64
```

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

An authentic launch uses the authorized session configuration and the qualified
BetterDisplay background procedure; routine launches within that session are
pre-authorized ([AGENTS.md](AGENTS.md#12-agent-integration-and-autonomy)). [Evidence and staging](docs/evidence.md#raw-acquisition-artifacts)
and [demonstrated acquisition scope](docs/status.md#continuous-rendering-acquisition).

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

`python3.14 -m tools.research` is the canonical retrieval-first static research
interface over the retained indexed EU4 corpus. Routine queries use SQLite and
FTS5 only; they require neither Ghidra nor Java, never launch EU4 and never
modify, copy or rebuild the corpus. The corpus directory defaults to
`$EU4_EVIDENCE_ROOT/original/static-research/`; `EU4_RESEARCH_CORPUS` selects
another retained export directory explicitly. Both `index.sqlite` and
`provenance.json` must be present and agree with the pinned
[docs/knowledge/target.json](docs/knowledge/target.json).

```
python3.14 -m tools.research resolve _GfxSetConstantBuffer
python3.14 -m tools.research search_text '"glBindFramebuffer"'
python3.14 -m tools.research function 0x15ec36a
python3.14 -m tools.research decompile 0x15ec36a --limit 4000
python3.14 -m tools.research callers _GfxSetConstantBuffer
python3.14 -m tools.research callees 0x15e8ea0
```

`resolve` accepts an exact mangled or demangled symbol or a function-entry RVA
and returns exact matches before literal partial-name matches. Partial matches
are reported as unverified candidates (`match: "partial"`), never as an exact
identity. `search_text` takes an FTS5 query over the retained pseudocode;
default tokenization is case-insensitive `unicode61`, so punctuation,
underscores, `0x` literals and substrings do not behave like literal code
search. Use quoted phrases, `AND`/`OR`/`NOT` or prefix terms where
appropriate; malformed expressions return an `invalid` result with guidance.
`function`, `decompile`, `callers` and `callees` require one exact symbol or
function-entry RVA; several exact matches return `ambiguous` with `match_count`,
and none returns `absent`. `callers` and `callees` return individual callsite
edges with recorded resolution, external and ultimate-external symbols.

`decompile` returns the retained pseudocode body for `--offset`/`--limit`
Unicode character ranges (default 8,000, maximum 16,384). Collection operations
return at most 256 rows (default 100; `resolve` and `search_text` default 20)
and report `next_offset` for continuation. Each response carries the verified
corpus identity and `evidence_tier: "static-analysis"`; status distinguishes
`present`, `absent`, `ambiguous`, `not_decompiled`, `invalid`, `unavailable`
and `identity_mismatch`. `--out <fresh-dir>` admits a fresh directory through
`tools.evidence.admit_output()` and writes one `query.json` with exclusive
creation; an exploratory query needs no artifact. Routine retrieval is not
Ghidra emulation: `tools.emulate` and the supplementary
`tools.function_differential` path retain the bounded Ghidra emulator and
exact function-body scope check. Provenance, adopted coverage and limitations
are in [docs/evidence.md](docs/evidence.md).

## Native DSH session

Continuous autonomous Metal migration runs through native DSH: provision once
with `./dsh/provision.sh`, then start one bounded session over a clean linked
worktree and an approved validator checkout. The canonical live-enabled
invocation, including the pinned executable, observer, display procedure and
evolving candidate bindings, is in
[dsh/README.md](dsh/README.md#canonical-live-enabled-session).

The minimal invocation below is **offline-only** because it provides no live
bindings:

```
python3.14 dsh/run.py --workspace <linked-worktree> \
  --validator <clean-validator> --validator-commit <approved-sha> \
  --minutes 120 --port 0
```

The session authorizes the permanent migration mission for its duration,
including routine live EU4 execution and candidate iterations; the operator
supplies a resource budget rather than individual work orders. DSH owns the model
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

Evidence is not part of the repository. Point `EU4_EVIDENCE_ROOT` at the normalized evidence root described in [docs/evidence.md](docs/evidence.md); tests that need it skip with a clear message when it is absent. A skipped native test is not a pass.

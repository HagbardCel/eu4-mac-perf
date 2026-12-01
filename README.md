# EU4 scientific workbench

Faithful reconstruction, OpenGL qualification and Metal migration of the Europa Universalis IV renderer on macOS.

- Architecture and ownership: [docs/architecture.md](docs/architecture.md)
- Source budget: [docs/budget.md](docs/budget.md)
- Capabilities, qualified scopes and gaps: [docs/status.md](docs/status.md)
- Evidence locations, identities and recovery: [docs/evidence.md](docs/evidence.md)
- Scientific knowledge: [docs/knowledge/](docs/knowledge/)

## Layout

```
renderer/       typed workload contract, faithful GL backend, Metal backend, engine semantics
tools/          evidence, replay CLI and exact comparison
validation/     independent qualification: trusted build, observation, verdict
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
observations. Replay remains a development tool: its result is not independent
qualification.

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

- the candidate `ALLOWLIST` in `validation/qualify.py`;
- the trusted workload contract and loader (`renderer/workload.h`,
  `renderer/workload.mm`);
- the trusted native adapter headers and implementations (`renderer/adapter*.h`,
  `renderer/adapter_*.mm`) and the trusted observer
  (`validation/gl_observer.c`);
- the validator implementation in `validation/`;
- `tools/compare.py` and `tools/evidence.py`.

The approved validator commit identifies exactly these sources. Changes to any
of them require requalification, just like changes to candidate rendering code.

```
python3.14 -m validation.qualify \
  --candidate <candidate-worktree> --commit <full-commit-sha> \
  --validator-commit <approved-validator-sha> --out <fresh-dir>
```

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

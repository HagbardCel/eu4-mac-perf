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
cmake --build .build/arm64

# The authentic offscreen reference was recorded under x86-64 legacy GL.
cmake -S . -B .build/x86_64 -G Ninja -DCMAKE_OSX_ARCHITECTURES=x86_64 -DCMAKE_BUILD_TYPE=Release
cmake --build .build/x86_64
```

## Replay and compare

```
.build/arm64/eu4-replay --backend gl    --input <workload-input-dir> --out <new-dir>
.build/arm64/eu4-replay --backend metal --input <workload-input-dir> --out <new-dir>

python3.14 -m tools.compare --reference <reference> --actual <result.bgra> \
  --width 864 --height 558 --reference-layout RGBA8 --reference-origin lower_left \
  --actual-layout BGRA8 --actual-origin lower_left
```

Replay is a development tool. Its result is not independent qualification.

## Qualify

Qualification must run from a clean validator checkout against an immutable candidate commit. The candidate supplies only the sources listed in `validation/qualify.py`; the validator owns case selection, evidence identities, the workload loader, the observers, the comparison and the verdict.

```
python3.14 -m validation.qualify \
  --candidate <candidate-worktree> --commit <full-commit-sha> --out <fresh-dir>
```

`--case <name>` gives a focused diagnostic result; a focused result never implies an aggregate pass.

## Test

```
python3.14 -m unittest discover -s tests -v
```

Evidence is not part of the repository. Point `EU4_EVIDENCE_ROOT` at the normalized evidence root described in [docs/evidence.md](docs/evidence.md); tests that need it skip with a clear message when it is absent. A skipped native test is not a pass.

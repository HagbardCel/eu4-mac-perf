# EU IV macOS performance and rendering research

This repository measures and profiles the **GOG** macOS build of Europa Universalis IV (pinned x86-64 under Rosetta) and investigates rendering cost on Apple Silicon. It combines live measurement, static reverse engineering, and controlled experiments toward validated optimizations.

- **Current state:** [docs/status.md](docs/status.md)
- **Permanent architecture:** [docs/architecture.md](docs/architecture.md)
- **Functional ownership and LOC budget:** [docs/architecture-budget.md](docs/architecture-budget.md)
- **Renderer knowledge** · [Components, functions, and findings](docs/renderer/README.md)
- **Near-term strategy:** [docs/eu4_recommended_strategy.md](docs/eu4_recommended_strategy.md) ([navigation index](docs/roadmap.md))
- **Live graphics experiments:** [docs/live-gfx-experiments.md](docs/live-gfx-experiments.md)
- **Scientific operations:** [automation/README.md](automation/README.md)
- **Bounded native DSH workflow:** [dsh/README.md](dsh/README.md)
- **Full profiler and benchmark manual:** [docs/reference/profiler-and-benchmark-operations.md](docs/reference/profiler-and-benchmark-operations.md)

## Repository layout

| Area | Path | Role |
| ---- | ---- | ---- |
| Documentation | [docs/](docs/README.md) | Architecture, status, strategy links, findings indexes, reference |
| Reverse engineering | [reverse_engineering/](reverse_engineering/README.md) | RE tooling and reports (Ghidra Phase 1 in PR D) |
| Experiments | [experiments/](experiments/README.md) | Isolated performance hypotheses (code still under `benchmark/` during migration) |
| Tooling | `tooling/common/` | Shared guards and future measurement infrastructure |
| Measurements | [measurements/](measurements/INDEX.md) | Registry (PR B); historical runs in `results/` |
| Patches | [patches/](patches/README.md) | Version-pinned modifications (future) |
| Architecture | [docs/architecture.md](docs/architecture.md) | Permanent capability contract, execution modes and ownership principles |
| Budget | [docs/architecture-budget.md](docs/architecture-budget.md) | Functional tree, source census and contraction target |
| Renderer | [renderer/](docs/renderer/README.md) | Recovered engine contracts, native backends and EU4 integration |
| Replay tooling | [automation/](automation/README.md) | Build, replay, evidence and qualification |
| Benchmark | [benchmark/](benchmark/README.md) | Capture, profiling and current CLI entry points |
| Legacy analysis | [analysis/](analysis/README.md) | Investigations and generated evidence |
| Run outputs | [results/](results/README.md) | Timestamped captures and sealed Phase C capsule |

Corpus exports live under `.local/` (gitignored); Ghidra projects default to `~/GhidraEU4/<sha>/`. See [reverse_engineering/README.md](reverse_engineering/README.md).

Optional Git hook (run once per clone; skip if you already use a custom `core.hooksPath`):

```sh
chmod +x .githooks/pre-commit
git config --local core.hooksPath .githooks
```

The hook runs `git diff --cached --check` on staged changes; CI still validates the full PR diff.

## Quick start

From the repository root, using Python 3.14:

```sh
python3.14 benchmark/eu4_benchmark.py inspect
PYTHONPATH=benchmark:. python3.14 -m unittest discover -s tests
```

CI exercises Python **3.14 only**. That is the sole tested version; it does not
establish compatibility with older Python releases.

The Phase C capsule is closed and its historical verifier is no longer part of
current main. Reproduce the recorded verification in a detached checkout of the
pinned pre-retirement revision `10afc9ab`; the exact command and outcome are in
the [operations manual](docs/reference/profiler-and-benchmark-operations.md)
(do not repeat Phase C live capture for new diagnostic data).

Conventions and document types: [docs/conventions.md](docs/conventions.md).

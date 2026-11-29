# Documentation and repository conventions

Permanent functionality and execution architecture are defined in
[architecture.md](architecture.md). Functional ownership and the contraction
target are in [architecture-budget.md](architecture-budget.md). The legacy path
responsibilities below describe migration-era locations; they are not the
target architecture.

## Five responsibilities

| Area | Path | Responsibility |
| ---- | ---- | -------------- |
| Reverse engineering | `reverse_engineering/` | Recover and understand the original EU IV implementation |
| Experiments | `experiments/` | Test isolated performance hypotheses |
| Measurements | `measurements/`, `results/` | Immutable observations and validation evidence |
| Findings | `docs/findings/` | Current conclusions and architectural decisions |
| Patches | `patches/` | Version-pinned modifications with validation |

During migration, profiler code remains under `benchmark/` and investigative artifacts under `analysis/`. New work should prefer the functional owner described in the [architecture budget](architecture-budget.md) when practical; note legacy usage in PR descriptions. Do not create a new milestone-specific path.

## Lifecycles

| Kind | Mutability | Examples |
| ---- | ---------- | -------- |
| Experiment | Mutable | Hypothesis, protocol, may fail or be abandoned |
| Measurement | Immutable once sealed | `results/<timestamp>/`, manifests, Phase C capsule |
| Finding | Revisable | `docs/eu4_macos_rendering_findings.md`, indexed under `docs/findings/` |
| Patch | Version-pinned | Future `patches/implementations/` |

## One authoritative source per conclusion

Write each conclusion in **one** place. Other documents **link** to it—do not maintain parallel summaries. Operational profiler status lives in [status.md](status.md); command details live in [reference/profiler-and-benchmark-operations.md](reference/profiler-and-benchmark-operations.md).

## Local-only artifacts

Game binaries, Ghidra projects, full decompiled pseudocode, and searchable corpora belong under `.local/eu4/<binary-sha256>/` (gitignored). The public repository tracks extraction tooling, aggregate metrics, and original analysis—not reconstructed game source.

Two exceptions may be tracked:

- A **narrow, handwritten functional reimplementation of documented behaviour** under `analysis/reconstruction/<function>/`, so that it is reviewable, buildable and testable against differential validation. It must be written from the documented contract (offsets, widths, arithmetic, control flow).
- A **handwritten semantic dossier** under `analysis/reconstruction/gfx-semantic/`. It records a reading of sealed evidence: behavior, ABI, fields, dependencies, and uncertainties. It need not compile.

Neither exception may include decompiler output, pseudocode, instruction dumps, or bulk reconstructed game source. Those remain local-only.

# Experiments

Isolated performance hypotheses: mutable protocols, implementations, and stopping criteria. Promoted optimizations eventually move to `patches/` with independent validation.

The earlier optimization experiments were retired in R5b. Their implementations
remain recoverable from the pinned pre-retirement revision
[`10afc9ab`](https://github.com/HagbardCel/eu4-mac-perf/tree/10afc9ab3e1aebd3dddde37edac9526744de3c8f),
with their measured outcomes and limitations in the
[canonical rendering findings](../docs/eu4_macos_rendering_findings.md#retired-investigation-summaries-kept-for-reconstructionmetal-work).

| Retired experiment | Former location | Outcome |
| ------------------ | --------------- | ------- |
| State cache | `benchmark/eu4_state_cache.py` | No convincing CPU/power benefit; uniform phase invalid. |
| Sampler uniforms | `benchmark/eu4_sampler_uniform.py` | ~68% targeted suppression, `no_major_benefit`. |
| Border multidraw / submission | `benchmark/submission_experiment.py` | NO-GO; mode-0 domain empty on paused Venice. |
| Paused-idle pacer | `benchmark/eu4_idle_pacer.py` | ~60 swaps/s baseline left no 60/s headroom. |
| Paused-frame profiler (Phase C) | `benchmark/eu4_frame_model.py` | Closed intrusive diagnostic, not a qualified baseline. |

Maintained measurement and capture capabilities remain under `benchmark/` and
`automation/`. See the
[operations manual](../docs/reference/profiler-and-benchmark-operations.md).

The historical M0a scaffold proposed a standalone x86-64 Rosetta harness to
trace one representative mesh draw, reproduce it in Metal with translated
MSL, benchmark equivalent GL and Metal work, and draft a command IR. Its
Makefile was a placeholder and implementation depended on the R0-A inventory.
[Scaffold README](https://github.com/HagbardCel/eu4-mac-perf/blob/6710a341d864466d7b0ab2d297ab513922d582b6/benchmark/m0a/README.md) ·
[Placeholder Makefile](https://github.com/HagbardCel/eu4-mac-perf/blob/6710a341d864466d7b0ab2d297ab513922d582b6/benchmark/m0a/Makefile)

Observations belong in `results/` (future `measurements/runs/` registry in PR B).

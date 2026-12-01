# Source budget

## Definition

Count every tracked authored source path once, including blank lines and comments:

`.c .cpp .h .hpp .m .mm .metal .vert .frag .glsl .msl .py .js .sh .S .def .cmake`, plus `CMakeLists.txt`.

Authored shader sources are executable rendering input and are counted wherever
they live, including fixtures additionally to their test host.

Excluded: documentation (`*.md`, `docs/`), immutable evidence, generated outputs, and declarative test data.

Executable logic must not be moved into JSON, Markdown, generated code or external scripts to avoid counting it.

## Targets

| Scope                    | Budget  |
| ------------------------ | ------- |
| Pilot implementation     | ~6,500  |
| Review above             | 7,000   |
| Current-capability target| 29,500  |

## Growth policy

- Any new maintained enabling subsystem requires prior design review.
- More than 200 net enabling LOC in one change requires prior justification and approval.
- More than 500 net total LOC in one change requires prior complexity review.
- Net test growth requires the unique behavioural coverage to be named.
- Exceeding 7,000 pilot LOC stops scope expansion until the operator approves.
- Repeated sub-threshold changes are evaluated cumulatively.

The budget is a design constraint, not a quota. Never compress formatting, drop useful comments, weaken validation or displace maintained code into uncounted artifacts to meet it.

## Measurement

`git ls-files` over the extension set above, counting physical lines. No census framework is maintained.

## Allocation and measured size (final pilot correction)

The allocation is the approved pilot budget and is unchanged. The narrower
number beside it is the consolidation target, not a replacement allocation.

| Responsibility | Allocation | Consolidation target | Actual |
| --- | --- | --- | --- |
| OpenGL backend | 1 250 | — | 649 |
| Metal backend | 900 | — | 769 |
| Workload and adapters | 750 | — | 1 510 |
| Engine reconstruction | 150 | — | 150 |
| Trusted GL observation | 350 | — | 326 |
| Independent qualification | 1 150 | — | 1 518 |
| Function execution host | 180 | — | 180 |
| Evidence and CLI | 450 | — | 214 |
| Migration utilities | 300 | — | 0 |
| Build and configuration | 120 | — | 59 |
| Tests | 850 | ~700 | 849 |
| **Total** | **6 450** | **~6 000** | **6 224** |

The total stays 226 lines inside the allocation but is 174 lines (2.9 %) above
the 6 050 consolidation upper target, and test source is 99 lines above the
preferred 750 figure. The net change from the previous revision
(6 217 → 6 224, +7) is the contract correction below:

| Area | Delta | Cause |
| --- | --- | --- | --- |
| Workload and adapters | +8 | bounded NUL-free UTF-8 name parsing, invalid-name refusal for supplied attribute names, native attribute-name termination, removal of the serialized texture-target branch |
| Tests | −1 | base-descriptor copies replace repeated fixtures; two sampler refusals and independent protected-root checks added |
| Qualification | 0 | status interpretation consolidated into `native_status()`; caller-side duplicate calls removed |
| Metal / OpenGL / other | 0 | — |

No scientific, safety or regression coverage was removed to offset the
increase.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/direct_workload.mm` | 229 | direct native construction, sixteen status-and-reason validation controls, non-owning release, unchanged rendering |
| `tests/test_qualification.py` | 229 | verdict scope, native status pairs, admission, provenance, confinement, trusted interfaces, output policy |
| `tests/test_workload.py` | 111 | 20-case serialized contract table |
| `tests/test_rendering.py` | 117 | fixture execution, sampled-texture sensitivity, eight Metal refusals, comparator contract |
| `tests/test_function.py` | 99 | one genuine observation with three mutations, byte-identity refusal, execution-error classification |
| `tests/support.py` | 55 | scratch directories, fixture copies, native host resolution |

### Duplicated implementations removed in this change

- Shared adapter result writing (`renderer/adapter_io.h`), previously identical
  in both adapters; the readback buffer is written without a copy.
- One diagnostic formatter per module: the typed workload uses one
  status-aware `NSString` formatter, the OpenGL backend one variadic C
  formatter.
- One loader ownership container and one loader-owned release authority.
- One authoritative draw validation (indexed, instanced, rebased, mode, count,
  instance count) instead of duplicate loader and validator rules; the Metal
  backend no longer repeats common refusals.
- One evidence-root resolution, hashing implementation and output-admission
  policy (`tools/evidence.py`) shared by replay and qualification, including
  absolute path normalisation before native invocation.
- One function-corpus identity authority and one scenario-protocol conversion.
- Redundant comparator field checks already covered by the complete common-region
  comparison.
- The second full qualification execution in the unittest suite; the mandatory
  run is the separate acceptance command.
- The weaker development reference resolver (`tools.evidence.reference`).

### Deliberately removed recurring coverage

- Duplicate frozen rendering comparisons: retained qualification performs them
  against protected references from a distinct checkout; the suite keeps the
  corrupted-texture control and the exact comparator contract.
- Duplicate function corpus executions and the source-transformation mutant
  executables: the mandatory function case runs all 414 rows, and the direct
  comparator control establishes per-row sensitivity. The historical mutation
  findings (48 rows for signed division on the buffer-length path, 168 for the
  missing wrapped addition on the selector path) remain recorded in
  `docs/knowledge/functions/_GfxSetConstantBuffer/differential/`.
- The duplicate compiler-confinement control and low-value parser/unsupported
  permutations that were already covered by parameterized tables.

## Reconciliation

Earlier figures in this repository were measured with an extension set that
omitted authored shader sources and before the final correction:

| Stage | Lines | Note |
| --- | --- | --- |
| Clean-baseline pilot | 5 890 | excluded `.vert`/`.frag`; no direct-native control |
| After the first correction | 6 204 | still excluded shader sources |
| Correction revision | 6 250 | counts shader sources; adds the direct-native control and the qualification requirements |
| Correction revision | 6 387 | authoritative native validator, refusal controls, simplified qualification details |
| Test consolidation | 6 172 | consolidated tests, readback agreement, defect corrections |
| Final consolidation | 6 031 | shared responsibilities removed, tests consolidated; qualification is the separate acceptance run |
| Residual correction | 6 065 | diagnostics retention, status-pair and reason controls, Metal attribute domain, typed-context classification |
| Final pilot correction | 6 217 | binding invariants, GL buffer reuse, unified native diagnostics, expanded controls |
| Source correction | 6 224 | bounded name parsing, attribute-name termination, consolidated native status, refined controls |

The 6 224 figure is the authoritative count for the source-correction revision;
the shader-translation capability below is measured on top of it.

## Metal program preparation and bounded shader translation

Measured against the actual base revision `fa0dee05` (6 224 maintained lines,
not the plan's `71674c5` estimate of 6 031):

| Responsibility | Added | Removed | Net |
| --- | --- | --- | --- |
| Metal program description (`renderer/metal/program.h`, scientific) | 65 | 0 | +65 |
| Metal backend generalization (`renderer/metal/backend.mm`, scientific) | 594 | 193 | +401 |
| Bounded translation and CLI (`tools/shader_translate.py`, enabling) | 434 | 0 | +434 |
| Derived-program transport (`renderer/adapter.h`, `renderer/adapter_metal.mm`, `validation/host.mm`, `tools/replay.py`, enabling) | 274 | 10 | +264 |
| Qualification allowlist (`validation/qualify.py`) | 1 | 0 | +1 |
| Tests (`tests/test_rendering.py`, `tests/test_shader_translation.py`, `tests/support.py`) | 531 | 6 | +525 |
| **Total** | **1 899** | **209** | **+1 690** |

Measured maintained source is 7 914 lines (from 6 224): +1 690, 27.2 %. The
split is 699 enabling, 466 scientific production and 525 test lines.

The plan proposed a +890 preferred and +1 100 maximum increase. The actual
increase exceeds the maximum by 590 lines, and the repository exceeds the
7 000-line pilot review threshold. This needs operator reconciliation with the
parallel redevelopment programme; it is not silently accepted.

Deviations:

| Area | Plan | Actual | Cause |
| --- | --- | --- | --- |
| Metal backend and program description | 290 | 466 | One typed program description, distinct-view vertex grouping, sampler/texture binding resolution, RGBA/lower-left seed conversion and one prepared-binding owner replace the Sprite-only path. The removed 45 lines are the superseded hardcoded binding sequence. |
| Translator and CLI | 300 | 434 | The normalization grammar, sampler-unit linkage, clip-space conversion, tool identity/version capture, per-stage artifact retention and refusal diagnostics are all in the one module. |
| Execution integration | 65 | 264 | The plan estimated only a minimal replay change. The derived artifact is a separate candidate file, so the native adapter must parse it and carry typed program data; the estimate omitted that transport entirely. |
| Tests | 160 | 525 | Eight end-to-end differential controls and the translator failure table run the real compilers and both GPU backends. Each control is a distinct failure mechanism required by `docs/status.md`; they are not metadata assertions. |
| Qualification | 75 | 1 | The interface work is deferred to the trusted-validation owner. Only the new candidate header is added to the materialized allowlist. |

No scientific or regression coverage was removed to offset the increase. The
four mandatory qualification cases were not rerun: this revision changes
candidate rendering code and the materialized source closure, so the recorded
`329b45ff` qualification no longer applies.

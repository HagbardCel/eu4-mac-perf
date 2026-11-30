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

## Measured pilot (test consolidation)

| Responsibility | Budget | Actual | Difference |
| --- | --- | --- | --- |
| OpenGL backend and adapter | 1 250 | 646 | −604 |
| Metal backend, adapter and shader | 900 | 764 | −136 |
| Shared workload and native adapters | 750 | 1 484 | **+734** |
| Engine reconstruction | 150 | 150 | ±0 |
| Trusted GL observation | 350 | 323 | −27 |
| Independent qualification | 1 150 | 1 523 | **+373** |
| Function execution host | 180 | 180 | ±0 |
| Evidence and CLI | 450 | 219 | −231 |
| Migration utilities | 300 | 0 | −300 |
| Build and configuration | 120 | 59 | −61 |
| Tests | 800 | 824 | **+24** |
| **Total** | **6 450** | **6 172** | **−278** |

The total is inside the approved allocation and inside the final upper target of
6 200, 22 lines above the preferred 6 000–6 150 band. Test source is 824 lines:
24 above the stated upper target of 800 and 74 above the preferred 680–750 band.
The excess is the regression controls this change was required to keep — the
direct-native control host, and the qualification admission, provenance,
confinement, trusted-interface and output guards. Reaching 800 would mean
deleting one of those mandated controls, so the deviation is reported rather
than resolved by removing coverage.

Change `e5277aa5..4914c622`: 14 files, +542 / −710 lines. Test source fell from
1 048 to 824 (−224); evidence tooling fell 6; workload growth (+7) is the
authoritative validator and ownership corrections; qualification grew 8 for the
readback-vs-observer comparison and the pure verdict helper. A further
`b5c875e3..4914c622` pass trimmed tests from 839 to 824 (−15) by inlining
single-use helpers, sharing the workload-copy setup, and removing state the GL
backend never applies for the direct fixture.

### Test source by file

| File | Lines | Purpose |
| --- | --- | --- |
| `tests/test_qualification.py` | 253 | one end-to-end independent run plus verdict, admission, provenance, confinement, trusted-interface and output controls |
| `tests/direct_workload.mm` | 169 | direct native construction, ten validation-only refusal controls, unchanged rendering |
| `tests/test_rendering.py` | 105 | direct-vs-serialized fixture equality, texture sensitivity, Metal refusals, comparator contract |
| `tests/test_function.py` | 111 | one genuine observation per arithmetic path, field-alteration sensitivity, evidence admission, execution-error classification |
| `tests/test_workload.py` | 97 | serialized malformed and unsupported input, path confinement, uniform declaration errors |
| `tests/support.py` | 80 | scratch directories, fixture copies, mutation helpers, native execution |
| `tests/fixtures/tiny-gl` shaders | 9 | authored GLSL for the public fixture |

### Deliberately removed recurring coverage

- **Duplicate frozen rendering comparisons.** The three exact reference replays
  of retained evidence were removed from the development suite. Mandatory
  qualification performs them against protected references from a distinct
  checkout, and the classifier still receives a corrupted-texture control and
  the exact comparator contract.
- **Duplicate function corpus executions.** The recurring 414/414 run and the
  two source-transformation mutant executables were removed; the mandatory
  function case still executes all rows, and the direct comparator control
  establishes per-row sensitivity on genuine observations. The historical
  mutation findings (48 rows for signed division on the buffer-length path,
  168 rows for the missing wrapped addition on the selector path) remain
  recorded in `docs/knowledge/functions/_GfxSetConstantBuffer/differential/`.
- **Compiler-confinement duplication.** Two implementations of the control
  became one, covering runtime and compiler denial with a successful
  unrestricted positive control.
- **Low-value permutations.** Redundant unsupported-state, parser and
  workspace-sharing permutations were removed; the retained tables cover every
  supported-contract rule that changed in this change.

What the retained tests and mandatory qualification establish: the serialized
contract's refusals, the typed contract's authoritative validation, the
direct-native execution path, backend refusals, exact comparison semantics, and
the complete independent qualification of the four mandatory cases with
evidence identities, build recipes, observations and readback agreement.
Incidental cross-architecture or unsupported-state behaviour that was removed
is not claimed to remain covered.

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

The 6 172 figure is the authoritative maintained-source count for this revision.

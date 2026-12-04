# Status

Functional status of the current repository. Evidence tiers, qualification
scope and limitations are stated once here; other documents link to this
section.

## Current consolidated candidate

| Record | Value |
| --- | --- |
| Consolidation baseline | `296f7be69b6f8ac85d5136154579197f53528ffb` |
| Candidate source closure | the branch head produced by the three consolidation changes (see [budget.md](budget.md)) |
| Development verification | clean arm64 and x86-64 builds; maintained Python suite and native DSH integration tests pass |
| Independent qualification | **not run for this consolidation**. The last authoritative aggregate receipt is the G2 receipt below, which does not cover this revision. Operator approval of the trusted validator revision is required before a claim. |
| Authentic menu-frame regression | development reproduction from the retained 331-operation workload; not admitted as qualified evidence |

The candidate must not be described as independently qualified. Its source
closure changes the trusted workload contract, the loader, the adapters, the
observer and the comparison interface, so the G2 receipt cannot be transferred.

## Capability status

| Capability | State | Evidence and limitation |
| --- | --- | --- |
| Canonical rendering input | Implemented | One operation-based typed workload and one serialized canonical shape. A single draw is a one-operation workload. |
| Historical single-draw input | Compatible at the input boundary | The loader normalizes the frozen record before native decoding; bytes, units, mip limits and sampler state are preserved. No protected evidence was rewritten. |
| OpenGL execution | Implemented and development-verified | Persistent resources, ordered execution, recorded clears, buffer updates, sRGB state, RGB8 terrain attachment and exact readback. Independently qualified scope remains the G2 ten-case closure until requalification. |
| Metal execution | Implemented and development-verified | Ordered persistent execution, translated indexed programs, reconstructed Sprite, ordered observations and omission control. Framebuffer sRGB conversion, alpha test, logic operations, polygon offset, cube textures and constant vertex attributes remain deliberately unsupported; the development-tested depth/stencil, BC3 and RGBA16F subsets are listed below. |
| Ordered observation | Implemented and development-verified | Selected `(operation, target)` boundaries on the same prepared resources. A target with declared initialization is readable before its first operation on both backends. |
| Shader translation | Implemented for the bounded GLSL subset | One program-preparation path; every used program is translated once; always an indexed artifact. GLSL 1.20, float scalar/vector uniforms, bounded float arrays, sampler2D and target-backed orientation only. |
| Differential comparison | Implemented | Exact single-image comparison and ordered-manifest comparison with missing, unexpected, duplicate, unadmitted, incompatible and divergent evidence reported separately. Sparse observations never establish complete-frame equivalence. |
| Original-process capture | Implemented and development-verified | Isolated interception, exactly-once forwarding, executable/library identity, protected output admission and acquisition scope admission. |
| Independent qualification | Implemented; pending requalification | Ten mandatory cases, trusted compilation, evidence admission, repeated execution controls, ordered observations and omission controls. |
| Static reverse engineering | Implemented | Ghidra query interface through `tools/research.py`; findings in `docs/knowledge/functions/`. |
| Authentic menu frame | Development only | 331-operation OpenGL workload retained under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. Four offscreen observations are exact; the terrain-prepass texture and final composite retain known residuals. Not admitted and not qualified. |
| DSH integration | Implemented and tested | `dsh/` is unchanged by the consolidation; it exposes the existing scientific CLIs as native tools. |

### Metal development-tested subset

These capabilities are exercised by maintained development fixtures and the
focused trusted self-tests; they are **not** independently qualified for this
source closure.

| Capability | State |
| --- | --- |
| Single-sample 8-bit RGBA8 colour targets | Admitted; depth/stencil variants below are development-tested |
| 32-bit depth attachment | Admitted and development-tested (`depth_stencil_sequence`) |
| 8-bit stencil attachment | Admitted and development-tested (`depth_stencil_sequence`) |
| BC3 sampled texture | Admitted and development-tested (ordered texture fixture) |
| RGBA16F sampled texture | Admitted and development-tested (ordered texture fixture) |
| Constant vertex attributes, cube textures, framebuffer sRGB conversion, alpha test, logic operations, polygon offset, non-default depth range, instanced draws | Explicitly refused |

The authoritative independent scope remains the ten-case G2 receipt. None of the
rows above extends that qualification.

## Consolidation verification (development)

Executed on the consolidated source closure; none of these results is
independent qualification.

| Control | Result |
| --- | --- |
| Fresh arm64 Release build | succeeded, no warnings |
| Fresh x86-64 Release build | succeeded, no warnings |
| Maintained Python suite (`python3.14 -m unittest discover -s tests`) | 69 tests, all pass, no skips |
| Native DSH integration (`node --test dsh/plugin/tests/integration.test.js`) | 6 tests, all pass; `dsh/` unchanged |
| Focused trusted qualification self-tests | all ten mandatory cases returned `exact` individually. `--self-test` never produces an aggregate pass; this is development verification, not independent qualification. |
| Metal ordered observation regression | a declared-clear target is readable before its first operation on both backends; final outputs match with and without observations |
| Attachment-initialization regression | declared initial contents are exact before the first operation; a partial draw preserves distinguishable contents across a later observation; an output target no operation references is initialized for readback |
| Boundary refusals | mixed comparison modes are rejected; missing historical collections are refused; negative mip levels are refused |
| Single-draw/canonical compatibility | the frozen single-draw record and its canonical equivalent produce identical GL and Metal results |
| Authentic menu-frame development reproduction | four offscreen observations exact (431, 432, 447, 443); texture 433 residual 571,007 pixels / max 2; final framebuffer residual 18,603 pixels / max 231; candidate digests match the retained diagnostics |

The menu-frame reproduction is regression detection against the previous
candidate output, not original-EU4 equivalence and not admission of the frame.
See [the reconstruction note](knowledge/renderer/menu_frame_reconstruction.md).

## Authoritative independent qualification

The last independent aggregate receipt is the G2 qualification:

| Record | Value |
| --- | --- |
| Candidate commit | `e29f56b2f3237930818a019afd4c172f9d121ada`, clean candidate checkout |
| Approved validator commit | `e29f56b2f3237930818a019afd4c172f9d121ada`, clean, distinct validator checkout |
| Operator approval | 2026-12-04, revised G2 completion boundary and the +1,900 exceptional ceiling |
| Report | `$EU4_EVIDENCE_ROOT/qualification/g2-final-20261204T1115/qualification.json` |
| Report SHA-256 | `2e07c5d351bc6b5f1295e6eabec508ea202b0e1b57686421d4fa683e8601b597` |
| Verdict | Independent `pass`, all ten mandatory cases `exact` |
| Environment | macOS build `26A434` on arm64, authentic offscreen OpenGL under x86-64 translation |
| Protected evidence integrity | Ordered inventory unchanged before and after: 3,816 protected files, SHA-256 `5140acc6fe19cfbbb7ec70d192e78f03cd7005df1623b4d0c4a68fc3e3186625` |

The ten mandatory cases are `synthetic-gl`, `offscreen`,
`offscreen-isolated-capture`, `sprite`, `translated-geometry`,
`translated-bindings`, `constant-buffer`, `ordered-gl`, `ordered-metal` and
`offscreen-metal-translated`. This receipt qualifies the G2 infrastructure and
observation mechanism only. It is not qualification of the consolidation.

## Historical receipt index

| Scope | Candidate / validator | Report |
| --- | --- | --- |
| F2 ten-case | `ac709990ac9cceda182331a75fee72986a436f03` | `$EU4_EVIDENCE_ROOT/qualification/f2-independent-ac709990/qualification.json` |
| E2 eight-case | `a8cce65cf8aaf10d269fb2ab21f2772330faa6a4` | `$EU4_EVIDENCE_ROOT/qualification/e2-final-a8cce65c/qualification.json` |
| D2 seven-case | `0038b59a580fb7e264febf05bc5a0d57a0862133` | `$EU4_EVIDENCE_ROOT/qualification/d2-isolated-20261203T220837Z/qualification.json` |
| Integrated six-case | `c55b20714f4f89599497d10760d215db3d3ae878` | `$EU4_EVIDENCE_ROOT/qualification/integrated-c55b2071/qualification.json` |
| Isolated C2 six-case | `c8aa27c4f70d4badf7af128560155739af2d676d` | `$EU4_EVIDENCE_ROOT/qualification/c2-final-c8aa27c4/qualification.json` |
| Consolidated five-case | `51fe739b691049fd8032494dc48ed8f7b2f592e8` | `$EU4_EVIDENCE_ROOT/qualification/consolidation-51fe739-20261203T173926Z/qualification.json` |
| Static research five-case | `22ece016fcf622562b61debb856dbb1f77e35724` | `$EU4_EVIDENCE_ROOT/qualification/static-research-22ece016/qualification.json` |

Every receipt is retained with its own source closure, reference identities and
report SHA-256. Historical receipts are provenance, not current authority.

## Current limitations

- The authentic menu-frame composite discrepancy is unresolved: the terrain
  prepass and the final composite differ from the retained reference. Resolving
  it requires further original-shader semantics.
- Metal refuses constant vertex attributes, cube textures, target internal formats other than single-sample RGBA8,
  framebuffer sRGB conversion, alpha test, colour logic operations, polygon
  offset, non-default depth range and instanced draws. These are explicit refusals,
  not approximations.
- Complete-frame acquisition and live EU4 execution are not implemented.
- Shader translation covers the qualified legacy subset only. Unmapped GLSL
  constructs are refused with the construct named.
- The consolidated candidate requires a reviewed validator revision and a new
  independent aggregate run before any qualified claim.

## Recovery

The current qualification procedure, protected evidence layout, recovery steps
and source-closure rules are in [docs/evidence.md](evidence.md). Scientific
findings and established uncertainty are in `docs/knowledge/`; the
function-oriented and renderer-oriented entry points are listed in
[docs/knowledge/README.md](knowledge/README.md).

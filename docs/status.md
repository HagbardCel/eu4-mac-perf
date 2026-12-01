# Status

## Qualified revision

| Record | Value |
| --- | --- |
| Candidate commit | `6e619893dd051e01d4b18d5a7ed1bbfe6bd4bfdf` |
| Validator commit | `6e619893dd051e01d4b18d5a7ed1bbfe6bd4bfdf`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/static-research-6e619893/qualification.json` |
| Verdict | `pass`, all four mandatory cases `exact` |

The report retains the per-case build recipes, candidate source digests,
compiler and SDK identities, executable digests, evidence and import-record
identities and the native observations that were compared, so the result can be
reviewed without re-running it.

The qualified source closure is the candidate `ALLOWLIST` **plus** the trusted
validator implementation: the workload contract, loader, shared input
primitives and draw semantics (`renderer/workload.h`, `renderer/workload.mm`,
`renderer/workload_io.h`, `renderer/draw_semantics.h`), the native adapter headers and implementations
(`renderer/adapter*.h`, `renderer/adapter_*.mm`), the trusted observer
(`validation/gl_observer.c`), the validator implementation in `validation/`,
`tools/process.py` (the shared process-group supervisor used by the
validator) and `tools/compare.py` with `tools/evidence.py`. The approved validator commit
identifies these sources; a change to any of them requires requalification
exactly as a change to candidate rendering code does. Documentation-only commits
leave the closure byte-identical; any change to it requires a new run and a new
row here.

The pass recorded above applies to commit `4ac42452`. This revision generalizes
the Metal backend, adds the derived-program artifact path, and changes the
trusted workload input boundary (`renderer/workload_io.h`, `renderer/workload.mm`)
and the Metal program interface in `renderer/metal/backend.h`, so it has not
been requalified and the recorded pass does not apply to it. An independent
requalification of the preserved four mandatory cases requires a validator
revision containing those shared sources; that validator change is owned by the
trusted-validation workstream. No independent qualification result
is claimed. A same-revision self-test reconciliation executed all four mandatory
cases and reported `exact` for each (synthetic 16 / 16 pixels, offscreen
482 112 / 482 112, Sprite 1 930 176 / 1 930 176 with contribution 157 254,
function 414 / 414 rows); a self-test never yields an aggregate pass and is not
independent qualification.

## C.1 qualification run

| Record | Value |
| --- | --- |
| Candidate commit | `8caeb8b83024cba3c8aa320d8d5d882085f54150` |
| Validator commit | `8caeb8b83024cba3c8aa320d8d5d882085f54150`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/c1-final-consistency/qualification.json` |
| Report SHA-256 | `7ed3a8e3c19c467753e0d23d3f5dcde7506c3f80680b79a25abdc45eba14c68a` |
| Verdict | `pass`; `synthetic-gl`, `offscreen`, `sprite`, `translated-geometry` and `constant-buffer` all `exact` |

Every candidate-generated file consumed by the trusted validator — execution
reports, result images, GL context/attachment observations and the translated
manifest — is admitted through `tools.evidence.admitted_output_file` before
reading or hashing. The report root refuses symlinks, and validator-owned
diagnostics are created exclusively so a candidate-created destination cannot
be followed or overwritten. The report records the translator runtime-input
closure; no `/opt/homebrew` root, home directory or protected evidence root is
admitted.

Earlier successful reports at `dea82dd5`, `7458646b` and `a86542c4` are
retained as historical evidence at their respective paths and were not
overwritten.

The operator approved validator revision
`8caeb8b83024cba3c8aa320d8d5d882085f54150` on 2026-12-03 for the documented
five-case scope, including the synthetic translated-geometry case, and approved
the phase-specific combined maintained-source increase of +2,250 LOC against
`2a1b5b7d` (9,498 maintained LOC). The overall 29,500-LOC repository objective
is unchanged.

## Acceptance workflow

Two commands, in this order:

1. `python3.14 -m unittest discover -s tests` — the development behavioural
   regression suite. It does not run the four-case qualification.
2. One full independent qualification from a clean candidate checkout and a
   distinct, clean, explicitly approved validator checkout (see README). This is
   the only authoritative scientific acceptance run.

## Implemented capabilities

| Capability | Implementation | Qualification scope |
| --- | --- | --- |
| Typed rendering workload | `renderer/workload.h`, `renderer/workload.mm`, `renderer/draw_semantics.h` | One draw against one colour attachment with an explicit attachment initialization mode. Buffers have workload-local identities; indexed and instanced ranges, constant bindings, uniform extents and texture representations are structurally validated. `eu4_workload_validate()` is the common authority; backend admission decides execution. The format is documented in [docs/workload.md](workload.md). |
| Context, submission, readback | `renderer/adapter_gl.mm`, `renderer/adapter_metal.mm` | One implementation shared by development replay, the trusted hosts and the direct-native control; qualification compiles it from the validator revision. |
| Development replay | `validation/host.mm` (one source, one backend per build) | The development hosts are the trusted hosts, so there is one execution path; the OpenGL host always runs the trusted observer. |
| Direct native input | `tests/direct_workload.mm` | Builds the typed workload in memory without the serialized loader, exercises the native validator's structural controls on shallow copies, and must render the same bytes as the serialized execution of the same fixture. |
| Faithful OpenGL execution | `renderer/gl/backend.c` | The selected draws below. Preparation uploads one GL buffer per workload buffer resource and one GL texture per canonical texture resource. Draw and readback take the prepared resources as the execution handle. Admission refuses indexed and instanced draws, integer and instance-rate attributes, consumed constant bindings without an implemented submission path, non-float/non-vector uniforms, compressed or floating-point sampled textures, non-seeded attachments and seed images whose origin it cannot represent. |
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/backend.h`, `renderer/metal/shaders.metal` | The reconstructed Sprite program and supplied translated programs resolve into one typed program description and one pipeline, resource-preparation and draw path; colour-only, single-sample, non-indexed. The description carries the original shader identities, one record per required attribute (name, captured location and width), an optional Sprite-only constant binding and an optional single sampler from captured units 0–15. Admission checks those against the workload, attributes are grouped by captured buffer identity and effective stride, and each captured buffer is uploaded once. Metal reflection distinguishes implicit vertex-fetch bindings from explicit shader arguments, verifies required constant extents and the fragment texture's dimensionality, element type, array length, depth and access mode, and the compiled vertex function's active attribute types are checked against the admitted interface. The Sprite interface remains float3/float2 at locations 0/1, one `MapSampler` on unit 0 and a 96-byte constant prefix; its recorded cull assumption is scoped to that path only. Seed images accept RGBA8/BGRA8 in either row origin. |
| Bounded shader translation | `tools/shader_translate.py` | GLSL 1.20 subset (scalar or `vec2`/`vec3`/`vec4` attributes and varyings, one `gl_FragColor`, one `sampler2D` on a captured unit, no preprocessor transformation) validated as original GLSL 1.20 and then compiled through glslang and SPIRV-Cross. Captured attribute locations and widths, one program-wide varying assignment, captured sampler units, a collision-free fragment-output name and the OpenGL-to-Metal clip-depth conversion are preserved. Coordinate/orientation built-ins and derivative operations are refused. Sampled units are limited to the Metal sampler domain 0–15. It writes a separate derived artifact and never amends the workload. Synthetic exact OpenGL–Metal comparison in development only; **not independently qualified**. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/` | The four mandatory cases, confined compilation and execution, retained observations. |
| Static Ghidra research | `tools/research.py`, `tools/ghidra/QueryProgram.java` | Read-only on-demand queries against the persistent project for the pinned executable: exact symbol/RVA resolution, function identity and body ranges, decompilation, disassembly, callers, callees, static address inspection, xrefs and P-code. Ghidra records imported-program identity, not every database byte. |

## Development observations of this revision

These are development differentials produced by the behavioural suite; they are
not independent qualification and carry no aggregate verdict. The semantic
reference is the reconstructed OpenGL execution of the same workload.

| Control | Result |
| --- | --- |
| generic translated `tiny-gl` program | exact OpenGL–Metal, including the two-attribute varying interface |
| changed original fragment source with a comment-separated expression | exact; correct token separation and a collision-free output name both observable |
| asymmetric geometry with two varying streams declared in different order | exact; at least three distinct colours |
| OpenGL `z = -0.5` vertex | exact; only the translated clip-space conversion makes Metal admit it |
| two distinct vertex-buffer views | exact |
| four seed layouts/origins (RGBA8/BGRA8 × lower/upper) | exact against the canonical reference, including a partially painted target |
| 2 × 2 sampled texture at captured unit 3 | exact expected image; each texel forms one uniform 2 × 2 quadrant; incompatible element type and missing captured sampler state refused |
| split and interleaved vertex layouts | one GL reference; both Metal layouts exact and byte-identical |
| cross-supplied program artifacts | refused before execution |
| tampered MSL digest or attribute linkage | refused before execution |
| compiled function reading an unprepared buffer | refused by pipeline reflection |
| explicit shader buffer at a prepared vertex index | refused as an explicit argument |
| unsupported texture element type at a valid index | refused by pipeline reflection |
| translated sampler unit 16 | refused by translator admission |
| duplicate Python resource identity | refused by the shared Python resource reader |
| translated program with the recorded cull assumption | refused; the exception is Sprite-only |

The authenticated Sprite workload remains the only Metal workload with original
EU4 authority. Its recorded 1 930 176-pixel exactness was established at
`4ac42452`; the same-revision self-test reconciliation described above also
reported exact, but that is not independent qualification.

## Scientific results of the qualified revision

| Case | Evidence tier | Result |
| --- | --- | --- |
| synthetic OpenGL draw | synthetic fixture | exact, 0 / 16 pixels differ |
| authentic selected OpenGL draw | original-eu4 | exact, 0 / 482 112 pixels differ, alpha included |
| OpenGL omission control | original-eu4 | seed restored exactly, omission preserves it, omission differs from the observation at exactly the draw's 482 112-pixel contribution, zero submitted draws |
| GL readback agreement | original-eu4 | the candidate's own readback equals the trusted observer's post-draw attachment bytes for normal and omission execution |
| authentic Sprite draw (Metal) | original-eu4 | exact, 0 / 1 930 176 pixels differ, alpha included; contribution 157 254 pixels; two independent executions byte-identical |
| `_GfxSetConstantBuffer` | emulated-original | 414 / 414 rows |

Applicable scope:

- The authentic OpenGL claim covers the observed attachment only (texture 447
  level 0, RGBA8, 864 × 558, no depth or stencil attachment), the recorded legacy
  CGL profile, the recorded macOS build and exactly one submitted draw.
- The Metal claim covers the seeded isolated Sprite draw on the captured
  pre-draw image; it is not live-frame equivalence.
- The engine-function claim is emulated-original, not 414 native EU4
  executions; the historical capture-time reference validator was not
  reimplemented.
- The reconstructed initial colour keeps its recorded RGBA8 byte order; the
  historical candidate compared against a red/blue-swapped copy of the
  reference instead. Rendered colours are identical and the original
  observation identity is preserved.

## Representable, validated, not yet executed

These are valid common-contract inputs. A backend that cannot execute one
returns `EU4_UNSUPPORTED` with a reason; none is approximated or silently
ignored.

| Capability | Representation | Current execution |
| --- | --- | --- |
| Indexed draws | 8/16/32-bit indices, byte offset, signed base vertex, effective range validated once | Both backends refuse until their submission path exists |
| Instanced draws | `instance_count`, divisors, instance-rate attribute extents | Both backends refuse |
| Integer attributes | `integer` flag and GL integer types | Both backends refuse |
| Compressed BC3 / RGBA16F sampled textures | Levels, block/row extents and payload sizes validated | Both backends refuse |
| Clear and existing attachment initialization | Explicit finite clear values, or initialization intent with no CPU bytes | Both backends refuse; `existing` has no resource identity yet and must later reuse the actual backend resource, never a CPU round trip |
| Non-float and matrix uniforms | Scalar family, rows, columns, elements and one extent calculation; matrices are float-only with at least two rows | OpenGL refuses at admission; Metal consumes no individual uniform inputs |
| Multiple vertex streams | Per-attribute buffer identities and strides | OpenGL and Metal both support; Metal uploads each captured buffer resource once and binds a layout per effective stride |
| Multiple constant bindings | Stage-scoped binding array | Metal refuses beyond the reconstructed Sprite binding |

## Static research acceptance

Executed 2026-12-01 at research revision
`0f3bdcd05821b5519fd425f98b03e03e9993411b` against the persistent `-dsh`
project replica, with `GHIDRA_INSTALL=/Users/fabian/ghidra_12.2_PUBLIC` and the
pinned [docs/knowledge/target.json](knowledge/target.json). The project was
opened with `-noanalysis -readOnly`; EU4 was not launched and the executable was
not modified.

| Check | Result |
| --- | --- |
| Resolve `_GfxSetConstantBuffer` by name and RVA | `present`, both `0x15ec36a` |
| Function inspection | body `[0x15ec36a,0x15ec3b5)`, ABI hypothesis returned |
| Disassembly | 21 instructions exactly tile the pinned window |
| Instruction-window digest | `8e5f94bf…32943`, matches `target.json` |
| Decompilation | `success`, 570 characters |
| Callers | 39 distinct functions and 62 direct call sites; RVA set equals the retained census |
| Callees of `_GfxDraw` | 11, including `_glDrawArrays` |
| `_GfxDraw` disassembly | 106 instructions; 50/50/6 pages concatenate exactly |
| Static address at entry | instruction start, initialized `static_image`; first 16 bytes `554889e5…4141` match the window |
| Interior address `0x15ec36c` | containing instruction starts at `0x15ec36b` |
| Cross-references to entry | 64 references, including 62 code calls from 39 callers |
| P-code at entry | 3 operations with address space, offset and size |
| Ambiguous function `Render` | `ambiguous`, `match_count` 33, no operation payload |
| Nonexistent function | `absent`, no match payload |
| Unmapped address `0x1000000000` | `unmapped`, no fabricated value |
| Program identity | SHA-256 `b3d38876…141d`, image base `0x100000000`, program `eu4`, Ghidra `12.2` |
| Project integrity | before/after content digests; no added, removed or changed files |

Retained observations:
`$EU4_EVIDENCE_ROOT/research/0f3bdcd05821b5519fd425f98b03e03e9993411b/` —
19 `query.json` records plus `summary.json`
(SHA-256 `307e722a593eb85da0156beb1d185fab7fe33f191a43099f15d0c7516e33a8f5`).
The summary carries the SHA-256 of every retained query artifact. The metadata
recording is `$EU4_EVIDENCE_ROOT/original/ghidra_project.json`
(SHA-256 `266fdf32159273e19fd5c5b1ece7734b0c620fe53d32bcd6b0c4ff62715fb578`).

The on-demand Ghidra query returns 39 distinct calling functions and 62 direct
internal call sites, matching the
[caller census](knowledge/functions/_GfxSetConstantBuffer/caller-census.md)
(39 distinct functions across 62 direct internal call sites); the RVA sets were
compared and are equal. This does not establish completeness for indirect calls
or equivalence of tail-transfer analysis.

Limitations: decompiled C and recovered prototypes are Ghidra hypotheses, not
original source; Ghidra's recorded digest does not authenticate every database
byte; the caller and callee sets omit indirect control flow; and static
inspection cannot recover pointers populated at runtime. The decompiled
`_GfxSetConstantBuffer` body agrees with the reviewed contract (21 instructions,
three writes relative to `*RDI`, `R9D == -1` length path).

The trusted source closure is unchanged by these research-only corrections.
The independent qualification recorded above at `6e619893` remains
authoritative for that closure; only the research acceptance was repeated at
`0f3bdcd0`.

## Backend-specific refusals

Refused with a precise unsupported result, never approximated:

- sRGB targets, polygon offset, alpha test, logic operations, depth and stencil
  testing in the Metal backend
- culling in the Metal backend: no culling is implemented, so an enabled cull
  state is refused unless the workload is one for which rendering with culling
  disabled reproduces its captured observation exactly; the original cull mode
  remains unknown
- seed images whose declared layout or origin a backend cannot represent
- scissor rectangles outside the Metal target domain (negative or clipped GL
  scissor state remains valid input)
- GL_CLAMP, sampled-texture settings the Metal backend ignores, constant blocks
  shorter than the reconstructed program's 96-byte prefix
- translated GLSL outside the documented subset, including any preprocessor
  transformation, uniform declaration, sampling builtin outside `texture2D` or
  multiple fragment outputs
- translated sampler declarations that do not match captured sampler names and
  units, translated programs supplied with captured state they do not consume
  or omitting state they require, more than one sampled texture, or any
  individual uniform binding

## Known limitations

- Translated Metal execution requires captured GL render state; a workload
  without it is refused rather than defaulted. The identity-bound reconstructed
  Sprite program keeps its separately qualified fixed contract, whose capture
  predates the GL-only extras.
- The trusted observer records raw context-local GL object names for resource observations; qualification replaces them with canonical sharing labels (zero explicit as unbound) before exact comparison, so native labels never become semantic identities. The trusted observer and the candidate backend share an address space. The
  worker fence and the distinct validator checkout establish practical
  independence, not protection against arbitrary malicious code.
- For this pinned isolated Sprite workload, rendering with culling disabled
  reproduces the captured reference exactly. The original cull mode remains
  unknown. Equivalence is not established for changed geometry or state. The
  workload records this assumption explicitly and the qualification report
  repeats it as one descriptive field.
- The OpenGL backend's depth and stencil seeds are the captured clear values,
  not arbitrary pre-draw contents; non-uniform observations remain unsupported.
- Prepared backend resources are associated with the validated workload object
  that produced them. Callers must keep that workload immutable until release;
  preparation is not yet split into independently reusable attachments,
  geometry, textures and pipelines.
- Attachment contents can be seeded, cleared or reused from an existing backend
  resource in the contract, but only the seeded form is executed.
- Multi-operation workloads, resource-lifetime reuse and externally owned render
  targets are not implemented.
- Translated shader execution has no independently qualified case. The exact
  synthetic OpenGL–Metal comparisons above are development observations, not
  qualification. A successful translation or Metal compilation is not evidence
  of semantic equivalence.
- The translator is bounded: multiple render targets, vertex-stage sampling,
  individual uniforms, matrices, cube/array textures, geometry and compute
  stages and unknown engine macros are refused rather than approximated.
- Transformed sampled-texture row orientation is not reconstructed. The current
  translated sampled-texture control uses an orientation-independent texture;
  the Sprite path keeps its qualified behaviour.
- The general shader translator, native capture, live engine adapters,
  multi-frame replay, profiling and native DSH integration are not implemented.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Static Ghidra research | implemented for the read-only query scope above; corpus export, custom databases, graph analysis and whole-program decompilation remain unimplemented |
| General shader translation | bounded subset implemented and exactly compared in development; general translation and independent qualification not established |
| Multi-operation rendering and resource lifetimes | not implemented |
| Complete menu-frame replay | not implemented |
| Native observation and capture | not implemented (requires operator authorisation) |
| Live engine adapters over this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Native DSH integration and autonomous sessions | not implemented |

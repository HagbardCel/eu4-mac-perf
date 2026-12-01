# Status

## Qualified revision

| Record | Value |
| --- | --- |
| Candidate commit | `329b45ff3271e2d2fc143a43eeec9d61254b3eec` |
| Validator commit | `329b45ff3271e2d2fc143a43eeec9d61254b3eec`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/final-acceptance-329b45ff/qualification.json` |
| Verdict | `pass`, all four mandatory cases `exact` |

The report retains the per-case build recipes, candidate source digests,
compiler and SDK identities, executable digests, evidence and import-record
identities and the native observations that were compared, so the result can be
reviewed without re-running it.

The qualified source closure is the candidate `ALLOWLIST` **plus** the trusted
validator implementation: the workload contract and loader
(`renderer/workload.h`, `renderer/workload.mm`), the native adapter headers and
implementations (`renderer/adapter*.h`, `renderer/adapter_*.mm`), the trusted
observer (`validation/gl_observer.c`), the validator implementation in
`validation/`, and `tools/compare.py` with `tools/evidence.py`. The approved
validator commit identifies these sources; a change to any of them requires
requalification exactly as a change to candidate rendering code does. Documentation-only commits leave the closure
byte-identical; any change to it requires a new run and a new row here.

The pass recorded above applies to commit `329b45ff`. This revision changes the
Metal backend, adds a candidate source (`renderer/metal/program.h`) to the
qualification allowlist and adds the derived-program artifact path, so it has
not been requalified and the recorded pass does not apply to it. An independent
requalification of the preserved four mandatory cases requires a validator
revision that materializes `renderer/metal/program.h`; that validator change is
owned by the trusted-validation workstream. No independent qualification result is claimed
for this revision. A same-revision self-test reconciliation executed all four
mandatory cases and reported `exact` for each (synthetic 16 / 16 pixels,
offscreen 482 112 / 482 112, Sprite 1 930 176 / 1 930 176 with contribution
157 254, function 414 / 414 rows); a self-test never yields an aggregate pass
and is not independent qualification.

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
| Typed rendering workload | `renderer/workload.h`, `renderer/workload.mm` | One non-indexed, single-instance draw against one colour attachment. `eu4_workload_validate()` is the authoritative contract for both serialized and directly constructed state; the format is documented in [docs/workload.md](workload.md). |
| Context, submission, readback | `renderer/adapter_gl.mm`, `renderer/adapter_metal.mm` | One implementation shared by development replay, the trusted hosts and the direct-native control; qualification compiles it from the validator revision. |
| Development replay | `validation/host.mm` (one source, one backend per build) | The development hosts are the trusted hosts, so there is one execution path; the OpenGL host always runs the trusted observer. |
| Direct native input | `tests/direct_workload.mm` | Builds the typed workload in memory without the serialized loader, exercises the native validator's refusal paths on shallow copies, and must render the same bytes as the serialized execution of the same fixture. |
| Faithful OpenGL execution | `renderer/gl/backend.c` | The selected draws below. Refuses instancing, indexed draws, float or compressed texture layouts, and seed images whose origin it cannot represent. |
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/program.h`, `renderer/metal/shaders.metal` | The reconstructed Sprite program and supplied translated programs resolve into one typed program description and one pipeline, resource-preparation and draw path; colour-only, single-sample, non-indexed. Attributes are grouped by distinct backing view and effective stride, with the program's constant binding reserved. The Sprite contract is explicit: attribute locations 0 and 1, one `MapSampler` sampler on unit 0, one single-level texture on unit 0, and its 96-byte constant prefix at buffer 1. A translated program's bindings come from its artifact. Captured uniforms, samplers, textures or constants the program does not consume are refused. Seed images accept RGBA8/BGRA8 in either row origin. |
| Bounded shader translation | `tools/shader_translate.py` | GLSL 1.20 subset (scalar or `vec2`/`vec3`/`vec4` attributes and varyings, one `gl_FragColor`, one `sampler2D` on a captured unit, no preprocessor transformation) through glslang and SPIRV-Cross. Captured attribute locations, one program-wide varying assignment, captured sampler units and the OpenGL-to-Metal clip-depth conversion are preserved. It writes a separate artifact and never amends the workload. Synthetic exact OpenGL–Metal comparison in development only; **not independently qualified**. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/` | The four mandatory cases, confined compilation and execution, retained observations. |

## Development observations of this revision

These are development differentials produced by the behavioural suite; they are
not independent qualification and carry no aggregate verdict. The semantic
reference is the reconstructed OpenGL execution of the same workload.

| Control | Result |
| --- | --- |
| generic translated `tiny-gl` program | exact, 0 / 64 bytes differ (OpenGL–Metal) |
| changed original fragment source | exact after translation; output changes to the changed program |
| asymmetric geometry with one varying | exact; at least three distinct colours |
| OpenGL `z = -0.5` vertex | exact; only the translated clip-space conversion makes Metal admit it |
| two distinct vertex-buffer views | exact |
| four seed layouts/origins (RGBA8/BGRA8 × lower/upper) | all four Metal results identical; lower-left results exact against OpenGL |
| one symmetric sampled texture | exact |
| broken translated varying location | observable changes or execution is refused |
| incompatible or malformed program artifacts | refused, never silently executed |

The authenticated Sprite workload remains the only Metal workload with original
EU4 authority. Its recorded 1 930 176-pixel exactness was established at
`329b45ff`; the same-revision self-test reconciliation described above also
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

## Supported and unsupported behaviour

Refused with a precise unsupported result, never approximated:

- indexed draws and instancing (their accessed vertex ranges are not validated)
- compressed and floating-point texture levels
- depth or stencil attachments without their captured clear values
- culling in the Metal backend: no culling is implemented, so an enabled cull
  state is refused unless the workload carries the recorded diagnostic
  assumption that rendering with culling disabled reproduces its captured
  observation exactly; the original cull mode remains unknown and rendering
  never selects behaviour by workload identity
- sRGB targets, polygon offset, alpha test, logic operations, depth and stencil
  testing in the Metal backend
- duplicate texture units, duplicate mipmap levels, duplicate or empty binding
  names, and a sampler sharing a uniform's name (authoritative workload validation)
- seed images whose declared layout or origin a backend cannot represent
- scissor rectangles outside the Metal target domain
- GL_CLAMP, sampled-texture settings the Metal backend ignores, constant blocks
  shorter than the reconstructed program's 96-byte prefix
- translated GLSL outside the documented subset, including any preprocessor
  transformation, uniform declaration, sampling builtin outside `texture2D` or
  multiple fragment outputs
- translated sampler declarations that do not match the captured sampler names
  and units, and translated programs supplied together with captured state they
  do not consume or that omits state they require
- translated programs that declare more than one sampled texture, or any
  individual uniform binding

## Known limitations

- The trusted observer and the candidate backend share an address space. The
  worker fence and the distinct validator checkout establish practical
  independence, not protection against arbitrary malicious code.
- For this pinned isolated Sprite workload, rendering with culling disabled
  reproduces the captured reference exactly. The original cull mode remains
  unknown. Equivalence is not established for changed geometry or state. The
  workload records this assumption explicitly and the qualification report
  repeats it as one descriptive field.
- The OpenGL backend's depth and stencil seeds are the captured clear values,
  not arbitrary pre-draw contents; non-uniform observations remain unsupported.
- Multi-operation workloads, resource-lifetime reuse and externally owned render
  targets are not implemented.
- Translated shader execution has no independently qualified case. The exact
  synthetic OpenGL–Metal comparisons below are development observations, not
  qualification. A successful translation or Metal compilation is not evidence
  of semantic equivalence.
- The translator is bounded: multiple render targets, vertex-stage sampling,
  individual uniforms, matrices, cube/array textures, geometry and compute
  stages and unknown engine macros are refused rather than approximated.
- Transformed sampled-texture row orientation is not reconstructed. The current
  translated sampled-texture control uses an orientation-independent texture;
  the Sprite path keeps its qualified behaviour.
- The shader translator is bounded, not general; native capture, live engine
  adapters, multi-frame replay, profiling and native DSH integration are not
  implemented.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Ghidra / offline RE tooling | not implemented |
| General shader translation | bounded subset implemented and exactly compared in development; general translation and independent qualification not established |
| Multi-operation rendering and resource lifetimes | not implemented |
| Complete menu-frame replay | not implemented |
| Native observation and capture | not implemented (requires operator authorisation) |
| Live engine adapters over this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Native DSH integration and autonomous sessions | not implemented |

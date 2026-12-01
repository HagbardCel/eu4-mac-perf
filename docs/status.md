# Status

## Qualified revision

| Record | Value |
| --- | --- |
| Candidate commit | `4ac424529d0e6c9e33fea4d84d81a458c5714807` |
| Validator commit | `4ac424529d0e6c9e33fea4d84d81a458c5714807`, clean, distinct checkout |
| Report | `$EU4_EVIDENCE_ROOT/qualification/workload-contract-4ac4245/qualification.json` |
| Verdict | `pass`, all four mandatory cases `exact` |

The report retains the per-case build recipes, candidate source digests,
compiler and SDK identities, executable digests, evidence and import-record
identities and the native observations that were compared, so the result can be
reviewed without re-running it.

The qualified source closure is the candidate `ALLOWLIST` **plus** the trusted
validator implementation: the workload contract, loader and shared draw
semantics (`renderer/workload.h`, `renderer/workload.mm`,
`renderer/draw_semantics.h`), the native adapter headers and implementations
(`renderer/adapter*.h`, `renderer/adapter_*.mm`), the trusted observer
(`validation/gl_observer.mm`) with the shared observation and serialisation it
compiles (`tools/capture/gl_observation.c`, `tools/capture/gl_observation.h`,
`tools/capture/gl_serialize.mm`, `tools/capture/gl_serialize.h`), the validator
implementation in `validation/`, and `tools/compare.py` with
`tools/evidence.py`. The approved validator commit
identifies these sources; a change to any of them requires requalification
exactly as a change to candidate rendering code does. Documentation-only commits
leave the closure byte-identical; any change to it requires a new run and a new
row here.

> **Requalification required.** The native observation was generalized to
> construct the canonical workload state, so the trusted closure changed. The
> row above remains authoritative for the B.1 revision only; this change needs a
> new full four-case qualification from an approved validator revision before
> merge.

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
| Metal execution | `renderer/metal/backend.mm`, `renderer/metal/shaders.metal` | The reconstructed Sprite program only; colour-only, single-sample, non-indexed, one interleaved stride-20 vertex stream matching the shader's float3/float2 interface, one sampled texture, one sampler binding named `MapSampler` on unit 0, and one constant binding of exactly 96 consumed bytes. Admission refuses multisample targets and any target format other than RGBA8, validates the fixed float3/float2 stride-20 interface, and builds its vertex descriptor once. |
| Reconstructed engine function | `renderer/engine/gfx_set_constant_buffer.*` | `_GfxSetConstantBuffer` at RVA `0x15ec36a`, window `[0x15ec36a,0x15ec3b5)`, against the frozen 414-row emulated-original corpus. |
| Comparison | `tools/compare.py` | Exact, layout- and origin-normalising, alpha preserving. No tolerance. |
| Independent qualification | `validation/` | The four mandatory cases, confined compilation and execution, retained observations. |
| Native single-draw observation | `tools/capture/gl_observation.c`, `tools/capture/gl_serialize.mm` | Constructs the canonical typed workload from the effective GL state immediately before submission and retains the complete supported raster state, program sources, float-vector uniforms, sampler state, 2D RGBA8 texture level 0 and buffer-backed attributes. Shared by qualification and capture; a pre-existing, draw-induced or observation-induced GL error fails the observation. |
| Original-process interception | `tools/capture/gl_interpose.mm` | One `glDrawArrays` import, one bounded selected transaction from a prepared request, process-wide one-shot claim, exactly-once forwarding, restoration of every GL value it modifies, executable and library identity, and an acquisition report bound to the request digest. Exercised only by an injected x86-64 synthetic fixture. |
| Capture preparation and verification | `tools/capture.py` | Bounded request, executable and library digests, fresh output admission, and completeness verification derived from the observed resources. Raw acquisition only; no launcher and no qualification verdict. |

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
| Multiple vertex streams | Per-attribute buffer identities and strides | OpenGL supports; Metal refuses beyond one interleaved stream |
| Multiple constant bindings | Stage-scoped binding array | Metal refuses beyond the reconstructed Sprite binding |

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

## Known limitations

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
- Observation consumes pending GL errors through `glGetError()`. A pre-existing
  error, an error produced by the observed draw, and an observation-induced error
  all invalidate the record; universal transparency is not claimed.
- Native capture requires the recorded legacy CGL profile and is limited to one
  non-indexed `glDrawArrays` of triangles, strips or fans, filled polygons, one
  texture-backed single-sample RGBA8 colour attachment at level 0 without depth
  or stencil, 2D RGBA8 sampled textures at level 0 with default border colour,
  float-vector uniforms, buffer-backed float attributes and default pixel
  transfer scale/bias. Enabled clip planes, polygon smoothing or stippling,
  constant vertex attributes, integer attributes, instanced divisors,
  sampler-object overrides, non-float uniforms, mipmapped sampling, constant
  blend factors and any other unsupported attachment or target are refused with
  a precise reason.
- One retained `Eu4Texture` describes each sampled native texture object, with
  one binding per used unit and one sampler name per shader-visible binding;
  aliases across units therefore remain visible in the acquisition record.
- The retained continuity witness includes the context witness, framebuffer and
  buffer selections, and the attachment object identity, type, level, format,
  extent, sample count, depth/stencil presence and completeness. It is compared
  inside one transaction only, not across processes.
- The maintained interceptor has been exercised only through an injected
  x86-64 synthetic fixture. Its original-process caller identity, its
  applicability to the pinned EU4 executable and any authentic original
  acquisition using it are **not established**. No EU4 launch or capture was
  performed.
- A raw capture directory is an acquisition artifact, not a workload and not
  admitted evidence. Materialisation, publication, full-frame, indexed/instanced,
  depth/stencil payload and asynchronous capture remain unimplemented.
- The general shader translator, live engine adapters, multi-frame replay,
  profiling and native DSH integration are not implemented.

## Outstanding functionality

| Capability | State |
| --- | --- |
| Ghidra / offline RE tooling | not implemented |
| General shader translation | not implemented |
| Multi-operation rendering and resource lifetimes | not implemented |
| Complete menu-frame replay | not implemented |
| Native single-draw observation and interception | implemented and exercised through an injected x86-64 synthetic fixture; original-EU4 capture not established |
| Full-frame acquisition, workload materialisation, live engine capture | not implemented |
| Live engine adapters over this workload contract | not implemented |
| Profiling and performance work | not implemented |
| Native DSH integration and autonomous sessions | not implemented |

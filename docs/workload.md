# Serialized workload format

A workload is the typed rendering input for one colour attachment. It exists
only to transport state between an acquisition step and the typed interface in
`renderer/workload.h`; backends never read this format. The canonical form
declares persistent resource tables and an ordered operation array; a workload
that draws once is a one-operation workload. The earlier single-draw shape is
retained only as frozen historical input. `tools/workload_view.prepare()` is the
sole conversion boundary: it writes one canonical artifact into a writable
directory, shares the immutable payloads, and records the source digest and
converter revision. The native loader admits only the canonical form and refuses
a historical document directly.

```
<input-dir>/
├── workload.json
└── payload files
```

Every byte payload is a blob, declared once in `resources` with its identity.
Blob paths are relative to `<input-dir>`, may not be absolute, may not traverse
out of the directory, and may not resolve outside it through symlinks.

`attributes`, `uniforms`, `textures` and `samplers` are required JSON arrays; an
empty collection is `[]`, never a missing or wrongly typed field. Each decoder
enforces this at its own boundary. The same
cross-field rules apply to a workload constructed directly in memory, where the
producer must supply backing storage for every byte view it declares and keep it
alive for the execution. A failed load returns a released, zeroed workload.

`format_version` must be `1`. New capabilities are additive: the frozen
qualified inputs remain byte-identical.

## target

| Field | Meaning |
| --- | --- |
| `width`, `height` | Colour attachment extent in pixels: positive, and within the signed GL dimension domain. |
| `internal_format` | GL internal format of the attachment; a seeded attachment currently requires RGBA8. RGB8 attachments are executed when their captured payload is supplied as RGBA8 rows (the acquisition readback encoding). |
| `samples` | Normalized sample count: `1` means a single-sample target. |
| `depth_bits`, `stencil_bits` | Attachment precision; `0` means absent. |
| `color_bits` | `[r, g, b, a]` precision. |
| `srgb` | Declares whether the attachment stores sRGB-encoded colour. It must agree with `internal_format` (`SRGB8_ALPHA8` ⇔ true); framebuffer conversion remains separate render state. |
| `initialization` | `seed` (default), `clear` or `existing`. |
| `color_texture` | Ordered form only: the texture resource that provides the colour attachment's storage. |

Configuration (extent, format, precision) is separate from initialization:

| Mode | Required initialization data | Forbidden |
| --- | --- | --- |
| `seed` | `initial_color` `{blob, layout, origin}`, exactly `width × height × 4` bytes. `layout` is `RGBA8` or `BGRA8`, `origin` is `lower_left` or `top_left`. | `clear_color` |
| `clear` | `clear_color` `[r, g, b, a]`, all finite. | `initial_color` |
| `existing` | None. The attachment must resolve to an existing backend-owned resource. | `initial_color`, `clear_color`, `initial_depth`, `initial_stencil` |

`initial_depth` is required whenever `depth_bits > 0` and the attachment is not
`existing`, and must be in `[0, 1]`. `initial_stencil` is required in the same
cases and must be `0..255`. Initialization supplied without a corresponding
attachment is rejected. Missing observations are never interpreted as zeroes.

`clear` is explicit initialization: the backend establishes the declared
colour value independently of any preceding write mask, scissor or
colour-space state. A recorded clear is a different operation and reproduces
the captured clear state; the two are never interchanged.

`existing` is represented but not executed: tracking which pixels a preceding
operation actually covered would require subresource-initialization state that
this phase does not maintain. The OpenGL backend refuses it in both forms; a
target must be completely seeded or completely cleared. External attachments
supplied by a live context remain a later resource-lifecycle step.

`color_texture` makes the target's storage the named texture resource, so a
render-target texture and a sampled texture are one native object. A
target-backed texture declares no uploaded levels: its level 0 extent and format
are the target's, its contents come from initialization and subsequent
operations, and exactly one target must own it. Sampling it during a draw to
the same target is a feedback alias and is refused.

## resources and buffers

```json
{"id": "vertex-buffer", "blob": "blobs/vertex.bin", "bytes": 120, "sha256": "…"}
```

`id` is unique and is what descriptors reference. `bytes` and `sha256` are
verified when the file is read. Integer fields must be JSON numbers: boolean
values are rejected wherever an integer is required.

A resource referenced by an attribute `buffer` or a draw `index_buffer` becomes
an entry in the workload's canonical buffer table. Repeated references to one
declared identity resolve to one buffer index; two declared identities remain
distinct even when their payloads are identical. The table is local to this
workload, not a GPU name, engine pointer or persistent identifier.

## program

```json
{
  "vertex":   {"source": "shader-vertex"},
  "fragment": {"source": "shader-pixel"},
  "constants": {"blob": "constants", "binding": 1, "consumed_bytes": 96}
}
```

`vertex.source` and `fragment.source` name resources holding the original GLSL
source bytes. Their SHA-256 identities are derived from those bytes and select a
reconstructed backend implementation; an admitted program must carry identities
matching its sources.

`constants` is optional. It is either one binding object (the frozen form) or an
array of bindings. Every binding has `blob`, `binding`, `consumed_bytes` and an
optional `stages` mask (`1` vertex, `2` fragment). `stages == 0` records imported
evidence whose stage scope was not observed; backends must not treat it as an
arbitrary stage choice. Bindings may share a numeric index only when their stage
scopes are disjoint. The OpenGL backend refuses any binding with a nonempty
consumed prefix because constant-block submission is not reconstructed; the
Metal Sprite program requires exactly one binding at index 1 consuming exactly
96 bytes.

## attributes

```json
{"location": 0, "name": "in_POSITION", "enabled": true, "components": 3,
 "gl_type": 5126, "normalized": false, "integer": false,
 "stride": 20, "offset": 0, "divisor": 0, "buffer": "vertex-buffer"}
```

One entry per captured vertex attribute. `buffer` names a declared resource; a
disabled attribute may omit it, in which case it reads nothing. A disabled
attribute that the shader consumes may instead carry
`"constant_value": [r, g, b, a]`; it is a generic vertex-attribute value, not an
array, and the backend applies it with `glVertexAttrib4f`. A constant record has
`enabled: false`, a name, a location, a component count and no buffer. Supplying
both a constant value and a buffer, or marking it enabled, is invalid. An `integer`
attribute must declare an integer component type (signed/unsigned byte, short
or int); `GL_FLOAT` and the other floating-point types are contradictory with
integer submission. `normalized` requires an integer component type and cannot
be combined with `integer` (integer submission and normalized conversion are
different semantics). The accessed
byte range is `offset + a_max × stride + components × typeWidth`, where `a_max`
is the last vertex index for ordinary attributes and
`floor((instance_count − 1) / divisor)` for instance-rate attributes. The final
element does not require a complete trailing stride.

## uniforms

```json
{"name": "COLOR", "type": "float", "components": 4, "elements": 1,
 "buffer": "uniform-color"}
```

`type` is `float`, `int`, `uint` or `bool`. `components` is the legacy vector
width and means one column; matrices use explicit `rows` and `columns` (each
`1..4`, and only `float` with at least two rows). Supplying `components`
together with `rows`/`columns`, or supplying only one of the matrix dimensions,
is invalid. `elements` is the array length. The payload length must equal
`rows × columns × elements × 4`; scalar families are stored in 4-byte units
(float IEEE-754, int/uint two's complement, bool 0 or 1), and matrix payloads
are column-major, as GLSL and GL uniform submission expect. Descriptor names
must be nonempty and NUL-terminated within their fixed-size arrays, unique
within their collection, and a sampler may not reuse a uniform's name. The
OpenGL backend reflects each linked program's active uniform interface once
during preparation: name, native location, type and active array extent. Every
draw must supply exactly that interface with matching float width, array extent
and sampler kind; partial arrays, incompatible widths, unexpected names and
ambiguous `Name`/`Name[0]` aliases are refused. Newly represented int, uint,
bool and matrix forms remain refused until they submit natively.

## textures, bindings and samplers

```json
{
  "textures": [{"id": "image", "target": 3553, "base_level": 0, "max_level": 1000,
                "levels": [{"level": 0, "width": 1235, "height": 175,
                            "internal_format": 32856, "layout": "BGRA8", "compressed": false,
                            "row_stride": 4940, "data": "texture-payload"}]}],
  "texture_bindings": [{"unit": 0, "texture": "image",
                        "sampler": {"min_filter": 9729, "mag_filter": 9729,
                                    "wrap_s": 33071, "wrap_t": 33071,
                                    "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0,
                                      "max_lod": 1000.0, "lod_bias": 0.0,
                                      "compare_mode": 0, "compare_func": 515, "anisotropy": 1.0}}}]
}
```

Texture IDs identify image resources. Multiple units can reference one ID,
and distinct IDs can reference the same payload. Each unit appears once.
Presence of the nested `gl_sampler` group records capture of the additional GL
parameters. Frozen version 1 manifests without `texture_bindings` still load.
Each legacy texture entry supplies a distinct resource and its own unit
binding, with base/max levels in its legacy `gl_sampler` group.

`target` must be `3553` (`GL_TEXTURE_2D`) or `34067` (`GL_TEXTURE_CUBE_MAP`). A
cube resource declares six faces per level:

```json
{"level": 0, "width": 2, "height": 2, "internal_format": 32856,
 "layout": "RGBA8", "compressed": false, "row_stride": 8,
 "faces": [{"face": 0, "data": "cube-face-0"}, "...", {"face": 5, "data": "cube-face-5"}]}
```

Each face names a declared resource and all six faces must be present; cube
levels must be square. The binding, sampler state and uniform interface use the
texture's target; a target-backed attachment remains 2D-only. Both backends
admit 2D and cube texture targets structurally. The OpenGL backend executes cube
resources; the Metal backend creates `MTLTextureTypeCube` and admits cube
sampling with captured LOD limits. Structural admission is separate from the
demonstrated rendering scope.

Supported structural representations are uncompressed RGBA8, RGBA16F and BC3
(DXT5):

| Internal format | Declared payload layout | Row extent | Payload |
| --- | --- | --- | --- |
| RGBA8 / sRGB8_ALPHA8 | `RGBA8` or `BGRA8` | `width × 4` | `row_stride × height` |
| RGBA16F | `RGBA16F` (four ordered IEEE binary16 components) | `width × 8` | `row_stride × height` |
| BC3 / DXT5 | no uncompressed channel interpretation | `16 × ceil(width / 4)` | `row_stride × ceil(height / 4)` |

The declared payload layout must agree with the internal format; the internal
format alone does not establish the upload encoding. The compression flag must
agree with the format. Level identities are unique within a resource.

Metal maps the admitted layouts to `MTLPixelFormatRGBA8Unorm`,
`BGRA8Unorm`, `RGBA16Float` or `BC3_RGBA` and `MTLTextureType2D` or
`MTLTextureTypeCube`. Its upload path requires a row stride of at least the
tight row extent, fully backed level payloads (six square backed faces for
cubes), block-aligned BC3 levels and BC3 device support; it refuses unsupported
formats, layouts, extents, mip chains and unbacked payloads before native
preparation. The OpenGL backend executes RGBA8, BGRA8 and RGBA16F upload/sampling
and uploads BC3 natively without decompression. The corrected BC3 diagnostic and
its bounded conclusion are in
[compressed textures](knowledge/renderer/compressed_textures.md). These are
structural admission rules, not a claim that every admitted combination is
covered by demonstrated rendering or mandatory qualification.

The base level must exist for every sampled texture, and a target-backed
texture requires levels `0..0`. A mipmapped minification filter requires the
levels from the base level through `min(deepest, max_level - base_level)`, each
with its expected extent and the base level's internal format. Missing or
contradictory levels are refused; generated mipmaps are never substituted for
unavailable original bytes.

```json
"samplers": [{"name": "MapSampler", "unit": 0}]
```

Each sampler binding names an active sampler uniform and a bound texture unit.

## state

Required by every backend:

| Field | Notes |
| --- | --- |
| `blend` | `{enabled, src_rgb, dst_rgb, src_alpha, dst_alpha, eq_rgb, eq_alpha}`, GL enums. |
| `color_mask` | `[r, g, b, a]` as `0`/`1`. |
| `depth` | `{test, func, write}`. |
| `stencil` | `{test}`. |
| `cull` | `{enabled}`, plus the optional `effect_unobserved`. |
| `scissor` | `{enabled, box}`, original GL coordinates; a negative origin is valid GL state, a negative width or height is not. |
| `viewport` | `[x, y, width, height]`, lower-left. |
| `gl_state` | Optional GL-only restore extras (see below). |

`gl_state` holds the state only the OpenGL backend restores: `polygon`,
`alpha_test`, `dither`, `multisample`, `framebuffer_srgb`, `logic_op`, plus
`cull.mode`, `cull.front`, `depth.near`, `depth.far` and `stencil`'s
`func`/`ref`/`value_mask`/`write_mask`/`fail`/`zfail`/`zpass`. A workload without
it is still a complete description of the portable state; the OpenGL backend
refuses it instead of applying defaults.

`cull.effect_unobserved` may only be set when the capture recorded culling as
enabled but never recorded its mode, and a qualified reference established that
rendering with culling disabled reproduces the captured image exactly. The
original mode stays unknown; the record is a scoped diagnostic assumption about
one independently qualified workload and establishes nothing about changed
geometry or state. Rendering never selects behaviour by workload identity. A
backend without culling refuses an enabled cull state unless it is recorded.

A backend may clip or refuse a scissor rectangle it cannot represent (Metal
refuses rectangles outside its target); the original GL state remains valid.

## Reconstructed Metal binding contract

The single reconstructed Sprite program consumes exactly one sampler binding
named `MapSampler` on texture unit 0, a texture on unit 0 with one mip level,
and its constant block at buffer index 1 consuming exactly 96 bytes. Additional or conflicting named bindings cannot be consumed by that
program and are refused rather than ignored; the backend rejects them instead of
performing shader reflection.

A derived executable implementation is deliberately not part of this format.
The workload records captured original state only; translated MSL is a
candidate executable artifact with its own directory and identity, passed to
the native adapter separately. The artifact is always the program index
described below, including a one-program index for a one-draw workload. There
is no standalone replay form.

A translated program's binding requirements are carried by its artifact, never
inferred from declaration order. In the supported subset it consumes the
captured vertex attributes at their captured locations, zero or more
`sampler2D` bindings resolved by captured sampler name and texture unit, and
ordinary floating-point scalar/vector uniforms and one-dimensional float arrays
packed into one derived buffer. A workload that supplies any capture the
program does not consume, or omits one it requires, is refused rather than
having extra state silently ignored. Sampler bindings must close exactly in
both directions: every translated sampler name/unit needs its captured sampler
and texture binding, and every captured sampler and texture binding must be
consumed by the program.

Ordinary uniforms are packed into one deterministic derived buffer: members are
ordered by canonical name and each element occupies one 16-byte slot. A
non-array member has `array_length == 0`, occupies one slot and starts at
`16 × Σ max(1, array_length)` over the preceding members. Captured payload
bytes are copied element by element into the leading `components × 4` bytes of
each slot; the remaining bytes are zero. The derived block is bound at Metal
buffer index 30 in every consuming stage. Only `float`, `vec2`, `vec3` and
`vec4` declarations and literal one-dimensional arrays of those types are
supported; the capture contract bounds one array at 512 elements, and a uniform
declared in both stages must have the same type and extent. Matrix, integer and
boolean declarations remain outside the translated subset. Uniform values are
resource payload, not executable metadata: changing them never requires
retranslating the program.

The captured active interface is the authority for which declared uniforms
exist in the original executable. A captured array name is either the canonical
identifier or its terminal `[0]` alias; both normalize to one binding, and two
records that normalize to one name are refused. The original declaration
establishes whether the uniform is an array; an explicit `[0]` alias for a
scalar declaration is refused. A declared ordinary uniform that the captured
active interface omits is inactive in the original program. It is preserved as
an external uniform block at binding 29, outside the derived executable
description and without any prepared buffer. The compiler establishes whether
the executable consumes it: if the generated entry interface binds that block,
translation is refused, and native Metal reflection independently refuses the
unexpected explicit argument. No captured value is fabricated for an inactive
uniform.

A member's derived stage mask contains a stage bit only when that stage
declares the uniform and references its identifier outside the recognized
interface declarations. A stage with no required member emits no uniform block.
Original declaration linkage, type and extent agreement are still validated for
every declaration.

## Bounded shader translation

`tools/shader_translate.py` translates one original GLSL 1.20 program to Metal
Shading Language through glslang and SPIRV-Cross. The original bytes are
retained and hashed unchanged; the original stage is validated as GLSL 1.20 and
then preprocessed by glslang (`glslangValidator -E`), and every later scan and
rewrite operates on that effective source. The original program was compiled by
the Apple OpenGL implementation; glslang is a different compiler. Exact
rendering of the captured workloads demonstrates equivalence for those
programs, not universal preprocessor equivalence. External includes and any
extension other than the recorded `GL_ARB_shader_texture_lod` environment are
refused before either compiler invocation, with conservative handling of line
splices and comments. It rewrites only these
constructs:

| Original construct   | Effective compiler input                       |
| -------------------- | ---------------------------------------------- |
| `#version 120`       | `#version 450`                                 |
| `#extension GL_ARB_shader_texture_lod` | removed; GLSL 450 core spelling is used |
| Compiler line markers | removed                                        |
| Vertex `attribute`   | `layout(location = <captured>) in`             |
| Vertex `varying`     | `layout(location = <program-wide>) out`        |
| Fragment `varying`   | `layout(location = <program-wide>) in`         |
| `gl_FragColor`       | `layout(location = 0) out vec4 <collision-free name>` |
| Sampled texture      | `layout(binding = <captured unit>) uniform sampler2D` |
| Ordinary float uniform or array | `layout(offset = <cumulative slot>)` member of one program-wide `layout(std140, binding = 30)` block |
| Inactive declared ordinary uniform | external block at binding 29, outside the executable interface |
| Legacy `texture2D`/`texture2DLod`/`texture2DProj`/`texture2DGrad`/`textureCube` spellings | the GLSL 450 operation with the same arguments; a target-backed `texture2D` read is wrapped in one generated `eu4_target_uv` helper |

Attribute locations are the captured `attributes` locations, never declaration
order; sparse locations stay sparse. Varying locations are one deterministic
program-wide assignment applied to both stages, and a fragment input without a
matching vertex output of the same type is refused before compilation. Captured
sampler units are preserved exactly, including non-contiguous units, instead of
being compressed into declaration order.

The subset admits scalar and `vec2`/`vec3`/`vec4` attributes and varyings,
ordinary `float`/`vec2`/`vec3`/`vec4` uniforms and literal one-dimensional
float arrays, one `gl_FragColor` output, one or more `sampler2D` bindings on
captured units, and self-contained preprocessing: macro definition and
expansion, conditional compilation, and the recorded
`GL_ARB_shader_texture_lod` extension. External includes and external shader
files, command-line macro definitions, any other extension, any other
preprocessor directive surviving preprocessing, and unsupported original GLSL
versions are refused. The original extension environment is used for original
validation and preprocessing; the effective program does not preserve a
different branch. Any other uniform declaration (matrix, integer or boolean),
stage-interface form, sampling builtin or output is refused with the construct
named, as is any coordinate- or orientation-dependent built-in
(`gl_FragCoord`, `gl_FrontFacing` and similar) or derivative operation
(`dFdx`/`dFdy`/`fwidth`) whose translation semantics have not been established.
Image operations outside the admitted implicit-LOD 2D sample are refused from
the generated SPIR-V instruction stream, so an operation in unreachable helper
code that the compiler eliminates is not mistaken for executable behaviour.
Refusal is deliberate: silently selecting a different preprocessor branch or
substituting `NO_SHADER_TEXTURE_LOD` would not translate the original program.

OpenGL clip space is `[-w, w]` in depth while Metal's is `[0, w]`. The
translator applies that conversion once to the generated vertex executable. It
is not applied to the already qualified manually reconstructed Sprite program.

Translated execution also requires captured GL render state; a workload without
it is refused rather than defaulting the unobserved properties. The OpenGL
execution path admits one active scalar/vector float input per captured
attribute and refuses active matrix or array inputs, whose additional occupied
locations the submission model does not represent.

## Derived program artifact

The translator writes one fresh artifact directory and does not copy or amend
the workload:

```json
{
  "format_version": 2,
  "attributes": {"in_POSITION": {"location": 0, "components": 2}},
  "varyings": {},
  "samplers": [{"name": "First", "unit": 3}, {"name": "Second", "unit": 7}],
  "uniforms": {
    "binding": 30,
    "members": [
      {"name": "Alpha", "components": 1, "stages": 2, "offset": 0,
       "array_length": 0},
      {"name": "Tint", "components": 3, "stages": 3, "offset": 16,
       "array_length": 0},
      {"name": "Palette", "components": 4, "stages": 2, "offset": 32,
       "array_length": 9}
    ]
  },
  "constants": null,
  "fragment_output": {"name": "eu4_fragColor", "location": 0},
  "stages": {
    "vertex":   {"source": "vertex.metal", "entry_point": "vertex_main",
                 "original_sha256": "...", "preprocessed_sha256": "...",
                 "effective_sha256": "...", "spirv_sha256": "...",
                 "msl_sha256": "...", ...},
    "fragment": {"source": "fragment.metal", "entry_point": "fragment_main", ...}
  },
  "tools": {"glslangValidator": {"path": "...", "sha256": "...", "version": "..."},
            "spirv-cross": {"path": "...", "sha256": "...", "version": "..."}},
  "commands": [...]
}
```

The translator writes an index at `program.json`; each entry names one
per-program executable description:

```json
{"format_version": 1,
 "programs": [{"program": 0, "artifact": "program-0/program.json"},
              {"program": 1, "artifact": "program-1/program.json"}]}
```

`program` is the canonical program-table index; the optional human-readable
identity is not used for association. Each used program is translated once from
the executable interface shared by every draw that references it. Different
ordinary-uniform values, texture resource indices and buffer contents do not
trigger retranslation. A draw that changes the captured name-to-unit or
attribute linkage in a way the derived interface cannot express is refused.
The adapter admits each constituent artifact through the existing single-program
path and verifies its index and original shader identities. A missing entry
leaves that program to the reconstructed-Sprite selection, which is admitted
only when the original identities match exactly; a duplicate, out-of-range,
escaping or otherwise unexpected entry is refused.

Each `program-N/program.json` is both the executable description and the
translation report for that program.
Each stage retains the original and preprocessed source, effective compiler
input, GLSL, SPIR-V and MSL identities; the validated original sources are also
written as `original.vert` and `original.frag`. `attributes` is the authoritative
named attribute record set (location and width); `constants` is `null` for the
supported translated subset; `samplers` contains zero or more captured name/unit
bindings, each unit being the Metal texture and sampler index in the Metal
sampler domain 0–15; `uniforms` is `null`/absent when the program has no ordinary
uniforms, otherwise it declares the derived buffer binding and one member record
per uniform (name, component width, stage mask, offset and array length, with
zero for a non-array). `format_version` must be `2`; the new fields are additive. A sampler record that
samples a render-target-backed texture carries `"flip_v": true`; the derived
fragment stage introduces one generated helper (`eu4_target_uv`) and passes the
coordinate expression to it once. The field is absent (or false) for an uploaded
texture, whose original row orientation is already the sampling convention. A
target-backed program that samples indirectly through a helper parameter or
with additional arguments is refused. The backend validates the declared
orientation against the actual texture binding before GPU allocation.

Admission verifies the format version, each stage's original identity against
the validated workload, the generated MSL digest against the bytes read, the
entry points, the named attribute linkage and widths, the sampler table (unique
names and units in the Metal domain), that a decoded member table cannot exceed
the validated workload's uniform count, and the derived uniform layout (one
16-byte slot per element in deterministic name order, cumulative offsets,
nonempty names, widths 1–4, a nonzero valid stage mask, an array length bound of
512, and the fixed Metal buffer index 30). A
supplied translated program cannot declare the reconstructed constant block.
Native file admission rejects absolute and traversing paths, refuses a terminal
symlink or non-regular file, requires the resolved file to remain inside the
admitted directory, checks the declared extent from metadata and the actual
loaded extent, and verifies the digest before retaining the bytes. The backend
additionally verifies the typed description's identities and linkage against
the workload. It then verifies the compiled vertex function's active attributes
and, through Metal pipeline reflection, distinguishes implicit vertex-fetch
bindings from explicit shader arguments, checks the required constant extent,
checks every uniform block a stage actually requires (member name, offset,
width, stage scope and ordered padding), and checks every declared sampler's
texture type, element type, array length, depth and read access in both
directions. Every stage in the derived uniform-stage union must provide its
reflected block; a stage with no required member must not. A uniform member's
reflected element type, array length and 16-byte stride must agree with the
derived array extent and component width.

The reflected uniform extent must be read-only, nonzero, within the prepared
buffer and large enough for every member that stage requires. Compiler-generated
holes are admitted only in the concrete representation emitted by the supported
SPIRV-Cross toolchain: a byte array named `_m<N>_pad` with unit stride, entirely
inside a gap between admitted members. Any other unexpected reflected member is
refused, as is padding that overlaps an admitted value or exceeds the buffer.
The two stages may report different struct sizes because they declare different
members of the program-wide layout.

The native adapter converts this artifact into typed program data and passes it
to the Metal backend; the backend never reads the artifact, the workload
directory or a compiler. Replay passes it explicitly with `--program`:

```
python3.14 -m tools.shader_translate --input <workload-input-dir> --out <fresh-artifact-dir>
python3.14 -m tools.replay --backend metal --input <workload-input-dir> \
  --program <artifact-dir>/program.json --out <fresh-output-dir>
```

The `--program` argument identifies the ordered program index (a one-program
index for a one-draw workload). There is no standalone replay artifact and no
second replay interface for ordered workloads.

The artifact is candidate-produced data. It is not evidence, and it does not
amend the immutable workload or protected references. Qualification scope and
current results are recorded in [docs/status.md](status.md).

## Execution observations

`tools.replay --observe <operation>:<target>` (repeatable) asks the native
adapter to retain one target after the named operation. The adapter reads it
through the same readback path as the final result and writes
`observations.json`:

```json
{"format_version": 1, "execution": "completed",
 "observations": [{"operation": 5, "target": 0, "width": 1728, "height": 1117,
                   "layout": "BGRA8", "origin": "lower_left",
                   "sha256": "…", "file": "observation-….bgra"}]}
```

Observation files are content-addressed; the manifest keeps every
operation/target boundary. A selected readback does not change subsequent
rendering. The trusted observer's state observation is limited to the selected
operations; a non-selected draw is forwarded without observation. The exact
ordered comparator (`tools.compare.compare_observations`) treats a missing
observation as incomplete, detects duplicates and unexpected identities, and
reports the earliest observed divergence together with the contiguous verified
prefix and any unobserved intervals. The comparator requires a nonempty
reference schedule and a completed candidate execution; a missing or invalid
observation is an evidence gap, never an exact comparison, and a sparse
schedule cannot claim a verified prefix over unobserved operations. The
OpenGL adapter implements selected readback; the Metal adapter encodes ordered
texture-to-buffer blits on its single prepared command buffer. Metal
observation records use a top-left origin.

## draw

```json
{"mode": 5, "first": 0, "count": 4, "indexed": false,
 "base_vertex": 0, "instance_count": 1}
```

An indexed draw additionally requires `index_type` (`5121`, `5123` or `5125`),
`index_buffer` and `index_offset`:

```json
{"mode": 4, "first": 0, "count": 6, "indexed": true,
 "index_type": 5123, "index_buffer": "index-buffer", "index_offset": 2,
 "base_vertex": 4, "instance_count": 1}
```

For a non-indexed draw no index binding may be present and `base_vertex` must be
zero. `count` and `instance_count` must fit the signed 32-bit GL count domain, and
`index_offset` is a 32-bit byte offset in both the native and serialized
representations.
For an indexed draw the index view must fit its resource, every effective index
(`index + base_vertex`) must be nonnegative and within the signed 32-bit vertex
domain, and the draw's accessed vertex range is validated once against every
enabled attribute. The index-view bounds and effective-range calculation have
one authority in `renderer/draw_semantics.h`. Zero-count draws, primitive
restart and base-instance semantics are not represented.

The OpenGL backend submits indexed and non-indexed draws and refuses instanced
draws, nonzero divisors and a nonzero base vertex (the trusted observer does not
establish that native submission entry point). Metal submits indexed draws for
`GL_UNSIGNED_SHORT` and `GL_UNSIGNED_INT` index types using the persistent index
buffer and the recorded byte offset, subject to Metal alignment. Instancing,
`GL_UNSIGNED_BYTE` indices and nonzero base vertices remain explicitly refused.

## ordered workloads

An ordered workload declares shared resource tables and an operation array.
The same decoders parse each descriptor; the operations only reference them.

```json
{
  "format_version": 1,
  "resources": [{"id": "verts", "blob": "blobs/verts.bin", "bytes": 120, "sha256": "…"}],
  "textures": [{"id": "surface", "target": 3553, "base_level": 0, "max_level": 0, "levels": []}],
  "programs": [{"id": "fill", "vertex": {"source": "shader-vertex"},
                "fragment": {"source": "shader-pixel"}}],
  "targets": [{"id": "scene", "width": 4, "height": 4, "internal_format": 32856,
               "samples": 1, "srgb": false, "depth_bits": 0, "stencil_bits": 0,
               "color_bits": [8, 8, 8, 8], "initialization": "seed",
               "initial_color": {"blob": "seed", "layout": "BGRA8",
                                 "origin": "lower_left"},
               "color_texture": "surface"}],
  "operations": [{"kind": "draw", "target": "scene", "program": "fill",
                  "state": {"…": "the same state object as the single form"},
                  "draw": {"mode": 4, "first": 0, "count": 3, "indexed": false,
                           "base_vertex": 0, "instance_count": 1},
                  "attributes": ["…"], "uniforms": [], "samplers": [],
                  "texture_bindings": []}],
  "output": "scene"
}
```

`operations` is the canonical execution table. A frozen document without it is
converted by `tools/workload_view.prepare()` before native loading: it
constructs one deterministic target, program and draw operation, moves the
draw-local descriptors to that operation, normalizes combined texture/binding
records, and the canonical result is validated through the same path as any
other ordered document. Every target-backed texture is owned by exactly one target and
declares no levels. `output` names the attachment the adapter reads back.

| `kind` | Fields | Execution |
| --- | --- | --- |
| `draw` | `target`, `program`, `state`, `draw`, `attributes`, `uniforms`, `samplers`, `texture_bindings` | Restores the complete captured state, binds the persistent resources and submits exactly one draw. |
| `clear` | `target`, `mask`, `color`, `depth`, `stencil`, `state` | Binds the target, restores the captured clear state and issues the recorded `glClear` mask. |
| `buffer_update` | `buffer`, `offset`, `data` | Replaces bytes inside the declared allocation without allocating a new identity. Metal encodes a GPU-ordered blit from prepared immutable source bytes; an update that Metal's blit alignment cannot represent is refused never rounded. |
| `texture_update` | `texture`, `level`, `data` | Replaces one declared uncompressed 2-D level's tight rows inside the existing texture object. Target-backed textures, compressed levels and undeclared levels are refused. |
| `buffer_destroy` / `buffer_recreate` | `buffer`; `buffer`, `data` | Ends an identity, then creates a new generation with new contents. Recreation requires a destroyed identity and a nonempty payload. |
| `texture_destroy` / `texture_recreate` | `texture`; `texture`, `data` | Ends a sampled texture identity, then creates a new generation. Recreation is admitted only for single-level uncompressed 2-D storage; target-backed storage cannot be destroyed or recreated. |

`mask` is the GL clear bit set (`16384` colour, `256` depth, `1024` stencil); a
bit without a corresponding attachment is invalid. The `copy` (framebuffer-transfer) operation name is refused by the loader: it is
not part of the typed contract. `texture_update` is admitted for a whole-level
uncompressed 2-D update and executed by both backends.

Both backends execute ordered workloads. The Metal backend prepares persistent
native buffers, textures, targets and compiled programs once, assigns compact
vertex-buffer slots per draw, prepares one pipeline per distinct configuration,
then encodes operations in order. It
initializes a target exactly once before its first use, loads and stores existing
attachment contents for ordinary draws, samples a target-backed texture through
the same native texture object, and refuses a sampled attachment that aliases
the draw target. Metal target formats are BGRA8 render targets and
RGBA8/BGRA8, RGBA16F or BC3 sampled textures; a later mip level with a different
payload layout is refused. Metal admits only 32-bit depth declarations and
requires captured depth/stencil state. Metal omission is restricted to one action whose only operation is a seeded
draw to the output target; multi-operation and clear-initialized omission are
refused. The
OpenGL backend remains the reference implementation and retains its broader
depth/omission domain.

Temporal validation follows operation order. It tracks effective index bytes
(so a later indexed draw is checked against the buffer contents effective at
that operation) and feedback aliases between a sampled resource and the
attachment being written. Updates must lie inside the declared allocation, and
the original initial payload is never mutated: a mutable scratch copy exists
only for buffers that an update actually changes.

## Validation and backend admission

`eu4_workload_validate()` is the common authority for pointer and reference
validity, buffer extents, draw ranges, bindings, attachment initialization and
payload extents. It returns `EU4_UNSUPPORTED` only when a represented format's
byte layout cannot be established.

Each backend has one admission function that decides whether a valid operation
is executable by that backend. It runs before any GPU object is allocated;
refusals are `EU4_UNSUPPORTED`. Compilation, linking and driver failures during
execution are `EU4_EXECUTION_ERROR`.

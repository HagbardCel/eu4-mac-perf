# Serialized workload format

A workload is the typed rendering input for one colour attachment. It exists
only to transport state between an acquisition step and the typed interface in
`renderer/workload.h`; backends never read this format. The single-draw form
below names one draw; the ordered form (later in this document) composes the
same descriptors into persistent resource tables and an ordered operation
array.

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
| `internal_format` | GL internal format of the attachment; a seeded attachment currently requires RGBA8. |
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
disabled attribute may omit it, in which case it reads nothing. An `integer`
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

`target` must be `3553` (`GL_TEXTURE_2D`); no other target is represented.
Supported structural representations are uncompressed RGBA8, RGBA16F and BC3
(DXT5):

| Internal format | Declared payload layout | Row extent | Payload |
| --- | --- | --- | --- |
| RGBA8 / sRGB8_ALPHA8 | `RGBA8` or `BGRA8` | `width × 4` | `row_stride × height` |
| RGBA16F | `RGBA16F` (four ordered IEEE binary16 components) | `width × 8` | `row_stride × height` |
| BC3 / DXT5 | no uncompressed channel interpretation | `16 × ceil(width / 4)` | `row_stride × ceil(height / 4)` |

The declared payload layout must agree with the internal format; the internal
format alone does not establish the upload encoding. The compression flag must
agree with the format. Level identities are unique within a resource. The
OpenGL backend executes RGBA8, BGRA8 and RGBA16F upload/sampling and uploads BC3
natively without decompression; Metal continues to execute only its admitted
RGBA8 scope. The corrected BC3 diagnostic and its bounded conclusion are in
[compressed textures](knowledge/renderer/compressed_textures.md).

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
the native adapter separately.

A translated program's binding requirements are carried by its artifact, never
inferred from declaration order. In the supported subset it consumes the
captured vertex attributes at their captured locations, zero or more
`sampler2D` bindings resolved by captured sampler name and texture unit, and
ordinary floating-point scalar/vector uniforms packed into one derived buffer.
A workload that supplies any capture the program does not consume, or omits
one it requires, is refused rather than having extra state silently ignored.
Sampler bindings must close exactly in both directions: every translated
sampler name/unit needs its captured sampler and texture binding, and every
captured sampler and texture binding must be consumed by the program.

Ordinary uniforms are packed into one deterministic derived buffer:
uniforms are ordered by name, each occupies a 16-byte slot, and member `i`
starts at offset `16 × i`. Captured payload bytes are copied into the leading
`components × 4` bytes of the slot; the remaining bytes are zero. The derived
block is bound at Metal buffer index 30 in every consuming stage. Only
`float`, `vec2`, `vec3` and `vec4` declarations in either stage are supported,
and a uniform declared in both stages must have the same type; one captured
value then serves both stages. Matrix, integer, boolean and array uniforms
remain outside the translated subset. Uniform values are resource payload, not
executable metadata: changing them never requires retranslating the program.

A member's derived stage mask contains a stage bit only when that stage both
declares the uniform and references its identifier outside the recognized
interface declarations. This is a deliberately conservative source-level check
for the bounded subset, not compiler liveness analysis: a reference in
unreachable code still requires the binding, and refusal is preferred to
weakening reflected-interface admission. A stage with no required member emits
no uniform block. Original declaration linkage and type agreement are still
validated for every declaration, including one that is not referenced.

## Bounded shader translation

`tools/shader_translate.py` translates one original GLSL 1.20 program to Metal
Shading Language through glslang and SPIRV-Cross. It rewrites only these
constructs:

| Original construct   | Effective compiler input                       |
| -------------------- | ---------------------------------------------- |
| `#version 120`       | `#version 450`                                 |
| Vertex `attribute`   | `layout(location = <captured>) in`             |
| Vertex `varying`     | `layout(location = <program-wide>) out`        |
| Fragment `varying`   | `layout(location = <program-wide>) in`         |
| `gl_FragColor`       | `layout(location = 0) out vec4 <collision-free name>` |
| Sampled texture      | `layout(binding = <captured unit>) uniform sampler2D` |
| Ordinary float uniform | `layout(offset = <16-byte slot>)` member of one program-wide `layout(std140, binding = 30)` block |
| `texture2D`          | `texture`                                      |

Attribute locations are the captured `attributes` locations, never declaration
order; sparse locations stay sparse. Varying locations are one deterministic
program-wide assignment applied to both stages, and a fragment input without a
matching vertex output of the same type is refused before compilation. Captured
sampler units are preserved exactly, including non-contiguous units, instead of
being compressed into declaration order.

Before rewriting, the original source is validated as GLSL 1.20 with the same
compiler. The subset admits scalar and `vec2`/`vec3`/`vec4` attributes and
varyings, ordinary `float`/`vec2`/`vec3`/`vec4` uniforms, one `gl_FragColor`
output, one or more `sampler2D` bindings on captured units, and no preprocessor
transformation. Any other preprocessor directive, uniform declaration (matrix,
integer, boolean or array), stage-interface form, sampling builtin or output is
refused with the construct named, as is any coordinate- or
orientation-dependent built-in (`gl_FragCoord`, `gl_FrontFacing` and similar)
or derivative operation (`dFdx`/`dFdy`/`fwidth`) whose translation semantics
have not been established. Refusal is deliberate: silently selecting a
different preprocessor branch would not translate the original program.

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
  "format_version": 1,
  "attributes": {"in_POSITION": {"location": 0, "components": 2}},
  "varyings": {},
  "samplers": [{"name": "First", "unit": 3}, {"name": "Second", "unit": 7}],
  "uniforms": {
    "binding": 30,
    "members": [
      {"name": "Alpha", "components": 1, "stages": 2, "offset": 0},
      {"name": "Tint", "components": 3, "stages": 3, "offset": 16}
    ]
  },
  "constants": null,
  "fragment_output": {"name": "eu4_fragColor", "location": 0},
  "stages": {
    "vertex":   {"source": "vertex.metal", "entry_point": "vertex_main",
                 "original_sha256": "...", "effective_sha256": "...",
                 "spirv_sha256": "...", "msl_sha256": "...", ...},
    "fragment": {"source": "fragment.metal", "entry_point": "fragment_main", ...}
  },
  "tools": {"glslangValidator": {"path": "...", "sha256": "...", "version": "..."},
            "spirv-cross": {"path": "...", "sha256": "...", "version": "..."}},
  "commands": [...]
}
```

`program.json` is both the executable description and the translation report.
Each stage retains the original source, effective compiler input, GLSL, SPIR-V
and MSL identities; the validated original sources are also written as
`original.vert` and `original.frag`. `attributes` is the authoritative named
attribute record set (location and width); `constants` is `null` for the
supported translated subset; `samplers` contains zero or more captured
name/unit bindings, each unit being the Metal texture and sampler index in the
Metal sampler domain 0–15; `uniforms` is `null`/absent when the program has no
ordinary uniforms, otherwise it declares the derived buffer binding and one
member record per uniform (name, component width, stage mask and offset).
`format_version` must be `1`; the new fields are additive.

Admission verifies the format version, each stage's original identity against
the validated workload, the generated MSL digest against the bytes read, the
entry points, the named attribute linkage and widths, the sampler table (unique
names and units in the Metal domain), that a decoded member table cannot exceed
the validated workload's uniform count, and the derived uniform layout (one
16-byte slot per member in deterministic name order, nonempty names, widths
1–4, a nonzero valid stage mask, and the fixed Metal buffer index 30). A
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
reflected block; a stage with no required member must not.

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

The artifact is candidate-produced data. It is not evidence, and it does not
amend the immutable workload or protected references. Qualification scope and
current results are recorded in [docs/status.md](status.md).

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
establish that native submission entry point). Metal refuses indexed draws and
keeps its other admission limits.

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

`operations` selects the ordered form; a document without it keeps the frozen
single-draw form byte-identically. Every target-backed texture is owned by
exactly one target and declares no levels. `output` names the attachment the
adapter reads back.

| `kind` | Fields | Execution |
| --- | --- | --- |
| `draw` | `target`, `program`, `state`, `draw`, `attributes`, `uniforms`, `samplers`, `texture_bindings` | Restores the complete captured state, binds the persistent resources and submits exactly one draw. |
| `clear` | `target`, `mask`, `color`, `depth`, `stencil`, `state` | Binds the target, restores the captured clear state and issues the recorded `glClear` mask. |
| `buffer_update` | `buffer`, `offset`, `data` | Replaces bytes inside the declared allocation without allocating a new identity. |

`mask` is the GL clear bit set (`16384` colour, `256` depth, `1024` stencil); a
bit without a corresponding attachment is invalid. The operation names
`texture_update` and `copy` are refused by the loader: no currently admitted
canonical workload exercises their semantics, and they are not part of the typed
contract.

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

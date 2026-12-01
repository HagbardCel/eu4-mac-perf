# Serialized workload format

A workload is the typed rendering input for exactly one draw operation against
one colour attachment. It exists only to transport state between an acquisition
step and the typed interface in `renderer/workload.h`; backends never read this
format.

```
<input-dir>/
├── workload.json
└── blobs/<files>
```

Every byte payload is a blob, declared once in `resources` with its identity.
Blob paths are relative to `<input-dir>`, may not be absolute, may not traverse
out of the directory, and may not resolve outside it through symlinks.

`attributes`, `uniforms`, `textures` and `samplers` are required JSON arrays; an
empty collection is `[]`, never a missing or wrongly typed field. The same
cross-field rules apply to a workload constructed directly in memory, where the
producer must supply backing storage for every byte view it declares and keep it
alive for the execution.

`format_version` must be `1`.

## target

| Field | Meaning |
| --- | --- |
| `width`, `height` | Colour attachment extent in pixels: positive, and within the signed GL dimension domain. |
| `internal_format` | GL internal format of the attachment; only `32856` (RGBA8) is accepted. |
| `samples` | Normalized sample count: `1` means a single-sample target. |
| `depth_bits`, `stencil_bits` | Attachment precision; `0` means absent. |
| `color_bits` | `[r, g, b, a]` precision. |
| `srgb` | Whether the attachment is sRGB. |
| `initial_color` | `{blob, layout, origin}`: the authorised pre-draw image, exactly `width × height × 4` bytes with backing storage. `layout` is `RGBA8` or `BGRA8`, `origin` is `lower_left` or `top_left`. Required. |
| `initial_depth` | Depth clear value. Required whenever `depth_bits > 0`; never defaulted. |
| `initial_stencil` | Stencil clear value, `0..255`. Required whenever `stencil_bits > 0`. |

The seed image must be exactly `width × height × 4` bytes. Layout and origin are
independent properties; a backend that cannot represent the declared
combination refuses the workload with a reason.

## resources

```json
{"id": "vertex-buffer", "blob": "blobs/vertex.bin", "bytes": 48, "sha256": "…"}
```

`id` is unique and is what descriptors reference. `bytes` and `sha256` are
verified when the file is read. Integer fields must be JSON numbers: boolean
values are rejected wherever an integer is required.

## program

```json
{
  "vertex":   {"source": "shader-vertex"},
  "fragment": {"source": "shader-pixel"},
  "constants": {"blob": "constants", "binding": 1, "consumed_bytes": 96}
}
```

`vertex.source` and `fragment.source` name resources holding the original GLSL
source bytes. Their SHA-256 identities are derived from those bytes and are what
a backend may use to select a reconstructed implementation; if a directly
constructed workload supplies an identity it must match those bytes.
`constants` is optional and describes a captured engine constant block:
`binding` is the backend binding index, `consumed_bytes` the prefix the program
reads, and it may not exceed the supplied block.

## attributes

```json
{"location": 0, "name": "in_POSITION", "enabled": true, "components": 3,
 "gl_type": 5126, "normalized": false, "integer": false,
 "stride": 20, "offset": 0, "divisor": 0, "buffer": "vertex-buffer"}
```

One entry per captured vertex attribute. `gl_type` is the GL type enum. Integer
attributes and non-zero divisors are refused.

## uniforms

```json
{"name": "COLOR", "type": "float", "components": 4, "elements": 1,
 "buffer": "uniform-color"}
```

Float vector arrays only. The payload length must equal
`components × elements × 4`. Descriptor names must be nonempty and
NUL-terminated within their fixed-size arrays, unique within their collection,
and a sampler may not reuse a uniform's name; duplicate texture units, duplicate
mipmap levels and conflicting bindings are rejected as invalid input.

## textures and samplers

```json
{"unit": 0, "target": 3553, "target_name": "2D",
 "min_filter": 9729, "mag_filter": 9729, "wrap_s": 33071, "wrap_t": 33071,
 "levels": [{"level": 0, "width": 1235, "height": 175,
             "internal_format": 32856, "layout": "BGRA8",
             "compressed": false, "row_stride": 4940, "data": "texture"}],
 "gl_sampler": {"wrap_r": 10497, "min_lod": -1000.0, "max_lod": 1000.0,
                "lod_bias": 0.0, "base_level": 0, "max_level": 1000,
                "compare_mode": 0, "compare_func": 515, "anisotropy": 1.0}}
```

`target` must be `3553` (`GL_TEXTURE_2D`); the serialized loader records the
target and its `target_name` consistency, and the typed validator admits only
the 2D target. `levels` is required, and mipmap-level identifiers must be unique
within one texture. Only uncompressed, 8-bit RGBA levels are accepted, with
`row_stride == width × 4`; float and compressed layouts are refused rather than
guessed. `gl_sampler` carries the GL-only sampler extras and is optional: a
workload without it is complete for a backend whose sampling subset needs only
the filter and wrap modes, and the OpenGL backend refuses it.

```json
"samplers": [{"name": "MapSampler", "unit": 0}]
```

Each sampler binding names an active sampler uniform and a texture unit that has
a texture descriptor.

## state

Required by every backend:

| Field | Notes |
| --- | --- |
| `blend` | `{enabled, src_rgb, dst_rgb, src_alpha, dst_alpha, eq_rgb, eq_alpha}`, GL enums. |
| `color_mask` | `[r, g, b, a]` as `0`/`1`. |
| `depth` | `{test, func, write}`. |
| `stencil` | `{test}`. |
| `cull` | `{enabled}`, plus the optional `effect_unobserved`. |
| `scissor` | `{enabled, box}`. |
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

## Reconstructed Metal binding contract

The single reconstructed Sprite program consumes exactly one sampler binding
named `MapSampler` on texture unit 0, a texture on unit 0 with one mip level,
and its constant block at buffer index 1 with at least the 96-byte prefix it
reads. Additional or conflicting named bindings cannot be consumed by that
program and are refused rather than ignored; the backend rejects them instead of
performing shader reflection.

## draw

```json
{"mode": 5, "first": 0, "count": 4, "indexed": false,
 "base_vertex": 0, "instance_count": 1}
```

`mode` is the GL primitive enum. `indexed` and `instance_count != 1` are refused:
neither operation is implemented and neither accessed vertex range is validated,
so admitting one would render something other than the captured draw.

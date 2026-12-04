# Authentic menu-frame reconstruction (development)

Scope: the retained 326-event title-menu frame
(`$EU4_EVIDENCE_ROOT/original/rendering/menu-frame/`, reference
`ff2f4e2b…`, event stream `47bda04c…`), reconstructed on the updated
`redevelopment` at `11909891` (D2, E2 and F2 integrated) with the x86-64
legacy-CGL OpenGL host. This is a development differential, not independent
qualification, and the full frame is **not admitted** to `workloads/`.

## Normalisation

The one-time converter (`$EU4_EVIDENCE_ROOT/research/g2/menu-frame/convert_menu_frame.py`)
turns the retained event stream into the canonical ordered form. Every source
event has an explicit disposition:

| Source events | Count | Disposition |
| --- | ---: | --- |
| draws | 317 | canonical draw operations |
| initial clears folded into target initialization | 7 | events 0, 7, 9, 10, 12, 286, 288 |
| mid-frame clear | 1 | event 290, an ordered clear; its state group is inherited from the preceding draw because the retained event format does not record clear state |
| clear of a target never used again | 1 | event 8 (framebuffer 1); no admitted consumer |
| buffer updates inferred from changed observed ranges | 13 | ordered `buffer_update` operations; identity is the captured buffer name |
| total operations | 331 | 317 draws + 1 clear + 13 updates |

The five sampled offscreen textures (433, 431, 432, 447, 443) are target-backed
resources with no uploaded levels, so later draws consume the candidate-produced
contents. They are not re-uploaded from captured snapshots. Static 2D textures
and the cube skybox 428 are initial resources at the reconstruction boundary.

## Results

| Observation | Result | Pixels | Max channel error |
| --- | --- | ---: | ---: |
| texture 432 after its producer | exact | 1,930,176 | 0 |
| texture 431 after its producer | exact | 1,930,176 | 0 |
| texture 447 after its producer | exact | 482,112 | 0 |
| texture 443 after its producer | exact | 482,112 | 0 |
| texture 433 after the terrain prepass | divergent | 571,007 | 2 |
| final framebuffer | divergent | 18,603 | 231 |

The four exact offscreen observations establish the ordered execution,
persistent resources, buffer updates, offscreen sampling, constant
vertex-attribute values and cube sampling on authentic input.

The first observed divergence is the terrain prepass texture 433 after operation
5 (the sixth prepass draw): 571,007 pixels differ by at most two channel steps,
with a systematic `-1` bias. Its inputs are the captured 386 (DXT5 decoded
fallback), 370 (`other` internal format, represented as RGBA8) and 369 (RGB8)
textures. The retained event stream does not record the original compressed
blocks or the `other` internal format, so this residual is bounded by the
retained evidence; it is not corrected by a tolerance.

The final frame divergence is **not** explained by 433. The prepass is not
load-bearing for the final image (the historical `UNIFORM0` mutation produced
zero final pixels), and the visible map is produced by the direct terrain draws.
The earliest final-frame divergence is the bloom composite (event 291, operation
275): its two textures, uniform payload, draw state, shader source and vertex
buffer match the capture exactly, so the residual is a shader numerical or
unobserved-state difference. That remains an open scientific gap; no full-frame
exactness is claimed. A controlled variant that treats the final attachment as
sRGB-encoded was falsified: it diverges on 1,927,499 pixels (mean absolute error
51.8), so the final target is linear and the residual is not an sRGB-state
omission.

## Evidence limitations recorded with the conversion

- The retained event state predates the `logic_op`, `framebuffer_srgb` and
  `depth.range` fields. They are pinned to the OpenGL defaults for this scoped
  reconstruction and recorded in the conversion receipt; the original values are
  not established.
- Target depth precision is unobserved. The reconstructed context promotes a
  24-bit request to 32 bits; the workload declares 32 bits to match the obtained
  attachment.
- The retained compressed-texture levels are the decoded RGBA8 fallback; the
  original BC3/DXT3 blocks are absent.
- Textures whose retained internal format is `other` are represented by their
  captured RGBA8 rows. The original internal format is not established.
- The trusted observer now captures cube faces and cube sampler bindings.
  The frame's cube draws were not selected for state observation in the
  development run; the selected Metal observation path is separate and is not
  part of the qualified Metal receipt.

## Composite state check

The trusted observer was run on operation 275, the first bloom composite. Its
observed program, draw, target, textures, texture bindings, samplers, uniforms,
attribute values and render state all match the intended ordered workload state
after trusted canonicalization (the capture's `components` field on a generic
attribute is metadata, not part of the four-float generic value, and is not
compared as state). This establishes that the final-frame divergence is not a
composite binding, uniform, texture, attribute or state mismatch.

The original pre-composite attachment is not retained. It cannot explain the
RGB difference in any case: the composite is a full-screen draw with blending
disabled and writes RGB (the alpha mask is zero), so its RGB output depends
only on its shader inputs and evaluation. The final alpha difference is
inherited from the destination, not produced by the composite. The remaining
owner is therefore the shader evaluation itself or an execution factor not
represented in the captured state (for example a driver-level arithmetic or
precision difference); this is not established. The next diagnostic is a
controlled shader-evaluation differential at a known composite pixel, not a
shader rewrite.

## Consequence

The canonical workload, converter and receipt are retained as **research
diagnostics** under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. No
`workloads/menu-frame` input, reference set or mandatory frame case is admitted
until the full-frame acceptance criteria are met and the predecessors' gates are
satisfied.

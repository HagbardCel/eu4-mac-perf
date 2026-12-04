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

The four exact offscreen observations establish ordered execution, persistent
resources, buffer updates, offscreen sampling and causal producer-consumer
continuity for those boundaries on authentic input. Constant vertex-attribute
values and cube sampling have separate synthetic controls; the four images do
not by themselves establish every underlying operation.

The first observed divergence is the terrain prepass texture 433 after operation
5 (the sixth prepass draw): 571,007 pixels differ by at most two channel steps,
with a systematic `-1` bias. Its inputs are the captured 386 (DXT5 decoded
fallback), 370 (`other` internal format, represented as RGBA8) and 369 (RGB8)
textures. The retained event stream does not record the original compressed
blocks or the `other` internal format, so this residual is bounded by the
retained evidence; it is not corrected by a tolerance.

The final-frame divergence is **not** explained by 433. A new causal mutation
on the reconstructed workload changed the 433 producer's vertex buffer and a
producer uniform: texture 433 changed by 1,706,007 pixels (maximum 184), while
bloom texture 443 after its producer and the final framebuffer were
byte-identical. Texture 433 is therefore not load-bearing for this final image.
This supersedes the earlier historical `UNIFORM0` mutation, which ran on the old
captured-state implementation.

The final `RestoreScene` composite is operation 283 (event 291). Operation 275,
earlier misidentified as the composite, is a bloom prepass. The composite's
descriptor and render state match the intended workload; static texture 442 is
exact by digest and target-backed bloom texture 443 was observed exact after its
producer at operation 281. Changing the preceding clear at operation 282 to
green versus blue left the composite and final framebuffer pixel-identical in
RGB and alpha, so the tested destination perturbation does not explain the
residual. The remaining explanation is the composite shader evaluation or an
unobserved execution factor; no original intermediate composite observation is
retained, so a differential can falsify hypotheses but cannot establish equality
with an unobserved original intermediate value. No full-frame exactness is
claimed. A controlled variant that treats the final attachment as sRGB-encoded
was falsified: it diverges on 1,927,499 pixels (mean absolute error 51.8), so
that sRGB-state hypothesis is not supported for this workload.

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

## Composite state check and dependency diagnostics

The trusted observer was run at two boundaries. Operation 275 is a bloom
prepass; every descriptor field there matches the intended ordered workload
state. Operation 283 is the final `RestoreScene` composite; its program, draw,
target, texture bindings, samplers, uniforms, attribute values and render state
match the intended workload state after canonicalization. The static scene
texture 442 is exact by digest, and the target-backed bloom texture 443 was
independently observed exact after its producer at operation 281. The
target-backed level is current content, not a declared descriptor, so it is
compared through the producer observation rather than as a texture declaration.
The capture's `components` field on a generic attribute is metadata, not part of
the four-float generic value, and is normalized out of the state comparison.
This establishes that the final-frame residual is not explained by a detected
descriptor/state mismatch at the composite.

The composite's destination was then perturbed directly: the retained clear at
operation 282 was set to two very different colours (green and blue), with every
other input unchanged. The clear variants differed across the entire
pre-composite attachment immediately after operation 282 (1,930,176 pixels,
maximum 255). The composite at operation 283 and the final framebuffer at
operation 330 were nevertheless pixel-identical in both runs, for RGB and alpha.
The effective perturbation therefore establishes destination independence for
the admitted state; the unretained original pre-composite attachment is not
needed to explain the RGB residual.

The historical texture-433 claim was repeated on the new causal workload, not
on the old captured-state implementation. Mutating the 433 producer's vertex
input and a producer uniform changed texture 433 by 1,706,007 pixels (maximum
channel error 184). The bloom texture 443 after its producer and the final
framebuffer were byte-identical to the nominal run. Texture 433 is therefore not
load-bearing on this final-frame path.

The remaining explanation is the composite shader evaluation itself or an
execution factor not represented in the captured state (for example a
driver-level arithmetic or precision difference). No original intermediate
composite observation is retained, so a shader-evaluation differential can
falsify candidate hypotheses but cannot establish equality with an unobserved
original intermediate value. That limitation remains explicit.

## Authentic Metal translation inventory

The existing translator was invoked per program over the retained 331-operation
workload (17 programs, 317 draw operations). Five programs (32 operations) were
accepted: `prog-340`, `prog-352`, `prog-22`, `prog-7` and `prog-103`. Twelve
programs (285 operations) were refused:

| Refusal | Programs | Affected draws |
| --- | --- | ---: |
| Target-backed program takes a sampler-typed parameter | `prog-331`, `prog-349`, `prog-358`, `prog-367`, `prog-370` | 256 |
| Vertex stage declares a sampled texture | `prog-310`, `prog-301` | 12 |
| `uniform` declarations outside the supported subset | `prog-316`, `prog-343`, `prog-346` | 7 |
| Captured sampler bindings do not match the shader | `prog-262` | 6 |
| Captured uniform array extent differs | `prog-43` | 4 |

The dominant refusal is the target-backed-sampler restriction in `prog-331`,
which covers 252 of the 317 draws. Successful translation of every program would
still not establish authentic Metal execution: the current Metal backend refuses
constant attributes and cube textures, and the authentic frame uses both. The
retained inventory is `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/translation-inventory.json`.

## Consequence

The canonical workload, converter and receipt are retained as **research
diagnostics** under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. No
`workloads/menu-frame` input, reference set or mandatory frame case is admitted
until the full-frame acceptance criteria are met and the predecessors' gates are
satisfied.

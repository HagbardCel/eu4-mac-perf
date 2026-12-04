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

### Consolidated reproduction

The consolidated workbench reproduced these development results from the retained
canonical workload with the x86-64 legacy-CGL host and the existing observation
schedule (`5:0`, `6:3`, `7:2`, `280:4`, `281:5`, `283:1`, `330:1`). The four
offscreen observations 431, 432, 447 and 443 were exact; texture 433 retained
571,007 mismatched pixels with maximum channel error 2; the final framebuffer
retained 18,603 mismatched pixels with maximum channel error 231. The candidate
payload digests also matched the retained diagnostics for operation 5 target 0,
operation 281 target 5, operation 283 target 1 and operation 330 target 1. This
is regression detection against the previous candidate output, not original-EU4
equivalence and not qualification.

The first observed divergence is the terrain prepass texture 433 after operation
5 (the sixth prepass draw): 571,007 pixels differ by at most two channel steps,
with a systematic `-1` bias. Its inputs are the captured 386 (DXT5 decoded
fallback), 370 (`other` internal format, represented as RGBA8) and 369 (RGB8)
textures. The retained event stream does not record the original compressed
blocks or the `other` internal format, so this residual is bounded by the
retained evidence; it is not corrected by a tolerance.

The final-frame residual is **not** explained by texture 433 or by the composite
destination; the causal mutation and effective destination-perturbation
experiments are recorded in [the composite diagnostics](#composite-state-check-and-dependency-diagnostics)
below. No full-frame exactness is claimed.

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
  development run. The selected Metal observation path is independently
  qualified on the synthetic ordered fixture (see the
  [authoritative G2 receipt](../../status.md#current-integrated-qualification)),
  not on the authentic frame.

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

The translator was invoked per program over the retained 331-operation
workload (17 programs, 317 draw operations). Fifteen programs (310 operations)
were accepted. Sampler-typed function parameters carry a propagated orientation
argument, so a target-backed sampler keeps its orientation through nested calls;
explicit LOD-only sampling, vertex-stage sampling, cube sampling and fragment
derivatives are translated; captured prefix extents for declared uniform arrays
are reconciled after removing functions unreachable from `main`. `prog-310`'s
out-of-prefix accesses are all in unreachable helpers, so it is accepted after
dead-function removal.

Two programs (`prog-262`, `prog-346`; 7 draws) remain refused. They declare a
23-element uniform array while the captured active interface has 19, and a
reachable helper (`GetFoW`) accesses element 22. That is a live access outside
the captured interface, so the translator refuses it instead of truncating or
zero-filling. Resolving it requires a new authentic capture of the active
uniform extent. Fragment `dFdy` is negated once to preserve the OpenGL
window-origin derivative after the clip-space Y fixup; a focused GL/Metal
control establishes the sign.

The former dominant refusal, the target-backed sampler-typed parameter, covered
252 draws and is now translated. Successful translation of every program would
still not establish authentic Metal execution. The retained backend capability
gaps are:

| Backend gap | Authentic-frame impact |
| --- | --- |
| Constant vertex attributes refused | The frame uses captured constant attributes. |
| Cube textures refused | The frame samples the skybox cube. |
| RGB8 color attachments refused | The terrain prepass target is RGB8. |

The retained inventory is `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/translation-inventory.json`.

## Consequence

The canonical workload, converter and receipt are retained as **research
diagnostics** under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. The current
[authoritative G2 receipt](../../status.md#current-integrated-qualification)
qualifies the redevelopment infrastructure and observation mechanism, not this
authentic frame. No `workloads/menu-frame` input, reference set or mandatory
frame case is admitted; the authentic menu frame remains **unqualified** until
its full-frame acceptance criteria are met.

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

## Reconstructed GL results (legacy consolidated replay)

These observations belong to the reconstructed OpenGL backend. The translated
Metal execution of the same complete workload is reported separately below.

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

In the reconstructed GL backend, the first observed divergence is the terrain
prepass texture 433 after operation 5 (the sixth prepass draw): 571,007 pixels
differ by at most two channel steps,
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
  [retained G2 receipt](../../status.md#historical-receipt-index)),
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

Fifteen programs and 310 of the 317 draw operations of the retained menu frame
translate. Two programs (`prog-262`, `prog-346`; seven draws) access uniform
element 22 from a reachable helper against the captured 19-element active
prefix and are refused. A complete active-interface capture is required before
the full frame can be replayable.
Sampler-typed function parameters carry a propagated orientation argument, so a
target-backed sampler keeps its orientation through nested calls; explicit
LOD-only sampling, vertex-stage sampling, cube sampling, fragment derivatives,
captured active uniform-array prefixes, normalized integer and constant vertex
attributes, and default attribute components are represented in the derived
programs.

The uniform-array extent is resolved from the original active interface, not
from a source-level guess. `glGetActiveUniform` reports 19 active elements for a
declared 23-element array. That is authoritative: the linked original
executable does not read the unobserved tail. The derived uniform block keeps
the declared 23 slots so the source interface is preserved, packs the 19
captured elements at their offsets and leaves the unobserved tail zero. The
original executable never reads that tail, so it cannot affect an applicable
output; this is a scoped assumption, not an observed value. A captured extent
larger than the declaration is still refused.

Attribute conversion is reconstructed from the captured vertex-pointer width.
A three-component float pointer feeding a four-component shader input receives
the GL default `w = 1.0`; a two-component short input maps to `Short2`; a
four-component short input to `Short4`; normalized `GL_UNSIGNED_BYTE` maps to
`UChar4Normalized`; a constant attribute is supplied through a constant-step
vertex buffer. A nonzero LOD bias and comparison sampling remain refused.
`dFdy` is negated once to preserve the OpenGL window-origin derivative after
the clip-space Y fixup; focused GL/Metal controls establish the sign.

## Historical complete translated Metal execution (superseded admission)

> **Superseded.** The following result was produced when a captured array prefix
> was zero-filled without proving that the executable stayed inside it. The
> corrected admission refuses `prog-262` and `prog-346`, so the complete frame
> no longer replays. The retained outputs and report are historical diagnostics,
> not a current reconstruction baseline or qualification.

Under that superseded admission, the translated 331-operation workload executed
to completion on both backends.
The translated Metal final frame differs from the original reference in **25
pixels, maximum channel error 1**. The reconstructed GL final frame differs in
18,603 pixels, maximum channel error 231, matching the established legacy
residual. Both executions are development results, not independent
qualification, and no tolerance is introduced.

The observation schedule (`5:0`, `6:3`, `7:2`, `280:4`, `281:5`, `283:1`,
`330:1`) localizes the differential. Textures 431, 432, 447 and 443 are **exact**
on both backends. The first divergence is texture 433 after the terrain prepass
(operation 5): reconstructed GL differs in 571,007 pixels with maximum error 2,
bounded by the decoded DXT5/unknown-format fallback; translated Metal differs in
573,377 pixels with maximum error 114. Texture 433 is **not load-bearing** on
this final-frame path: the retained producer mutation changed it by 1,706,007
pixels while bloom texture 443 and the final framebuffer stayed byte-identical
(`research/g2/menu-frame/diagnostics.json`). The Metal terrain difference is
therefore a downstream numerical difference in a non-load-bearing target, not a
final-composite discrepancy. The final Metal residual is 25 scattered pixels
with one-step RGB differences and no alpha difference; the reconstructed GL
residual remains 18,603 pixels/max 231. The operation 283 intermediate has no
retained reference and is not compared.

The differential is scientifically informative: original versus reconstructed
GL is divergent, while original versus translated Metal is near-exact. The
translation and Metal backend reproduce most of the frame from the same captured
state. The remaining work is therefore to localize the reconstructed GL
semantics that diverge from the original and to explain the residual 25-pixel
Metal difference; the current evidence does not establish equivalence. The
earlier blockers (constant attributes, cube textures, RGB8 attachments) are now
implemented; Metal features not exercised by this frame (sRGB conversion, alpha
test, logic operations, polygon offset, non-default depth range, instancing)
remain explicit refusals.

The retained inventory is `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/translation-inventory.json`.
The complete-frame GL and Metal outputs and the differential report are retained
under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/complete-frame-20261204/`
(report SHA-256 `c0a0838b2993d71cd86aaac72f68b090ba25eddf6b9bbd2b803bd222451214e7`);
the retained `observations/` directory contains both backends' scheduled
observations.
They are development diagnostics, not admitted evidence. The report records the
candidate commit `d4f7772d`, the reference and output identities, both completed
executions, the 25-pixel Metal and 18,603-pixel GL differentials, and the
zero-filled unobserved-array-tail assumption.

## Acquisition coverage and active interface

Static analysis of the pinned x86-64 input finds imported calls for
`glDrawArrays`, `glDrawElements`, and `glClear`. `_GfxDrawIndexed` can also
dispatch through the GLEW `glDrawElementsBaseVertex` slot. SDL's Cocoa swap
path issues `flushBuffer` on its current `NSOpenGLContext`.
`_GfxResolve` calls `glCopyTexSubImage2D`, while
`_GfxResolveTexture` references `glBlitFramebufferEXT`. Static dispatch
identifies acquisition boundaries. `_GfxInitializeTexture` references
`glCompressedTexImage2D`. The named map/unmap slots were found in GLEW
initialization, with no direct engine reference found in the static scan.
Indirect calls through other paths remain unresolved.

The historical trace contains 271 indexed draws, 46 array draws and nine
clears. The six draws using native program 262 and the single draw using
346 record 19 elements of `UNIFORM0[0]`. At historical revision
`23e8b99c`, the recorder enumerated the extent through `glGetActiveUniform`
and derived element locations from the base location. Its artifact does not
contain GL's element locations.

A bounded live interval matched both vertex/fragment digest pairs and
observed the six indexed submissions for program 262 followed by the array
submission for 346. GL reported `GL_FLOAT_VEC4` and 19 active elements for
`UNIFORM0[0]` on every one of these submissions. Locations 2–20 were reported
for program 262. Directly querying element 22 returned `-1` for both
programs. The receipt retains actual locations and values for all active
elements, including the four active `UNIFORM1[0]` values for program 262.
The same native program names and exact shader sources establish per-draw
identity in that process. Link lifetime was outside the observed interval.

The source declares 23 elements and expands element 22 in shared
fog-of-war and snow helpers. Both fragment entry paths reference the
two-argument `ApplyDistanceFog` overload. The live result establishes that
the original link exposed only the 19-element active prefix. The current
translator still refuses each program on a diagnostic input restricted to
its matching historical draw because it cannot prove the wider source
accesses inactive. The translator and historical workload are unchanged.

| Historical program | Vertex source SHA-256 | Fragment source SHA-256 |
| --- | --- | --- |
| `prog-262` | `ada6a2844cabe629a13b64dd30d185bfe56fdd294d9adb44d44f7aca0a86e89c` | `0d4c54d71f2cdcee387a889ef3c4a712adc04fe2c8cfb6e7389b83fa8b746c0c` |
| `prog-346` | `0dc3bca7d2455c10833e6928d6e48107be2ec0d605db75176565852b1e3a9dd9` | `405854d6779d9585c6754146d46f6a6927306b37fa08c068d3931c3cfb91460a` |

An authorized follow-up to the isolated capture at caller `0xed7ba9`
observed a draw to texture 447, then a clear and draw to texture 443, then a
clear with `GL_BACK` selected. That ordering establishes an offscreen stopping
point ahead of the default drawable. The approved experiment instrumented the
offscreen domain and classified the fourth submission as unsupported.
[Original acquisition receipt](../../status.md#continuous-rendering-acquisition-draft).

## Consequence

The canonical workload, converter and receipt are retained as **research
diagnostics** under `$EU4_EVIDENCE_ROOT/research/g2/menu-frame/`. The current
[retained G2 receipt](../../status.md#historical-receipt-index)
qualifies the redevelopment infrastructure and observation mechanism, not this
authentic frame. No `workloads/menu-frame` input, reference set or mandatory
frame case is admitted; the authentic menu frame remains **unqualified** until
its full-frame acceptance criteria are met.

# `_GfxLinkShader`

entry_rva: `0x00000000015eb884`
name: `_GfxLinkShader`
instruction_count: 5
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The [startup shader audit](../../renderer/e0b-shader-discovery.md#original-link-postconditions) verifies the object register, the caller’s use of the boolean return, and the location writes and their readers.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 5 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. The tail jump to `SShaderOpenGL::LinkProgram` is at instruction `0x00000000015eb88c`. Non-logging calls, in first-seen order: `SShaderOpenGL::LinkProgram`.
- `static-verified`: Moves the shader pointer from `rsi` to `rdi` and tail-jumps to `SShaderOpenGL::LinkProgram`.
- `unknown`: Startup link lifetimes and branch coverage under live Metal takeover remain unobserved.

## Recovered lifecycle and translation findings

The original program name, two stage names and engine attribute records
are link inputs. Preserve the active and absent location fields consumed
by the engine, including the vertex sampler assigned unit 15. The
[link postconditions](../../renderer/e0b-shader-discovery.md#original-link-postconditions)
identify the fields, failure return and retained readers. Link should publish
the derived program only after both live stages and their interface are
accepted. The Metal pipeline is a later decision that also depends on vertex
layout and render target and state. A failed stage or link must never expose
a usable new program. Stage replacement, relink, failed relink and destruction
need explicit lifetime coverage before they are reusable.

The archived shader implementation at `23e8b99c`
(`renderer/metal/eu4_gfx_shader.mm`) recorded a shader becoming current
before link. It stored the current pointer and dirty flags, while submission
refused an unlinked program. Treat that ordering as a historical candidate
lead. Its link stub left the GL name zero and omitted the original
location-table updates. Its global registry, cache and source admission
shortcuts do not establish original linkage semantics.

The current offline translator accepts 15 of 17 retained menu programs,
covering 310 of 317 draws. It translates base Sprite `prog-22` and the
vertex-offset Sprite `prog-43`. The latter declares seven `UNIFORM0`
elements, with six captured. Its proven executable bound is within the six
captured elements. The older archived five-program
`translation-inventory.json` note reflects an earlier translator (it is not an
`eu4_inspect` input; use `evidence:g2/menu-frame/input` below).
Programs `prog-262` and `prog-346` still lack proof of bounded accesses.
Use `eu4_inspect` with `evidence:g2/menu-frame/input` and program
`prog-43` to locate the retained operations. Offline translation alone
supplies no live link or rendering verdict. See the [retained inventory](../../renderer/e0b-shader-discovery.md#retained-source-and-interface-inventory).

## Phase 7 experimental Sprite links

In the unmerged candidate retained at `5ef6735d`, the live backend compiled
and linked several manually translated Sprite pairs before refusing the next
unsupported interface. The normal vertex stage begins with digest
`ec699d5f`. The offset vertex stage begins with `c58d2509` and adds
`UNIFORM0[5].xy` to texture coordinates. Both use a position and UV at
locations 0 and 1, with three and two fetched components. The shader multiplies
the sampled colour by `UNIFORM0[4]`. Variants change only the sampled RGB
before that multiply. Keep these identities as evidence for a general live
translator.

| Fragment behavior | Fragment digest prefix | Original stage evidence | Candidate Metal continuation |
| --- | --- | --- | --- |
| Base sample | `117a1a69` | `prog-22` | `dsh-metal-uhgz8a73` |
| Subtract 0.1 from RGB | `ecffd879` | `dsh-trace-3tx0pqxi` and `dsh-trace-skm4dsni` | `dsh-metal-zjnjwwuq` |
| Greyscale with weights 0.212671, 0.715160, 0.072169 | `82cad2bd` | `dsh-trace-3g8hzbwn` | `dsh-metal-dwldd7ja` |
| Add 0.1 to RGB | `2fc2c4a9` | `dsh-trace-jx337dx5` | `dsh-metal-niyy30it` |
| Greyscale then add 0.1 | `766f112e` | `dsh-trace-ee9q5quf` | `dsh-metal-h_bo6kjr` |
| Base sample, offset vertex | `116299e1` | `prog-43`, vertex checked in `dsh-trace-f257526f` | `dsh-metal-t7xonav4` |
| Subtract 0.1 from RGB, offset vertex | `18350b3e` | `dsh-trace-55ce4olu` | `dsh-metal-vvz4rnab` |

The live experiment packed six ordinary vec4 uniforms per submission, using
binding 30. The current isolated Sprite replay uses binding 1 and a 112-byte
constant block with 96 bytes consumed. Retain the distinct input interfaces
when deriving a shared program. The experiment also hit a fixed eight-record
shader capacity and a fixed 32-record created-state capacity. Both were
candidate limits without an engine basis. Exercise growth, cancellation and
cleanup with stable resource identities if recovering the implementation.

The last capture refused fragment
`8337868353c9083fae01f7bfcedd5d46027ce0769c7edd0178b9ffa9d4b5345c`.
The comparisons needed to establish original-to-reconstructed GL link effects
were not run for these variants. Matching stage bytes and Metal continuation
establish neither corresponding link behavior nor the first Sprite draw,
runtime uniform values or pixel equality. Use the current O/G method before
reusing the Metal work. The [historical Sprite draw](../draw/_GfxDraw.md#historical-sprite-draw)
separates shader output from prior framebuffer contents.

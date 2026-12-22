# `_GfxSetVertexBuffers`

entry_rva: `0x00000000015ebf41`
name: `_GfxSetVertexBuffers`
instruction_count: 125
source_batch: `gfx-batch-00044.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `partial`
migration_role: `replace-metal`

## ABI

Recovered from the pinned image bytes (SHA-256 `b3d38876…141d`), not from the
inferred decompiler signature. System V x86-64, six argument positions; the
function reads all six.

| Register | Width | Role |
| --- | --- | --- |
| `RDI` | 64 | handle: `master = *RDI`. The engine passes the master object, whose first field is its self-pointer, so `RDI == master == *RDI` in the authentic path. |
| `ESI` | 32, signed | number of buffers. Stored as a dword at entry (`0x15ebf64`) and compared against zero (`0x15ebfae`); a nonzero negative value is not caught and produces a huge loop extent. |
| `RDX` | 64 | pointer to the buffer-pointer array (`void *buffers[]`), indexed `[RDX + 8*i]`. |
| `ECX` | 32 | starting vertex slot, zero-extended (`0x15ebf5d`), incremented per input. |
| `R8` | 64 | optional per-input byte-offset array (`uint32_t[]`), indexed `[R8 + 4*i]`; null means zero. |
| `R9` | 64 | optional per-input stride array (`uint32_t[]`), indexed `[R9 + 4*i]`; null means the buffer header's first dword. |

The earlier register-only acquisition (`dsh-trace-jdhry6u6`, caller
`CEU3Graphics::ShowBasicLoadText`, return `0x0edfc83`) records `rsi = 1`, a
non-null `rdx` pointer-array address, `rcx = 0`, `r8 = 0`, `r9 = 0` but does
not capture the array element. The 2026-12-12 acquisition
(`dsh-trace-ri1bvjn5`) does: the element is non-null, the header stride is
`24`, the vertex count is `4` and the GL name is `3`. Null optional arrays
imply offset 0 and the header-derived stride; the start slot is 0.

Return register: the body leaves incidental values in `RAX` (`[master+0x70]`,
the last header count or stride) and restores the callee-saved registers. No
audited caller consumes it; it is a recorded outcome, not a declared return.

## Behavior, from the instructions

Entry (`0x15ebf41`–`0x15ebfac`) — current-shader attribute-array disable:

1. `r14 = [master + 0x70]` (current shader header). If null, skip.
2. `n = [r14 + 0x18]` (attribute-record count). If `n <= 0`, skip.
3. `records = [r14 + 0x10]`; for record index `i = n-1 … 0`, call
   `glewDisableVertexAttribArrayARB([records + 0x0c + 0x28*i])` through the
   GLEW pointer at `0x102253678`. The walk is backwards, record stride `0x28`,
   location field at `+0x0c`.

Binding loop (`0x15ebfae`–`0x15ec103`), one iteration per input:

1. `buffer = buffers[i]`.
2. If `buffer == nullptr`: log once (static `bOutputError`), store nothing, and
   **still advance the slot**. This is the only log in the body; the
   reconstruction intentionally omits it because no consequential effect is
   established.
3. `offset = offsets != nullptr ? offsets[i] : 0`.
4. If `[buffer + 0x08] == 0` (an unallocated GL buffer name): store nothing and
   advance the slot. This is a GL identity rule, not a general "invalid
   resource" rule.
5. `stride = strides != nullptr ? strides[i] : [buffer + 0x00]`.
6. Store, in this order:
   - `[master + 0x130 + 8*slot] = buffer`
   - `[master + 0x150 + 4*slot] = offset`
   - `[master + 0x160 + 4*slot] = stride`
7. If `slot == 0`: `[master + 0x64] = [buffer + 0x04]` (vertex count) and
   `[master + 0x6c] = stride` (selected stride).

Exit (`0x15ec103`): `[master + 0x170] = 1` **unconditionally**, including a
zero-count call and every refusal-free path, then return.

Consequences established by the instruction listing:

- The offset and stride arrays are indexed by **input position**, not by master
  slot.
- Unchanged slots are untouched; only the four-slot master arrays are written.
- The slot-0 count and selected-stride writes happen only when `slot == 0`, and
  only when that input actually stores a binding. A null or zero-name input at
  position 0 leaves `+0x64`/`+0x6c` unchanged.
- A null or zero-name input still consumes its slot.
- A zero-count call performs no vertex-slot stores and sets `+0x170`. In the
  original it does **not** suppress the current-shader attribute-disable walk
  (the count is examined after the walk); the narrowed G replacement admits
  only a null shader and therefore performs no GL work.
- The body performs no bounds check on `first_slot + count`; the master layout
  has four slots (`0x130`/`0x150`/`0x160` arrays of 4 × 8/4/4 bytes ending at
  `0x170`). The reconstruction admits a zero count with any start slot: the
  original performs no slot stores and sets `+0x170`, after the applicable
  current-shader attribute-disable walk. A nonzero count requires
  `first_slot + count <= 4`; both live adapters and the shared owner use the
  same predicate and refuse outside it before any write.

## Buffer header

Both backends use the engine's 12-byte vertex-buffer header:

| Offset | Width | Meaning |
| --- | --- | --- |
| `+0x00` | 32 | stride |
| `+0x04` | 32 | vertex count |
| `+0x08` | 32 | backend-specific identity |

Original: `+0x08` is the GL buffer name and zero is not an allocated buffer.
Exclusive Metal: `+0x08` is the canonical `MTLBuffer` table index and **index
zero is valid**. The reconstruction therefore never applies the original GL
zero-name skip on Metal; the Metal adapter's buffer registry
(`eu4_live_metal_lookup_buffer`) is the identity authority.

## GL effects

The only original GL calls are the backwards
`glDisableVertexAttribArrayARB` walk over the current shader's attribute
records. The body binds no GL buffer, uploads no data and submits no draw.
`_GfxSetVertexBuffers` does not make GL array-buffer binding current; the draw
helper (`0x15ea970`) performs `glBindBuffer`/`glVertexAttribPointer` later.

The 2026-12-12 observation shows that the authentic loading-screen invocation
has a **null current shader** at `master + 0x70` before and after the call, so
the original does not execute the walk there. The narrowed G replacement
therefore admits only that null-shader domain and refuses a non-null shader
before any state mutation; the statically recovered walk (original order,
`glDisableVertexAttribArrayARB`) remains documented here and in Git history,
to be restored if a later authentic invocation requires it. Other invocations,
including the fullscreen-draw caller, remain unobserved for shader state.

The reconstructed Metal replacement performs no GL work: the Metal binding
model has no per-attribute array state, and the shared dirty byte `+0x170` is
the state the reconstructed draw seam consumes.

## Authentic original observation (2026-12-12)

Acquisition `dsh-trace-ri1bvjn5`, invocation 1 of `_GfxSetVertexBuffers`,
caller/return `CEU3Graphics::ShowBasicLoadText` / `0xedfc83`, image base
`0x100000000`, executable `b3d38876…141d`. Retained identities:
`native/observation.json` SHA-256 `c036359a…64e7b`, request `7c52b0ad…6484`,
lifecycle `0c973001…24e0`, restoration `985f7ddc…826c`.

Selectors: `handle=rdi:0:8`, `master=rdi:0x64:0x10d:indirect`,
`buffer_element=rdx:0:8`, `buffer_header=rdx:0:12:indirect`. The observer
resolved the entry addresses and retained them at return; no observer change
was used.

| Observation | Value |
| --- | --- |
| `rdi` / handle / `*handle` | `0x7fc8d943efa0` (self-pointer) |
| `rsi`, `rcx`, `r8`, `r9` | `1`, `0`, `0`, `0` |
| buffer element `[rdx]` | `0x60000367ccf0` (equal to the header address) |
| header stride / count / GL name | `24` / `4` / `3` |
| master `+0x64` pre → post | `0` → `4` |
| master `+0x6c` pre → post | `0` → `24` |
| master `+0x70` pre/post | `0` (no current shader) |
| slot 0 pointer / offset / stride | `0x60000367ccf0` / `0` / `24` |
| other slots | unchanged (all zero) |
| master `+0x170` pre → post | `0` → `1` |

Within the captured `+0x64..+0x170` region, only the expected master bytes
changed: `+0x64`, `+0x6c`, the slot-0 pointer at `+0x130`, the slot-0 stride at
`+0x160` and the dirty byte at `+0x170`. The slot-0 offset store wrote zero to
an already-zero field; bytes outside the captured region are not claimed. The shared
reconstruction is consistent with this authentic observation; reconstructed
G and M execution of the same invocation has not yet been observed.

**Consequential finding.** The current shader pointer at `master + 0x70` is
**null** before and after the call, so the original did **not** execute the
attribute-disable walk for this loading-screen invocation. The G-specific GL
effect is not exercised by the selected domain, and nested shader-record
observation is not needed to explain this call. The GL name at header `+0x08`
is `3` (nonzero), so the binding was not skipped. The narrowed G replacement
refuses a non-null current shader; the statically recovered walk is retained in
this dossier and Git history, not in the active candidate. The setter is not
installed by the GL library. Metal's canonical-index-zero rule is a
backend identity rule and is not compared to this GL name.

**Operational note.** `settings.txt` was absent before the session. A trashed
copy (`SHA-256 95eebb64…162e5`) was staged so the qualified procedure could
find it; the procedure did not rewrite it because the file uses the
`graphics=` newline-brace form, the game used its GOG user directory (the
procedure created and removed that file), and the staged file was removed
afterward to restore the pre-session absence. Window isolation was verified by
the probe: containment, display, foreground, geometry and one-window checks all
true, window at `[1755,27,1728,1117]` on display 6, `frontmost_is_target:
false`.

The earlier fullscreen-draw record (`0xed7b8b`, count 1, start slot 0, both
arrays null) has the same argument shape but a different buffer and unknown
shader state; equality is not assumed across callers.

## Reconstruction ownership

| Responsibility | Owner |
| --- | --- |
| ABI and master-state semantics | `renderer/engine/gfx_set_vertex_buffers.{hpp,cpp}` (`gfx_set_vertex_buffers`) |
| G live replacement (null-shader domain) | `renderer/live/eu4_gl_live.cpp` |
| M live replacement, registry validation | `renderer/live/eu4_metal_live.mm` |
| Existing master layout constants | `renderer/engine/gfx_draw.hpp` (reused unchanged) |
| Downstream consumption | existing `gfx_draw_prepare()` / `gfx_draw_commit_state()` |

The supported domain is the four-slot master: a zero count is admitted with
any start slot (no slot stores, dirty byte only), otherwise
`first_slot + count <= 4`; readable buffer headers and optional arrays; a null
current shader for the G replacement; and (Metal) buffers registered by the
reconstructed creation path. Negative counts, out-of-range
slots, unreadable inputs and unregistered Metal identities are refused, not
silently accepted. Undefined buffer contents remain undefined: binding a
buffer created from a null payload does not establish its contents.

## Remaining uncertainties

- The loading-screen invocation has a null current shader (observed); other
  invocations, including the fullscreen-draw caller, remain unobserved for
  shader state.
- The authentic Metal continuation past this setter is observed: the next guard
  is `_GfxSetPrimitiveType` (`0x15ea76f`). That setter was later established as
  CPU-only and retained original; the guard was removed on 2026-12-18
  ([retention record](_GfxSetPrimitiveType.md#verified-static-contract-and-retention-disposition-2026-12-18)).
- The trusted Metal trace admission now admits both the depth-state and the
  vertex-buffer triples; the reconstructed GL library installs exactly the
  explicitly selected site.
- The existing 14-case qualification corpus does not include this setter or its
  trusted comparator; a passing corpus is not independent qualification of
  either.

## Remaining conditional observation (not run)

The selected loading-screen invocation is now observed: header, master
pre/post-state and the null current shader are established, and the narrowed G
domain follows. The remaining questions concern **other** invocations and
reconstructed execution:

- whether any other reached invocation has a non-null current shader (and would
  require the retained attribute-disable walk);
- cross-backend buffer-content equivalence, draw submission and presentation,
  which need separate creation/payload and rendering evidence.

The earlier register-only acquisition (`dsh-trace-jdhry6u6`) captured only
`rdi`–`r9` and the caller frame; the completed observation above used the
existing `tools.trace` route with no maintained observer change.

### Existing selector semantics (verified in `tools/trace/function_trace.py`)

- Form: `NAME=SOURCE:OFFSET:SIZE[:indirect]`, optional `@exit` phase, size
  `1..0x100000`. `SOURCE` is a register name.
- `indirect` dereferences the register value once, then adds `OFFSET`; the
  region is read at that address. One dereference level only.
- **Entry-resolved addresses are retained.** `_capture()` resolves every
  non-`@exit` selector at entry, copies `entry_addresses` into
  `exit_addresses`, and re-resolves only explicit `@exit` selectors after
  `StepOut()`. A clobbered `RDI`/`RDX` therefore does not prevent pre/post
  observation, and the admission check that the entry/exit addresses match is
  consistent with this implementation. No new selector mode is required.

### Original (`gl`) observation configuration

Registers: `rdi rsi rdx rcx r8 r9 rax rsp rbp`.

```json
{
  "function": "_GfxSetVertexBuffers",
  "rva": "0x15ebf41",
  "mode": "gl",
  "registers": ["rdi", "rsi", "rdx", "rcx", "r8", "r9", "rax", "rsp", "rbp"],
  "memory": [
    "handle=rdi:0:8",
    "master=rdi:0x64:0x10d:indirect",
    "buffer_element=rdx:0:8",
    "buffer_header=rdx:0:12:indirect"
  ],
  "invocation": 1,
  "count": 1
}
```

| Selector | Form | Establishes |
| --- | --- | --- |
| `handle` | `rdi:0:8` (no indirection) | master pointer stored at the engine handle |
| `master` | `rdi:0x64:0x10d:indirect` | slot-0 count, selected stride, shader pointer (`+0x70`), target, four slot/offset/stride arrays and the dirty byte, before and after |
| `buffer_element` | `rdx:0:8` (no indirection) | the actual pointer-array element |
| `buffer_header` | `rdx:0:12:indirect` | header stride, vertex count and original GL name |

`0x10d` starting at `+0x64` covers through `+0x170` inclusive. The retained
invocation is ordinal 1 in `native/request.json`, with caller/return
`0xedfc83`; confirm both from the acquisition rather than the ordinal alone.

If the buffer-array element is null, the mandatory `buffer_header` region is
not readable and admission may refuse the acquisition. A null element is itself
meaningful: repeat the observation without the header selector rather than
modifying the trusted observer.

### Conditional shader research (deferred)

The master dump shows the current shader pointer at `+0x70`. The nested shader
header (`*(master+0x70)`, then `+0x10`/`+0x18`) and its record array need more
than the single dereference the selector supports, and repeating `:indirect`
does not express the intermediate field offset. Do not implement chained
pointer support speculatively: if `[master+0x70] == 0`, no attribute-disable
walk occurs and the GL-specific domain may be narrower than implemented. If it
is non-null, first establish whether its attribute count is positive and
whether consequential GL effects occur; only then propose the smallest
additional mechanism with a concrete justification and estimated cost.

### Decision the observation settles

- If `[master+0x70] == 0`, no attribute-disable walk occurs and the
  GL-specific implementation is not required for the loading-screen domain;
  reassess the admitted scope before activation.
- If non-null with records, the walk executes; retain the G implementation and
  specify the applicable effect observation.
- In either case the header, master pre/post-state and registers settle the
  shared CPU contract and allow the O/G/M comparison to be specified.

No launch is authorized by this proposal, and it adds no maintained LOC.

## Authentic O/G/M differential (2026-12-12)

The bounded trusted extension was implemented and the differential executed
under the approved two-hour envelope. A subsequent corrective pass (R01–R08)
restored historical request compatibility, enforced the selected comparator
domain and input preservation, required the corrected clear, exposed the DSH
prepared-association parameter and added trusted-path controls.

### Implemented extension

- Candidate: stable `eu4_metal_live_set_vertex_buffers` export and an explicit
  exclusive GL site selection (`depth_state` default or `vertex_buffers`,
  unknown refused).
- `tools/trace.py`: admitted the setter Metal triple, after-clear continuation
  configuration, prepared-association snapshot/binding through the existing
  `tools/capture.py` closure, committed-clear verification through
  `original_process._checkpoint_evidence()`, and the vertex-buffer GL scope.
- `validation/function_compare.py`: scoped setter normalizer/comparison,
  role-based pointer checks, function dispatch and parameterized disposition
  exclusions. Depth-state behaviour is unchanged.

### Acquisitions and dispositions

| Configuration | Acquisition | Disposition |
| --- | --- | --- |
| O original | `dsh-trace-ri1bvjn5` | reference |
| G narrowed replacement | `dsh-trace-bqucqv3_` | O/G `exact` |
| M exclusive replacement | `dsh-trace-ellpnh9l` | O/M `exact`; G/M `exact` |
| Temporary defect (omitted slot-0 count store) | `dsh-trace-1f3tb2qz` | O/defect `divergent`: `post_count differs (4 vs 0)` |

Retained identities: O request `7c52b0ad…`, observation `c036359a…`; G
`02b3f0b8…` / `82776e68…`; M `dda67b81…` / `b05069c8…`; defect `71669dd9…` /
`40ec38f9…`. The comparator revision is the final source
`09fbad89fa66754e6719ba9f99b3c1a24cfd6580`; independent regression receipt
`qualification/a4.2-09fbad8` (SHA-256 `d4bd5044…32d6`), which covers the
existing corpus only.

The clean G rerun followed a first attempt (`dsh-trace-42t2iwyl`) that exceeded
the LLDB trace budget; it is retained as a failed diagnostic, not evidence. The
restored clean source reproduced SHA-256 `0c4e3a96…becb0` and the clean rerun
returned `exact`.

Common normalized values: count 1, slot 0, null optional arrays, header stride
24, header count 4, pre count/stride 0, post count/stride 4/24, slot-0 offset 0,
slot-0 stride 24, dirty 1, slot-0 pointer equals the supplied element, captured
master region otherwise preserved, caller `0xedfc83`.

### Next Metal guard

The existing continuation capture `dsh-metal-0rrns4rn` (candidate library,
after-clear continuation) settled `accepted_continuation` at
**`_GfxSetPrimitiveType`** (`0x15ea76f`, caller `0xedfc90`), with one canonical
operation (the clear), zero prohibited-GL/invariant/premature counters and a
committed checkpoint. The predicted next guard is now authentically observed.

### Scope and limitations

The comparison establishes the vertex-binding contract: the supplied resource
is bound with the correct offset, stride and count; the consequential master
fields agree across O/G/M; and all other captured master bytes are preserved
within each individual execution. It does **not** establish cross-backend
buffer-content
equivalence, draw submission or presentation; those need separate
creation/payload and rendering evidence. Other invocations (including the
fullscreen-draw caller) remain unobserved for shader state; the narrowed G
replacement refuses a non-null shader. The settings workaround (staged trashed
file, GOG path created/removed by the procedure, staged file removed) remains an
operational note; display isolation checks passed in each session.

### Final census

Maintained source **51,490** (+907 over baseline `cc6e240c`): engine +123,
live +156, acquisition +16, shared +4, research +125, qualification +228,
tests +247, agent +5, build +3. The approved differential envelope was
~687–722; the final +907 is +185 above it. The corrective pass was implemented
before the increase was approved, which is recorded as a process deviation; the
consolidation pass reduced the census from 51,494 to 51,490. Explicit approval
of the final budget is required.

## CTextSprite label pre-draw vertex binding attempt (2026-12-22, operational failure)

Static disassembly of `CPrimitivesContainer::Render` (`0x14d2c44`, callers map
straits, trade routes, arrows and `CTextSprite::RenderToContext`) shows a direct
`E8` call to `_GfxSetVertexBuffers` at `0x14d2c6a` (return caller `0x14d2c6f`)
immediately before its non-indexed tail-jump `jmp _GfxDraw` at `0x14d2cad`
(the target-backed Credits/Options label path). Dependency
`f95dc243-f741-4347-b127-09f9a1d184e1` was opened under consumer investigation
`58a2d9e9-dfc5-4d07-bd52-7f4fe10f3444` with scope entry `0x15ebf41`, caller
`0x14d2c6f`, invocation 1 and effect `vertex-binding-state`. Authentic O trace
`dsh-trace-9wtc72lr` succeeded (`caller_match_count=1`, `rsi=1`). The following
G `gl-live` trace for the same request (`dsh-trace-u4bor1tp`, replacement
`eu4_gl_live_set_vertex_buffers`, site `vertex_buffers`) failed operationally:
`ok: false`, `operational.execution_outcome: failed`, debuggee exit status 3, 0
breakpoint/caller matches, `scientific.status: no-invocation`. A second
identical attempt `dsh-trace-p0jjfltd` at clean checkpoint HEAD `5a2dfcc` failed
identically (exit status 3, 0 matches, `no-invocation`). Root cause is the
narrowed G replacement itself: `eu4_gl_live_set_vertex_buffers`
(`renderer/live/eu4_gl_live.cpp`) calls
`refuse("current shader outside the admitted null-shader domain")` whenever
`master+shader_offset` is non-null, and `refuse` prints and calls `_Exit(3)`.
With only site `vertex_buffers` active via `EU4_GL_LIVE_SITE`, the original
engine `_GfxSetShader` runs during startup and leaves a non-null current shader,
so the G replacement exits 3 before reaching the target invocation. This is
deterministic and not retried further; supporting this caller requires
broadening the G vertex-binding contract beyond the admitted null-shader domain
(separate implementation/approval work). The failed acquisitions remain at
`/Users/fabian/eu4-science/research/dsh-trace-u4bor1tp` and
`/Users/fabian/eu4-science/research/dsh-trace-p0jjfltd`; no further live traces
or captures were attempted. Dependency `f95dc243-f741-4347-b127-09f9a1d184e1`
remains open at stage `og` missing O/G `vertex-binding-state`.

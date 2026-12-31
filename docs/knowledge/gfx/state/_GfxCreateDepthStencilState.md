# `_GfxCreateDepthStencilState`

entry_rva: `0x00000000015e9d61`
name: `_GfxCreateDepthStencilState`
instruction_count: 26
source_batch: `gfx-batch-00043.zip`
static_status: `success`
decomp_status: `success`
semantic_status: `reconstructed`
migration_role: `replace-metal`

## ABI

The sealed decompilation offers a C signature. That signature is `inferred`. This dossier does not re-prove System V register assignment, except where a linked contract already did.

## Fields

Offsets named in Behavior are displacements on the object that function uses. A matching displacement in another function is not an alias. Decompiler field names are `inferred`.

## Dependencies

Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLDepthStencilState::Init`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 26 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `/usr/lib/libc++.1.dylib::operator.new` at instruction `0x00000000015e9d70`. Non-logging calls, in first-seen order: `/usr/lib/libc++.1.dylib::operator.new`, `SOpenGLDepthStencilState::Init`.
- `inferred`: Allocates 0x4c bytes, copies the description from +0x24, and calls SOpenGLDepthStencilState::Init.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## Verified live contract (2026-12-10)

Verified against the pinned `1.37.5` x86_64 executable (`b3d38876…`) by
disassembly of `0x15e9d61`, its `SOpenGLDepthStencilState::Init`
(`0x15edb8c`), `_GfxSetDepthStencilState` (`0x15ea261`) and
`_GfxDestroyDepthStencilState` (`0x15ec419`), and by the native
`reconstructed_gl_entry` control.

**Entry and call.** `CGraphics::InitGfx` calls the entry at `0x149aed1` and
continues at `0x149aed6` with `rdi` = the graphics context slot and `rsi` = a
`0x28`-byte descriptor on the caller's frame.

**Arguments.** `rdi` is written (`movl $0x4c, %edi`) before any read and is
therefore unused. The first six entry bytes are `55 48 89 e5 41 56`
(`push rbp; mov rbp,rsp; push r14`); the frame also pushes `rbx`. The
reconstructed entry may ignore `rdi`; it must not require a live context.

**Effects, in order.** `operator new(0x4c)`; five `qword` copies of the
descriptor to `+0x24…+0x4b`; `Init(header, descriptor)` writes
`header[0x00]=desc[0x00]`, `header[0x01]=(desc[0x04]==1)`,
`u32@0x04=compare(desc[0x08])`, `header[0x08]=desc[0x0c]`,
`u32@0x0c=desc[0x10]`, `u32@0x10=desc[0x14]`, `u32@0x14=compare(desc[0x24])`,
`u32@0x18/0x1c/0x20=stencil_op(desc[0x18/0x1c/0x20])`; `eax = header`.
`compare(v) = v + 0x200` for `v ≤ 7`, else `0x207`; `stencil_op(v)` indexes the
seven-entry table from `GL_ZERO` and falls back to `0x1e00` (`GL_KEEP`).

**Never written.** Bytes `0x02`, `0x03`, `0x09`, `0x0a`, `0x0b` are struct
padding. The original leaves them as allocator memory; the reconstruction zero
fills them. They are excluded from the live differential as indeterminate.

**Lifetime and consumers.** `_GfxDestroyDepthStencilState` is null-safe and
tail-jumps to the same libc++ `operator delete`, so a header allocated by the
reconstruction is released by the original path. `_GfxSetDepthStencilState`
reads `header[0x01]`, `header[0x00]`, `u32@0x04`, `header[0x08]`, and the
remaining converted fields to issue OpenGL calls; it never re-derives them from
the descriptor. The GL effect therefore belongs to that untouched consumer, not
to this constructor: a CPU-side replacement is complete for this function and
needs no context, resource or backend.

**Reconstruction differences at the boundary.** A null descriptor returns null
instead of dereferencing it, and a failed allocation returns null instead of
dereferencing. Both are unreachable in the admitted start-up invocation.

**Live differential contract.** `validation/function_compare.py` compares one
original and one reconstructed invocation over: the executable digest, the
semantic entry `0x15e9d61`, the invocation ordinal, the caller return RVA (the
semantic calling context) and the `0x28`-byte descriptor observed at entry.
Correspondence precedes effects. Before comparing, the descriptor is read again
at exit: both executions must preserve it, and a reconstructed mutation is
`divergent` even when the returned object is identical. The observed descriptor
address must equal the entry `RSI` and the returned object address the exit
`RAX`; an input/output overlap is refused. Pointer values are otherwise never
compared: the object is identified by its role and contents, and must not alias
the descriptor. Effects cover the return status and every header byte except the
five unwritten ones. Execution provenance is admitted before this comparison:
both observations come from retained acquisitions (pinned executable, execution
configuration, evidence tier, candidate artifact identity, clean settlement and
restoration), and the reconstructed observation must have been taken in the
admitted module with the patched original entry independently resolved to the
observed replacement address.

## Exclusive-Metal observation identity (2026-12-10)

The live Metal shim installs the same canonical reconstruction at `0x15e9d61`.
The replacement keeps one body — active-master check, descriptor-range check,
registered ownership, allocation and `gfx_create_depth_state` — and is exported
as `eu4_metal_live_create_depth_stencil_state` (`extern "C"`, default
visibility); the patch inventory points at that exact entry. The observer
resolves the exported symbol in the admitted x86-64 dylib and independently
decodes the installed original entry to the observed address, so an
unmodified-original invocation in a Metal-enabled process is not accepted as M
evidence.

The Metal acquisition derives the maintained `eu4-metal-live/v1` configuration
from the admitted snapshot, the pinned executable and an acquisition-confined
report path. Admission requires the native report's pid, configuration digest,
executable and library identities, `after_init` status, `init_succeeded`,
`handoff_verified`, `context_active`, the pinned initialization witness, and
the `shim_installed`→`window_created`→`handoff_ok`→`init_success` order with no
prohibited-GL, invariant, premature-stop or shutdown state. A debugger-directed
stop at the constructor is not a rendering shutdown or checkpoint.

The first authentic cycle reached **L5** for this function: clean O/G, O/M and
G/M are `exact`; a temporary truncated descriptor-copy defect is `divergent` in
both Metal pairs; the byte-identical restored artifact is `exact` again; and the
approved independent validator passes. The preferred `compare_function →
kGLAlways` defect is unusable as an M control because the admitted start-up
descriptor is identical to the pinned default and the mutation aborts the
initialization witness before an admitted observation. The campaign record is
`$EU4_EVIDENCE_ROOT/research/a3a-authentic-20261210/`; the acceptance statement
and limits are in [status.md](../../../status-history.md#a3a-completion--first-autonomous-ogm-cycle-2026-12-10).

### Corrective admission scope (2026-12-11)

Trusted M observation is deliberately limited to this function: the request must
name `_GfxCreateDepthStencilState`, RVA `0x15e9d61` and the replacement
`eu4_metal_live_create_depth_stencil_state`. The same predicate runs before the
launch and during retained admission. The retained Metal configuration and
report are hashed, parsed and semantically evaluated once in the shared
admission; there is no separate immediate report path. The comparator admits
exactly O/G, O/M and G/M with mode and evidence-tier agreement. The corrected
implementation (`9656d916`) re-admits the retained campaign and reproduces all
seven dispositions, and the approved validator passes 14/14 at that commit.

### Window 20 current-artifact reviewed O/G/M resolution (2026-12-29)

- The Window 19 O-admission blocker `44d87d28-87dc-4e33-a4eb-aeebfc2efe9c`
  was resolved by fresh authentic O `dsh-trace-mc5yr943` (`gl`, callers
  filtered to `0x149aed6`, inv 1, selectors `description=rsi:0:40`,
  `object@exit=rax:0:76`, `registers:["rdi","rsi","rax"]`; admitted
  `captured=1/selected=1`, `returned=true`, operational `completed`).
- Current-artifact triangle at caller `0x149aed6` (`CGraphics::InitGfx`) inv 1:
  O `dsh-trace-mc5yr943`, G `dsh-trace-p5wv63t0` (library `00235f76…`), M
  `dsh-trace-x0zabnaa` (artifact `77362b8c…`, dispatched target
  `0x10f16f810`, `status:"initialized"`,
  `handoff_verified:true`, `context_active:true`, `ops_executed:0`,
  `events:5`).
- Reviewed exact comparisons (contract `28499874…`, effect
  `depth-state-create-abi`, findings `[]`, excluded `0x2,0x3,0x9,0xa,0xb`):
  O/G `7496d4bb-f023-416f-9320-5973677c99c7`, G/M
  `206c32b4-a2fd-49a8-a258-19f3242aa6bf`, O/M
  `967bc416-6017-492a-8d86-ca8e61f2db80`.
- Older historical `depth-state-create-abi` evidence remains retained; this
  refresh covers CPU descriptor-to-object creation and preservation for this
  invocation only (no GPU state effect claim).

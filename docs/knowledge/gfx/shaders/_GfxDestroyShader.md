# `_GfxDestroyShader`

entry_rva: `0x00000000015ebb1c`
name: `_GfxDestroyShader`
instruction_count: 14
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

Non-logging calls, in first-seen order: `SShaderOpenGL::UnloadAll`, `/usr/lib/libc++.1.dylib::operator.delete`.
Indirect call instructions in the body: 0. An indirect site is not a resolved callee.

## Uncertainties

- Replacing this function also means replacing the GL or SDL-GL effect it performs. A CPU-side store that feeds that effect is not optional.
- Runtime execution of every branch is `unknown` unless a record is named below.

## Behavior

- `static-verified`: 14 instructions, static `success`, decompile `success`, in `gfx-batch-00043.zip`. First call in the body is `SShaderOpenGL::UnloadAll` at instruction `0x00000000015ebb2a`. Non-logging calls, in first-seen order: `SShaderOpenGL::UnloadAll`, `/usr/lib/libc++.1.dylib::operator.delete`.
- `inferred`: Calls SShaderOpenGL::UnloadAll, then deletes the object. A null pointer returns.
- `unknown`: Which callers depend on the return register, and which branches run in a real frame, are not established by the static body.

## O/G/M replacement (2026-12-20)

- **G/M:** `eu4_gl_live_destroy_shader` (G, site `destroy_shader`) and
  `eu4_metal_live_destroy_shader` (M, replacement at `0x15ebb1c`) preserve the
  null-return guard, issue direct GL stage/program cleanup in G (freeing the
  attribute array and `0x78`-byte header), and delete the header object. In M
  the adapter `eu4_live_metal_destroy_shader` retires the registered shader
  record, CPU stage sources and translated program wrapper (the deep-copied
  compiled `resources->programs[index]` entry stays allocated until adapter
  shutdown, avoiding any use-after-free while deferring GPU pipeline slot
  reclamation); the Metal guard for this entry was removed.
- **Comparator and evidence:** `compare_destroy_shader` in
  `validation/function_compare.py` normalizes the program/stage/attribute and
  active-location header contract. O `dsh-trace-yj6er8b0` ↔ G
  `dsh-trace-8tk1krai` ↔ M `dsh-trace-qjiwmkme` invocation 1 are all `exact`
  in `.build/r11-destroy-shader-{og,om,gm}`.
- **Continuation:** The clean exclusive-M capture following this capability
  (`evidence:dsh-metal-6q366792/metal-live`, artifact `bdb45f40...`) advanced
  to 755 ops and stopped at `_GfxCreateRenderTargetTexture`; shader
  destruction's runtime qualification beyond this scoped invocation remains
  open.
- **Current-contract status (`99282c52…`, M `a07bfa67…`):** Revalidation
  opened as `319bd52e-ecf0-47fc-bab6-72391fff7d50` and deferred at the window
  limit. Diagnostic probe `.build/r18-ds-re-neg-probe-2` shows old M trace
  `dsh-trace-qjiwmkme` still exact against O `dsh-trace-yj6er8b0` under the
  current contract, but its artifact is `32222ea4…`; retained earlier G trace
  `dsh-trace-ovn94wki` is inadmissible (entry dispatch does not resolve).
  Fresh current G/M traces and an admissible current-contract negative control
  remain to be acquired before claiming current-artifact applicability.
- **Contract limit:** `native_destroy_shader` normalizes only the pre-release
  entry header fields (`program_nonzero`, stage nonzero, reserved word,
  attribute count/base consistency, active uniform/sampler locations); it does
  not compare exit bytes or observe object release/GL program-stage deletion,
  and the backend cleanup/retirement remains static-verified only. This is why
  old M `qjiwmkme` can be exact despite representing an older artifact; no
  release-behavior claim follows from `shader-destroy-header` alone.

## Window 19 current-artifact reviewed revalidation (2026-12-29)

- The earlier open/deferred investigation `319bd52e-ecf0-47fc-bab6-72391fff7d50`
  was superseded by fresh current-build observations under the reviewed
  comparator contract `28499874…` (`ac99d6f8…` integration, which supports
  `shader-destroy-header`): O `dsh-trace-yj6er8b0` (reused authentic O), G
  `dsh-trace-huy23se6` (library `00235f76…`), M `dsh-trace-fbaaeyc6` (artifact
  `77362b8c…`), caller `0x1511e7d` invocation 1, selectors `registers:["rdi"]`,
  `memory:["header=rdi:0:120"]`. M report `status:"initialized"`,
  `context_active:true`, `handoff_verified:true`, `events:64`,
  `ops_executed:744`.
- Reviewed exact comparisons: O/G
  `9d991b85-01b4-48cf-9d27-706d230b2e2e`, G/M
  `ae5207da-916d-4391-b049-da998a928c32`, O/M
  `2da18ede-dba5-4e22-a3ba-408c7e6473b9`, all effects
  `["shader-destroy-header"]`, findings `[]`, excluded `[]`.
- **Settlement:** investigation `c8db8d45-6204-4475-80ed-cc99e3299966` full
  reviewed `ogm` at current artifacts; the contract limit above still applies
  (pre-release header fields only; no direct exit/release/GPU deletion claim).

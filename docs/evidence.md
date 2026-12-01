# Evidence

Evidence is not part of this repository. It lives in an external root selected by `EU4_EVIDENCE_ROOT` (default `$HOME/eu4-science`).

```
$EU4_EVIDENCE_ROOT/
├── workloads/
│   ├── synthetic-gl/{input,reference}/
│   ├── offscreen/{input,reference}/
│   ├── sprite/{input,reference}/
│   └── constant-buffer/{input,reference}/
├── import/                   one import record per workload: source revision, hashes, transformations
├── original/                 retained original evidence, read-only
│   ├── rendering/{simple-draw,sprite,menu-frame,offscreen,first-divergence}/
│   └── functions/{_GfxSetConstantBuffer,_GfxForceWireframe}/
└── qualification/            independent qualification reports
```

A qualification run writes into its own fresh output directory. It never writes
into the protected evidence subtrees; the `qualification/` results area beneath
the evidence root is explicitly writable.

Candidate execution receives only the explicitly allowed `input/` directory and a fresh output directory. Protected `reference/` outputs are never mounted into candidate execution.

## Evidence root versus protected subtrees

`EU4_EVIDENCE_ROOT` names the external evidence root. Within it, `workloads/`,
`import/` and `original/` are **protected evidence subtrees**: no candidate
execution and no test output may be written into them, and qualification refuses
output destinations there (including future descendants). Workload `input/`
directories are the only evidence that candidate execution may read, and
`reference/` directories are validator-only. The `qualification/` area beneath
the root is writable results, not protected evidence.

## Identity sources

| Artifact           | Identity                                                           |
| ------------------ | ------------------------------------------------------------------ |
| Original executable| `b3d38876abf4e61cdae57509186d7cb7dcb03bfeaca4c95c10c713794715141d` (see [knowledge/target.json](knowledge/target.json)) |
| Historical revision| `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`                          |

## Collections

### synthetic-gl

Historical source: `.local/r2b-authority/07453ebc/review/` in the primary checkout, verified at historical revision `07453ebc`.

| Member           | SHA-256                                                            |
| ---------------- | ------------------------------------------------------------------ |
| Restricted package | `704fce9fd9ccf031cd3761ca3ae50a1ab1f59ed7c3d1c79a69c0194e7cc11513` |
| Expected BGRA    | `e5f58358cc2305886bae06af04a2c55098b36d97e2e9eb01dbd9e4cef885b0a7` |

16 pixels, 64 bytes, 4 × 4 default-framebuffer target. Historical authority: ARM64 synthetic OpenGL execution, one draw call.

### offscreen (authentic EU4 selected draw)

Historical source: `.local/r3-original-evidence/`, locator key `74c3f427-1fed-4545-bc26-0d968cd07f5d-1-31f9fe67f1558872-reference`.

| Artifact                       | SHA-256                                                            |
| ------------------------------ | ------------------------------------------------------------------ |
| Published package manifest     | `2c8af5db28b51900628e7030c965041f8b152d8c3e64c788dd597823a45a8c99` |
| Original seal                  | `31f9fe67f1558872719904bd14a0b7ec4df74c0839d131dae0befc79b6c62927` |
| Original pre-draw observation  | `e139eeac793146caccdfa4f6735bc1d16e81a96c57916084e501ffec5acd1c2a` |
| Original post-draw observation | `63c6d8c04571f84843ead7f8326b441ce85dcbc98ca9d6625003fdfdb593aad0` |

Selected draw: `_GfxDraw`, caller RVA `0xed7ba9`, `glDrawArrays(5, 0, 4)`, texture 447 level 0, RGBA8, 864 × 558, x86-64 legacy CGL under Rosetta.

### sprite

Historical source: `.local/m5/experiments/sprite-gl-ref-09/` in the primary checkout, bound by `analysis/m5/evidence-manifest.json` at the pinned revision.

| Member                    | SHA-256                                                            |
| ------------------------- | ------------------------------------------------------------------ |
| `gl-reference.bgra`       | `9cff01cae22e91013b715bf59cb392ee0c9b33450d1497dc1e1c16482403784c` |
| `gl-reference-pre.bgra`   | `c25baa6812776eeead3be5ef3c9a5fd265575f71fe10bb1419b464f307dee86a` |
| `gl-reference-texture.bgra`| `5f4940d7600454d4558d96f6aefeb5a7b3c676fc7ee4cbbb0b72b9cbcbb7e0e0` |
| `gl-reference-vertex.bin` | `7f6317491981f88be8807e7e6e03e3851695937903ac80b9838ad91337095e53` |
| `gl-reference-constant.bin`| `f6baea4130d695be3583b618411a93112e40d598cf00a190ac77aedf03bc4171` |
| vertex GLSL               | `ec699d5ff0c9a9cd8b512dccd0ed8b3c5e4eb88130e53a03dd2e21eedeb5485f` |
| pixel GLSL                | `117a1a697ece90d45ae072216e4a16d7a9f461ef8e25caa8ed5e1d73b8f5aa53` |

### constant-buffer

Historical source: `analysis/reconstruction/_GfxSetConstantBuffer/` at the pinned revision.

| Member           | SHA-256                                                            |
| ---------------- | ------------------------------------------------------------------ |
| `scenarios.json` | `c67f45ab6ec0116094673798175cc361833eed3b7f7131d838c8bbc95971dd88` |
| `reference.json` | `34b273977eddbbc658399d4515794887515dbf2d4957c148e9b29feb6d0df24e` |

## Normalized workloads

| Workload | Input | Protected reference |
| --- | --- | --- |
| `synthetic-gl` | restricted package blobs, re-serialized; the captured depth (`1.0`) and stencil (`0`) clear history is carried explicitly | `expected.bgra`, BGRA8, lower-left, 16 px |
| `offscreen` | restricted package blobs, re-serialized; initial colour is the original pre-draw observation | `post.bgra` (original post-draw observation, RGBA8, lower-left) and `pre.bgra` |
| `sprite` | captured vertex stream, 112-byte constant block, captured BGRA texture, shader sources; the captured cull state is enabled with its mode unrecorded, so the workload records `effect_unobserved` | `post.bgra` and `pre.bgra`, both BGRA8, lower-left |
| `constant-buffer` | frozen scenario corpus | frozen reference corpus |

Verification performed during migration:

- both restricted packages re-verified with the historical `verify_package`;
- the authentic case manifest and seal verified against their recorded digests;
- every blob identity re-derived from the migrated bytes;
- the Sprite reference descriptor and payload hashes matched the historical
  evidence manifest.

Attachments are only representable together with the pre-draw contents that
were observed: a workload specifying depth or stencil attaches the captured
clear values, and no backend invents them. The Sprite workload records that
culling was enabled while its mode was never captured. For this pinned isolated Sprite workload, rendering with culling disabled reproduces the captured reference exactly. The original cull mode remains unknown. Equivalence is not established for changed geometry or state. The Metal
backend refuses an enabled cull state that does not carry that record.

The mandatory case identities (workload digests, reference digests, expected
pixel counts and environment) are defined in `validation/qualify.py`, which is
the authoritative location for what qualification requires. This document only
records provenance.

## Retained original collections

Original evidence was restored once from the historical checkout at the pinned
revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`, verified against the
manifest or identity record that declares it, staged, re-verified from the
staged bytes and published under `original/`. Each collection carries a
`verification.json` record with its source, authoritative manifest, verifier
revision, result, scope and limitations. Paths inside a collection are
manifest-relative; the historical manifest or locator travels with the copy.

Nothing under `original/` is consumed by the maintained runtime, the regression
suite or qualification. Collections are read directly from `original/` by the
workstream that needs them.

### simple-draw

- Evidence tier: original-eu4, with a separately identified historical candidate.
- Original source: `.local/m4/experiments/{gl-reference-07,gl-reference-05,metal-present-20,compare-final4}/` in the historical checkout.
- Authoritative manifest: `analysis/m4/evidence-manifest.json`, `2036dcff…`; retained with the collection.
- Retained location: `original/rendering/simple-draw/`.
- Verification revision: `23e8b99c…`.
- Verification result: all 32 declared artifacts and the comparison policy matched size and SHA-256.
- Scientific scope: original OpenGL Simple draw, caller RVA `0xedfcd1`, 1728 × 1117: descriptor, pre- and post-draw BGRA, vertex input, operation records, shader-input digest, the recorded Metal candidate and window-presentation evidence.
- Known limitations: the recorded candidate is candidate output, not an original observation; window visibility is separate from attachment equality; the pre-draw image is `137637b6…`, the post-draw observation `69d41a88…`.
- Normalized workload: not yet implemented.

### sprite

- Evidence tier: original-eu4, with a separately identified historical candidate.
- Original source: `.local/m5/experiments/{sprite-gl-ref-09,metal-replay-06}/` in the historical checkout.
- Authoritative manifest: `analysis/m5/evidence-manifest.json`, `dd06ffbd…`; retained with the collection.
- Retained location: `original/rendering/sprite/`.
- Verification revision: `23e8b99c…`.
- Verification result: all 12 declared artifacts and the comparison policy matched size and SHA-256.
- Scientific scope: isolated original Sprite draw with captured vertex stream, 112-byte constant block, BGRA texture, both shader sources, pre-draw image, recorded Metal replay and comparison.
- Known limitations: the live prefix cannot reproduce the loading-screen background producer, so live composed pixel equivalence is false; the seeded replay is the pixel qualification, and the original cull mode was never captured.
- Normalized workload: existing (`sprite`).

### menu-frame

- Evidence tier: original-eu4, captured state.
- Original source: `.local/m6/frames/menu-occ300/{frame,replay-final}/` and the independent orientation PNG retained in `.local/r1b-evidence/m6/`.
- Authoritative manifest: `analysis/m6/menu-frame-evidence.json`, `73c32a9d…`; retained with the collection.
- Retained location: `original/rendering/menu-frame/`.
- Verification revision: `23e8b99c…`.
- Verification result: 326 events; all 1,125 content-addressed blobs matched their filename digests; reference `ff2f4e2b…`, 7,720,704 bytes, BGRA8 1728 × 1117 lower-left; the captured-state replay candidate matched the reference; the independent orientation PNG is `2470062b…`.
- Scientific scope: complete authenticated menu frame with sealed event stream, blobs, reference pixels and the captured-state replay.
- Known limitations: captured-state replay equivalence does not independently re-render the upstream terrain pass; `menu-15` is observer-corrupted and is not an authoritative pixel reference; `menu-audit` is diagnostic only.
- Normalized workload: not yet implemented; multi-operation replay is unsupported.

### offscreen

- Evidence tier: original-eu4.
- Original source: `.local/r3-original-evidence/` in the historical checkout.
- Authoritative manifest: `cases/…/case/trusted-evidence.json`, `2c8af5db…`, identified by locator `74c3f427…` (`1c088aef…`); both retained with the collection.
- Retained location: `original/rendering/offscreen/`.
- Verification revision: `23e8b99c…`.
- Verification result: 1,166 files and 436,167,067 bytes matched the published locator and size; the trusted-evidence file list matched size and SHA-256; root digest `4dc7ef44…`; frame seal `31f9fe67…`.
- Scientific scope: authentic original OpenGL selected draw, caller RVA `0xed7ba9`, `glDrawArrays(5, 0, 4)`, texture 447 level 0, RGBA8 864 × 558, with the sealed event stream and blobs.
- Known limitations: one selected draw; workload applicability is evaluated separately from evidence authenticity.
- Normalized workload: existing (`offscreen`, draw level).

### first-divergence

- Evidence tier: original-eu4 plus independent bound candidate replay.
- Original source: `.local/r0/…/restored-reference/` and `.local/r1b-evidence/m7/47590918-bound-replay/` in the historical checkout.
- Authoritative manifest: `R0/restored-reference/trusted-evidence.json`; retained with the collection.
- Retained location: `original/rendering/first-divergence/`.
- Verification revision: `23e8b99c…`.
- Verification result: 1,192 R0 files matched size and SHA-256; root digest `b3e3d7b5…`; replay bound to reference `b38d3804…`; independent report `b055927e…` records the first divergence at event 1 on RGB8 `tex:433`, 23 RGB pixels, maximum channel error 1; event 0 matched.
- Scientific scope: trusted R0 replay prefix of seal `47590918…` establishing the first-divergence result and the bound Metal prefix checkpoints.
- Known limitations: the historical 20-pixel candidate result and the verified 23-pixel result are distinct and are not conflated; depth is diagnostic; the numerical discrepancy is open.
- Normalized workload: not yet implemented.

### _GfxSetConstantBuffer

- Evidence tier: static, emulated-original and recorded-original.
- Original source: `analysis/reconstruction/_GfxSetConstantBuffer/` at `23e8b99c…`.
- Authoritative manifest: the frozen corpus identities below; retained with the collection.
- Retained location: `original/functions/_GfxSetConstantBuffer/`.
- Verification revision: `23e8b99c…`.
- Verification result: 15 package files; `differential/scenarios.json` `c67f45ab…` and `differential/reference.json` `34b27397…` matched the corpus identities used by the maintained function case.
- Scientific scope: static contract, caller census inputs, instruction window, the 414-row frozen scenario corpus and reference, the pilot observations and the C++ reconstruction sources.
- Known limitations: the 414-row differential is emulated-original, not original-session execution; the 64 recorded-original transcripts remain unavailable from the operator archive.
- Normalized workload: existing (`constant-buffer` scenario format).

### _GfxForceWireframe

- Evidence tier: static.
- Original source: `analysis/reconstruction/_GfxForceWireframe/` at `23e8b99c…`.
- Authoritative manifest: none; Git-recoverable static package.
- Retained location: `original/functions/_GfxForceWireframe/`.
- Verification revision: `23e8b99c…`.
- Verification result: three package files present and re-read; entry RVA `0x15ed175`, single store of `SIL` to `[RDI + 0x194]`, `RAX` preserved.
- Scientific scope: the pinned static contract, instruction listing and implementation handoff.
- Known limitations: static-only; caller liveness remains incomplete; no execution evidence exists.
- Normalized workload: not implemented.

### Not retained

The following collections were identified but are not restored. They are
recorded here so that a later workstream does not mistake absence for
incompleteness of the collections above.

| Collection | Disposition |
| --- | --- |
| M5 live Sprite evidence | Historical live-engine record (`analysis/m5/live-evidence.json` at the pinned revision) is Git-recoverable, not restored: isolated equivalence is the qualified scope and live composed equivalence was false. |
| M7 presents 616 and 904 | Producer-held. A derived compressed-texture analysis exists as untracked `analysis/harness-remediation/evidence/{compressed-904,cache-profile}/` in the historical checkout; it is derived output, not original evidence, and is not restored. |
| M7 event-1 investigations | Findings are preserved above and in the pinned historical reports; raw experiment outputs remain producer-held and are not restored. |
| `_GfxSetConstantBuffer` 64 recorded-original transcripts | Unavailable from operator archive `pr-d-gfx-live-20261025T155406Z`; the emulated-original corpus cannot replace them. |
| Historical presentation and performance observations | Mixed, Git-recoverable in the historical revision; not restored. |
| L3.2b effective-state packets | Producer-held; not restored. |

An unavailable collection does not authorize fabricating evidence or producing
a replacement through a live capture; the dependent scientific scope is
blocked instead.

## Import records

Every converted workload carries one `import/<workload>.json` record: source revision, evidence tier, source manifest hash, source members, derived members, transformations and verification state. Records are produced outside the candidate; a candidate writing `"verified": true` establishes nothing.

The one-time migration used the pinned historical checkout in a separate
environment and is not maintained here. No maintained runtime or qualification
path imports the historical repository.

## Recovery

Original evidence is now retained and verified under `original/`; no recovery
step is required to consume a listed collection. Producing a new collection or
converting one into a normalized workload uses the historical tools at the
pinned revision in a separate environment. One-time conversion utilities are
not maintained here and are never imported by the runtime or by qualification.

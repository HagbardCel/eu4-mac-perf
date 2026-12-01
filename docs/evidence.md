# Evidence

Evidence is not part of this repository. It lives in an external root selected by `EU4_EVIDENCE_ROOT` (default `$HOME/eu4-science`).

```
$EU4_EVIDENCE_ROOT/
├── workloads/
│   ├── synthetic-gl/{input,reference}/
│   ├── offscreen/{input,reference}/
│   ├── sprite/{input,reference}/
│   └── constant-buffer/{input,reference}/
└── import/                   one import record per workload: source revision, hashes, transformations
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

## Import records

Every converted workload carries one `import/<workload>.json` record: source revision, evidence tier, source manifest hash, source members, derived members, transformations and verification state. Records are produced outside the candidate; a candidate writing `"verified": true` establishes nothing.

The one-time migration used the pinned historical checkout in a separate
environment and is not maintained here. No maintained runtime or qualification
path imports the historical repository.

## Recovery

Original evidence is retrieved with the historical tools at the pinned revision in a separate environment. One-time conversion utilities are not maintained here and are never imported by the runtime or by qualification.

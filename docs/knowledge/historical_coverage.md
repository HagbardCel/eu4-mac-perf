# Historical scientific coverage disposition

This table reconciles the historical mandatory qualification policy
(`automation/qualification-policy-v1.json`) and the retained scientific
findings at pinned revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`
with the current workbench. It is a disposition record, not a qualification
claim. The current authoritative receipt and its ten mandatory cases remain in
[status.md](../../status.md).

| Historical requirement | Disposition | Current control or finding |
| --- | --- | --- |
| `r2b-synthetic-gl`: synthetic OpenGL restoration, submission, post-attachment and draw omission | **Retained** | The `synthetic-gl` mandatory case exercises restoration, submission, post-attachment and omission on the current synthetic fixture. |
| `constant-buffer`: 414-row emulated-original `_GfxSetConstantBuffer` differential | **Retained** | The `constant-buffer` mandatory case verifies the same pinned scenarios and reference identities through the reconstructed function host. |
| `m7-metal`: Metal presentation prefix with exact selected frames | **Historical diagnostic** | No mandatory equivalent. Current `ordered-metal` and `offscreen-metal-translated` cases protect different invariants; presentation-prefix exactness is not claimed. |
| `m7-gl-event1`: GL event diagnostic | **Historical diagnostic** | No mandatory equivalent. The result is retained as provenance, not as an independent control. |
| `m7-window`: GL window-presentation diagnostic | **Historical diagnostic** | Window presentation remains separate from attachment evidence; the current workbench does not claim window-level equality. |
| `offscreen-273`: exact authentic selected OpenGL draw | **Superseded** | The `offscreen` and `offscreen-isolated-capture` mandatory cases establish exact selected-draw execution and isolated acquisition on the current workload layout. The historical case remains provenance. |
| `m6-frame`: exact final Metal frame | **Not yet reconstructed** | The retained 331-operation menu frame is a development workload. Four offscreen observations are exact; the terrain-prepass texture and final composite retain known residuals. Full-frame exactness is an objective of the subsequent reconstruction session. |
| `m5-sprite`: isolated reconstructed Metal Sprite | **Retained** | The `sprite` mandatory case exercises the reconstructed Sprite program and its exact attachment. |
| `nov14-dual-run`: retained original-pair diagnostic with 26,042 differing pixels | **Historical diagnostic** | The pair remains provenance. A known discrepancy is not a qualification requirement and is not silently normalized. |
| 92-function static semantic inventory | **Not yet reconstructed** | The static knowledge remains in `docs/knowledge/gfx/` and the function dossiers. Only `_GfxSetConstantBuffer` and `_GfxForceWireframe` have candidate execution. |
| Faithful optimized Metal / performance campaign | **Not yet reconstructed** | Performance remains subordinate to correctness. The minimal measurement procedure and optimization campaign are not restored. |
| Live `_Gfx*` native integration and broad live capture | **Not yet reconstructed** | Historical integration is a research reference. The current isolated capture is retained; frame, interval, startup and continuous acquisition are not implemented. |
| 64 recorded-original `_GfxSetConstantBuffer` transcripts | **Evidence unavailable** | The operator archive does not retain them. The 414-row differential is emulated-original, and the retained verification record states that limitation. |

No historical scientific result is treated as current authority merely because
it once passed. A historical diagnostic remains evidence only within its
recorded scope. A capability is claimed only when the current workbench
implements it and, where applicable, an independent qualification covers it.

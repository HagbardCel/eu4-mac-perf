# Scientific knowledge

Transferred from the pinned historical revision `23e8b99c79231fe5b9de7844d152edcbfd51bc9a`
without its experiment infrastructure. Links to material that was not
transferred point at that immutable revision.

| Collection | Contents |
| --- | --- |
| [`gfx/`](gfx/README.md) | Semantic dossiers for the `_Gfx*` function families: buffers, draw, init, state, shaders, textures, types, dependencies and the remaining unknowns. |
| [`renderer/`](renderer/README.md) | Renderer-level knowledge: the reconstructed renderer, the Metal migration records and the optimization notes. |
| [`functions/_GfxSetConstantBuffer/`](functions/_GfxSetConstantBuffer/contract.md) | Recovered contract, caller census, instruction window, emulated differential corpus and pilot observations. |
| [`functions/_GfxForceWireframe/`](functions/_GfxForceWireframe/contract.md) | Recovered contract and package notes. |
| [`target.json`](target.json) | Original executable identity, image base and the pinned instruction windows. |

Ownership of the live implementation lives in the code and in
[docs/status.md](../status.md); this tree holds what is established about the
original engine and what remains uncertain.

Historical mandatory-policy and scientific-finding dispositions: [historical coverage](historical_coverage.md).

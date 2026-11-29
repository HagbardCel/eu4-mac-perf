# 0005 — Faithful OpenGL reference and future live replacement

**Status:** accepted 2026-11-29. Supersedes the blanket implementation
prohibitions in [0001](0001-semantic-gfx-then-metal.md) only as stated below.
0001 remains immutable and its retained prohibitions remain in force.

**Scope:** the permanent reconstruction, migration and qualification
architecture. This record does not authorize a live process modification, an
EU4 launch or a new capture.

## Decision

Retain 0001's valid prohibitions:

- Production Metal rendering does not depend on OpenGL/Metal interoperation.
- There is no OpenGL-on-Metal production compatibility or translation layer.
- The production path renders through one API at a time.

Clarify and supersede 0001's blanket assumption that the project needs no
maintained faithful OpenGL implementation:

- Faithful OpenGL reconstruction is a permanent scientific capability and the
  reference for qualified OpenGL scopes.
- Faithful OpenGL live replacement is a permanent target capability, to be
  reached through the shared backend architecture rather than a separate
  OpenGL-only infrastructure.
- A reconstructed OpenGL implementation is authoritative only within an
  independently qualified scope. It does not become a general authority.
- Diagnostic differential execution may observe original OpenGL and execute a
  candidate OpenGL or Metal backend in a controlled diagnostic process. This is
  not production interoperation and does not make Metal depend on OpenGL.
- Live shadow execution is a diagnostic comparison mechanism. Its observed
  behavior does not by itself qualify a candidate or establish general
  equivalence.

0001's semantic-reading sequence and its prohibition on mixed-API production
rendering remain valid. The permanent capability contract is
[docs/architecture.md](../architecture.md#6-unified-execution-architecture).

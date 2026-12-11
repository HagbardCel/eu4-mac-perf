// Handwritten reconstruction of `_GfxSetVertexBuffers`
// (entry RVA 0x15ebf41, pinned image sha256 b3d38876...141d).
//
// The ABI, the four-slot master mutations and the original GL attribute-disable walk are
// documented in `docs/knowledge/gfx/buffers/_GfxSetVertexBuffers.md` and decoded from the
// pinned instruction bytes:
//
//   handle=*RDI (master), count=ESI, buffers=RDX, first_slot=ECX, offsets=R8, strides=R9
//   [master+0x130+8*slot]=buffer; [master+0x150+4*slot]=offset; [master+0x160+4*slot]=stride
//   slot==0: [master+0x64]=buffer[1]; [master+0x6c]=stride
//   exit:    [master+0x170]=1 (unconditional)
//
// The existing master offsets are owned by `gfx_draw.hpp`; this header adds only the
// vertex-buffer header and selected-stride fields the setter needs. It does not redefine
// the trusted draw ABI.

#ifndef EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP
#define EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP

#include <cstddef>
#include <cstdint>

#include "gfx_draw.hpp"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxVertexSelectedStrideOffset = 0x6c;
// The master's +0x130/+0x150/+0x160 arrays end at +0x170 with four slots.
inline constexpr std::size_t kGfxVertexSlotCount = 4;
inline constexpr std::size_t kGfxVertexBufferStrideOffset = 0x00;
inline constexpr std::size_t kGfxVertexBufferCountOffset = 0x04;
inline constexpr std::size_t kGfxVertexBufferIdentityOffset = 0x08;
inline constexpr std::size_t kGfxVertexBufferHeaderSize = 12;
inline constexpr std::size_t kGfxShaderAttributeBaseOffset = 0x10;
inline constexpr std::size_t kGfxShaderAttributeCountOffset = 0x18;
inline constexpr std::size_t kGfxShaderAttributeStride = 0x28;
inline constexpr std::size_t kGfxShaderAttributeLocationOffset = 0x0c;

// Backend-independent semantic owner: store each admitted binding in the master arrays,
// refresh the slot-0 vertex count and selected stride, then set the attribute dirty byte.
// A null buffer means "no store for this slot" (the original null and GL-name-zero paths);
// the slot still advances. `offsets`/`strides` are optional per-input arrays indexed by
// input position. Refuses a null handle, a null array with a nonzero count, or a slot range
// outside the four-slot master before writing anything. Returns EU4_UNSUPPORTED for a slot
// range outside the master and EU4_INVALID_INPUT for missing inputs.
Eu4Status gfx_set_vertex_buffers(void *const *handle, const void *const *buffers,
                                 std::uint32_t count, std::uint32_t first_slot,
                                 const std::uint32_t *offsets, const std::uint32_t *strides,
                                 char *reason, std::size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP

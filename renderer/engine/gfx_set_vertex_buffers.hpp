// Reconstruction of `_GfxSetVertexBuffers` (entry RVA 0x15ebf41, pinned image
// b3d38876...141d); see docs/knowledge/gfx/buffers/_GfxSetVertexBuffers.md. The master
// offsets are owned by `gfx_draw.hpp`; this module adds only setter-specific fields.

#ifndef EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP
#define EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP

#include <cstddef>
#include <cstdint>

#include "gfx_draw.hpp"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxVertexSelectedStrideOffset = 0x6c;
inline constexpr std::size_t kGfxVertexSlotCount = 4;
inline constexpr std::size_t kGfxVertexBufferStrideOffset = 0x00;
inline constexpr std::size_t kGfxVertexBufferCountOffset = 0x04;
inline constexpr std::size_t kGfxVertexBufferIdentityOffset = 0x08;
inline constexpr std::size_t kGfxVertexBufferHeaderSize = 12;
inline constexpr std::size_t kGfxShaderAttributeBaseOffset = 0x10;
inline constexpr std::size_t kGfxShaderAttributeCountOffset = 0x18;
inline constexpr std::size_t kGfxShaderAttributeStride = 0x28;
inline constexpr std::size_t kGfxShaderAttributeLocationOffset = 0x0c;

// One supported-domain rule for the shared owner and both adapters: a zero-count call
// ignores the start slot; otherwise the range must fit the four-slot master.
[[nodiscard]] constexpr bool gfx_vertex_binding_admitted(std::uint32_t count,
                                                        std::uint32_t first_slot) noexcept {
    return count == 0 ||
           static_cast<std::uint64_t>(first_slot) + count <= kGfxVertexSlotCount;
}

// One semantic owner for the engine's non-positive-count fallback rule. Draw
// and upload consumers use it instead of restating the count comparison.
[[nodiscard]] constexpr std::int32_t gfx_effective_upload_count(
    std::int32_t fallback_count, std::int32_t count_arg) noexcept {
    return count_arg < 1 ? fallback_count : count_arg;
}

// Store each admitted binding, refresh slot 0's count/selected stride, then set the dirty
// byte. A null buffer stores nothing but still advances the slot; optional arrays index by
// input position. Refuses bad inputs before writing.
//
// Preconditions: `*handle` is a live, writable engine master with at least the dirty-byte
// extent, and every buffer header/optional array is readable engine-owned memory. The live
// adapters add readable-range fault guards and backend ownership checks; neither is proof of
// object ownership or comprehensive memory safety.
Eu4Status gfx_set_vertex_buffers(void *const *handle, const void *const *buffers,
                                 std::uint32_t count, std::uint32_t first_slot,
                                 const std::uint32_t *offsets, const std::uint32_t *strides,
                                 char *reason, std::size_t reason_size) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_SET_VERTEX_BUFFERS_HPP

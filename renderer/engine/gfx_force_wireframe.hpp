// Handwritten semantic reimplementation of `_GfxForceWireframe`
// (entry RVA 0x15ed175, pinned image sha256 b3d38876...141d).
//
// The static contract records one byte store from SIL to [RDI+0x194] and no
// other memory access; RAX is not written. This model exposes the declared
// observable domain only. It does not claim the original instruction encoding
// or incidental register traffic.

#ifndef EU4_RE_RECONSTRUCTION_GFX_FORCE_WIREFRAME_HPP
#define EU4_RE_RECONSTRUCTION_GFX_FORCE_WIREFRAME_HPP

#include <cstddef>
#include <cstdint>

namespace eu4::re::gfx {

inline constexpr std::size_t kWireframeByteOffset = 0x194;

// `base` must be writable for one byte at kWireframeByteOffset. The original
// performs no null or range check.
void gfx_force_wireframe(void *base, std::uint8_t value) noexcept;

}  // namespace eu4::re::gfx

#endif  // EU4_RE_RECONSTRUCTION_GFX_FORCE_WIREFRAME_HPP

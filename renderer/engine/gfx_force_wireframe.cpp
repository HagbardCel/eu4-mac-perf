// Implementation of `_GfxForceWireframe`. See the header for provenance.

#include "gfx_force_wireframe.hpp"

namespace eu4::re::gfx {

void gfx_force_wireframe(void *base, std::uint8_t value) noexcept {
    static_cast<std::uint8_t *>(base)[kWireframeByteOffset] = value;
}

}  // namespace eu4::re::gfx

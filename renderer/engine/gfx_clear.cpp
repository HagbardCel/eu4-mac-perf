// `_GfxClear` CPU translation from the pinned executable.
//
// Field order on the master is fixed by the original selection: the clear
// scissor is (x at +0xbc, y at +0xc0, width at +0xb0, height at +0xac), and the
// default clear colour is (0, 0, 0, 1) when the caller passes no colour. A
// non-null colour pointer supplies all four RGBA components verbatim.
// Depth and stencil are the engine's effective GL clear values (the supported
// domain is the initial 1.0 and 0); the body never calls glClearDepth or
// glClearStencil, so it does not establish them. The body forces the scissor
// test only when master+0x60 is zero and preserves the caller's colour mask by
// restoring from master+0x2c..0x2f after the clear; the admitted domain
// therefore requires master+0x60 == 0. The pinned body also handles the
// saved depth/stencil write-mask snapshots while clearing; the canonical clear
// records the effective clear-time writable masks here.

#include "gfx_clear.hpp"

#include <cstring>

namespace eu4::re::gfx {

namespace {

constexpr std::size_t kScissorTestOffset = 0x60;
constexpr std::size_t kScissorXOffset = 0xbc;
constexpr std::size_t kScissorYOffset = 0xc0;
constexpr std::size_t kScissorWidthOffset = 0xb0;
constexpr std::size_t kScissorHeightOffset = 0xac;

int32_t load_i32(const void *base, std::size_t offset) noexcept {
    int32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset,
                sizeof value);
    return value;
}

}  // namespace

bool gfx_clear_translate(const void *master, uint32_t flags, const float *color,
                         Eu4Clear *out) noexcept {
    if (master == nullptr || out == nullptr || flags == 0u || (flags & ~7u) != 0u) {
        return false;
    }
    const auto *bytes = static_cast<const uint8_t *>(master);
    // The pinned body only enables the scissor test when master+0x60 == 0; a
    // non-zero snapshot leaves the previous GL scissor state unobserved.
    if (bytes[kScissorTestOffset] != 0) return false;
    const int32_t x = load_i32(master, kScissorXOffset);
    const int32_t y = load_i32(master, kScissorYOffset);
    const int32_t width = load_i32(master, kScissorWidthOffset);
    const int32_t height = load_i32(master, kScissorHeightOffset);
    if (x < 0 || y < 0 || width <= 0 || height <= 0) return false;

    Eu4Clear clear = {};
    clear.target = EU4_NO_TARGET;
    if ((flags & 1u) != 0) clear.mask |= EU4_CLEAR_COLOR;
    if ((flags & 2u) != 0) clear.mask |= EU4_CLEAR_DEPTH;
    if ((flags & 4u) != 0) clear.mask |= EU4_CLEAR_STENCIL;
    if (color != nullptr) {
        std::memcpy(clear.color, color, sizeof clear.color);
    } else {
        clear.color[3] = 1.0f;  // R, G and B stay zero from the value-initialized clear.
    }
    clear.depth = 1.0;
    clear.stencil = 0;
    clear.state.gl_captured = true;
    // The body forces glColorMask(1,1,1,1) before glClear, so the clear's
    // effective colour write mask is all channels regardless of the saved
    // master+0x2c..0x2f bytes restored afterwards.
    clear.state.color_mask[0] = clear.state.color_mask[1] = 1;
    clear.state.color_mask[2] = clear.state.color_mask[3] = 1;
    clear.state.depth_write = (flags & 2u) != 0;
    clear.state.stencil_write_mask = 0xffffffffu;
    clear.state.viewport[0] = 0;
    clear.state.viewport[1] = 0;
    clear.state.viewport[2] = width;
    clear.state.viewport[3] = height;
    clear.state.scissor = true;
    clear.state.scissor_box[0] = x;
    clear.state.scissor_box[1] = y;
    clear.state.scissor_box[2] = width;
    clear.state.scissor_box[3] = height;
    *out = clear;
    return true;
}

}  // namespace eu4::re::gfx

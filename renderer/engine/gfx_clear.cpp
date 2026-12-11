// `_GfxClear` CPU translation from the pinned executable.
//
// Field order on the master is fixed by the original selection: the clear
// scissor is (x at +0xbc, y at +0xc0, width at +0xb0, height at +0xac), and the
// default clear colour is (0, 0, 0, 1) when the caller passes no colour. The
// caller-supplied colour is copied unchanged when present.
// Depth and stencil are the engine's effective GL clear values (the supported
// domain is the initial 1.0 and 0); the body never calls glClearDepth or
// glClearStencil, so it does not establish them.

#include "gfx_clear.hpp"

#include <cstring>

namespace eu4::re::gfx {

namespace {

constexpr std::size_t kScissorXOffset = 0xbc;
constexpr std::size_t kScissorYOffset = 0xc0;
constexpr std::size_t kScissorWidthOffset = 0xb0;
constexpr std::size_t kScissorHeightOffset = 0xac;

uint32_t load_u32(const void *base, std::size_t offset) noexcept {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset,
                sizeof value);
    return value;
}

int32_t load_i32(const void *base, std::size_t offset) noexcept {
    int32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset,
                sizeof value);
    return value;
}

}  // namespace

bool gfx_clear_translate(const void *master, uint32_t flags, const float *color,
                         Eu4Clear *out) noexcept {
    // Admitted domain: the first full default-target clear only.
    if (master == nullptr || out == nullptr || flags != 7u) {
        return false;
    }
    const int32_t x = load_i32(master, kScissorXOffset);
    const int32_t y = load_i32(master, kScissorYOffset);
    const int32_t width = load_i32(master, kScissorWidthOffset);
    const int32_t height = load_i32(master, kScissorHeightOffset);
    const uint32_t window_width = load_u32(master, 0xa0);
    const uint32_t window_height = load_u32(master, 0xa4);
    if (x != 0 || y != 0 || width <= 0 || height <= 0 ||
        static_cast<uint32_t>(width) != window_width ||
        static_cast<uint32_t>(height) != window_height) {
        return false;
    }

    Eu4Clear clear = {};
    clear.target = EU4_NO_TARGET;
    if ((flags & 1u) != 0) clear.mask |= EU4_CLEAR_COLOR;
    if ((flags & 2u) != 0) clear.mask |= EU4_CLEAR_DEPTH;
    if ((flags & 4u) != 0) clear.mask |= EU4_CLEAR_STENCIL;
    if (color != nullptr) {
        std::memcpy(clear.color, color, sizeof clear.color);
    } else {
        clear.color[0] = 0.0f;
        clear.color[1] = 0.0f;
        clear.color[2] = 0.0f;
        clear.color[3] = 1.0f;
    }
    clear.depth = 1.0;
    clear.stencil = 0;
    clear.state.gl_captured = true;
    clear.state.color_mask[0] = clear.state.color_mask[1] = 1;
    clear.state.color_mask[2] = clear.state.color_mask[3] = 1;
    clear.state.depth_write = true;
    clear.state.stencil_write_mask = 0xffffffffu;
    /* The admitted clear covers the full default target. The engine viewport
       and scissor rectangle are verified above to equal the window extent. */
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

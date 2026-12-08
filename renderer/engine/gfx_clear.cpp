// `_GfxClear` CPU translation from the pinned executable.
//
// Field order on the master is fixed by the original selection: the clear
// scissor is (x at +0xbc, y at +0xc0, width at +0xb0, height at +0xac), and the
// default clear colour is (0, 0, 1, 0) when the caller passes no colour.
// Depth and stencil are cleared to the GL initial values (1.0 and 0); the
// original never calls glClearDepth/glClearStencil.

#include "gfx_clear.hpp"

#include <cstring>

namespace eu4::re::gfx {

namespace {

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
    if (master == nullptr || out == nullptr) return false;
    const int32_t x = load_i32(master, kScissorXOffset);
    const int32_t y = load_i32(master, kScissorYOffset);
    const int32_t width = load_i32(master, kScissorWidthOffset);
    const int32_t height = load_i32(master, kScissorHeightOffset);
    if (x < 0 || y < 0 || width < 0 || height < 0) return false;

    Eu4Clear clear = {};
    clear.target = EU4_NO_TARGET;
    if ((flags & 1u) != 0) clear.mask |= EU4_CLEAR_COLOR;
    if ((flags & 2u) != 0) clear.mask |= EU4_CLEAR_DEPTH;
    if ((flags & 4u) != 0) clear.mask |= EU4_CLEAR_STENCIL;
    if (color != nullptr) {
        clear.color[0] = color[0];
        clear.color[1] = color[1];
        clear.color[2] = color[2];
        clear.color[3] = color[3];
    } else {
        clear.color[0] = 0.0f;
        clear.color[1] = 0.0f;
        clear.color[2] = 1.0f;
        clear.color[3] = 0.0f;
    }
    clear.depth = 1.0;
    clear.stencil = 0;
    clear.state.gl_captured = true;
    clear.state.color_mask[0] = clear.state.color_mask[1] = 1;
    clear.state.color_mask[2] = clear.state.color_mask[3] = 1;
    clear.state.depth_write = true;
    clear.state.stencil_write_mask = 0xffffffffu;
    /* The canonical state descriptor requires the effective viewport. The
       clear executes over the current master viewport, which the default-target
       path sets to the target extent; the scissor rectangle is the same
       rectangle the original passes to glScissor. */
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

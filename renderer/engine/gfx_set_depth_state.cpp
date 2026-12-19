// Implementation of the reconstructed `_GfxSetDepthStencilState` CPU contract.

#include "gfx_set_depth_state.hpp"

#include <cstdio>
#include <cstring>

namespace eu4::re::gfx {

namespace {

Eu4Status fail(char *reason, std::size_t reason_size, Eu4Status status,
               const char *message) noexcept {
    if (reason != nullptr && reason_size > 0) std::snprintf(reason, reason_size, "%s", message);
    return status;
}

std::uint32_t load_u32(const void *base, std::size_t offset) noexcept {
    std::uint32_t value = 0;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof value);
    return value;
}

const void *load_ptr(const void *base, std::size_t offset) noexcept {
    const void *value = nullptr;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof value);
    return value;
}

}  // namespace

Eu4Status gfx_set_depth_state(void *const *handle, const void *state,
                              const GfxDepthStateEffects *effects,
                              char *reason, std::size_t reason_size) noexcept {
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';
    if (handle == nullptr || *handle == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null engine handle or master");
    }
    if (effects == nullptr || effects->depth_mask == nullptr ||
        effects->depth_enable == nullptr || effects->depth_func == nullptr ||
        effects->stencil_enable == nullptr || effects->stencil_mask == nullptr ||
        effects->stencil_func == nullptr || effects->stencil_op == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT,
                    "missing depth-state effect callback");
    }
    auto *master = static_cast<std::uint8_t *>(*handle);
    const void *effective = state != nullptr
        ? state
        : load_ptr(master, kGfxDepthCurrentStateOffset);
    if (effective == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "no depth state supplied or stored");
    }
    const auto *src = static_cast<const std::uint8_t *>(effective);
    void *context = effects->context;

    if (src[1] != master[kGfxDepthSnapshotOffset + 1]) {
        effects->depth_mask(context, src[1] != 0);
    }
    if (src[0] != master[kGfxDepthSnapshotOffset]) {
        effects->depth_enable(context, src[0] != 0);
    }
    const std::uint32_t depth_func = load_u32(src, 4);
    if (depth_func != load_u32(master, kGfxDepthSnapshotOffset + 4)) {
        effects->depth_func(context, depth_func);
    }
    if (src[8] != master[kGfxDepthSnapshotOffset + 8]) {
        effects->stencil_enable(context, src[8] != 0);
    }
    const std::uint32_t write_mask = load_u32(src, 0x10);
    if (write_mask != load_u32(master, kGfxDepthSnapshotOffset + 0x10)) {
        effects->stencil_mask(context, write_mask);
    }
    const std::uint32_t value_mask = load_u32(src, 0x0c);
    const std::uint32_t stencil_func = load_u32(src, 0x14);
    if (stencil_func != load_u32(master, kGfxDepthSnapshotOffset + 0x14) ||
        value_mask != load_u32(master, kGfxDepthSnapshotOffset + 0x0c)) {
        effects->stencil_func(context, stencil_func, value_mask);
    }
    const std::uint32_t stencil_fail = load_u32(src, 0x18);
    const std::uint32_t stencil_zfail = load_u32(src, 0x1c);
    const std::uint32_t stencil_zpass = load_u32(src, 0x20);
    if (stencil_fail != load_u32(master, kGfxDepthSnapshotOffset + 0x18) ||
        stencil_zfail != load_u32(master, kGfxDepthSnapshotOffset + 0x1c) ||
        stencil_zpass != load_u32(master, kGfxDepthSnapshotOffset + 0x20)) {
        effects->stencil_op(context, stencil_fail, stencil_zfail, stencil_zpass);
    }
    std::memcpy(master + kGfxDepthSnapshotOffset, src, kGfxDepthSnapshotSize);
    return EU4_OK;
}

}  // namespace eu4::re::gfx

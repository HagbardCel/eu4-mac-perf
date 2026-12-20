// Pure C++ reconstruction of `_GfxInit` state/header layout and atomic
// shutdown-before-free rollback semantics (metal-init-interface.md).

#include "gfx_init_metal.hpp"

#include "gfx_state.hpp"

#include <cstdio>
#include <cstring>

namespace eu4::re::gfx {

namespace {

constexpr std::uint32_t kGLRGBA8 = 0x8058u;
constexpr std::uint32_t kGLBGRA = 0x80e1u;
constexpr std::uint32_t kGLUnsignedByte = 0x1401u;
// The pinned GetDefault* descriptors and their admitted CPU snapshot
// conversions are distinct byte records. Only these defaults are supported.
constexpr std::uint32_t kBlendDesc[] = {0, 1, 0, 0, 1, 0, 0, 0x0f, 6};
constexpr std::uint32_t kDepthDesc[] = {1, 1, 3, 0, 0xffffffffu, 0xffffffffu, 0, 0, 0, 7};
constexpr std::uint8_t kRasterDesc[0x1a] = {2, 0, 0, 0, 2};
constexpr std::uint32_t kBlendSnap[] = {0, 1, 0, 0x8006, 1, 0, 0x8006, 0x206, 0x01010101};
constexpr std::uint32_t kDepthSnap[] = {0x101, 0x203, 0, 0xffffffffu, 0xffffffffu,
                                        0x207, 0x1e00, 0x1e00, 0x1e00};
constexpr std::uint32_t kRasterSnap[] = {0x405, 0x1b02, 0x900, 0x100};

void set_reason(char *reason, std::size_t size, const char *text) noexcept {
    if (reason != nullptr && size > 0) std::snprintf(reason, size, "%s", text);
}

void store_u32(void *p, std::size_t off, std::uint32_t v) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(p) + off, &v, sizeof v);
}

void store_ptr(void *p, std::size_t off, const void *v) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(p) + off, &v, sizeof v);
}

void *alloc_zero(const GfxInitMetalState &state, std::size_t bytes) noexcept {
    void *p = state.allocate ? state.allocate(bytes) : ::operator new(bytes, std::nothrow);
    if (p != nullptr) std::memset(p, 0, bytes);
    return p;
}

void free_block(void (*deallocate)(void *), void *p) noexcept {
    if (p == nullptr) return;
    if (deallocate) deallocate(p);
    else ::operator delete(p);
}

template <typename Desc, typename Snap, typename Fill>
bool init_default(const GfxInitMetalState &state, std::size_t rva, std::uint8_t *header,
                  const Desc &desc, const Snap &snap, Fill fill) {
    auto *dst = header + sizeof snap;
    if (state.image != nullptr) {
        auto writer = reinterpret_cast<void *(*)(void *)>(
            reinterpret_cast<std::uintptr_t>(state.image) + rva);
        writer(dst);
        if (std::memcmp(dst, &desc, sizeof desc) != 0) return false;
    } else {
        std::memcpy(dst, &desc, sizeof desc);
    }
    return fill(header, &desc) && std::memcmp(header, &snap, sizeof snap) == 0;
}

template <typename Desc, typename Snap>
int apply_default(void *master, const void *state, const Desc &desc, const Snap &snap,
                  std::size_t master_off, int force) noexcept {
    if (master == nullptr || state == nullptr) return -1;
    const auto *obj = static_cast<const std::uint8_t *>(state);
    if (std::memcmp(obj + sizeof snap, &desc, sizeof desc) != 0 ||
        std::memcmp(obj, &snap, sizeof snap) != 0) return -1;
    auto *dst = static_cast<std::uint8_t *>(master) + master_off;
    if (force || std::memcmp(dst, &snap, sizeof snap) != 0) std::memcpy(dst, &snap, sizeof snap);
    return 0;
}

// Release the entire Metal adapter before freeing engine headers so no
// deallocated header pointer can remain registered in backend metadata.
void clear_and_shutdown(void *master, Eu4LiveMetalAdapter **ctx_slot,
                        void (*deallocate)(void *), void *blend, void *depth,
                        void *raster, void *fallback) noexcept {
    if (master != nullptr) {
        store_ptr(master, kGfxInitBlendSlotOffset, nullptr);
        store_ptr(master, kGfxInitDepthSlotOffset, nullptr);
        store_ptr(master, kGfxInitRasterSlotOffset, nullptr);
        store_ptr(master, kGfxInitFallbackSlotOffset, nullptr);
        store_ptr(master, kGfxInitBackendContextOffset, nullptr);
    }
    if (ctx_slot != nullptr && *ctx_slot != nullptr) eu4_live_metal_shutdown(ctx_slot);
    free_block(deallocate, blend);
    free_block(deallocate, depth);
    free_block(deallocate, raster);
    free_block(deallocate, fallback);
}

}  // namespace

void *gfx_init_begin(GfxInitMetalState *state) noexcept {
    if (state == nullptr) return nullptr;
    void *master = alloc_zero(*state, kGfxInitMasterSize);
    if (master != nullptr) store_ptr(master, 0, master);
    state->master = master;
    return master;
}

int gfx_apply_blend(void *master, const void *state, int force) noexcept {
    return apply_default(master, state, kBlendDesc, kBlendSnap, kGfxInitBlendSnapshotOffset, force);
}

int gfx_apply_depth(void *master, const void *state, int force) noexcept {
    return apply_default(master, state, kDepthDesc, kDepthSnap, kGfxInitDepthSnapshotOffset, force);
}

int gfx_apply_raster(void *master, const void *state, int force) noexcept {
    (void)force;
    if (master == nullptr || state == nullptr ||
        static_cast<const std::uint8_t *>(master)[kGfxInitWireframeOffset] != 0) {
        return -1;
    }
    const auto *state_bytes = static_cast<const std::uint8_t *>(state);
    std::uint8_t expected[kGfxRasterStateHeaderSize] = {};
    if (!gfx_fill_raster_state(
            expected, state_bytes + kGfxRasterDescriptorOffset)) {
        return -1;
    }
    // The logical header fields must be the Init conversion of the embedded
    // descriptor; bytes 0x0e/0x0f are uninitialized padding in the original.
    if (std::memcmp(expected, state_bytes, 0x0e) != 0) return -1;
    std::memcpy(static_cast<std::uint8_t *>(master) +
                    kGfxInitRasterSnapshotOffset,
                state_bytes, 16);
    return 0;
}

int gfx_init_fill(const void *handle, GfxInitMetalState *state,
                  char *reason, std::size_t reason_size) noexcept {
    if (state == nullptr || state->master == nullptr || state->window == nullptr ||
        state->ctx == nullptr || state->width <= 0 || state->height <= 0) {
        set_reason(reason, reason_size,
                   "init inputs, positive window dimensions, window or backend context unavailable");
        if (state != nullptr) {
            clear_and_shutdown(state->master, &state->ctx, state->deallocate,
                               nullptr, nullptr, nullptr, nullptr);
        }
        return -1;
    }
    void *master = state->master;
    std::memset(master, 0, kGfxInitMasterSize);  // Deterministically zeroes +0xac..+0xc3 viewport.
    store_ptr(master, 0, master);
    store_u32(master, kGfxInitPrimitiveOffset, 4);
    store_u32(master, kGfxInitWindowSizeOffset, static_cast<std::uint32_t>(state->width));
    store_u32(master, kGfxInitWindowSizeOffset + 4, static_cast<std::uint32_t>(state->height));
    std::uint32_t field = 0;
    if (handle != nullptr) std::memcpy(&field, static_cast<const std::uint8_t *>(handle) + 0x18, sizeof field);
    store_u32(master, kGfxInitSourceOffset, field != 0 ? field : 1);
    store_ptr(master, kGfxInitWindowOffset, state->window);

    auto *blend = static_cast<std::uint8_t *>(alloc_zero(*state, kGfxBlendStateHeaderSize));
    auto *depth = blend ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxDepthStateHeaderSize)) : nullptr;
    auto *raster = depth ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxRasterStateHeaderSize)) : nullptr;
    auto *fallback = raster ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxInitFallbackHeaderSize)) : nullptr;
    auto abort_fill = [&](const char *msg) {
        set_reason(reason, reason_size, msg);
        clear_and_shutdown(master, &state->ctx, state->deallocate, blend, depth, raster, fallback);
        return -1;
    };
    if (!blend || !depth || !raster || !fallback) {
        return abort_fill("engine init header allocation failed");
    }

    if (!init_default(*state, kGfxInitBlendDescRva, blend, kBlendDesc, kBlendSnap,
                      gfx_fill_blend_state) ||
        !init_default(*state, kGfxInitDepthDescRva, depth, kDepthDesc, kDepthSnap,
                      gfx_fill_depth_state) ||
        !init_default(*state, kGfxInitRasterDescRva, raster, kRasterDesc, kRasterSnap,
                      gfx_fill_raster_state)) {
        return abort_fill("default state descriptor differs from the pinned contract");
    }
    Eu4State depth_state{};
    depth_state.depth_test = depth_state.depth_write = true;
    depth_state.depth_func = kDepthSnap[1];
    depth_state.stencil_func = kDepthSnap[5];
    depth_state.stencil_value_mask = kDepthDesc[4];
    depth_state.stencil_write_mask = kDepthDesc[5];
    depth_state.stencil_fail = depth_state.stencil_zfail = depth_state.stencil_zpass = kDepthSnap[6];
    depth_state.gl_captured = true;
    if (!eu4_live_metal_create_depth_state(state->ctx, &depth_state)) {
        return abort_fill("default depth state creation failed");
    }

    const std::uint32_t fb_vals[] = {4, 4, 0xb, 4, 4, 4, 1};
    store_u32(fallback, 0x1c, kGLRGBA8);
    store_u32(fallback, 0x20, kGLBGRA);
    store_u32(fallback, 0x24, kGLUnsignedByte);
    for (std::size_t i = 0; i < 7; ++i) {
        store_u32(fallback, kGfxInitFallbackHeaderImageOffset + i * 4, fb_vals[i]);
    }
    std::uint32_t fb_index = EU4_NO_TEXTURE_INDEX;
    char fb_reason[128] = "";
    if (eu4_live_metal_create_fallback(state->ctx, fallback, 4u, 4u, &fb_index,
                                       fb_reason, sizeof fb_reason) != 0) {
        return abort_fill(fb_reason[0] ? fb_reason : "fallback texture creation failed");
    }
    store_u32(fallback, 4, fb_index);
    const std::uint32_t max_tex = eu4_live_metal_max_texture(state->ctx);
    if (max_tex == 0) return abort_fill("max texture dimension unavailable");

    store_ptr(master, kGfxInitBlendSlotOffset, blend);
    store_ptr(master, kGfxInitDepthSlotOffset, depth);
    store_ptr(master, kGfxInitRasterSlotOffset, raster);
    store_ptr(master, kGfxInitFallbackSlotOffset, fallback);
    auto *bytes = static_cast<std::uint8_t *>(master);
    std::memcpy(bytes + kGfxInitBlendSnapshotOffset, blend, sizeof kBlendSnap);
    std::memcpy(bytes + kGfxInitDepthSnapshotOffset, depth, sizeof kDepthSnap);
    std::memcpy(bytes + kGfxInitRasterSnapshotOffset, raster, sizeof kRasterSnap);
    store_u32(master, kGfxInitCapsOffset, max_tex);
    auto *caps = static_cast<std::uint8_t *>(master) + kGfxInitCapsOffset;
    caps[4] = 1;  // ARB_texture_non_power_of_two
    caps[5] = 1;  // unconditional flag at 0x1015e9855
    caps[6] = 1;  // ARB_shader_texture_lod (prevents NO_SHADER_TEXTURE_LOD)
    store_ptr(master, kGfxInitBackendContextOffset, state->ctx);
    return 0;
}

void gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept {
    if (state == nullptr || state->master == nullptr) return;
    void *master = state->master;
    Eu4LiveMetalAdapter *ctx = state->ctx;
    void (*dealloc)(void *) = state->deallocate;
    *state = GfxInitMetalState{};
    clear_and_shutdown(master, &ctx, dealloc,
                       gfx_load_pointer(master, kGfxInitBlendSlotOffset),
                       gfx_load_pointer(master, kGfxInitDepthSlotOffset),
                       gfx_load_pointer(master, kGfxInitRasterSlotOffset),
                       gfx_load_pointer(master, kGfxInitFallbackSlotOffset));
    if (slot != nullptr && gfx_load_pointer(slot, 0) == master) store_ptr(slot, 0, nullptr);
    free_block(dealloc, master);
}

}  // namespace eu4::re::gfx

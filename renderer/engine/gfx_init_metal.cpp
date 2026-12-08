// Pure C++ reconstruction of `_GfxInit` state/header layout and atomic
// shutdown-before-free rollback semantics (metal-init-interface.md).

#include "gfx_init_metal.hpp"

#include <cstdio>
#include <cstring>

namespace eu4::re::gfx {

namespace {

constexpr std::uint32_t kGLRGBA8 = 0x8058u;
constexpr std::uint32_t kGLBGRA = 0x80e1u;
constexpr std::uint32_t kGLUnsignedByte = 0x1401u;
constexpr std::uint32_t kBlendEquationAdd = 0x8006u;
constexpr std::uint32_t kBlendMask = 0x0f0f0f0fu;
constexpr std::uint32_t kRasterBack = 0x405u;
constexpr std::uint32_t kRasterFill = 0x1b02u;
constexpr std::uint32_t kRasterWindingCW = 0x900u;

void set_reason(char *reason, std::size_t size, const char *text) noexcept {
    if (reason != nullptr && size > 0) std::snprintf(reason, size, "%s", text);
}

std::uint32_t load_u32(const void *p, std::size_t off) noexcept {
    std::uint32_t v = 0;
    std::memcpy(&v, static_cast<const std::uint8_t *>(p) + off, sizeof v);
    return v;
}

void store_u32(void *p, std::size_t off, std::uint32_t v) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(p) + off, &v, sizeof v);
}

void *load_ptr(const void *p, std::size_t off) noexcept {
    void *v = nullptr;
    std::memcpy(&v, static_cast<const std::uint8_t *>(p) + off, sizeof v);
    return v;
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

void write_desc(const GfxInitMetalState &state, std::size_t rva,
                void (*fallback)(std::uint8_t *), std::uint8_t *dst) {
    if (state.image != nullptr) {
        auto writer = reinterpret_cast<void *(*)(void *)>(
            reinterpret_cast<std::uintptr_t>(state.image) + rva);
        writer(dst);
    } else {
        fallback(dst);
    }
}

void build_blend_snap(const std::uint8_t desc[0x24], std::uint8_t snap[0x24]) {
    std::memset(snap, 0, 0x24);
    snap[0] = desc[0];
    snap[1] = desc[1];
    store_u32(snap, 4, load_u32(desc, 4));
    store_u32(snap, 8, load_u32(desc, 8));
    store_u32(snap, 0xc, kBlendEquationAdd);
    store_u32(snap, 0x10, load_u32(desc, 0x10));
    store_u32(snap, 0x14, load_u32(desc, 0x14));
    store_u32(snap, 0x18, kBlendEquationAdd);
    store_u32(snap, 0x1c, 0x200u + load_u32(desc, 0x20));
    store_u32(snap, 0x20, kBlendMask);
}

void build_depth_snap(const std::uint8_t desc[0x28], std::uint8_t snap[0x24]) {
    std::memset(snap, 0, 0x24);
    snap[0] = desc[0];
    snap[1] = load_u32(desc, 4) == 1 ? 1 : 0;
    store_u32(snap, 4, 0x200u + load_u32(desc, 8));
    snap[8] = desc[0xc];
    std::memcpy(snap + 0xc, desc + 0x10, 4);
    std::memcpy(snap + 0x10, desc + 0x14, 4);
    store_u32(snap, 0x14, 0x200u + load_u32(desc, 0x24));
    store_u32(snap, 0x18, 0x1e00u);
    store_u32(snap, 0x1c, 0x1e00u);
    store_u32(snap, 0x20, 0x1e00u);
}

void build_raster_snap(const std::uint8_t desc[0x1a], std::uint8_t snap[0x10]) {
    std::memset(snap, 0, 0x10);
    store_u32(snap, 0, kRasterBack);
    store_u32(snap, 4, kRasterFill);
    store_u32(snap, 8, kRasterWindingCW);
    snap[0xc] = desc[0x18];
    snap[0xd] = 1;
}

int apply_default(void *master, const void *state, std::size_t desc_off,
                  const std::uint8_t *exp_desc, std::size_t desc_sz, std::size_t snap_off,
                  const std::uint8_t *exp_snap, std::size_t snap_sz, int force) noexcept {
    if (master == nullptr || state == nullptr) return -1;
    const auto *obj = static_cast<const std::uint8_t *>(state);
    if (std::memcmp(obj + desc_off, exp_desc, desc_sz) != 0 ||
        std::memcmp(obj, exp_snap, snap_sz) != 0) {
        return -1;
    }
    auto *dst = static_cast<std::uint8_t *>(master) + snap_off;
    if (force || std::memcmp(dst, exp_snap, snap_sz) != 0) std::memcpy(dst, exp_snap, snap_sz);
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

void gfx_write_default_depth_stencil(std::uint8_t d[0x28]) noexcept {
    std::memset(d, 0, 0x28);
    d[0] = 1;
    store_u32(d, 4, 1);
    store_u32(d, 8, 3);
    store_u32(d, 0x10, 0xffffffffu);
    store_u32(d, 0x14, 0xffffffffu);
    store_u32(d, 0x24, 7);
}

void gfx_write_default_blend(std::uint8_t d[0x24]) noexcept {
    std::memset(d, 0, 0x24);
    store_u32(d, 4, 1);
    store_u32(d, 0x10, 1);
    store_u32(d, 0x20, 6);
}

void gfx_write_default_raster(std::uint8_t d[0x1a]) noexcept {
    const std::uint64_t factors = 0x200000002ULL;
    std::memset(d, 0, 0x1a);
    std::memcpy(d, &factors, sizeof factors);
}

bool gfx_depth_desc_to_state(const std::uint8_t desc[0x28], Eu4State *out) noexcept {
    std::uint8_t expected[0x28];
    gfx_write_default_depth_stencil(expected);
    if (desc == nullptr || out == nullptr || std::memcmp(desc, expected, sizeof expected) != 0) {
        return false;
    }
    *out = Eu4State{};
    out->depth_test = desc[0] != 0;
    out->depth_write = load_u32(desc, 4) == 1;
    out->depth_func = 0x200u + load_u32(desc, 8);
    out->stencil_test = desc[0xc] != 0;
    out->stencil_func = 0x200u + load_u32(desc, 0x24);
    out->stencil_value_mask = load_u32(desc, 0x10);
    out->stencil_write_mask = load_u32(desc, 0x14);
    out->stencil_fail = out->stencil_zfail = out->stencil_zpass = 0x1e00u;
    out->gl_captured = true;
    return true;
}

void *gfx_init_begin(GfxInitMetalState *state) noexcept {
    if (state == nullptr) return nullptr;
    void *master = alloc_zero(*state, kGfxInitMasterSize);
    if (master != nullptr) store_ptr(master, 0, master);
    state->master = master;
    return master;
}

int gfx_apply_blend(void *master, const void *state, int force) noexcept {
    std::uint8_t desc[0x24], snap[0x24];
    gfx_write_default_blend(desc);
    build_blend_snap(desc, snap);
    return apply_default(master, state, 0x24, desc, sizeof desc,
                         kGfxInitBlendSnapshotOffset, snap, sizeof snap, force);
}

int gfx_apply_depth(void *master, const void *state, int force) noexcept {
    std::uint8_t desc[0x28], snap[0x24];
    gfx_write_default_depth_stencil(desc);
    build_depth_snap(desc, snap);
    return apply_default(master, state, 0x24, desc, sizeof desc,
                         kGfxInitDepthSnapshotOffset, snap, sizeof snap, force);
}

int gfx_apply_raster(void *master, const void *state, int force) noexcept {
    if (master == nullptr || static_cast<const std::uint8_t *>(master)[kGfxInitWireframeOffset] != 0) {
        return -1;
    }
    std::uint8_t desc[0x1a], snap[0x10];
    gfx_write_default_raster(desc);
    build_raster_snap(desc, snap);
    return apply_default(master, state, 0x10, desc, sizeof desc,
                         kGfxInitRasterSnapshotOffset, snap, sizeof snap, force);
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
    std::uint32_t field = handle != nullptr ? load_u32(handle, 0x18) : 0;
    store_u32(master, kGfxInitSourceOffset, field != 0 ? field : 1);
    store_ptr(master, kGfxInitWindowOffset, state->window);

    auto *blend = static_cast<std::uint8_t *>(alloc_zero(*state, kGfxInitBlendHeaderSize));
    auto *depth = blend ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxInitDepthHeaderSize)) : nullptr;
    auto *raster = depth ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxInitRasterHeaderSize)) : nullptr;
    auto *fallback = raster ? static_cast<std::uint8_t *>(alloc_zero(*state, kGfxInitFallbackHeaderSize)) : nullptr;
    auto abort_fill = [&](const char *msg) {
        set_reason(reason, reason_size, msg);
        clear_and_shutdown(master, &state->ctx, state->deallocate, blend, depth, raster, fallback);
        return -1;
    };
    if (!blend || !depth || !raster || !fallback) {
        return abort_fill("engine init header allocation failed");
    }

    write_desc(*state, kGfxInitBlendDescRva, gfx_write_default_blend, blend + 0x24);
    write_desc(*state, kGfxInitDepthDescRva, gfx_write_default_depth_stencil, depth + 0x24);
    write_desc(*state, kGfxInitRasterDescRva, gfx_write_default_raster, raster + 0x10);
    std::uint8_t exp_b[0x24], exp_r[0x1a];
    gfx_write_default_blend(exp_b);
    gfx_write_default_raster(exp_r);
    Eu4State depth_state{};
    if (std::memcmp(blend + 0x24, exp_b, sizeof exp_b) != 0 ||
        std::memcmp(raster + 0x10, exp_r, sizeof exp_r) != 0 ||
        !gfx_depth_desc_to_state(depth + 0x24, &depth_state) ||
        !eu4_live_metal_create_depth_state(state->ctx, &depth_state)) {
        return abort_fill("default state verification or depth creation failed");
    }
    build_blend_snap(blend + 0x24, blend);
    build_depth_snap(depth + 0x24, depth);
    build_raster_snap(raster + 0x10, raster);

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
    const std::uint32_t max_tex = eu4_live_metal_max_texture(state->ctx);
    if (max_tex == 0) return abort_fill("max texture dimension unavailable");

    store_ptr(master, kGfxInitBlendSlotOffset, blend);
    store_ptr(master, kGfxInitDepthSlotOffset, depth);
    store_ptr(master, kGfxInitRasterSlotOffset, raster);
    store_ptr(master, kGfxInitFallbackSlotOffset, fallback);
    if (gfx_apply_blend(master, blend, 1) != 0 || gfx_apply_depth(master, depth, 1) != 0 ||
        gfx_apply_raster(master, raster, 1) != 0) {
        return abort_fill("default state apply failed");
    }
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
                       load_ptr(master, kGfxInitBlendSlotOffset),
                       load_ptr(master, kGfxInitDepthSlotOffset),
                       load_ptr(master, kGfxInitRasterSlotOffset),
                       load_ptr(master, kGfxInitFallbackSlotOffset));
    if (slot != nullptr && load_ptr(slot, 0) == master) store_ptr(slot, 0, nullptr);
    free_block(dealloc, master);
}

}  // namespace eu4::re::gfx

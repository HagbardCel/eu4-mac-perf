// Pure C++ implementation of the engine initialization seam
// (docs/knowledge/gfx/metal-init-interface.md).

#include "gfx_init_metal.hpp"

#include <cstdio>
#include <cstring>
#include <new>

namespace eu4::re::gfx {
namespace {

constexpr std::uint32_t kBlendEquationAdd = 0x8006u;
constexpr std::uint32_t kBlendMask = 0x01010101u;
constexpr std::uint32_t kRasterBack = 0x0405u;
constexpr std::uint32_t kRasterFill = 0x1b02u;
constexpr std::uint32_t kRasterWindingCW = 0x0900u;
constexpr std::uint32_t kGLRGBA8 = 0x8058u;
constexpr std::uint32_t kGLBGRA = 0x80e1u;
constexpr std::uint32_t kGLUnsignedByte = 0x1401u;

void store_u32(void *p, std::size_t off, std::uint32_t v) {
    std::memcpy(static_cast<std::uint8_t *>(p) + off, &v, sizeof v);
}
std::uint32_t load_u32(const void *p, std::size_t off) {
    std::uint32_t v = 0;
    std::memcpy(&v, static_cast<const std::uint8_t *>(p) + off, sizeof v);
    return v;
}
void store_ptr(void *p, std::size_t off, void *v) {
    std::memcpy(static_cast<std::uint8_t *>(p) + off, &v, sizeof v);
}
void *load_ptr(const void *p, std::size_t off) {
    void *v = nullptr;
    std::memcpy(&v, static_cast<const std::uint8_t *>(p) + off, sizeof v);
    return v;
}

void set_reason(char *reason, std::size_t cap, const char *msg) {
    if (reason != nullptr && cap > 0) std::snprintf(reason, cap, "%s", msg);
}

void *alloc_zero(const GfxInitEnv &env, std::size_t bytes) noexcept {
    void *p = env.allocate ? env.allocate(bytes) : ::operator new(bytes, std::nothrow);
    if (p != nullptr) std::memset(p, 0, bytes);
    return p;
}

void free_block(const GfxInitEnv &env, void *p) noexcept {
    if (p == nullptr) return;
    if (env.deallocate) env.deallocate(p);
    else ::operator delete(p);
}

void write_desc(const GfxInitEnv &env, std::size_t rva, void (*fallback)(std::uint8_t *),
                std::uint8_t *dst) {
    if (env.image != nullptr) {
        auto writer = reinterpret_cast<void *(*)(void *)>(
            reinterpret_cast<std::uintptr_t>(env.image) + rva);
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
    if (force || std::memcmp(dst, exp_snap, snap_sz) != 0) {
        std::memcpy(dst, exp_snap, snap_sz);
    }
    return 0;
}

bool clear_and_free(void *master, GfxInitEnv &env, void *blend, void *depth, void *raster,
                    void *fallback, bool fallback_live, bool full_shutdown) noexcept {
    bool clean = true;
    if (master != nullptr) {
        store_ptr(master, kGfxInitBlendSlotOffset, nullptr);
        store_ptr(master, kGfxInitDepthSlotOffset, nullptr);
        store_ptr(master, kGfxInitRasterSlotOffset, nullptr);
        store_ptr(master, kGfxInitFallbackSlotOffset, nullptr);
        store_ptr(master, kGfxInitBackendContextOffset, nullptr);
    }
    if (full_shutdown && env.shutdown_ctx != nullptr) {
        void *ctx = env.ctx;
        env.ctx = nullptr;
        env.shutdown_ctx(&ctx);
    } else if (fallback_live && fallback != nullptr) {
        clean = env.retire_fallback != nullptr && env.retire_fallback(env.ctx, fallback);
    }
    free_block(env, blend);
    free_block(env, depth);
    free_block(env, raster);
    free_block(env, fallback);
    return clean;
}

}  // namespace

void gfx_write_default_depth_stencil(std::uint8_t d[0x28]) noexcept {
    const std::uint64_t depth_word = 0x300000001ULL;
    const std::uint32_t mask = 0xffffffffu;
    const std::uint64_t stencil_word = 0x700000000ULL;
    std::memset(d, 0, 0x28);
    d[0] = 1;
    std::memcpy(d + 4, &depth_word, sizeof depth_word);
    std::memcpy(d + 0x10, &mask, sizeof mask);
    std::memcpy(d + 0x14, &mask, sizeof mask);
    std::memcpy(d + 0x20, &stencil_word, sizeof stencil_word);
}

void gfx_write_default_blend(std::uint8_t d[0x24]) noexcept {
    static constexpr std::uint8_t kAt4[16] = {1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0};
    static constexpr std::uint8_t kAt14[16] = {0, 0, 0, 0, 0, 0, 0, 0, 0x0f, 0, 0, 0, 6, 0, 0, 0};
    std::memset(d, 0, 0x24);
    std::memcpy(d + 4, kAt4, sizeof kAt4);
    std::memcpy(d + 0x14, kAt14, sizeof kAt14);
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

void *gfx_init_begin(const GfxInitEnv &env) noexcept {
    void *master = alloc_zero(env, kGfxInitMasterSize);
    if (master != nullptr) store_ptr(master, 0, master);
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

int gfx_init_fill(void *master, const void *handle, const GfxInitEnv &env,
                  GfxInitMetalState *state, char *reason, std::size_t reason_size) noexcept {
    if (master == nullptr || state == nullptr || env.window == nullptr || env.ctx == nullptr) {
        set_reason(reason, reason_size, "init inputs, window or backend context unavailable");
        return -1;
    }
    *state = GfxInitMetalState{master, false, false, env};
    std::memset(master, 0, kGfxInitMasterSize);
    store_ptr(master, 0, master);
    store_u32(master, kGfxInitPrimitiveOffset, 4);
    store_u32(master, kGfxInitWindowSizeOffset, static_cast<std::uint32_t>(env.width));
    store_u32(master, kGfxInitWindowSizeOffset + 4, static_cast<std::uint32_t>(env.height));
    std::uint32_t field = handle != nullptr ? load_u32(handle, 0x18) : 0;
    store_u32(master, kGfxInitSourceOffset, field != 0 ? field : 1);
    store_ptr(master, kGfxInitWindowOffset, env.window);

    std::uint8_t *blend = static_cast<std::uint8_t *>(alloc_zero(env, kGfxInitBlendHeaderSize));
    std::uint8_t *depth = blend ? static_cast<std::uint8_t *>(alloc_zero(env, kGfxInitDepthHeaderSize)) : nullptr;
    std::uint8_t *raster = depth ? static_cast<std::uint8_t *>(alloc_zero(env, kGfxInitRasterHeaderSize)) : nullptr;
    std::uint8_t *fallback = raster ? static_cast<std::uint8_t *>(alloc_zero(env, kGfxInitFallbackHeaderSize)) : nullptr;
    auto abort_fill = [&](const char *msg, bool fb_live) {
        set_reason(reason, reason_size, msg);
        clear_and_free(master, state->env, blend, depth, raster, fallback, fb_live, false);
        return -1;
    };
    if (!blend || !depth || !raster || !fallback) {
        return abort_fill("engine init header allocation failed", false);
    }

    write_desc(env, kGfxInitBlendDescRva, gfx_write_default_blend, blend + 0x24);
    write_desc(env, kGfxInitDepthDescRva, gfx_write_default_depth_stencil, depth + 0x24);
    write_desc(env, kGfxInitRasterDescRva, gfx_write_default_raster, raster + 0x10);
    std::uint8_t exp_b[0x24], exp_r[0x1a];
    gfx_write_default_blend(exp_b);
    gfx_write_default_raster(exp_r);
    Eu4State depth_state{};
    if (std::memcmp(blend + 0x24, exp_b, sizeof exp_b) != 0 ||
        std::memcmp(raster + 0x10, exp_r, sizeof exp_r) != 0 ||
        !gfx_depth_desc_to_state(depth + 0x24, &depth_state) ||
        env.create_depth_state == nullptr || !env.create_depth_state(env.ctx, depth_state)) {
        return abort_fill("default state verification or depth creation failed", false);
    }
    build_blend_snap(blend + 0x24, blend);
    build_depth_snap(depth + 0x24, depth);
    build_raster_snap(raster + 0x10, raster);

    store_u32(fallback, 0x1c, kGLRGBA8);
    store_u32(fallback, 0x20, kGLBGRA);
    store_u32(fallback, 0x24, kGLUnsignedByte);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset, 4);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 4, 4);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 8, 0xb);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 0xc, 4);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 0x10, 4);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 0x14, 4);
    store_u32(fallback, kGfxInitFallbackHeaderImageOffset + 0x18, 1);
    if (env.create_fallback == nullptr || env.create_fallback(env.ctx, fallback) != 0) {
        return abort_fill("fallback texture creation failed", false);
    }
    if (env.max_texture_dimension == 0) {
        return abort_fill("max texture dimension unavailable", true);
    }

    store_ptr(master, kGfxInitBlendSlotOffset, blend);
    store_ptr(master, kGfxInitDepthSlotOffset, depth);
    store_ptr(master, kGfxInitRasterSlotOffset, raster);
    store_ptr(master, kGfxInitFallbackSlotOffset, fallback);
    if (gfx_apply_blend(master, blend, 1) != 0 || gfx_apply_depth(master, depth, 1) != 0 ||
        gfx_apply_raster(master, raster, 1) != 0) {
        return abort_fill("default state apply failed", true);
    }
    store_u32(master, kGfxInitCapsOffset, env.max_texture_dimension);
    auto *caps = static_cast<std::uint8_t *>(master) + kGfxInitCapsOffset;
    caps[4] = 1;  // +0x18c ARB_texture_non_power_of_two
    caps[5] = 1;  // +0x18d unconditional flag at 0x1015e9855
    caps[6] = 1;  // +0x18e ARB_shader_texture_lod (prevents NO_SHADER_TEXTURE_LOD)
    // +0x18f..+0x192 stay 0: instancing, base-vertex, multisample unimplemented.
    store_ptr(master, kGfxInitBackendContextOffset, env.ctx);
    state->fallback_live = true;
    state->succeeded = true;
    return 0;
}

bool gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept {
    if (state == nullptr || state->master == nullptr) return true;
    void *master = state->master;
    const bool full_shutdown = state->succeeded;
    const bool fallback_live = state->fallback_live;
    GfxInitEnv env = state->env;
    state->succeeded = false;
    state->fallback_live = false;
    state->master = nullptr;
    state->env = GfxInitEnv{};
    bool clean = clear_and_free(master, env,
                                load_ptr(master, kGfxInitBlendSlotOffset),
                                load_ptr(master, kGfxInitDepthSlotOffset),
                                load_ptr(master, kGfxInitRasterSlotOffset),
                                load_ptr(master, kGfxInitFallbackSlotOffset),
                                fallback_live, full_shutdown);
    if (slot != nullptr && load_ptr(slot, 0) == master) {
        store_ptr(slot, 0, nullptr);
    }
    free_block(env, master);
    return clean;
}

}  // namespace eu4::re::gfx

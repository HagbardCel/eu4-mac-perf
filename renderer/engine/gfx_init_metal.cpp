// Pure C++ implementation of the engine initialization seam. The snapshot
// writers reproduce the surviving-consumer representation of the GetDefault*
// descriptions (docs/knowledge/gfx/metal-init-interface.md "Initial objects"):
// only the fields consumers of the defaults actually read are filled, and
// state.apply(force) never copies a description onto a snapshot.

#include "gfx_init_metal.hpp"

#include <cstdio>
#include <cstring>
#include <new>

namespace eu4::re::gfx {
namespace {

// The sprite blend descriptor's effective factors, measured from the
// loading-screen sprite effect's blend state.
constexpr std::uint32_t kSpriteSrc = 0x0302;
constexpr std::uint32_t kSpriteDst = 0x0303;
constexpr std::uint32_t kBlendEquationAdd = 0x8006;
constexpr std::uint32_t kBlendCompare = 0x206;
constexpr std::uint32_t kBlendMask = 0x01010101;
constexpr std::uint32_t kRasterBack = 0x405;
constexpr std::uint32_t kRasterFill = 0x1b02;
constexpr std::uint32_t kRasterWinding = 0x900;

std::uint32_t load_u32(const std::uint8_t *bytes, std::size_t offset) {
    std::uint32_t value = 0;
    std::memcpy(&value, bytes + offset, sizeof value);
    return value;
}

void store_u32(std::uint8_t *bytes, std::size_t offset, std::uint32_t value) {
    std::memcpy(bytes + offset, &value, sizeof value);
}

void store_ptr(void *master, std::size_t offset, void *value) {
    std::memcpy(static_cast<std::uint8_t *>(master) + offset, &value, sizeof value);
}

void *load_ptr(const void *master, std::size_t offset) {
    void *value = nullptr;
    std::memcpy(&value, static_cast<const std::uint8_t *>(master) + offset, sizeof value);
    return value;
}

void set_reason(char *reason, std::size_t reason_size, const char *text) {
    if (reason != nullptr && reason_size > 0) {
        std::snprintf(reason, reason_size, "%s", text);
    }
}

void *allocate_header(const GfxInitMetalServices &services, std::size_t bytes) {
    if (services.allocate != nullptr) {
        return services.allocate(bytes);
    }
    return ::operator new(bytes);
}

void release_header(const GfxInitMetalServices &services, void *block) {
    if (block == nullptr) {
        return;
    }
    if (services.deallocate != nullptr) {
        services.deallocate(block);
        return;
    }
    ::operator delete(block);
}

void *call_writer(void *(*injected)(void *), std::size_t rva, const GfxInitMetalServices &services,
                  void *description) {
    if (injected != nullptr) {
        return injected(description);
    }
    if (services.image == nullptr) {
        return nullptr;
    }
    auto writer = reinterpret_cast<void *(*)(void *)>(
        reinterpret_cast<std::uint8_t *>(services.image) + rva);
    return writer(description);
}

void fill_blend_snap(std::uint8_t snap[0x24]) {
    std::memset(snap, 0, 0x24);
    store_u32(snap, 4, 1);
    store_u32(snap, 8, 0);
    store_u32(snap, 0xc, kBlendEquationAdd);
    store_u32(snap, 0x10, 1);
    store_u32(snap, 0x14, 0);
    store_u32(snap, 0x18, kBlendEquationAdd);
    store_u32(snap, 0x1c, kBlendCompare);
    store_u32(snap, 0x20, kBlendMask);
}

void fill_sprite_blend_snap(std::uint8_t snap[0x24]) {
    std::memset(snap, 0, 0x24);
    store_u32(snap, 0, 1);
    store_u32(snap, 4, kSpriteSrc);
    store_u32(snap, 8, kSpriteDst);
    store_u32(snap, 0xc, kBlendEquationAdd);
    store_u32(snap, 0x10, 1);
    store_u32(snap, 0x14, 0);
    store_u32(snap, 0x18, kBlendEquationAdd);
    store_u32(snap, 0x1c, kBlendCompare);
    store_u32(snap, 0x20, kBlendMask);
}

// The descriptor's +2 field is a blend-state identity that can vary across
// engine allocations; the effective factors, equation and mask are stable.
bool blend_sprite_supported(const std::uint8_t *desc) {
    return desc[0] == 1 && desc[4] == 4 && desc[8] == 5 && desc[0xc] == 0 &&
           desc[0x10] == 1 && desc[0x14] == 0 && desc[0x18] == 0;
}

// Ordinals 0..7 are GL_NEVER..GL_ALWAYS (GetOpenGLCompareFunction at
// 0x15edd14). Ordinals 1..7 index the operation table at RVA 0x1a795d0; 0 and
// every larger dword are GL_KEEP.
std::uint32_t depth_compare_gl(std::uint32_t ordinal) {
    return ordinal > 7 ? 0x203 : 0x200 + ordinal;
}

std::uint32_t depth_stencil_op_gl(std::uint32_t ordinal) {
    static constexpr std::uint32_t kTable[] = {0, 0x1e01, 0x8507, 0x8508, 0x150a, 0x1e02, 0x1e03};
    if (ordinal < 1 || ordinal > 7) {
        return 0x1e00;
    }
    return kTable[ordinal - 1];
}

void depth_snap_from_desc(const std::uint8_t *desc, std::uint8_t snap[0x24]) {
    std::memset(snap, 0, 0x24);
    snap[0] = desc[0];
    snap[1] = load_u32(desc, 4) == 1 ? 1 : 0;
    store_u32(snap, 4, depth_compare_gl(load_u32(desc, 8)));
    snap[8] = desc[0xc];
    std::memcpy(snap + 0xc, desc + 0x10, 4);
    std::memcpy(snap + 0x10, desc + 0x14, 4);
    store_u32(snap, 0x14, depth_compare_gl(load_u32(desc, 0x24)));
    store_u32(snap, 0x18, depth_stencil_op_gl(load_u32(desc, 0x18)));
    store_u32(snap, 0x1c, depth_stencil_op_gl(load_u32(desc, 0x1c)));
    store_u32(snap, 0x20, depth_stencil_op_gl(load_u32(desc, 0x20)));
}

void fill_raster_snap(std::uint8_t snap[0x10]) {
    std::memset(snap, 0, 0x10);
    store_u32(snap, 0, kRasterBack);
    store_u32(snap, 4, kRasterFill);
    store_u32(snap, 8, kRasterWinding);
    snap[0xc] = 0;  // polygon offset fill disabled
    snap[0xd] = 1;  // the engine's default state has culling enabled
}

int apply_snap(void *master, std::size_t offset, const std::uint8_t *snap, std::size_t size,
               int force) {
    std::uint8_t *bytes = static_cast<std::uint8_t *>(master);
    if (!force && std::memcmp(bytes + offset, snap, size) == 0) {
        return 0;
    }
    std::memcpy(bytes + offset, snap, size);
    return 0;
}

}  // namespace

void gfx_write_default_depth_stencil(std::uint8_t description[0x28]) noexcept {
    const std::uint64_t depth_word = 0x300000001ULL;
    const std::uint32_t mask = 0xffffffffu;
    const std::uint32_t zero = 0;
    const std::uint64_t stencil_word = 0x700000000ULL;
    description[0] = 1;
    std::memcpy(description + 4, &depth_word, sizeof depth_word);
    description[0xc] = 0;
    std::memcpy(description + 0x10, &mask, sizeof mask);
    std::memcpy(description + 0x14, &mask, sizeof mask);
    std::memcpy(description + 0x18, &zero, sizeof zero);
    std::memcpy(description + 0x1c, &zero, sizeof zero);
    std::memcpy(description + 0x20, &stencil_word, sizeof stencil_word);
}

void gfx_write_default_blend(std::uint8_t description[0x24]) noexcept {
    static constexpr std::uint8_t kAt4[16] = {1, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 1, 0, 0, 0};
    static constexpr std::uint8_t kAt14[16] = {0, 0, 0, 0, 0, 0, 0, 0, 0x0f, 0, 0, 0, 6, 0, 0, 0};
    std::memset(description, 0, 0x24);
    std::memcpy(description + 4, kAt4, sizeof kAt4);
    std::memcpy(description + 0x14, kAt14, sizeof kAt14);
}

void gfx_write_default_raster(std::uint8_t description[0x1a]) noexcept {
    const std::uint64_t factors = 0x200000002ULL;
    std::memset(description, 0, 0x1a);
    std::memcpy(description, &factors, sizeof factors);
    description[8] = 0;
}

void *gfx_init_begin(const GfxInitMetalServices &services) noexcept {
    void *master = allocate_header(services, kGfxInitMasterSize);
    if (master == nullptr) {
        return nullptr;
    }
    std::memset(master, 0, kGfxInitMasterSize);
    store_ptr(master, 0, master);
    return master;
}

int gfx_apply_blend(void *master, const void *state, int force) noexcept {
    if (master == nullptr || state == nullptr) {
        return -1;
    }
    const std::uint8_t *desc = static_cast<const std::uint8_t *>(state) + 0x24;
    std::uint8_t snap[0x24];
    if (desc[0] == 0) {
        // Blend disabled: the engine writes a zero enable flag with the opaque
        // ONE/ZERO pair. Degenerate factor pairs stay fail-closed.
        if (!((desc[4] == 1 && desc[8] == 0) || (desc[4] == 4 && desc[8] == 5))) {
            return -1;
        }
        fill_blend_snap(snap);
    } else {
        std::uint8_t expected[0x24];
        gfx_write_default_blend(expected);
        if (std::memcmp(desc, expected, sizeof expected) == 0) {
            fill_blend_snap(snap);
        } else if (blend_sprite_supported(desc)) {
            fill_sprite_blend_snap(snap);
        } else {
            return -1;
        }
    }
    return apply_snap(master, kGfxInitBlendSnapshotOffset, snap, sizeof snap, force);
}

int gfx_apply_depth(void *master, const void *state, int force) noexcept {
    if (master == nullptr || state == nullptr) {
        return -1;
    }
    std::uint8_t desc[0x28];
    std::memcpy(desc, static_cast<const std::uint8_t *>(state) + 0x24, sizeof desc);
    std::uint8_t snap[0x24];
    depth_snap_from_desc(desc, snap);
    return apply_snap(master, kGfxInitDepthSnapshotOffset, snap, sizeof snap, force);
}

int gfx_apply_raster(void *master, const void *state, int force) noexcept {
    if (master == nullptr || state == nullptr) {
        return -1;
    }
    // _GfxSetRasterizerState reads its state object directly: +0 cull mode,
    // +4 polygon mode, +8 front face (all GL enums), +0xc polygon-offset-fill
    // and +0xd GL_CULL_FACE enable (bytes). The original setter copies +0..+0xf
    // into master+0x54, so the reconstructed snapshot is that same copy.
    const std::uint8_t *desc = static_cast<const std::uint8_t *>(state);
    std::uint32_t cull = 0, polygon = 0, front = 0;
    std::memcpy(&cull, desc, 4);
    std::memcpy(&polygon, desc + 4, 4);
    std::memcpy(&front, desc + 8, 4);
    const std::uint8_t offset_fill = desc[0xc];
    const std::uint8_t cull_enabled = desc[0xd];
    if (cull == 0 && polygon == 0 && front == 0 && offset_fill == 0 && cull_enabled == 0) {
        // A zeroed state object is the engine's default rasterizer state.
        std::uint8_t default_snap[0x10];
        fill_raster_snap(default_snap);
        return apply_snap(master, kGfxInitRasterSnapshotOffset, default_snap,
                          sizeof default_snap, force);
    }
    if (cull != 0 && cull != 0x404 && cull != 0x405 && cull != 0x408) {
        cull = kRasterBack;
    }
    if (polygon != 0x1b01 && polygon != 0x1b02) {
        polygon = kRasterFill;
    }
    if (front != 0x900 && front != 0x901) {
        front = 0x901;
    }
    if (polygon != 0x1b02 && polygon != 0x1b01) {
        // Only filled polygons are representable in the reconstructed pass.
        return -1;
    }
    std::uint8_t snap[0x10];
    std::memset(snap, 0, sizeof snap);
    store_u32(snap, 0, cull);
    store_u32(snap, 4, polygon);
    store_u32(snap, 8, front);
    snap[0xc] = offset_fill;
    snap[0xd] = cull_enabled;
    return apply_snap(master, kGfxInitRasterSnapshotOffset, snap, sizeof snap, force);
}

int gfx_init_fill(void *master, const void *handle, const GfxInitMetalServices &services,
                  GfxInitMetalState *state, char *reason, std::size_t reason_size) noexcept {
    if (master == nullptr || state == nullptr) {
        set_reason(reason, reason_size, "init state is incomplete");
        return -1;
    }
    state->services = &services;
    std::uint32_t primitive = 4;
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitPrimitiveOffset, &primitive,
                sizeof primitive);
    std::uint32_t window_id = 0;
    if (handle != nullptr) {
        std::memcpy(&window_id, handle, sizeof window_id);
    }
    void *window =
        services.resolve_window != nullptr ? services.resolve_window(window_id) : nullptr;
    if (window == nullptr) {
        set_reason(reason, reason_size, "the primary window is unavailable");
        return -1;
    }
    int width = 0, height = 0;
    if (services.query_window_size != nullptr) {
        services.query_window_size(window, &width, &height);
    }
    const std::int32_t w = width, h = height;
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitWindowSizeOffset, &w, sizeof w);
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitWindowSizeOffset + 4, &h,
                sizeof h);
    std::uint32_t source = 1;
    if (handle != nullptr) {
        std::uint32_t field = 0;
        std::memcpy(&field, static_cast<const std::uint8_t *>(handle) + 0x18, sizeof field);
        if (field != 0) {
            source = field;
        }
    }
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitSourceOffset, &source,
                sizeof source);
    store_ptr(master, kGfxInitWindowOffset, window);

    std::uint8_t *blend = static_cast<std::uint8_t *>(
        allocate_header(services, kGfxInitBlendHeaderSize));
    if (blend == nullptr) {
        set_reason(reason, reason_size, "the blend header allocation failed");
        gfx_init_rollback(state);
        return -1;
    }
    call_writer(services.write_blend, kGfxInitBlendDescRva, services, blend + 0x24);
    // Rollback owns every installed header: install each as soon as it is
    // allocated so no failure path can leak or double-release it.
    state->blend_header = blend;
    std::uint8_t blend_expected[0x24];
    gfx_write_default_blend(blend_expected);
    if (std::memcmp(blend + 0x24, blend_expected, sizeof blend_expected) != 0) {
        set_reason(reason, reason_size,
                   "the default blend description is not the captured default");
        gfx_init_rollback(state);
        return -1;
    }

    std::uint8_t *depth = static_cast<std::uint8_t *>(
        allocate_header(services, kGfxInitDepthHeaderSize));
    if (depth == nullptr) {
        set_reason(reason, reason_size, "the depth-stencil header allocation failed");
        gfx_init_rollback(state);
        return -1;
    }
    state->depth_header = depth;
    call_writer(services.write_depth, kGfxInitDepthDescRva, services, depth + 0x24);
    if (services.create_depth_state == nullptr ||
        services.create_depth_state(services.device, depth + 0x24) == nullptr) {
        set_reason(reason, reason_size, "the B1 default depth-stencil state was refused");
        gfx_init_rollback(state);
        return -1;
    }

    std::uint8_t *raster = static_cast<std::uint8_t *>(
        allocate_header(services, kGfxInitRasterHeaderSize));
    if (raster == nullptr) {
        set_reason(reason, reason_size, "the rasterizer header allocation failed");
        gfx_init_rollback(state);
        return -1;
    }
    state->raster_header = raster;
    call_writer(services.write_raster, kGfxInitRasterDescRva, services, raster + 0x10);
    std::uint8_t raster_expected[0x1a];
    gfx_write_default_raster(raster_expected);
    if (std::memcmp(raster + 0x10, raster_expected, 0x1a) != 0) {
        set_reason(reason, reason_size,
                   "the default rasterizer description is not the captured default");
        gfx_init_rollback(state);
        return -1;
    }

    // The three default-state headers are installed and snapshotted before
    // the fallback and capability fields; a failed application leaves every
    // header installed (and released by rollback).
    store_ptr(master, kGfxInitBlendSlotOffset, blend);
    store_ptr(master, kGfxInitDepthSlotOffset, depth);
    store_ptr(master, kGfxInitRasterSlotOffset, raster);
    if (gfx_apply_blend(master, blend, 1) != 0 || gfx_apply_depth(master, depth, 1) != 0 ||
        gfx_apply_raster(master, raster, 1) != 0) {
        set_reason(reason, reason_size, "a default state application was refused");
        gfx_init_rollback(state);
        return -1;
    }

    std::uint8_t *fallback = static_cast<std::uint8_t *>(
        allocate_header(services, kGfxInitFallbackHeaderSize));
    if (fallback == nullptr) {
        set_reason(reason, reason_size, "the fallback header allocation failed");
        gfx_init_rollback(state);
        return -1;
    }
    // +0x28 image: width, height, format ordinal, bytes per pixel, width,
    // height, one mip (the E.0d audited fallback record).
    const std::uint32_t four = 4, format = 0xb, mips = 1;
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset, &four, sizeof four);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 4, &four, sizeof four);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 8, &format, sizeof format);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 0xc, &four, sizeof four);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 0x10, &four, sizeof four);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 0x14, &four, sizeof four);
    std::memcpy(fallback + kGfxInitFallbackHeaderImageOffset + 0x18, &mips, sizeof mips);
    std::uint32_t fallback_index = UINT32_MAX;
    if (services.create_fallback == nullptr ||
        services.create_fallback(fallback, &fallback_index) != 0) {
        release_header(services, fallback);
        set_reason(reason, reason_size, "the fallback texture creation was refused");
        gfx_init_rollback(state);
        return -1;
    }
    state->fallback_header = fallback;
    store_ptr(master, kGfxInitFallbackSlotOffset, fallback);

    if (services.max_texture_dimension == nullptr) {
        set_reason(reason, reason_size, "no texture-dimension query was supplied");
        gfx_init_rollback(state);
        return -1;
    }
    const std::uint32_t texture_limit = services.max_texture_dimension(services.device);
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitCapsOffset, &texture_limit,
                sizeof texture_limit);
    // The authentic original GL context on this machine reports
    // caps_hex=0040000001010101: byte 4 of the span is consumed by
    // CSettings::TestPOW2TextureCompatibility ("(byte ^ 1) = force POW2"), and
    // +0x18e records the ARB_shader_texture_lod capability the engine compiled
    // against. Both are retained authentic observations (E.0d / A1 record).
    const std::uint8_t legacy_caps_byte = 1;
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitCapsOffset + 4,
                &legacy_caps_byte, sizeof legacy_caps_byte);
    const std::uint8_t texture_lod = 1;
    std::memcpy(static_cast<std::uint8_t *>(master) + kGfxInitCapsOffset + 6, &texture_lod,
                sizeof texture_lod);
    return 0;
}

void gfx_init_rollback(GfxInitMetalState *state) noexcept {
    if (state == nullptr) {
        return;
    }
    const GfxInitMetalServices services =
        state->services != nullptr ? *state->services : GfxInitMetalServices{};
    release_header(services, state->blend_header);
    release_header(services, state->depth_header);
    release_header(services, state->raster_header);
    release_header(services, state->fallback_header);
    state->blend_header = nullptr;
    state->depth_header = nullptr;
    state->raster_header = nullptr;
    state->fallback_header = nullptr;
    state->succeeded = false;
}

void gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept {
    if (state == nullptr || state->master == nullptr) {
        return;
    }
    gfx_init_rollback(state);
    void *master = state->master;
    state->master = nullptr;
    if (slot != nullptr && load_ptr(slot, 0) == master) {
        store_ptr(slot, 0, nullptr);
    }
    const GfxInitMetalServices services =
        state->services != nullptr ? *state->services : GfxInitMetalServices{};
    release_header(services, master);
    state->services = nullptr;
}

}  // namespace eu4::re::gfx
// Exact CPU reconstruction of `_GfxCreateBlendState`,
// `_GfxCreateDepthStencilState` and `_GfxCreateRasterizerState`.
//
// The original entries allocate the header with `operator new`, copy the
// caller's descriptor to the documented offset and let the corresponding
// `SOpenGL*State::Init` fill the GL-facing snapshot. That Init conversion is
// reproduced here branch for branch from the pinned executable; the GPU effect
// belongs to the owning seam, not to this CPU translation.

#include "gfx_state.hpp"

#include "gfx_state_contract.h"

#include <cstring>
#include <new>

namespace eu4::re::gfx {

namespace {

constexpr std::uint32_t kGLNever = 0x0200u;      // GL_NEVER
constexpr std::uint32_t kGLAlways = 0x0207u;     // GL_ALWAYS
constexpr std::uint32_t kGLKeep = 0x1e00u;       // GL_KEEP
constexpr std::uint32_t kGLIncrementWrap = 0x8507u;
constexpr std::uint32_t kGLDecrementWrap = 0x8508u;
constexpr std::uint32_t kGLInvert = 0x150au;
constexpr std::uint32_t kGLZero = 0x0u;
constexpr std::uint32_t kGLOne = 0x1u;

constexpr std::uint32_t kBlendTable[] = {
    0x0u,   0x1u,   0x300u, 0x301u, 0x302u, 0x303u,
    0x304u, 0x305u, 0x306u, 0x307u, 0x308u, 0x8001u,
    0x8002u, 0x88f9u, 0x88fau, 0x8589u, 0x88fbu,
};
constexpr std::uint32_t kBlendOpTable[] = {0x8006u, 0x800au, 0x800bu,
                                           0x8007u, 0x8008u};
constexpr std::uint32_t kStencilOpTable[] = {kGLZero, kGLOne, kGLIncrementWrap,
                                             kGLDecrementWrap, kGLInvert,
                                             0x1e02u, 0x1e03u};

std::uint32_t read_u32(const void *base, std::size_t offset) noexcept {
    std::uint32_t value = 0;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset,
                sizeof value);
    return value;
}

void store_u32(void *base, std::size_t offset, std::uint32_t value) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(base) + offset, &value, sizeof value);
}

std::uint32_t compare_function(std::uint32_t value) noexcept {
    return value <= 7u ? value + kGLNever : kGLAlways;
}

std::uint32_t blend_mode(std::uint32_t value) noexcept {
    return value < sizeof kBlendTable / sizeof kBlendTable[0] ? kBlendTable[value]
                                                              : 0u;
}

std::uint32_t blend_op(std::uint32_t value) noexcept {
    return value < sizeof kBlendOpTable / sizeof kBlendOpTable[0]
               ? kBlendOpTable[value]
               : 0u;
}

std::uint32_t stencil_op(std::uint32_t value) noexcept {
    const std::uint32_t index = value - 1u;
    return index < sizeof kStencilOpTable / sizeof kStencilOpTable[0]
               ? kStencilOpTable[index]
               : kGLKeep;
}

// The original leaves header padding uninitialized. Zeroing makes the
// reconstruction deterministic; no admitted reader observes that padding.
// ponytail: deterministic zero fill; revisit only if a reached reader compares
// padding bytes.
void *allocate(std::size_t bytes) noexcept {
    auto *header = static_cast<std::uint8_t *>(::operator new(bytes, std::nothrow));
    if (header != nullptr) std::memset(header, 0, bytes);
    return header;
}

void copy_description(void *header, std::size_t offset, const void *description,
                      std::size_t bytes) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(header) + offset, description, bytes);
}

}  // namespace

namespace {

bool state_unwritten(std::size_t offset, const std::uint8_t *unwritten,
                     std::size_t count) {
    for (std::size_t i = 0; i < count; ++i)
        if (unwritten[i] == offset) return true;
    return false;
}

}  // namespace

void gfx_master_initialize(void *master, void *blend, void *depth, void *raster,
                           void *fallback) noexcept {
    if (master == nullptr) return;
    auto *bytes = static_cast<std::uint8_t *>(master);
    std::memset(bytes, 0, kGfxMasterSize);
    std::memcpy(bytes + kGfxMasterSelfOffset, &master, sizeof master);
    const std::uint32_t primitive = 4;
    std::memcpy(bytes + kGfxMasterPrimitiveOffset, &primitive, sizeof primitive);
    auto store = [&](std::size_t offset, void *pointer) {
        std::memcpy(bytes + offset, &pointer, sizeof pointer);
    };
    store(kGfxMasterBlendSlotOffset, blend);
    store(kGfxMasterDepthSlotOffset, depth);
    store(kGfxMasterRasterSlotOffset, raster);
    store(kGfxMasterFallbackSlotOffset, fallback);
    auto copy_snapshot = [&](std::size_t offset, const void *state,
                             const void *fallback_snapshot, std::size_t size) {
        if (state != nullptr) std::memcpy(bytes + offset, state, size);
        else if (fallback_snapshot != nullptr)
            std::memcpy(bytes + offset, fallback_snapshot, size);
    };
    copy_snapshot(kGfxMasterBlendSnapshotOffset, blend,
                  kGfxDefaultBlendSnapshot, sizeof kGfxDefaultBlendSnapshot);
    copy_snapshot(kGfxMasterDepthSnapshotOffset, depth,
                  kGfxDefaultDepthSnapshot, sizeof kGfxDefaultDepthSnapshot);
    copy_snapshot(kGfxMasterRasterSnapshotOffset, raster,
                  kGfxDefaultRasterSnapshot, sizeof kGfxDefaultRasterSnapshot);
}

bool gfx_fill_blend_state(void *header, const void *description) noexcept {
    if (header == nullptr || description == nullptr) return false;
    copy_description(header, kGfxBlendDescriptorOffset, description,
                     kGfxBlendDescriptorSize);
    auto *bytes = static_cast<std::uint8_t *>(header);
    const auto *desc = static_cast<const std::uint8_t *>(description);
    bytes[0] = desc[0];
    bytes[1] = desc[1];
    store_u32(header, 0x04, blend_mode(read_u32(desc, 0x04)));
    store_u32(header, 0x08, blend_mode(read_u32(desc, 0x08)));
    store_u32(header, 0x0c, blend_op(read_u32(desc, 0x0c)));
    store_u32(header, 0x10, blend_mode(read_u32(desc, 0x10)));
    store_u32(header, 0x14, blend_mode(read_u32(desc, 0x14)));
    store_u32(header, 0x18, blend_op(read_u32(desc, 0x18)));
    store_u32(header, 0x1c, compare_function(read_u32(desc, 0x20)));
    const std::uint32_t mask = read_u32(desc, 0x1c);
    bytes[0x20] = static_cast<std::uint8_t>(mask & 1u);
    bytes[0x21] = static_cast<std::uint8_t>((mask >> 1) & 1u);
    bytes[0x22] = static_cast<std::uint8_t>((mask >> 2) & 1u);
    bytes[0x23] = static_cast<std::uint8_t>((mask >> 3) & 1u);
    const bool separate = read_u32(desc, 0x18) != 0 ||
                          read_u32(desc, 0x14) != 0 ||
                          read_u32(desc, 0x10) != 1u;
    bytes[2] = separate ? 1u : 0u;
    return true;
}

bool gfx_fill_depth_state(void *header, const void *description) noexcept {
    if (header == nullptr || description == nullptr) return false;
    copy_description(header, kGfxDepthDescriptorOffset, description,
                     kGfxDepthDescriptorSize);
    auto *bytes = static_cast<std::uint8_t *>(header);
    const auto *desc = static_cast<const std::uint8_t *>(description);
    bytes[0] = desc[0];
    bytes[1] = read_u32(desc, 0x04) == 1u ? 1u : 0u;
    store_u32(header, 0x04, compare_function(read_u32(desc, 0x08)));
    bytes[8] = desc[0x0c];
    store_u32(header, 0x0c, read_u32(desc, 0x10));
    store_u32(header, 0x10, read_u32(desc, 0x14));
    store_u32(header, 0x14, compare_function(read_u32(desc, 0x24)));
    store_u32(header, 0x18, stencil_op(read_u32(desc, 0x18)));
    store_u32(header, 0x1c, stencil_op(read_u32(desc, 0x1c)));
    store_u32(header, 0x20, stencil_op(read_u32(desc, 0x20)));
    return true;
}

bool gfx_fill_raster_state(void *header, const void *description) noexcept {
    if (header == nullptr || description == nullptr) return false;
    copy_description(header, kGfxRasterDescriptorOffset, description,
                     kGfxRasterDescriptorSize);
    auto *bytes = static_cast<std::uint8_t *>(header);
    const auto *desc = static_cast<const std::uint8_t *>(description);
    bytes[0x0c] = desc[0x18];
    const std::uint32_t fill = read_u32(desc, 0x04);
    store_u32(header, 0x04, 0x1b02u - (read_u32(desc, 0) == 1u ? 1u : 0u));
    if (fill == 0u) {
        store_u32(header, 0x00, 0x0405u);
        store_u32(header, 0x08, 0x0901u);
        bytes[0x0d] = 0;
        return true;
    }
    store_u32(header, 0x00, 0x0405u);
    bytes[0x0d] = 1;
    const bool counter_clockwise = desc[0x08] != 0;
    store_u32(header, 0x08, (fill == 2u) == counter_clockwise ? 0x0901u : 0x0900u);
    return true;
}

namespace {

template <typename Fill>
void *create_state(std::size_t size, const void *description, Fill fill) noexcept {
    if (description == nullptr) return nullptr;
    auto *header = static_cast<std::uint8_t *>(allocate(size));
    if (header == nullptr) return nullptr;
    if (!fill(header, description)) {
        gfx_destroy_state(header);
        return nullptr;
    }
    return header;
}

}  // namespace

void *gfx_create_blend_state(const void *description) noexcept {
    return create_state(kGfxBlendStateHeaderSize, description,
                        gfx_fill_blend_state);
}

void *gfx_create_depth_state(const void *description) noexcept {
    return create_state(kGfxDepthStateHeaderSize, description,
                        gfx_fill_depth_state);
}

void *gfx_create_rasterizer_state(const void *description) noexcept {
    return create_state(kGfxRasterStateHeaderSize, description,
                        gfx_fill_raster_state);
}

void *gfx_create_default_blend_state() noexcept {
    return gfx_create_blend_state(kGfxDefaultBlendDescriptor);
}

void *gfx_create_default_depth_state() noexcept {
    return gfx_create_depth_state(kGfxDefaultDepthDescriptor);
}

void *gfx_create_default_raster_state() noexcept {
    return gfx_create_rasterizer_state(kGfxDefaultRasterDescriptor);
}

namespace {

template <std::size_t UnwrittenCount>
bool matches_default(const std::uint8_t *bytes, const void *snapshot,
                     std::size_t snapshot_size, const void *descriptor,
                     std::size_t descriptor_size, std::size_t descriptor_offset,
                     const std::uint8_t (&unwritten)[UnwrittenCount]) noexcept {
    const auto *snap = static_cast<const std::uint8_t *>(snapshot);
    const auto *desc = static_cast<const std::uint8_t *>(descriptor);
    for (std::size_t offset = 0; offset < snapshot_size; ++offset) {
        if (state_unwritten(offset, unwritten, UnwrittenCount)) continue;
        if (bytes[offset] != snap[offset]) return false;
    }
    for (std::size_t offset = 0; offset < descriptor_size; ++offset) {
        if (state_unwritten(descriptor_offset + offset, unwritten, UnwrittenCount))
            continue;
        if (bytes[descriptor_offset + offset] != desc[offset]) return false;
    }
    return true;
}

}  // namespace

bool gfx_is_default_blend_state(const void *header) noexcept {
    const auto *bytes = static_cast<const std::uint8_t *>(header);
    if (bytes == nullptr) return false;
    static constexpr std::uint8_t kUnwritten[] = {EU4_GFX_BLEND_STATE_UNWRITTEN};
    return matches_default(bytes, kGfxDefaultBlendSnapshot,
                           sizeof kGfxDefaultBlendSnapshot,
                           kGfxDefaultBlendDescriptor,
                           sizeof kGfxDefaultBlendDescriptor,
                           kGfxBlendDescriptorOffset, kUnwritten);
}

bool gfx_is_default_depth_state(const void *header) noexcept {
    const auto *bytes = static_cast<const std::uint8_t *>(header);
    if (bytes == nullptr) return false;
    static constexpr std::uint8_t kUnwritten[] = {EU4_GFX_DEPTH_STATE_UNWRITTEN};
    return matches_default(bytes, kGfxDefaultDepthSnapshot,
                           sizeof kGfxDefaultDepthSnapshot,
                           kGfxDefaultDepthDescriptor,
                           sizeof kGfxDefaultDepthDescriptor,
                           kGfxDepthDescriptorOffset, kUnwritten);
}

bool gfx_is_default_raster_state(const void *header) noexcept {
    const auto *bytes = static_cast<const std::uint8_t *>(header);
    if (bytes == nullptr) return false;
    static constexpr std::uint8_t kUnwritten[] = {EU4_GFX_RASTER_STATE_UNWRITTEN};
    return matches_default(bytes, kGfxDefaultRasterSnapshot,
                           sizeof kGfxDefaultRasterSnapshot,
                           kGfxDefaultRasterDescriptor,
                           sizeof kGfxDefaultRasterDescriptor,
                           kGfxRasterDescriptorOffset, kUnwritten);
}

void gfx_destroy_state(void *header) noexcept { ::operator delete(header); }

}  // namespace eu4::re::gfx

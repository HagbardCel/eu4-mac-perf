// Pure C++ reconstruction of the three `_GfxCreate*State` entries: engine
// header allocation, descriptor copy and the CPU conversion performed by
// SOpenGL*State::Init (docs/knowledge/gfx/state/_GfxCreate*State.md).

#ifndef EU4_RE_RECONSTRUCTION_GFX_STATE_HPP
#define EU4_RE_RECONSTRUCTION_GFX_STATE_HPP

#include <cstddef>
#include <cstdint>

#include "gfx_state_contract.h"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxBlendStateHeaderSize = EU4_GFX_BLEND_STATE_SIZE;
inline constexpr std::size_t kGfxDepthStateHeaderSize = EU4_GFX_DEPTH_STATE_SIZE;
inline constexpr std::size_t kGfxRasterStateHeaderSize = EU4_GFX_RASTER_STATE_SIZE;
inline constexpr std::size_t kGfxBlendDescriptorOffset = EU4_GFX_STATE_DESCRIPTOR_OFFSET;
inline constexpr std::size_t kGfxDepthDescriptorOffset = EU4_GFX_STATE_DESCRIPTOR_OFFSET;
inline constexpr std::size_t kGfxRasterDescriptorOffset =
    EU4_GFX_RASTER_STATE_DESCRIPTOR_OFFSET;
inline constexpr std::size_t kGfxBlendDescriptorSize = EU4_GFX_BLEND_DESCRIPTOR_SIZE;
inline constexpr std::size_t kGfxDepthDescriptorSize = EU4_GFX_DEPTH_DESCRIPTOR_SIZE;
inline constexpr std::size_t kGfxRasterDescriptorSize = EU4_GFX_RASTER_DESCRIPTOR_SIZE;

// Backend-independent engine master layout and initialization.
inline constexpr std::size_t kGfxMasterSize = 0x198;
inline constexpr std::size_t kGfxMasterSelfOffset = 0x00;
inline constexpr std::size_t kGfxMasterPrimitiveOffset = 0x08;
inline constexpr std::size_t kGfxMasterBlendSnapshotOffset = 0x0c;
inline constexpr std::size_t kGfxMasterDepthSnapshotOffset = 0x30;
inline constexpr std::size_t kGfxMasterRasterSnapshotOffset = 0x54;
inline constexpr std::size_t kGfxMasterBlendSlotOffset = 0x80;
inline constexpr std::size_t kGfxMasterDepthSlotOffset = 0x88;
inline constexpr std::size_t kGfxMasterRasterSlotOffset = 0x90;
inline constexpr std::size_t kGfxMasterFallbackSlotOffset = 0x98;
inline constexpr std::size_t kGfxMasterWindowSizeOffset = 0xa0;
inline constexpr std::size_t kGfxMasterWindowOffset = 0x178;
inline constexpr std::size_t kGfxMasterBackendContextOffset = 0x180;
inline constexpr std::size_t kGfxMasterCapsOffset = 0x188;
inline constexpr std::size_t kGfxMasterWireframeOffset = 0x194;

// Pinned default descriptors constructed by `_GfxInit` and the resulting
// snapshots. The backend-independent default producers below are shared by
// Metal initialization and the live shadow so there is one default-state rule.
inline constexpr std::uint32_t kGfxDefaultBlendDescriptor[] = {
    0, 1, 0, 0, 1, 0, 0, 0x0f, 6};
inline constexpr std::uint32_t kGfxDefaultDepthDescriptor[] = {
    1, 1, 3, 0, 0xffffffffu, 0xffffffffu, 0, 0, 0, 7};
inline constexpr std::uint8_t kGfxDefaultRasterDescriptor[0x1a] = {2, 0, 0, 0, 2};
inline constexpr std::uint32_t kGfxDefaultBlendSnapshot[] = {
    0, 1, 0, 0x8006, 1, 0, 0x8006, 0x206, 0x01010101};
inline constexpr std::uint32_t kGfxDefaultDepthSnapshot[] = {
    0x101, 0x203, 0, 0xffffffffu, 0xffffffffu, 0x207, 0x1e00, 0x1e00, 0x1e00};
inline constexpr std::uint32_t kGfxDefaultRasterSnapshot[] = {
    0x405, 0x1b02, 0x900, 0x100};

// Fill an existing engine-sized header. The single conversion implementation;
// the allocating wrappers only reserve and zero.
bool gfx_fill_blend_state(void *header, const void *description) noexcept;
bool gfx_fill_depth_state(void *header, const void *description) noexcept;
bool gfx_fill_raster_state(void *header, const void *description) noexcept;

// Fill the backend-independent initial master fields (zeroing, self pointer,
// primitive token, default state pointers and snapshots). Backend-specific
// window, context and capability fields belong to the caller.
void gfx_master_initialize(void *master, void *blend, void *depth, void *raster,
                           void *fallback) noexcept;

// Each returns the allocated engine header (0x48/0x4c/0x2c bytes) or nullptr.
void *gfx_create_blend_state(const void *description) noexcept;
void *gfx_create_depth_state(const void *description) noexcept;
void *gfx_create_rasterizer_state(const void *description) noexcept;
void *gfx_create_default_blend_state() noexcept;
void *gfx_create_default_depth_state() noexcept;
void *gfx_create_default_raster_state() noexcept;
bool gfx_is_default_blend_state(const void *header) noexcept;
bool gfx_is_default_depth_state(const void *header) noexcept;
bool gfx_is_default_raster_state(const void *header) noexcept;
void gfx_destroy_state(void *header) noexcept;

}  // namespace eu4::re::gfx

#endif

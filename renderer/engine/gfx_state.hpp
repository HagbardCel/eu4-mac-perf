// Pure C++ reconstruction of the three `_GfxCreate*State` entries: engine
// header allocation, descriptor copy and the CPU conversion performed by
// SOpenGL*State::Init (docs/knowledge/gfx/state/_GfxCreate*State.md).

#ifndef EU4_RE_RECONSTRUCTION_GFX_STATE_HPP
#define EU4_RE_RECONSTRUCTION_GFX_STATE_HPP

#include <cstddef>
#include <cstdint>

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxBlendStateHeaderSize = 0x48;
inline constexpr std::size_t kGfxDepthStateHeaderSize = 0x4c;
inline constexpr std::size_t kGfxRasterStateHeaderSize = 0x2c;
inline constexpr std::size_t kGfxBlendDescriptorOffset = 0x24;
inline constexpr std::size_t kGfxDepthDescriptorOffset = 0x24;
inline constexpr std::size_t kGfxRasterDescriptorOffset = 0x10;
inline constexpr std::size_t kGfxBlendDescriptorSize = 0x24;
inline constexpr std::size_t kGfxDepthDescriptorSize = 0x28;
inline constexpr std::size_t kGfxRasterDescriptorSize = 0x1a;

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

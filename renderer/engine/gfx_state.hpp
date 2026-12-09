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

// Fill an existing engine-sized header. The single conversion implementation;
// the allocating wrappers only reserve and zero.
bool gfx_fill_blend_state(void *header, const void *description) noexcept;
bool gfx_fill_depth_state(void *header, const void *description) noexcept;
bool gfx_fill_raster_state(void *header, const void *description) noexcept;

// Each returns the allocated engine header (0x48/0x4c/0x2c bytes) or nullptr.
void *gfx_create_blend_state(const void *description) noexcept;
void *gfx_create_depth_state(const void *description) noexcept;
void *gfx_create_rasterizer_state(const void *description) noexcept;
void gfx_destroy_state(void *header) noexcept;

}  // namespace eu4::re::gfx

#endif

// Pure C++ engine initialization seam for the replaced `_GfxInit` /
// `_GfxSet*State` / `_GfxReset*` / `_GfxShutdown` entries
// (docs/knowledge/gfx/metal-init-interface.md).

#ifndef EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP
#define EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP

#include <cstddef>
#include <cstdint>

#include "engine/gfx_draw.hpp"
#include "engine/gfx_force_wireframe.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "workload.h"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxInitMasterSize = 0x198;
inline constexpr std::size_t kGfxInitMasterSlotRva = 0x2238570;

inline constexpr std::size_t kGfxInitBlendHeaderSize = 0x48;   // description at +0x24
inline constexpr std::size_t kGfxInitDepthHeaderSize = 0x4c;   // description at +0x24
inline constexpr std::size_t kGfxInitRasterHeaderSize = 0x2c;  // description at +0x10
inline constexpr std::size_t kGfxInitFallbackHeaderSize = 0x44;

inline constexpr std::size_t kGfxInitBlendDescRva = 0x15c6760;
inline constexpr std::size_t kGfxInitDepthDescRva = 0x15c6784;
inline constexpr std::size_t kGfxInitRasterDescRva = 0x15c67bb;

// Reused engine master displacements paired with E.3a init fields.
inline constexpr std::size_t kGfxInitPrimitiveOffset = kGfxDrawModeOffset;
inline constexpr std::size_t kGfxInitBlendSnapshotOffset = 0x0c;
inline constexpr std::size_t kGfxInitDepthSnapshotOffset = 0x30;
inline constexpr std::size_t kGfxInitRasterSnapshotOffset = 0x54;
inline constexpr std::size_t kGfxInitShaderSlotOffset = kGfxDrawShaderOffset;
inline constexpr std::size_t kGfxInitBlendSlotOffset = 0x80;
inline constexpr std::size_t kGfxInitDepthSlotOffset = 0x88;
inline constexpr std::size_t kGfxInitRasterSlotOffset = 0x90;
inline constexpr std::size_t kGfxInitFallbackSlotOffset = 0x98;
inline constexpr std::size_t kGfxInitWindowSizeOffset = 0xa0;
inline constexpr std::size_t kGfxInitSourceOffset = 0xa8;
inline constexpr std::size_t kGfxInitWindowOffset = 0x178;
inline constexpr std::size_t kGfxInitBackendContextOffset = 0x180;
inline constexpr std::size_t kGfxInitCapsOffset = 0x188;
inline constexpr std::size_t kGfxInitWireframeOffset = kWireframeByteOffset;
inline constexpr std::size_t kGfxInitFallbackHeaderImageOffset = 0x28;
static_assert(kDirtyOffset == 0x128 && kGfxDrawVertexDirtyOffset == 0x170 &&
                  kGfxDrawTargetOffset == 0x78,
              "shared master offsets must remain aligned");

// Resolved boundary inputs + minimal typed backend operations.
struct GfxInitEnv final {
    void *ctx = nullptr;
    void *window = nullptr;
    int width = 0;
    int height = 0;
    void *device = nullptr;
    std::uint32_t max_texture_dimension = 0;
    const void *image = nullptr;
    bool (*create_depth_state)(void *ctx, const Eu4State &state) = nullptr;
    int (*create_fallback)(void *ctx, const void *header) = nullptr;
    void (*retire_fallback)(void *ctx, const void *header) = nullptr;
    void *(*allocate)(std::size_t bytes) = nullptr;
    void (*deallocate)(void *block) = nullptr;
};

struct GfxInitMetalState final {
    void *master = nullptr;
    bool succeeded = false;
    GfxInitEnv env = {};
};

void *gfx_init_begin(const GfxInitEnv &env) noexcept;
int gfx_init_fill(void *master, const void *handle, const GfxInitEnv &env,
                  GfxInitMetalState *state, char *reason, std::size_t reason_size) noexcept;
void gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept;

int gfx_apply_blend(void *master, const void *state, int force) noexcept;
int gfx_apply_depth(void *master, const void *state, int force) noexcept;
int gfx_apply_raster(void *master, const void *state, int force) noexcept;

void gfx_write_default_depth_stencil(std::uint8_t description[0x28]) noexcept;
void gfx_write_default_blend(std::uint8_t description[0x24]) noexcept;
void gfx_write_default_raster(std::uint8_t description[0x1a]) noexcept;
bool gfx_depth_desc_to_state(const std::uint8_t description[0x28], Eu4State *out) noexcept;

}  // namespace eu4::re::gfx

#endif

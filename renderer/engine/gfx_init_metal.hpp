// Pure C++ engine initialization seam for `_GfxInit` / `_GfxSet*State` /
// `_GfxReset` / `_GfxOnResetMasterContext` / `_GfxShutdown`
// (docs/knowledge/gfx/metal-init-interface.md).

#ifndef EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP
#define EU4_RE_RECONSTRUCTION_GFX_INIT_METAL_HPP

#include <cstddef>
#include <cstdint>
#include <cstring>

#include "engine/gfx_draw.hpp"
#include "engine/gfx_state.hpp"
#include "engine/gfx_force_wireframe.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "live/metal_live_adapter.h"
#include "workload.h"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxInitMasterSize = 0x198;
inline constexpr std::size_t kGfxInitMasterSlotRva = 0x2238570;

inline constexpr std::size_t kGfxInitFallbackHeaderSize = 0x44;

inline constexpr std::size_t kGfxInitBlendDescRva = 0x15c6760;
inline constexpr std::size_t kGfxInitDepthDescRva = 0x15c6784;
inline constexpr std::size_t kGfxInitRasterDescRva = 0x15c67bb;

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
inline constexpr std::size_t kGfxInitViewportOffset = 0xac;
inline constexpr std::size_t kGfxInitViewportSize = 0x18;
inline constexpr std::size_t kGfxInitWindowOffset = 0x178;
inline constexpr std::size_t kGfxInitBackendContextOffset = 0x180;
inline constexpr std::size_t kGfxInitCapsOffset = 0x188;
inline constexpr std::size_t kGfxInitWireframeOffset = kWireframeByteOffset;
inline constexpr std::size_t kGfxInitFallbackHeaderImageOffset = 0x28;
static_assert(kDirtyOffset == 0x128 && kGfxDrawVertexDirtyOffset == 0x170 &&
                  kGfxDrawTargetOffset == 0x78,
              "shared master offsets must remain aligned");

struct GfxInitMetalState final {
    void *master = nullptr;
    Eu4LiveMetalAdapter *ctx = nullptr;
    void *window = nullptr;
    int width = 0;
    int height = 0;
    const void *image = nullptr;
    void *(*allocate)(std::size_t bytes) = nullptr;
    void (*deallocate)(void *block) = nullptr;
};

inline void *gfx_load_pointer(const void *base, std::size_t offset = 0) noexcept {
    void *ptr = nullptr;
    if (base != nullptr) std::memcpy(&ptr, static_cast<const std::uint8_t *>(base) + offset, sizeof ptr);
    return ptr;
}

void *gfx_init_begin(GfxInitMetalState *state) noexcept;
int gfx_init_fill(const void *handle, GfxInitMetalState *state,
                  char *reason, std::size_t reason_size) noexcept;
// The device capabilities that retained engine code reads from the master.
bool gfx_init_capabilities(void *master, Eu4LiveMetalAdapter *ctx) noexcept;
void gfx_init_teardown(void *slot, GfxInitMetalState *state) noexcept;

int gfx_apply_blend(void *master, const void *state, int force) noexcept;
int gfx_apply_depth(void *master, const void *state, int force) noexcept;
int gfx_apply_raster(void *master, const void *state, int force) noexcept;

}  // namespace eu4::re::gfx

#endif

// Pure C++ reconstruction of `_GfxSetTextures` (entry RVA 0x15ecbf2, pinned
// image b3d38876...141d); see docs/knowledge/gfx/textures/_GfxSetTextures.md.
// The pointer walks and texture cache signature update are shared by both live
// adapters; each texture/sampler bind is delegated to the adapter callback.

#ifndef EU4_RE_RECONSTRUCTION_GFX_SET_TEXTURES_HPP
#define EU4_RE_RECONSTRUCTION_GFX_SET_TEXTURES_HPP

#include <cstddef>
#include <cstdint>

#include "workload.h"

namespace eu4::re::gfx {

inline constexpr std::size_t kGfxTextureHeaderSize = 0x44;
inline constexpr std::size_t kGfxTextureCacheSignatureOffset = 0x00;
inline constexpr std::size_t kGfxTextureNameOffset = 0x04;
inline constexpr std::size_t kGfxTextureCubeFlagOffset = 0x18;
inline constexpr std::size_t kGfxTextureMipCountOffset = 0x40;

inline constexpr std::size_t kGfxSamplerHeaderSize = 0x2c;
inline constexpr std::size_t kGfxSamplerDescriptorSize = 0x28;
inline constexpr std::size_t kGfxSamplerCacheSignatureOffset = 0x00;
inline constexpr std::size_t kGfxSamplerTextureUnitOffset = 0x04;
inline constexpr std::size_t kGfxSamplerEnvModeOffset = 0x08;
inline constexpr std::size_t kGfxSamplerMaxLevelCapOffset = 0x0c;
inline constexpr std::size_t kGfxSamplerMinLodOffset = 0x10;
inline constexpr std::size_t kGfxSamplerAnisotropyOffset = 0x14;
inline constexpr std::size_t kGfxSamplerWrapSOffset = 0x18;
inline constexpr std::size_t kGfxSamplerWrapTOffset = 0x1c;
inline constexpr std::size_t kGfxSamplerMagFilterOffset = 0x20;
inline constexpr std::size_t kGfxSamplerMinFilterOffset = 0x24;
inline constexpr std::size_t kGfxSamplerMipFilterOffset = 0x28;

inline constexpr std::size_t kGfxMasterFallbackTextureOffset = 0x98;
inline constexpr std::size_t kGfxMasterAnisotropyOffset = 0xa8;
inline constexpr std::size_t kGfxSetTexturesMasterExtent = 0xac;

// One resolved texture/sampler slot bind. The shared owner resolves the unit,
// texture target/name, fallback texture and cache/signature transition; the
// adapter issues the backend calls in the original order.
struct GfxTextureBindEffect final {
    std::uint32_t unit = 0;
    std::uint32_t texture_name = 0;
    const void *sampler = nullptr;
    bool cube = false;
    bool cache_miss = false;
    bool lod_range = false;
    std::int32_t max_level = 0;
    bool anisotropy = false;
    /* Texture header mip count (+0x40) used to select the applied min filter:
       the engine chooses the mip-combined header field when the texture has
       more than one level. */
    std::uint32_t texture_mip_levels = 0;
};

struct GfxTextureEffects final {
    void *context = nullptr;
    void (*bind)(void *context, const GfxTextureBindEffect *effect) = nullptr;
};

// Apply the original `_GfxSetTextures` transition semantics:
//   - flags bit 0 binds each texture on its unit; bit 1 binds it on unit + 0xf;
//   - a non-null sampler overrides the requested unit with `sampler+0x04`;
//   - a null texture array entry is replaced with `master+0x98`;
//   - each bind resolves the target/name and sampler cache signature, invokes
//     `effects->bind` (when supplied), and stores the sampler signature into
//     the texture cache signature when they differ;
//   - anisotropy parameters are enabled only when `master+0xa8 > 1`.
// Preconditions: `handle` is readable, `*handle` is a readable/writable master
// through `+0xac`, and every reachable array/header is readable. Live adapters
// add readable-range fault guards and backend ownership checks.
Eu4Status gfx_set_textures(void *const *handle, std::uint32_t count,
                          void *const *textures, std::uint32_t flags,
                          std::uint32_t base_unit, void *const *samplers,
                          const GfxTextureEffects *effects,
                          char *reason, std::size_t reason_size) noexcept;

// Reconstruct `_GfxCreateSampler`: allocate a 0x2c-byte sampler header from
// the 0x28-byte descriptor and master+0xa8 maximum anisotropy. The original
// atomic sequence yields 1, 2, ... (zero is skipped); the shared counter
// reproduces that process-global order across live adapters.
void *gfx_create_sampler(const void *master, const void *description) noexcept;

}  // namespace eu4::re::gfx

#endif

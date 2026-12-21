// Implementation of `_GfxSetTextures` and its resolved
// `InternalSetTextureAndSamplerState` transition. See the header for
// provenance and the statically verified field offsets.

#include "gfx_set_textures.hpp"

#include <cstdio>
#include <cstring>

namespace eu4::re::gfx {

namespace {

Eu4Status fail(char *reason, std::size_t reason_size, Eu4Status status,
               const char *message) noexcept {
    if (reason != nullptr && reason_size > 0) {
        std::snprintf(reason, reason_size, "%s", message);
    }
    return status;
}

template <typename T>
[[nodiscard]] T load_at(const void *base, std::size_t offset) noexcept {
    T value{};
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof(T));
    return value;
}

template <typename T>
void store_at(void *base, std::size_t offset, const T &value) noexcept {
    std::memcpy(static_cast<std::uint8_t *>(base) + offset, &value, sizeof(T));
}

Eu4Status apply_binding(std::uint32_t unit, void *texture, const void *sampler,
                        bool anisotropy, const GfxTextureEffects *effects,
                        char *reason, std::size_t reason_size) noexcept {
    if (texture == nullptr) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "texture and fallback are both null");
    }
    GfxTextureBindEffect binding;
    binding.unit = unit;
    binding.texture_name = load_at<std::uint32_t>(texture, kGfxTextureNameOffset);
    binding.cube = load_at<std::uint8_t>(texture, kGfxTextureCubeFlagOffset) != 0;
    binding.sampler = sampler;
    binding.anisotropy = anisotropy;
    binding.texture_mip_levels =
        load_at<std::uint32_t>(texture, kGfxTextureMipCountOffset);
    if (sampler != nullptr) {
        const std::uint32_t texture_signature =
            load_at<std::uint32_t>(texture, kGfxTextureCacheSignatureOffset);
        const std::uint32_t sampler_signature =
            load_at<std::uint32_t>(sampler, kGfxSamplerCacheSignatureOffset);
        binding.cache_miss = texture_signature != sampler_signature;
        if (binding.cache_miss) {
            const std::uint32_t levels =
                load_at<std::uint32_t>(texture, kGfxTextureMipCountOffset);
            if (levels >= 2u) {
                binding.lod_range = true;
                int32_t max_level = static_cast<std::int32_t>(levels - 1u);
                const std::int32_t cap = load_at<std::int32_t>(
                    sampler, kGfxSamplerMaxLevelCapOffset);
                if (static_cast<std::int32_t>(levels) > cap) max_level = cap;
                binding.max_level = max_level;
            }
        }
    }
    if (effects != nullptr && effects->bind != nullptr) {
        effects->bind(effects->context, &binding);
    }
    if (sampler != nullptr && binding.cache_miss) {
        store_at(texture, kGfxTextureCacheSignatureOffset,
                 load_at<std::uint32_t>(sampler, kGfxSamplerCacheSignatureOffset));
    }
    return EU4_OK;
}

Eu4Status apply_branch(std::uint32_t unit_offset, std::uint32_t count,
                       void *const *textures, std::uint32_t base_unit,
                       void *const *samplers, void *fallback,
                       bool anisotropy, const GfxTextureEffects *effects,
                       char *reason, std::size_t reason_size) noexcept {
    for (std::uint32_t i = 0; i < count; ++i) {
        std::uint32_t unit = base_unit + i;
        const void *sampler = samplers != nullptr ? samplers[i] : nullptr;
        if (sampler != nullptr) {
            unit = load_at<std::uint32_t>(sampler, kGfxSamplerTextureUnitOffset);
        }
        if (unit_offset != 0) unit += unit_offset;
        void *texture = textures[i];
        if (texture == nullptr) texture = fallback;
        if (const Eu4Status status = apply_binding(
                unit, texture, sampler, anisotropy, effects, reason, reason_size);
            status != EU4_OK) {
            return status;
        }
    }
    return EU4_OK;
}

}  // namespace

Eu4Status gfx_set_textures(void *const *handle, std::uint32_t count,
                          void *const *textures, std::uint32_t flags,
                          std::uint32_t base_unit, void *const *samplers,
                          const GfxTextureEffects *effects,
                          char *reason, std::size_t reason_size) noexcept {
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';
    if (handle == nullptr || *handle == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null master handle");
    }
    if ((flags & 3u) != 0 && count != 0) {
        if (textures == nullptr) {
            return fail(reason, reason_size, EU4_INVALID_INPUT,
                        "null texture array");
        }
    }
    const auto *master = static_cast<const std::uint8_t *>(*handle);
    const bool anisotropy =
        load_at<std::uint32_t>(master, kGfxMasterAnisotropyOffset) > 1u;
    void *fallback =
        load_at<void *>(master, kGfxMasterFallbackTextureOffset);
    if ((flags & 1u) != 0 && count != 0) {
        if (const Eu4Status status = apply_branch(
                0u, count, textures, base_unit, samplers, fallback, anisotropy,
                effects, reason, reason_size);
            status != EU4_OK) {
            return status;
        }
    }
    if ((flags & 2u) != 0 && count != 0) {
        if (const Eu4Status status = apply_branch(
                0x0fu, count, textures, base_unit, samplers, fallback, anisotropy,
                effects, reason, reason_size);
            status != EU4_OK) {
            return status;
        }
    }
    return EU4_OK;
}

}  // namespace eu4::re::gfx

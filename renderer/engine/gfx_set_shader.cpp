// Implementation of `_GfxSetShader`. See the header for provenance and the
// instruction-level reading of the master stores.

#include "gfx_set_shader.hpp"

#include <cstdio>
#include <cstring>

#include "gfx_set_vertex_buffers.hpp"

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

}  // namespace

Eu4Status gfx_set_shader(void *const *handle, const void *shader,
                         const GfxShaderEffects *effects,
                         char *reason, std::size_t reason_size) noexcept {
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';
    if (handle == nullptr || *handle == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null master handle");
    }

    auto *master = static_cast<std::uint8_t *>(*handle);
    if (shader == nullptr) return EU4_OK;

    const void *previous = load_at<const void *>(master, kGfxDrawShaderOffset);
    if (previous == shader) return EU4_OK;

    if (previous != nullptr) {
        const std::uint32_t count = load_at<std::uint32_t>(
            previous, kGfxShaderAttributeCountOffset);
        if (static_cast<std::int32_t>(count) > 0) {
            const auto *records = load_at<const std::uint8_t *>(
                previous, kGfxShaderAttributeBaseOffset);
            if (records == nullptr) {
                return fail(reason, reason_size, EU4_UNSUPPORTED,
                            "old shader has a null attribute array");
            }
            for (std::uint32_t remaining = count; remaining > 0; --remaining) {
                const std::size_t offset =
                    static_cast<std::size_t>(remaining - 1u) *
                        kGfxShaderAttributeStride +
                    kGfxShaderAttributeLocationOffset;
                const std::uint32_t location =
                    load_at<std::uint32_t>(records, offset);
                if (effects != nullptr && effects->disable_attribute != nullptr) {
                    effects->disable_attribute(effects->context, location);
                }
            }
        }
    }

    if (effects != nullptr && effects->set_all != nullptr) {
        effects->set_all(effects->context, shader);
    }

    store_at(master, kGfxDrawShaderOffset, shader);
    master[kDirtyOffset] = 1u;
    master[kGfxDrawVertexDirtyOffset] = 1u;
    return EU4_OK;
}

}  // namespace eu4::re::gfx

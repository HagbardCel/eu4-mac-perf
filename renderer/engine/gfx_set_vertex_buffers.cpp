// Implementation of `_GfxSetVertexBuffers`. See the header for provenance and the
// instruction-level reading of the master stores.

#include "gfx_set_vertex_buffers.hpp"

#include <cstdio>
#include <cstring>

namespace eu4::re::gfx {

namespace {

Eu4Status fail(char *reason, std::size_t reason_size, Eu4Status status,
               const char *message) noexcept {
    if (reason != nullptr && reason_size > 0) std::snprintf(reason, reason_size, "%s", message);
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

Eu4Status gfx_set_vertex_buffers(void *const *handle, const void *const *buffers,
                                 std::uint32_t count, std::uint32_t first_slot,
                                 const std::uint32_t *offsets, const std::uint32_t *strides,
                                 char *reason, std::size_t reason_size) noexcept {
    if (reason != nullptr && reason_size > 0) reason[0] = '\0';
    if (handle == nullptr || *handle == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null master handle");
    }
    if (count != 0 && buffers == nullptr) {
        return fail(reason, reason_size, EU4_INVALID_INPUT, "null vertex-buffer array");
    }
    if (count != 0 &&
        static_cast<std::uint64_t>(first_slot) + count > kGfxVertexSlotCount) {
        return fail(reason, reason_size, EU4_UNSUPPORTED,
                    "vertex slot range outside the four-slot master");
    }

    auto *master = static_cast<std::uint8_t *>(*handle);
    for (std::uint32_t i = 0; i < count; i++) {
        const std::uint32_t slot = first_slot + i;
        const void *buffer = buffers[i];
        if (buffer == nullptr) continue;  // no store for this slot; the slot still advances
        const std::uint32_t stride =
            strides != nullptr
                ? strides[i]
                : load_at<std::uint32_t>(buffer, kGfxVertexBufferStrideOffset);
        const std::uint32_t vertex_count =
            load_at<std::uint32_t>(buffer, kGfxVertexBufferCountOffset);
        store_at(master, kGfxDrawVertexBuffer0Offset + slot * sizeof(void *), buffer);
        store_at(master, kGfxDrawVertexOffset0Offset + slot * sizeof(std::uint32_t),
                 offsets != nullptr ? offsets[i] : 0u);
        store_at(master, kGfxDrawVertexStride0Offset + slot * sizeof(std::uint32_t),
                 stride);
        if (slot == 0) {
            store_at(master, kGfxDrawCountOffset, vertex_count);
            store_at(master, kGfxVertexSelectedStrideOffset, stride);
        }
    }
    master[kGfxDrawVertexDirtyOffset] = 1u;  // unconditional, as at 0x15ec103
    return EU4_OK;
}

}  // namespace eu4::re::gfx

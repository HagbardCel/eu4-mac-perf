// In-process reconstructed-OpenGL shadow.
//
// O runs once through the relocated original body. G then executes the same
// reconstructed entry against its own state, object allocations and CGL
// context. A missing producer, CPU/state divergence or candidate refusal
// records the earliest issue and stops further shadow work while O continues
// to the observation boundary. The shadow never presents to the SDL window.

#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <cstdint>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <dlfcn.h>
#include <new>
#include <pthread.h>
#include <string>
#include <type_traits>
#include <utility>
#include <vector>

#include "engine/gfx_clear.hpp"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_force_wireframe.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "engine/gfx_set_depth_state.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "gl/context.h"
#include "gl/drawable.h"
#include "gl/readback.h"
#include "live/gl_live_sites.h"
#include "live/eu4_gl_shadow_internal.h"
#include "live/gl_shadow_sites.h"
#include "live/shadow_core.h"
#include "live/gl_live_runtime.h"
#include "live/live_patch.h"
#include "live/readable_range.h"
#include "process_identity.h"
#include "sha256.h"

using namespace eu4::shadow;

namespace eu4::gl_shadow {

using namespace eu4::shadow;
using namespace eu4::re::gfx;

bool texture_kind(uint32_t kind);

bool has_object_identity(const void *object, ObjectKind kind) {
    MappedObject *mapping = find_mapping(const_cast<void *>(object));
    if (mapping != nullptr && (mapping->kind == kind ||
        (texture_kind(kind) && texture_kind(mapping->kind))))
        return true;
    return has_released_identity(object, kind);
}

bool texture_kind(uint32_t kind) {
    return kind == ObjectKind::Texture || kind == ObjectKind::Target;
}

void remember_stale_master_binding(void *object, uint32_t kind, void *shadow) {
    if (g_master.size() != kMasterExtent || g_active_call == nullptr ||
        g_active_call->original_master == nullptr)
        return;
    const auto *o = static_cast<const uint8_t *>(g_active_call->original_master);
    if (!eu4_live_range_readable(o, kMasterExtent)) return;
    auto *g = g_master.data();
    auto remember = [&](std::size_t offset) {
        void *o_pointer = nullptr, *g_pointer = nullptr;
        std::memcpy(&o_pointer, o + offset, sizeof o_pointer);
        std::memcpy(&g_pointer, g + offset, sizeof g_pointer);
        if (o_pointer != object || g_pointer != shadow) return;
        remember_stale_binding_at(offset, kind, object, shadow);
    };
    if (kind == ObjectKind::Shader) {
        remember(kGfxDrawShaderOffset);
    } else if (kind == ObjectKind::Target) {
        remember(kGfxDrawTargetOffset);
    } else if (texture_kind(kind)) {
        remember(kGfxMasterFallbackTextureOffset);
    } else if (kind == ObjectKind::VertexBuffer) {
        for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot)
            remember(kGfxDrawVertexBuffer0Offset + slot * 8u);
    }
}

bool stale_master_binding(std::size_t offset, const uint8_t *o,
                          const uint8_t *g) {
    for (auto it = g_stale_bindings.begin(); it != g_stale_bindings.end(); ++it) {
        if (it->offset != offset) continue;
        void *o_pointer = nullptr, *g_pointer = nullptr;
        std::memcpy(&o_pointer, o + offset, sizeof o_pointer);
        std::memcpy(&g_pointer, g + offset, sizeof g_pointer);
        if (o_pointer == it->o_object && g_pointer == it->g_shadow) return true;
        g_stale_bindings.erase(it);
        return false;
    }
    return false;
}

bool sync_shader_inputs(MappedObject &mapping, const void *o_shader) {
    if (o_shader == nullptr || !eu4_live_range_readable(o_shader, kShaderExtent) ||
        mapping.shadow == nullptr)
        return false;
    const auto *o = static_cast<const uint8_t *>(o_shader);
    auto *g = static_cast<uint8_t *>(mapping.shadow);
    sync_object_external(mapping, o_shader, kShaderExtent, 0x0c, 0x10);
    sync_object_external(mapping, o_shader, kShaderExtent, 0x18, 0x1c);
    const uint32_t count = load_u32(o, 0x18);
    const void *records = load_pointer(o, 0x10);
    const void *old_records = mapping.last_o.size() == kShaderExtent
        ? load_pointer(mapping.last_o.data(), 0x10) : nullptr;
    const uint32_t old_count = mapping.last_o.size() == kShaderExtent
        ? load_u32(mapping.last_o.data(), 0x18) : 0xffffffffu;
    if (records != old_records || count != old_count ||
        (count != 0 && mapping.aux == nullptr)) {
        if (count != 0) {
            const std::uint64_t bytes = static_cast<std::uint64_t>(count) *
                                        kGfxShaderAttributeStride;
            if (bytes > SIZE_MAX || records == nullptr ||
                !eu4_live_range_readable(records, static_cast<std::size_t>(bytes)))
                return false;
            auto *attributes = static_cast<uint8_t *>(shadow_allocate(
                static_cast<std::size_t>(bytes)));
            if (attributes == nullptr) return false;
            std::memcpy(attributes, records, static_cast<std::size_t>(bytes));
            if (mapping.aux != nullptr && mapping.destroy_aux != nullptr)
                mapping.destroy_aux(mapping.aux);
            mapping.aux = attributes;
            mapping.destroy_aux = [](void *pointer) { ::operator delete(pointer); };
            std::memcpy(g + 0x10, &attributes, sizeof attributes);
        } else {
            if (mapping.aux != nullptr && mapping.destroy_aux != nullptr)
                mapping.destroy_aux(mapping.aux);
            mapping.aux = nullptr;
            mapping.destroy_aux = nullptr;
            void *pointer = nullptr;
            std::memcpy(g + 0x10, &pointer, sizeof pointer);
        }
        std::memcpy(g + 0x18, &count, sizeof count);
    } else if (count != 0) {
        void *pointer = mapping.aux;
        std::memcpy(g + 0x10, &pointer, sizeof pointer);
    }
    return true;
}

bool refresh_constant_buffer_group(void *o_buffer, std::size_t total,
                                   uint32_t *missing_fields, uint32_t bit) {
    if (o_buffer == nullptr) return true;
    if (!eu4_live_range_readable(o_buffer, kGfxDrawCbHeaderMinSize)) {
        if (missing_fields) *missing_fields |= bit;
        return false;
    }
    const void *payload = nullptr;
    std::memcpy(&payload, static_cast<const uint8_t *>(o_buffer) + 8, sizeof payload);
    const std::size_t bytes = total - kGfxDrawCbHeaderMinSize;
    if (bytes != 0 &&
        (payload == nullptr ||
         !eu4_live_range_readable(payload, bytes))) {
        if (missing_fields) *missing_fields |= bit;
        return false;
    }
    MappedObject *entry = find_mapping(o_buffer);
    if (entry == nullptr || entry->kind != ObjectKind::ConstantBuffer) {
        std::vector<uint8_t> shadow(total);
        std::memcpy(shadow.data(), o_buffer, kGfxDrawCbHeaderMinSize);
        if (bytes != 0)
            std::memcpy(shadow.data() + kGfxDrawCbHeaderMinSize, payload, bytes);
        void *shadow_payload =
            bytes == 0 ? nullptr : shadow.data() + kGfxDrawCbHeaderMinSize;
        std::memcpy(shadow.data() + 8, &shadow_payload, sizeof shadow_payload);
        std::vector<uint8_t> last_o(total);
        std::memcpy(last_o.data(), o_buffer, kGfxDrawCbHeaderMinSize);
        if (bytes != 0)
            std::memcpy(last_o.data() + kGfxDrawCbHeaderMinSize, payload, bytes);
        std::memset(last_o.data() + 8, 0, sizeof(void *));
        entry = add_mapping(o_buffer, ObjectKind::ConstantBuffer, shadow.data(),
                            std::move(shadow));
        entry->shadow = entry->auxiliary.data();
        entry->last_o = std::move(last_o);
    } else {
        if (entry->auxiliary.size() != total) {
            entry->auxiliary.resize(total);
            entry->last_o.resize(total, 0);
        }
        auto *shadow = entry->auxiliary.data();
        std::vector<uint8_t> current(total);
        std::memcpy(current.data(), o_buffer, kGfxDrawCbHeaderMinSize);
        if (bytes != 0)
            std::memcpy(current.data() + kGfxDrawCbHeaderMinSize, payload, bytes);
        std::memset(current.data() + 8, 0, sizeof(void *));
        if (entry->last_o.size() != total) entry->last_o.assign(total, 0);
        for (std::size_t i = 0; i < total; ++i) {
            if (i >= 8 && i < 8 + sizeof(void *)) continue;
            if (current[i] != entry->last_o[i]) shadow[i] = current[i];
        }
        entry->last_o = std::move(current);
        void *shadow_payload =
            bytes == 0 ? nullptr : shadow + kGfxDrawCbHeaderMinSize;
        std::memcpy(shadow + 8, &shadow_payload, sizeof shadow_payload);
        entry->shadow = shadow;
    }
    return true;
}

void invalidate_stale_state_mapping(void *object);

MappedObject *map_default_state(void *o_state) {
    if (o_state == nullptr) return nullptr;
    invalidate_stale_state_mapping(o_state);
    if (MappedObject *existing = find_mapping(o_state)) return existing;
    void *g_state = nullptr;
    std::size_t extent = 0;
    if (eu4_live_range_readable(o_state, kBlendExtent) &&
        gfx_is_default_blend_state(o_state)) {
        g_state = gfx_create_default_blend_state();
        extent = kBlendExtent;
    } else if (eu4_live_range_readable(o_state, kDepthExtent) &&
               gfx_is_default_depth_state(o_state)) {
        g_state = gfx_create_default_depth_state();
        extent = kDepthExtent;
    } else if (eu4_live_range_readable(o_state, kRasterExtent) &&
               gfx_is_default_raster_state(o_state)) {
        g_state = gfx_create_default_raster_state();
        extent = kRasterExtent;
    }
    if (g_state == nullptr) return nullptr;
    auto *bytes = static_cast<const uint8_t *>(o_state);
    MappedObject *mapping = add_mapping(o_state, ObjectKind::State, g_state);
    mapping->last_o.assign(bytes, bytes + extent);
    return mapping;
}

bool state_mapping_current(const MappedObject &mapping) {
    const std::size_t extent = mapping.last_o.size();
    if (extent == 0 || mapping.shadow == nullptr ||
        !eu4_live_range_readable(mapping.object, extent))
        return false;
    const uint8_t *unwritten = nullptr;
    std::size_t count = 0;
    if (extent == kBlendExtent) {
        static constexpr std::uint8_t offsets[] = {EU4_GFX_BLEND_STATE_UNWRITTEN};
        unwritten = offsets; count = sizeof offsets;
    } else if (extent == kDepthExtent) {
        static constexpr std::uint8_t offsets[] = {EU4_GFX_DEPTH_STATE_UNWRITTEN};
        unwritten = offsets; count = sizeof offsets;
    } else if (extent == kRasterExtent) {
        static constexpr std::uint8_t offsets[] = {EU4_GFX_RASTER_STATE_UNWRITTEN};
        unwritten = offsets; count = sizeof offsets;
    } else {
        return false;
    }
    const auto *o = static_cast<const uint8_t *>(mapping.object);
    for (std::size_t offset = 0; offset < extent; ++offset) {
        bool skip = false;
        for (std::size_t i = 0; i < count; ++i)
            if (unwritten[i] == offset) { skip = true; break; }
        if (!skip && o[offset] != mapping.last_o[offset]) return false;
    }
    return true;
}

void invalidate_stale_state_mapping(void *o_object) {
    if (o_object == nullptr) return;
    for (const auto &entry : g_objects)
        if (entry.object == o_object && entry.kind == ObjectKind::State &&
            !state_mapping_current(entry)) {
            destroy_mapping_object(o_object, true);
            return;
        }
}

void apply_external_master_inputs(const uint8_t *o_bytes, uint8_t *g_bytes) {
    std::memcpy(g_bytes + kGfxDrawModeOffset, o_bytes + kGfxDrawModeOffset,
                sizeof(std::uint32_t));
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::size_t word_offset = kWordCountBase + slot * kSlotStride;
        std::memcpy(g_bytes + word_offset, o_bytes + word_offset,
                    sizeof(std::uint32_t));
    }
    g_bytes[kDirtyOffset] = o_bytes[kDirtyOffset];
    g_bytes[kWireframeByteOffset] = o_bytes[kWireframeByteOffset];
}

bool sync_master(Call &call, void *o_master, uint32_t *missing_fields,
                 uint32_t *required_bits) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent))
        return false;
    const auto *o_bytes = static_cast<const uint8_t *>(o_master);
    uint32_t missing = 0;
    uint8_t *master = nullptr;
    if (g_master.empty()) {
        if (g_backend.build_initial_master == nullptr ||
            !g_backend.build_initial_master(call, o_bytes, &missing, master))
            return false;
    } else if (g_master.size() != kMasterExtent) {
        return false;
    } else {
        master = g_master.data();
    }
    apply_external_master_inputs(o_bytes, master);
    // A destroyed binding can remain in the master across calls. Remember the
    // O/G pair while the O object is still released so address reuse by a
    // later allocation cannot turn that stale slot into a false binding.
    auto observe_stale = [&](std::size_t offset, ObjectKind kind) {
        void *o_pointer = nullptr, *g_pointer = nullptr;
        std::memcpy(&o_pointer, o_bytes + offset, sizeof o_pointer);
        std::memcpy(&g_pointer, master + offset, sizeof g_pointer);
        if (o_pointer == nullptr || find_mapping(o_pointer) != nullptr) return;
        for (const auto &released : g_released) {
            if (released.object == o_pointer && released.kind == kind &&
                released.shadow == g_pointer) {
                remember_stale_binding_at(offset, kind, o_pointer, g_pointer);
                return;
            }
        }
    };
    observe_stale(kGfxDrawShaderOffset, ObjectKind::Shader);
    observe_stale(kGfxDrawTargetOffset, ObjectKind::Target);
    observe_stale(kGfxMasterFallbackTextureOffset, ObjectKind::Texture);
    for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot)
        observe_stale(kGfxDrawVertexBuffer0Offset + slot * 8u,
                      ObjectKind::VertexBuffer);
    // Report missing producers and external constant-buffer bindings without
    // rewriting renderer-produced bindings from the original master.
    const struct { std::size_t offset; ObjectKind kind; uint32_t bit; } inputs[] = {
        {kGfxDrawShaderOffset, ObjectKind::Shader, 1u << 0},
        {kGfxDrawTargetOffset, ObjectKind::Target, 1u << 1},
        {0x80, ObjectKind::State, 1u << 2},
        {0x88, ObjectKind::State, 1u << 3},
        {0x90, ObjectKind::State, 1u << 4},
        {kGfxMasterFallbackTextureOffset, ObjectKind::Texture, 1u << 5},
    };
    for (const auto &field : inputs) {
        void *o_pointer = nullptr;
        std::memcpy(&o_pointer, o_bytes + field.offset, sizeof o_pointer);
        if (o_pointer == nullptr) continue;
        MappedObject *mapping = find_mapping(o_pointer);
        if (field.kind == ObjectKind::State) {
            if (mapping == nullptr) mapping = map_default_state(o_pointer);
            if ((mapping == nullptr || mapping->kind != ObjectKind::State) &&
                !has_released_identity(o_pointer, ObjectKind::State))
                missing |= field.bit;
        } else if (!has_object_identity(o_pointer, field.kind)) {
            missing |= field.bit;
        }
    }
    for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot) {
        const std::size_t offset = kGfxDrawVertexBuffer0Offset + slot * 8u;
        void *o_pointer = nullptr;
        std::memcpy(&o_pointer, o_bytes + offset, sizeof o_pointer);
        if (o_pointer == nullptr) continue;
        if (!has_object_identity(o_pointer, ObjectKind::VertexBuffer))
            missing |= 1u << (12u + slot);
    }
    // Constant-buffer slots are documented external inputs owned by the
    // unshadowed setter. Import them with maximum-extent alias sharing.
    struct SlotInput {
        void *o_buffer = nullptr;
        std::uint32_t bit = 0;
        std::size_t total = 0;
        bool valid = true;
    };
    SlotInput slots[kSlotCount] = {};
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::size_t offset = kBufferBase + slot * kSlotStride;
        SlotInput &input = slots[slot];
        input.bit = 1u << (6u + slot);
        std::memcpy(&input.o_buffer, o_bytes + offset, sizeof input.o_buffer);
        if (input.o_buffer == nullptr) continue;
        const std::uint32_t word_count = load_u32(
            o_bytes, kWordCountBase + slot * kSlotStride);
        const std::uint64_t bytes = static_cast<std::uint64_t>(word_count) * 16u;
        if (bytes > SIZE_MAX ||
            !eu4_live_range_readable(input.o_buffer, kGfxDrawCbHeaderMinSize)) {
            input.valid = false;
            missing |= input.bit;
            continue;
        }
        const void *payload = nullptr;
        std::memcpy(&payload, static_cast<const uint8_t *>(input.o_buffer) + 8,
                    sizeof payload);
        if (bytes != 0 &&
            (payload == nullptr ||
             !eu4_live_range_readable(payload, static_cast<std::size_t>(bytes)))) {
            input.valid = false;
            missing |= input.bit;
            continue;
        }
        input.total = kGfxDrawCbHeaderMinSize + static_cast<std::size_t>(bytes);
    }
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        SlotInput &input = slots[slot];
        if (input.o_buffer == nullptr || !input.valid) continue;
        std::size_t group_total = input.total;
        for (std::size_t other = 0; other < kSlotCount; ++other) {
            if (other != slot && slots[other].o_buffer == input.o_buffer &&
                slots[other].valid && slots[other].total > group_total)
                group_total = slots[other].total;
        }
        if (!refresh_constant_buffer_group(input.o_buffer, group_total, &missing,
                                           input.bit))
            input.valid = false;
    }
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::size_t offset = kBufferBase + slot * kSlotStride;
        void *g_pointer = nullptr;
        if (slots[slot].o_buffer != nullptr && slots[slot].valid) {
            MappedObject *mapping = find_mapping(slots[slot].o_buffer);
            if (mapping != nullptr && mapping->kind == ObjectKind::ConstantBuffer)
                g_pointer = mapping->shadow;
            else
                missing |= slots[slot].bit;
        }
        std::memcpy(master + offset, &g_pointer, sizeof g_pointer);
    }
    void *self = g_master.data();
    std::memcpy(master, &self, sizeof self);
    call.original_master = o_master;
    call.original_master_size = kMasterExtent;
    call.original_master_before.assign(o_bytes, o_bytes + kMasterExtent);
    call.missing_fields = missing;
    if (missing_fields != nullptr) *missing_fields |= missing;
    if (required_bits != nullptr && (missing & *required_bits) != 0) return false;
    return true;
}

void reset_master_ptr() {
    g_shadow_master = g_master.empty() ? nullptr : g_master.data();
    if (!g_master.empty()) {
        void *self = g_master.data();
        std::memcpy(g_master.data(), &self, sizeof self);
    }
}

bool compare_pointer_field(const uint8_t *o_bytes, const uint8_t *g_bytes,
                           std::size_t offset, ObjectKind kind) {
    void *o_pointer = nullptr, *g_pointer = nullptr;
    std::memcpy(&o_pointer, o_bytes + offset, sizeof o_pointer);
    std::memcpy(&g_pointer, g_bytes + offset, sizeof g_pointer);
    if (o_pointer == nullptr) return g_pointer == nullptr;
    MappedObject *mapping = find_mapping(o_pointer);
    if (mapping != nullptr && mapping->kind == kind)
        return g_pointer == mapping->shadow;
    for (const auto &released : g_released)
        if (released.object == o_pointer && released.kind == kind)
            return g_pointer == released.shadow;
    return g_pointer == nullptr;
}

bool compare_master(const uint8_t *o_master, const char *kind_reason) {
    if (g_master.empty() || o_master == nullptr) return true;
    auto *o_bytes = static_cast<const uint8_t *>(o_master);
    auto *g_bytes = g_master.data();
    std::size_t offset = 0;
    {
        void *o_self = nullptr, *g_self = nullptr;
        std::memcpy(&o_self, o_bytes, sizeof o_self);
        std::memcpy(&g_self, g_bytes, sizeof g_self);
        if (o_self != o_master || g_self != g_master.data()) {
            record_issue_effect("master self-pointer", "original master identity",
                                "candidate master identity");
            stop_shadow("cpu_divergence", g_active_call ? g_active_call->site : -1,
                        kind_reason ? kind_reason : "master self-pointer differs");
            return false;
        }
    }
    const std::size_t fields[] = {
        kGfxDrawShaderOffset, kGfxDrawTargetOffset, 0x80, 0x88, 0x90,
        kGfxMasterFallbackTextureOffset};
    const ObjectKind kinds[] = {ObjectKind::Shader, ObjectKind::Target, ObjectKind::State,
                                ObjectKind::State, ObjectKind::State, ObjectKind::Texture};
    for (std::size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        const std::size_t field = fields[i];
        if (stale_master_binding(field, o_bytes, g_bytes)) continue;
        if (!compare_pointer_field(o_bytes, g_bytes, field, kinds[i])) {
            offset = field;
            goto mismatch;
        }
    }
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::size_t field = kBufferBase + slot * kSlotStride;
        void *o_pointer = nullptr, *g_pointer = nullptr;
        std::memcpy(&o_pointer, o_bytes + field, sizeof o_pointer);
        std::memcpy(&g_pointer, g_bytes + field, sizeof g_pointer);
        if (o_pointer != nullptr) {
            MappedObject *mapping = find_mapping(o_pointer);
            if (mapping == nullptr || mapping->kind != ObjectKind::ConstantBuffer ||
                mapping->shadow != g_pointer)
                { offset = field; goto mismatch; }
        } else if (g_pointer != nullptr) { offset = field; goto mismatch; }
    }
    for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot) {
        const std::size_t field = kGfxDrawVertexBuffer0Offset + slot * 8u;
        if (stale_master_binding(field, o_bytes, g_bytes)) continue;
        if (!compare_pointer_field(o_bytes, g_bytes, field, ObjectKind::VertexBuffer))
            { offset = field; goto mismatch; }
    }
    for (std::size_t i = 0; i < kMasterExtent; ++i) {
        bool pointer_field = i < sizeof(void *);
        for (std::size_t field : fields)
            if (i >= field && i < field + sizeof(void *)) pointer_field = true;
        for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
            const std::size_t field = kBufferBase + slot * kSlotStride;
            if (i >= field && i < field + sizeof(void *)) pointer_field = true;
        }
        for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot) {
            const std::size_t field = kGfxDrawVertexBuffer0Offset + slot * 8u;
            if (i >= field && i < field + sizeof(void *)) pointer_field = true;
        }
        // The G master keeps its own backend context pointer.
        if (i >= kGfxMasterBackendContextOffset &&
            i < kGfxMasterBackendContextOffset + sizeof(void *))
            pointer_field = true;
        // State-header padding bytes are shared with gfx_state_contract.h.
        static constexpr std::uint8_t kBlendUnwritten[] = {EU4_GFX_BLEND_STATE_UNWRITTEN};
        static constexpr std::uint8_t kDepthUnwritten[] = {EU4_GFX_DEPTH_STATE_UNWRITTEN};
        static constexpr std::uint8_t kRasterUnwritten[] = {EU4_GFX_RASTER_STATE_UNWRITTEN};
        for (std::size_t offset : kBlendUnwritten)
            if (offset < EU4_GFX_BLEND_SNAPSHOT_SIZE &&
                i == kGfxMasterBlendSnapshotOffset + offset) pointer_field = true;
        for (std::size_t offset : kDepthUnwritten)
            if (offset < EU4_GFX_DEPTH_SNAPSHOT_SIZE &&
                i == kGfxMasterDepthSnapshotOffset + offset) pointer_field = true;
        for (std::size_t offset : kRasterUnwritten)
            if (offset < EU4_GFX_RASTER_SNAPSHOT_SIZE &&
                i == kGfxMasterRasterSnapshotOffset + offset) pointer_field = true;
        if (!pointer_field && o_bytes[i] != g_bytes[i]) {
            offset = i;
            goto mismatch;
        }
    }
    return true;
mismatch:
    {
        char expected[32] = {}, actual[32] = {};
        std::snprintf(expected, sizeof expected, "offset=0x%zx byte=0x%02x", offset,
                      o_bytes[offset]);
        std::snprintf(actual, sizeof actual, "offset=0x%zx byte=0x%02x", offset,
                      g_bytes[offset]);
        record_issue_effect("master state", expected, actual);
    }
    stop_shadow("cpu_divergence", g_active_call ? g_active_call->site : -1,
                kind_reason ? kind_reason : "master state differs");
    return false;
}

void *mapped_state_object(void *o_object) {
    if (o_object == nullptr) return nullptr;
    invalidate_stale_state_mapping(o_object);
    MappedObject *mapping = find_mapping(o_object);
    return mapping != nullptr && mapping->kind == ObjectKind::State
        ? mapping->shadow : nullptr;
}

extern "C" {
extern char eu4_gl_live_installed[8192];
extern char eu4_gl_live_shadow_installed[8192];
void eu4_gl_live_shutdown_body(void *master, void (*delete_context)(void *),
                               void (*free_master)(void *), void *master_slot);
}

std::int32_t g_vertex_count = 0;
CGLContextObj g_shadow_context = nullptr;
Eu4GlNativeDrawable *g_shadow_drawable = nullptr;
Eu4GlDrawableSpec g_shadow_drawable_spec = {};
CGLContextObj g_original_context = nullptr;
uint32_t g_shadow_width = 0;
uint32_t g_shadow_height = 0;
int (*g_shadow_drawable_observer)(Eu4GlDrawableSpec *drawable) = nullptr;
void *(*g_optional_body)(const char *name) =
    [](const char *name) { return dlsym(RTLD_SELF, name); };

// Original initial-context snapshot queries called by _GfxInit before its
// default-state setters. G invokes the same conversions against its own
// context so its initial master is observed rather than imported from O.
constexpr std::uint64_t kRvaGetOpenGLContextRasterizerState = 0x15e9dfa;
constexpr std::uint64_t kRvaGetOpenGLContextDepthStencilState = 0x15e9e8e;
constexpr std::uint64_t kRvaGetOpenGLContextBlendState = 0x15e9f78;

bool set_current_context(CGLContextObj target);
bool ensure_shadow_drawable();

bool enter_context(CGLContextObj target, int site, CGLContextObj *previous) {
    if (previous == nullptr) return false;
    *previous = CGLGetCurrentContext();
    if (*previous == nullptr) {
        stop_restoration_failure(site, "original context unavailable");
        return false;
    }
    if (target == nullptr) {
        stop_restoration_failure(site, "target context unavailable");
        return false;
    }
    if (*previous != target && !set_current_context(target)) {
        stop_restoration_failure(site, "context activation failed");
        return false;
    }
    return true;
}

bool leave_context(CGLContextObj previous, int site) {
    if (!set_current_context(previous)) {
        stop_restoration_failure(site, "context restoration failed");
        return false;
    }
    return true;
}

bool extension_listed(const char *extensions, const char *name) {
    if (extensions == nullptr || name == nullptr) return false;
    const std::size_t length = std::strlen(name);
    const char *cursor = extensions;
    while ((cursor = std::strstr(cursor, name)) != nullptr) {
        if ((cursor == extensions || cursor[-1] == ' ') &&
            (cursor[length] == '\0' || cursor[length] == ' '))
            return true;
        cursor += length;
    }
    return false;
}

bool query_shadow_capabilities(uint8_t *caps) {
    GLint max_texture = 0;
    glGetIntegerv(GL_MAX_TEXTURE_SIZE, &max_texture);
    if (max_texture <= 0) return false;
    const char *extensions = reinterpret_cast<const char *>(glGetString(GL_EXTENSIONS));
    const bool non_power_of_two = extension_listed(extensions, "GL_ARB_texture_non_power_of_two");
    const bool shader_texture_lod = extension_listed(extensions, "GL_ARB_shader_texture_lod");
    const bool draw_instanced = extension_listed(extensions, "GL_ARB_draw_instanced");
    const bool base_vertex = extension_listed(extensions, "GL_ARB_draw_elements_base_vertex");
    const bool instanced_arrays = extension_listed(extensions, "GL_ARB_instanced_arrays");
    const bool multisample = extension_listed(extensions, "GL_EXT_framebuffer_multisample");
    const bool blit = extension_listed(extensions, "GL_EXT_framebuffer_blit");
    const std::uint32_t maximum = static_cast<std::uint32_t>(max_texture);
    std::memcpy(caps, &maximum, sizeof maximum);
    caps[4] = non_power_of_two ? 1 : 0;
    caps[5] = 1;
    caps[6] = shader_texture_lod ? 1 : 0;
    caps[7] = draw_instanced ? 1 : 0;
    caps[8] = base_vertex ? 1 : 0;
    caps[9] = instanced_arrays ? 1 : 0;
    caps[10] = multisample && blit ? 1 : 0;
    return true;
}

bool observe_shadow_capabilities(Call &call, uint8_t *master) {
    CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr) {
        stop_isolation_failure("isolation_failure", call.site,
                               "original context unavailable for capability observation");
    }
    if (!set_current_context(g_shadow_context)) {
        stop_restoration_failure(call.site, "shadow context activation failed");
        return false;
    }
    const bool ok = query_shadow_capabilities(master + kGfxMasterCapsOffset);
    if (ok && g_image_base != 0) {
        using QueryState = void (*)(void *);
        reinterpret_cast<QueryState>(
            g_image_base + kRvaGetOpenGLContextRasterizerState)(
            master + kGfxMasterRasterSnapshotOffset);
        reinterpret_cast<QueryState>(
            g_image_base + kRvaGetOpenGLContextDepthStencilState)(
            master + kGfxMasterDepthSnapshotOffset);
        reinterpret_cast<QueryState>(
            g_image_base + kRvaGetOpenGLContextBlendState)(
            master + kGfxMasterBlendSnapshotOffset);
    }
    if (!set_current_context(previous)) {
        stop_restoration_failure(call.site, "original context restoration failed");
        return false;
    }
    if (!ok) {
        stop_shadow("missing_harness_input", call.site,
                    "shadow GL capabilities are unavailable");
        return false;
    }
    return true;
}

bool build_initial_master(Call &call, const uint8_t *o_bytes, uint32_t *missing,
                          uint8_t *&master) {
    if (!ensure_shadow_drawable()) return false;
    void *blend = gfx_create_default_blend_state();
    void *depth = gfx_create_default_depth_state();
    void *raster = gfx_create_default_raster_state();
    if (blend == nullptr || depth == nullptr || raster == nullptr) {
        if (blend != nullptr) ::operator delete(blend);
        if (depth != nullptr) ::operator delete(depth);
        if (raster != nullptr) ::operator delete(raster);
        stop_shadow("missing_harness_input", call.site,
                    "shadow default state allocation failed");
        return false;
    }
    g_master.assign(kMasterExtent, 0);
    gfx_master_initialize(g_master.data(), blend, depth, raster, nullptr);
    master = g_master.data();
    // Documented engine init inputs imported from the original master.
    std::memcpy(master + kGfxMasterWindowSizeOffset,
                o_bytes + kGfxMasterWindowSizeOffset, 2 * sizeof(std::uint32_t));
    std::memcpy(master + kGfxMasterWindowSizeOffset + 2 * sizeof(std::uint32_t),
                o_bytes + kGfxMasterWindowSizeOffset + 2 * sizeof(std::uint32_t),
                sizeof(std::uint32_t));
    {
        void *window = nullptr;
        std::memcpy(&window, o_bytes + kGfxMasterWindowOffset, sizeof window);
        std::memcpy(master + kGfxMasterWindowOffset, &window, sizeof window);
    }
    if (!observe_shadow_capabilities(call, master)) return false;
    {
        void *context = g_shadow_context;
        std::memcpy(master + kGfxMasterBackendContextOffset, &context, sizeof context);
    }
    // Pair the original default state objects with independently produced G
    // default objects; no original state bytes enter the G master.
    struct DefaultSlot {
        std::size_t offset;
        void *g_state;
        bool (*is_default)(const void *) noexcept;
        std::size_t extent;
        std::uint32_t bit;
    };
    const DefaultSlot defaults[] = {
        {kGfxMasterBlendSlotOffset, blend, gfx_is_default_blend_state, kBlendExtent, 1u << 2},
        {kGfxMasterDepthSlotOffset, depth, gfx_is_default_depth_state, kDepthExtent, 1u << 3},
        {kGfxMasterRasterSlotOffset, raster, gfx_is_default_raster_state, kRasterExtent, 1u << 4},
    };
    for (const auto &slot : defaults) {
        void *o_state = nullptr;
        std::memcpy(&o_state, o_bytes + slot.offset, sizeof o_state);
        if (o_state == nullptr) continue;
        if (!eu4_live_range_readable(o_state, slot.extent) ||
            !slot.is_default(o_state)) {
            *missing |= slot.bit;
            continue;
        }
        MappedObject *mapping = add_mapping(o_state, ObjectKind::State, slot.g_state);
        mapping->last_o.assign(static_cast<const uint8_t *>(o_state),
                               static_cast<const uint8_t *>(o_state) + slot.extent);
    }
    // The fallback texture is produced by the shadowed initialization call.
    void *o_fallback = nullptr;
    std::memcpy(&o_fallback, o_bytes + kGfxMasterFallbackTextureOffset, sizeof o_fallback);
    if (o_fallback != nullptr) {
        MappedObject *mapping = find_mapping(o_fallback);
        if (mapping != nullptr && texture_kind(mapping->kind)) {
            std::memcpy(master + kGfxMasterFallbackTextureOffset, &mapping->shadow,
                        sizeof mapping->shadow);
        } else {
            *missing |= 1u << 5;
        }
    }
    return true;
}

bool set_current_context(CGLContextObj target) {
    if (target == nullptr) return CGLSetCurrentContext(nullptr) == kCGLNoError;
    if (g_shadow_drawable != nullptr && target == g_shadow_context)
        return eu4_gl_native_drawable_make_current(g_shadow_drawable) != 0;
    return CGLSetCurrentContext(target) == kCGLNoError;
}

bool query_drawable(Eu4GlDrawableSpec *drawable) {
    if (g_shadow_drawable_observer == nullptr) return false;
    GLint previous_draw = 0, previous_read = 0;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &previous_draw);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &previous_read);
    if (previous_draw != 0) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    if (previous_read != 0) glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    Eu4GlDrawableSpec value = {};
    const int result = g_shadow_drawable_observer(&value);
    if (previous_draw != 0) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(previous_draw));
    if (previous_read != 0) glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(previous_read));
    if (result != 0 || value.valid == 0 || value.width <= 0 || value.height <= 0 ||
        value.width > 8192 || value.height > 8192 || value.samples < 1 || value.samples > 64 ||
        value.encoding_observed == 0)
        return false;
    if (value.samples <= 1) value.samples = 1;
    value.valid = 1;
    value.verify_attributes = 1;
    *drawable = value;
    return true;
}

bool same_drawable_configuration(const Eu4GlDrawableSpec &a,
                                 const Eu4GlDrawableSpec &b) {
    if (a.width != b.width || a.height != b.height || a.samples != b.samples ||
        a.internal_format != b.internal_format || a.srgb != b.srgb ||
        a.color_encoding != b.color_encoding ||
        a.encoding_observed != b.encoding_observed ||
        a.depth_bits != b.depth_bits || a.stencil_bits != b.stencil_bits ||
        a.depth_format != b.depth_format || a.stencil_format != b.stencil_format)
        return false;
    for (int i = 0; i < 4; ++i)
        if (a.color_bits[i] != b.color_bits[i]) return false;
    return true;
}

bool apply_shadow_framebuffer_srgb(Call &call, bool enabled) {
    CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr)
        stop_isolation_failure("isolation_failure", call.site,
                               "original context unavailable for drawable state");
    if (!set_current_context(g_shadow_context))
        stop_restoration_failure(call.site, "shadow context activation failed");
    if (enabled) glEnable(GL_FRAMEBUFFER_SRGB);
    else glDisable(GL_FRAMEBUFFER_SRGB);
    if (!set_current_context(previous))
        stop_restoration_failure(call.site, "original context restoration failed");
    return true;
}

bool open_shadow_drawable(const Eu4GlDrawableSpec &drawable) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    if (g_shadow_drawable != nullptr) {
        stop_shadow("unsupported_observation", site,
                    "shadow drawable replacement is not supported after context creation");
        return false;
    }
    const CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr)
        stop_isolation_failure("isolation_failure", site, "original context unavailable");
    Eu4GlDrawableSpec desired = drawable;
    Eu4GlNativeDrawable *opened = nullptr;
    char reason[512] = {};
    const Eu4Status status = eu4_gl_native_drawable_open(
        &desired, &opened, reason, sizeof reason);
    if (status != EU4_OK || opened == nullptr) {
        if (opened != nullptr) eu4_gl_native_drawable_close(&opened);
        if (!set_current_context(previous))
            stop_restoration_failure(site, "original context restoration failed");
        stop_shadow("unsupported_observation", site,
                    reason[0] ? reason : "original drawable configuration could not be shadowed");
        return false;
    }
    if (!set_current_context(previous)) {
        eu4_gl_native_drawable_close(&opened);
        stop_restoration_failure(site, "original context restoration failed");
    }
    g_shadow_drawable = opened;
    g_shadow_context = static_cast<CGLContextObj>(eu4_gl_native_drawable_context(opened));
    g_shadow_drawable_spec = desired;
    g_shadow_width = static_cast<uint32_t>(desired.width);
    g_shadow_height = static_cast<uint32_t>(desired.height);
    if (g_observer.context != nullptr) g_observer.context(g_shadow_context);
    return true;
}

bool ensure_shadow_drawable() {
    if (g_shadow_drawable != nullptr && g_shadow_context != nullptr) return true;
    Eu4GlDrawableSpec drawable = {};
    if (!query_drawable(&drawable)) {
        stop_shadow("unsupported_observation",
                    g_active_call != nullptr ? g_active_call->site : -1,
                    "original drawable configuration could not be observed");
        return false;
    }
    return open_shadow_drawable(drawable);
}

bool drawable_extent_changed() {
    CGLContextObj current = CGLGetCurrentContext();
    if (current == nullptr) return true;
    GLint extent[2] = {0, 0};
    if (CGLGetParameter(current, kCGLCPSurfaceBackingSize, extent) == kCGLNoError &&
        extent[0] > 0 && extent[1] > 0)
        return static_cast<uint32_t>(extent[0]) != g_shadow_width ||
               static_cast<uint32_t>(extent[1]) != g_shadow_height;
    return true;
}

bool drawable_attachment_changed() {
    if (g_shadow_drawable == nullptr) return true;
    GLint samples = 0;
    glGetIntegerv(GL_SAMPLES, &samples);
    const int normalized_samples = samples > 1 ? samples : 1;
    if (normalized_samples != g_shadow_drawable_spec.samples) return true;
    const GLenum bit_names[4] = {GL_RED_BITS, GL_GREEN_BITS, GL_BLUE_BITS,
                                 GL_ALPHA_BITS};
    for (int i = 0; i < 4; ++i) {
        GLint bits = 0;
        glGetIntegerv(bit_names[i], &bits);
        if (bits != g_shadow_drawable_spec.color_bits[i]) return true;
    }
    GLint depth = 0, stencil = 0;
    glGetIntegerv(GL_DEPTH_BITS, &depth);
    glGetIntegerv(GL_STENCIL_BITS, &stencil);
    if (depth != g_shadow_drawable_spec.depth_bits ||
        stencil != g_shadow_drawable_spec.stencil_bits)
        return true;
    GLint encoding = GL_LINEAR;
    glGetFramebufferAttachmentParameteriv(
        GL_DRAW_FRAMEBUFFER, GL_BACK_LEFT,
        GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
    const bool encoding_ok = glGetError() == GL_NO_ERROR;
    if (encoding_ok && encoding != g_shadow_drawable_spec.color_encoding)
        return true;
    return false;
}

bool require_shadow_drawable(Call &call, bool force = false) {
    if (g_shadow_drawable != nullptr && !force && !drawable_extent_changed() &&
        !drawable_attachment_changed()) {
        const bool srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) == GL_TRUE;
        if ((srgb ? 1 : 0) != g_shadow_drawable_spec.framebuffer_srgb) {
            if (!apply_shadow_framebuffer_srgb(call, srgb)) return false;
            g_shadow_drawable_spec.framebuffer_srgb = srgb ? 1 : 0;
        }
        return true;
    }
    Eu4GlDrawableSpec drawable = {};
    if (!query_drawable(&drawable)) {
        stop_shadow("unsupported_observation", call.site,
                    "original drawable configuration could not be observed");
        return false;
    }
    const Eu4GlDrawableSpec &wanted = drawable;
    if (g_shadow_drawable == nullptr) return open_shadow_drawable(drawable);
    if (!same_drawable_configuration(wanted, g_shadow_drawable_spec)) {
        stop_shadow("unsupported_observation", call.site,
                    "original drawable extent or attachment format changed; "
                    "G context resources cannot be preserved by in-place update");
        return false;
    }
    if (wanted.framebuffer_srgb != g_shadow_drawable_spec.framebuffer_srgb) {
        if (!apply_shadow_framebuffer_srgb(call, wanted.framebuffer_srgb != 0))
            return false;
        g_shadow_drawable_spec.framebuffer_srgb = wanted.framebuffer_srgb;
    }
    return true;
}

bool begin_shadow_scope(CGLContextObj *saved) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    if (saved == nullptr) return false;
    *saved = CGLGetCurrentContext();
    if (*saved == nullptr)
        stop_isolation_failure("isolation_failure", site, "original context unavailable");
    g_original_context = *saved;
    if (!ensure_shadow_drawable()) return false;
    return enter_context(g_shadow_context, site, saved);
}

bool end_shadow_scope(CGLContextObj saved) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    return leave_context(saved, site);
}

}  // namespace eu4::gl_shadow

using namespace eu4::gl_shadow;

namespace eu4::gl_shadow {

std::int32_t g_index_count = 0;
std::uint32_t g_index_top = 0;
void *g_index_cache[256] = {};
Eu4GlLiveIndexState g_index_state;

void *original_for(int site) {
    return site >= 0 && site < static_cast<int>(g_sites.size()) ? g_sites[site].original : nullptr;
}

template <typename Factory>
void *produce_object(Call &call, void *original_result, const char *difference,
                     Factory factory, bool graphics = true) {
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = factory();
    }, graphics);
    if (g_stopped) return nullptr;
    if ((original_result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", original_result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, difference);
        return nullptr;
    }
    return g_result;
}

void finish_state_object(Call &call, void *original_result, const void *description,
                         std::size_t descriptor_size, std::size_t extent,
                         void *(*factory)(const void *)) {
    if (description != nullptr && !eu4_live_range_readable(description, descriptor_size)) {
        stop_shadow("missing_harness_input", call.site, "state descriptor is unreadable");
        return;
    }
    if (description == nullptr && !call.input_null[0]) {
        stop_shadow("missing_harness_input", call.site, "state descriptor is unreadable");
        return;
    }
    void *g_result = produce_object(
        call, original_result, "state creation returned a different result",
        [&] {
            return factory(call.input_null[0] ? nullptr : call.snapshot[0].data());
        }, false);
    if (g_stopped || original_result == nullptr) return;
    if (!eu4_live_range_readable(original_result, extent)) {
        stop_shadow("unsupported_observation", call.site, "state result is unreadable");
        return;
    }
    MappedObject *mapping = add_mapping(original_result, ObjectKind::State, g_result);
    mapping->last_o.assign(static_cast<const uint8_t *>(original_result),
                           static_cast<const uint8_t *>(original_result) + extent);
}

void finish_master(Call &call) {
    if (call.original_master != nullptr) {
        const auto *o_master = static_cast<const uint8_t *>(call.original_master);
        compare_master(o_master, "engine master differs from the original");
    }
}

bool prepare_master_handle(Call &call, void *handle, bool indirect, int snapshot_slot,
                           const char *what, void *&o_master) {
    o_master = handle;
    if (indirect) {
        if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
            stop_shadow("missing_harness_input", call.site, what);
            return false;
        }
        o_master = load_pointer(handle, 0);
    }
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, what);
        return false;
    }
    if (snapshot_slot >= 0) snapshot_master_input(call, snapshot_slot, o_master);
    return true;
}

bool sync_master_checked(Call &call, void *o_master, const char *kind, const char *what) {
    if (sync_master(call, o_master)) return true;
    stop_shadow(kind, call.site, what);
    return false;
}

bool stop_missing_fields(Call &call, uint32_t bits, const char *reason) {
    if ((call.missing_fields & bits) == 0) return false;
    stop_shadow("missing_producer", call.site, reason);
    return true;
}

bool prepare_descriptor(Call &call, const void *description, std::size_t size,
                        const char *what) {
    call.input_null[0] = description == nullptr;
    if (description == nullptr) return true;
    if (!eu4_live_range_readable(description, size)) {
        stop_shadow("missing_harness_input", call.site, what);
        return false;
    }
    snapshot_bytes(call, 0, description, size);
    return true;
}

bool same_object_kind(uint32_t actual, ObjectKind expected) {
    return actual == expected || (texture_kind(actual) && texture_kind(expected));
}

MappedObject *prepare_mapped_object(Call &call, void *object, ObjectKind kind,
                                    std::size_t extent, int snapshot_slot,
                                    const char *producer,
                                    const char *stop_kind = "missing_producer") {
    if (object == nullptr) return nullptr;
    MappedObject *mapping = find_mapping(object);
    if (mapping == nullptr || !same_object_kind(mapping->kind, kind)) {
        if (snapshot_slot >= 0 && eu4_live_range_readable(object, extent))
            snapshot_bytes(call, snapshot_slot, object, extent);
        stop_shadow(stop_kind, call.site, producer);
        return nullptr;
    }
    return mapping;
}

template <typename Body>
void finish_master_call(Call &call, Body body) {
    run_reconstructed(call, "candidate_refusal", body);
    if (!g_stopped) finish_master(call);
}

// ---- state setters -------------------------------------------------------
bool prepare_state_setter(Call &call, void **handle, const void *state, uint32_t field,
                          std::size_t size) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 1,
                               "state-setter handle or master is unreadable", o_master) ||
        !sync_master_checked(call, o_master, "missing_harness_input",
                             "engine master is unreadable"))
        return false;
    void *o_state = const_cast<void *>(state);
    if (o_state == nullptr) o_state = load_pointer(o_master, field);
    MappedObject *mapping = o_state != nullptr ? map_default_state(o_state) : nullptr;
    void *g_state = mapping != nullptr && mapping->kind == ObjectKind::State
        ? mapping->shadow : mapped_state_object(o_state);
    if (o_state != nullptr && g_state == nullptr) {
        if (eu4_live_range_readable(o_state, size))
            snapshot_bytes(call, 0, o_state, size);
        record_issue_effect("state producer",
                            "state object created by the reconstructed state producer",
                            "no mapped reconstructed state object");
        stop_shadow("missing_producer", call.site,
                    "missing producer state-object creation");
        return false;
    }
    call.shadow_objects[0] = g_state;
    reset_master_ptr();
    return true;
}

// ---- state creation ------------------------------------------------------
bool shadow_prepare_blend_state(Call &call, void *, const void *description) {
    return prepare_descriptor(call, description, 0x24, "blend descriptor is unreadable");
}

bool shadow_prepare_depth_state(Call &call, void *, const void *description) {
    return prepare_descriptor(call, description, 0x28, "depth descriptor is unreadable");
}

void shadow_finish_blend_state(Call &call, void *result, void *, const void *description) {
    finish_state_object(call, result, description, 0x24, kBlendExtent,
                        [](const void *d) {
                            return eu4_gl_live_create_blend_state(nullptr, d);
                        });
}

void shadow_finish_depth_state(Call &call, void *result, void *, const void *description) {
    finish_state_object(call, result, description, 0x28, kDepthExtent,
                        [](const void *d) {
                            return eu4_gl_live_create_depth_stencil_state(nullptr, d);
                        });
}

// ---- shader --------------------------------------------------------------
bool shadow_prepare_shader(Call &call, void **handle, void *shader) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, -1,
                               "shader handle or master is unreadable", o_master))
        return false;
    if (shader != nullptr) {
        MappedObject *mapping = prepare_mapped_object(
            call, shader, ObjectKind::Shader, kShaderExtent, 1,
            "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
        if (mapping == nullptr) return false;
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "engine master is unreadable"))
        return false;
    void *old_shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (old_shader != nullptr && old_shader != shader && (call.missing_fields & 1u) != 0) {
        if (eu4_live_range_readable(old_shader, kShaderExtent))
            snapshot_bytes(call, 2, old_shader, kShaderExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
    if (old_shader != nullptr) {
        MappedObject *old_mapping = find_mapping(old_shader);
        if (old_mapping != nullptr && !sync_shader_inputs(*old_mapping, old_shader)) {
            stop_shadow("unsupported_observation", call.site,
                        "old shader inputs are unreadable");
            return false;
        }
    }
    reset_master_ptr();
    return true;
}

void shadow_finish_shader(Call &call, void **, void *) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_shader(&g_shadow_master,
                               static_cast<void *>(call.shadow_objects[0]));
    });
}

bool shadow_prepare_link_shader(Call &call, void *, void *shader) {
    if (shader == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, shader, ObjectKind::Shader, kShaderExtent, 1,
        "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
    if (mapping == nullptr) return false;
    if (!eu4_live_range_readable(shader, kShaderExtent)) {
        stop_shadow("cpu_divergence", call.site, "shader header is unreadable");
        return false;
    }
    if (!sync_shader_inputs(*mapping, shader)) {
        stop_shadow("unsupported_observation", call.site,
                    "shader inputs are unreadable");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    snapshot_bytes(call, 0, shader, kShaderExtent);
    return true;
}

void shadow_finish_link_shader(Call &call, int result, void *, void *shader) {
    int g_result = 0;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_link_shader(nullptr, call.shadow_objects[0]);
    });
    if (g_stopped) return;
    if ((result != 0) != (g_result != 0)) {
        stop_shadow("cpu_divergence", call.site, "shader link result differs");
        return;
    }
    if (shader == nullptr) return;
    MappedObject *mapping = find_mapping(shader);
    if (mapping != nullptr) commit_object_o(*mapping, shader, kShaderExtent);
}

bool shadow_prepare_destroy_shader(Call &call, void *shader) {
    if (shader == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, shader, ObjectKind::Shader, kShaderExtent, 1,
        "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
    if (mapping == nullptr) return false;
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void shadow_finish_destroy_shader(Call &call, void *shader) {
    void *shadow = call.shadow_objects[0];
    MappedObject *mapping = shader != nullptr ? find_mapping(shader) : nullptr;
    if (mapping != nullptr) {
        mapping->aux = nullptr;
        mapping->destroy_aux = nullptr;
    }
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_destroy_shader(shadow);
    });
    if (!g_stopped && shader != nullptr) release_mapping(shader, false);
}

// ---- texture -------------------------------------------------------------
bool shadow_prepare_initialize_texture(Call &call, void *, void *header, const void *description, const void *images, std::uint32_t count) {
    if (header == nullptr || !eu4_live_range_readable(header, kTextureExtent)) {
        stop_shadow("missing_harness_input", call.site, "texture header is unreadable");
        return false;
    }
    if (description == nullptr || !eu4_live_range_readable(description, 0x14)) {
        stop_shadow("missing_harness_input", call.site, "texture description is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, description, 0x14);
    const std::size_t array_bytes =
        static_cast<std::size_t>(count) * 0x20u;
    if (array_bytes != 0 &&
        (images == nullptr || !eu4_live_range_readable(images, array_bytes))) {
        stop_shadow("missing_harness_input", call.site, "texture image array is unreadable");
        return false;
    }
    snapshot_bytes(call, 1, images, array_bytes);
    std::size_t total = 0;
    for (uint32_t i = 0; i < count; ++i) {
        const auto *record = static_cast<const uint8_t *>(images) + i * 0x20u;
        const uint32_t size = load_u32(record, 0x10);
        const void *data = load_pointer(record, 0x18);
        if (size != 0 && (data == nullptr || !eu4_live_range_readable(data, size))) {
            stop_shadow("missing_harness_input", call.site, "texture image payload is unreadable");
            return false;
        }
        total += size;
    }
    call.snapshot[2].resize(total);
    std::size_t offset = 0;
    for (uint32_t i = 0; i < count; ++i) {
        auto *record = call.snapshot[1].data() + i * 0x20u;
        const uint32_t size = load_u32(record, 0x10);
        const auto *data = static_cast<const uint8_t *>(
            load_pointer(static_cast<const uint8_t *>(images) + i * 0x20u, 0x18));
        if (size != 0) {
            std::memcpy(call.snapshot[2].data() + offset, data, size);
            void *pointer = call.snapshot[2].data() + offset;
            std::memcpy(record + 0x18, &pointer, sizeof pointer);
            offset += size;
        }
    }
    void *shadow = shadow_allocate(kTextureExtent);
    if (shadow == nullptr) {
        stop_shadow("candidate_refusal", call.site, "texture shadow allocation failed");
        return false;
    }
    std::memset(shadow, 0, kTextureExtent);
    call.shadow_objects[0] = shadow;
    return true;
}

Eu4GlCompressedRead compressed_texture_read_entry() {
    if (g_image_base != 0) {
        static constexpr std::uint64_t kRvaGlewGetCompressedTexImage = 0x2251ed0;
        auto get = *reinterpret_cast<Eu4GlCompressedRead *>(
            g_image_base + kRvaGlewGetCompressedTexImage);
        if (get != nullptr) return get;
    }
    void *symbol = dlsym(RTLD_DEFAULT, "___glewGetCompressedTexImage");
    if (symbol != nullptr) {
        auto get = *reinterpret_cast<Eu4GlCompressedRead *>(symbol);
        if (get != nullptr) return get;
    }
    return reinterpret_cast<Eu4GlCompressedRead>(&glGetCompressedTexImage);
}

bool read_buffer_content(CGLContextObj context, GLenum target, GLuint name,
                        std::vector<uint8_t> &out) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr) return false;
    if (context != previous && !enter_context(context, site, &previous))
        return false;
    const GLenum binding = target == GL_ARRAY_BUFFER
        ? GL_ARRAY_BUFFER_BINDING : GL_ELEMENT_ARRAY_BUFFER_BINDING;
    GLint old = 0;
    glGetIntegerv(binding, &old);
    glBindBuffer(target, name);
    GLint size = 0;
    glGetBufferParameteriv(target, GL_BUFFER_SIZE, &size);
    bool ok = size >= 0;
    if (ok) {
        out.resize(static_cast<std::size_t>(size));
        if (size > 0)
            glGetBufferSubData(target, 0, size, out.data());
        if (glGetError() != GL_NO_ERROR) ok = false;
    }
    glBindBuffer(target, static_cast<GLuint>(old));
    if (context != previous && !leave_context(previous, site)) return false;
    return ok;
}

bool read_texture_content(CGLContextObj context, const uint8_t *header, GLenum target,
                          uint32_t level, Eu4GlTextureLevel &descriptor,
                          std::vector<uint8_t> &out, char *why, size_t why_size) {
    if (why != nullptr && why_size != 0) why[0] = '\0';
    descriptor = {};
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr) {
        if (why != nullptr && why_size != 0)
            std::snprintf(why, why_size, "texture context is unavailable");
        return false;
    }
    if (context != previous && !enter_context(context, site, &previous)) return false;
    GLint active = 0, old = 0;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &active);
    glActiveTexture(GL_TEXTURE0);
    const GLenum bind_target = target == GL_TEXTURE_2D ? GL_TEXTURE_2D
                                                       : GL_TEXTURE_CUBE_MAP;
    glGetIntegerv(bind_target == GL_TEXTURE_2D ? GL_TEXTURE_BINDING_2D
                                               : GL_TEXTURE_BINDING_CUBE_MAP, &old);
    glBindTexture(bind_target, load_u32(header, 4));
    char detail[256] = {};
    Eu4Status status = eu4_gl_query_texture_level(
        target, static_cast<GLint>(level), &descriptor, detail, sizeof detail);
    bool ok = status == EU4_OK && descriptor.width > 0 && descriptor.height > 0;
    if (!ok) {
        if (why != nullptr && why_size != 0) {
            if (status == EU4_OK)
                std::snprintf(why, why_size, "texture level is unallocated");
            else
                std::snprintf(why, why_size, "%s", detail);
        }
        descriptor = {};
    } else {
        out.resize(static_cast<std::size_t>(descriptor.payload));
        status = eu4_gl_read_texture_level(
            target, static_cast<GLint>(level), &descriptor, out.data(),
            compressed_texture_read_entry(), detail, sizeof detail);
        if (status != EU4_OK) {
            out.clear();
            descriptor = {};
            ok = false;
            if (why != nullptr && why_size != 0)
                std::snprintf(why, why_size, "%s", detail);
        }
    }
    glBindTexture(bind_target, static_cast<GLuint>(old));
    glActiveTexture(static_cast<GLenum>(active));
    if (context != previous && !leave_context(previous, site)) return false;
    return ok;
}

bool compare_texture_level(Call &call, const uint8_t *o_header, const uint8_t *g_header,
                           GLenum target, uint32_t level, uint32_t width, uint32_t height,
                           const char *what) {
    std::vector<uint8_t> o_pixels, g_pixels;
    Eu4GlTextureLevel o_level = {}, g_level = {};
    char o_why[256] = {}, g_why[256] = {};
    const bool o_ok = read_texture_content(g_original_context, o_header, target, level,
                                           o_level, o_pixels, o_why, sizeof o_why);
    const bool g_ok = o_ok
        ? read_texture_content(g_shadow_context, g_header, target, level, g_level,
                               g_pixels, g_why, sizeof g_why)
        : false;
    if (!o_ok || !g_ok) {
        char reason[512] = {};
        std::snprintf(reason, sizeof reason,
                      "texture readback is unsupported for this observation: %s %s",
                      o_ok ? "candidate" : "original",
                      o_ok ? (g_why[0] ? g_why : "unknown")
                           : (o_why[0] ? o_why : "unknown"));
        stop_shadow("unsupported_observation", call.site, reason);
        return false;
    }
    if (o_level.format != g_level.format || o_level.width != g_level.width ||
        o_level.height != g_level.height || o_level.payload != g_level.payload ||
        o_level.compressed != g_level.compressed) {
        char expected[160] = {}, actual[160] = {};
        std::snprintf(expected, sizeof expected,
                      "format 0x%x extent %dx%d payload %llu%s",
                      (unsigned)o_level.format, (int)o_level.width, (int)o_level.height,
                      (unsigned long long)o_level.payload,
                      o_level.compressed ? " compressed" : "");
        std::snprintf(actual, sizeof actual,
                      "candidate format 0x%x extent %dx%d payload %llu%s",
                      (unsigned)g_level.format, (int)g_level.width, (int)g_level.height,
                      (unsigned long long)g_level.payload,
                      g_level.compressed ? " compressed" : "");
        record_issue_effect(what, expected, actual);
        stop_shadow("resource_divergence", call.site,
                    "texture level format or extent differs from the original");
        return false;
    }
    if (o_level.width != static_cast<GLint>(width) ||
        o_level.height != static_cast<GLint>(height)) {
        char expected[160] = {}, actual[160] = {};
        std::snprintf(expected, sizeof expected,
                      "input texture extent %ux%u", width, height);
        std::snprintf(actual, sizeof actual,
                      "observed texture extent %dx%d", (int)o_level.width,
                      (int)o_level.height);
        record_issue_effect(what, expected, actual);
        stop_shadow("resource_divergence", call.site,
                    "texture level extent differs from the input record");
        return false;
    }
    if (o_pixels.size() != g_pixels.size() ||
        std::memcmp(o_pixels.data(), g_pixels.data(), o_pixels.size()) != 0) {
        if (o_pixels.size() != g_pixels.size())
            record_issue_effect(what, "texture extent differs", "candidate texture extent");
        else
            record_first_difference(what, o_pixels.data(), g_pixels.data(), o_pixels.size());
        stop_shadow("resource_divergence", call.site, what);
        return false;
    }
    return true;
}

bool compare_initialized_textures(Call &call, const uint8_t *o_header,
                                  const uint8_t *g_header, const uint8_t *records,
                                  uint32_t count) {
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t *record = records + static_cast<std::size_t>(i) * 0x20u;
        const uint32_t level = load_u32(record, 0);
        const uint32_t face = load_u32(record, 4);
        const uint32_t width = load_u32(record, 8);
        const uint32_t height = load_u32(record, 0xc);
        const GLenum target = load_u32(o_header, 0x18) == 0
            ? GL_TEXTURE_2D : static_cast<GLenum>(0x8515u + face);
        if (!compare_texture_level(call, o_header, g_header, target, level, width, height,
                                   "uploaded texture contents differ"))
            return false;
    }
    return true;
}

bool compare_buffer_contents(Call &call, GLenum target, const void *o_header,
                             const void *g_header, std::size_t name_offset,
                             bool contents_defined, std::size_t offset,
                             std::size_t length) {
    std::vector<uint8_t> o_bytes, g_bytes;
    const uint32_t o_name = load_u32(o_header, name_offset);
    const uint32_t g_name = load_u32(g_header, name_offset);
    if (!read_buffer_content(g_original_context, target, o_name, o_bytes) ||
        !read_buffer_content(g_shadow_context, target, g_name, g_bytes)) {
        if (!g_stopped)
            stop_shadow("unsupported_observation", call.site,
                        "buffer readback is unsupported for this observation");
        return false;
    }
    if (o_bytes.size() != g_bytes.size()) {
        char expected[96] = {}, actual[96] = {};
        std::snprintf(expected, sizeof expected, "buffer extent %zu bytes", o_bytes.size());
        std::snprintf(actual, sizeof actual, "candidate extent %zu bytes", g_bytes.size());
        record_issue_effect("buffer extent", expected, actual);
        stop_shadow("resource_divergence", call.site,
                    "buffer extent differs from the original");
        return false;
    }
    if (!contents_defined) return true;
    if (offset > o_bytes.size() || length > o_bytes.size() - offset ||
        std::memcmp(o_bytes.data() + offset, g_bytes.data() + offset, length) != 0) {
        if (offset <= o_bytes.size() && length <= o_bytes.size() - offset)
            record_first_difference("buffer contents", o_bytes.data() + offset,
                                    g_bytes.data() + offset, length);
        else
            record_issue_effect("buffer contents", "defined range unavailable",
                                "candidate range unavailable");
        stop_shadow("resource_divergence", call.site,
                    "uploaded buffer contents differ from the original");
        return false;
    }
    return true;
}

void shadow_finish_initialize_texture(Call &call, void *, void *header, const void *, const void *, std::uint32_t count) {
    void *shadow = call.shadow_objects[0];
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_initialize_texture(nullptr, shadow,
            call.snapshot[0].data(), call.snapshot[1].data(), count);
    });
    if (g_stopped) return;
    const auto *original_header = static_cast<const uint8_t *>(header);
    const auto *candidate_header = static_cast<const uint8_t *>(shadow);
    if (!compare_initialized_textures(call, original_header, candidate_header,
                                       call.snapshot[1].data(), count))
        return;
    MappedObject *old = find_mapping(header);
    if (old != nullptr && old->shadow == shadow) {
        old->last_o.assign(original_header, original_header + kTextureExtent);
        return;
    }
    MappedObject *mapping = add_mapping(header, ObjectKind::Texture, shadow);
    mapping->last_o.assign(original_header, original_header + kTextureExtent);
}

bool shadow_prepare_update_texture(Call &call, void *, const void *data, std::int32_t width, std::int32_t height, void *, void *header) {
    if (header == nullptr) return true;
    if (!eu4_live_range_readable(header, kTextureExtent)) {
        stop_shadow("missing_harness_input", call.site, "texture header is unreadable");
        return false;
    }
    MappedObject *mapping = prepare_mapped_object(
        call, header, ObjectKind::Texture, kTextureExtent, 1,
        "missing producer texture initialization (_GfxInitializeTexture)");
    if (mapping == nullptr) return false;
    sync_object_external(*mapping, header, kTextureExtent, 0x18, 0x44);
    auto *shadow = static_cast<uint8_t *>(mapping->shadow);
    const std::uint32_t bpp = load_u32(header, 0x34);
    if (width > 0 && height > 0) {
        const std::uint64_t bytes = static_cast<std::uint64_t>(width) *
            static_cast<std::uint64_t>(height) * bpp;
        if (bytes > SIZE_MAX || data == nullptr || !eu4_live_range_readable(
                data, static_cast<std::size_t>(bytes))) {
            stop_shadow("missing_harness_input", call.site, "texture update payload is unreadable");
            return false;
        }
        snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    }
    call.shadow_objects[0] = shadow;
    return true;
}

void shadow_finish_update_texture(Call &call, void *, const void *data, std::int32_t width, std::int32_t height, void *, void *header) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_update_texture(nullptr,
            call.snapshot[0].empty() ? data : call.snapshot[0].data(),
            width, height, nullptr, call.shadow_objects[0]);
    });
    if (g_stopped || header == nullptr) return;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr) return;
    if (width > 0 && height > 0 &&
        !compare_texture_level(call, static_cast<const uint8_t *>(header),
                               static_cast<const uint8_t *>(mapping->shadow),
                               GL_TEXTURE_2D, 0, static_cast<uint32_t>(width),
                               static_cast<uint32_t>(height),
                               "updated texture contents differ from the original"))
        return;
    commit_object_o(*mapping, header, kTextureExtent);
}

bool shadow_prepare_clear_texture(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, header, ObjectKind::Texture, kTextureExtent, 1,
        "missing producer texture initialization (_GfxInitializeTexture)");
    if (mapping == nullptr) return false;
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void shadow_finish_clear_texture(Call &call, void *header) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_clear_texture(call.shadow_objects[0]);
    });
    if (g_stopped || header == nullptr) return;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr) return;
    commit_object_o(*mapping, header, kTextureExtent);
    release_mapping(header, true);
}

bool shadow_prepare_create_render_target_texture(Call &call, void *handle, std::uint32_t width, std::uint32_t height, std::uint32_t format, std::uint32_t depth_flag, std::uint32_t samples) {
    call.contract = "create_render_target_texture";
    const std::uint32_t inputs[5] = {width, height, format, depth_flag, samples};
    snapshot_bytes(call, 0, inputs, sizeof inputs);
    if (samples >= 2) {
        void *o_master = nullptr;
        if (!prepare_master_handle(call, handle, false, 1,
                                   "render-target master is unreadable", o_master) ||
            !sync_master_checked(call, o_master, "cpu_divergence",
                                 "render-target master is unreadable"))
            return false;
    }
    return true;
}

void report_render_target_mismatch(Call &call, const char *field,
                                   const std::string &original,
                                   const std::string &candidate) {
    call.contract = "create_render_target_texture";
    record_issue_effect("render-target header",
                        std::string("field=") + field + " original=" + original,
                        "candidate=" + candidate);
    stop_shadow("cpu_divergence", call.site,
                "render-target header differs from the original");
}

void shadow_finish_create_render_target_texture(Call &call, void *result, void *handle, std::uint32_t width, std::uint32_t height, std::uint32_t format, std::uint32_t depth_flag, std::uint32_t samples) {
    void *g_result = produce_object(
        call, result, "render-target creation result differs",
        [&] {
            return eu4_gl_live_create_render_target_texture(
                samples >= 2 && !g_master.empty() ? g_master.data() : handle,
                width, height, format, depth_flag, samples);
        });
    if (g_stopped || result == nullptr) return;
    const auto *original = static_cast<const uint8_t *>(result);
    const auto *candidate = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(result, kTextureExtent)) {
        stop_shadow("unsupported_observation", call.site,
                    "render-target result is unreadable");
        return;
    }
    auto nonzero = [](const uint8_t *h, std::size_t offset) {
        return load_u32(h, offset) != 0 ? 1u : 0u;
    };
    auto compare_bool = [&](const char *field, bool o_value, bool g_value) {
        if (o_value == g_value) return true;
        report_render_target_mismatch(call, field, o_value ? "1" : "0",
                                      g_value ? "1" : "0");
        return false;
    };
    auto compare_u32 = [&](const char *field, uint32_t o_value, uint32_t g_value) {
        if (o_value == g_value) return true;
        report_render_target_mismatch(call, field, std::to_string(o_value),
                                      std::to_string(g_value));
        return false;
    };
    if (!compare_bool("texture_name_nonzero", nonzero(original, 0x04),
                      nonzero(candidate, 0x04)) ||
        !compare_bool("framebuffer_nonzero", nonzero(original, 0x08),
                      nonzero(candidate, 0x08)) ||
        !compare_bool("alias_framebuffer_nonzero", nonzero(original, 0x0c),
                      nonzero(candidate, 0x0c)) ||
        !compare_bool("depth_renderbuffer_present", nonzero(original, 0x10),
                      nonzero(candidate, 0x10)) ||
        !compare_bool("color_renderbuffer_present", nonzero(original, 0x14),
                      nonzero(candidate, 0x14)) ||
        !compare_u32("cube_flag", original[0x18], candidate[0x18]) ||
        !compare_u32("framebuffer_flag", original[0x19], candidate[0x19]) ||
        !compare_u32("depth_flag", original[0x1a], candidate[0x1a]) ||
        !compare_u32("multisample_flag", original[0x1b], candidate[0x1b]) ||
        !compare_u32("width", load_u32(original, 0x28), load_u32(candidate, 0x28)) ||
        !compare_u32("height", load_u32(original, 0x2c), load_u32(candidate, 0x2c)) ||
        !compare_u32("format", load_u32(original, 0x30), load_u32(candidate, 0x30)) ||
        !compare_u32("bytes_per_pixel", load_u32(original, 0x34),
                     load_u32(candidate, 0x34)) ||
        !compare_u32("mip_count", load_u32(original, 0x40), load_u32(candidate, 0x40)) ||
        !compare_bool("alias_matches_framebuffer",
                      load_u32(original, 0x0c) == load_u32(original, 0x08) &&
                          load_u32(original, 0x0c) != 0,
                      load_u32(candidate, 0x0c) == load_u32(candidate, 0x08) &&
                          load_u32(candidate, 0x0c) != 0))
        return;
    MappedObject *mapping = add_mapping(result, ObjectKind::Target, g_result);
    mapping->last_o.assign(original, original + kTextureExtent);
}

bool shadow_prepare_set_render_target(Call &call, void *handle, void *target) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 2,
                               "render-target handle or master is unreadable", o_master))
        return false;
    if (target != nullptr) {
        MappedObject *mapping = prepare_mapped_object(
            call, target, ObjectKind::Target, kTextureExtent, 1,
            "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
        if (mapping == nullptr) return false;
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "render-target master is unreadable"))
        return false;
    if (target == nullptr && !require_shadow_drawable(call)) return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_set_render_target(Call &call, void *, void *target) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_render_target(&g_shadow_master, call.shadow_objects[0]);
    });
}

bool shadow_prepare_clear(Call &call, void *handle, std::uint32_t flags, const float *color) {
    (void)flags;
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, -1,
                               "clear handle or master is unreadable", o_master))
        return false;
    if (color != nullptr) {
        if (!eu4_live_range_readable(color, 4u * sizeof(float))) {
            stop_shadow("missing_harness_input", call.site, "clear colour is unreadable");
            return false;
        }
        snapshot_bytes(call, 0, color, 4u * sizeof(float));
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence", "clear master is unreadable"))
        return false;
    if (load_pointer(g_master.data(), kGfxDrawTargetOffset) == nullptr &&
        !require_shadow_drawable(call))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_clear(Call &call, void *, std::uint32_t flags, const float *) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_clear(&g_shadow_master, flags,
            call.snapshot[0].empty() ? nullptr
                : reinterpret_cast<const float *>(call.snapshot[0].data()));
    });
}

// ---- textures binding ----------------------------------------------------
bool shadow_prepare_set_textures(Call &call, void **handle, std::uint32_t count, void *const *textures, std::uint32_t flags, std::uint32_t base_unit, void *const *samplers) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 3,
                               "texture handle or master is unreadable", o_master))
        return false;
    void *fallback = load_pointer(o_master, kGfxMasterFallbackTextureOffset);
    const bool has_bindings = (flags & 3u) != 0 && count != 0;
    if (has_bindings) {
        if (textures == nullptr ||
            !eu4_live_range_readable(textures, static_cast<std::size_t>(count) * sizeof(void *))) {
            stop_shadow("missing_harness_input", call.site, "texture array is unreadable");
            return false;
        }
        if (samplers != nullptr &&
            !eu4_live_range_readable(samplers, static_cast<std::size_t>(count) * sizeof(void *))) {
            stop_shadow("missing_harness_input", call.site, "sampler array is unreadable");
            return false;
        }
        call.object_array[0].resize(count);
        for (uint32_t i = 0; i < count; ++i) {
            void *texture = textures[i] != nullptr ? textures[i] : fallback;
            if (texture == nullptr) {
                stop_shadow("missing_producer", call.site,
                            "missing producer fallback texture initialization");
                return false;
            }
            MappedObject *mapping = find_mapping(texture);
            if (mapping == nullptr || !texture_kind(mapping->kind)) {
                snapshot_bytes(call, 1, texture, kTextureExtent);
                stop_shadow("missing_producer", call.site,
                            "missing producer texture initialization (_GfxInitializeTexture)");
                return false;
            }
            call.object_array[0][i] = mapping->shadow;
        }
        if (samplers != nullptr) {
            call.object_array[1].resize(count);
            for (uint32_t i = 0; i < count; ++i) {
                if (samplers[i] == nullptr) {
                    call.object_array[1][i] = nullptr;
                    continue;
                }
                MappedObject *mapping = find_mapping(samplers[i]);
                if (mapping == nullptr || mapping->kind != ObjectKind::Sampler) {
                    if (eu4_live_range_readable(samplers[i], kGfxSamplerHeaderSize))
                        snapshot_bytes(call, 2, samplers[i], kGfxSamplerHeaderSize);
                    stop_shadow("missing_producer", call.site,
                                "missing producer sampler creation (_GfxCreateSampler)");
                    return false;
                }
                call.object_array[1][i] = mapping->shadow;
            }
        }
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "texture master is unreadable"))
        return false;
    if (stop_missing_fields(call, 1u << 5,
                            "missing producer fallback texture initialization"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_set_textures(Call &call, void **, std::uint32_t count, void *const *textures, std::uint32_t flags, std::uint32_t base_unit, void *const *samplers) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_textures(&g_shadow_master, count,
            call.object_array[0].empty() ? nullptr
                : const_cast<void *const *>(call.object_array[0].data()),
            flags, base_unit,
            call.object_array[1].empty() ? nullptr
                : const_cast<void *const *>(call.object_array[1].data()));
    });
}

}  // namespace eu4::gl_shadow

namespace eu4::gl_shadow {

bool backend_begin_scope(Call &, void **saved) {
    CGLContextObj context = nullptr;
    if (!begin_shadow_scope(&context)) return false;
    *saved = context;
    return true;
}

bool backend_end_scope(Call &, void *saved) {
    return end_shadow_scope(static_cast<CGLContextObj>(saved));
}

void backend_arm_reconstruction(Call &) {
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    g_shadow_phase = 2;
}

void backend_disarm_reconstruction(Call &) {
    eu4_gl_live_shadow_trap = false;
    g_shadow_phase = 0;
}

const char *backend_reconstruction_reason(Call &) {
    return eu4_gl_live_shadow_reason;
}

bool backend_build_initial_master(Call &call, const uint8_t *original,
                                  uint32_t *missing, uint8_t *&master) {
    return build_initial_master(call, original, missing, master);
}

}  // namespace eu4::gl_shadow

namespace eu4::gl_shadow {

void install_backend_ops() {
    g_backend = {};
    g_backend.begin_scope = backend_begin_scope;
    g_backend.end_scope = backend_end_scope;
    g_backend.arm_reconstruction = backend_arm_reconstruction;
    g_backend.disarm_reconstruction = backend_disarm_reconstruction;
    g_backend.reconstruction_reason = backend_reconstruction_reason;
    g_backend.build_initial_master = backend_build_initial_master;
    g_backend.owns_object = [](uint32_t kind) {
        return kind != ObjectKind::ConstantBuffer;
    };
    g_backend.on_release = remember_stale_master_binding;
    g_backend.master_extent = kMasterExtent;
}

}  // namespace eu4::gl_shadow

extern "C" void eu4_gl_shadow_install_complete(const Eu4PatchTx *tx,
                                               const Eu4LiveSite *sites,
                                               int count, uint8_t *image_base) {
    if (count != SITE_COUNT) {
        std::fprintf(stderr, "eu4_gl_shadow: unexpected site count %d\n", count);
        std::_Exit(3);
    }
    g_image_base = reinterpret_cast<uint64_t>(image_base);
    g_sites.clear();
    g_sites.resize(static_cast<std::size_t>(count));
    g_index_state = {&g_index_count, &g_index_top, g_index_cache,
                     sizeof g_index_cache / sizeof g_index_cache[0]};
    for (int i = 0; i < count; ++i) {
        Site &entry = g_sites[i];
        entry.selector = sites[i].selector;
        entry.symbol = sites[i].symbol;
        if (entry.selector == nullptr) {
            std::fprintf(stderr, "eu4_gl_shadow: site %d has no selector\n", i);
            std::_Exit(3);
        }
        entry.entry_rva = sites[i].entry_rva;
        entry.hook_rva = sites[i].rva;
        entry.original = eu4_patch_original(tx, reinterpret_cast<uintptr_t>(
            image_base + sites[i].rva));
        if (entry.original == nullptr) {
            std::fprintf(stderr, "eu4_gl_shadow: missing original trampoline for %s\n",
                         entry.selector);
            std::_Exit(3);
        }
    }
    install_backend_ops();
    auto resolve = [](const char *name) { return dlsym(RTLD_DEFAULT, name); };
    g_observer.started = reinterpret_cast<decltype(g_observer.started)>(
        resolve("eu4_gl_capture_shadow_start"));
    g_observer.entered = reinterpret_cast<decltype(g_observer.entered)>(
        resolve("eu4_gl_capture_shadow_entered"));
    g_observer.left = reinterpret_cast<decltype(g_observer.left)>(
        resolve("eu4_gl_capture_shadow_left"));
    g_observer.outcome = reinterpret_cast<decltype(g_observer.outcome)>(
        resolve("eu4_gl_capture_shadow_outcome"));
    g_observer.issue = reinterpret_cast<decltype(g_observer.issue)>(
        resolve("eu4_gl_capture_shadow_issue"));
    g_observer.presented = reinterpret_cast<decltype(g_observer.presented)>(
        resolve("eu4_gl_capture_shadow_presented"));
    g_observer.context = reinterpret_cast<decltype(g_observer.context)>(
        resolve("eu4_gl_capture_shadow_context"));
    g_shadow_drawable_observer = reinterpret_cast<decltype(g_shadow_drawable_observer)>(
        resolve("eu4_gl_capture_shadow_drawable"));
    g_observer.incomplete = reinterpret_cast<decltype(g_observer.incomplete)>(
        resolve("eu4_gl_capture_shadow_incomplete"));
    if (!g_observer.started || !g_observer.entered || !g_observer.left ||
        !g_observer.outcome || !g_observer.issue || !g_observer.presented ||
        !g_observer.context || !g_shadow_drawable_observer || !g_observer.incomplete) {
        std::fprintf(stderr, "eu4_gl_shadow: observer shadow contract is unavailable\n");
        std::_Exit(3);
    }
    if (g_observer.started(eu4_gl_live_installed, eu4_gl_live_shadow_installed) != 0) {
        std::fprintf(stderr, "eu4_gl_shadow: observer refused shadow start\n");
        std::_Exit(3);
    }
}

namespace eu4::gl_shadow {

// ---- begin scene ---------------------------------------------------------
bool shadow_prepare_begin_scene(Call &call, void *o_master) {
    if (!prepare_master_handle(call, o_master, false, 1,
                               "begin-scene master is unreadable", o_master) ||
        !sync_master_checked(call, o_master, "cpu_divergence",
                             "begin-scene master is unreadable"))
        return false;
    if (stop_missing_fields(call, 1u << 2, "missing producer blend-state creation"))
        return false;
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader != nullptr && stop_missing_fields(call, 1u,
            "missing producer current shader creation"))
        return false;
    if (shader != nullptr) {
        MappedObject *mapping = find_mapping(const_cast<void *>(shader));
        if (mapping == nullptr || !sync_shader_inputs(*mapping, shader)) {
            stop_shadow("unsupported_observation", call.site,
                        "current shader inputs are unreadable");
            return false;
        }
    }
    reset_master_ptr();
    return true;
}

void shadow_finish_begin_scene(Call &call, int result, void *) {
    int g_result = 0;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_begin_scene(g_master.data());
    });
    if (g_stopped) return;
    if ((result != 0) != (g_result != 0)) {
        stop_shadow("cpu_divergence", call.site, "begin-scene result differs");
        return;
    }
    finish_master(call);
}

// ---- draw ----------------------------------------------------------------
bool shadow_prepare_draw(Call &call, void **handle, std::int32_t, std::int32_t) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 3,
                               "draw handle or master is unreadable", o_master) ||
        !sync_master_checked(call, o_master, "cpu_divergence", "draw master is unreadable"))
        return false;
    const void *target = load_pointer(o_master, kGfxDrawTargetOffset);
    if (target != nullptr && stop_missing_fields(call, 2u,
            "missing producer render-target creation (_GfxCreateRenderTargetTexture)"))
        return false;
    if (target == nullptr && !require_shadow_drawable(call)) return false;
    if (stop_missing_fields(call, (1u << 2) | (1u << 3) | (1u << 4),
                            "missing producer state-object creation"))
        return false;
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader == nullptr) {
        reset_master_ptr();
        return true;
    }
    if (stop_missing_fields(call, 1u, "missing producer current shader creation"))
        return false;
    MappedObject *shader_mapping = find_mapping(const_cast<void *>(shader));
    if (shader_mapping == nullptr || !sync_shader_inputs(*shader_mapping, shader)) {
        stop_shadow("unsupported_observation", call.site,
                    "current shader inputs are unreadable");
        return false;
    }
    for (int slot = 0; slot < static_cast<int>(kGfxVertexSlotCount); ++slot) {
        const void *buffer = load_pointer(o_master, kGfxDrawVertexBuffer0Offset + slot * 8u);
        if (buffer != nullptr && (call.missing_fields & (1u << (12u + slot))) != 0) {
            stop_shadow("missing_producer", call.site,
                        "missing producer vertex-buffer creation (_GfxCreateVertexBuffer)");
            return false;
        }
    }
    for (int slot = 0; slot < static_cast<int>(kSlotCount); ++slot) {
        const void *buffer = load_pointer(o_master, kBufferBase + slot * kSlotStride);
        if (buffer != nullptr && (call.missing_fields & (1u << (6u + slot))) != 0) {
            stop_shadow("missing_harness_input", call.site,
                        "constant-buffer input is unreadable");
            return false;
        }
    }
    reset_master_ptr();
    return true;
}

void shadow_finish_draw(Call &call, void **, std::int32_t count_arg, std::int32_t first_arg) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_draw(&g_shadow_master, count_arg, first_arg);
    });
}

void shadow_finish_draw_indexed(Call &call, void **, std::int32_t count_arg, std::uint64_t, std::int32_t base_vertex) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_draw_indexed(&g_shadow_master, count_arg, 0, base_vertex);
    });
}

// ---- vertex buffer binding and upload ------------------------------------
bool shadow_prepare_vertex_buffers(Call &call, void **handle, std::int32_t count, void *const *buffers, std::uint32_t first_slot, const std::uint32_t *offsets, const std::uint32_t *strides) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 3,
                               "vertex-binding handle or master is unreadable", o_master))
        return false;
    if (count < 0 || !gfx_vertex_binding_admitted(static_cast<std::uint32_t>(count), first_slot)) {
        stop_shadow("candidate_refusal", call.site, "vertex binding outside supported domain");
        return false;
    }
    const auto n = static_cast<std::uint32_t>(count);
    if (!eu4_live_binding_inputs_readable(n, buffers, offsets, strides,
                                          kGfxVertexBufferHeaderSize)) {
        stop_shadow("missing_harness_input", call.site, "vertex binding inputs are unreadable");
        return false;
    }
    call.object_array[0].assign(n, nullptr);
    if (n != 0 && offsets != nullptr)
        snapshot_bytes(call, 0, offsets, n * sizeof(uint32_t));
    if (n != 0 && strides != nullptr)
        snapshot_bytes(call, 1, strides, n * sizeof(uint32_t));
    for (std::uint32_t i = 0; i < n; ++i) {
        void *buffer = buffers != nullptr ? buffers[i] : nullptr;
        if (buffer == nullptr || load_u32(buffer, kGfxVertexBufferIdentityOffset) == 0) continue;
        MappedObject *mapping = find_mapping(const_cast<void *>(buffer));
        if (mapping == nullptr || mapping->kind != ObjectKind::VertexBuffer) {
            snapshot_bytes(call, 2, buffer, kVertexExtent);
            stop_shadow("missing_producer", call.site,
                        "missing producer vertex-buffer creation (_GfxCreateVertexBuffer)");
            return false;
        }
        call.object_array[0][i] = mapping->shadow;
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "vertex-binding master is unreadable"))
        return false;
    if (stop_missing_fields(call, 1u, "missing producer current shader creation"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_vertex_buffers(Call &call, void **, std::int32_t count, void *const *, std::uint32_t first_slot, const std::uint32_t *, const std::uint32_t *) {
    const auto n = static_cast<std::uint32_t>(count);
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_vertex_buffers(&g_shadow_master, count,
            n == 0 ? nullptr : call.object_array[0].data(), first_slot,
            call.snapshot[0].empty() ? nullptr
                : reinterpret_cast<const std::uint32_t *>(call.snapshot[0].data()),
            call.snapshot[1].empty() ? nullptr
                : reinterpret_cast<const std::uint32_t *>(call.snapshot[1].data()));
    });
}

bool seed_buffer_header(Call &call, void *o_buffer, ObjectKind kind, const char *producer,
                        std::size_t size) {
    if (o_buffer == nullptr) return true;
    if (!eu4_live_range_readable(o_buffer, size)) {
        stop_shadow("missing_harness_input", call.site, "buffer header is unreadable");
        return false;
    }
    snapshot_bytes(call, 2, o_buffer, size);
    MappedObject *mapping = find_mapping(o_buffer);
    if (mapping == nullptr || mapping->kind != kind) {
        stop_shadow("missing_producer", call.site, producer);
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    // Engine header fields are inputs; the GL name at the trailing word is
    // G-owned and never copied from O.
    sync_object_external(*mapping, o_buffer, size, 0,
                         kind == ObjectKind::VertexBuffer ? 8 : 4);
    return true;
}

struct VertexUpload {
    std::int32_t stride;
    std::int32_t elements;
    std::uint64_t bytes;
};

VertexUpload vertex_upload(const void *buffer, std::int32_t count_arg) {
    const auto *header = static_cast<const std::uint8_t *>(buffer);
    std::int32_t stride = 0, fallback = 0;
    std::memcpy(&stride, header, sizeof stride);
    std::memcpy(&fallback, header + 4, sizeof fallback);
    const std::int32_t elements = gfx_effective_upload_count(fallback, count_arg);
    const std::uint64_t bytes = stride > 0 && elements > 0
        ? static_cast<std::uint64_t>(stride) * static_cast<std::uint64_t>(elements) : 0;
    return {stride, elements, bytes};
}

bool snapshot_upload(Call &call, const void *data, std::uint64_t bytes, bool allow_null,
                     const char *what) {
    if (bytes > SIZE_MAX || (bytes != 0 && (data == nullptr ? !allow_null :
            !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))))) {
        stop_shadow("missing_harness_input", call.site, what);
        return false;
    }
    if (bytes != 0 && data != nullptr)
        snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    return true;
}

bool shadow_prepare_update_vertex_buffer(Call &call, void **handle, const void *buffer, const void *data, std::int32_t count_arg, std::uint32_t offset, std::int32_t mode) {
    call.contract = "update_vertex_buffer";
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 3,
                               "vertex-upload handle or master is unreadable", o_master))
        return false;
    if (buffer == nullptr || !eu4_live_range_readable(buffer, kGfxVertexBufferHeaderSize)) {
        stop_shadow("missing_harness_input", call.site, "vertex buffer header is unreadable");
        return false;
    }
    if (load_u32(buffer, kGfxVertexBufferIdentityOffset) == 0) {
        if (!sync_master(call, o_master)) return false;
        reset_master_ptr();
        return true;
    }
    if (!seed_buffer_header(call, const_cast<void *>(buffer), ObjectKind::VertexBuffer,
                            "missing producer vertex-buffer creation (_GfxCreateVertexBuffer)",
                            kGfxVertexBufferHeaderSize))
        return false;
    const VertexUpload upload = vertex_upload(buffer, count_arg);
    call.contract_evidence =
        "byte_count=" + std::to_string(upload.bytes) +
        ";effective_count=" + std::to_string(upload.elements) +
        ";stride=" + std::to_string(upload.stride);
    if (!snapshot_upload(call, data, upload.bytes, false, "vertex payload is unreadable"))
        return false;
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "vertex-upload master is unreadable"))
        return false;
    if (stop_missing_fields(call, 1u, "missing producer current shader creation"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_update_vertex_buffer(Call &call, void **, const void *buffer, const void *data, std::int32_t count_arg, std::uint32_t offset, std::int32_t mode) {
    if (buffer == nullptr || load_u32(buffer, kGfxVertexBufferIdentityOffset) == 0) return;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_update_vertex_buffer(&g_shadow_master,
            call.shadow_objects[0],
            call.snapshot[0].empty() ? data : call.snapshot[0].data(),
            count_arg, offset, mode);
    });
    if (!g_stopped) {
        MappedObject *mapping = find_mapping(const_cast<void *>(buffer));
        const std::size_t bytes = static_cast<std::size_t>(vertex_upload(buffer, count_arg).bytes);
        if (mapping != nullptr)
            compare_buffer_contents(call, GL_ARRAY_BUFFER, buffer, mapping->shadow,
                                    kGfxVertexBufferIdentityOffset, bytes != 0,
                                    mode == 0 ? 0u : offset, bytes);
        if (!g_stopped && mapping != nullptr)
            commit_object_o(*mapping, buffer, kGfxVertexBufferHeaderSize);
        if (!g_stopped) finish_master(call);
    }
}

// ---- index buffers -------------------------------------------------------
bool shadow_prepare_create_index_buffer(Call &call, void *, const void *data, std::uint32_t count) {
    const std::uint64_t bytes = static_cast<std::uint64_t>(count) * 2u;
    if (!snapshot_upload(call, data, bytes, true, "index payload is unreadable"))
        return false;
    return true;
}

void shadow_finish_create_index_buffer(Call &call, void *result, void *, const void *data, std::uint32_t count) {
    eu4_gl_live_index_state = &g_index_state;
    void *g_result = produce_object(
        call, result, "index-buffer creation returned a different identity",
        [&] {
            MappedObject *previous = find_mapping(result);
            if (previous != nullptr && previous->kind == ObjectKind::IndexBuffer) {
                const uint32_t old_name = load_u32(previous->shadow, 4);
                if (old_name != 0) glDeleteBuffers(1, &old_name);
                if (g_index_state.top != nullptr && g_index_state.cache != nullptr &&
                    *g_index_state.top < g_index_state.capacity)
                    g_index_state.cache[(*g_index_state.top)++] = previous->shadow;
                remove_mapping(result);
            }
            return eu4_gl_live_create_index_buffer(nullptr,
                call.snapshot[0].empty() ? nullptr : call.snapshot[0].data(), count);
        });
    eu4_gl_live_index_state = nullptr;
    if (g_stopped || result == nullptr) return;
    if (!compare_buffer_contents(call, GL_ELEMENT_ARRAY_BUFFER, result, g_result, 4,
                                 data != nullptr && count != 0, 0,
                                 static_cast<std::size_t>(count) * 2u))
        return;
    MappedObject *mapping = add_mapping(result, ObjectKind::IndexBuffer, g_result);
    mapping->last_o.assign(static_cast<const uint8_t *>(result),
                           static_cast<const uint8_t *>(result) + kIndexExtent);
}

bool shadow_prepare_update_index_buffer(Call &call, void *, const void *buffer, const void *data, std::int32_t count_arg) {
    if (buffer == nullptr) return true;
    if (!seed_buffer_header(call, const_cast<void *>(buffer), ObjectKind::IndexBuffer,
                            "missing producer index-buffer creation (_GfxCreateIndexBuffer)",
                            kIndexExtent))
        return false;
    const std::int32_t elements = count_arg < 1
        ? *reinterpret_cast<const std::int32_t *>(buffer) : count_arg;
    if (elements <= 0) {
        stop_shadow("candidate_refusal", call.site, "index upload extent is unsupported");
        return false;
    }
    const std::uint64_t bytes = static_cast<std::uint64_t>(elements) * 2u;
    if (!snapshot_upload(call, data, bytes, false, "index payload is unreadable"))
        return false;
    return true;
}

void shadow_finish_update_index_buffer(Call &call, void *, const void *buffer, const void *data, std::int32_t count_arg) {
    if (buffer == nullptr) return;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_update_index_buffer(nullptr, call.shadow_objects[0],
            call.snapshot[0].data(), count_arg);
    });
    if (g_stopped) return;
    MappedObject *mapping = find_mapping(const_cast<void *>(buffer));
    if (mapping == nullptr) return;
    const std::int32_t fallback = *reinterpret_cast<const std::int32_t *>(buffer);
    const std::int32_t elements = gfx_effective_upload_count(fallback, count_arg);
    if (elements <= 0 ||
        !compare_buffer_contents(call, GL_ELEMENT_ARRAY_BUFFER, buffer,
                                 mapping->shadow, 4, true, 0,
                                 static_cast<std::size_t>(elements) * 2u))
        return;
    commit_object_o(*mapping, buffer, kIndexExtent);
}

bool shadow_prepare_set_index_buffer(Call &call, void *handle, void *buffer) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 2,
                               "index-binding handle or master is unreadable", o_master))
        return false;
    if (buffer != nullptr) {
        MappedObject *mapping = prepare_mapped_object(
            call, buffer, ObjectKind::IndexBuffer, kIndexExtent, 1,
            "missing producer index-buffer creation (_GfxCreateIndexBuffer)");
        if (mapping == nullptr) return false;
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "index-binding master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_set_index_buffer(Call &call, void *, void *) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_index_buffer(&g_shadow_master, call.shadow_objects[0]);
    });
}

// ---- resolve -------------------------------------------------------------
bool shadow_prepare_resolve(Call &call, void *, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, header, ObjectKind::Target, kTextureExtent, 0,
        "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
    if (mapping == nullptr) return false;
    call.shadow_objects[0] = mapping->shadow;
    if (!require_shadow_drawable(call)) return false;
    return true;
}

void shadow_finish_resolve(Call &call, void *, void *) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_resolve(nullptr, call.shadow_objects[0]);
    });
    if (g_stopped) return;
    // The O header pointer was retained in the caller's original argument;
    // compare the destination content using the mapped shadow header.
    MappedObject *mapping = nullptr;
    for (auto &entry : g_objects)
        if (entry.shadow == call.shadow_objects[0]) { mapping = &entry; break; }
    if (mapping == nullptr) return;
    const auto *g = static_cast<const uint8_t *>(mapping->shadow);
    const auto *o = static_cast<const uint8_t *>(mapping->object);
    const uint32_t width = load_u32(o, 0x28);
    const uint32_t height = load_u32(o, 0x2c);
    if (width > 0 && height > 0)
        compare_texture_level(call, o, g, GL_TEXTURE_2D, 0, width, height,
                              "resolve destination contents differ from the original");
}

// ---- present -------------------------------------------------------------
bool shadow_prepare_present(Call &call, void *o_master) {
    if (!prepare_master_handle(call, o_master, false, 0,
                               "present master is unreadable", o_master) ||
        !sync_master_checked(call, o_master, "cpu_divergence",
                             "present master is unreadable"))
        return false;
    if (!require_shadow_drawable(call, true)) return false;
    reset_master_ptr();
    return true;
}

bool read_shadow_frame(std::vector<uint8_t> &pixels, uint32_t &width, uint32_t &height) {
    if (g_shadow_drawable == nullptr) return false;
    width = g_shadow_width;
    height = g_shadow_height;
    const std::uint64_t bytes64 = static_cast<std::uint64_t>(width) * height * 4u;
    if (bytes64 > SIZE_MAX || bytes64 == 0) return false;
    pixels.resize(static_cast<std::size_t>(bytes64));
    return eu4_gl_read_framebuffer_color(
               0, GL_BACK, static_cast<GLint>(width), static_cast<GLint>(height),
               1, GL_RGBA8, pixels.data()) == GL_NO_ERROR;
}

void shadow_finish_present(Call &call, int, void *) {
    std::vector<uint8_t> pixels;
    uint32_t width = 0, height = 0;
    bool frame_ok = false;
    char digest[65] = {};
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        frame_ok = read_shadow_frame(pixels, width, height);
        if (g_shadow_drawable != nullptr)
            eu4_gl_native_drawable_flush(g_shadow_drawable);
        frame_ok = frame_ok && eu4_sha256_bytes(pixels.data(), pixels.size(), digest);
    });
    if (g_stopped) return;
    if (!frame_ok) {
        stop_shadow("missing_harness_input", call.site, "shadow presentation readback failed");
        return;
    }
    if (g_observer.presented == nullptr) return;
    char original_digest[65] = {};
    uint32_t original_width = 0, original_height = 0;
    const int comparison = g_observer.presented(
        pixels.data(), pixels.size(), width, height, digest, call.invocation,
        original_digest, sizeof original_digest, &original_width, &original_height);
    if (comparison == 1) {
        char expected[160] = {}, actual[160] = {};
        std::snprintf(expected, sizeof expected, "frame %ux%u sha256 %s",
                      original_width, original_height,
                      original_digest[0] ? original_digest : "unavailable");
        std::snprintf(actual, sizeof actual, "frame %ux%u sha256 %s", width, height,
                      digest);
        record_issue_effect("completed frame", expected, actual);
        stop_shadow("frame_divergence", call.site, "completed G frame differs from O");
    } else if (comparison < 0) {
        record_issue_effect("completed frame", "corresponding O presentation available",
                            "no corresponding O presentation");
        stop_shadow("missing_harness_input", call.site,
                    "corresponding O presentation is missing");
    }
}

}  // namespace eu4::gl_shadow

using namespace eu4::re::gfx;

namespace eu4::gl_shadow {

bool shadow_prepare_raster_state(Call &call, void *, const void *description) {
    return prepare_descriptor(call, description, kGfxRasterDescriptorSize,
                              "rasterizer descriptor is unreadable");
}

void shadow_finish_raster_state(Call &call, void *result, void *, const void *description) {
    finish_state_object(call, result, description, kGfxRasterDescriptorSize,
                        kRasterExtent, gfx_create_rasterizer_state);
}

bool snapshot_source(Call &call, const char *source) {
    if (source == nullptr) return false;
    constexpr std::size_t kLimit = 1u << 20;
    std::size_t total = 0;
    while (total < kLimit) {
        const auto address = reinterpret_cast<std::uintptr_t>(source + total);
        const std::size_t page = 4096u - (address & 0xfffu);
        const std::size_t chunk = page < kLimit - total ? page : kLimit - total;
        if (!eu4_live_range_readable(source + total, chunk)) return false;
        const void *nul = std::memchr(source + total, '\0', chunk);
        if (nul != nullptr) {
            total += static_cast<std::size_t>(static_cast<const char *>(nul) - (source + total));
            snapshot_bytes(call, 0, source, total + 1);
            return true;
        }
        total += chunk;
    }
    return false;
}

bool shadow_prepare_create_shader(Call &call, void *) {
    (void)call;
    return true;
}

void shadow_finish_create_shader(Call &call, void *result, void *) {
    void *g_result = produce_object(call, result, "shader creation result differs",
                                    [] { return eu4_gl_live_create_shader(nullptr); });
    if (g_stopped || result == nullptr) return;
    const auto *original = static_cast<const uint8_t *>(result);
    std::memset(static_cast<uint8_t *>(g_result) + 0x0c, 0, kShaderExtent - 0x0c);
    MappedObject *mapping = add_mapping(result, ObjectKind::Shader, g_result);
    mapping->last_o.assign(original, original + kShaderExtent);
}

bool prepare_add_shader(Call &call, void *shader, const char *source, bool vertex) {
    if (shader == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, shader, ObjectKind::Shader, kShaderExtent, -1,
        "missing producer shader creation (_GfxCreateShader)");
    if (mapping == nullptr) return false;
    if (!snapshot_source(call, source)) {
        stop_shadow("unsupported_observation", call.site,
                    "shader source is null or unreadable");
        return false;
    }
    if (eu4_live_range_readable(shader, kShaderExtent))
        snapshot_bytes(call, 1, shader, kShaderExtent);
    if (!sync_shader_inputs(*mapping, shader)) {
        stop_shadow("unsupported_observation", call.site,
                    "shader inputs are unreadable");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    call.shadow_objects[1] = vertex ? reinterpret_cast<void *>(1) : nullptr;
    return true;
}

void finish_add_shader(Call &call, int result, void *shader, bool vertex) {
    auto *shadow_shader = static_cast<uint8_t *>(call.shadow_objects[0]);
    int g_result = 0;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        if (vertex)
            g_result = eu4_gl_live_add_vertex_shader(nullptr, shadow_shader,
                                                     reinterpret_cast<const char *>(call.snapshot[0].data()));
        else
            g_result = eu4_gl_live_add_pixel_shader(nullptr, shadow_shader,
                                                    reinterpret_cast<const char *>(call.snapshot[0].data()));
    });
    if (g_stopped) return;
    if ((result != 0) != (g_result != 0)) {
        record_issue_effect("return", result != 0 ? "1" : "0", g_result != 0 ? "1" : "0");
        stop_shadow("cpu_divergence", call.site, "shader stage addition result differs");
        return;
    }
    if (shader == nullptr) return;
    MappedObject *mapping = find_mapping(shader);
    if (mapping != nullptr) commit_object_o(*mapping, shader, kShaderExtent);
}

bool shadow_prepare_sampler(Call &call, void *master, const void *description) {
    if (!prepare_master_handle(call, master, false, -1,
                               "sampler master is unreadable", master) ||
        !sync_master_checked(call, master, "cpu_divergence",
                             "sampler master is unreadable"))
        return false;
    if (description == nullptr ||
        !eu4_live_range_readable(description, kGfxSamplerDescriptorSize)) {
        stop_shadow("missing_harness_input", call.site, "sampler descriptor is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, description, kGfxSamplerDescriptorSize);
    reset_master_ptr();
    return true;
}

void shadow_finish_sampler(Call &call, void *result, void *, const void *) {
    void *g_result = produce_object(
        call, result, "sampler creation result differs",
        [&] { return eu4_gl_live_create_sampler(g_master.data(), call.snapshot[0].data()); },
        false);
    if (g_stopped || result == nullptr) return;
    if (!eu4_live_range_readable(result, kGfxSamplerHeaderSize)) {
        stop_shadow("unsupported_observation", call.site, "sampler result is unreadable");
        return;
    }
    const auto *original = static_cast<const uint8_t *>(result);
    MappedObject *mapping = add_mapping(result, ObjectKind::Sampler, g_result);
    mapping->last_o.assign(original, original + kGfxSamplerHeaderSize);
}

bool shadow_prepare_create_vertex_buffer(Call &call, void *, const void *data, std::uint32_t size, std::uint32_t stride, std::uint32_t, const char *) {
    const std::uint64_t bytes = static_cast<std::uint64_t>(size) * stride;
    if (!snapshot_upload(call, data, bytes, true, "vertex buffer payload is unreadable"))
        return false;
    call.object_array[0].assign(1, nullptr);
    return true;
}

void shadow_finish_create_vertex_buffer(Call &call, void *result, void *, const void *data, std::uint32_t size, std::uint32_t stride, std::uint32_t usage, const char *) {
    eu4_gl_live_vertex_count = &g_vertex_count;
    void *g_result = produce_object(
        call, result, "vertex-buffer creation result differs",
        [&] {
            return eu4_gl_live_create_vertex_buffer(nullptr,
                call.snapshot[0].empty() ? data : call.snapshot[0].data(),
                size, stride, usage, nullptr);
        });
    eu4_gl_live_vertex_count = nullptr;
    if (g_stopped || result == nullptr) return;
    const std::uint64_t bytes = static_cast<std::uint64_t>(size) * stride;
    if (!compare_buffer_contents(call, GL_ARRAY_BUFFER, result, g_result,
                                 kGfxVertexBufferIdentityOffset,
                                 data != nullptr && bytes != 0, 0,
                                 static_cast<std::size_t>(bytes)))
        return;
    MappedObject *mapping = add_mapping(result, ObjectKind::VertexBuffer, g_result);
    mapping->last_o.assign(static_cast<const uint8_t *>(result),
                           static_cast<const uint8_t *>(result) + kVertexExtent);
}

bool shadow_prepare_destroy_vertex_buffer(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, header, ObjectKind::VertexBuffer, kVertexExtent, -1,
        "vertex-buffer destruction has no mapped shadow object",
        "unsupported_observation");
    if (mapping == nullptr) return false;
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void shadow_finish_destroy_vertex_buffer(Call &call, void *header) {
    eu4_gl_live_vertex_count = &g_vertex_count;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_destroy_vertex_buffer(call.shadow_objects[0]);
    });
    eu4_gl_live_vertex_count = nullptr;
    if (!g_stopped && header != nullptr) release_mapping(header, false);
}

bool shadow_prepare_set_viewport(Call &call, void *master, const void *viewport) {
    if (!prepare_master_handle(call, master, false, -1,
                               "viewport master is unreadable", master))
        return false;
    if (viewport == nullptr || !eu4_live_range_readable(viewport, 0x18)) {
        stop_shadow("missing_harness_input", call.site, "viewport rectangle is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, viewport, 0x18);
    if (!sync_master_checked(call, master, "cpu_divergence",
                             "viewport master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_set_viewport(Call &call, void *, const void *) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_set_viewport(g_master.data(), call.snapshot[0].data());
    });
}

bool prepare_reset_context(Call &call, void *master, bool reset) {
    if (!prepare_master_handle(call, master, false, 1,
                               "reset master is unreadable", master) ||
        !sync_master_checked(call, master, "cpu_divergence",
                             "reset master is unreadable"))
        return false;
    if (!reset && stop_missing_fields(call, (1u << 2) | (1u << 3) | (1u << 4),
                                      "missing producer state-object creation"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_on_reset_master_context(Call &call, void *) {
    finish_master_call(call, [&](Call &) {
        eu4_gl_live_on_reset_master_context(g_master.data());
    });
}

void shadow_finish_reset(Call &call, int result, void *) {
    int g_result = 0;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_reset(g_master.data());
    });
    if (g_stopped) return;
    if ((result != 0) != (g_result != 0)) {
        record_issue_effect("return", result != 0 ? "1" : "0", g_result != 0 ? "1" : "0");
        stop_shadow("cpu_divergence", call.site, "reset result differs");
        return;
    }
    finish_master(call);
}

bool g_shadow_context_restore_failed = false;

void shadow_delete_context(void *) {
    if (g_shadow_drawable != nullptr) {
        eu4_gl_native_drawable_close(&g_shadow_drawable);
        g_shadow_context = nullptr;
        g_shadow_drawable_spec = {};
        g_shadow_width = 0;
        g_shadow_height = 0;
    }
}

void shadow_free_master(void *) {
    g_master.clear();
    g_shadow_master = nullptr;
}

bool shadow_prepare_shutdown(Call &call, void *master) {
    if (!prepare_master_handle(call, master, false, -1,
                               "shutdown master is unreadable", master) ||
        !sync_master_checked(call, master, "cpu_divergence",
                             "shutdown master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}

void shadow_finish_shutdown(Call &call, void *) {
    if (g_stopped) return;
    // O's shutdown destroys the original context; G still owns its independent
    // context until the reconstructed shutdown disposes it.
    bool ok = false;
    g_shadow_context_restore_failed = false;
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    bool activated = false;
    if (g_shadow_drawable != nullptr && g_shadow_context != nullptr) {
        if (eu4_gl_native_drawable_make_current(g_shadow_drawable)) activated = true;
        else stop_restoration_failure(call.site, "shadow shutdown context activation failed");
    }
    if (activated) {
        call.dispatched = true;
        g_shadow_phase = 2;
        try {
            eu4_gl_live_shutdown_body(g_master.data(), shadow_delete_context,
                                      shadow_free_master, &g_shadow_master);
            ok = true;
        } catch (const Eu4GlLiveFailure &) {
            stop_shadow("candidate_refusal", call.site, eu4_gl_live_shadow_reason[0]
                        ? eu4_gl_live_shadow_reason : "shutdown entry refused");
        } catch (...) {
            stop_shadow("candidate_refusal", call.site,
                        "unexpected reconstructed shutdown failure");
        }
        g_shadow_phase = 0;
    } else {
        stop_shadow("missing_harness_input", call.site,
                    "shadow context is unavailable for shutdown");
    }
    (void)ok;
    eu4_gl_live_shadow_trap = false;
    if (CGLSetCurrentContext(nullptr) != kCGLNoError || g_shadow_context_restore_failed)
        stop_restoration_failure(call.site, "shadow shutdown context restoration failed");
}

bool shadow_prepare_draw_indexed(Call &c, void **handle, std::int32_t count_arg,
                                 std::uint64_t, std::int32_t base_vertex) {
    return shadow_prepare_draw(c, handle, count_arg, base_vertex);
}

#define EU4_GL_SHADOW_STATE_SETTER(sel, field, extent, live) \
bool shadow_prepare_##sel(Call &c, void *handle, const void *state) { \
    return prepare_state_setter(c, static_cast<void **>(handle), state, field, extent); \
} \
void shadow_finish_##sel(Call &c, void *, const void *) { \
    finish_master_call(c, [&](Call &) { live(&g_shadow_master, c.shadow_objects[0]); }); \
}
EU4_GL_SHADOW_STATE_SETTER(set_blend_state, 0x80, kBlendExtent,
                           eu4_gl_live_set_blend_state)
EU4_GL_SHADOW_STATE_SETTER(set_depth_state, 0x88, kDepthExtent,
                           eu4_gl_live_set_depth_state)
EU4_GL_SHADOW_STATE_SETTER(set_rasterizer_state, 0x90, kRasterExtent,
                           eu4_gl_live_set_rasterizer_state)
#undef EU4_GL_SHADOW_STATE_SETTER

bool shadow_prepare_on_reset_master_context(Call &c, void *master) {
    return prepare_reset_context(c, master, false);
}
bool shadow_prepare_reset(Call &c, void *master) {
    return prepare_reset_context(c, master, true);
}

#define EU4_GL_SHADOW_SHADER_STAGE(sel, vertex) \
bool shadow_prepare_##sel(Call &c, void *, void *shader, const char *source) { \
    return prepare_add_shader(c, shader, source, vertex); \
} \
void shadow_finish_##sel(Call &c, int result, void *, void *shader, const char *) { \
    finish_add_shader(c, result, shader, vertex); \
}
EU4_GL_SHADOW_SHADER_STAGE(add_vertex_shader, true)
EU4_GL_SHADOW_SHADER_STAGE(add_pixel_shader, false)
#undef EU4_GL_SHADOW_SHADER_STAGE

// ---- optional entries ------------------------------------------------------
// `body` is the candidate's exported reconstruction for the same arguments.
bool shadow_prepare_destroy_index_buffer(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = prepare_mapped_object(
        call, header, ObjectKind::IndexBuffer, kIndexExtent, -1,
        "index-buffer destruction has no mapped shadow object", "unsupported_observation");
    if (mapping == nullptr) return false;
    call.shadow_objects[0] = mapping->shadow;
    return true;
}
template <typename Body>
void shadow_finish_destroy_index_buffer(Call &call, Body body, void *header) {
    eu4_gl_live_index_state = &g_index_state;
    run_reconstructed(call, "candidate_refusal", [&](Call &) { body(call.shadow_objects[0]); });
    eu4_gl_live_index_state = nullptr;
    if (!g_stopped && header != nullptr) release_mapping(header, false);
}

bool shadow_prepare_generate_mipmaps(Call &call, void *master, void *header) {
    if (!prepare_master_handle(call, master, false, -1, "mipmap master is unreadable", master))
        return false;
    if (header != nullptr) {
        MappedObject *mapping = prepare_mapped_object(
            call, header, ObjectKind::Texture, kTextureExtent, 1,
            "missing producer texture initialization (_GfxInitializeTexture)");
        if (mapping == nullptr) return false;
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master_checked(call, master, "cpu_divergence", "mipmap master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}
template <typename Body>
void shadow_finish_generate_mipmaps(Call &call, Body body, void *, void *header) {
    finish_master_call(call, [&](Call &) { body(g_master.data(), call.shadow_objects[0]); });
    if (g_stopped || header == nullptr) return;
    const auto *original = static_cast<const uint8_t *>(header);
    const bool flat = load_u32(original, 0x18) == 0;
    Eu4GlTextureLevel base = {};
    std::vector<uint8_t> pixels;
    char why[256] = {};
    if (!read_texture_content(g_original_context, original,
                              flat ? GL_TEXTURE_2D : GL_TEXTURE_CUBE_MAP_POSITIVE_X, 0,
                              base, pixels, why, sizeof why)) {
        stop_shadow("unsupported_observation", call.site, why);
        return;
    }
    for (uint32_t face = 0; face < (flat ? 1u : 6u); ++face) {
        uint32_t width = base.width, height = base.height;
        for (uint32_t level = 1; width > 1 || height > 1; ++level) {
            width = width > 1 ? width / 2 : 1;
            height = height > 1 ? height / 2 : 1;
            if (!compare_texture_level(
                    call, original, static_cast<const uint8_t *>(call.shadow_objects[0]),
                    flat ? GL_TEXTURE_2D : GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, level,
                    width, height, "generated mipmap contents differ"))
                return;
        }
    }
}

bool shadow_prepare_set_scissor(Call &call, void *master, const void *rectangle) {
    if (!prepare_master_handle(call, master, false, -1, "scissor master is unreadable", master))
        return false;
    if (!snapshot_boundary_input(call, 0, rectangle, 8, "scissor rectangle is unreadable") ||
        !sync_master_checked(call, master, "cpu_divergence", "scissor master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}
template <typename Body>
void shadow_finish_set_scissor(Call &call, Body body, void *, const void *) {
    finish_master_call(call, [&](Call &) { body(g_master.data(), call.snapshot[0].data()); });
}

bool shadow_prepare_draw_indexed_instanced(Call &call, void **handle, std::int32_t count_arg,
                                           std::int32_t) {
    return shadow_prepare_draw(call, handle, count_arg, 0);
}
template <typename Body>
void shadow_finish_draw_indexed_instanced(Call &call, Body body, void **,
                                          std::int32_t count_arg, std::int32_t instances) {
    finish_master_call(call, [&](Call &) { body(&g_shadow_master, count_arg, instances); });
}

bool shadow_prepare_draw_2d_lines(Call &call, void **handle, std::int32_t count,
                                  const float *vertices, const float *color, float) {
    const std::size_t bytes = count > 0 ? static_cast<std::size_t>(count) * 8u : 0;
    return snapshot_boundary_input(call, 0, vertices, bytes, "line vertices are unreadable") &&
        snapshot_boundary_input(call, 1, color, 16, "line color is unreadable") &&
        shadow_prepare_draw(call, handle, count, 0);
}
template <typename Body>
void shadow_finish_draw_2d_lines(Call &call, Body body, void **, std::int32_t count,
                                 const float *, const float *, float width) {
    finish_master_call(call, [&](Call &) {
        body(&g_shadow_master, count,
             reinterpret_cast<const float *>(call.snapshot[0].data()),
             reinterpret_cast<const float *>(call.snapshot[1].data()), width);
    });
}

// Ranges are assumed to be `counts[i]` elements written consecutively from the
// start of the buffer; the comparison covers exactly those bytes.
bool shadow_prepare_update_vertex_buffer_multiple(Call &call, void **handle, void *buffer,
                                                  void *const *data, const std::int32_t *counts,
                                                  std::int32_t range_count) {
    void *o_master = nullptr;
    if (!prepare_master_handle(call, handle, true, 3,
                               "vertex-upload handle or master is unreadable", o_master) ||
        !seed_buffer_header(call, buffer, ObjectKind::VertexBuffer,
                            "missing producer vertex-buffer creation (_GfxCreateVertexBuffer)",
                            kGfxVertexBufferHeaderSize))
        return false;
    const std::size_t ranges = range_count > 0 ? static_cast<std::size_t>(range_count) : 0;
    if (!snapshot_boundary_input(call, 0, counts, ranges * sizeof *counts,
                                 "vertex range counts are unreadable") ||
        !snapshot_boundary_input(call, 1, data, ranges * sizeof *data,
                                 "vertex range pointers are unreadable"))
        return false;
    std::size_t total = 0;
    for (std::size_t i = 0; i < ranges; ++i) {
        const std::size_t bytes = static_cast<std::size_t>(vertex_upload(buffer, counts[i]).bytes);
        if (data[i] == nullptr || !eu4_live_range_readable(data[i], bytes)) {
            stop_shadow("missing_harness_input", call.site, "vertex payload is unreadable");
            return false;
        }
        const auto *first = static_cast<const uint8_t *>(data[i]);
        call.snapshot[2].insert(call.snapshot[2].end(), first, first + bytes);
        total += bytes;
        call.object_array[0].push_back(reinterpret_cast<void *>(bytes));
    }
    // Turn the recorded lengths into pointers into the completed snapshot.
    std::size_t offset = 0;
    for (void *&entry : call.object_array[0]) {
        const std::size_t bytes = reinterpret_cast<std::size_t>(entry);
        entry = call.snapshot[2].data() + offset;
        offset += bytes;
    }
    if (!sync_master_checked(call, o_master, "cpu_divergence",
                             "vertex-upload master is unreadable"))
        return false;
    reset_master_ptr();
    return true;
}
template <typename Body>
void shadow_finish_update_vertex_buffer_multiple(Call &call, Body body, void **, void *buffer,
                                                 void *const *, const std::int32_t *,
                                                 std::int32_t range_count) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        body(&g_shadow_master, call.shadow_objects[0], call.object_array[0].data(),
             reinterpret_cast<const std::int32_t *>(call.snapshot[0].data()), range_count);
    });
    if (g_stopped) return;
    MappedObject *mapping = find_mapping(buffer);
    if (mapping == nullptr ||
        !compare_buffer_contents(call, GL_ARRAY_BUFFER, buffer, mapping->shadow,
                                 kGfxVertexBufferIdentityOffset, !call.snapshot[2].empty(), 0,
                                 call.snapshot[2].size()))
        return;
    commit_object_o(*mapping, buffer, kGfxVertexBufferHeaderSize);
    finish_master(call);
}

}  // namespace eu4::gl_shadow

bool prepare_missing_boundary(Call &call, const Eu4BoundarySpan *spans, std::size_t count) {
    int snapshot = 0;
    for (std::size_t i = 0; i < count; ++i) {
        const Eu4BoundarySpan &span = spans[i];
        if (span.arg >= 6) {
            stop_shadow("missing_harness_input", call.site,
                        "missing-boundary evidence descriptor is malformed");
            return false;
        }
        if (span.kind == Eu4BoundarySpan::Header) {
            if (span.size_or_stride == 0 || span.size_or_stride > kBoundaryInputLimit ||
                call.argument_types[span.arg] !=
                    static_cast<std::uint8_t>(ArgumentType::Pointer)) {
                stop_shadow("missing_harness_input", call.site,
                            "missing-boundary evidence descriptor is malformed");
                return false;
            }
            void *data = reinterpret_cast<void *>(
                static_cast<std::uintptr_t>(call.args[span.arg]));
            if (!snapshot_boundary_input(
                    call, snapshot++, data, span.size_or_stride,
                    "missing-boundary input is unreadable"))
                return false;
        } else if (span.kind == Eu4BoundarySpan::Counted) {
            if (span.count_arg >= 6 || span.size_or_stride == 0 ||
                call.argument_types[span.arg] !=
                    static_cast<std::uint8_t>(ArgumentType::Pointer) ||
                call.argument_types[span.count_arg] !=
                    static_cast<std::uint8_t>(ArgumentType::Signed)) {
                stop_shadow("missing_harness_input", call.site,
                            "missing-boundary evidence descriptor is malformed");
                return false;
            }
            const std::int64_t byte_count = static_cast<std::int64_t>(
                call.args[span.count_arg]);
            if (byte_count <= 0) continue;
            const std::uint64_t bytes = static_cast<std::uint64_t>(byte_count) *
                                        static_cast<std::uint64_t>(span.size_or_stride);
            void *data = reinterpret_cast<void *>(
                static_cast<std::uintptr_t>(call.args[span.arg]));
            if (bytes > kBoundaryInputLimit || data == nullptr ||
                !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))) {
                stop_shadow("missing_harness_input", call.site,
                            "missing-boundary input is unreadable");
                return false;
            }
            snapshot_bytes(call, snapshot++, data, static_cast<std::size_t>(bytes));
        } else {
            stop_shadow("missing_harness_input", call.site,
                        "missing-boundary evidence descriptor is malformed");
            return false;
        }
    }
    return true;
}

#define EU4_GL_SHADOW_EXPAND(...) __VA_ARGS__
#define EU4_GL_SHADOW_SITE_WRAPPER(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
extern "C" ret sfn params { \
    uint64_t caller = caller_rva(__builtin_return_address(0)); \
    auto original = reinterpret_cast<ret (*) params>(original_for(SITE_##id)); \
    return call_site(SITE_##id, caller, \
        [&](Call &c) { return shadow_prepare_##sel(c, EU4_GL_SHADOW_EXPAND args); }, \
        [&](Call &c, auto &&...r) { \
            shadow_finish_##sel(c, std::forward<decltype(r)>(r)..., \
                                EU4_GL_SHADOW_EXPAND args); \
        }, \
        original, EU4_GL_SHADOW_EXPAND args); \
}
EU4_GL_LIVE_SITES(EU4_GL_SHADOW_SITE_WRAPPER)
#undef EU4_GL_SHADOW_SITE_WRAPPER

// An optional entry without an exported body executes O once and reports the
// typed inputs as missing_implementation.
#define EU4_GL_SHADOW_OPTIONAL_WRAPPER(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, args, spans) \
extern "C" void sfn params { \
    uint64_t caller = caller_rva(__builtin_return_address(0)); \
    auto original = reinterpret_cast<void (*) params>(original_for(SITE_##id)); \
    const auto body = reinterpret_cast<void (*) params>(g_optional_body(#fn)); \
    call_site(SITE_##id, caller, \
        [&](Call &c) { \
            if (body != nullptr) \
                return shadow_prepare_##sel(c, EU4_GL_SHADOW_EXPAND args); \
            static constexpr Eu4BoundarySpan kSpans[] = spans; \
            return prepare_missing_boundary(c, kSpans, sizeof kSpans / sizeof kSpans[0]); \
        }, \
        [&](Call &c) { \
            if (body != nullptr) \
                shadow_finish_##sel(c, body, EU4_GL_SHADOW_EXPAND args); \
            else \
                finish_missing_boundary(c, sym); \
        }, \
        original, EU4_GL_SHADOW_EXPAND args); \
}
EU4_GL_OPTIONAL_SITES(EU4_GL_SHADOW_OPTIONAL_WRAPPER)
#undef EU4_GL_SHADOW_OPTIONAL_WRAPPER
#undef EU4_GL_SHADOW_EXPAND

#define EU4_GL_SHADOW_UNCERTAIN_STUB(sel, id, entry, hook, sym, pro, sfn) \
extern "C" void sfn(void) { \
    uint64_t caller = caller_rva(__builtin_return_address(0)); \
    uncertain_boundary(SITE_##id, caller, "uncertain shadow dependency " sym); \
}
EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_SHADOW_UNCERTAIN_STUB)
#undef EU4_GL_SHADOW_UNCERTAIN_STUB

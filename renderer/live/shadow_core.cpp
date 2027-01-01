// Backend-neutral reconstructed-shadow implementation.

#include "live/shadow_core.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <new>
#include <pthread.h>

#include "engine/gfx_draw.hpp"
#include "engine/gfx_force_wireframe.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "live/readable_range.h"
#include "process_identity.h"

namespace eu4::shadow {

using namespace eu4::re::gfx;

std::vector<Site> g_sites;
ObserverApi g_observer;
bool g_stopped = false;
uint64_t g_image_base = 0;
uint64_t g_sequence = 0;
std::atomic<uint64_t> g_owner_thread_id{0};
std::vector<MappedObject> g_objects;
std::vector<ReleasedObject> g_released;
std::vector<StaleBinding> g_stale_bindings;
std::vector<uint8_t> g_master;
void *g_shadow_master = nullptr;
ShadowBackendOps g_backend;

thread_local int g_shadow_phase = 0;
thread_local uint64_t g_shadow_parent = 0;
thread_local int g_shadow_call_depth = 0;
thread_local uint64_t g_thread_token = 0;
thread_local uint64_t g_current_caller_rva = 0;
thread_local Call *g_active_call = nullptr;
thread_local std::string g_issue_expected;
thread_local std::string g_issue_actual;
thread_local bool g_issue_missing_producer = false;

void observer_emit_issue(const char *kind, int site, const char *reason) {
    if (g_observer.issue == nullptr) return;
    const bool valid = site >= 0 && site < static_cast<int>(g_sites.size());
    const char *selector = valid ? g_sites[site].selector : "shadow";
    const uint32_t entry_rva = valid ? g_sites[site].entry_rva : 0;
    const Call *call = g_active_call;
    uint64_t invocation = call != nullptr ? call->invocation : g_sequence;
    uint64_t parent = call != nullptr ? call->parent : 0;
    uint64_t caller = call != nullptr ? call->caller_rva : g_current_caller_rva;
    std::string detail;
    char piece[256] = {};
    if (call != nullptr) {
        detail += "args=";
        for (int i = 0; i < 6; ++i) {
            std::snprintf(piece, sizeof piece, "%s0x%llx", i ? "," : "",
                          (unsigned long long)call->args[i]);
            detail += piece;
        }
        static const char *const kArgumentTypeNames[] = {
            "none", "ptr", "signed", "unsigned", "float",
        };
        detail += ";arg_types=";
        for (int i = 0; i < 6; ++i) {
            const uint8_t type = call->argument_types[i] <= 4
                ? call->argument_types[i] : 0;
            if (i != 0) detail += ",";
            detail += kArgumentTypeNames[type];
        }
        detail += ";inputs=";
        bool first = true;
        for (int i = 0; i < 4; ++i) {
            if (call->snapshot[i].empty()) continue;
            char digest[65] = {};
            if (!eu4_sha256_bytes(call->snapshot[i].data(), call->snapshot[i].size(), digest))
                break;
            std::snprintf(piece, sizeof piece, "%s%zu:%s", first ? "" : ",",
                          call->snapshot[i].size(), digest);
            detail += piece;
            first = false;
        }
        if (first) detail += "none";
        if (call->has_return) {
            std::snprintf(piece, sizeof piece, ";return=0x%llx",
                          (unsigned long long)call->return_value);
            detail += piece;
        }
        if (call->nested_invocation != 0) {
            std::snprintf(piece, sizeof piece, ";nested_invocation=%llu;nested_parent=%llu",
                          (unsigned long long)call->nested_invocation,
                          (unsigned long long)call->nested_parent);
            detail += piece;
        }
        if (call->contract != nullptr && call->contract[0] != '\0') {
            detail += ";contract=";
            detail += call->contract;
            if (!call->contract_evidence.empty()) {
                detail += ";";
                detail += call->contract_evidence;
            }
        }
    }
    if (!g_issue_expected.empty()) {
        detail += ";expected=";
        detail += g_issue_expected;
    }
    if (!g_issue_actual.empty()) {
        detail += ";actual=";
        detail += g_issue_actual;
    }
    if (detail.size() > 4096) detail.resize(4096);
    g_observer.issue(kind, selector, entry_rva, invocation, parent, g_thread_token,
                     caller, reason != nullptr ? reason : "shadow issue",
                     detail.c_str());
}

bool discrepancy_kind(const char *kind) {
    if (kind == nullptr) return false;
    return std::strcmp(kind, "missing_producer") == 0 ||
           std::strcmp(kind, "missing_implementation") == 0 ||
           std::strcmp(kind, "candidate_refusal") == 0 ||
           std::strcmp(kind, "cpu_divergence") == 0 ||
           std::strcmp(kind, "resource_divergence") == 0 ||
           std::strcmp(kind, "frame_divergence") == 0;
}

void stop_shadow(const char *kind, int site, const char *reason) {
    if (g_stopped) return;
    g_stopped = true;
    g_issue_missing_producer = kind != nullptr &&
        std::strcmp(kind, "missing_producer") == 0;
    if (g_active_call != nullptr && g_active_call->dispatched)
        g_active_call->dispatch_failure = true;
    if (discrepancy_kind(kind)) {
        if (g_issue_expected.empty()) g_issue_expected = "original behavior";
        if (g_issue_actual.empty()) {
            g_issue_actual = std::string(kind != nullptr ? kind : "shadow_issue") + ": " +
                             (reason != nullptr ? reason : "unreported");
        }
    }
    observer_emit_issue(kind, site, reason);
}

void report_outcome(Call &call, int outcome);

[[noreturn]] void stop_isolation_failure(const char *kind, int site,
                                         const char *reason) {
    g_stopped = true;
    if (g_active_call != nullptr && g_active_call->dispatched)
        g_active_call->dispatch_failure = true;
    g_issue_expected = "original execution state preserved";
    g_issue_actual = reason != nullptr ? reason : "isolation failure";
    if (g_active_call != nullptr)
        report_outcome(*g_active_call,
                       g_active_call->dispatched ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue(kind, site, reason);
    std::_Exit(3);
}

[[noreturn]] void stop_restoration_failure(int site, const char *reason) {
    g_stopped = true;
    g_issue_expected = "original context and observer state preserved";
    g_issue_actual = reason != nullptr ? reason : "context restoration failed";
    if (g_active_call != nullptr)
        report_outcome(*g_active_call,
                       g_active_call->dispatched ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue("restoration_failure", site, reason);
    std::_Exit(3);
}
uint64_t caller_rva(const void *address) {
    uint64_t rva = 0;
    if (eu4_caller_identity(address, g_image_base, &rva)) return rva;
    return 0;
}

MappedObject *find_mapping(void *object) {
    if (object == nullptr) return nullptr;
    for (auto &entry : g_objects)
        if (entry.object == object) return &entry;
    return nullptr;
}

bool owned_shadow_object(ObjectKind kind) {
    return kind != ObjectKind::ConstantBuffer;
}

MappedObject *replace_mapping(void *object, ObjectKind kind, void *shadow,
                              std::vector<uint8_t> auxiliary) {
    g_released.erase(std::remove_if(g_released.begin(), g_released.end(),
                                    [&](const ReleasedObject &entry) {
                                        return entry.object == object;
                                    }),
                     g_released.end());
    for (auto &entry : g_objects) {
        if (entry.object == object) {
            if (entry.shadow != nullptr && entry.shadow != shadow &&
                owned_shadow_object(entry.kind))
                ::operator delete(entry.shadow);
            if (entry.kind == ObjectKind::Shader && entry.shader_attributes != nullptr) {
                ::operator delete(entry.shader_attributes);
                entry.shader_attributes = nullptr;
            }
            entry.kind = kind;
            entry.shadow = shadow;
            entry.auxiliary = std::move(auxiliary);
            entry.last_o.clear();
            return &entry;
        }
    }
    MappedObject entry;
    entry.object = object;
    entry.kind = kind;
    entry.shadow = shadow;
    entry.auxiliary = std::move(auxiliary);
    g_objects.push_back(std::move(entry));
    return &g_objects.back();
}

MappedObject *add_mapping(void *object, ObjectKind kind, void *shadow,
                          std::vector<uint8_t> auxiliary) {
    return replace_mapping(object, kind, shadow, std::move(auxiliary));
}

void remove_mapping(void *object) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object == object) {
            g_objects.erase(it);
            return;
        }
    }
}

void destroy_mapping_object(void *object, bool free_shadow) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object != object) continue;
        if (free_shadow && it->shadow != nullptr && owned_shadow_object(it->kind))
            ::operator delete(it->shadow);
        if (it->shader_attributes != nullptr) ::operator delete(it->shader_attributes);
        g_objects.erase(it);
        return;
    }
}

void remember_stale_master_binding(void *object, ObjectKind kind, void *shadow);

// A destroyed engine binding remains in the master until the next setter, so
// keep the O/G pointer pair as a tombstone for master comparison without
// exposing it to active producer lookups. Address reuse clears it.
void release_mapping(void *object, bool free_shadow) {
    for (auto it = g_objects.begin(); it != g_objects.end(); ++it) {
        if (it->object != object) continue;
        remember_stale_master_binding(object, it->kind, it->shadow);
        g_released.push_back({object, it->kind, it->shadow});
        if (free_shadow && it->shadow != nullptr && owned_shadow_object(it->kind))
            ::operator delete(it->shadow);
        if (it->shader_attributes != nullptr) ::operator delete(it->shader_attributes);
        g_objects.erase(it);
        return;
    }
}

bool has_released_identity(const void *object, ObjectKind kind) {
    for (const auto &entry : g_released)
        if (entry.object == object && entry.kind == kind) return true;
    return false;
}

bool texture_kind(ObjectKind kind);

bool has_object_identity(const void *object, ObjectKind kind) {
    MappedObject *mapping = find_mapping(const_cast<void *>(object));
    if (mapping != nullptr && (mapping->kind == kind ||
        (texture_kind(kind) && texture_kind(mapping->kind))))
        return true;
    return has_released_identity(object, kind);
}

void remember_stale_binding_at(std::size_t offset, ObjectKind kind, void *object,
                               void *shadow) {
    for (auto &entry : g_stale_bindings) {
        if (entry.offset == offset) {
            entry.kind = kind;
            entry.o_object = object;
            entry.g_shadow = shadow;
            return;
        }
    }
    g_stale_bindings.push_back({offset, kind, object, shadow});
}

void remember_stale_master_binding(void *object, ObjectKind kind, void *shadow) {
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
void record_issue_effect(const char *effect, const std::string &expected,
                         const std::string &actual) {
    g_issue_expected = std::string(effect) + ": " + expected;
    g_issue_actual = actual;
}

void record_issue_effect_bytes(const char *effect, const void *expected,
                               const void *actual, std::size_t size) {
    const auto *o = static_cast<const uint8_t *>(expected);
    const auto *g = static_cast<const uint8_t *>(actual);
    char expected_text[96] = {}, actual_text[96] = {};
    std::snprintf(expected_text, sizeof expected_text,
                  "%s: expected byte 0x%02x (%zu byte(s))", effect,
                  size != 0 ? o[0] : 0, size);
    std::snprintf(actual_text, sizeof actual_text,
                  "candidate byte 0x%02x", size != 0 ? g[0] : 0);
    g_issue_expected = expected_text;
    g_issue_actual = actual_text;
}
void sync_object_external(MappedObject &mapping, const void *o_object,
                          std::size_t size, std::size_t begin, std::size_t end) {
    if (o_object == nullptr || begin > end || end > size || mapping.shadow == nullptr)
        return;
    const auto *o = static_cast<const uint8_t *>(o_object);
    auto *g = static_cast<uint8_t *>(mapping.shadow);
    if (mapping.last_o.size() != size) {
        mapping.last_o.assign(o, o + size);
        if (begin != 0 || end != size)
            std::memcpy(g + begin, o + begin, end - begin);
        return;
    }
    for (std::size_t i = begin; i < end; ++i)
        if (o[i] != mapping.last_o[i]) g[i] = o[i];
}

uint32_t load_u32(const void *base, std::size_t offset);
void *load_pointer(const void *base, std::size_t offset);
void *shadow_allocate(std::size_t size);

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
        (count != 0 && mapping.shader_attributes == nullptr)) {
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
            if (mapping.shader_attributes != nullptr)
                ::operator delete(mapping.shader_attributes);
            mapping.shader_attributes = attributes;
            std::memcpy(g + 0x10, &attributes, sizeof attributes);
        } else {
            if (mapping.shader_attributes != nullptr)
                ::operator delete(mapping.shader_attributes);
            mapping.shader_attributes = nullptr;
            void *pointer = nullptr;
            std::memcpy(g + 0x10, &pointer, sizeof pointer);
        }
        std::memcpy(g + 0x18, &count, sizeof count);
    } else if (count != 0) {
        void *pointer = mapping.shader_attributes;
        std::memcpy(g + 0x10, &pointer, sizeof pointer);
    }
    return true;
}

void record_first_difference(const char *effect, const void *o_data,
                             const void *g_data, std::size_t size) {
    const auto *o = static_cast<const uint8_t *>(o_data);
    const auto *g = static_cast<const uint8_t *>(g_data);
    char expected[160] = {}, actual[160] = {};
    for (std::size_t i = 0; i < size; ++i) {
        if (o[i] != g[i]) {
            std::snprintf(expected, sizeof expected,
                          "%s first differs at byte %zu: original 0x%02x", effect, i, o[i]);
            std::snprintf(actual, sizeof actual, "candidate 0x%02x", g[i]);
            g_issue_expected = expected;
            g_issue_actual = actual;
            return;
        }
    }
    std::snprintf(expected, sizeof expected, "%s differs in extent (%zu bytes)", effect, size);
    g_issue_expected = expected;
    g_issue_actual = "candidate extent differs";
}

void commit_object_o(MappedObject &mapping, const void *o_object, std::size_t size) {
    if (o_object == nullptr || !eu4_live_range_readable(o_object, size)) return;
    const auto *o = static_cast<const uint8_t *>(o_object);
    mapping.last_o.assign(o, o + size);
}
void *shadow_allocate(std::size_t size) {
    return ::operator new(size, std::nothrow);
}

bool texture_kind(ObjectKind kind) {
    return kind == ObjectKind::Texture || kind == ObjectKind::Target;
}


void invalidate_stale_state_mapping(void *o_object);

void *mapped_state_object(void *o_object) {
    if (o_object == nullptr) return nullptr;
    invalidate_stale_state_mapping(o_object);
    MappedObject *mapping = find_mapping(o_object);
    return mapping != nullptr && mapping->kind == ObjectKind::State
        ? mapping->shadow : nullptr;
}

struct ConstantBufferInput {
    void *o_buffer = nullptr;
    const uint8_t *payload = nullptr;
    std::size_t total = 0;
    std::uint32_t bit = 0;
    bool valid = false;
};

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
uint64_t current_thread_id() {
    uint64_t thread_id = 0;
    pthread_threadid_np(nullptr, &thread_id);
    return thread_id;
}

bool is_shadow_owner(uint64_t thread) {
    uint64_t owner = g_owner_thread_id.load(std::memory_order_acquire);
    if (owner == thread) return true;
    if (owner == 0) {
        uint64_t expected = 0;
        if (g_owner_thread_id.compare_exchange_strong(
                expected, thread, std::memory_order_acq_rel,
                std::memory_order_acquire))
            return true;
        return expected == thread;
    }
    return false;
}

bool admit_call(int site, uint64_t thread, uint64_t caller, bool nested,
                uint64_t parent, uint64_t *invocation) {
    if (g_observer.entered == nullptr || invocation == nullptr) return false;
    *invocation = 0;
    return g_observer.entered(site, invocation, thread, caller,
                              nested ? 1 : 0, parent) != 0;
}

void initialize_call(Call &call, int site, uint64_t invocation, uint64_t caller,
                     bool nested, uint64_t thread) {
    call.site = site;
    call.nested = nested;
    call.invocation = invocation;
    call.parent = nested ? g_shadow_parent : 0;
    call.caller_rva = caller;
    g_thread_token = thread;
    call.thread = thread;
    g_sequence = invocation;
    if (nested && g_active_call != nullptr) {
        g_active_call->nested_invocation = call.invocation;
        g_active_call->nested_parent = call.parent;
    }
}

void report_outcome(Call &call, int outcome) {
    if (call.outcome_reported) return;
    call.outcome_reported = true;
    if (g_observer.outcome != nullptr)
        g_observer.outcome(call.invocation, outcome);
}

void report_dispatch(Call &call) {
    report_outcome(call, call.dispatch_failure ? EU4_SHADOW_OUTCOME_DISPATCH_FAILED
                                               : EU4_SHADOW_OUTCOME_DISPATCHED);
}

void report_preparation(Call &call) {
    report_outcome(call, g_issue_missing_producer
                             ? EU4_SHADOW_OUTCOME_MISSING_PRODUCER
                             : EU4_SHADOW_OUTCOME_PREPARATION_FAILED);
}

void report_unimplemented(Call &call) {
    report_outcome(call, EU4_SHADOW_OUTCOME_UNIMPLEMENTED);
}

void notify_left(Call &call) {
    if (g_observer.left != nullptr) {
        Site &entry = g_sites[call.site];
        g_observer.left(entry.selector, call.invocation);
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

uint32_t load_u32(const void *base, std::size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}


void *load_pointer(const void *base, std::size_t offset) {
    void *value = nullptr;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}
void snapshot_bytes(Call &call, int index, const void *data, std::size_t size) {
    call.snapshot[index].resize(size);
    if (size != 0 && data != nullptr) std::memcpy(call.snapshot[index].data(), data, size);
}

void snapshot_master_input(Call &call, int index, const void *master) {
    if (master != nullptr && eu4_live_range_readable(master, kMasterExtent))
        snapshot_bytes(call, index, master, kMasterExtent);
}
bool snapshot_boundary_input(Call &call, int index, const void *data,
                             std::size_t bytes, const char *what) {
    if (bytes == 0) {
        snapshot_bytes(call, index, nullptr, 0);
        return true;
    }
    if (data == nullptr || bytes > kBoundaryInputLimit ||
        !eu4_live_range_readable(data, bytes)) {
        stop_shadow("missing_harness_input", call.site, what);
        return false;
    }
    snapshot_bytes(call, index, data, bytes);
    return true;
}


[[noreturn]] void uncertain_boundary(int site, uint64_t caller, const char *reason) {
    const uint64_t thread = current_thread_id();
    if (!is_shadow_owner(thread)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("uncertain boundary entered on a non-owner thread");
        std::_Exit(3);
    }
    uint64_t invocation = 0;
    if (!admit_call(site, thread, caller, false, 0, &invocation)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("uncertain boundary could not be admitted");
        std::_Exit(3);
    }
    Call call;
    initialize_call(call, site, invocation, caller, false, thread);
    g_active_call = &call;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    record_issue_effect("shadow boundary", "callable boundary established",
                        "uncertain dependency blocks attribution");
    report_preparation(call);
    stop_shadow("unsupported_dependency", site, reason);
    g_active_call = nullptr;
    std::_Exit(3);
}

void finish_missing_boundary(Call &call, const char *symbol) {
    report_unimplemented(call);
    const std::string name = symbol != nullptr ? symbol : "unknown";
    record_issue_effect("implementation", "reconstructed G function",
                        "missing callable boundary for " + name);
    char reason[256] = {};
    std::snprintf(reason, sizeof reason,
                  "missing reconstructed implementation for %s", name.c_str());
    stop_shadow("missing_implementation", call.site, reason);
}

}  // namespace eu4::shadow

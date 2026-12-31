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
#include "live/gl_shadow_contract.h"
#include "live/gl_live_runtime.h"
#include "live/live_patch.h"
#include "live/readable_range.h"
#include "process_identity.h"
#include "sha256.h"

namespace {

using namespace eu4::re::gfx;

enum ShadowSite : int {
#define EU4_GL_SITE_ENUM(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    SITE_##id,
    EU4_GL_LIVE_SITES(EU4_GL_SITE_ENUM)
#undef EU4_GL_SITE_ENUM
#define EU4_GL_BOUNDARY_ENUM(sel, id, entry, hook, sym, pre, sfn, params, args) \
    SITE_##id,
    EU4_GL_SHADOW_BOUNDARY_SITES(EU4_GL_BOUNDARY_ENUM)
#undef EU4_GL_BOUNDARY_ENUM
    SITE_COUNT
};


enum class ObjectKind : uint8_t {
    State, Shader, Texture, VertexBuffer, IndexBuffer, Target, ConstantBuffer, Sampler
};

struct MappedObject {
    void *object = nullptr;
    void *shadow = nullptr;
    ObjectKind kind = ObjectKind::State;
    void *shader_attributes = nullptr;
    std::vector<uint8_t> auxiliary;
    std::vector<uint8_t> last_o;
};

struct ReleasedObject {
    void *object = nullptr;
    ObjectKind kind = ObjectKind::State;
    void *shadow = nullptr;
};

struct StaleBinding {
    std::size_t offset = 0;
    ObjectKind kind = ObjectKind::State;
    void *o_object = nullptr;
    void *g_shadow = nullptr;
};

enum class ArgumentType : uint8_t {
    None = 0,
    Pointer,
    Signed,
    Unsigned,
    Float,
};

struct Call {
    int site = -1;
    uint64_t invocation = 0;
    uint64_t thread = 0;
    uint64_t caller_rva = 0;
    uint64_t args[6] = {};
    bool nested = false;
    bool dispatched = false;
    bool dispatch_failure = false;
    bool outcome_reported = false;
    uint8_t argument_types[6] = {};
    uint64_t parent = 0;
    uint64_t nested_invocation = 0;
    uint64_t nested_parent = 0;
    std::vector<uint8_t> snapshot[4];
    bool input_null[4] = {};
    void *shadow_objects[8] = {};
    std::vector<void *> object_array[2];
    void *original_master = nullptr;
    uint64_t return_value = 0;
    bool has_return = false;
    std::vector<uint8_t> original_master_before;
    uint32_t missing_fields = 0;
    uint32_t required_fields = 0;
};

struct Site {
    const char *selector = nullptr;
    const char *symbol = nullptr;
    uint32_t entry_rva = 0;
    uint32_t hook_rva = 0;
    void *original = nullptr;
};

struct ObserverApi {
    int (*started)(const char *installed, const char *hooks) = nullptr;
    int (*entered)(int site, uint64_t *invocation, uint64_t thread,
                   uint64_t caller, int nested, uint64_t parent) = nullptr;
    void (*left)(const char *selector, uint64_t invocation) = nullptr;
    void (*outcome)(uint64_t invocation, int outcome) = nullptr;
    void (*issue)(const char *kind, const char *selector, uint32_t entry_rva,
                  uint64_t invocation, uint64_t parent, uint64_t thread,
                  uint64_t caller, const char *reason, const char *detail) = nullptr;
    int (*presented)(const void *g_pixels, size_t g_size, uint32_t width,
                     uint32_t height, const char *digest, uint64_t invocation,
                     char *o_digest, size_t o_digest_size,
                     uint32_t *o_width, uint32_t *o_height) = nullptr;
    void (*context)(void *context) = nullptr;
    int (*drawable)(Eu4GlShadowDrawable *drawable) = nullptr;
    void (*incomplete)(const char *reason) = nullptr;
};

extern "C" {
extern char eu4_gl_live_installed[8192];
extern char eu4_gl_live_shadow_installed[8192];
#define EU4_GL_DECLARE_SITE(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    ret fn params; \
    ret sfn params;
EU4_GL_LIVE_SITES(EU4_GL_DECLARE_SITE)
#undef EU4_GL_DECLARE_SITE
#define EU4_GL_DECLARE_BOUNDARY(sel, id, entry, hook, sym, pre, sfn, params, args) \
    void sfn params;
EU4_GL_SHADOW_BOUNDARY_SITES(EU4_GL_DECLARE_BOUNDARY)
#undef EU4_GL_DECLARE_BOUNDARY
void eu4_gl_live_shutdown_body(void *master, void (*delete_context)(void *),
                               void (*free_master)(void *), void *master_slot);
}

std::vector<Site> g_sites;
ObserverApi g_observer;
bool g_stopped = false;
uint64_t g_image_base = 0;
uint64_t g_sequence = 0;
std::atomic<uint64_t> g_owner_thread_id{0};
int32_t g_vertex_count = 0;

std::vector<MappedObject> g_objects;
std::vector<ReleasedObject> g_released;
std::vector<StaleBinding> g_stale_bindings;
std::vector<uint8_t> g_master;
void *g_shadow_master = nullptr;
CGLContextObj g_shadow_context = nullptr;
Eu4GlNativeDrawable *g_shadow_drawable = nullptr;
Eu4GlDrawableSpec g_shadow_drawable_spec = {};
CGLContextObj g_original_context = nullptr;
uint32_t g_shadow_width = 0;
uint32_t g_shadow_height = 0;

thread_local int g_shadow_phase = 0;   // 0 idle, 1 original, 2 reconstructed
thread_local uint64_t g_shadow_parent = 0;
thread_local int g_shadow_call_depth = 0;
thread_local uint64_t g_thread_token = 0;
thread_local uint64_t g_current_caller_rva = 0;
thread_local Call *g_active_call = nullptr;
thread_local std::string g_issue_expected;
thread_local std::string g_issue_actual;
thread_local bool g_issue_missing_producer = false;
constexpr std::size_t kMasterExtent = 0x198;
constexpr std::size_t kShaderExtent = 0x78;
constexpr std::size_t kTextureExtent = 0x44;
constexpr std::size_t kVertexExtent = 0x0c;
constexpr std::size_t kIndexExtent = 0x08;
constexpr std::size_t kRasterExtent = 0x2c;
constexpr std::size_t kBlendExtent = 0x48;
constexpr std::size_t kDepthExtent = 0x4c;

// Original initial-context snapshot queries called by _GfxInit before its
// default-state setters. G invokes the same conversions against its own
// context so its initial master is observed rather than imported from O.
constexpr std::uint64_t kRvaGetOpenGLContextRasterizerState = 0x15e9dfa;
constexpr std::uint64_t kRvaGetOpenGLContextDepthStencilState = 0x15e9e8e;
constexpr std::uint64_t kRvaGetOpenGLContextBlendState = 0x15e9f78;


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
                       g_active_call->dispatched ? EU4_GL_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_GL_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue(kind, site, reason);
    std::_Exit(3);
}

[[noreturn]] void stop_restoration_failure(int site, const char *reason) {
    g_stopped = true;
    g_issue_expected = "original context and observer state preserved";
    g_issue_actual = reason != nullptr ? reason : "context restoration failed";
    if (g_active_call != nullptr)
        report_outcome(*g_active_call,
                       g_active_call->dispatched ? EU4_GL_SHADOW_OUTCOME_DISPATCH_FAILED
                                                 : EU4_GL_SHADOW_OUTCOME_PREPARATION_FAILED);
    observer_emit_issue("restoration_failure", site, reason);
    std::_Exit(3);
}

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
                              std::vector<uint8_t> auxiliary = {}) {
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
                          std::vector<uint8_t> auxiliary = {}) {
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

bool sync_master(Call &call, void *o_master, uint32_t *missing_fields = nullptr,
                 uint32_t *required_bits = nullptr) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent))
        return false;
    const auto *o_bytes = static_cast<const uint8_t *>(o_master);
    uint32_t missing = 0;
    uint8_t *master = nullptr;
    if (g_master.empty()) {
        if (!build_initial_master(call, o_bytes, &missing, master)) return false;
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

bool set_current_context(CGLContextObj target) {
    if (target == nullptr) return CGLSetCurrentContext(nullptr) == kCGLNoError;
    if (g_shadow_drawable != nullptr && target == g_shadow_context)
        return eu4_gl_native_drawable_make_current(g_shadow_drawable) != 0;
    return CGLSetCurrentContext(target) == kCGLNoError;
}

bool query_drawable(Eu4GlShadowDrawable *drawable) {
    if (g_observer.drawable == nullptr) return false;
    GLint previous_draw = 0, previous_read = 0;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &previous_draw);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &previous_read);
    if (previous_draw != 0) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, 0);
    if (previous_read != 0) glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
    Eu4GlShadowDrawable value = {};
    const int result = g_observer.drawable(&value);
    if (previous_draw != 0) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, static_cast<GLuint>(previous_draw));
    if (previous_read != 0) glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(previous_read));
    if (result != 0 || value.valid == 0 || value.width <= 0 || value.height <= 0 ||
        value.width > 8192 || value.height > 8192 || value.samples < 1 || value.samples > 64 ||
        value.encoding_observed == 0)
        return false;
    *drawable = value;
    return true;
}

Eu4GlDrawableSpec drawable_spec_from(const Eu4GlShadowDrawable &drawable) {
    Eu4GlDrawableSpec spec = {};
    spec.valid = 1;
    spec.width = drawable.width;
    spec.height = drawable.height;
    spec.samples = drawable.samples > 1 ? drawable.samples : 1;
    for (int i = 0; i < 4; ++i) spec.color_bits[i] = drawable.color_bits[i];
    spec.internal_format = drawable.internal_format;
    spec.srgb = drawable.srgb;
    spec.color_encoding = drawable.color_encoding;
    spec.encoding_observed = drawable.encoding_observed;
    spec.framebuffer_srgb = drawable.framebuffer_srgb;
    spec.depth_bits = drawable.depth_bits;
    spec.stencil_bits = drawable.stencil_bits;
    spec.depth_format = drawable.depth_format;
    spec.stencil_format = drawable.stencil_format;
    spec.verify_attributes = 1;
    return spec;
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

bool open_shadow_drawable(const Eu4GlShadowDrawable &drawable) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    if (g_shadow_drawable != nullptr) {
        stop_shadow("unsupported_observation", site,
                    "shadow drawable replacement is not supported after context creation");
        return false;
    }
    const CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr)
        stop_isolation_failure("isolation_failure", site, "original context unavailable");
    Eu4GlDrawableSpec desired = drawable_spec_from(drawable);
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
    Eu4GlShadowDrawable drawable = {};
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
    Eu4GlShadowDrawable drawable = {};
    if (!query_drawable(&drawable)) {
        stop_shadow("unsupported_observation", call.site,
                    "original drawable configuration could not be observed");
        return false;
    }
    const Eu4GlDrawableSpec wanted = drawable_spec_from(drawable);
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
    report_outcome(call, call.dispatch_failure ? EU4_GL_SHADOW_OUTCOME_DISPATCH_FAILED
                                               : EU4_GL_SHADOW_OUTCOME_DISPATCHED);
}

void report_preparation(Call &call) {
    report_outcome(call, g_issue_missing_producer
                             ? EU4_GL_SHADOW_OUTCOME_MISSING_PRODUCER
                             : EU4_GL_SHADOW_OUTCOME_PREPARATION_FAILED);
}

void report_unimplemented(Call &call) {
    report_outcome(call, EU4_GL_SHADOW_OUTCOME_UNIMPLEMENTED);
}

void notify_left(Call &call) {
    if (g_observer.left != nullptr) {
        Site &entry = g_sites[call.site];
        g_observer.left(entry.selector, call.invocation);
    }
}

template <typename Body>
bool run_reconstructed(Call &call, const char *kind, Body body, bool graphics = true) {
    if (g_stopped) return false;
    CGLContextObj saved = nullptr;
    if (graphics && !begin_shadow_scope(&saved)) return false;
    call.dispatched = true;
    bool ok = false;
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    g_shadow_phase = 2;
    std::vector<uint8_t> original_master_before;
    if (call.original_master != nullptr &&
        eu4_live_range_readable(call.original_master, kMasterExtent))
        original_master_before.assign(static_cast<const uint8_t *>(call.original_master),
                                      static_cast<const uint8_t *>(call.original_master) +
                                          kMasterExtent);
    try {
        body(call);
        if (original_master_before.size() == kMasterExtent &&
            (!eu4_live_range_readable(call.original_master, kMasterExtent) ||
             std::memcmp(original_master_before.data(), call.original_master,
                         kMasterExtent) != 0))
            stop_isolation_failure("isolation_failure", call.site,
                                   "reconstructed execution modified the original master");
        ok = !g_stopped;
    } catch (const Eu4GlLiveFailure &) {
        stop_shadow(kind, call.site, eu4_gl_live_shadow_reason[0]
                    ? eu4_gl_live_shadow_reason : "reconstructed entry refused");
    } catch (...) {
        stop_shadow(kind, call.site, "unexpected reconstructed-entry failure");
    }
    eu4_gl_live_shadow_trap = false;
    g_shadow_phase = 0;
    if (graphics && !end_shadow_scope(saved)) {
        call.dispatch_failure = true;
        ok = false;
    }
    if (!ok) call.dispatch_failure = true;
    return ok;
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

}  // namespace

namespace {

std::int32_t g_index_count = 0;
std::uint32_t g_index_top = 0;
void *g_index_cache[256] = {};
Eu4GlLiveIndexState g_index_state;

void *original_for(int site) {
    return site >= 0 && site < static_cast<int>(g_sites.size()) ? g_sites[site].original : nullptr;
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


void finish_state_create(Call &call, void *o_result, bool blend,
                         const void *description, std::size_t descriptor_size) {
    if (description != nullptr && !eu4_live_range_readable(description, descriptor_size)) {
        stop_shadow("missing_harness_input", call.site, "state descriptor is unreadable");
        return;
    }
    if (description != nullptr && !call.input_null[0] &&
        (!eu4_live_range_readable(description, descriptor_size) ||
         std::memcmp(call.snapshot[0].data(), description, descriptor_size) != 0)) {
        stop_shadow("unsupported_observation", call.site,
                    "original modified the state descriptor");
        return;
    }
    if (description == nullptr && !call.input_null[0]) {
        stop_shadow("missing_harness_input", call.site, "state descriptor is unreadable");
        return;
    }
    const std::size_t extent = blend ? kBlendExtent : kDepthExtent;
    if (o_result != nullptr && description != nullptr) {
        const auto o_start = reinterpret_cast<uintptr_t>(o_result);
        const auto d_start = reinterpret_cast<uintptr_t>(description);
        if (o_start < d_start + descriptor_size && d_start < o_start + extent) {
            stop_shadow("unsupported_observation", call.site,
                        "original state object aliases its descriptor");
            return;
        }
    }
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        void *desc = call.input_null[0] ? nullptr : call.snapshot[0].data();
        if (blend)
            g_result = eu4_gl_live_create_blend_state(nullptr, desc);
        else
            g_result = eu4_gl_live_create_depth_stencil_state(nullptr, desc);
    }, false);
    if (g_stopped) return;
    if ((o_result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", o_result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, "state creation returned a different result");
        return;
    }
    if (o_result == nullptr) return;
    if (description != nullptr && !call.input_null[0] &&
        std::memcmp(call.snapshot[0].data(), description, descriptor_size) != 0) {
        stop_shadow("cpu_divergence", call.site,
                    "reconstructed state creation modified the descriptor");
        return;
    }
    if (g_result != nullptr && description != nullptr) {
        const auto g_start = reinterpret_cast<uintptr_t>(g_result);
        const auto d_start = reinterpret_cast<uintptr_t>(call.snapshot[0].data());
        if (g_start < d_start + descriptor_size && d_start < g_start + extent) {
            stop_shadow("cpu_divergence", call.site,
                        "reconstructed state object aliases its copied descriptor");
            return;
        }
    }
    const auto *o_header = static_cast<const uint8_t *>(o_result);
    const auto *g_header = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(o_result, extent)) {
        stop_shadow("unsupported_observation", call.site, "state result is unreadable");
        return;
    }
    auto skip = [&](std::size_t offset) {
        if (blend) {
            static constexpr std::uint8_t kUnwritten[] = {EU4_GFX_BLEND_STATE_UNWRITTEN};
            for (std::size_t value : kUnwritten)
                if (offset == value) return true;
            return false;
        }
        static constexpr std::uint8_t kUnwritten[] = {EU4_GFX_DEPTH_STATE_UNWRITTEN};
        for (std::size_t value : kUnwritten)
            if (offset == value) return true;
        return false;
    };
    for (std::size_t offset = 0; offset < extent; ++offset) {
        if (skip(offset)) continue;
        if (o_header[offset] != g_header[offset]) {
            record_issue_effect_bytes("state header", o_header + offset,
                                      g_header + offset, 1);
            stop_shadow("cpu_divergence", call.site,
                        "state header differs from the original");
            return;
        }
    }
    MappedObject *mapping = add_mapping(o_result, ObjectKind::State, g_result);
    mapping->last_o.assign(o_header, o_header + extent);
}

template <typename T>
void record_argument(Call &call, std::size_t index, T value) {
    if (index >= 6) return;
    if constexpr (std::is_pointer_v<T>) {
        call.args[index] = static_cast<uint64_t>(reinterpret_cast<uintptr_t>(value));
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Pointer);
    } else if constexpr (std::is_floating_point_v<T>) {
        if constexpr (sizeof(T) == 4) {
            std::uint32_t bits = 0;
            std::memcpy(&bits, &value, sizeof bits);
            call.args[index] = bits;
        } else if constexpr (sizeof(T) == 8) {
            std::uint64_t bits = 0;
            std::memcpy(&bits, &value, sizeof bits);
            call.args[index] = bits;
        }
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Float);
    } else if constexpr (std::is_signed_v<T>) {
        call.args[index] = static_cast<uint64_t>(static_cast<int64_t>(value));
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Signed);
    } else {
        call.args[index] = static_cast<uint64_t>(value);
        call.argument_types[index] = static_cast<uint8_t>(ArgumentType::Unsigned);
    }
}

template <typename T>
uint64_t result_word(T value) {
    if constexpr (std::is_pointer_v<T>)
        return static_cast<uint64_t>(reinterpret_cast<uintptr_t>(value));
    else if constexpr (std::is_integral_v<T> || std::is_enum_v<T>)
        return static_cast<uint64_t>(value);
    else
        return 0;
}

template <typename Prepare, typename Finish, typename R, typename... Args>
R call_site(int site, uint64_t caller, Prepare prepare, Finish finish,
            R (*original)(Args...), Args... args) {
    const uint64_t thread = current_thread_id();
    if (!is_shadow_owner(thread)) {
        if (g_observer.incomplete != nullptr)
            g_observer.incomplete("shadow entry occurred on a non-owner thread");
        if constexpr (std::is_void_v<R>) {
            original(args...);
            return;
        } else {
            return original(args...);
        }
    }
    const bool stopped_top = g_stopped && g_shadow_call_depth == 0;
    const bool nested = !stopped_top &&
        (g_shadow_call_depth != 0 || g_shadow_phase != 0);
    const uint64_t parent = nested ? g_shadow_parent : 0;
    uint64_t invocation = 0;
    if (!admit_call(site, thread, caller, nested, parent, &invocation)) {
        if constexpr (std::is_void_v<R>) {
            original(args...);
            return;
        } else {
            return original(args...);
        }
    }
    if (stopped_top) {
        Call call;
        initialize_call(call, site, invocation, caller, false, thread);
        if constexpr (std::is_void_v<R>) {
            original(args...);
            notify_left(call);
            return;
        } else {
            R result = original(args...);
            notify_left(call);
            return result;
        }
    }
    if (nested) {
        Call call;
        const uint64_t previous_parent = g_shadow_parent;
        initialize_call(call, site, invocation, caller, true, thread);
        g_shadow_parent = call.invocation;
        if constexpr (std::is_void_v<R>) {
            original(args...);
            g_shadow_parent = previous_parent;
            report_outcome(call, EU4_GL_SHADOW_OUTCOME_NESTED);
            notify_left(call);
            return;
        } else {
            R result = original(args...);
            g_shadow_parent = previous_parent;
            report_outcome(call, EU4_GL_SHADOW_OUTCOME_NESTED);
            notify_left(call);
            return result;
        }
    }
    Call call;
    initialize_call(call, site, invocation, caller, false, thread);
    g_current_caller_rva = caller;
    g_shadow_parent = call.invocation;
    g_active_call = &call;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    {
        std::size_t index = 0;
        (record_argument(call, index++, args), ...);
    }
    ++g_shadow_call_depth;
    g_shadow_phase = 1;
    const bool prepared = prepare(call);
    const bool preparation_failed = !prepared || g_stopped;
    if (preparation_failed) {
        if (!g_stopped)
            stop_shadow("missing_harness_input", site,
                        "reconstructed preparation refused");
        report_preparation(call);
    }
    if constexpr (std::is_void_v<R>) {
        original(args...);
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        if (!preparation_failed && prepared && !g_stopped) finish(call);
        if (call.dispatched) report_dispatch(call);
        else if (!call.outcome_reported) report_preparation(call);
        g_active_call = nullptr;
        notify_left(call);
        return;
    } else {
        R result = original(args...);
        call.return_value = result_word(result);
        call.has_return = true;
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        if (!preparation_failed && prepared && !g_stopped) finish(call, result);
        if (call.dispatched) report_dispatch(call);
        else if (!call.outcome_reported) report_preparation(call);
        g_active_call = nullptr;
        notify_left(call);
        return result;
    }
}

void finish_master(Call &call) {
    if (call.original_master != nullptr) {
        const auto *o_master = static_cast<const uint8_t *>(call.original_master);
        compare_master(o_master, "engine master differs from the original");
    }
}

// ---- state setters -------------------------------------------------------
bool prepare_state_setter(Call &call, void **handle, const void *state, uint32_t field,
                          std::size_t size) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "state-setter handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "engine master is unreadable");
        return false;
    }
    snapshot_master_input(call, 1, o_master);
    if (!sync_master(call, o_master)) {
        stop_shadow("missing_harness_input", call.site, "engine master is unreadable");
        return false;
    }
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

template <typename Body>
void finish_state_setter(Call &call, Body body) {
    run_reconstructed(call, "candidate_refusal", body);
    if (!g_stopped) finish_master(call);
}

// ---- state creation ------------------------------------------------------
bool prepare_blend_create(Call &call, const void *description) {
    call.input_null[0] = description == nullptr;
    if (description != nullptr && eu4_live_range_readable(description, 0x24))
        snapshot_bytes(call, 0, description, 0x24);
    else if (description != nullptr) {
        stop_shadow("missing_harness_input", call.site, "blend descriptor is unreadable");
        return false;
    }
    return true;
}

bool prepare_depth_create(Call &call, const void *description) {
    call.input_null[0] = description == nullptr;
    if (description != nullptr && eu4_live_range_readable(description, 0x28))
        snapshot_bytes(call, 0, description, 0x28);
    else if (description != nullptr) {
        stop_shadow("missing_harness_input", call.site, "depth descriptor is unreadable");
        return false;
    }
    return true;
}

void finish_blend_create(Call &call, void *result, const void *description) {
    finish_state_create(call, result, true, description, 0x24);
}

void finish_depth_create(Call &call, void *result, const void *description) {
    finish_state_create(call, result, false, description, 0x28);
}

// ---- shader --------------------------------------------------------------
bool prepare_set_shader(Call &call, void **handle, void *shader) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "shader handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (shader != nullptr) {
        MappedObject *mapping = find_mapping(shader);
        if (mapping == nullptr || mapping->kind != ObjectKind::Shader) {
            if (eu4_live_range_readable(shader, kShaderExtent))
                snapshot_bytes(call, 1, shader, kShaderExtent);
            stop_shadow("missing_producer", call.site,
                        "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
            return false;
        }
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "engine master is unreadable");
        return false;
    }
    void *old_shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (old_shader != nullptr && old_shader != shader &&
        (call.missing_fields & 1u) != 0) {
        if (eu4_live_range_readable(old_shader, kShaderExtent))
            snapshot_bytes(call, 2, old_shader, kShaderExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
    if (old_shader != nullptr) {
        MappedObject *old_mapping = find_mapping(old_shader);
        if (old_mapping != nullptr &&
            !sync_shader_inputs(*old_mapping, old_shader)) {
            stop_shadow("unsupported_observation", call.site,
                        "old shader inputs are unreadable");
            return false;
        }
    }
    reset_master_ptr();
    return true;
}

void finish_set_shader(Call &call) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_shader(&g_shadow_master,
                               static_cast<void *>(call.shadow_objects[0]));
    });
    if (!g_stopped) finish_master(call);
}

bool prepare_link_shader(Call &call, void *shader) {
    if (shader == nullptr) return true;
    MappedObject *mapping = find_mapping(shader);
    if (mapping == nullptr || mapping->kind != ObjectKind::Shader) {
        if (eu4_live_range_readable(shader, kShaderExtent))
            snapshot_bytes(call, 1, shader, kShaderExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
        return false;
    }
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

void finish_link_shader(Call &call, int result, void *shader) {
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
    const auto *o_header = static_cast<const uint8_t *>(shader);
    const auto *g_header = static_cast<const uint8_t *>(call.shadow_objects[0]);
    for (std::size_t offset = kGfxShaderOrdinaryLocationOffset;
         offset < kGfxShaderHeaderSize; ++offset) {
        if (o_header[offset] != g_header[offset]) {
            char reason[128] = {};
            std::snprintf(reason, sizeof reason, "shader location/binding differs at +0x%zx",
                          offset);
            record_issue_effect_bytes("shader location/binding", o_header + offset,
                                      g_header + offset, 1);
            stop_shadow("cpu_divergence", call.site, reason);
            return;
        }
    }
    MappedObject *mapping = find_mapping(shader);
    if (mapping != nullptr) commit_object_o(*mapping, shader, kShaderExtent);
}

bool prepare_destroy_shader(Call &call, void *shader) {
    if (shader == nullptr) return true;
    MappedObject *mapping = find_mapping(shader);
    if (mapping == nullptr || mapping->kind != ObjectKind::Shader) {
        if (eu4_live_range_readable(shader, kShaderExtent))
            snapshot_bytes(call, 1, shader, kShaderExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void finish_destroy_shader(Call &call, void *result, void *shader) {
    (void)result;
    void *shadow = call.shadow_objects[0];
    MappedObject *mapping = shader != nullptr ? find_mapping(shader) : nullptr;
    if (mapping != nullptr) mapping->shader_attributes = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_destroy_shader(shadow);
    });
    if (!g_stopped && shader != nullptr) release_mapping(shader, false);
}

// ---- texture -------------------------------------------------------------
bool prepare_initialize_texture(Call &call, void *header, const void *description,
                                const void *images, uint32_t count) {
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

bool compare_initialize_header(const uint8_t *o, const uint8_t *g) {
    if ((load_u32(o, 4) != 0) != (load_u32(g, 4) != 0)) return false;
    for (std::size_t offset : {std::size_t{0x18}, std::size_t{0x19}, std::size_t{0x1a}})
        if (o[offset] != g[offset]) return false;
    return std::memcmp(o + 0x1c, g + 0x1c, 12) == 0 &&
           std::memcmp(o + 0x28, g + 0x28, 16) == 0 &&
           std::memcmp(o + 0x38, g + 0x38, 8) == 0 &&
           std::memcmp(o + 0x40, g + 0x40, 4) == 0;
}

bool compare_render_target_header(const uint8_t *o, const uint8_t *g,
                                  bool has_depth, bool multisample) {
    if ((load_u32(o, 4) != 0) != (load_u32(g, 4) != 0) ||
        (load_u32(o, 8) != 0) != (load_u32(g, 8) != 0) ||
        (load_u32(o, 0xc) != 0) != (load_u32(g, 0xc) != 0) ||
        (has_depth && ((load_u32(o, 0x10) != 0) != (load_u32(g, 0x10) != 0))) ||
        (multisample && ((load_u32(o, 0x14) != 0) != (load_u32(g, 0x14) != 0))) ||
        ((load_u32(o, 8) == load_u32(o, 0xc)) != (load_u32(g, 8) == load_u32(g, 0xc))))
        return false;
    return std::memcmp(o + 0x18, g + 0x18, 4) == 0 &&
           std::memcmp(o + 0x28, g + 0x28, 16) == 0 &&
           std::memcmp(o + 0x40, g + 0x40, 4) == 0;
}

void finish_initialize_texture(Call &call, void *result, void *header, uint32_t count) {
    (void)result;
    void *shadow = call.shadow_objects[0];
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_initialize_texture(nullptr, shadow,
            call.snapshot[0].data(), call.snapshot[1].data(), count);
    });
    if (g_stopped) return;
    const auto *o_header = static_cast<const uint8_t *>(header);
    const auto *g_header = static_cast<const uint8_t *>(shadow);
    if (!compare_initialize_header(o_header, g_header)) {
        record_issue_effect("texture header", "original texture header",
                            "candidate texture header");
        stop_shadow("cpu_divergence", call.site,
                    "initialized texture header differs from the original");
        return;
    }
    if (!compare_initialized_textures(call, o_header, g_header,
                                       call.snapshot[1].data(), count))
        return;
    MappedObject *old = find_mapping(header);
    if (old != nullptr && old->shadow == shadow) {
        old->last_o.assign(o_header, o_header + kTextureExtent);
        return;
    }
    MappedObject *mapping = add_mapping(header, ObjectKind::Texture, shadow);
    mapping->last_o.assign(o_header, o_header + kTextureExtent);
}

bool prepare_update_texture(Call &call, const void *data, std::int32_t width,
                            std::int32_t height, void *header) {
    if (header == nullptr) return true;
    if (!eu4_live_range_readable(header, kTextureExtent)) {
        stop_shadow("missing_harness_input", call.site, "texture header is unreadable");
        return false;
    }
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr || !texture_kind(mapping->kind)) {
        snapshot_bytes(call, 1, header, kTextureExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer texture initialization (_GfxInitializeTexture)");
        return false;
    }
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

void finish_update_texture(Call &call, void *result, const void *data, std::int32_t width,
                           std::int32_t height, void *header) {
    (void)result;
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

bool prepare_clear_texture(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr || !texture_kind(mapping->kind)) {
        if (eu4_live_range_readable(header, kTextureExtent))
            snapshot_bytes(call, 1, header, kTextureExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer texture initialization (_GfxInitializeTexture)");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void finish_clear_texture(Call &call, void *result, void *header) {
    (void)result;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_clear_texture(call.shadow_objects[0]);
    });
    if (g_stopped || header == nullptr) return;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr) return;
    if (!compare_initialize_header(static_cast<const uint8_t *>(header),
                                   static_cast<const uint8_t *>(mapping->shadow))) {
        record_issue_effect("cleared texture header", "original cleared header",
                            "candidate cleared header");
        stop_shadow("cpu_divergence", call.site,
                    "cleared texture header differs from the original");
        return;
    }
    commit_object_o(*mapping, header, kTextureExtent);
    release_mapping(header, true);
}

bool prepare_create_render_target(Call &call, void *handle, uint32_t samples) {
    if (samples >= 2) {
        if (handle == nullptr || !eu4_live_range_readable(handle, kMasterExtent)) {
            stop_shadow("missing_harness_input", call.site, "render-target master is unreadable");
            return false;
        }
        if (!sync_master(call, handle)) {
            stop_shadow("cpu_divergence", call.site, "render-target master is unreadable");
            return false;
        }
    }
    return true;
}

void finish_create_render_target(Call &call, void *result, void *handle,
                                 uint32_t width, uint32_t height, uint32_t format,
                                 uint32_t depth_flag, uint32_t samples) {
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_create_render_target_texture(
            samples >= 2 && !g_master.empty() ? g_master.data() : handle,
            width, height, format, depth_flag, samples);
    });
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        stop_shadow("cpu_divergence", call.site, "render-target creation result differs");
        return;
    }
    if (result == nullptr) return;
    const auto *o_header = static_cast<const uint8_t *>(result);
    const auto *g_header = static_cast<const uint8_t *>(g_result);
    if (!compare_render_target_header(o_header, g_header, depth_flag != 0, samples >= 2)) {
        record_issue_effect("render-target header", "original render-target header",
                            "candidate render-target header");
        stop_shadow("cpu_divergence", call.site,
                    "render-target header differs from the original");
        return;
    }
    MappedObject *mapping = add_mapping(result, ObjectKind::Target, g_result);
    mapping->last_o.assign(static_cast<const uint8_t *>(result),
                           static_cast<const uint8_t *>(result) + kTextureExtent);
}

bool prepare_set_render_target(Call &call, void *handle, void *target) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "render-target handle is unreadable");
        return false;
    }
    void *o_master = load_pointer(handle, 0);
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site,
                    "render-target master is unreadable");
        return false;
    }
    snapshot_master_input(call, 2, o_master);
    if (target != nullptr) {
        MappedObject *mapping = find_mapping(target);
        if (mapping == nullptr ||
            (mapping->kind != ObjectKind::Target && mapping->kind != ObjectKind::Texture)) {
            if (eu4_live_range_readable(target, kTextureExtent))
                snapshot_bytes(call, 1, target, kTextureExtent);
            stop_shadow("missing_producer", call.site,
                        "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
            return false;
        }
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "render-target master is unreadable");
        return false;
    }
    if (target == nullptr && !require_shadow_drawable(call)) return false;
    reset_master_ptr();
    return true;
}

void finish_set_render_target(Call &call, void *result, void *target) {
    (void)result; (void)target;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_render_target(&g_shadow_master, call.shadow_objects[0]);
    });
    if (!g_stopped) finish_master(call);
}

bool prepare_clear(Call &call, void *handle, uint32_t flags, const float *color) {
    (void)flags;
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "clear handle is unreadable");
        return false;
    }
    void *o_master = load_pointer(handle, 0);
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (color != nullptr) {
        if (!eu4_live_range_readable(color, 4u * sizeof(float))) {
            stop_shadow("missing_harness_input", call.site, "clear colour is unreadable");
            return false;
        }
        snapshot_bytes(call, 0, color, 4u * sizeof(float));
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "clear master is unreadable");
        return false;
    }
    if (load_pointer(g_master.data(), kGfxDrawTargetOffset) == nullptr &&
        !require_shadow_drawable(call))
        return false;
    reset_master_ptr();
    return true;
}

void finish_clear(Call &call, void *result, uint32_t flags) {
    (void)result;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_clear(&g_shadow_master, flags,
            call.snapshot[0].empty() ? nullptr
                : reinterpret_cast<const float *>(call.snapshot[0].data()));
    });
    if (!g_stopped) finish_master(call);
}

// ---- textures binding ----------------------------------------------------
bool prepare_set_textures(Call &call, void **handle, uint32_t count, void *const *textures,
                          uint32_t flags, uint32_t base_unit, void *const *samplers) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "texture handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "texture master is unreadable");
        return false;
    }
    snapshot_master_input(call, 3, o_master);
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
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "texture master is unreadable");
        return false;
    }
    if ((call.missing_fields & (1u << 5)) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer fallback texture initialization");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_set_textures(Call &call, void *result, uint32_t count,
                         void *const *textures, uint32_t flags, uint32_t base_unit,
                         void *const *samplers) {
    (void)result;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_textures(&g_shadow_master, count,
            call.object_array[0].empty() ? nullptr
                : const_cast<void *const *>(call.object_array[0].data()),
            flags, base_unit,
            call.object_array[1].empty() ? nullptr
                : const_cast<void *const *>(call.object_array[1].data()));
    });
    if (g_stopped) return;
    if ((flags & 3u) != 0 && count != 0) {
        void *fallback = call.original_master != nullptr
            ? load_pointer(call.original_master, kGfxMasterFallbackTextureOffset) : nullptr;
        for (uint32_t i = 0; i < count; ++i) {
            if (samplers == nullptr || samplers[i] == nullptr) continue;
            void *texture = textures[i] != nullptr ? textures[i] : fallback;
            MappedObject *mapping = find_mapping(texture);
            MappedObject *sampler = find_mapping(samplers[i]);
            if (mapping == nullptr || !texture_kind(mapping->kind) ||
                sampler == nullptr || sampler->kind != ObjectKind::Sampler) continue;
            const uint32_t o_texture_sig = load_u32(texture, 0);
            const uint32_t o_sampler_sig = load_u32(samplers[i], 0);
            const uint32_t g_texture_sig = load_u32(mapping->shadow, 0);
            const uint32_t g_sampler_sig = load_u32(sampler->shadow, 0);
            if ((o_texture_sig != o_sampler_sig) !=
                (g_texture_sig != g_sampler_sig)) {
                record_issue_effect("texture cache transition", "original miss/hit",
                                    "candidate miss/hit");
                stop_shadow("cpu_divergence", call.site,
                            "texture cache transition differs from the original");
                return;
            }
        }
    }
    finish_master(call);
}

}  // namespace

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
    g_observer.drawable = reinterpret_cast<decltype(g_observer.drawable)>(
        resolve("eu4_gl_capture_shadow_drawable"));
    g_observer.incomplete = reinterpret_cast<decltype(g_observer.incomplete)>(
        resolve("eu4_gl_capture_shadow_incomplete"));
    if (!g_observer.started || !g_observer.entered || !g_observer.left ||
        !g_observer.outcome || !g_observer.issue || !g_observer.presented ||
        !g_observer.context || !g_observer.drawable || !g_observer.incomplete) {
        std::fprintf(stderr, "eu4_gl_shadow: observer shadow contract is unavailable\n");
        std::_Exit(3);
    }
    if (g_observer.started(eu4_gl_live_installed, eu4_gl_live_shadow_installed) != 0) {
        std::fprintf(stderr, "eu4_gl_shadow: observer refused shadow start\n");
        std::_Exit(3);
    }
}

namespace {

// ---- begin scene ---------------------------------------------------------
bool prepare_begin_scene(Call &call, void *o_master) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "begin-scene master is unreadable");
        return false;
    }
    snapshot_master_input(call, 1, o_master);
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "begin-scene master is unreadable");
        return false;
    }
    if ((call.missing_fields & (1u << 2)) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer blend-state creation");
        return false;
    }
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader != nullptr && (call.missing_fields & 1u) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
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

void finish_begin_scene(Call &call, int result) {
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
bool prepare_draw(Call &call, void **handle) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "draw handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "draw master is unreadable");
        return false;
    }
    snapshot_master_input(call, 3, o_master);
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "draw master is unreadable");
        return false;
    }
    const void *target = load_pointer(o_master, kGfxDrawTargetOffset);
    if (target != nullptr && (call.missing_fields & 2u) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
        return false;
    }
    if (target == nullptr && !require_shadow_drawable(call)) return false;
    if ((call.missing_fields & ((1u << 2) | (1u << 3) | (1u << 4))) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer state-object creation");
        return false;
    }
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader == nullptr) {
        reset_master_ptr();
        return true;
    }
    if (call.missing_fields & 1u) {
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
    MappedObject *shader_mapping = find_mapping(const_cast<void *>(shader));
    if (shader_mapping == nullptr ||
        !sync_shader_inputs(*shader_mapping, shader)) {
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

void finish_draw(Call &call, std::int32_t count_arg, std::int32_t first_arg) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_draw(&g_shadow_master, count_arg, first_arg);
    });
    if (!g_stopped) finish_master(call);
}

void finish_draw_indexed(Call &call, std::int32_t count_arg, std::int32_t base_vertex) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_draw_indexed(&g_shadow_master, count_arg, 0, base_vertex);
    });
    if (!g_stopped) finish_master(call);
}

// ---- vertex buffer binding and upload ------------------------------------
bool prepare_set_vertex_buffers(Call &call, void **handle, std::int32_t count,
                                void *const *buffers, std::uint32_t first_slot,
                                const std::uint32_t *offsets, const std::uint32_t *strides) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "vertex-binding handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "vertex-binding master is unreadable");
        return false;
    }
    snapshot_master_input(call, 3, o_master);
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
        MappedObject *mapping = find_mapping(buffer);
        if (mapping == nullptr || mapping->kind != ObjectKind::VertexBuffer) {
            snapshot_bytes(call, 2, buffer, kVertexExtent);
            stop_shadow("missing_producer", call.site,
                        "missing producer vertex-buffer creation (_GfxCreateVertexBuffer)");
            return false;
        }
        call.object_array[0][i] = mapping->shadow;
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "vertex-binding master is unreadable");
        return false;
    }
    if (call.missing_fields & 1u) {
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_set_vertex_buffers(Call &call, std::int32_t count, std::uint32_t first_slot) {
    const auto n = static_cast<std::uint32_t>(count);
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_vertex_buffers(&g_shadow_master, count,
            n == 0 ? nullptr : call.object_array[0].data(), first_slot,
            call.snapshot[0].empty() ? nullptr
                : reinterpret_cast<const std::uint32_t *>(call.snapshot[0].data()),
            call.snapshot[1].empty() ? nullptr
                : reinterpret_cast<const std::uint32_t *>(call.snapshot[1].data()));
    });
    if (!g_stopped) finish_master(call);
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


bool prepare_update_vertex_buffer(Call &call, void **handle, const void *buffer,
                                  const void *data, std::int32_t count_arg,
                                  std::uint32_t offset, std::int32_t mode) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "vertex-upload handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "vertex-upload master is unreadable");
        return false;
    }
    snapshot_master_input(call, 3, o_master);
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
    const std::int32_t stride = *reinterpret_cast<const std::int32_t *>(buffer);
    const std::int32_t fallback = *reinterpret_cast<const std::int32_t *>(
        static_cast<const uint8_t *>(buffer) + 4);
    const std::int32_t elements = count_arg < 1 ? fallback : count_arg;
    const std::uint64_t bytes = stride > 0 && elements > 0
        ? static_cast<std::uint64_t>(stride) * static_cast<std::uint64_t>(elements) : 0;
    if (bytes > SIZE_MAX || (bytes != 0 &&
        (data == nullptr || !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))))) {
        stop_shadow("missing_harness_input", call.site, "vertex payload is unreadable");
        return false;
    }
    if (bytes != 0) snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "vertex-upload master is unreadable");
        return false;
    }
    if (call.missing_fields & 1u) {
        stop_shadow("missing_producer", call.site,
                    "missing producer current shader creation");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_update_vertex_buffer(Call &call, const void *buffer, const void *data,
                                 std::int32_t count_arg, std::uint32_t offset,
                                 std::int32_t mode) {
    if (buffer == nullptr || load_u32(buffer, kGfxVertexBufferIdentityOffset) == 0) return;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_update_vertex_buffer(&g_shadow_master,
            call.shadow_objects[0],
            call.snapshot[0].empty() ? data : call.snapshot[0].data(),
            count_arg, offset, mode);
    });
    if (!g_stopped) {
        MappedObject *mapping = find_mapping(const_cast<void *>(buffer));
        const std::int32_t stride = *reinterpret_cast<const std::int32_t *>(buffer);
        const std::int32_t fallback = *reinterpret_cast<const std::int32_t *>(
            static_cast<const uint8_t *>(buffer) + 4);
        const std::int32_t elements = count_arg < 1 ? fallback : count_arg;
        const std::size_t bytes = stride > 0 && elements > 0
            ? static_cast<std::size_t>(stride) * static_cast<std::size_t>(elements) : 0;
        if (mapping != nullptr)
            compare_buffer_contents(call, GL_ARRAY_BUFFER, buffer, mapping->shadow,
                                    kGfxVertexBufferIdentityOffset, bytes != 0,
                                    mode == 0 ? 0u : offset, mode == 0 ? bytes : bytes);
        if (!g_stopped && mapping != nullptr)
            commit_object_o(*mapping, buffer, kGfxVertexBufferHeaderSize);
        if (!g_stopped) finish_master(call);
    }
}

// ---- index buffers -------------------------------------------------------
bool prepare_create_index_buffer(Call &call, const void *data, std::uint32_t count) {
    const std::uint64_t bytes = static_cast<std::uint64_t>(count) * 2u;
    if (bytes > SIZE_MAX ||
        (data != nullptr && bytes != 0 &&
         !eu4_live_range_readable(data, static_cast<std::size_t>(bytes)))) {
        stop_shadow("missing_harness_input", call.site, "index payload is unreadable");
        return false;
    }
    if (data != nullptr && bytes != 0)
        snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    return true;
}

void finish_create_index_buffer(Call &call, void *result, const void *data,
                                std::uint32_t count) {
    eu4_gl_live_index_state = &g_index_state;
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        MappedObject *previous = find_mapping(result);
        if (previous != nullptr && previous->kind == ObjectKind::IndexBuffer) {
            const uint32_t old_name = load_u32(previous->shadow, 4);
            if (old_name != 0) glDeleteBuffers(1, &old_name);
            if (g_index_state.top != nullptr && g_index_state.cache != nullptr &&
                *g_index_state.top < g_index_state.capacity)
                g_index_state.cache[(*g_index_state.top)++] = previous->shadow;
            remove_mapping(result);
        }
        g_result = eu4_gl_live_create_index_buffer(nullptr,
            call.snapshot[0].empty() ? nullptr : call.snapshot[0].data(), count);
    });
    eu4_gl_live_index_state = nullptr;
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        stop_shadow("cpu_divergence", call.site, "index-buffer creation returned a different identity");
        return;
    }
    if (result == nullptr) return;
    if (load_u32(result, 0) != load_u32(g_result, 0) ||
        (load_u32(result, 4) == 0) != (load_u32(g_result, 4) == 0)) {
        record_issue_effect("index buffer header", "original header", "candidate header");
        stop_shadow("cpu_divergence", call.site, "index-buffer header differs from the original");
        return;
    }
    if (!compare_buffer_contents(call, GL_ELEMENT_ARRAY_BUFFER, result, g_result, 4,
                                 data != nullptr && count != 0, 0,
                                 static_cast<std::size_t>(count) * 2u))
        return;
    MappedObject *mapping = add_mapping(result, ObjectKind::IndexBuffer, g_result);
    mapping->last_o.assign(static_cast<const uint8_t *>(result),
                           static_cast<const uint8_t *>(result) + kIndexExtent);
}

bool prepare_update_index_buffer(Call &call, void *handle, void *buffer, const void *data,
                                 std::int32_t count_arg) {
    (void)handle;
    if (buffer == nullptr) return true;
    if (!seed_buffer_header(call, buffer, ObjectKind::IndexBuffer,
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
    if (bytes > SIZE_MAX || data == nullptr ||
        !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))) {
        stop_shadow("missing_harness_input", call.site, "index payload is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    return true;
}

void finish_update_index_buffer(Call &call, void *buffer, const void *data,
                                std::int32_t count_arg) {
    if (buffer == nullptr) return;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_update_index_buffer(nullptr, call.shadow_objects[0],
            call.snapshot[0].data(), count_arg);
    });
    if (g_stopped) return;
    MappedObject *mapping = find_mapping(buffer);
    if (mapping == nullptr) return;
    const std::int32_t fallback = *reinterpret_cast<const std::int32_t *>(buffer);
    const std::int32_t elements = count_arg < 1 ? fallback : count_arg;
    if (elements <= 0 ||
        !compare_buffer_contents(call, GL_ELEMENT_ARRAY_BUFFER, buffer,
                                 mapping->shadow, 4, true, 0,
                                 static_cast<std::size_t>(elements) * 2u))
        return;
    commit_object_o(*mapping, buffer, kIndexExtent);
}

bool prepare_set_index_buffer(Call &call, void *handle, void *buffer) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "index-binding handle is unreadable");
        return false;
    }
    void *o_master = load_pointer(handle, 0);
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "index-binding master is unreadable");
        return false;
    }
    snapshot_master_input(call, 2, o_master);
    if (buffer != nullptr) {
        MappedObject *mapping = find_mapping(buffer);
        if (mapping == nullptr || mapping->kind != ObjectKind::IndexBuffer) {
            if (eu4_live_range_readable(buffer, kIndexExtent))
                snapshot_bytes(call, 1, buffer, kIndexExtent);
            stop_shadow("missing_producer", call.site,
                        "missing producer index-buffer creation (_GfxCreateIndexBuffer)");
            return false;
        }
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "index-binding master is unreadable");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_set_index_buffer(Call &call) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_index_buffer(&g_shadow_master, call.shadow_objects[0]);
    });
    if (!g_stopped) finish_master(call);
}

// ---- resolve -------------------------------------------------------------
bool prepare_resolve(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr || !texture_kind(mapping->kind)) {
        if (eu4_live_range_readable(header, kTextureExtent))
            snapshot_bytes(call, 0, header, kTextureExtent);
        stop_shadow("missing_producer", call.site,
                    "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    if (!require_shadow_drawable(call)) return false;
    return true;
}

void finish_resolve(Call &call) {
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
bool prepare_present(Call &call, void *o_master) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "present master is unreadable");
        return false;
    }
    snapshot_master_input(call, 0, o_master);
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "present master is unreadable");
        return false;
    }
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

void finish_present(Call &call, int result) {
    (void)result;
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

}  // namespace

using namespace eu4::re::gfx;

extern "C" void *eu4_gl_shadow_create_depth_stencil_state(void *handle, const void *description) {
    (void)handle;
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_DEPTH_STATE));
    return call_site(SITE_DEPTH_STATE, caller,
        [&](Call &c) { return prepare_depth_create(c, description); },
        [&](Call &c, void *r) { finish_depth_create(c, r, description); },
        original, handle, description);
}

extern "C" void *eu4_gl_shadow_create_blend_state(void *handle, const void *description) {
    (void)handle;
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_BLEND_STATE));
    return call_site(SITE_BLEND_STATE, caller,
        [&](Call &c) { return prepare_blend_create(c, description); },
        [&](Call &c, void *r) { finish_blend_create(c, r, description); },
        original, handle, description);
}

extern "C" void eu4_gl_shadow_set_depth_state(void **handle, const void *state) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, const void *)>(
        original_for(SITE_SET_DEPTH_STATE));
    call_site(SITE_SET_DEPTH_STATE, caller,
        [&](Call &c) { return prepare_state_setter(c, handle, state, 0x88, kDepthExtent); },
        [&](Call &c) {
            finish_state_setter(c, [&](Call &) {
                eu4_gl_live_set_depth_state(&g_shadow_master, c.shadow_objects[0]);
            });
        }, original, handle, state);
}

extern "C" void eu4_gl_shadow_set_blend_state(void *handle, void *state) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_SET_BLEND_STATE));
    call_site(SITE_SET_BLEND_STATE, caller,
        [&](Call &c) { return prepare_state_setter(c, static_cast<void **>(handle), state,
                                                   0x80, kBlendExtent); },
        [&](Call &c) {
            finish_state_setter(c, [&](Call &) {
                eu4_gl_live_set_blend_state(&g_shadow_master, c.shadow_objects[0]);
            });
        }, original, handle, state);
}

extern "C" void eu4_gl_shadow_set_rasterizer_state(void *handle, void *state) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_SET_RASTERIZER_STATE));
    call_site(SITE_SET_RASTERIZER_STATE, caller,
        [&](Call &c) { return prepare_state_setter(c, static_cast<void **>(handle), state,
                                                   0x90, kRasterExtent); },
        [&](Call &c) {
            finish_state_setter(c, [&](Call &) {
                eu4_gl_live_set_rasterizer_state(&g_shadow_master, c.shadow_objects[0]);
            });
        }, original, handle, state);
}

extern "C" void eu4_gl_shadow_set_shader(void **handle, void *shader) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, void *)>(
        original_for(SITE_SHADER));
    call_site(SITE_SHADER, caller,
        [&](Call &c) { return prepare_set_shader(c, handle, shader); },
        [&](Call &c) { finish_set_shader(c); },
        original, handle, shader);
}

extern "C" void eu4_gl_shadow_set_textures(void **handle, std::uint32_t count,
                                           void *const *textures, std::uint32_t flags,
                                           std::uint32_t base_unit, void *const *samplers) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::uint32_t, void *const *,
                                             std::uint32_t, std::uint32_t, void *const *)>(
        original_for(SITE_SET_TEXTURES));
    call_site(SITE_SET_TEXTURES, caller,
        [&](Call &c) { return prepare_set_textures(c, handle, count, textures, flags,
                                                   base_unit, samplers); },
        [&](Call &c) { finish_set_textures(c, nullptr, count, textures, flags,
                                                   base_unit, samplers); },
        original, handle, count, textures, flags, base_unit, samplers);
}

extern "C" void eu4_gl_shadow_draw(void **handle, std::int32_t count_arg,
                                   std::int32_t first_arg) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::int32_t, std::int32_t)>(
        original_for(SITE_DRAW));
    call_site(SITE_DRAW, caller,
        [&](Call &c) { return prepare_draw(c, handle); },
        [&](Call &c) { finish_draw(c, count_arg, first_arg); },
        original, handle, count_arg, first_arg);
}

extern "C" void eu4_gl_shadow_draw_indexed(void **handle, std::int32_t count_arg,
                                           std::uint64_t ignored, std::int32_t base_vertex) {
    (void)ignored;
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::int32_t, std::uint64_t,
                                             std::int32_t)>(original_for(SITE_DRAW_INDEXED));
    call_site(SITE_DRAW_INDEXED, caller,
        [&](Call &c) { return prepare_draw(c, handle); },
        [&](Call &c) { finish_draw_indexed(c, count_arg, base_vertex); },
        original, handle, count_arg, ignored, base_vertex);
}

extern "C" void eu4_gl_shadow_set_vertex_buffers(void **handle, std::int32_t count,
                                                 void *const *buffers, std::uint32_t first_slot,
                                                 const std::uint32_t *offsets,
                                                 const std::uint32_t *strides) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::int32_t, void *const *,
                                             std::uint32_t, const std::uint32_t *,
                                             const std::uint32_t *)>(
        original_for(SITE_VERTEX_BUFFERS));
    call_site(SITE_VERTEX_BUFFERS, caller,
        [&](Call &c) { return prepare_set_vertex_buffers(c, handle, count, buffers,
                                                         first_slot, offsets, strides); },
        [&](Call &c) { finish_set_vertex_buffers(c, count, first_slot); },
        original, handle, count, buffers, first_slot, offsets, strides);
}

extern "C" void eu4_gl_shadow_update_vertex_buffer(void **handle, const void *buffer,
                                                   const void *data, std::int32_t count_arg,
                                                   std::uint32_t offset, std::int32_t mode) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, const void *, const void *,
                                             std::int32_t, std::uint32_t, std::int32_t)>(
        original_for(SITE_UPDATE_VERTEX_BUFFER));
    call_site(SITE_UPDATE_VERTEX_BUFFER, caller,
        [&](Call &c) { return prepare_update_vertex_buffer(c, handle, buffer, data,
                                                           count_arg, offset, mode); },
        [&](Call &c) { finish_update_vertex_buffer(c, buffer, data, count_arg,
                                                           offset, mode); },
        original, handle, buffer, data, count_arg, offset, mode);
}

extern "C" void *eu4_gl_shadow_create_index_buffer(void *handle, const void *data,
                                                   std::uint32_t count) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *, std::uint32_t)>(
        original_for(SITE_CREATE_INDEX_BUFFER));
    return call_site(SITE_CREATE_INDEX_BUFFER, caller,
        [&](Call &c) { return prepare_create_index_buffer(c, data, count); },
        [&](Call &c, void *r) { finish_create_index_buffer(c, r, data, count); },
        original, handle, data, count);
}

extern "C" void eu4_gl_shadow_update_index_buffer(void *handle, const void *buffer,
                                                  const void *data, std::int32_t count_arg) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, const void *, const void *,
                                             std::int32_t)>(
        original_for(SITE_UPDATE_INDEX_BUFFER));
    call_site(SITE_UPDATE_INDEX_BUFFER, caller,
        [&](Call &c) { return prepare_update_index_buffer(c, handle, const_cast<void *>(buffer),
                                                          data, count_arg); },
        [&](Call &c) { finish_update_index_buffer(c, const_cast<void *>(buffer),
                                                           data, count_arg); },
        original, handle, buffer, data, count_arg);
}

extern "C" void eu4_gl_shadow_destroy_shader(void *shader) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(original_for(SITE_DESTROY_SHADER));
    call_site(SITE_DESTROY_SHADER, caller,
        [&](Call &c) { return prepare_destroy_shader(c, shader); },
        [&](Call &c) { finish_destroy_shader(c, nullptr, shader); },
        original, shader);
}

extern "C" int eu4_gl_shadow_begin_scene(void *master) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *)>(original_for(SITE_BEGIN_SCENE));
    return call_site(SITE_BEGIN_SCENE, caller,
        [&](Call &c) { return prepare_begin_scene(c, master); },
        [&](Call &c, int r) { finish_begin_scene(c, r); },
        original, master);
}

extern "C" void eu4_gl_shadow_clear_texture(void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(original_for(SITE_CLEAR_TEXTURE));
    call_site(SITE_CLEAR_TEXTURE, caller,
        [&](Call &c) { return prepare_clear_texture(c, header); },
        [&](Call &c) { finish_clear_texture(c, nullptr, header); },
        original, header);
}

extern "C" void *eu4_gl_shadow_create_render_target_texture(void *handle, std::uint32_t width,
                                                            std::uint32_t height,
                                                            std::uint32_t format,
                                                            std::uint32_t depth_flag,
                                                            std::uint32_t samples) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, std::uint32_t, std::uint32_t,
                                               std::uint32_t, std::uint32_t, std::uint32_t)>(
        original_for(SITE_CREATE_RENDER_TARGET_TEXTURE));
    return call_site(SITE_CREATE_RENDER_TARGET_TEXTURE, caller,
        [&](Call &c) { return prepare_create_render_target(c, handle, samples); },
        [&](Call &c, void *r) { finish_create_render_target(c, r, handle, width, height,
                                                            format, depth_flag, samples); },
        original, handle, width, height, format, depth_flag, samples);
}

extern "C" void eu4_gl_shadow_set_render_target(void *handle, void *target) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_SET_RENDER_TARGET));
    call_site(SITE_SET_RENDER_TARGET, caller,
        [&](Call &c) { return prepare_set_render_target(c, handle, target); },
        [&](Call &c) { finish_set_render_target(c, nullptr, target); },
        original, handle, target);
}

extern "C" void eu4_gl_shadow_clear(void *handle, std::uint32_t flags, const float *color) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, std::uint32_t, const float *)>(
        original_for(SITE_CLEAR));
    call_site(SITE_CLEAR, caller,
        [&](Call &c) { return prepare_clear(c, handle, flags, color); },
        [&](Call &c) { finish_clear(c, nullptr, flags); },
        original, handle, flags, color);
}

extern "C" void eu4_gl_shadow_update_texture(void *handle, const void *data, std::int32_t width,
                                             std::int32_t height, void *unused, void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, const void *, std::int32_t,
                                             std::int32_t, void *, void *)>(
        original_for(SITE_UPDATE_TEXTURE));
    call_site(SITE_UPDATE_TEXTURE, caller,
        [&](Call &c) { return prepare_update_texture(c, data, width, height, header); },
        [&](Call &c) { finish_update_texture(c, nullptr, data, width, height, header); },
        original, handle, data, width, height, unused, header);
}

extern "C" void eu4_gl_shadow_set_index_buffer(void *handle, void *buffer) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_SET_INDEX_BUFFER));
    call_site(SITE_SET_INDEX_BUFFER, caller,
        [&](Call &c) { return prepare_set_index_buffer(c, handle, buffer); },
        [&](Call &c) { finish_set_index_buffer(c); },
        original, handle, buffer);
}

extern "C" void eu4_gl_shadow_resolve(void *handle, void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_RESOLVE));
    call_site(SITE_RESOLVE, caller,
        [&](Call &c) { return prepare_resolve(c, header); },
        [&](Call &c) { finish_resolve(c); },
        original, handle, header);
}

extern "C" int eu4_gl_shadow_present(void *master) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *)>(original_for(SITE_PRESENT));
    return call_site(SITE_PRESENT, caller,
        [&](Call &c) { return prepare_present(c, master); },
        [&](Call &c, int r) { finish_present(c, r); },
        original, master);
}


extern "C" int eu4_gl_shadow_link_shader(void *master, void *shader) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *, void *)>(
        original_for(SITE_LINK_SHADER));
    return call_site(SITE_LINK_SHADER, caller,
        [&](Call &c) { return prepare_link_shader(c, shader); },
        [&](Call &c, int r) { finish_link_shader(c, r, shader); },
        original, master, shader);
}

extern "C" void eu4_gl_shadow_initialize_texture(void *handle, void *header,
                                                 const void *description,
                                                 const void *images, std::uint32_t count) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *, const void *,
                                             const void *, std::uint32_t)>(
        original_for(SITE_INITIALIZE_TEXTURE));
    call_site(SITE_INITIALIZE_TEXTURE, caller,
        [&](Call &c) { return prepare_initialize_texture(c, header, description, images, count); },
        [&](Call &c) { finish_initialize_texture(c, nullptr, header, count); },
        original, handle, header, description, images, count);
}

namespace {

bool prepare_raster_create(Call &call, const void *description) {
    call.input_null[0] = description == nullptr;
    if (description != nullptr && eu4_live_range_readable(description, kGfxRasterDescriptorSize))
        snapshot_bytes(call, 0, description, kGfxRasterDescriptorSize);
    else if (description != nullptr) {
        stop_shadow("missing_harness_input", call.site, "rasterizer descriptor is unreadable");
        return false;
    }
    return true;
}

void finish_raster_create(Call &call, void *result, const void *description) {
    if (description != nullptr && !call.input_null[0] &&
        (!eu4_live_range_readable(description, kGfxRasterDescriptorSize) ||
         std::memcmp(call.snapshot[0].data(), description, kGfxRasterDescriptorSize) != 0)) {
        stop_shadow("unsupported_observation", call.site,
                    "original modified the rasterizer descriptor");
        return;
    }
    if (result != nullptr && description != nullptr) {
        const auto o_start = reinterpret_cast<uintptr_t>(result);
        const auto d_start = reinterpret_cast<uintptr_t>(description);
        if (o_start < d_start + kGfxRasterDescriptorSize && d_start < o_start + kRasterExtent) {
            stop_shadow("unsupported_observation", call.site,
                        "original rasterizer object aliases its descriptor");
            return;
        }
    }
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = gfx_create_rasterizer_state(
            call.input_null[0] ? nullptr : call.snapshot[0].data());
    }, false);
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, "rasterizer-state creation result differs");
        return;
    }
    if (result == nullptr) return;
    if (description != nullptr && !call.input_null[0] &&
        std::memcmp(call.snapshot[0].data(), description, kGfxRasterDescriptorSize) != 0) {
        stop_shadow("cpu_divergence", call.site,
                    "reconstructed rasterizer creation modified the descriptor");
        return;
    }
    if (g_result != nullptr && description != nullptr) {
        const auto g_start = reinterpret_cast<uintptr_t>(g_result);
        const auto d_start = reinterpret_cast<uintptr_t>(call.snapshot[0].data());
        if (g_start < d_start + kGfxRasterDescriptorSize &&
            d_start < g_start + kRasterExtent) {
            stop_shadow("cpu_divergence", call.site,
                        "reconstructed rasterizer object aliases its copied descriptor");
            return;
        }
    }
    const auto *o = static_cast<const uint8_t *>(result);
    const auto *g = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(result, kRasterExtent)) {
        stop_shadow("unsupported_observation", call.site, "rasterizer-state result is unreadable");
        return;
    }
    static constexpr std::uint8_t kRasterUnwritten[] = {EU4_GFX_RASTER_STATE_UNWRITTEN};
    for (std::size_t offset = 0; offset < kRasterExtent; ++offset) {
        bool skip = false;
        for (std::size_t value : kRasterUnwritten) if (offset == value) skip = true;
        if (skip) continue;
        if (o[offset] != g[offset]) {
            record_issue_effect_bytes("rasterizer-state header", o + offset,
                                      g + offset, 1);
            stop_shadow("cpu_divergence", call.site,
                        "rasterizer-state header differs from the original");
            return;
        }
    }
    MappedObject *mapping = add_mapping(result, ObjectKind::State, g_result);
    mapping->last_o.assign(o, o + kRasterExtent);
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

bool prepare_create_shader(Call &call) {
    (void)call;
    return true;
}

void finish_create_shader(Call &call, void *result) {
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_create_shader(nullptr);
    });
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, "shader creation result differs");
        return;
    }
    if (result == nullptr) return;
    const auto *o = static_cast<const uint8_t *>(result);
    const auto *g = static_cast<const uint8_t *>(g_result);
    if (load_u32(result, 0) == 0 || load_u32(g_result, 0) == 0 ||
        std::memcmp(o + 4, g + 4, 8) != 0) {
        record_issue_effect("header", "program/stage fields",
                            "different program/stage fields");
        stop_shadow("cpu_divergence", call.site, "shader creation header differs");
        return;
    }
    std::memset(static_cast<uint8_t *>(g_result) + 0x0c, 0, kShaderExtent - 0x0c);
    MappedObject *mapping = add_mapping(result, ObjectKind::Shader, g_result);
    mapping->shader_attributes = nullptr;
    mapping->last_o.assign(o, o + kShaderExtent);
}

bool prepare_add_shader(Call &call, void *shader, const char *source, bool vertex) {
    if (shader == nullptr) return true;
    MappedObject *mapping = find_mapping(shader);
    if (mapping == nullptr || mapping->kind != ObjectKind::Shader) {
        stop_shadow("missing_producer", call.site,
                    "missing producer shader creation (_GfxCreateShader)");
        return false;
    }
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
    const auto *o = static_cast<const uint8_t *>(shader);
    const std::size_t slot = vertex ? 4 : 8;
    if ((load_u32(o, slot) != 0) != (load_u32(shadow_shader, slot) != 0)) {
        record_issue_effect("stage slot", load_u32(o, slot) != 0 ? "present" : "absent",
                            load_u32(shadow_shader, slot) != 0 ? "present" : "absent");
        stop_shadow("cpu_divergence", call.site, "shader stage presence differs");
        return;
    }
    MappedObject *mapping = find_mapping(shader);
    if (mapping != nullptr) commit_object_o(*mapping, shader, kShaderExtent);
}

bool prepare_create_sampler(Call &call, void *master, const void *description) {
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "sampler master is unreadable");
        return false;
    }
    if (!sync_master(call, master)) {
        stop_shadow("cpu_divergence", call.site, "sampler master is unreadable");
        return false;
    }
    if (description == nullptr ||
        !eu4_live_range_readable(description, kGfxSamplerDescriptorSize)) {
        stop_shadow("missing_harness_input", call.site, "sampler descriptor is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, description, kGfxSamplerDescriptorSize);
    reset_master_ptr();
    return true;
}

void finish_create_sampler(Call &call, void *result) {
    const void *description = call.snapshot[0].data();
    if (call.original_master != nullptr && call.original_master_before.size() == kMasterExtent &&
        (!eu4_live_range_readable(call.original_master, kMasterExtent) ||
         std::memcmp(call.original_master_before.data(), call.original_master,
                     kMasterExtent) != 0)) {
        stop_shadow("unsupported_observation", call.site,
                    "original sampler creation modified the master");
        return;
    }
    if (description != nullptr &&
        (!eu4_live_range_readable(description, kGfxSamplerDescriptorSize) ||
         std::memcmp(call.snapshot[0].data(), description, kGfxSamplerDescriptorSize) != 0)) {
        stop_shadow("unsupported_observation", call.site,
                    "original sampler creation modified the descriptor");
        return;
    }
    if (result != nullptr) {
        const auto r = reinterpret_cast<uintptr_t>(result);
        if (description != nullptr) {
            const auto d = reinterpret_cast<uintptr_t>(description);
            if (r < d + kGfxSamplerDescriptorSize && d < r + kGfxSamplerHeaderSize) {
                stop_shadow("unsupported_observation", call.site,
                            "original sampler aliases its descriptor");
                return;
            }
        }
        if (call.original_master != nullptr) {
            const auto m = reinterpret_cast<uintptr_t>(call.original_master);
            if (r < m + kMasterExtent && m < r + kGfxSamplerHeaderSize) {
                stop_shadow("unsupported_observation", call.site,
                            "original sampler aliases the master");
                return;
            }
        }
    }
    const std::vector<uint8_t> master_before = g_master;
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_create_sampler(g_master.data(), call.snapshot[0].data());
    }, false);
    if (g_stopped) return;
    if (g_master != master_before) {
        stop_shadow("cpu_divergence", call.site,
                    "reconstructed sampler creation modified the master");
        return;
    }
    if ((result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, "sampler creation result differs");
        return;
    }
    if (result == nullptr) return;
    if (description != nullptr &&
        std::memcmp(call.snapshot[0].data(), description, kGfxSamplerDescriptorSize) != 0) {
        stop_shadow("cpu_divergence", call.site,
                    "reconstructed sampler creation modified the descriptor");
        return;
    }
    if (g_result != nullptr) {
        const auto g = reinterpret_cast<uintptr_t>(g_result);
        if (description != nullptr) {
            const auto d = reinterpret_cast<uintptr_t>(call.snapshot[0].data());
            if (g < d + kGfxSamplerDescriptorSize && d < g + kGfxSamplerHeaderSize) {
                stop_shadow("cpu_divergence", call.site,
                            "reconstructed sampler aliases its copied descriptor");
                return;
            }
        }
        const auto m = reinterpret_cast<uintptr_t>(g_master.data());
        if (g < m + kMasterExtent && m < g + kGfxSamplerHeaderSize) {
            stop_shadow("cpu_divergence", call.site,
                        "reconstructed sampler aliases the shadow master");
            return;
        }
    }
    const auto *o = static_cast<const uint8_t *>(result);
    const auto *g = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(result, kGfxSamplerHeaderSize)) {
        stop_shadow("unsupported_observation", call.site, "sampler result is unreadable");
        return;
    }
    for (std::size_t offset = 0; offset < kGfxSamplerHeaderSize; ++offset) {
        if (o[offset] != g[offset]) {
            record_issue_effect_bytes("sampler field", o + offset, g + offset, 1);
            stop_shadow("cpu_divergence", call.site, "sampler header differs");
            return;
        }
    }
    MappedObject *mapping = add_mapping(result, ObjectKind::Sampler, g_result);
    mapping->last_o.assign(o, o + kGfxSamplerHeaderSize);
}

bool prepare_create_vertex_buffer(Call &call, const void *data, std::uint32_t size,
                                  std::uint32_t stride) {
    const std::uint64_t bytes = static_cast<std::uint64_t>(size) * stride;
    if (bytes > SIZE_MAX || (bytes != 0 && data != nullptr &&
        !eu4_live_range_readable(data, static_cast<std::size_t>(bytes)))) {
        stop_shadow("missing_harness_input", call.site, "vertex buffer payload is unreadable");
        return false;
    }
    if (bytes != 0 && data != nullptr)
        snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    call.object_array[0].assign(1, nullptr);
    return true;
}

void finish_create_vertex_buffer(Call &call, void *result, const void *data,
                                 std::uint32_t size, std::uint32_t stride,
                                 std::uint32_t usage) {
    eu4_gl_live_vertex_count = &g_vertex_count;
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        g_result = eu4_gl_live_create_vertex_buffer(nullptr,
            call.snapshot[0].empty() ? data : call.snapshot[0].data(),
            size, stride, usage, nullptr);
    });
    eu4_gl_live_vertex_count = nullptr;
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        record_issue_effect("return", result == nullptr ? "null" : "object",
                            g_result == nullptr ? "null" : "object");
        stop_shadow("cpu_divergence", call.site, "vertex-buffer creation result differs");
        return;
    }
    if (result == nullptr) return;
    if (load_u32(result, 0) != load_u32(g_result, 0) ||
        load_u32(result, 4) != load_u32(g_result, 4) ||
        (load_u32(result, 8) != 0) != (load_u32(g_result, 8) != 0)) {
        record_issue_effect("vertex buffer header", "different", "different");
        stop_shadow("cpu_divergence", call.site, "vertex-buffer header differs");
        return;
    }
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

bool prepare_destroy_vertex_buffer(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr || mapping->kind != ObjectKind::VertexBuffer) {
        stop_shadow("unsupported_observation", call.site,
                    "vertex-buffer destruction has no mapped shadow object");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void finish_destroy_vertex_buffer(Call &call, void *header) {
    eu4_gl_live_vertex_count = &g_vertex_count;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_destroy_vertex_buffer(call.shadow_objects[0]);
    });
    eu4_gl_live_vertex_count = nullptr;
    if (!g_stopped && header != nullptr) release_mapping(header, false);
}

bool prepare_viewport(Call &call, void *master, const void *viewport) {
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "viewport master is unreadable");
        return false;
    }
    if (viewport == nullptr || !eu4_live_range_readable(viewport, 0x18)) {
        stop_shadow("missing_harness_input", call.site, "viewport rectangle is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, viewport, 0x18);
    if (!sync_master(call, master)) {
        stop_shadow("cpu_divergence", call.site, "viewport master is unreadable");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_viewport(Call &call) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_viewport(g_master.data(), call.snapshot[0].data());
    });
    if (!g_stopped) finish_master(call);
}

bool prepare_reset_context(Call &call, void *master, bool reset) {
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "reset master is unreadable");
        return false;
    }
    snapshot_master_input(call, 1, master);
    if (!sync_master(call, master)) {
        stop_shadow("cpu_divergence", call.site, "reset master is unreadable");
        return false;
    }
    if (!reset && (call.missing_fields & ((1u << 2) | (1u << 3) | (1u << 4))) != 0) {
        stop_shadow("missing_producer", call.site,
                    "missing producer state-object creation");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_on_reset_context(Call &call) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_on_reset_master_context(g_master.data());
    });
    if (!g_stopped) finish_master(call);
}

void finish_reset_context(Call &call, int result) {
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

bool prepare_shutdown(Call &call, void *master) {
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site, "shutdown master is unreadable");
        return false;
    }
    if (!sync_master(call, master)) {
        stop_shadow("cpu_divergence", call.site, "shutdown master is unreadable");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_shutdown(Call &call) {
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

}  // namespace

extern "C" void *eu4_gl_shadow_create_shader(void *handle) {
    (void)handle;
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *)>(original_for(SITE_CREATE_SHADER));
    return call_site(SITE_CREATE_SHADER, caller,
        [&](Call &c) { return prepare_create_shader(c); },
        [&](Call &c, void *r) { finish_create_shader(c, r); },
        original, handle);
}

extern "C" int eu4_gl_shadow_add_vertex_shader(void *unused, void *shader,
                                               const char *source) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *, void *, const char *)>(
        original_for(SITE_ADD_VERTEX_SHADER));
    return call_site(SITE_ADD_VERTEX_SHADER, caller,
        [&](Call &c) { return prepare_add_shader(c, shader, source, true); },
        [&](Call &c, int r) { finish_add_shader(c, r, shader, true); },
        original, unused, shader, source);
}

extern "C" int eu4_gl_shadow_add_pixel_shader(void *unused, void *shader,
                                              const char *source) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *, void *, const char *)>(
        original_for(SITE_ADD_PIXEL_SHADER));
    return call_site(SITE_ADD_PIXEL_SHADER, caller,
        [&](Call &c) { return prepare_add_shader(c, shader, source, false); },
        [&](Call &c, int r) { finish_add_shader(c, r, shader, false); },
        original, unused, shader, source);
}

extern "C" void *eu4_gl_shadow_create_sampler(void *master, const void *description) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_SAMPLER));
    return call_site(SITE_SAMPLER, caller,
        [&](Call &c) { return prepare_create_sampler(c, master, description); },
        [&](Call &c, void *r) { finish_create_sampler(c, r); },
        original, master, description);
}

extern "C" void *eu4_gl_shadow_create_vertex_buffer(void *handle, const void *data,
                                                    std::uint32_t size, std::uint32_t stride,
                                                    std::uint32_t usage, const char *name) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *, std::uint32_t,
                                               std::uint32_t, std::uint32_t,
                                               const char *)>(
        original_for(SITE_CREATE_VERTEX_BUFFER));
    return call_site(SITE_CREATE_VERTEX_BUFFER, caller,
        [&](Call &c) { return prepare_create_vertex_buffer(c, data, size, stride); },
        [&](Call &c, void *r) {
            finish_create_vertex_buffer(c, r, data, size, stride, usage);
        },
        original, handle, data, size, stride, usage, name);
}

extern "C" void eu4_gl_shadow_destroy_vertex_buffer(void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(
        original_for(SITE_DESTROY_VERTEX_BUFFER));
    call_site(SITE_DESTROY_VERTEX_BUFFER, caller,
        [&](Call &c) { return prepare_destroy_vertex_buffer(c, header); },
        [&](Call &c) { finish_destroy_vertex_buffer(c, header); },
        original, header);
}

extern "C" void *eu4_gl_shadow_create_rasterizer_state(void *handle,
                                                        const void *description) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_RASTER_STATE));
    return call_site(SITE_RASTER_STATE, caller,
        [&](Call &c) { return prepare_raster_create(c, description); },
        [&](Call &c, void *r) { finish_raster_create(c, r, description); },
        original, handle, description);
}

extern "C" void eu4_gl_shadow_set_viewport(void *master, const void *viewport) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, const void *)>(
        original_for(SITE_SET_VIEWPORT));
    call_site(SITE_SET_VIEWPORT, caller,
        [&](Call &c) { return prepare_viewport(c, master, viewport); },
        [&](Call &c) { finish_viewport(c); },
        original, master, viewport);
}

extern "C" void eu4_gl_shadow_on_reset_master_context(void *master) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(
        original_for(SITE_ON_RESET_MASTER_CONTEXT));
    call_site(SITE_ON_RESET_MASTER_CONTEXT, caller,
        [&](Call &c) { return prepare_reset_context(c, master, false); },
        [&](Call &c) { finish_on_reset_context(c); },
        original, master);
}

extern "C" int eu4_gl_shadow_reset(void *master) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *)>(original_for(SITE_RESET));
    return call_site(SITE_RESET, caller,
        [&](Call &c) { return prepare_reset_context(c, master, true); },
        [&](Call &c, int r) { finish_reset_context(c, r); },
        original, master);
}

constexpr std::size_t kBoundaryInputLimit = 16u << 20;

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

bool snapshot_boundary_master(Call &call, void **handle) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site,
                    "missing-boundary master handle is unreadable");
        return false;
    }
    void *master = load_pointer(handle, 0);
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent)) {
        stop_shadow("missing_harness_input", call.site,
                    "missing-boundary master is unreadable");
        return false;
    }
    snapshot_bytes(call, 0, master, kMasterExtent);
    return true;
}

extern "C" void eu4_gl_shadow_missing_destroy_index_buffer(void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(
        original_for(SITE_MISSING_DESTROY_INDEX_BUFFER));
    call_site(SITE_MISSING_DESTROY_INDEX_BUFFER, caller,
        [&](Call &c) {
            if (header == nullptr) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary index-buffer header is unavailable");
                return false;
            }
            return snapshot_boundary_input(c, 0, header, kIndexExtent,
                "missing-boundary index-buffer header is unreadable");
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxDestroyIndexBuffer");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxDestroyIndexBuffer");
        }, original, header);
}

extern "C" void eu4_gl_shadow_missing_generate_mipmaps(void *master, void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, void *)>(
        original_for(SITE_MISSING_GENERATE_MIPMAPS));
    call_site(SITE_MISSING_GENERATE_MIPMAPS, caller,
        [&](Call &c) {
            (void)master;
            if (header == nullptr) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary texture header is unavailable");
                return false;
            }
            return snapshot_boundary_input(c, 0, header, kTextureExtent,
                "missing-boundary texture header is unreadable");
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxGenerateMipMaps");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxGenerateMipMaps");
        }, original, master, header);
}

extern "C" void eu4_gl_shadow_missing_set_scissor(void *master, const void *rectangle) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, const void *)>(
        original_for(SITE_MISSING_SET_SCISSOR));
    call_site(SITE_MISSING_SET_SCISSOR, caller,
        [&](Call &c) {
            (void)master;
            if (rectangle == nullptr) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary scissor rectangle is unavailable");
                return false;
            }
            return snapshot_boundary_input(c, 0, rectangle, 8,
                "missing-boundary scissor rectangle is unreadable");
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxSetScissorRectangle");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxSetScissorRectangle");
        }, original, master, rectangle);
}

extern "C" void eu4_gl_shadow_missing_draw_indexed_instanced(
    void **handle, std::int32_t count_arg, std::int32_t instance_count) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::int32_t, std::int32_t)>(
        original_for(SITE_MISSING_DRAW_INDEXED_INSTANCED));
    call_site(SITE_MISSING_DRAW_INDEXED_INSTANCED, caller,
        [&](Call &c) {
            if (!snapshot_boundary_master(c, handle)) return false;
            void *master = c.snapshot[0].data();
            void *shader = master != nullptr
                ? load_pointer(master, kGfxDrawShaderOffset) : nullptr;
            if (shader != nullptr) {
                if (!snapshot_boundary_input(c, 1, shader, kShaderExtent,
                                             "missing-boundary shader header is unreadable"))
                    return false;
                const uint32_t attribute_count = load_u32(shader, kGfxShaderAttributeCountOffset);
                void *attributes = load_pointer(shader, kGfxShaderAttributeBaseOffset);
                if (attribute_count != 0) {
                    const std::uint64_t bytes =
                        static_cast<std::uint64_t>(attribute_count) * 0x28u;
                    if (bytes > kBoundaryInputLimit ||
                        !snapshot_boundary_input(c, 2, attributes,
                                                 static_cast<std::size_t>(bytes),
                                                 "missing-boundary shader attributes are unreadable"))
                        return false;
                }
            }
            return true;
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxDrawIndexedInstanced");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxDrawIndexedInstanced");
        }, original, handle, count_arg, instance_count);
}

extern "C" void eu4_gl_shadow_missing_draw_2d_lines(
    void **handle, std::int32_t count, const float *vertices, const float *color,
    float width) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, std::int32_t, const float *,
                                             const float *, float)>(
        original_for(SITE_MISSING_DRAW_2D_LINES));
    call_site(SITE_MISSING_DRAW_2D_LINES, caller,
        [&](Call &c) {
            if (!snapshot_boundary_master(c, handle)) return false;
            if (!snapshot_boundary_input(c, 1, color, 4u * sizeof(float),
                                         "missing-boundary line color is unreadable"))
                return false;
            void *master = c.snapshot[0].data();
            void *shader = master != nullptr
                ? load_pointer(master, kGfxDrawShaderOffset) : nullptr;
            if (shader != nullptr &&
                !snapshot_boundary_input(c, 3, shader, kShaderExtent,
                                         "missing-boundary shader header is unreadable"))
                return false;
            if (count > 0) {
                const std::uint64_t bytes =
                    static_cast<std::uint64_t>(count) * 2u * sizeof(float);
                if (bytes > kBoundaryInputLimit ||
                    !snapshot_boundary_input(c, 2, vertices,
                                             static_cast<std::size_t>(bytes),
                                             "missing-boundary line vertices are unreadable"))
                    return false;
            }
            return true;
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxDraw2dLines");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxDraw2dLines");
        }, original, handle, count, vertices, color, width);
}

extern "C" void eu4_gl_shadow_missing_update_vertex_buffer_multiple(
    void **handle, void *buffer, void *const *data, const std::int32_t *counts,
    std::int32_t range_count) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void **, void *, void *const *,
                                             const std::int32_t *, std::int32_t)>(
        original_for(SITE_MISSING_UPDATE_VERTEX_BUFFER_MULTIPLE));
    call_site(SITE_MISSING_UPDATE_VERTEX_BUFFER_MULTIPLE, caller,
        [&](Call &c) {
            if (buffer == nullptr ||
                !eu4_live_range_readable(buffer, kVertexExtent)) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary vertex-buffer header is unreadable");
                return false;
            }
            snapshot_bytes(c, 1, buffer, kVertexExtent);
            const std::uint32_t buffer_name = load_u32(buffer, 8);
            if (buffer_name == 0) return true;
            if (!snapshot_boundary_master(c, handle)) return false;
            if (range_count <= 0) return true;
            if (range_count > 65536) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary upload range count exceeds evidence limit");
                return false;
            }
            const std::size_t count_bytes =
                static_cast<std::size_t>(range_count) * sizeof(std::int32_t);
            if (counts == nullptr || !eu4_live_range_readable(counts, count_bytes)) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary upload counts are unreadable");
                return false;
            }
            snapshot_bytes(c, 2, counts, count_bytes);
            const std::size_t pointer_bytes =
                static_cast<std::size_t>(range_count) * sizeof(void *);
            if (data == nullptr || !eu4_live_range_readable(data, pointer_bytes)) {
                stop_shadow("missing_harness_input", c.site,
                            "missing-boundary upload pointers are unreadable");
                return false;
            }
            std::vector<uint8_t> combined(pointer_bytes);
            std::memcpy(combined.data(), data, pointer_bytes);
            std::int32_t stride = 0;
            std::memcpy(&stride, buffer, sizeof stride);
            for (std::int32_t i = 0; i < range_count; ++i) {
                const std::int32_t elem_count = counts[i];
                if (elem_count < 0) {
                    stop_shadow("missing_harness_input", c.site,
                                "missing-boundary upload count is negative");
                    return false;
                }
                const std::int64_t length64 =
                    static_cast<std::int64_t>(stride) * elem_count;
                if (length64 < 0) {
                    stop_shadow("missing_harness_input", c.site,
                                "missing-boundary upload length is negative");
                    return false;
                }
                const std::size_t length = static_cast<std::size_t>(length64);
                if (length == 0) continue;
                const void *source = data[i];
                if (source == nullptr || !eu4_live_range_readable(source, length) ||
                    combined.size() + length > kBoundaryInputLimit) {
                    stop_shadow("missing_harness_input", c.site,
                                "missing-boundary upload payload could not be retained");
                    return false;
                }
                const std::size_t start = combined.size();
                combined.resize(start + length);
                std::memcpy(combined.data() + start, source, length);
            }
            snapshot_bytes(c, 3, combined.data(), combined.size());
            return true;
        },
        [&](Call &c) {
            report_unimplemented(c);
            record_issue_effect("implementation", "reconstructed G function",
                                "missing callable boundary for _GfxUpdateVertexBufferMultiple");
            stop_shadow("missing_implementation", c.site,
                        "missing reconstructed implementation for _GfxUpdateVertexBufferMultiple");
        }, original, handle, buffer, data, counts, range_count);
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

extern "C" void eu4_gl_shadow_uncertain_update_texture_rectangle(void) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    uncertain_boundary(SITE_UNCERTAIN_UPDATE_TEXTURE_RECTANGLE, caller,
                       "uncertain shadow dependency _GfxUpdateTextureRectangle");
}

extern "C" void eu4_gl_shadow_uncertain_write_screenshot(void) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    uncertain_boundary(SITE_UNCERTAIN_WRITE_SCREENSHOT, caller,
                       "uncertain shadow dependency _GfxWriteScreenshot");
}

extern "C" void eu4_gl_shadow_uncertain_write_texture_as_tga(void) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    uncertain_boundary(SITE_UNCERTAIN_WRITE_TEXTURE_AS_TGA, caller,
                       "uncertain shadow dependency _GfxWriteTextureAsTGA");
}

extern "C" void eu4_gl_shadow_uncertain_get_texture_buffer(void) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    uncertain_boundary(SITE_UNCERTAIN_GET_TEXTURE_BUFFER, caller,
                       "uncertain shadow dependency _GfxGetTextureBuffer");
}

extern "C" void eu4_gl_shadow_shutdown(void *master) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(original_for(SITE_SHUTDOWN));
    call_site(SITE_SHUTDOWN, caller,
        [&](Call &c) { return prepare_shutdown(c, master); },
        [&](Call &c) { finish_shutdown(c); },
        original, master);
}

#ifdef EU4_LIVE_TESTING
namespace {

void test_reset_shadow();

bool test_initialize_o_master(std::vector<uint8_t> &master, std::uint32_t width = 4,
                              std::uint32_t height = 4) {
    master.assign(kMasterExtent, 0);
    void *blend = gfx_create_default_blend_state();
    void *depth = gfx_create_default_depth_state();
    void *raster = gfx_create_default_raster_state();
    if (blend == nullptr || depth == nullptr || raster == nullptr) {
        if (blend != nullptr) gfx_destroy_state(blend);
        if (depth != nullptr) gfx_destroy_state(depth);
        if (raster != nullptr) gfx_destroy_state(raster);
        return false;
    }
    gfx_master_initialize(master.data(), blend, depth, raster, nullptr);
    if (!query_shadow_capabilities(master.data() + kGfxMasterCapsOffset)) return false;
    std::memcpy(master.data() + kGfxMasterWindowSizeOffset, &width, sizeof width);
    std::memcpy(master.data() + kGfxMasterWindowSizeOffset + sizeof width,
                &height, sizeof height);
    return true;
}

void test_destroy_o_master(std::vector<uint8_t> &master) {
    for (std::size_t offset : {kGfxMasterBlendSlotOffset, kGfxMasterDepthSlotOffset,
                               kGfxMasterRasterSlotOffset}) {
        void *state = nullptr;
        std::memcpy(&state, master.data() + offset, sizeof state);
        if (state != nullptr) gfx_destroy_state(state);
        state = nullptr;
        std::memcpy(master.data() + offset, &state, sizeof state);
    }
}

}  // namespace

extern "C" int eu4_gl_shadow_test_master_self_pointer(void *o_master) {
    test_reset_shadow();
    if (o_master == nullptr) return 0;
    uint8_t original[0x198] = {};
    std::memcpy(original, o_master, sizeof original);
    Call call;
    if (!sync_master(call, o_master)) return 0;
    void *self = nullptr;
    std::memcpy(&self, g_master.data(), sizeof self);
    return self == g_master.data() && call.original_master == o_master &&
           std::memcmp(original, o_master, sizeof original) == 0;
}
#endif

#ifdef EU4_LIVE_TESTING
extern "C" int eu4_gl_shadow_test_reset_isolation(void *o_master) {
    if (o_master == nullptr) return 0;
    test_reset_shadow();
    uint8_t before[0x198] = {};
    std::memcpy(before, o_master, sizeof before);
    const std::size_t offsets[] = {0x80, 0x88, 0x90};
    const std::size_t sizes[] = {kBlendExtent, kDepthExtent, kRasterExtent};
    for (std::size_t i = 0; i < 3; ++i) {
        void *o_state = nullptr;
        std::memcpy(&o_state, static_cast<uint8_t *>(o_master) + offsets[i],
                    sizeof o_state);
        if (o_state != nullptr && eu4_live_range_readable(o_state, sizes[i]) &&
            find_mapping(o_state) == nullptr) {
            void *copy = shadow_allocate(sizes[i]);
            if (copy == nullptr) return 0;
            std::memcpy(copy, o_state, sizes[i]);
            add_mapping(o_state, ObjectKind::State, copy);
        }
    }
    Call call;
    if (!sync_master(call, o_master)) return 0;
    eu4_gl_live_on_reset_master_context(g_master.data());
    return std::memcmp(before, o_master, sizeof before) == 0;
}
#endif

#ifdef EU4_LIVE_TESTING
namespace {

struct ShadowTestCapture {
    int issues = 0;
    char kind[64] = {};
    char selector[64] = {};
    char reason[256] = {};
    char detail[4096] = {};
    int entered = 0;
    uint64_t sequence = 0;
    int incomplete = 0;
    char incomplete_reason[256] = {};
    int dispatched = 0;
    int dispatch_failures = 0;
    int preparation = 0;
    int missing_producers = 0;
    int unimplemented = 0;
    int presented = 0;
    char g_digest[65] = {};
    char o_digest[65] = {};
    uint32_t width = 0;
    uint32_t height = 0;
    uint8_t pixel[4] = {};
    Eu4GlShadowDrawable drawable = {};
    bool drawable_ready = false;
};

ShadowTestCapture g_test_capture;
uint8_t *g_test_index_o_header = nullptr;
int g_test_original_calls = 0;

int test_started(const char *, const char *) { return 0; }

int test_entered(int, uint64_t *invocation, uint64_t, uint64_t, int, uint64_t) {
    ++g_test_capture.entered;
    if (invocation == nullptr) return 0;
    *invocation = ++g_test_capture.sequence;
    return 1;
}

void test_left(const char *, uint64_t) {}

void test_outcome(uint64_t, int outcome) {
    switch (outcome) {
        case EU4_GL_SHADOW_OUTCOME_DISPATCHED:
            ++g_test_capture.dispatched;
            break;
        case EU4_GL_SHADOW_OUTCOME_DISPATCH_FAILED:
            ++g_test_capture.dispatched;
            ++g_test_capture.dispatch_failures;
            break;
        case EU4_GL_SHADOW_OUTCOME_NESTED:
            break;
        case EU4_GL_SHADOW_OUTCOME_UNIMPLEMENTED:
            ++g_test_capture.unimplemented;
            break;
        case EU4_GL_SHADOW_OUTCOME_PREPARATION_FAILED:
            ++g_test_capture.preparation;
            break;
        case EU4_GL_SHADOW_OUTCOME_MISSING_PRODUCER:
            ++g_test_capture.preparation;
            ++g_test_capture.missing_producers;
            break;
        default:
            break;
    }
}

void test_issue(const char *kind, const char *selector, uint32_t, uint64_t,
                uint64_t, uint64_t, uint64_t, const char *reason,
                const char *detail) {
    if (g_test_capture.issues++ == 0) {
        std::snprintf(g_test_capture.kind, sizeof g_test_capture.kind, "%s",
                      kind != nullptr ? kind : "");
        std::snprintf(g_test_capture.selector, sizeof g_test_capture.selector, "%s",
                      selector != nullptr ? selector : "");
        std::snprintf(g_test_capture.reason, sizeof g_test_capture.reason, "%s",
                      reason != nullptr ? reason : "");
        std::snprintf(g_test_capture.detail, sizeof g_test_capture.detail, "%s",
                      detail != nullptr ? detail : "");
    }
}

int test_presented(const void *g_pixels, size_t g_size, uint32_t width,
                   uint32_t height, const char *digest, uint64_t,
                   char *o_digest, size_t o_digest_size, uint32_t *o_width,
                   uint32_t *o_height) {
    ++g_test_capture.presented;
    g_test_capture.width = width;
    g_test_capture.height = height;
    if (digest != nullptr)
        std::snprintf(g_test_capture.g_digest, sizeof g_test_capture.g_digest, "%s",
                      digest);
    if (o_digest != nullptr && o_digest_size > 0)
        std::snprintf(o_digest, o_digest_size, "%s", g_test_capture.o_digest);
    if (o_width != nullptr) *o_width = width;
    if (o_height != nullptr) *o_height = height;
    if (g_pixels != nullptr && g_size >= sizeof g_test_capture.pixel)
        std::memcpy(g_test_capture.pixel, g_pixels, sizeof g_test_capture.pixel);
    return 0;
}

void test_context(void *) {}

void test_incomplete(const char *reason) {
    ++g_test_capture.incomplete;
    std::snprintf(g_test_capture.incomplete_reason,
                  sizeof g_test_capture.incomplete_reason, "%s",
                  reason != nullptr ? reason : "");
}

void *foreign_owner_entry(void *arg) {
    eu4_gl_shadow_missing_destroy_index_buffer(static_cast<uint8_t *>(arg));
    return nullptr;
}

int test_drawable(Eu4GlShadowDrawable *out) {
    if (out == nullptr || !g_test_capture.drawable_ready) return 1;
    *out = g_test_capture.drawable;
    return out->valid ? 0 : 1;
}

void test_reset_shadow(void) {
    for (auto &entry : g_objects) {
        if (entry.shadow != nullptr && owned_shadow_object(entry.kind))
            ::operator delete(entry.shadow);
        if (entry.shader_attributes != nullptr)
            ::operator delete(entry.shader_attributes);
    }
    g_objects.clear();
    g_released.clear();
    g_stale_bindings.clear();
    g_master.clear();
    g_shadow_master = nullptr;
    g_stopped = false;
    g_sequence = 0;
    g_owner_thread_id.store(0, std::memory_order_release);
    g_vertex_count = 0;
    g_current_caller_rva = 0;
    g_active_call = nullptr;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    g_index_state = {&g_index_count, &g_index_top, g_index_cache,
                     sizeof g_index_cache / sizeof g_index_cache[0]};
    std::memset(g_index_cache, 0, sizeof g_index_cache);
    g_sites.clear();
#define EU4_GL_TEST_SITE(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    {                                                                                       \
        Site site;                                                                          \
        site.selector = #sel;                                                               \
        site.symbol = sym;                                                                  \
        site.entry_rva = entry;                                                             \
        site.hook_rva = hook;                                                               \
        g_sites.push_back(site);                                                            \
    }
#define EU4_GL_TEST_BOUNDARY(sel, id, entry, hook, sym, pre, sfn, params, args) \
    {                                                                           \
        Site site;                                                              \
        site.selector = #sel;                                                   \
        site.symbol = sym;                                                      \
        site.entry_rva = entry;                                                 \
        site.hook_rva = hook;                                                   \
        g_sites.push_back(site);                                                \
    }
    EU4_GL_LIVE_SITES(EU4_GL_TEST_SITE)
    EU4_GL_SHADOW_BOUNDARY_SITES(EU4_GL_TEST_BOUNDARY)
#undef EU4_GL_TEST_BOUNDARY
#undef EU4_GL_TEST_SITE
    g_observer = {};
    g_observer.started = test_started;
    g_observer.entered = test_entered;
    g_observer.left = test_left;
    g_observer.outcome = test_outcome;
    g_observer.issue = test_issue;
    g_observer.presented = test_presented;
    g_observer.context = test_context;
    g_observer.drawable = test_drawable;
    g_observer.incomplete = test_incomplete;
    g_test_capture = {};
    g_test_original_calls = 0;
    g_test_capture.drawable.valid = 1;
    g_test_capture.drawable.width = 4;
    g_test_capture.drawable.height = 4;
    g_test_capture.drawable.samples = 1;
    for (int i = 0; i < 4; ++i) g_test_capture.drawable.color_bits[i] = 8;
    g_test_capture.drawable.internal_format = GL_RGBA8;
    g_test_capture.drawable.encoding_observed = 1;
    g_test_capture.drawable.color_encoding = GL_LINEAR;
    g_test_capture.drawable_ready = true;
}

void test_set_original(int site, void *original) {
    if (site >= 0 && site < static_cast<int>(g_sites.size()))
        g_sites[static_cast<std::size_t>(site)].original = original;
}

std::size_t test_mapping_count(ObjectKind kind) {
    std::size_t count = 0;
    for (const auto &entry : g_objects)
        if (entry.kind == kind) ++count;
    return count;
}

void fake_o_set_blend_state(void **handle, void *state) {
    if (handle == nullptr || state == nullptr) return;
    void *master = *handle;
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent) ||
        !eu4_live_range_readable(state, 0x24))
        return;
    std::memcpy(static_cast<uint8_t *>(master) + 0x0c, state, 0x24);
}

void fake_o_clear(void **handle, std::uint32_t flags, const float *color) {
    (void)flags;
    (void)color;
    if (handle != nullptr) (void)*handle;
}

void fake_o_set_viewport(void *master, const void *viewport) {
    if (master == nullptr || viewport == nullptr ||
        !eu4_live_range_readable(master, 0xc4) ||
        !eu4_live_range_readable(viewport, 0x18))
        return;
    std::memcpy(static_cast<uint8_t *>(master) + 0xac, viewport, 0x18);
}

void fake_o_draw_2d_lines(void **handle, std::int32_t count,
                          const float *vertices, const float *color, float width) {
    (void)handle; (void)count; (void)vertices; (void)color; (void)width;
}

void fake_o_update_vertex_buffer_multiple(void **handle, void *buffer,
                                          void *const *data,
                                          const std::int32_t *counts,
                                          std::int32_t range_count) {
    (void)handle; (void)buffer; (void)data; (void)counts; (void)range_count;
}

int fake_o_present(void *master) {
    return master != nullptr ? 1 : 0;
}

void fake_o_destroy_index_buffer(void *header) {
    (void)header;
    ++g_test_original_calls;
}

void *fake_o_create_index_buffer(void *handle, const void *data, std::uint32_t count) {
    (void)handle;
    if (g_test_index_o_header == nullptr) {
        g_test_index_o_header = static_cast<uint8_t *>(::operator new(kIndexExtent));
        std::memset(g_test_index_o_header, 0, kIndexExtent);
        GLuint name = 0;
        glGenBuffers(1, &name);
        std::memcpy(g_test_index_o_header + 4, &name, sizeof name);
    }
    std::memcpy(g_test_index_o_header, &count, sizeof count);
    GLuint name = 0;
    std::memcpy(&name, g_test_index_o_header + 4, sizeof name);
    glBindBuffer(0x8893u, name);
    glBufferData(0x8893u, static_cast<GLsizeiptr>(count * 2u), data, 0x88e4u);
    return g_test_index_o_header;
}

}  // namespace

extern "C" int eu4_gl_shadow_test_default_state_setter(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_SET_BLEND_STATE,
                      reinterpret_cast<void *>(fake_o_set_blend_state));
    std::vector<uint8_t> o_master(kMasterExtent, 0);
    void *o_blend = gfx_create_default_blend_state();
    void *o_depth = gfx_create_default_depth_state();
    void *o_raster = gfx_create_default_raster_state();
    if (o_blend == nullptr || o_depth == nullptr || o_raster == nullptr) return 0;
    // Original operator-new state objects leave these padding bytes unwritten;
    // the shared default-state recognizer must ignore them.
    static_cast<uint8_t *>(o_blend)[0x03] = 0xaa;
    static_cast<uint8_t *>(o_blend)[kGfxBlendDescriptorOffset + 0x02] = 0xbb;
    static_cast<uint8_t *>(o_blend)[kGfxBlendDescriptorOffset + 0x03] = 0xcc;
    static_cast<uint8_t *>(o_depth)[0x02] = 0xaa;
    static_cast<uint8_t *>(o_depth)[0x09] = 0xbb;
    static_cast<uint8_t *>(o_depth)[kGfxDepthDescriptorOffset + 0x01] = 0xcc;
    static_cast<uint8_t *>(o_depth)[kGfxDepthDescriptorOffset + 0x0e] = 0xdd;
    static_cast<uint8_t *>(o_raster)[0x0e] = 0xaa;
    static_cast<uint8_t *>(o_raster)[0x0f] = 0xbb;
    static_cast<uint8_t *>(o_raster)[kGfxRasterDescriptorOffset + 0x09] = 0xcc;
    gfx_master_initialize(o_master.data(), o_blend, o_depth, o_raster, nullptr);
    if (!query_shadow_capabilities(o_master.data() + kGfxMasterCapsOffset)) return 0;
    void *handle = o_master.data();
    eu4_gl_shadow_set_blend_state(&handle, o_blend);
    bool ok = g_test_capture.issues == 0 && !g_stopped &&
              g_test_capture.dispatched == 1 && g_test_capture.dispatch_failures == 0;
    MappedObject *blend_mapping = find_mapping(o_blend);
    MappedObject *depth_mapping = find_mapping(o_depth);
    MappedObject *raster_mapping = find_mapping(o_raster);
    ok = ok && blend_mapping != nullptr && blend_mapping->kind == ObjectKind::State &&
         blend_mapping->shadow != nullptr && depth_mapping != nullptr &&
         depth_mapping->kind == ObjectKind::State && raster_mapping != nullptr &&
         raster_mapping->kind == ObjectKind::State && g_master.size() == kMasterExtent;
    if (ok) {
        void *mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x80, sizeof mapped);
        ok = mapped == blend_mapping->shadow;
        mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x88, sizeof mapped);
        ok = ok && mapped == depth_mapping->shadow;
        mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x90, sizeof mapped);
        ok = ok && mapped == raster_mapping->shadow;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    gfx_destroy_state(o_blend);
    gfx_destroy_state(o_depth);
    gfx_destroy_state(o_raster);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_constant_buffer_aliases(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    uint8_t *o_master = master.data();
    std::vector<uint8_t> payload(48);
    for (std::size_t i = 0; i < payload.size(); ++i)
        payload[i] = static_cast<uint8_t>(i * 3u + 1u);
    std::vector<uint8_t> o_buffer(kGfxDrawCbHeaderMinSize + payload.size(), 0);
    void *payload_pointer = payload.data();
    std::memcpy(o_buffer.data() + 8, &payload_pointer, sizeof payload_pointer);
    std::memcpy(o_buffer.data() + kGfxDrawCbHeaderMinSize, payload.data(), payload.size());
    void *o_cb = o_buffer.data();
    const std::uint32_t larger = 3, smaller = 1;
    std::memcpy(o_master + kWordCountBase + 0 * kSlotStride, &larger, sizeof larger);
    std::memcpy(o_master + kBufferBase + 0 * kSlotStride, &o_cb, sizeof o_cb);
    std::memcpy(o_master + kWordCountBase + 1 * kSlotStride, &smaller, sizeof smaller);
    std::memcpy(o_master + kBufferBase + 1 * kSlotStride, &o_cb, sizeof o_cb);
    Call call;
    bool synced = sync_master(call, o_master);
    bool ok = synced && !g_stopped;
    MappedObject *mapping = find_mapping(o_cb);
    ok = ok && mapping != nullptr && mapping->kind == ObjectKind::ConstantBuffer &&
         mapping->shadow != nullptr && mapping->auxiliary.size() ==
         kGfxDrawCbHeaderMinSize + 48;
    if (ok) {
        void *slot0 = nullptr, *slot1 = nullptr;
        std::memcpy(&slot0, g_master.data() + kBufferBase, sizeof slot0);
        std::memcpy(&slot1, g_master.data() + kBufferBase + kSlotStride, sizeof slot1);
        ok = slot0 == mapping->shadow && slot1 == mapping->shadow;
        void *shadow_payload = nullptr;
        std::memcpy(&shadow_payload, mapping->shadow, sizeof shadow_payload);
        (void)shadow_payload;
        const auto *shadow_bytes = static_cast<const uint8_t *>(mapping->shadow);
        void *mapped_payload = nullptr;
        std::memcpy(&mapped_payload, shadow_bytes + 8, sizeof mapped_payload);
        ok = ok && mapped_payload == shadow_bytes + kGfxDrawCbHeaderMinSize &&
             std::memcmp(shadow_bytes + kGfxDrawCbHeaderMinSize, payload.data(), 48) == 0;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_index_lifecycle(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_CREATE_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_create_index_buffer));
    const std::uint16_t first[3] = {1, 2, 3};
    const std::uint16_t second[2] = {9, 8};
    void *first_header = eu4_gl_shadow_create_index_buffer(nullptr, first, 3);
    void *second_header = eu4_gl_shadow_create_index_buffer(nullptr, second, 2);
    bool ok = first_header != nullptr && second_header == first_header &&
              g_test_capture.issues == 0 && !g_stopped &&
              test_mapping_count(ObjectKind::IndexBuffer) == 1 &&
              g_test_capture.dispatched == 2 && g_test_capture.dispatch_failures == 0;
    if (ok) {
        MappedObject *mapping = find_mapping(second_header);
        ok = mapping != nullptr && mapping->kind == ObjectKind::IndexBuffer &&
             load_u32(mapping->shadow, 0) == 2 && load_u32(mapping->shadow, 4) != 0;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    if (g_test_index_o_header != nullptr) {
        ::operator delete(g_test_index_o_header);
        g_test_index_o_header = nullptr;
    }
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_single_sample_present(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    g_test_capture.drawable.valid = 1;
    g_test_capture.drawable.width = 4;
    g_test_capture.drawable.height = 4;
    g_test_capture.drawable.samples = 1;
    g_test_capture.drawable.internal_format = GL_RGBA8;
    g_test_capture.drawable.color_bits[0] = 8;
    g_test_capture.drawable.color_bits[1] = 8;
    g_test_capture.drawable.color_bits[2] = 8;
    g_test_capture.drawable.color_bits[3] = 8;
    g_test_capture.drawable.encoding_observed = 1;
    g_test_capture.drawable.color_encoding = GL_LINEAR;
    g_test_capture.drawable_ready = true;
    test_set_original(SITE_CLEAR, reinterpret_cast<void *>(fake_o_clear));
    test_set_original(SITE_PRESENT, reinterpret_cast<void *>(fake_o_present));
    test_set_original(SITE_SET_VIEWPORT,
                      reinterpret_cast<void *>(fake_o_set_viewport));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    void *handle = master.data();
    const float viewport[6] = {4.0f, 4.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    eu4_gl_shadow_set_viewport(master.data(), viewport);
    if (g_stopped) {
        test_reset_shadow();
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        test_destroy_o_master(master);
        return 0;
    }
    float color[4] = {1.0f, 0.0f, 0.0f, 1.0f};
    eu4_gl_shadow_clear(&handle, 1u, color);
    eu4_gl_shadow_present(master.data());
    bool ok = g_test_capture.issues == 0 && !g_stopped &&
              g_test_capture.presented == 1 && g_test_capture.width == 4 &&
              g_test_capture.height == 4 && g_test_capture.g_digest[0] != 0 &&
              g_test_capture.pixel[0] == 0 && g_test_capture.pixel[1] == 0 &&
              g_test_capture.pixel[2] == 255 && g_test_capture.pixel[3] == 255;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}


extern "C" int eu4_gl_shadow_test_drawable_change(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLContextObj original = static_cast<CGLContextObj>(context);
    CGLSetCurrentContext(original);
    Call call;
    call.site = SITE_CLEAR;
    g_active_call = &call;
    if (!ensure_shadow_drawable()) {
        g_active_call = nullptr;
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        return 0;
    }
    CGLContextObj g_context = g_shadow_context;
    bool ok = true;
    GLuint texture = 0, program = 0;
    if (!set_current_context(g_context)) {
        ok = false;
    } else {
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        std::uint8_t pixels[4 * 4 * 4];
        for (std::size_t i = 0; i < sizeof pixels; ++i)
            pixels[i] = static_cast<std::uint8_t>(i * 7u + 3u);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, pixels);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        program = glCreateProgram();
        ok = texture != 0 && program != 0;
    }
    if (!set_current_context(original)) {
        g_active_call = nullptr;
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        return 0;
    }
    g_test_capture.drawable.framebuffer_srgb = 1;
    ok = ok && require_shadow_drawable(call, true) &&
         g_shadow_context == g_context;
    if (ok) {
        CGLContextObj restore = CGLGetCurrentContext();
        if (!set_current_context(g_context)) {
            ok = false;
        } else {
            ok = glIsEnabled(GL_FRAMEBUFFER_SRGB) == GL_TRUE &&
                 glIsTexture(texture) == GL_TRUE && glIsProgram(program) == GL_TRUE;
            if (!set_current_context(restore)) ok = false;
        }
    }
    g_test_capture.drawable.width = 8;
    const bool refused = !require_shadow_drawable(call, true);
    ok = ok && refused && g_shadow_context == g_context && g_stopped &&
         g_test_capture.issues == 1 &&
         std::strcmp(g_test_capture.kind, "unsupported_observation") == 0 &&
         std::strstr(g_test_capture.reason, "drawable") != nullptr;
    if (texture != 0 || program != 0) {
        CGLContextObj restore = CGLGetCurrentContext();
        if (!set_current_context(g_context)) {
            ok = false;
        } else {
            if (texture != 0 && glIsTexture(texture) != GL_TRUE) ok = false;
            if (program != 0 && glIsProgram(program) != GL_TRUE) ok = false;
            if (texture != 0) glDeleteTextures(1, &texture);
            if (program != 0) glDeleteProgram(program);
            glDisable(GL_FRAMEBUFFER_SRGB);
            if (!set_current_context(restore)) ok = false;
        }
    }
    g_shadow_drawable_spec.framebuffer_srgb = 0;
    g_test_capture.drawable.framebuffer_srgb = 0;
    g_test_capture.drawable.width = 4;
    g_active_call = nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_boundary(void) {
    test_reset_shadow();
    test_set_original(SITE_MISSING_DESTROY_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_destroy_index_buffer));
    uint8_t header[kIndexExtent] = {};
    eu4_gl_shadow_missing_destroy_index_buffer(header);
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_implementation") == 0 &&
              g_test_capture.unimplemented == 1 && g_test_capture.dispatched == 0 &&
              g_test_capture.dispatch_failures == 0 && g_test_capture.preparation == 0 &&
              g_stopped && std::strstr(g_test_capture.detail, "inputs=") != nullptr &&
              std::strstr(g_test_capture.detail, "expected=") != nullptr &&
              std::strstr(g_test_capture.detail, "actual=") != nullptr;
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_foreign_owner(void) {
    test_reset_shadow();
    test_set_original(SITE_MISSING_DESTROY_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_destroy_index_buffer));
    g_owner_thread_id.store(current_thread_id(), std::memory_order_release);
    g_sequence = 7;
    g_stopped = false;
    uint8_t header[kIndexExtent] = {};
    pthread_t thread;
    if (pthread_create(&thread, nullptr, foreign_owner_entry, header) != 0) return 0;
    pthread_join(thread, nullptr);
    const bool ok = g_test_capture.incomplete == 1 &&
        std::strstr(g_test_capture.incomplete_reason, "non-owner thread") != nullptr &&
        g_test_capture.entered == 0 && g_test_capture.issues == 0 &&
        g_test_capture.unimplemented == 0 && g_test_original_calls == 1 &&
        g_sequence == 7 && !g_stopped;
    test_reset_shadow();
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_2d_line_width(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_MISSING_DRAW_2D_LINES,
                      reinterpret_cast<void *>(fake_o_draw_2d_lines));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    const float color[4] = {1.0f, 0.5f, 0.25f, 1.0f};
    const float vertices[8] = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f};
    void *handle = master.data();
    eu4_gl_shadow_missing_draw_2d_lines(&handle, 4, vertices, color, 1.5f);
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_implementation") == 0 &&
              std::strcmp(g_test_capture.selector, "missing_draw_2d_lines") == 0 &&
              std::strstr(g_test_capture.detail, "arg_types=ptr,signed,ptr,ptr,float,none") != nullptr &&
              std::strstr(g_test_capture.detail, "0x3fc00000") != nullptr &&
              std::strstr(g_test_capture.detail, "inputs=none") == nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_texture_level_descriptors(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    GLuint o_texture = 0, g_texture = 0;
    glGenTextures(1, &o_texture);
    glGenTextures(1, &g_texture);
    uint8_t pixels[4 * 4 * 4];
    for (std::size_t i = 0; i < sizeof pixels; i += 4) {
        pixels[i] = (uint8_t)(i / 4);
        pixels[i + 1] = 0x44;
        pixels[i + 2] = 0x88;
        pixels[i + 3] = 0xff;
    }
    glBindTexture(GL_TEXTURE_2D, o_texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glBindTexture(GL_TEXTURE_2D, g_texture);
    glTexImage2D(GL_TEXTURE_2D, 0, 0x8C43u, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    uint8_t o_header[kTextureExtent] = {}, g_header[kTextureExtent] = {};
    std::memcpy(o_header + 4, &o_texture, sizeof o_texture);
    std::memcpy(g_header + 4, &g_texture, sizeof g_texture);
    g_original_context = static_cast<CGLContextObj>(context);
    g_shadow_context = static_cast<CGLContextObj>(context);
    Call call;
    call.site = SITE_INITIALIZE_TEXTURE;
    const bool same = compare_texture_level(
        call, o_header, o_header, GL_TEXTURE_2D, 0, 4, 4, "texture level");
    const bool rejected = !compare_texture_level(
        call, o_header, g_header, GL_TEXTURE_2D, 0, 4, 4, "texture level");
    const bool ok = same && rejected && g_test_capture.issues == 1 &&
        std::strcmp(g_test_capture.kind, "resource_divergence") == 0 &&
        std::strstr(g_test_capture.detail, "0x8058") != nullptr &&
        std::strstr(g_test_capture.detail, "0x8c43") != nullptr;
    glDeleteTextures(1, &o_texture);
    glDeleteTextures(1, &g_texture);
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_update_vertex_buffer_multiple_inputs(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_MISSING_UPDATE_VERTEX_BUFFER_MULTIPLE,
                      reinterpret_cast<void *>(fake_o_update_vertex_buffer_multiple));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    std::uint32_t header[3] = {8u, 0u, 2u};
    std::uint8_t payload0[16], payload1[24];
    for (std::size_t i = 0; i < sizeof payload0; ++i) payload0[i] = static_cast<std::uint8_t>(i + 1);
    for (std::size_t i = 0; i < sizeof payload1; ++i) payload1[i] = static_cast<std::uint8_t>(i * 2 + 3);
    void *data[2] = {payload0, payload1};
    std::int32_t counts[2] = {2, 3};
    std::vector<std::uint8_t> combined(sizeof data + sizeof payload0 + sizeof payload1);
    std::memcpy(combined.data(), data, sizeof data);
    std::memcpy(combined.data() + sizeof data, payload0, sizeof payload0);
    std::memcpy(combined.data() + sizeof data + sizeof payload0, payload1, sizeof payload1);
    char digest[65] = {};
    if (!eu4_sha256_bytes(combined.data(), combined.size(), digest)) return 0;
    void *handle = master.data();
    eu4_gl_shadow_missing_update_vertex_buffer_multiple(
        &handle, header, data, counts, 2);
    std::string expected_digest = std::to_string(combined.size()) + ":" + digest;
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_implementation") == 0 &&
              std::strcmp(g_test_capture.selector,
                          "missing_update_vertex_buffer_multiple") == 0 &&
              std::strstr(g_test_capture.detail, "arg_types=ptr,ptr,ptr,ptr,signed,none") != nullptr &&
              std::strstr(g_test_capture.detail, expected_digest.c_str()) != nullptr &&
              std::strstr(g_test_capture.detail, ",4:") == nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_master_binding_transition(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    Call initial;
    if (!sync_master(initial, master.data())) return 0;
    std::vector<uint8_t> o_shader(2 * kShaderExtent, 0);
    std::vector<uint8_t> o_target(2 * 0x48, 0);
    std::vector<uint8_t> o_vertex(2 * kVertexExtent, 0);
    void *g_shader[2] = {shadow_allocate(kShaderExtent), shadow_allocate(kShaderExtent)};
    void *g_target[2] = {shadow_allocate(0x48), shadow_allocate(0x48)};
    void *g_vertex[2] = {shadow_allocate(kVertexExtent), shadow_allocate(kVertexExtent)};
    if (!g_shader[0] || !g_shader[1] || !g_target[0] || !g_target[1] ||
        !g_vertex[0] || !g_vertex[1]) return 0;
    std::memset(g_shader[0], 0, kShaderExtent);
    std::memset(g_shader[1], 0, kShaderExtent);
    add_mapping(o_shader.data(), ObjectKind::Shader, g_shader[0]);
    add_mapping(o_shader.data() + kShaderExtent, ObjectKind::Shader, g_shader[1]);
    add_mapping(o_target.data(), ObjectKind::Target, g_target[0]);
    add_mapping(o_target.data() + 0x48, ObjectKind::Target, g_target[1]);
    add_mapping(o_vertex.data(), ObjectKind::VertexBuffer, g_vertex[0]);
    add_mapping(o_vertex.data() + kVertexExtent, ObjectKind::VertexBuffer, g_vertex[1]);
    std::memcpy(g_master.data() + kGfxDrawShaderOffset, &g_shader[0], sizeof(void *));
    std::memcpy(g_master.data() + kGfxDrawTargetOffset, &g_target[0], sizeof(void *));
    std::memcpy(g_master.data() + kGfxDrawVertexBuffer0Offset, &g_vertex[0], sizeof(void *));
    std::memcpy(master.data() + kGfxDrawShaderOffset,
                o_shader.data() + kShaderExtent, sizeof(void *));
    std::memcpy(master.data() + kGfxDrawTargetOffset,
                o_target.data() + 0x48, sizeof(void *));
    std::memcpy(master.data() + kGfxDrawVertexBuffer0Offset,
                o_vertex.data() + kVertexExtent, sizeof(void *));
    Call call;
    call.site = SITE_DRAW;
    call.original_master = master.data();
    g_active_call = &call;
    if (!sync_master(call, master.data())) return 0;
    void *shader = nullptr, *target = nullptr, *vertex = nullptr;
    std::memcpy(&shader, g_master.data() + kGfxDrawShaderOffset, sizeof shader);
    std::memcpy(&target, g_master.data() + kGfxDrawTargetOffset, sizeof target);
    std::memcpy(&vertex, g_master.data() + kGfxDrawVertexBuffer0Offset, sizeof vertex);
    bool ok = shader == g_shader[0] && target == g_target[0] && vertex == g_vertex[0];
    ok = ok && !compare_master(master.data(), "missed G binding transition") &&
         g_test_capture.issues == 1 &&
         std::strcmp(g_test_capture.kind, "cpu_divergence") == 0 &&
         std::strstr(g_test_capture.reason, "missed G binding transition") != nullptr;
    g_active_call = nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_producer_attribution(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_SET_BLEND_STATE,
                      reinterpret_cast<void *>(fake_o_set_blend_state));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    void *o_master = master.data();
    std::vector<uint8_t> o_state(kBlendExtent, 0);
    void *handle = o_master;
    eu4_gl_shadow_set_blend_state(&handle, o_state.data());
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_producer") == 0 &&
              g_test_capture.preparation == 1 && g_test_capture.missing_producers == 1 &&
              g_test_capture.dispatched == 0 && g_test_capture.dispatch_failures == 0 &&
              g_stopped && std::strstr(g_test_capture.detail, "inputs=") != nullptr &&
              std::strstr(g_test_capture.detail, "expected=") != nullptr &&
              std::strstr(g_test_capture.detail, "actual=") != nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_restoration_failure(void) {
    test_reset_shadow();
    stop_restoration_failure(-1, "forced restoration failure");
}

extern "C" int eu4_gl_shadow_test_isolation_failure(void) {
    test_reset_shadow();
    uint8_t o_master[kMasterExtent] = {};
    void *self = o_master;
    std::memcpy(o_master, &self, sizeof self);
    Call call;
    call.site = SITE_CLEAR;
    call.original_master = o_master;
    g_active_call = &call;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        o_master[0] ^= 0x40;
    }, false);
    g_active_call = nullptr;
    return 0;
}
#endif

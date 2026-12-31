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
#include "engine/gfx_set_constant_buffer.hpp"
#include "engine/gfx_set_depth_state.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "live/gl_live_runtime.h"
#include "live/live_patch.h"
#include "live/readable_range.h"
#include "process_identity.h"
#include "sha256.h"

namespace {

using namespace eu4::re::gfx;

enum ShadowSite : int {
    SITE_DEPTH_STATE = 0,
    SITE_VERTEX_BUFFERS,
    SITE_SHADER,
    SITE_SET_TEXTURES,
    SITE_DRAW,
    SITE_DRAW_INDEXED,
    SITE_PRESENT,
    SITE_LINK_SHADER,
    SITE_INITIALIZE_TEXTURE,
    SITE_UPDATE_VERTEX_BUFFER,
    SITE_CREATE_INDEX_BUFFER,
    SITE_UPDATE_INDEX_BUFFER,
    SITE_DESTROY_SHADER,
    SITE_BEGIN_SCENE,
    SITE_CLEAR_TEXTURE,
    SITE_CREATE_RENDER_TARGET_TEXTURE,
    SITE_SET_RENDER_TARGET,
    SITE_CLEAR,
    SITE_SET_RASTERIZER_STATE,
    SITE_UPDATE_TEXTURE,
    SITE_SET_INDEX_BUFFER,
    SITE_RESOLVE,
    SITE_SET_BLEND_STATE,
    SITE_SET_DEPTH_STATE,
    SITE_BLEND_STATE,
    SITE_COUNT,
    SITE_CREATE_SHADER = SITE_COUNT,
    SITE_ADD_VERTEX_SHADER,
    SITE_ADD_PIXEL_SHADER,
    SITE_CREATE_VERTEX_BUFFER,
    SITE_DESTROY_VERTEX_BUFFER,
    SITE_CREATE_RASTERIZER_STATE,
    SITE_SET_VIEWPORT,
    SITE_TOTAL
};

enum class ObjectKind : uint8_t {
    State, Shader, Texture, VertexBuffer, IndexBuffer, Target, ConstantBuffer
};

struct MappedObject {
    void *object = nullptr;
    void *shadow = nullptr;
    ObjectKind kind = ObjectKind::State;
    std::vector<uint8_t> auxiliary;
};

struct Call {
    int site = -1;
    uint64_t invocation = 0;
    uint64_t thread = 0;
    uint64_t caller_rva = 0;
    uint32_t args[6] = {};
    bool nested = false;
    bool prepared = false;
    bool is_original = false;
    uint64_t parent = 0;
    std::vector<uint8_t> snapshot[4];
    void *shadow_objects[8] = {};
    std::vector<void *> object_array[2];
    std::vector<uint8_t> sampler_array;
    void *master = nullptr;
    void *original_master = nullptr;
    uint32_t missing_fields = 0;
    uint32_t required_fields = 0;
};

struct Site {
    const char *selector = nullptr;
    const char *symbol = nullptr;
    uint32_t entry_rva = 0;
    uint32_t hook_rva = 0;
    void *original = nullptr;
    uint64_t reached = 0;
    uint64_t dispatched = 0;
};

struct ObserverApi {
    int (*started)(const char *installed, const char *hooks) = nullptr;
    void (*entered)(const char *selector, uint32_t entry_rva, uint32_t hook_rva,
                    uint64_t invocation, uint64_t thread, uint64_t caller,
                    int nested, uint64_t parent) = nullptr;
    void (*dispatched)(const char *selector, uint32_t entry_rva, int status) = nullptr;
    void (*issue)(const char *kind, const char *selector, uint32_t entry_rva,
                  uint64_t invocation, uint64_t thread, uint64_t caller,
                  const char *reason) = nullptr;
    int (*presented)(const char *digest, uint32_t width, uint32_t height) = nullptr;
    void (*context)(void *context) = nullptr;
};

extern "C" {
extern char eu4_gl_live_installed[8192];
extern char eu4_gl_live_shadow_installed[8192];
void *eu4_gl_live_create_depth_stencil_state(void *handle, const void *description);
void *eu4_gl_live_create_blend_state(void *handle, const void *description);
void eu4_gl_live_set_vertex_buffers(void **handle, std::int32_t count, void *const *buffers,
                                    std::uint32_t first_slot, const std::uint32_t *offsets,
                                    const std::uint32_t *strides);
void eu4_gl_live_set_shader(void **handle, void *shader);
void eu4_gl_live_set_textures(void **handle, std::uint32_t count, void *const *textures,
                              std::uint32_t flags, std::uint32_t base_unit,
                              void *const *samplers);
void eu4_gl_live_draw(void **handle, std::int32_t count_arg, std::int32_t first_arg);
void eu4_gl_live_draw_indexed(void **handle, std::int32_t count_arg, std::uint64_t ignored,
                              std::int32_t base_vertex);
int eu4_gl_live_link_shader(void *master, void *shader);
void eu4_gl_live_initialize_texture(void *handle, void *header, const void *description,
                                    const void *images, std::uint32_t count);
void eu4_gl_live_update_vertex_buffer(void **handle, const void *buffer, const void *data,
                                      std::int32_t count_arg, std::uint32_t offset,
                                      std::int32_t mode);
void *eu4_gl_live_create_index_buffer(void *handle, const void *data, std::uint32_t count);
void eu4_gl_live_update_index_buffer(void *handle, const void *buffer, const void *data,
                                     std::int32_t count_arg);
void eu4_gl_live_destroy_shader(void *shader);
int eu4_gl_live_begin_scene(void *master);
void eu4_gl_live_clear_texture(void *header);
void *eu4_gl_live_create_render_target_texture(void *handle, std::uint32_t width,
                                               std::uint32_t height, std::uint32_t format,
                                               std::uint32_t depth_flag, std::uint32_t samples);
void eu4_gl_live_set_render_target(void *handle, void *target);
void eu4_gl_live_clear(void *handle, std::uint32_t flags, const float *color);
void eu4_gl_live_set_rasterizer_state(void *handle, void *state);
void eu4_gl_live_update_texture(void *handle, const void *data, std::int32_t width,
                                std::int32_t height, void *unused, void *header);
void eu4_gl_live_set_index_buffer(void *handle, void *buffer);
void eu4_gl_live_resolve(void *handle, void *header);
void eu4_gl_live_set_blend_state(void *handle, void *state);
void eu4_gl_live_set_depth_state(void **handle, const void *state);
}

std::vector<Site> g_sites;
ObserverApi g_observer;
bool g_started = false;
bool g_stopped = false;
uint64_t g_image_base = 0;
uint64_t g_sequence = 0;
uint64_t g_owner_thread_id = 0;

std::vector<MappedObject> g_objects;
std::vector<uint8_t> g_master;
void *g_shadow_master = nullptr;
CGLContextObj g_shadow_context = nullptr;
CGLPixelFormatObj g_shadow_format = nullptr;
GLuint g_shadow_fbo = 0;
GLuint g_shadow_color = 0;
GLuint g_shadow_depth_rb = 0;
GLuint g_shadow_stencil_rb = 0;
uint32_t g_shadow_color_bits = 32;
uint32_t g_shadow_depth_bits = 0;
uint32_t g_shadow_stencil_bits = 0;
uint32_t g_shadow_width = 0;
uint32_t g_shadow_height = 0;
uint32_t g_shadow_samples = 1;
bool g_shadow_default_ready = false;

thread_local int g_shadow_phase = 0;   // 0 idle, 1 original, 2 reconstructed
thread_local uint64_t g_shadow_parent = 0;
thread_local int g_shadow_call_depth = 0;
thread_local uint64_t g_thread_token = 0;
thread_local uint64_t g_current_caller_rva = 0;

constexpr std::size_t kMasterExtent = 0x198;
constexpr std::size_t kShaderExtent = 0x78;
constexpr std::size_t kTextureExtent = 0x44;
constexpr std::size_t kIndexExtent = 0x08;
constexpr std::size_t kRasterExtent = 0x2c;
constexpr std::size_t kBlendExtent = 0x48;
constexpr std::size_t kDepthExtent = 0x4c;


void observer_call_issue(const char *kind, int site, const char *reason) {
    if (g_stopped || g_observer.issue == nullptr) return;
    g_stopped = true;
    const bool valid = site >= 0 && site < static_cast<int>(g_sites.size());
    const char *selector = valid ? g_sites[site].selector : "shadow";
    const uint32_t entry_rva = valid ? g_sites[site].entry_rva : 0;
    g_observer.issue(kind, selector, entry_rva, g_sequence,
                     g_thread_token, g_current_caller_rva,
                     reason != nullptr ? reason : "shadow issue");
}

void stop_shadow(const char *kind, int site, const char *reason) {
    if (g_stopped) return;
    observer_call_issue(kind, site, reason);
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

MappedObject *replace_mapping(void *object, ObjectKind kind, void *shadow,
                              std::vector<uint8_t> auxiliary = {}) {
    for (auto &entry : g_objects) {
        if (entry.object == object) {
            entry.kind = kind;
            entry.shadow = shadow;
            entry.auxiliary = std::move(auxiliary);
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

void *shadow_allocate(std::size_t size) {
    return ::operator new(size, std::nothrow);
}

bool texture_kind(ObjectKind kind) {
    return kind == ObjectKind::Texture || kind == ObjectKind::Target;
}

bool translate_pointer(const void *o_pointer, ObjectKind kind, void **out,
                       uint32_t *missing_fields, uint32_t bit) {
    *out = nullptr;
    if (o_pointer == nullptr) return true;
    MappedObject *mapping = find_mapping(const_cast<void *>(o_pointer));
    if (mapping != nullptr && (mapping->kind == kind ||
        (texture_kind(kind) && texture_kind(mapping->kind)))) {
        *out = mapping->shadow;
        return true;
    }
    if (missing_fields != nullptr) *missing_fields |= bit;
    return false;
}

void *lazy_state_object(void *o_object, std::size_t size) {
    if (o_object == nullptr) return nullptr;
    MappedObject *mapping = find_mapping(o_object);
    if (mapping != nullptr && mapping->kind == ObjectKind::State) return mapping->shadow;
    if (!eu4_live_range_readable(o_object, size)) return nullptr;
    auto *copy = static_cast<uint8_t *>(shadow_allocate(size));
    if (copy == nullptr) return nullptr;
    std::memcpy(copy, o_object, size);
    replace_mapping(o_object, ObjectKind::State, copy);
    return copy;
}

bool refresh_constant_buffer(std::size_t slot, void *o_buffer, uint32_t *missing_fields,
                             uint32_t bit) {
    auto *master = reinterpret_cast<uint8_t *>(g_master.data());
    uint8_t *field = master + kBufferBase + slot * kSlotStride;
    void *mapped = nullptr;
    if (o_buffer == nullptr) {
        std::memcpy(field, &mapped, sizeof mapped);
        return true;
    }
    if (!eu4_live_range_readable(o_buffer, kGfxDrawCbHeaderMinSize)) {
        if (missing_fields) *missing_fields |= bit;
        return false;
    }
    const uint32_t word_count = *reinterpret_cast<const uint32_t *>(
        master + kWordCountBase + slot * kSlotStride);
    const void *payload = nullptr;
    std::memcpy(&payload, static_cast<const uint8_t *>(o_buffer) + 8, sizeof payload);
    const std::uint64_t bytes = static_cast<std::uint64_t>(word_count) * 16u;
    if (bytes > SIZE_MAX || (bytes != 0 &&
        (payload == nullptr || !eu4_live_range_readable(payload, static_cast<std::size_t>(bytes))))) {
        if (missing_fields) *missing_fields |= bit;
        return false;
    }
    MappedObject *entry = find_mapping(o_buffer);
    std::vector<uint8_t> copy(kGfxDrawCbHeaderMinSize + static_cast<std::size_t>(bytes));
    std::memcpy(copy.data(), o_buffer, kGfxDrawCbHeaderMinSize);
    if (bytes != 0) std::memcpy(copy.data() + kGfxDrawCbHeaderMinSize, payload,
                                static_cast<std::size_t>(bytes));
    void *payload_shadow = bytes == 0 ? nullptr : copy.data() + kGfxDrawCbHeaderMinSize;
    std::memcpy(copy.data() + 8, &payload_shadow, sizeof payload_shadow);
    if (entry == nullptr) {
        entry = add_mapping(o_buffer, ObjectKind::ConstantBuffer, copy.data(), std::move(copy));
    } else {
        entry->kind = ObjectKind::ConstantBuffer;
        entry->auxiliary = std::move(copy);
        entry->shadow = entry->auxiliary.data();
    }
    mapped = entry->shadow;
    std::memcpy(field, &mapped, sizeof mapped);
    return true;
}

bool sync_master(Call &call, void *o_master, uint32_t *missing_fields = nullptr,
                 uint32_t *required_bits = nullptr) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) {
        return false;
    }
    if (g_master.empty()) g_master.resize(kMasterExtent);
    std::memcpy(g_master.data(), o_master, kMasterExtent);
    auto *master = g_master.data();
    uint32_t missing = 0;
    auto translate_field = [&](std::size_t offset, ObjectKind kind, uint32_t bit) {
        void *o_pointer = nullptr;
        std::memcpy(&o_pointer, static_cast<const uint8_t *>(o_master) + offset,
                    sizeof o_pointer);
        void *g_pointer = nullptr;
        translate_pointer(o_pointer, kind, &g_pointer, &missing, bit);
        std::memcpy(master + offset, &g_pointer, sizeof g_pointer);
    };
    const std::size_t state_offsets[] = {0x80, 0x88, 0x90};
    const std::size_t state_sizes[] = {kBlendExtent, kDepthExtent, kRasterExtent};
    for (std::size_t i = 0; i < 3; ++i) {
        void *o_state = nullptr;
        std::memcpy(&o_state, static_cast<const uint8_t *>(o_master) + state_offsets[i],
                    sizeof o_state);
        if (o_state != nullptr) lazy_state_object(o_state, state_sizes[i]);
    }
    translate_field(kGfxDrawShaderOffset, ObjectKind::Shader, 1u << 0);
    translate_field(kGfxDrawTargetOffset, ObjectKind::Target, 1u << 1);
    translate_field(0x80, ObjectKind::State, 1u << 2);
    translate_field(0x88, ObjectKind::State, 1u << 3);
    translate_field(0x90, ObjectKind::State, 1u << 4);
    translate_field(kGfxMasterFallbackTextureOffset, ObjectKind::Texture, 1u << 5);
    for (std::size_t slot = 0; slot < kSlotCount; ++slot) {
        const std::size_t offset = kBufferBase + slot * kSlotStride;
        void *o_pointer = nullptr;
        std::memcpy(&o_pointer, static_cast<const uint8_t *>(o_master) + offset,
                    sizeof o_pointer);
        if (!refresh_constant_buffer(slot, o_pointer, &missing, 1u << (6u + slot))) {
            void *null = nullptr;
            std::memcpy(master + offset, &null, sizeof null);
        }
    }
    for (std::size_t slot = 0; slot < kGfxVertexSlotCount; ++slot) {
        translate_field(kGfxDrawVertexBuffer0Offset + slot * 8u,
                        ObjectKind::VertexBuffer, 1u << (12u + slot));
    }
    call.master = master;
    call.original_master = o_master;
    call.missing_fields = missing;
    if (missing_fields != nullptr) *missing_fields |= missing;
    if (required_bits != nullptr && (missing & *required_bits) != 0) return false;
    return true;
}

void reset_master_ptr() {
    g_shadow_master = g_master.empty() ? nullptr : g_master.data();
}

bool ensure_default_drawable(uint32_t width, uint32_t height, uint32_t samples,
                             uint32_t color_bits, uint32_t depth_bits,
                             uint32_t stencil_bits);

bool ensure_context() {
    if (g_shadow_context != nullptr) return true;
    CGLPixelFormatAttribute attributes[] = {
        kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
        kCGLPFAAccelerated,
        kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
        kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
        kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
        kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
        (CGLPixelFormatAttribute)0};
    GLint count = 0;
    if (CGLChoosePixelFormat(attributes, &g_shadow_format, &count) != kCGLNoError ||
        g_shadow_format == nullptr) {
        return false;
    }
    if (CGLCreateContext(g_shadow_format, NULL, &g_shadow_context) != kCGLNoError ||
        g_shadow_context == nullptr) {
        CGLDestroyPixelFormat(g_shadow_format);
        g_shadow_format = nullptr;
        return false;
    }
    if (g_observer.context != nullptr) g_observer.context(g_shadow_context);
    return true;
}

bool query_drawable(uint32_t *width, uint32_t *height, uint32_t *samples,
                    uint32_t *color_bits, uint32_t *depth_bits,
                    uint32_t *stencil_bits) {
    CGLContextObj current = CGLGetCurrentContext();
    if (current == nullptr) return false;
    GLint dim[2] = {0, 0};
    if (CGLGetParameter(current, kCGLCPSurfaceBackingSize, dim) == kCGLNoError &&
        dim[0] > 0 && dim[1] > 0) {
        *width = static_cast<uint32_t>(dim[0]);
        *height = static_cast<uint32_t>(dim[1]);
    } else {
        GLint viewport[4] = {0, 0, 0, 0};
        glGetIntegerv(GL_VIEWPORT, viewport);
        if (viewport[2] <= 0 || viewport[3] <= 0) return false;
        *width = static_cast<uint32_t>(viewport[2]);
        *height = static_cast<uint32_t>(viewport[3]);
    }
    GLint samples_value = 0, color_value = 32, depth_value = 0, stencil_value = 0;
    CGLPixelFormatObj format = CGLGetPixelFormat(current);
    if (format != nullptr) {
        CGLDescribePixelFormat(format, 0, kCGLPFASamples, &samples_value);
        CGLDescribePixelFormat(format, 0, kCGLPFAColorSize, &color_value);
        CGLDescribePixelFormat(format, 0, kCGLPFADepthSize, &depth_value);
        CGLDescribePixelFormat(format, 0, kCGLPFAStencilSize, &stencil_value);
    }
    *samples = samples_value > 1 ? static_cast<uint32_t>(samples_value) : 1u;
    *color_bits = color_value >= 32 ? 32u : (color_value >= 24 ? 24u : 0u);
    *depth_bits = depth_value > 0 ? static_cast<uint32_t>(depth_value) : 0u;
    *stencil_bits = stencil_value > 0 ? static_cast<uint32_t>(stencil_value) : 0u;
    return *width > 0 && *height > 0 && *width <= 8192 && *height <= 8192;
}

bool ensure_default_drawable(uint32_t width, uint32_t height, uint32_t samples,
                             uint32_t color_bits, uint32_t depth_bits,
                             uint32_t stencil_bits) {
    if (g_shadow_default_ready && g_shadow_width == width &&
        g_shadow_height == height && g_shadow_samples == samples &&
        g_shadow_color_bits == color_bits && g_shadow_depth_bits == depth_bits &&
        g_shadow_stencil_bits == stencil_bits) return true;
    const bool first_creation = !g_shadow_default_ready;
    GLint previous_draw = 0, previous_read = 0;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &previous_draw);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &previous_read);
    const GLuint old_fbo = g_shadow_fbo;
    if (g_shadow_fbo != 0) {
        glDeleteFramebuffers(1, &g_shadow_fbo);
        g_shadow_fbo = 0;
    }
    if (g_shadow_color != 0) { glDeleteRenderbuffers(1, &g_shadow_color); g_shadow_color = 0; }
    if (g_shadow_depth_rb != 0) { glDeleteRenderbuffers(1, &g_shadow_depth_rb); g_shadow_depth_rb = 0; }
    if (g_shadow_stencil_rb != 0) { glDeleteRenderbuffers(1, &g_shadow_stencil_rb); g_shadow_stencil_rb = 0; }
    glGenFramebuffers(1, &g_shadow_fbo);
    glBindFramebuffer(GL_FRAMEBUFFER, g_shadow_fbo);
    glGenRenderbuffers(1, &g_shadow_color);
    glBindRenderbuffer(GL_RENDERBUFFER, g_shadow_color);
    const GLenum color_format = color_bits >= 32 ? GL_RGBA8 : GL_RGB8;
    if (samples > 1)
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, static_cast<GLsizei>(samples),
                                         color_format, static_cast<GLsizei>(width),
                                         static_cast<GLsizei>(height));
    else
        glRenderbufferStorage(GL_RENDERBUFFER, color_format,
                              static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER,
                              g_shadow_color);
    if (depth_bits > 0 && stencil_bits > 0) {
        glGenRenderbuffers(1, &g_shadow_depth_rb);
        glBindRenderbuffer(GL_RENDERBUFFER, g_shadow_depth_rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH24_STENCIL8,
                              static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_STENCIL_ATTACHMENT, GL_RENDERBUFFER,
                                  g_shadow_depth_rb);
    } else if (depth_bits > 0) {
        glGenRenderbuffers(1, &g_shadow_depth_rb);
        glBindRenderbuffer(GL_RENDERBUFFER, g_shadow_depth_rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_DEPTH_COMPONENT24,
                              static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_RENDERBUFFER,
                                  g_shadow_depth_rb);
    } else if (stencil_bits > 0) {
        glGenRenderbuffers(1, &g_shadow_stencil_rb);
        glBindRenderbuffer(GL_RENDERBUFFER, g_shadow_stencil_rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_STENCIL_INDEX8,
                              static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, GL_RENDERBUFFER,
                                  g_shadow_stencil_rb);
    }
    const GLenum status = glCheckFramebufferStatus(GL_FRAMEBUFFER);
    glBindRenderbuffer(GL_RENDERBUFFER, 0);
    if (status != GL_FRAMEBUFFER_COMPLETE) {
        glDeleteFramebuffers(1, &g_shadow_fbo);
        g_shadow_fbo = 0;
        return false;
    }
    const GLuint restore_draw = (previous_draw == 0 ||
        previous_draw == static_cast<GLint>(old_fbo)) ? g_shadow_fbo
                                                     : static_cast<GLuint>(previous_draw);
    const GLuint restore_read = (previous_read == 0 ||
        previous_read == static_cast<GLint>(old_fbo)) ? g_shadow_fbo
                                                     : static_cast<GLuint>(previous_read);
    glBindFramebuffer(GL_DRAW_FRAMEBUFFER, restore_draw);
    glBindFramebuffer(GL_READ_FRAMEBUFFER, restore_read);
    if (first_creation)
        glViewport(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height));
    g_shadow_width = width;
    g_shadow_height = height;
    g_shadow_samples = samples;
    g_shadow_color_bits = color_bits;
    g_shadow_depth_bits = depth_bits;
    g_shadow_stencil_bits = stencil_bits;
    g_shadow_default_ready = true;
    return true;
}

bool begin_shadow_scope(CGLContextObj *saved) {
    *saved = CGLGetCurrentContext();
    if (*saved == nullptr) {
        stop_shadow("missing_harness_input", -1, "original context unavailable");
        return false;
    }
    if (!ensure_context()) {
        stop_shadow("candidate_refusal", -1, "shadow context creation failed");
        return false;
    }
    uint32_t width = 0, height = 0, samples = 1, color_bits = 32, depth_bits = 0,
             stencil_bits = 0;
    const bool known = query_drawable(&width, &height, &samples, &color_bits,
                                      &depth_bits, &stencil_bits);
    if (!g_shadow_default_ready || (known && (width != g_shadow_width ||
        height != g_shadow_height || samples != g_shadow_samples ||
        color_bits != g_shadow_color_bits || depth_bits != g_shadow_depth_bits ||
        stencil_bits != g_shadow_stencil_bits))) {
        if (!known) {
            stop_shadow("missing_harness_input", -1, "drawable extent unavailable");
            return false;
        }
        if (CGLSetCurrentContext(g_shadow_context) != kCGLNoError) {
            stop_shadow("restoration_failure", -1, "shadow context activation failed");
            return false;
        }
        if (!ensure_default_drawable(width, height, samples, color_bits, depth_bits,
                                     stencil_bits)) {
            if (CGLSetCurrentContext(*saved) != kCGLNoError) std::_Exit(3);
            stop_shadow("candidate_refusal", -1, "shadow default framebuffer creation failed");
            return false;
        }
        if (CGLSetCurrentContext(*saved) != kCGLNoError) {
            stop_shadow("restoration_failure", -1, "original context restoration failed");
            std::_Exit(3);
        }
    }
    if (CGLSetCurrentContext(g_shadow_context) != kCGLNoError) {
        stop_shadow("restoration_failure", -1, "shadow context activation failed");
        return false;
    }
    return true;
}

bool end_shadow_scope(CGLContextObj saved) {
    if (CGLSetCurrentContext(saved) != kCGLNoError) {
        stop_shadow("restoration_failure", -1, "original context restoration failed");
        std::_Exit(3);
    }
    return true;
}

void begin_call(Call &call, int site, uint64_t caller, bool nested) {
    call.site = site;
    call.nested = nested;
    call.invocation = ++g_sequence;
    call.caller_rva = caller;
    if (g_thread_token == 0) {
        uint64_t thread_id = 0;
        pthread_threadid_np(nullptr, &thread_id);
        g_thread_token = thread_id;
    }
    call.thread = g_thread_token;
    Site &entry = g_sites[site];
    entry.reached++;
    if (g_observer.entered != nullptr) {
        g_observer.entered(entry.selector, entry.entry_rva, entry.hook_rva,
                           call.invocation, call.thread, call.caller_rva,
                           nested ? 1 : 0, nested ? g_shadow_parent : 0);
    }
}

void end_call(Call &call) {
    (void)call;
}

void dispatch_record(int site, bool success) {
    Site &entry = g_sites[site];
    entry.dispatched++;
    if (g_observer.dispatched != nullptr)
        g_observer.dispatched(entry.selector, entry.entry_rva, success ? 0 : 1);
}

template <typename Body>
bool run_reconstructed(Call &call, const char *kind, Body body) {
    if (g_stopped) return false;
    CGLContextObj saved = nullptr;
    if (!begin_shadow_scope(&saved)) return false;
    bool ok = false;
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    g_shadow_phase = 2;
    const uint32_t previous_default = eu4_gl_live_shadow_default_fbo;
    eu4_gl_live_shadow_default_fbo = g_shadow_fbo;
    try {
        body(call);
        ok = true;
    } catch (const Eu4GlLiveFailure &) {
        stop_shadow(kind, call.site, eu4_gl_live_shadow_reason[0]
                    ? eu4_gl_live_shadow_reason : "reconstructed entry refused");
    } catch (...) {
        stop_shadow(kind, call.site, "unexpected reconstructed-entry failure");
    }
    eu4_gl_live_shadow_default_fbo = previous_default;
    eu4_gl_live_shadow_trap = false;
    g_shadow_phase = 0;
    end_shadow_scope(saved);
    dispatch_record(call.site, ok);
    return ok;
}

template <typename Body>
bool run_reconstructed_cpu(Call &call, Body body) {
    if (g_stopped) return false;
    bool ok = false;
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    g_shadow_phase = 2;
    try {
        body(call);
        ok = true;
    } catch (const Eu4GlLiveFailure &) {
        stop_shadow("candidate_refusal", call.site, eu4_gl_live_shadow_reason[0]
                    ? eu4_gl_live_shadow_reason : "reconstructed entry refused");
    } catch (...) {
        stop_shadow("candidate_refusal", call.site, "unexpected reconstructed-entry failure");
    }
    eu4_gl_live_shadow_trap = false;
    g_shadow_phase = 0;
    dispatch_record(call.site, ok);
    return ok;
}


bool compare_pointer_field(const uint8_t *o_bytes, const uint8_t *g_bytes,
                           std::size_t offset, ObjectKind kind) {
    void *o_pointer = nullptr, *g_pointer = nullptr;
    std::memcpy(&o_pointer, o_bytes + offset, sizeof o_pointer);
    std::memcpy(&g_pointer, g_bytes + offset, sizeof g_pointer);
    if (o_pointer == nullptr) return g_pointer == nullptr;
    MappedObject *mapping = find_mapping(o_pointer);
    if (mapping == nullptr || mapping->kind != kind) return g_pointer == nullptr;
    return g_pointer == mapping->shadow;
}

bool compare_master(const uint8_t *o_master, const char *kind_reason) {
    if (g_master.empty() || o_master == nullptr) return true;
    auto *o_bytes = static_cast<const uint8_t *>(o_master);
    auto *g_bytes = g_master.data();
    const std::size_t fields[] = {
        kGfxDrawShaderOffset, kGfxDrawTargetOffset, 0x80, 0x88, 0x90,
        kGfxMasterFallbackTextureOffset};
    const ObjectKind kinds[] = {ObjectKind::Shader, ObjectKind::Target, ObjectKind::State,
                                ObjectKind::State, ObjectKind::State, ObjectKind::Texture};
    std::size_t offset = 0;
    for (std::size_t i = 0; i < sizeof fields / sizeof fields[0]; ++i) {
        const std::size_t field = fields[i];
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
        if (!compare_pointer_field(o_bytes, g_bytes, field, ObjectKind::VertexBuffer))
            { offset = field; goto mismatch; }
    }
    for (std::size_t i = 0; i < kMasterExtent; ++i) {
        bool pointer_field = false;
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
        if (!pointer_field && o_bytes[i] != g_bytes[i]) {
            offset = i;
            goto mismatch;
        }
    }
    return true;
mismatch:
    (void)offset;
    stop_shadow("cpu_divergence", -1, kind_reason ? kind_reason : "master state differs");
    return false;
}

}  // namespace

namespace {

Eu4GlShadowIndexState g_index_state;
void *g_index_cache[256] = {};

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


void finish_state_create(Call &call, void *o_result, bool blend, const void *description,
                         std::size_t descriptor_size) {
    if (o_result == nullptr && description == nullptr) {
        // Both implementations return null for a null descriptor; G still runs
        // to preserve its refusal semantics and dispatch accounting.
    }
    void *g_result = nullptr;
    bool ok = run_reconstructed_cpu(call, [&](Call &) {
        void *desc = call.snapshot[0].empty() ? nullptr : call.snapshot[0].data();
        if (blend)
            g_result = eu4_gl_live_create_blend_state(nullptr, desc);
        else
            g_result = eu4_gl_live_create_depth_stencil_state(nullptr, desc);
    });
    (void)descriptor_size;
    if (!ok) return;
    if ((o_result == nullptr) != (g_result == nullptr)) {
        stop_shadow("cpu_divergence", call.site, "state creation returned a different result");
        return;
    }
    if (o_result == nullptr) return;
    const auto *o_header = static_cast<const uint8_t *>(o_result);
    const auto *g_header = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(o_result, blend ? kBlendExtent : kDepthExtent)) {
        stop_shadow("cpu_divergence", call.site, "state creation result is unreadable");
        return;
    }
    bool same = true;
    if (blend) {
        const std::size_t offsets[] = {0, 1, 2, 4, 8, 0xc, 0x10, 0x14, 0x18, 0x1c,
                                       0x20, 0x21, 0x22, 0x23};
        for (std::size_t offset : offsets) same = same && o_header[offset] == g_header[offset];
        for (std::size_t offset = 0x24; offset < kBlendExtent; ++offset)
            same = same && o_header[offset] == g_header[offset];
    } else {
        const std::size_t offsets[] = {0, 1, 4, 8, 0xc, 0x10, 0x14, 0x18, 0x1c, 0x20};
        for (std::size_t offset : offsets) same = same && o_header[offset] == g_header[offset];
        for (std::size_t offset = 0x24; offset < kDepthExtent; ++offset)
            same = same && o_header[offset] == g_header[offset];
    }
    if (!same) {
        stop_shadow("cpu_divergence", call.site, "state header differs from the original");
        return;
    }
    add_mapping(o_result, ObjectKind::State, g_result);
}

template <typename Prepare, typename Finish, typename R, typename... Args>
R call_site(int site, uint64_t caller, Prepare prepare, Finish finish,
            R (*original)(Args...), Args... args) {
    if (g_stopped && g_shadow_call_depth == 0) {
        Call call;
        begin_call(call, site, caller, false);
        return original(args...);
    }
    if (g_shadow_call_depth != 0 || g_shadow_phase != 0) {
        Call call;
        begin_call(call, site, caller, true);
        return original(args...);
    }
    uint64_t owner = 0;
    pthread_threadid_np(nullptr, &owner);
    if (g_owner_thread_id == 0) g_owner_thread_id = owner;
    if (owner != g_owner_thread_id) {
        stop_shadow("unsupported_observation", site,
                    "shadow entry occurred on a non-owner thread");
        return original(args...);
    }
    Call call;
    begin_call(call, site, caller, false);
    g_current_caller_rva = caller;
    g_shadow_parent = call.invocation;
    ++g_shadow_call_depth;
    g_shadow_phase = 1;
    const bool prepared = prepare(call);
    if constexpr (std::is_void_v<R>) {
        original(args...);
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        if (prepared && !g_stopped) finish(call);
        end_call(call);
        return;
    } else {
        R result = original(args...);
        g_shadow_phase = 0;
        --g_shadow_call_depth;
        if (prepared && !g_stopped) finish(call, result);
        end_call(call);
        return result;
    }
}

void finish_master(Call &call) {
    if (call.original_master != nullptr)
        compare_master(static_cast<const uint8_t *>(call.original_master),
                       "engine master differs from the original");
}

// ---- state setters -------------------------------------------------------
bool prepare_state_setter(Call &call, void **handle, const void *state, uint32_t field,
                          std::size_t size) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "state-setter handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    void *o_state = const_cast<void *>(state);
    if (o_state == nullptr) {
        o_state = load_pointer(o_master, field);
    }
    void *g_state = lazy_state_object(o_state, size);
    if (o_state != nullptr && g_state == nullptr) {
        stop_shadow("cpu_divergence", call.site, "state object is unreadable");
        return false;
    }
    call.shadow_objects[0] = g_state;
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "engine master is unreadable");
        return false;
    }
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
    snapshot_bytes(call, 0, description, 0x24);
    return true;
}

bool prepare_depth_create(Call &call, const void *description) {
    snapshot_bytes(call, 0, description, 0x28);
    return true;
}

void finish_blend_create(Call &call, void *result) {
    finish_state_create(call, result, true, call.snapshot[0].data(), 0x24);
}

void finish_depth_create(Call &call, void *result) {
    finish_state_create(call, result, false, call.snapshot[0].data(), 0x28);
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
            stop_shadow("missing_implementation", call.site,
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
        stop_shadow("missing_implementation", call.site,
                    "missing producer current shader creation");
        return false;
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
        stop_shadow("missing_implementation", call.site,
                    "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
        return false;
    }
    if (!eu4_live_range_readable(shader, kShaderExtent)) {
        stop_shadow("cpu_divergence", call.site, "shader header is unreadable");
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
            stop_shadow("cpu_divergence", call.site, reason);
            return;
        }
    }
}

bool prepare_destroy_shader(Call &call, void *shader) {
    if (shader == nullptr) return true;
    MappedObject *mapping = find_mapping(shader);
    if (mapping == nullptr || mapping->kind != ObjectKind::Shader) {
        stop_shadow("missing_implementation", call.site,
                    "missing producer shader creation (_GfxCreateShader/_GfxAddVertexShader)");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void finish_destroy_shader(Call &call, void *result, void *shader) {
    (void)result;
    void *shadow = call.shadow_objects[0];
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_destroy_shader(shadow);
    });
    if (!g_stopped && shader != nullptr) remove_mapping(shader);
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

bool texture_readback_supported(const uint8_t *header) {
    const uint32_t format = load_u32(header, 0x30);
    if (format >= 1u && format <= 6u) return false;
    const uint32_t pixel_type = load_u32(header, 0x24);
    const uint32_t pixel_format = load_u32(header, 0x20);
    return pixel_type == 0x1401u &&
           (pixel_format == 0x1908u || pixel_format == 0x80e1u ||
            pixel_format == 0x1907u || pixel_format == 0x80e0u);
}

bool verify_texture_image(const uint8_t *header, uint32_t target, uint32_t level,
                          uint32_t width, uint32_t height, const uint8_t *expected,
                          std::size_t expected_size) {
    if (!texture_readback_supported(header) || expected_size == 0) return true;
    const uint32_t pixel_format = load_u32(header, 0x20);
    const uint32_t pixel_type = load_u32(header, 0x24);
    GLint previous = 0;
    glGetIntegerv(target == 0x0de1u ? GL_TEXTURE_BINDING_2D : GL_TEXTURE_BINDING_CUBE_MAP,
                  &previous);
    glBindTexture(target, load_u32(header, 4));
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    std::vector<uint8_t> pixels(expected_size);
    glGetTexImage(target, static_cast<GLint>(level), pixel_format, pixel_type,
                  expected_size == 0 ? nullptr : pixels.data());
    const bool ok = glGetError() == GL_NO_ERROR &&
                    pixels.size() == expected_size &&
                    (expected_size == 0 || std::memcmp(pixels.data(), expected,
                                                       expected_size) == 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 4);
    glBindTexture(target, static_cast<GLuint>(previous));
    return ok;
}

bool verify_initialized_images(const uint8_t *header, const uint8_t *records,
                               uint32_t count) {
    if (!texture_readback_supported(header)) return true;
    for (uint32_t i = 0; i < count; ++i) {
        const uint8_t *record = records + static_cast<std::size_t>(i) * 0x20u;
        const uint32_t level = load_u32(record, 0);
        const uint32_t face = load_u32(record, 4);
        const uint32_t width = load_u32(record, 8);
        const uint32_t height = load_u32(record, 0xc);
        const uint32_t size = load_u32(record, 0x10);
        const uint8_t *data = static_cast<const uint8_t *>(load_pointer(record, 0x18));
        const uint32_t target = load_u32(header, 0x18) == 0
            ? 0x0de1u : 0x8515u + face;
        if (!verify_texture_image(header, target, level, width, height, data, size))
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
        if (!verify_initialized_images(static_cast<const uint8_t *>(shadow),
                                       call.snapshot[1].data(), count)) {
            stop_shadow("resource_divergence", call.site,
                        "uploaded texture contents differ from the supplied images");
            throw Eu4GlLiveFailure{};
        }
    });
    if (g_stopped) return;
    const auto *o_header = static_cast<const uint8_t *>(header);
    const auto *g_header = static_cast<const uint8_t *>(shadow);
    if (!compare_initialize_header(o_header, g_header)) {
        stop_shadow("cpu_divergence", call.site,
                    "initialized texture header differs from the original");
        return;
    }
    add_mapping(header, ObjectKind::Texture, shadow);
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
        stop_shadow("missing_implementation", call.site,
                    "missing producer texture initialization (_GfxInitializeTexture)");
        return false;
    }
    auto *shadow = static_cast<uint8_t *>(mapping->shadow);
    std::memcpy(shadow + 0x18, static_cast<const uint8_t *>(header) + 0x18,
                kTextureExtent - 0x18);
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
        const auto *shadow = static_cast<const uint8_t *>(call.shadow_objects[0]);
        if (width > 0 && height > 0 &&
            !verify_texture_image(shadow, 0x0de1u, 0, static_cast<uint32_t>(width),
                                  static_cast<uint32_t>(height),
                                  call.snapshot[0].data(), call.snapshot[0].size())) {
            stop_shadow("resource_divergence", call.site,
                        "updated texture contents differ from the supplied pixels");
            throw Eu4GlLiveFailure{};
        }
    });
    if (g_stopped || header == nullptr) return;
    // The original update path leaves header bytes unchanged; G's content
    // readback above establishes the upload effect.
}

bool prepare_clear_texture(Call &call, void *header) {
    if (header == nullptr) return true;
    MappedObject *mapping = find_mapping(header);
    if (mapping == nullptr || !texture_kind(mapping->kind)) {
        stop_shadow("missing_implementation", call.site,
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
    if (!g_stopped && header != nullptr) {
        remove_mapping(header);
        ::operator delete(call.shadow_objects[0]);
    }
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
        stop_shadow("cpu_divergence", call.site,
                    "render-target header differs from the original");
        return;
    }
    add_mapping(result, ObjectKind::Target, g_result);
}

bool prepare_set_render_target(Call &call, void *handle, void *target) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "render-target handle is unreadable");
        return false;
    }
    void *o_master = load_pointer(handle, 0);
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (target != nullptr) {
        MappedObject *mapping = find_mapping(target);
        if (mapping == nullptr ||
            (mapping->kind != ObjectKind::Target && mapping->kind != ObjectKind::Texture)) {
            stop_shadow("missing_implementation", call.site,
                        "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
            return false;
        }
        call.shadow_objects[0] = mapping->shadow;
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "render-target master is unreadable");
        return false;
    }
    reset_master_ptr();
    return true;
}

void finish_set_render_target(Call &call, void *result, void *target) {
    (void)result; (void)target;
    eu4_gl_live_shadow_default_fbo = g_shadow_fbo;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_set_render_target(&g_shadow_master, call.shadow_objects[0]);
    });
    eu4_gl_live_shadow_default_fbo = 0;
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
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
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
                stop_shadow("missing_implementation", call.site,
                            "missing producer fallback texture initialization");
                return false;
            }
            MappedObject *mapping = find_mapping(texture);
            if (mapping == nullptr || !texture_kind(mapping->kind)) {
                stop_shadow("missing_implementation", call.site,
                            "missing producer texture initialization (_GfxInitializeTexture)");
                return false;
            }
            call.object_array[0][i] = mapping->shadow;
        }
        if (samplers != nullptr) {
            call.sampler_array.resize(static_cast<std::size_t>(count) * kGfxSamplerHeaderSize);
            call.object_array[1].resize(count);
            for (uint32_t i = 0; i < count; ++i) {
                if (samplers[i] != nullptr) {
                    if (!eu4_live_range_readable(samplers[i], kGfxSamplerHeaderSize)) {
                        stop_shadow("missing_harness_input", call.site,
                                    "sampler header is unreadable");
                        return false;
                    }
                    auto *dest = call.sampler_array.data() + i * kGfxSamplerHeaderSize;
                    std::memcpy(dest, samplers[i], kGfxSamplerHeaderSize);
                    call.object_array[1][i] = dest;
                } else {
                    call.object_array[1][i] = nullptr;
                }
            }
        }
    }
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "texture master is unreadable");
        return false;
    }
    if ((call.missing_fields & (1u << 5)) != 0) {
        stop_shadow("missing_implementation", call.site,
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
            void *texture = textures[i] != nullptr ? textures[i] : fallback;
            MappedObject *mapping = find_mapping(texture);
            if (mapping == nullptr || !texture_kind(mapping->kind)) continue;
            const uint32_t o_signature =
                *reinterpret_cast<const uint32_t *>(texture);
            const uint32_t g_signature =
                *reinterpret_cast<const uint32_t *>(mapping->shadow);
            if (o_signature != g_signature) {
                stop_shadow("cpu_divergence", call.site,
                            "texture cache signature differs from the original");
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
    if (count != SITE_TOTAL) {
        std::fprintf(stderr, "eu4_gl_shadow: unexpected site count %d\n", count);
        std::_Exit(3);
    }
    static const char *const kSelectors[SITE_TOTAL] = {
        "depth_state", "vertex_buffers", "shader", "set_textures", "draw",
        "draw_indexed", "present", "link_shader", "initialize_texture",
        "update_vertex_buffer", "create_index_buffer", "update_index_buffer",
        "destroy_shader", "begin_scene", "clear_texture",
        "create_render_target_texture", "set_render_target", "clear",
        "set_rasterizer_state", "update_texture", "set_index_buffer", "resolve",
        "set_blend_state", "set_depth_state", "blend_state",
        "create_shader", "add_vertex_shader", "add_pixel_shader",
        "create_vertex_buffer", "destroy_vertex_buffer", "create_rasterizer_state",
        "set_viewport"};
    g_image_base = reinterpret_cast<uint64_t>(image_base);
    g_sites.clear();
    g_sites.resize(static_cast<std::size_t>(count));
    g_index_state.cache = g_index_cache;
    g_index_state.capacity = sizeof g_index_cache / sizeof g_index_cache[0];
    for (int i = 0; i < count; ++i) {
        Site &entry = g_sites[i];
        entry.selector = kSelectors[i];
        entry.symbol = sites[i].symbol;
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
    g_observer.dispatched = reinterpret_cast<decltype(g_observer.dispatched)>(
        resolve("eu4_gl_capture_shadow_dispatched"));
    g_observer.issue = reinterpret_cast<decltype(g_observer.issue)>(
        resolve("eu4_gl_capture_shadow_issue"));
    g_observer.presented = reinterpret_cast<decltype(g_observer.presented)>(
        resolve("eu4_gl_capture_shadow_presented"));
    g_observer.context = reinterpret_cast<decltype(g_observer.context)>(
        resolve("eu4_gl_capture_shadow_context"));
    if (!g_observer.started || !g_observer.entered || !g_observer.dispatched ||
        !g_observer.issue || !g_observer.presented || !g_observer.context) {
        std::fprintf(stderr, "eu4_gl_shadow: observer shadow contract is unavailable\n");
        std::_Exit(3);
    }
    if (g_observer.started(eu4_gl_live_installed, eu4_gl_live_shadow_installed) != 0) {
        std::fprintf(stderr, "eu4_gl_shadow: observer refused shadow start\n");
        std::_Exit(3);
    }
    g_started = true;
}

namespace {

// ---- begin scene ---------------------------------------------------------
bool prepare_begin_scene(Call &call, void *o_master) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "begin-scene master is unreadable");
        return false;
    }
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader != nullptr && (call.missing_fields & 1u) != 0) {
        stop_shadow("missing_implementation", call.site,
                    "missing producer current shader creation");
        return false;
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
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "draw master is unreadable");
        return false;
    }
    const void *target = load_pointer(o_master, kGfxDrawTargetOffset);
    if (target != nullptr && (call.missing_fields & 2u) != 0) {
        stop_shadow("missing_implementation", call.site,
                    "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
        return false;
    }
    const void *shader = load_pointer(o_master, kGfxDrawShaderOffset);
    if (shader == nullptr) {
        reset_master_ptr();
        return true;
    }
    if (call.missing_fields & 1u) {
        stop_shadow("missing_implementation", call.site,
                    "missing producer current shader creation");
        return false;
    }
    for (int slot = 0; slot < static_cast<int>(kGfxVertexSlotCount); ++slot) {
        const void *buffer = load_pointer(o_master, kGfxDrawVertexBuffer0Offset + slot * 8u);
        if (buffer != nullptr && (call.missing_fields & (1u << (12u + slot))) != 0) {
            stop_shadow("missing_implementation", call.site,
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
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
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
            stop_shadow("missing_implementation", call.site,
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
        stop_shadow("missing_implementation", call.site,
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
    MappedObject *mapping = find_mapping(o_buffer);
    if (mapping == nullptr || mapping->kind != kind) {
        stop_shadow("missing_implementation", call.site, producer);
        return false;
    }
    if (!eu4_live_range_readable(o_buffer, size)) {
        stop_shadow("missing_harness_input", call.site, "buffer header is unreadable");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    snapshot_bytes(call, 2, o_buffer, size);
    // Preserve G-owned GL names while refreshing engine header fields.
    auto *shadow = static_cast<uint8_t *>(mapping->shadow);
    if (kind == ObjectKind::VertexBuffer) {
        std::memcpy(shadow, o_buffer, 8);
    } else if (kind == ObjectKind::IndexBuffer) {
        std::memcpy(shadow, o_buffer, 4);
    }
    return true;
}

bool verify_uploaded_buffer(GLenum target, GLuint name, const void *expected,
                            std::size_t expected_size, std::intptr_t offset,
                            bool whole) {
    if (name == 0 || expected_size == 0) return true;
    GLint previous = 0;
    glGetIntegerv(target == GL_ARRAY_BUFFER ? GL_ARRAY_BUFFER_BINDING
                                             : GL_ELEMENT_ARRAY_BUFFER_BINDING,
                  &previous);
    glBindBuffer(target, name);
    GLint size = 0;
    glGetBufferParameteriv(target, GL_BUFFER_SIZE, &size);
    bool ok = size >= 0;
    std::vector<uint8_t> bytes(static_cast<std::size_t>(size));
    if (ok && size > 0) {
        glGetBufferSubData(target, 0, size, bytes.data());
        if (glGetError() != GL_NO_ERROR) ok = false;
    }
    glBindBuffer(target, static_cast<GLuint>(previous));
    if (!ok) return false;
    if (whole) {
        return static_cast<std::size_t>(size) == expected_size &&
               std::memcmp(bytes.data(), expected, expected_size) == 0;
    }
    const std::size_t start = static_cast<std::size_t>(offset);
    if (start > bytes.size() || expected_size > bytes.size() - start) return false;
    return std::memcmp(bytes.data() + start, expected, expected_size) == 0;
}

bool prepare_update_vertex_buffer(Call &call, void **handle, const void *buffer,
                                  const void *data, std::int32_t count_arg,
                                  std::uint32_t offset, std::int32_t mode) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "vertex-upload handle is unreadable");
        return false;
    }
    void *o_master = *handle;
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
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
        stop_shadow("missing_implementation", call.site,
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
        const auto *shadow = static_cast<const uint8_t *>(call.shadow_objects[0]);
        const uint32_t name = load_u32(shadow, kGfxVertexBufferIdentityOffset);
        if (!verify_uploaded_buffer(GL_ARRAY_BUFFER, name,
                call.snapshot[0].data(), call.snapshot[0].size(),
                static_cast<std::intptr_t>(offset), mode == 0)) {
            stop_shadow("resource_divergence", call.site,
                        "updated vertex-buffer contents differ from the supplied payload");
            throw Eu4GlLiveFailure{};
        }
    });
    if (!g_stopped) finish_master(call);
}

// ---- index buffers -------------------------------------------------------
bool prepare_create_index_buffer(Call &call, const void *data, std::uint32_t count) {
    const std::uint64_t bytes = static_cast<std::uint64_t>(count) * 2u;
    if (bytes > SIZE_MAX || (count != 0 && (data == nullptr ||
        !eu4_live_range_readable(data, static_cast<std::size_t>(bytes))))) {
        stop_shadow("missing_harness_input", call.site, "index payload is unreadable");
        return false;
    }
    if (bytes != 0) snapshot_bytes(call, 0, data, static_cast<std::size_t>(bytes));
    return true;
}

void finish_create_index_buffer(Call &call, void *result, std::uint32_t count) {
    eu4_gl_live_shadow_index_state = &g_index_state;
    void *g_result = nullptr;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        MappedObject *previous = find_mapping(result);
        if (previous != nullptr && previous->kind == ObjectKind::IndexBuffer) {
            const uint32_t old_name = load_u32(previous->shadow, 4);
            if (old_name != 0) glDeleteBuffers(1, &old_name);
            if (g_index_state.top < g_index_state.capacity && g_index_state.cache != nullptr)
                g_index_state.cache[g_index_state.top++] = previous->shadow;
            remove_mapping(result);
        }
        g_result = eu4_gl_live_create_index_buffer(nullptr,
            call.snapshot[0].empty() ? nullptr : call.snapshot[0].data(), count);
        const auto *shadow = static_cast<const uint8_t *>(g_result);
        if (g_result != nullptr && !verify_uploaded_buffer(GL_ELEMENT_ARRAY_BUFFER,
                load_u32(shadow, 4), call.snapshot[0].data(), call.snapshot[0].size(), 0, true)) {
            stop_shadow("resource_divergence", call.site,
                        "created index-buffer contents differ from the supplied payload");
            throw Eu4GlLiveFailure{};
        }
    });
    eu4_gl_live_shadow_index_state = nullptr;
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        stop_shadow("cpu_divergence", call.site, "index-buffer creation returned a different identity");
        return;
    }
    if (result == nullptr) return;
    if (load_u32(result, 0) != load_u32(g_result, 0) ||
        (load_u32(result, 4) == 0) != (load_u32(g_result, 4) == 0)) {
        stop_shadow("cpu_divergence", call.site, "index-buffer header differs from the original");
        return;
    }
    add_mapping(result, ObjectKind::IndexBuffer, g_result);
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
        const auto *shadow = static_cast<const uint8_t *>(call.shadow_objects[0]);
        if (!verify_uploaded_buffer(GL_ELEMENT_ARRAY_BUFFER, load_u32(shadow, 4),
                call.snapshot[0].data(), call.snapshot[0].size(), 0, true)) {
            stop_shadow("resource_divergence", call.site,
                        "updated index-buffer contents differ from the supplied payload");
            throw Eu4GlLiveFailure{};
        }
    });
}

bool prepare_set_index_buffer(Call &call, void *handle, void *buffer) {
    if (handle == nullptr || !eu4_live_range_readable(handle, sizeof(void *))) {
        stop_shadow("missing_harness_input", call.site, "index-binding handle is unreadable");
        return false;
    }
    void *o_master = load_pointer(handle, 0);
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (buffer != nullptr) {
        MappedObject *mapping = find_mapping(buffer);
        if (mapping == nullptr || mapping->kind != ObjectKind::IndexBuffer) {
            stop_shadow("missing_implementation", call.site,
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
        stop_shadow("missing_implementation", call.site,
                    "missing producer render-target creation (_GfxCreateRenderTargetTexture)");
        return false;
    }
    call.shadow_objects[0] = mapping->shadow;
    return true;
}

void finish_resolve(Call &call) {
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        eu4_gl_live_resolve(nullptr, call.shadow_objects[0]);
    });
}

// ---- present -------------------------------------------------------------
bool prepare_present(Call &call, void *o_master) {
    if (o_master == nullptr || !eu4_live_range_readable(o_master, kMasterExtent)) return false;
    if (!sync_master(call, o_master)) {
        stop_shadow("cpu_divergence", call.site, "present master is unreadable");
        return false;
    }
    reset_master_ptr();
    return true;
}

bool read_shadow_frame(std::vector<uint8_t> &pixels, uint32_t &width, uint32_t &height) {
    if (!g_shadow_default_ready) return false;
    width = g_shadow_width;
    height = g_shadow_height;
    const std::uint64_t bytes64 = static_cast<std::uint64_t>(width) * height * 4u;
    if (bytes64 > SIZE_MAX || bytes64 == 0) return false;
    pixels.resize(static_cast<std::size_t>(bytes64));
    GLuint read_fbo = g_shadow_fbo;
    GLuint temporary_fbo = 0, temporary_color = 0;
    GLint previous_read = 0;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &previous_read);
    if (g_shadow_samples > 1) {
        glGenFramebuffers(1, &temporary_fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, temporary_fbo);
        glGenRenderbuffers(1, &temporary_color);
        glBindRenderbuffer(GL_RENDERBUFFER, temporary_color);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8,
                              static_cast<GLsizei>(width), static_cast<GLsizei>(height));
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_RENDERBUFFER,
                                  temporary_color);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
            glDeleteRenderbuffers(1, &temporary_color);
            glDeleteFramebuffers(1, &temporary_fbo);
            return false;
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER, g_shadow_fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, temporary_fbo);
        glBlitFramebuffer(0, 0, static_cast<GLint>(width), static_cast<GLint>(height),
                          0, 0, static_cast<GLint>(width), static_cast<GLint>(height),
                          GL_COLOR_BUFFER_BIT, GL_NEAREST);
        read_fbo = temporary_fbo;
    }
    glBindFramebuffer(GL_READ_FRAMEBUFFER, read_fbo);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, static_cast<GLsizei>(width), static_cast<GLsizei>(height),
                 GL_BGRA, GL_UNSIGNED_BYTE, pixels.data());
    const bool ok = glGetError() == GL_NO_ERROR;
    glBindFramebuffer(GL_READ_FRAMEBUFFER, static_cast<GLuint>(previous_read));
    if (temporary_fbo != 0) {
        glDeleteRenderbuffers(1, &temporary_color);
        glDeleteFramebuffers(1, &temporary_fbo);
    }
    return ok;
}

void finish_present(Call &call, int result) {
    (void)result;
    std::vector<uint8_t> pixels;
    uint32_t width = 0, height = 0;
    bool frame_ok = false;
    char digest[65] = {};
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        frame_ok = read_shadow_frame(pixels, width, height) &&
                   eu4_sha256_bytes(pixels.data(), pixels.size(), digest);
        if (!frame_ok) throw Eu4GlLiveFailure{};
    });
    if (g_stopped) return;
    if (!frame_ok) {
        stop_shadow("missing_harness_input", call.site, "shadow presentation readback failed");
        return;
    }
    if (g_observer.presented == nullptr) return;
    const int comparison = g_observer.presented(digest, width, height);
    if (comparison == 1)
        stop_shadow("frame_divergence", call.site, "completed G frame differs from O");
    else if (comparison < 0)
        stop_shadow("missing_harness_input", call.site, "corresponding O presentation is missing");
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
        [&](Call &c, void *r) { finish_depth_create(c, r); },
        original, handle, description);
}

extern "C" void *eu4_gl_shadow_create_blend_state(void *handle, const void *description) {
    (void)handle;
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_BLEND_STATE));
    return call_site(SITE_BLEND_STATE, caller,
        [&](Call &c) { return prepare_blend_create(c, description); },
        [&](Call &c, void *r) { finish_blend_create(c, r); },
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
        [&](Call &c, void *r) { finish_create_index_buffer(c, r, count); },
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

void finish_missing(Call &call) {
    char reason[192] = {};
    const Site &entry = g_sites[call.site];
    std::snprintf(reason, sizeof reason, "missing implementation for %s", entry.symbol);
    stop_shadow("missing_implementation", call.site, reason);
}

bool prepare_raster_create(Call &call, const void *description) {
    snapshot_bytes(call, 0, description, kGfxRasterDescriptorSize);
    return true;
}

void finish_raster_create(Call &call, void *result) {
    void *g_result = nullptr;
    run_reconstructed_cpu(call, [&](Call &) {
        g_result = gfx_create_rasterizer_state(call.snapshot[0].empty()
                                                   ? nullptr : call.snapshot[0].data());
    });
    if (g_stopped) return;
    if ((result == nullptr) != (g_result == nullptr)) {
        stop_shadow("cpu_divergence", call.site, "rasterizer-state creation result differs");
        return;
    }
    if (result == nullptr) return;
    const auto *o = static_cast<const uint8_t *>(result);
    const auto *g = static_cast<const uint8_t *>(g_result);
    if (!eu4_live_range_readable(result, kRasterExtent)) {
        stop_shadow("cpu_divergence", call.site, "rasterizer-state result is unreadable");
        return;
    }
    const std::size_t fields[] = {0, 4, 8, 0xc, 0xd};
    for (std::size_t offset : fields) {
        if (o[offset] != g[offset]) {
            stop_shadow("cpu_divergence", call.site, "rasterizer-state header differs");
            return;
        }
    }
    for (std::size_t offset = 0x10; offset < 0x10 + kGfxRasterDescriptorSize; ++offset) {
        if (o[offset] != g[offset]) {
            stop_shadow("cpu_divergence", call.site, "rasterizer-state descriptor differs");
            return;
        }
    }
    add_mapping(result, ObjectKind::State, g_result);
}

}  // namespace

extern "C" void *eu4_gl_shadow_missing_create_shader(void *handle) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *)>(original_for(SITE_CREATE_SHADER));
    return call_site(SITE_CREATE_SHADER, caller,
        [&](Call &) { return true; },
        [&](Call &c, void *) { finish_missing(c); },
        original, handle);
}

extern "C" int eu4_gl_shadow_missing_add_vertex_shader(void *unused, void *shader,
                                                       const char *source) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *, void *, const char *)>(
        original_for(SITE_ADD_VERTEX_SHADER));
    return call_site(SITE_ADD_VERTEX_SHADER, caller,
        [&](Call &) { return true; },
        [&](Call &c, int) { finish_missing(c); },
        original, unused, shader, source);
}

extern "C" int eu4_gl_shadow_missing_add_pixel_shader(void *unused, void *shader,
                                                      const char *source) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<int (*)(void *, void *, const char *)>(
        original_for(SITE_ADD_PIXEL_SHADER));
    return call_site(SITE_ADD_PIXEL_SHADER, caller,
        [&](Call &) { return true; },
        [&](Call &c, int) { finish_missing(c); },
        original, unused, shader, source);
}

extern "C" void *eu4_gl_shadow_missing_create_vertex_buffer(void *handle, const void *data,
                                                            std::uint32_t size,
                                                            std::uint32_t stride,
                                                            std::uint32_t usage,
                                                            const char *name) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *, std::uint32_t,
                                               std::uint32_t, std::uint32_t,
                                               const char *)>(
        original_for(SITE_CREATE_VERTEX_BUFFER));
    return call_site(SITE_CREATE_VERTEX_BUFFER, caller,
        [&](Call &) { return true; },
        [&](Call &c, void *) { finish_missing(c); },
        original, handle, data, size, stride, usage, name);
}

extern "C" void eu4_gl_shadow_missing_destroy_vertex_buffer(void *header) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *)>(
        original_for(SITE_DESTROY_VERTEX_BUFFER));
    call_site(SITE_DESTROY_VERTEX_BUFFER, caller,
        [&](Call &) { return true; },
        [&](Call &c) { finish_missing(c); },
        original, header);
}

extern "C" void *eu4_gl_shadow_create_rasterizer_state(void *handle,
                                                        const void *description) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void *(*)(void *, const void *)>(
        original_for(SITE_CREATE_RASTERIZER_STATE));
    return call_site(SITE_CREATE_RASTERIZER_STATE, caller,
        [&](Call &c) { return prepare_raster_create(c, description); },
        [&](Call &c, void *r) { finish_raster_create(c, r); },
        original, handle, description);
}

extern "C" void eu4_gl_shadow_missing_set_viewport(void *handle, const void *rectangle) {
    uint64_t caller = caller_rva(__builtin_return_address(0));
    auto original = reinterpret_cast<void (*)(void *, const void *)>(
        original_for(SITE_SET_VIEWPORT));
    call_site(SITE_SET_VIEWPORT, caller,
        [&](Call &) { return true; },
        [&](Call &c) { finish_missing(c); },
        original, handle, rectangle);
}

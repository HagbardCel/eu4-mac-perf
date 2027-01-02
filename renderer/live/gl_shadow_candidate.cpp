// The reconstructed-OpenGL candidate of the shadow: its private drawable and context,
// and how its objects are read back.

#include "live/eu4_gl_shadow_internal.h"

#include <cstdio>
#include <cstring>
#include <dlfcn.h>
#include <utility>

extern "C" void eu4_gl_live_shutdown_body(void *master, void (*delete_context)(void *),
                                          void (*free_master)(void *), void *master_slot);

namespace eu4::gl_shadow {

using namespace eu4::re::gfx;

CGLContextObj g_shadow_context = nullptr;
static Eu4GlNativeDrawable *g_shadow_drawable = nullptr;

void *(*g_optional_body)(const char *name) =
    [](const char *name) { return dlsym(RTLD_SELF, name); };

bool candidate_opened() { return g_shadow_drawable != nullptr && g_shadow_context != nullptr; }

bool candidate_activate() {
    return candidate_opened() && eu4_gl_native_drawable_make_current(g_shadow_drawable) != 0;
}

// Runs `body` in the candidate's context and returns to the caller's.
template <typename Body>
static bool in_context(Body body) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    const CGLContextObj previous = CGLGetCurrentContext();
    if (previous == g_shadow_context && previous != nullptr) return body();
    if (previous == nullptr)
        stop_restoration_failure(site, "original context unavailable");
    if (!candidate_activate()) stop_restoration_failure(site, "context activation failed");
    const bool ok = body();
    if (CGLSetCurrentContext(previous) != kCGLNoError)
        stop_restoration_failure(site, "context restoration failed");
    return ok;
}

bool candidate_open(Eu4GlDrawableSpec &drawable, char *reason, std::size_t reason_size) {
    if (eu4_gl_native_drawable_open(&drawable, &g_shadow_drawable, reason, reason_size) !=
        EU4_OK) {
        if (g_shadow_drawable != nullptr) eu4_gl_native_drawable_close(&g_shadow_drawable);
        return false;
    }
    g_shadow_context =
        static_cast<CGLContextObj>(eu4_gl_native_drawable_context(g_shadow_drawable));
    if (g_observer.context != nullptr) g_observer.context(g_shadow_context);
    return true;
}

static bool extension_listed(const char *extensions, const char *name) {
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

bool candidate_initialize(uint8_t *master) {
    return in_context([&] {
        if (!query_shadow_capabilities(master + kGfxMasterCapsOffset)) return false;
        // The engine reads its state snapshots from a context in its initial state.
        if (g_image_base != 0)
            for (const auto &[rva, offset] :
                 {std::pair{kRvaGetOpenGLContextRasterizerState, kGfxMasterRasterSnapshotOffset},
                  std::pair{kRvaGetOpenGLContextDepthStencilState, kGfxMasterDepthSnapshotOffset},
                  std::pair{kRvaGetOpenGLContextBlendState, kGfxMasterBlendSnapshotOffset}})
                reinterpret_cast<void (*)(void *)>(g_image_base + rva)(master + offset);
        std::memcpy(master + kGfxMasterBackendContextOffset, &g_shadow_context,
                    sizeof g_shadow_context);
        return true;
    });
}

bool candidate_set_srgb(bool enabled) {
    return in_context([&] {
        (enabled ? glEnable : glDisable)(GL_FRAMEBUFFER_SRGB);
        return true;
    });
}

void candidate_complete() { glFinish(); }

bool candidate_present(std::vector<uint8_t> &frame) {
    if (!candidate_opened()) return false;
    const bool ok = eu4_gl_read_framebuffer_color(
                        0, GL_BACK, static_cast<GLint>(g_shadow_width),
                        static_cast<GLint>(g_shadow_height), 1, GL_RGBA8, frame.data()) ==
                    GL_NO_ERROR;
    eu4_gl_native_drawable_flush(g_shadow_drawable);
    return ok;
}

// The original's shutdown destroys its own context; this one exists until here.
bool candidate_shutdown() {
    eu4_gl_live_shutdown_body(
        g_master.data(),
        [](void *) {
            eu4_gl_native_drawable_close(&g_shadow_drawable);
            g_shadow_context = nullptr;
        },
        [](void *) { g_master.clear(); }, &g_shadow_master);
    return true;
}

bool candidate_buffer(const void *header, std::size_t name_offset, GLenum target, std::size_t,
                      std::vector<uint8_t> &out) {
    return in_context([&] { return read_gl_buffer(target, load_u32(header, name_offset), out); });
}

bool candidate_texture(const uint8_t *header, GLenum target, uint32_t level,
                       Eu4GlTextureLevel &descriptor, std::vector<uint8_t> &out, char *why,
                       std::size_t why_size) {
    return in_context([&] {
        return read_gl_texture(load_u32(header, 4), target, level, descriptor, out, why,
                               why_size);
    });
}

bool candidate_target(std::vector<uint8_t> &out) {
    return in_context([&] { return read_gl_target(out); });
}

bool candidate_scissor(GLint (&box)[4]) {
    glGetIntegerv(GL_SCISSOR_BOX, box);
    return true;
}

bool candidate_buffer_exists(uint32_t name) { return name != 0 && glIsBuffer(name) == GL_TRUE; }

void candidate_delete_index_buffer(void *header) {
    const GLuint name = load_u32(header, 4);
    glDeleteBuffers(1, &name);
}

}  // namespace eu4::gl_shadow

using namespace eu4::gl_shadow;

// Replay diagnosis after a drawing call: `visit` runs in the candidate's context, and
// `pixels`, unless null, receives the bound color target, known by its framebuffer
// and attachment and valid until the next call. It stays null if it cannot be read.
extern "C" __attribute__((visibility("default")))
int eu4_gl_shadow_target(uint64_t *identity, const uint8_t **pixels, std::size_t *size,
                         void (*visit)(void)) {
    static std::vector<uint8_t> target;
    return candidate_opened() && in_context([&] {
        visit();
        GLint framebuffer = 0, attached = 0;
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &framebuffer);
        if (framebuffer != 0)
            glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                                  GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME,
                                                  &attached);
        *identity = static_cast<uint64_t>(framebuffer) << 32 | static_cast<uint32_t>(attached);
        if (pixels != nullptr && read_gl_target(target)) {
            *pixels = target.data();
            *size = target.size();
        }
        return true;
    });
}

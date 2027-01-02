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

#include "live/eu4_gl_shadow_internal.h"
#include "live/live_patch.h"

using namespace eu4::shadow;

namespace eu4::gl_shadow {

using namespace eu4::shadow;
using namespace eu4::re::gfx;

CGLContextObj g_shadow_context = nullptr;
Eu4GlNativeDrawable *g_shadow_drawable = nullptr;
Eu4GlDrawableSpec g_shadow_drawable_spec = {};
CGLContextObj g_original_context = nullptr;
uint32_t g_shadow_width = 0;
uint32_t g_shadow_height = 0;
int (*g_shadow_drawable_observer)(Eu4GlDrawableSpec *drawable) = nullptr;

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
    record_value(EU4_VALUE_DRAWABLE, drawable, sizeof *drawable);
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

bool require_shadow_drawable(Call &call, bool force) {
    // Whether the original's drawable changed is an observation too: a replay
    // follows the recording, never its stand-in context.
    std::vector<uint8_t> recalled;
    if (g_shadow_drawable != nullptr && !force &&
        (g_observer.recall != nullptr
             ? recall_value(EU4_VALUE_SRGB, recalled, 1)
             : !drawable_extent_changed() && !drawable_attachment_changed())) {
        const uint8_t srgb = recalled.empty() ? glIsEnabled(GL_FRAMEBUFFER_SRGB) : recalled[0];
        record_value(EU4_VALUE_SRGB, &srgb, 1);
        if (srgb != g_shadow_drawable_spec.framebuffer_srgb) {
            if (!apply_shadow_framebuffer_srgb(call, srgb != 0)) return false;
            g_shadow_drawable_spec.framebuffer_srgb = srgb;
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

Eu4GlCompressedRead compressed_texture_read_entry() {
    if (g_image_base != 0) {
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
    const bool original = context == g_original_context;
    if (original && g_observer.recall != nullptr) return recall_value(EU4_VALUE_BUFFER, out);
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
    if (original && ok) record_value(EU4_VALUE_BUFFER, out.data(), out.size());
    return ok;
}

bool read_texture_content(CGLContextObj context, const uint8_t *header, GLenum target,
                          uint32_t level, Eu4GlTextureLevel &descriptor,
                          std::vector<uint8_t> &out, char *why, size_t why_size) {
    if (why != nullptr && why_size != 0) why[0] = '\0';
    descriptor = {};
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    const bool original = context == g_original_context;
    if (original && g_observer.recall != nullptr) {
        std::vector<uint8_t> recalled;
        if (!recall_value(EU4_VALUE_TEXTURE, recalled, sizeof descriptor)) return false;
        std::memcpy(&descriptor, recalled.data(), sizeof descriptor);
        return recall_value(EU4_VALUE_TEXTURE, out, descriptor.payload);
    }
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
    if (original && ok) {
        record_value(EU4_VALUE_TEXTURE, &descriptor, sizeof descriptor);
        record_value(EU4_VALUE_TEXTURE, out.data(), out.size());
    }
    return ok;
}

static bool read_bound_target(std::vector<uint8_t> &out) {
    while (glGetError() != GL_NO_ERROR) {}
    GLint framebuffer = 0, width = 0, height = 0, samples = 0, format = GL_RGBA8;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &framebuffer);
    GLenum read_buffer = GL_BACK;
    if (framebuffer == 0) {
        width = static_cast<GLint>(g_shadow_width);
        height = static_cast<GLint>(g_shadow_height);
    } else {
        read_buffer = GL_COLOR_ATTACHMENT0;
        GLint type = 0, name = 0, level = 0, face = 0, previous = 0;
        const auto attachment = [](GLenum query, GLint *value) {
            glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                                  GL_COLOR_ATTACHMENT0, query, value);
        };
        attachment(GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE, &type);
        attachment(GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &name);
        if (type == GL_RENDERBUFFER) {
            glGetIntegerv(GL_RENDERBUFFER_BINDING, &previous);
            glBindRenderbuffer(GL_RENDERBUFFER, static_cast<GLuint>(name));
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_WIDTH, &width);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_HEIGHT, &height);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_SAMPLES, &samples);
            glGetRenderbufferParameteriv(GL_RENDERBUFFER,
                                         GL_RENDERBUFFER_INTERNAL_FORMAT, &format);
            glBindRenderbuffer(GL_RENDERBUFFER, static_cast<GLuint>(previous));
        } else if (type == GL_TEXTURE) {
            attachment(GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL, &level);
            attachment(GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_CUBE_MAP_FACE, &face);
            if (face != 0) return false;
            glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous);
            glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(name));
            glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_WIDTH, &width);
            glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_HEIGHT, &height);
            glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_INTERNAL_FORMAT,
                                     &format);
            glBindTexture(GL_TEXTURE_2D, static_cast<GLuint>(previous));
        } else {
            return false;
        }
    }
    // A write to any other draw buffer would go unread.
    GLint draw_buffers = 0;
    glGetIntegerv(GL_MAX_DRAW_BUFFERS, &draw_buffers);
    for (GLint i = 0; i < draw_buffers; ++i) {
        GLint drawn = GL_NONE;
        glGetIntegerv(static_cast<GLenum>(GL_DRAW_BUFFER0 + i), &drawn);
        const bool read = framebuffer == 0 ? drawn == GL_BACK || drawn == GL_BACK_LEFT
                                           : drawn == GL_COLOR_ATTACHMENT0;
        if (i == 0 ? !read : drawn != GL_NONE) return false;
    }
    // Reading through RGBA8 would hide differences in any wider format.
    if (format != GL_RGBA8 && format != GL_RGB8 && format != GL_SRGB8_ALPHA8 &&
        format != GL_RGBA && format != GL_RGB)
        return false;
    if (width <= 0 || height <= 0 || width > 8192 || height > 8192 ||
        glGetError() != GL_NO_ERROR)
        return false;
    // The extent follows the pixels, so equality covers it.
    const uint32_t extent[2] = {static_cast<uint32_t>(width), static_cast<uint32_t>(height)};
    const std::size_t pixels = std::size_t{extent[0]} * extent[1] * 4u;
    out.resize(pixels + sizeof extent);
    std::memcpy(out.data() + pixels, extent, sizeof extent);
    return eu4_gl_read_framebuffer_color(
               static_cast<GLuint>(framebuffer), read_buffer, width, height, samples,
               static_cast<GLenum>(format), out.data()) == GL_NO_ERROR;
}

bool read_draw_target(CGLContextObj context, bool original, std::vector<uint8_t> &out) {
    const int site = g_active_call != nullptr ? g_active_call->site : -1;
    if (original && g_observer.recall != nullptr) return recall_value(EU4_VALUE_TARGET, out);
    CGLContextObj previous = CGLGetCurrentContext();
    if (previous == nullptr) return false;
    if (context != previous && !enter_context(context, site, &previous)) return false;
    const bool ok = read_bound_target(out);
    if (context != previous && !leave_context(previous, site)) return false;
    if (original && ok) record_value(EU4_VALUE_TARGET, out.data(), out.size());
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

}  // namespace eu4::gl_shadow

using namespace eu4::gl_shadow;

namespace eu4::shadow {

using namespace eu4::gl_shadow;

const std::size_t kBackendMasterExtent = kMasterExtent;

bool backend_begin_scope(void **saved) {
    CGLContextObj context = nullptr;
    if (!begin_shadow_scope(&context)) return false;
    *saved = context;
    return true;
}

bool backend_end_scope(void *saved) {
    return end_shadow_scope(static_cast<CGLContextObj>(saved));
}

void backend_arm_reconstruction() {
    eu4_gl_live_shadow_trap = true;
    eu4_gl_live_shadow_reason[0] = '\0';
    g_shadow_phase = 2;
}

void backend_disarm_reconstruction() {
    eu4_gl_live_shadow_trap = false;
    g_shadow_phase = 0;
}

const char *backend_reconstruction_reason() { return eu4_gl_live_shadow_reason; }

bool backend_owns_object(uint32_t kind) {
    return kind != ObjectKind::ConstantBuffer;
}

void backend_on_release(void *object, uint32_t kind, void *shadow) {
    remember_stale_master_binding(object, kind, shadow);
}

}  // namespace eu4::shadow

extern "C" {
extern char eu4_gl_live_installed[8192];
extern char eu4_gl_live_shadow_installed[8192];
}

// Site table, adapter state and observer. Live installation and offline replay
// differ only in where the originals and the observations come from.
extern "C" __attribute__((visibility("default")))
void eu4_gl_shadow_bind(const Eu4LiveSite *sites, void *const *originals, int count) {
    if (count != SITE_COUNT) {
        std::fprintf(stderr, "eu4_gl_shadow: unexpected site count %d\n", count);
        std::_Exit(3);
    }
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
        entry.original = originals[i];
        if (entry.original == nullptr) {
            std::fprintf(stderr, "eu4_gl_shadow: missing original trampoline for %s\n",
                         entry.selector);
            std::_Exit(3);
        }
    }
    auto resolve = [](const char *name) { return dlsym(RTLD_DEFAULT, name); };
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
    if (!g_observer.entered || !g_observer.left || !g_observer.outcome ||
        !g_observer.issue || !g_observer.presented || !g_observer.context ||
        !g_shadow_drawable_observer || !g_observer.incomplete) {
        std::fprintf(stderr, "eu4_gl_shadow: observer shadow contract is unavailable\n");
        std::_Exit(3);
    }
}

// Replay answers recorded original observations instead of querying them.
extern "C" __attribute__((visibility("default")))
void eu4_gl_shadow_replay(decltype(ObserverApi::recall) recall) {
    g_observer.recall = recall;
}

// Replay diagnosis after a drawing call: `visit` runs in the candidate's context, and
// `pixels`, unless null, receives the bound color target, known by its framebuffer
// and attachment and valid until the next call. It stays null if it cannot be read.
extern "C" __attribute__((visibility("default")))
int eu4_gl_shadow_target(uint64_t *identity, const uint8_t **pixels, std::size_t *size,
                         void (*visit)(void)) {
    static std::vector<uint8_t> target;
    CGLContextObj previous = nullptr;
    if (g_shadow_context == nullptr || !enter_context(g_shadow_context, -1, &previous)) return 0;
    visit();
    GLint framebuffer = 0, attached = 0;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &framebuffer);
    if (framebuffer != 0)
        glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                              GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME, &attached);
    *identity = static_cast<uint64_t>(framebuffer) << 32 | static_cast<uint32_t>(attached);
    if (pixels != nullptr && read_bound_target(target)) {
        *pixels = target.data();
        *size = target.size();
    }
    return leave_context(previous, -1);
}

extern "C" void eu4_gl_shadow_install_complete(const Eu4PatchTx *tx,
                                               const Eu4LiveSite *sites,
                                               int count, uint8_t *image_base) {
    g_image_base = reinterpret_cast<uint64_t>(image_base);
    std::vector<void *> originals;
    for (int i = 0; i < count; ++i)
        originals.push_back(eu4_patch_original(
            tx, reinterpret_cast<uintptr_t>(image_base + sites[i].rva)));
    eu4_gl_shadow_bind(sites, originals.data(), count);
    auto resolve = [](const char *name) { return dlsym(RTLD_DEFAULT, name); };
    g_observer.started = reinterpret_cast<decltype(g_observer.started)>(
        resolve("eu4_gl_capture_shadow_start"));
    g_observer.record = reinterpret_cast<decltype(g_observer.record)>(
        resolve("eu4_gl_capture_shadow_record"));
    if (!g_observer.started || !g_observer.record) {
        std::fprintf(stderr, "eu4_gl_shadow: observer shadow contract is unavailable\n");
        std::_Exit(3);
    }
    if (g_observer.started(eu4_gl_live_installed, eu4_gl_live_shadow_installed) != 0) {
        std::fprintf(stderr, "eu4_gl_shadow: observer refused shadow start\n");
        std::_Exit(3);
    }
}


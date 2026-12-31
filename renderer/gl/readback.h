#ifndef EU4_GL_READBACK_H
#define EU4_GL_READBACK_H

#include "backend.h"
#include "draw_semantics.h"

#include <stdarg.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>

#ifdef __cplusplus
extern "C"
#endif
Eu4Status gl_read_texture(Eu4GlResources *resources, uint32_t index, int32_t level,
                         uint8_t *pixels, char *reason, size_t reason_size);

typedef struct {
    GLint values[5];
    GLint buffer;
} PackState;

static inline void begin_tight_pack(PackState *state) {
    const GLenum keys[5] = {GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH,
                            GL_PACK_SKIP_PIXELS, GL_PACK_SKIP_ROWS,
                            GL_PACK_SWAP_BYTES};
    for (size_t i = 0; i < 5; i++) glGetIntegerv(keys[i], &state->values[i]);
    glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &state->buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], i == 0 ? 1 : 0);
}

static inline void end_tight_pack(const PackState *state) {
    const GLenum keys[5] = {GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH,
                            GL_PACK_SKIP_PIXELS, GL_PACK_SKIP_ROWS,
                            GL_PACK_SWAP_BYTES};
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], state->values[i]);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)state->buffer);
}

static inline GLenum read_bound_color(GLsizei width, GLsizei height, void *pixels) {
    PackState pack;
    begin_tight_pack(&pack);
    glReadPixels(0, 0, width, height, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    end_tight_pack(&pack);
    return glGetError();
}

static inline GLenum read_bound_texture(GLenum target, GLint level, void *pixels) {
    PackState pack;
    begin_tight_pack(&pack);
    glGetTexImage(target, level, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    end_tight_pack(&pack);
    return glGetError();
}

/* Bound-level descriptor and checked texture read shared by live observation
 * and the shadow. Compressed formats are sized from the driver's actual
 * GL_TEXTURE_COMPRESSED_IMAGE_SIZE and format, never from an engine header. */
#define EU4_GL_READBACK_MAX_EXTENT 8192u
#define EU4_GL_READBACK_MAX_IMAGE_BYTES (128u * 1024u * 1024u)

typedef struct {
    GLint width;
    GLint height;
    GLint format;
    uint32_t row_bytes;
    uint64_t payload;
    bool compressed;
} Eu4GlTextureLevel;

typedef void (*Eu4GlCompressedRead)(GLenum target, GLint level, void *pixels);

static inline Eu4Status eu4_gl_readback_fail(Eu4Status status, char *reason,
                                             size_t reason_size,
                                             const char *format, ...) {
    if (reason != NULL && reason_size > 0) {
        va_list arguments;
        va_start(arguments, format);
        vsnprintf(reason, reason_size, format, arguments);
        va_end(arguments);
    }
    return status;
}

static inline Eu4Status eu4_gl_readback_drain(Eu4Status status, char *reason,
                                              size_t reason_size) {
    GLenum first = GL_NO_ERROR;
    for (GLenum error = glGetError(); error != GL_NO_ERROR;
         error = glGetError()) {
        if (first == GL_NO_ERROR) first = error;
    }
    if (first == GL_NO_ERROR || status != EU4_OK) return status;
    return eu4_gl_readback_fail(EU4_EXECUTION_ERROR, reason, reason_size,
                                "observation_gl_error 0x%x", (unsigned)first);
}

/* Validate a driver-observed level format/extent and optional compressed byte
 * size before any allocation or read. An unallocated level (zero width or
 * height) returns EU4_OK with a zero descriptor for the caller to skip. */
static inline Eu4Status eu4_gl_bound_texture_level(
        uint32_t format, GLint width, GLint height, GLint compressed_size,
        bool compressed_size_observed, Eu4GlTextureLevel *descriptor,
        char *reason, size_t reason_size) {
    if (descriptor == NULL) {
        return eu4_gl_readback_fail(EU4_INVALID_INPUT, reason, reason_size,
                                    "texture level descriptor is missing");
    }
    *descriptor = (Eu4GlTextureLevel){0};
    if (width <= 0 || height <= 0) return EU4_OK;
    if (width > (GLint)EU4_GL_READBACK_MAX_EXTENT ||
        height > (GLint)EU4_GL_READBACK_MAX_EXTENT) {
        return eu4_gl_readback_fail(EU4_UNSUPPORTED, reason, reason_size,
                                    "attachment_extent_unsupported");
    }
    uint32_t row_bytes = 0;
    uint64_t payload = 0;
    if (!eu4_gfx_texture_extent(format, (uint32_t)width, (uint32_t)height,
                                &row_bytes, &payload) ||
        payload == 0 || payload > EU4_GL_READBACK_MAX_IMAGE_BYTES) {
        return eu4_gl_readback_fail(EU4_UNSUPPORTED, reason, reason_size,
                                    "unsupported_texture_format");
    }
    const bool compressed = eu4_gfx_compressed_format(format);
    if (compressed && (!compressed_size_observed || compressed_size <= 0 ||
                       (uint64_t)compressed_size != payload)) {
        return eu4_gl_readback_fail(EU4_UNSUPPORTED, reason, reason_size,
                                    "compressed_texture_extent_mismatch");
    }
    descriptor->width = width;
    descriptor->height = height;
    descriptor->format = (GLint)format;
    descriptor->row_bytes = row_bytes;
    descriptor->payload = payload;
    descriptor->compressed = compressed;
    return EU4_OK;
}

static inline Eu4Status eu4_gl_query_texture_level(
        GLenum target, GLint level, Eu4GlTextureLevel *descriptor,
        char *reason, size_t reason_size) {
    GLint width = 0, height = 0, format = 0;
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_WIDTH, &width);
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_HEIGHT, &height);
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_INTERNAL_FORMAT, &format);
    Eu4Status status = eu4_gl_readback_drain(EU4_OK, reason, reason_size);
    if (status != EU4_OK) return status;
    bool compressed_observed = false;
    GLint compressed_size = 0;
    if (width > 0 && height > 0 && eu4_gfx_compressed_format((uint32_t)format)) {
        glGetTexLevelParameteriv(target, level, GL_TEXTURE_COMPRESSED_IMAGE_SIZE,
                                 &compressed_size);
        status = eu4_gl_readback_drain(EU4_OK, reason, reason_size);
        if (status != EU4_OK) return status;
        compressed_observed = true;
    }
    return eu4_gl_bound_texture_level((uint32_t)format, width, height,
                                      compressed_size, compressed_observed,
                                      descriptor, reason, reason_size);
}

/* Read one validated level with tight pack state, restoring the caller's pack
 * state on every return. The compressed entry point is supplied by the caller
 * because native G dispatches through its own resolved GLEW entry. */
static inline Eu4Status eu4_gl_read_texture_level(
        GLenum target, GLint level, const Eu4GlTextureLevel *descriptor,
        void *pixels, Eu4GlCompressedRead compressed_read,
        char *reason, size_t reason_size) {
    if (descriptor == NULL || pixels == NULL || descriptor->width <= 0 ||
        descriptor->height <= 0 || descriptor->payload == 0 ||
        descriptor->payload > SIZE_MAX) {
        return eu4_gl_readback_fail(EU4_INVALID_INPUT, reason, reason_size,
                                    "texture level read request is invalid");
    }
    PackState pack;
    begin_tight_pack(&pack);
    Eu4Status status = EU4_OK;
    if (descriptor->compressed) {
        if (compressed_read == NULL) {
            status = eu4_gl_readback_fail(
                EU4_UNSUPPORTED, reason, reason_size,
                "compressed_readback_entry_unavailable");
        } else {
            compressed_read(target, level, pixels);
        }
    } else if (descriptor->format == 0x8040) { /* GL_LUMINANCE8 */
        glGetTexImage(target, level, GL_LUMINANCE, GL_UNSIGNED_BYTE, pixels);
    } else {
        glGetTexImage(target, level, GL_RGBA,
                      descriptor->format == 0x881A ? 0x140B : GL_UNSIGNED_BYTE,
                      pixels);
    }
    if (status == EU4_OK)
        status = eu4_gl_readback_drain(EU4_OK, reason, reason_size);
    end_tight_pack(&pack);
    return status;
}

/* Read one framebuffer colour attachment through a temporary single-sample
 * resolve target when multisampled, preserving the caller's bindings, read
 * buffer and raster enables. Shared by live observation and the shadow. */
static inline GLenum eu4_gl_read_framebuffer_color(GLuint fbo, GLenum read_buffer,
                                                  GLint width, GLint height,
                                                  GLint samples, GLenum color_format,
                                                  void *pixels) {
    if (width <= 0 || height <= 0 || pixels == NULL) return GL_INVALID_VALUE;
    GLint previous_read_fbo = 0, previous_draw_fbo = 0, previous_read_buffer = 0;
    GLint previous_renderbuffer = 0, selected_read_buffer = 0;
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &previous_read_fbo);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &previous_draw_fbo);
    glGetIntegerv(GL_READ_BUFFER, &previous_read_buffer);
    glGetIntegerv(GL_RENDERBUFFER_BINDING, &previous_renderbuffer);
    const GLboolean previous_scissor = glIsEnabled(GL_SCISSOR_TEST);
    const GLboolean previous_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB);
    GLuint resolve_fbo = 0, resolve_rb = 0;
    GLenum error = GL_NO_ERROR;
    GLenum effective_read = read_buffer ? read_buffer : GL_COLOR_ATTACHMENT0;
    if (samples > 1 && fbo != 0) {
        glGenFramebuffers(1, &resolve_fbo);
        glGenRenderbuffers(1, &resolve_rb);
        glBindRenderbuffer(GL_RENDERBUFFER, resolve_rb);
        glRenderbufferStorage(GL_RENDERBUFFER, color_format, width, height);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, resolve_fbo);
        glFramebufferRenderbuffer(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                  GL_RENDERBUFFER, resolve_rb);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo);
        glGetIntegerv(GL_READ_BUFFER, &selected_read_buffer);
        glReadBuffer(effective_read);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_FRAMEBUFFER_SRGB);
        if (glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER) == GL_FRAMEBUFFER_COMPLETE) {
            glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                              GL_COLOR_BUFFER_BIT, GL_NEAREST);
            glBindFramebuffer(GL_READ_FRAMEBUFFER, resolve_fbo);
            glReadBuffer(GL_COLOR_ATTACHMENT0);
            error = read_bound_color(width, height, pixels);
        } else {
            error = GL_FRAMEBUFFER_UNSUPPORTED;
        }
        if (previous_scissor) glEnable(GL_SCISSOR_TEST);
        else glDisable(GL_SCISSOR_TEST);
        if (previous_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
        else glDisable(GL_FRAMEBUFFER_SRGB);
        if (fbo != 0) {
            glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo);
            glReadBuffer((GLenum)selected_read_buffer);
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)previous_read_fbo);
        if (previous_read_fbo != 0)
            glReadBuffer((GLenum)previous_read_buffer);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)previous_draw_fbo);
        glBindRenderbuffer(GL_RENDERBUFFER, (GLuint)previous_renderbuffer);
        glDeleteRenderbuffers(1, &resolve_rb);
        glDeleteFramebuffers(1, &resolve_fbo);
    } else {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, fbo);
        glGetIntegerv(GL_READ_BUFFER, &selected_read_buffer);
        glReadBuffer(effective_read);
        error = read_bound_color(width, height, pixels);
        if (fbo != 0) glReadBuffer((GLenum)selected_read_buffer);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)previous_read_fbo);
        if (previous_read_fbo != 0)
            glReadBuffer((GLenum)previous_read_buffer);
    }
    return error;
}

#endif

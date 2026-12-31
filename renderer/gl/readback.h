#ifndef EU4_GL_READBACK_H
#define EU4_GL_READBACK_H

#include "backend.h"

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

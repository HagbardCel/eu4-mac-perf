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

#endif

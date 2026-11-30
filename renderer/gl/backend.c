/* Faithful OpenGL execution of one typed draw.
 *
 * Transplanted from the historical selected-draw control executor, with the
 * file interface, the global request record, the CLI and the execution-report
 * format removed. What remains is the scientific content: a reconstructed
 * target with the declared precision, an authorised seed image, the captured
 * textures, program and vertex data, the captured render state, exactly one
 * draw through the original OpenGL API, and an error-checked readback.
 *
 * Anything the captured state needs and this backend cannot reproduce is
 * reported as unsupported rather than approximated.
 */
#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "backend.h"

#ifndef GL_FRAMEBUFFER_SRGB
#define GL_FRAMEBUFFER_SRGB 0x8DB9
#endif
#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#endif
#ifndef GL_DEPTH_COMPONENT32
#define GL_DEPTH_COMPONENT32 0x81A7
#endif

struct Eu4GlResources {
    GLuint color_texture;
    GLuint framebuffer;
    GLuint depth_texture;
    GLuint stencil_renderbuffer;
    GLuint program;
    GLuint index_buffer;
    GLuint *attribute_buffers;
    size_t attribute_buffer_count;
    GLuint *textures;
    size_t texture_count;
};

static Eu4Status set_reason(char *reason, size_t size, Eu4Status status,
                            const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return status;
}

static Eu4Status fail(char *reason, size_t size, const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return EU4_EXECUTION_ERROR;
}

static Eu4Status unsupported(char *reason, size_t size, const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return EU4_UNSUPPORTED;
}

static GLuint compile_shader(GLenum type, Eu4Bytes source, char *reason,
                             size_t reason_size) {
    GLuint shader = glCreateShader(type);
    const GLchar *text = (const GLchar *)source.data;
    GLint length = (GLint)source.size;
    glShaderSource(shader, 1, &text, &length);
    glCompileShader(shader);
    GLint ok = 0;
    glGetShaderiv(shader, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[4096];
        GLsizei used = 0;
        glGetShaderInfoLog(shader, sizeof(log), &used, log);
        set_reason(reason, reason_size, EU4_EXECUTION_ERROR,
                   "shader compilation failed: %.*s", (int)used, log);
        glDeleteShader(shader);
        return 0;
    }
    return shader;
}

static Eu4Status prepare_target(const Eu4Workload *workload,
                                Eu4GlResources *resources, char *reason,
                                size_t reason_size) {
    const Eu4Target *target = &workload->target;
    GLenum color_internal = target->srgb ? GL_SRGB8_ALPHA8 : GL_RGBA8;

    glGenTextures(1, &resources->color_texture);
    glBindTexture(GL_TEXTURE_2D, resources->color_texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    glTexImage2D(GL_TEXTURE_2D, 0, (GLint)color_internal, (GLsizei)target->width,
                 (GLsizei)target->height, 0, GL_RGBA, GL_UNSIGNED_BYTE, NULL);

    glGenFramebuffers(1, &resources->framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           resources->color_texture, 0);

    if (target->depth_bits > 0) {
        GLenum internal = GL_DEPTH_COMPONENT24;
        if (target->depth_bits == 32) internal = GL_DEPTH_COMPONENT32;
        else if (target->depth_bits == 16) internal = GL_DEPTH_COMPONENT16;
        glGenTextures(1, &resources->depth_texture);
        glBindTexture(GL_TEXTURE_2D, resources->depth_texture);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_NONE);
        glTexImage2D(GL_TEXTURE_2D, 0, (GLint)internal, (GLsizei)target->width,
                     (GLsizei)target->height, 0, GL_DEPTH_COMPONENT, GL_FLOAT, NULL);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D,
                               resources->depth_texture, 0);
    }
    if (target->stencil_bits > 0) {
        glGenRenderbuffers(1, &resources->stencil_renderbuffer);
        glBindRenderbuffer(GL_RENDERBUFFER, resources->stencil_renderbuffer);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_STENCIL_INDEX8,
                              (GLsizei)target->width, (GLsizei)target->height);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                  GL_RENDERBUFFER, resources->stencil_renderbuffer);
    }
    if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
        return unsupported(reason, reason_size,
                           "the reconstructed framebuffer is incomplete");
    }

    /* The declared precision must be the precision actually obtained. */
    GLint actual = 0;
    GLint expected_samples = target->samples > 1 ? (GLint)target->samples : 0;
    glGetIntegerv(GL_SAMPLES, &actual);
    if (actual != expected_samples) {
        return unsupported(reason, reason_size,
                           "target sample count is %d, declared %d", (int)actual,
                           (int)expected_samples);
    }
    GLint depth_bits = 0;
    GLint stencil_bits = 0;
    if (target->depth_bits > 0) {
        glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                              GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE,
                                              &actual);
        depth_bits = actual;
    }
    if (target->stencil_bits > 0) {
        glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                              GL_FRAMEBUFFER_ATTACHMENT_STENCIL_SIZE,
                                              &actual);
        stencil_bits = actual;
    }
    if (depth_bits != (GLint)target->depth_bits ||
        stencil_bits != (GLint)target->stencil_bits) {
        return unsupported(reason, reason_size,
                           "target depth/stencil precision is %d/%d, declared %u/%u",
                           (int)depth_bits, (int)stencil_bits, target->depth_bits,
                           target->stencil_bits);
    }
    const GLenum attachments[4] = {
        GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE, GL_FRAMEBUFFER_ATTACHMENT_GREEN_SIZE,
        GL_FRAMEBUFFER_ATTACHMENT_BLUE_SIZE, GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE};
    for (int i = 0; i < 4; i++) {
        glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                              attachments[i], &actual);
        if (actual != (GLint)target->color_bits[i]) {
            return unsupported(reason, reason_size,
                               "target colour precision does not match the declaration");
        }
    }

    /* Authorised seed image. */
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glViewport(0, 0, (GLsizei)target->width, (GLsizei)target->height);
    if (target->initial_color.size > 0) {
        glBindTexture(GL_TEXTURE_2D, resources->color_texture);
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, (GLsizei)target->width,
                        (GLsizei)target->height,
                        target->initial_layout == EU4_LAYOUT_BGRA8 ? GL_BGRA : GL_RGBA,
                        GL_UNSIGNED_BYTE, target->initial_color.data);
    } else {
        glClearColor(0.0f, 0.0f, 0.0f, 0.0f);
        glClear(GL_COLOR_BUFFER_BIT);
    }
    /* Captured depth and stencil seeds are not part of this contract; both
       attachments are seeded with the clear history the integrity check
       requires, or the workload is unsupported. */
    if (target->depth_bits > 0) {
        glClearDepth(1.0);
        glClear(GL_DEPTH_BUFFER_BIT);
    }
    if (target->stencil_bits > 0) {
        glClearStencil(0);
        glClear(GL_STENCIL_BUFFER_BIT);
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "target preparation produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status prepare_textures(const Eu4Workload *workload,
                                  Eu4GlResources *resources, char *reason,
                                  size_t reason_size) {
    if (workload->texture_count == 0) return EU4_OK;
    resources->textures = calloc(workload->texture_count, sizeof(GLuint));
    if (resources->textures == NULL) {
        return fail(reason, reason_size, "out of memory");
    }
    resources->texture_count = workload->texture_count;
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *unit = &workload->textures[i];
        if (unit->gl_sampler_captured == false) {
            return unsupported(reason, reason_size,
                               "texture unit %u does not carry captured sampler state",
                               unit->unit);
        }
        glActiveTexture(GL_TEXTURE0 + unit->unit);
        glGenTextures(1, &resources->textures[i]);
        glBindTexture(GL_TEXTURE_2D, resources->textures[i]);
        for (size_t j = 0; j < unit->level_count; j++) {
            const Eu4TextureLevel *level = &unit->levels[j];
            if (level->compressed) {
                glCompressedTexImage2D(GL_TEXTURE_2D, (GLint)level->level,
                                       (GLenum)level->internal_format,
                                       (GLsizei)level->width, (GLsizei)level->height, 0,
                                       (GLsizei)level->data.size, level->data.data);
                continue;
            }
            if (level->layout != EU4_LAYOUT_RGBA8) {
                return unsupported(reason, reason_size,
                                   "texture unit %u level %u is not RGBA8-ordered",
                                   unit->unit, level->level);
            }
            /* The recorder always read uncompressed levels as RGBA8 or RGBA
               float, so the upload layout is RGBA whatever the internal format. */
            int float_level = level->internal_format == 0x881Au ||
                              level->internal_format == 0x8814u ||
                              level->internal_format == 0x881Bu ||
                              level->internal_format == 0x8815u ||
                              level->internal_format == 0x805Bu ||
                              level->internal_format == 0x8059u;
            glTexImage2D(GL_TEXTURE_2D, (GLint)level->level,
                         (GLint)level->internal_format, (GLsizei)level->width,
                         (GLsizei)level->height, 0, GL_RGBA,
                         float_level ? GL_FLOAT : GL_UNSIGNED_BYTE, level->data.data);
        }
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, (GLint)unit->base_level);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, (GLint)unit->max_level);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, (GLint)unit->min_filter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, (GLint)unit->mag_filter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, (GLint)unit->wrap_s);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, (GLint)unit->wrap_t);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MIN_LOD, unit->min_lod);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_LOD, unit->max_lod);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_LOD_BIAS, unit->lod_bias);
        if (unit->compare_mode != 0) {
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE,
                            (GLint)unit->compare_mode);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC,
                            (GLint)unit->compare_func);
        }
        if (unit->anisotropy > 1.0f) {
            glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                            unit->anisotropy);
        }
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "texture preparation produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status prepare_program(const Eu4Workload *workload,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    GLuint vertex = compile_shader(GL_VERTEX_SHADER, workload->program.vertex,
                                   reason, reason_size);
    if (vertex == 0) return EU4_EXECUTION_ERROR;
    GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, workload->program.fragment,
                                     reason, reason_size);
    if (fragment == 0) {
        glDeleteShader(vertex);
        return EU4_EXECUTION_ERROR;
    }
    resources->program = glCreateProgram();
    glAttachShader(resources->program, vertex);
    glAttachShader(resources->program, fragment);
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->enabled == false) continue;
        if (item->name[0] == 0) {
            glDeleteShader(vertex);
            glDeleteShader(fragment);
            return unsupported(reason, reason_size,
                               "an enabled attribute has no GLSL name");
        }
        glBindAttribLocation(resources->program, item->location, item->name);
    }
    glLinkProgram(resources->program);
    GLint linked = 0;
    glGetProgramiv(resources->program, GL_LINK_STATUS, &linked);
    if (!linked) {
        char log[4096];
        GLsizei used = 0;
        glGetProgramInfoLog(resources->program, sizeof(log), &used, log);
        glDeleteShader(vertex);
        glDeleteShader(fragment);
        return fail(reason, reason_size, "program link failed: %.*s", (int)used, log);
    }
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    return EU4_OK;
}

static Eu4Status prepare_buffers(const Eu4Workload *workload,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    resources->attribute_buffer_count = workload->attribute_count;
    if (workload->attribute_count > 0) {
        resources->attribute_buffers = calloc(workload->attribute_count, sizeof(GLuint));
        if (resources->attribute_buffers == NULL) {
            return fail(reason, reason_size, "out of memory");
        }
    }
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        glGenBuffers(1, &resources->attribute_buffers[i]);
        glBindBuffer(GL_ARRAY_BUFFER, resources->attribute_buffers[i]);
        glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)item->buffer.size, item->buffer.data,
                     GL_STATIC_DRAW);
    }
    if (workload->draw.indexed) {
        glGenBuffers(1, &resources->index_buffer);
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, resources->index_buffer);
        glBufferData(GL_ELEMENT_ARRAY_BUFFER, (GLsizeiptr)workload->draw.indices.size,
                     workload->draw.indices.data, GL_STATIC_DRAW);
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "buffer preparation produced a GL error");
    }
    return EU4_OK;
}

Eu4Status gl_prepare(const Eu4Workload *workload, Eu4GlResources **out,
                     char *reason, size_t reason_size) {
    if (workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload was supplied");
    }
    *out = NULL;
    Eu4GlResources *resources = calloc(1, sizeof(Eu4GlResources));
    if (resources == NULL) return fail(reason, reason_size, "out of memory");
    Eu4Status status = prepare_target(workload, resources, reason, reason_size);
    if (status == EU4_OK) {
        status = prepare_textures(workload, resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_program(workload, resources, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = prepare_buffers(workload, resources, reason, reason_size);
    }
    if (status != EU4_OK) {
        gl_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

static Eu4Status apply_state(const Eu4Workload *workload, char *reason,
                             size_t reason_size) {
    const Eu4State *state = &workload->state;
    if (state->gl_captured == false) {
        return unsupported(reason, reason_size,
                           "the workload does not carry the captured GL render state");
    }
    if (state->blend) {
        const uint32_t factors[4] = {state->blend_src_rgb, state->blend_dst_rgb,
                                     state->blend_src_alpha, state->blend_dst_alpha};
        for (int i = 0; i < 4; i++) {
            if (factors[i] >= 0x8001u && factors[i] <= 0x8004u) {
                return unsupported(reason, reason_size,
                                   "a constant blend colour was not captured");
            }
        }
        glEnable(GL_BLEND);
        glBlendFuncSeparate((GLenum)state->blend_src_rgb, (GLenum)state->blend_dst_rgb,
                            (GLenum)state->blend_src_alpha,
                            (GLenum)state->blend_dst_alpha);
        glBlendEquationSeparate((GLenum)state->blend_eq_rgb,
                                (GLenum)state->blend_eq_alpha);
    } else {
        glDisable(GL_BLEND);
    }
    glColorMask(state->color_mask[0] ? GL_TRUE : GL_FALSE,
                state->color_mask[1] ? GL_TRUE : GL_FALSE,
                state->color_mask[2] ? GL_TRUE : GL_FALSE,
                state->color_mask[3] ? GL_TRUE : GL_FALSE);
    if (state->depth_test) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
    glDepthFunc((GLenum)state->depth_func);
    glDepthMask(state->depth_write ? GL_TRUE : GL_FALSE);
    glDepthRange(state->depth_range[0], state->depth_range[1]);
    if (state->stencil_test) glEnable(GL_STENCIL_TEST); else glDisable(GL_STENCIL_TEST);
    glStencilFunc((GLenum)state->stencil_func, state->stencil_ref,
                  (GLuint)state->stencil_value_mask);
    glStencilOp((GLenum)state->stencil_fail, (GLenum)state->stencil_zfail,
                (GLenum)state->stencil_zpass);
    glStencilMask((GLuint)state->stencil_write_mask);
    if (state->cull) {
        glEnable(GL_CULL_FACE);
        glCullFace((GLenum)state->cull_mode);
        glFrontFace((GLenum)state->front_face);
    } else {
        glDisable(GL_CULL_FACE);
    }
    if (state->polygon_mode_front < GL_POINT || state->polygon_mode_front > GL_FILL ||
        state->polygon_mode_back < GL_POINT || state->polygon_mode_back > GL_FILL) {
        return unsupported(reason, reason_size, "an unsupported polygon mode was captured");
    }
    /* Front and back modes are distinct captured state: applying one value to
       GL_FRONT_AND_BACK would silently fill back-facing wireframe geometry. */
    glPolygonMode(GL_FRONT, (GLenum)state->polygon_mode_front);
    glPolygonMode(GL_BACK, (GLenum)state->polygon_mode_back);
    if (state->polygon_offset_fill) {
        glEnable(GL_POLYGON_OFFSET_FILL);
        glPolygonOffset(state->polygon_offset_factor, state->polygon_offset_units);
    } else {
        glDisable(GL_POLYGON_OFFSET_FILL);
    }
    if (state->alpha_test) {
        glEnable(GL_ALPHA_TEST);
        glAlphaFunc((GLenum)state->alpha_func, state->alpha_ref);
    } else {
        glDisable(GL_ALPHA_TEST);
    }
    if (state->scissor) {
        glEnable(GL_SCISSOR_TEST);
        glScissor(state->scissor_box[0], state->scissor_box[1], state->scissor_box[2],
                  state->scissor_box[3]);
    } else {
        glDisable(GL_SCISSOR_TEST);
    }
    glViewport(state->viewport[0], state->viewport[1], state->viewport[2],
               state->viewport[3]);
    if (state->dither) glEnable(GL_DITHER); else glDisable(GL_DITHER);
    if (state->multisample) glEnable(GL_MULTISAMPLE); else glDisable(GL_MULTISAMPLE);
    if (state->logic_op) {
        glEnable(GL_COLOR_LOGIC_OP);
        glLogicOp((GLenum)state->logic_mode);
    } else {
        glDisable(GL_COLOR_LOGIC_OP);
    }
    if (state->framebuffer_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
    else glDisable(GL_FRAMEBUFFER_SRGB);
    return EU4_OK;
}

static Eu4Status bind_uniforms(const Eu4Workload *workload, Eu4GlResources *resources,
                               char *reason, size_t reason_size) {
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *item = &workload->uniforms[i];
        GLint location = glGetUniformLocation(resources->program, item->name);
        if (location < 0) {
            const char *suffix = strstr(item->name, "[0]");
            if (suffix != NULL) {
                char base[EU4_NAME_CAP];
                size_t length = (size_t)(suffix - item->name);
                if (length >= sizeof(base)) length = sizeof(base) - 1;
                memcpy(base, item->name, length);
                base[length] = 0;
                location = glGetUniformLocation(resources->program, base);
            }
        }
        if (location < 0) {
            return unsupported(reason, reason_size,
                               "captured uniform %s is not active in the program",
                               item->name);
        }
        const GLfloat *values = (const GLfloat *)item->data.data;
        GLsizei elements = (GLsizei)item->elements;
        switch (item->components) {
            case 1: glUniform1fv(location, elements, values); break;
            case 2: glUniform2fv(location, elements, values); break;
            case 3: glUniform3fv(location, elements, values); break;
            default: glUniform4fv(location, elements, values); break;
        }
    }
    for (size_t i = 0; i < workload->sampler_count; i++) {
        const Eu4SamplerBinding *item = &workload->samplers[i];
        GLint location = glGetUniformLocation(resources->program, item->name);
        if (location < 0) {
            return unsupported(reason, reason_size,
                               "captured sampler %s is not active in the program",
                               item->name);
        }
        glUniform1i(location, (GLint)item->unit);
    }
    return EU4_OK;
}

static Eu4Status bind_attributes(const Eu4Workload *workload,
                                 Eu4GlResources *resources) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        GLuint index = (GLuint)item->location;
        glBindBuffer(GL_ARRAY_BUFFER, resources->attribute_buffers[i]);
        if (item->enabled == false) {
            glDisableVertexAttribArray(index);
            continue;
        }
        glEnableVertexAttribArray(index);
        glVertexAttribPointer(index, (GLint)item->components, (GLenum)item->gl_type,
                              (GLboolean)(item->normalized ? GL_TRUE : GL_FALSE),
                              item->stride, (const void *)(intptr_t)item->offset);
    }
    return EU4_OK;
}

Eu4Status gl_draw(const Eu4Workload *workload, Eu4GlResources *resources,
                  char *reason, size_t reason_size) {
    if (workload == NULL || resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload was supplied");
    }
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    Eu4Status status = apply_state(workload, reason, reason_size);
    if (status != EU4_OK) return status;

    glUseProgram(resources->program);
    for (size_t i = 0; i < workload->texture_count; i++) {
        glActiveTexture(GL_TEXTURE0 + workload->textures[i].unit);
        glBindTexture(GL_TEXTURE_2D, resources->textures[i]);
    }
    status = bind_uniforms(workload, resources, reason, reason_size);
    if (status != EU4_OK) return status;
    bind_attributes(workload, resources);
    if (workload->draw.indexed) {
        glBindBuffer(GL_ELEMENT_ARRAY_BUFFER, resources->index_buffer);
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "state restoration produced a GL error");
    }

    if (workload->draw.indexed) {
        glDrawElements((GLenum)workload->draw.mode, (GLsizei)workload->draw.count,
                       (GLenum)workload->draw.index_type, (const void *)0);
    } else {
        glDrawArrays((GLenum)workload->draw.mode, workload->draw.first,
                     (GLsizei)workload->draw.count);
    }
    glFinish();
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        return fail(reason, reason_size, "the draw produced GL error 0x%x", error);
    }
    return EU4_OK;
}

Eu4Status gl_read_color(const Eu4Workload *workload, Eu4GlResources *resources,
                        uint8_t *pixels, char *reason, size_t reason_size) {
    if (workload == NULL || resources == NULL || pixels == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT, "no readback target");
    }
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glReadPixels(0, 0, (GLsizei)workload->target.width,
                 (GLsizei)workload->target.height, GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "colour readback produced a GL error");
    }
    return EU4_OK;
}

void gl_release(Eu4GlResources *resources) {
    if (resources == NULL) return;
    if (resources->program != 0) glDeleteProgram(resources->program);
    if (resources->textures != NULL) {
        for (size_t i = 0; i < resources->texture_count; i++) {
            glDeleteTextures(1, &resources->textures[i]);
        }
        free(resources->textures);
    }
    if (resources->attribute_buffers != NULL) {
        for (size_t i = 0; i < resources->attribute_buffer_count; i++) {
            glDeleteBuffers(1, &resources->attribute_buffers[i]);
        }
        free(resources->attribute_buffers);
    }
    if (resources->index_buffer != 0) glDeleteBuffers(1, &resources->index_buffer);
    if (resources->stencil_renderbuffer != 0) {
        glDeleteRenderbuffers(1, &resources->stencil_renderbuffer);
    }
    if (resources->depth_texture != 0) glDeleteTextures(1, &resources->depth_texture);
    if (resources->color_texture != 0) glDeleteTextures(1, &resources->color_texture);
    if (resources->framebuffer != 0) glDeleteFramebuffers(1, &resources->framebuffer);
    free(resources);
}

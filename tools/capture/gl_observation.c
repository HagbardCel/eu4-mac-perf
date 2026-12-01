/* Shared native observation of one OpenGL submission boundary.
 *
 * Nothing in this file knows why it is observing. It reads the effective GL
 * state and the resources one draw consumes, retains the bytes a capture
 * consumer may need to materialise the draw, and serialises the same record
 * both consumers retain. Failures are explicit results with a reason; this
 * code never terminates the observed application.
 */
#define GL_SILENCE_DEPRECATION
#include <CommonCrypto/CommonDigest.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "capture/gl_observation.h"

#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#endif
#ifndef GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE
#define GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE 0x8CD0
#endif
#ifndef GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME
#define GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME 0x8CD1
#endif
#ifndef GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL
#define GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL 0x8CD2
#endif
#ifndef GL_PIXEL_PACK_BUFFER_BINDING
#define GL_PIXEL_PACK_BUFFER_BINDING 0x88ED
#endif
#ifndef GL_PACK_ROW_LENGTH
#define GL_PACK_ROW_LENGTH 0x0D02
#endif
#ifndef GL_PACK_SKIP_PIXELS
#define GL_PACK_SKIP_PIXELS 0x0D04
#endif
#ifndef GL_PACK_SKIP_ROWS
#define GL_PACK_SKIP_ROWS 0x0D03
#endif
#ifndef GL_PACK_SWAP_BYTES
#define GL_PACK_SWAP_BYTES 0x0D06
#endif
#ifndef GL_VERTEX_ATTRIB_ARRAY_DIVISOR
#define GL_VERTEX_ATTRIB_ARRAY_DIVISOR 0x88FE
#endif

/* The image extent is bounded so a corrupt attachment cannot request an
 * unbounded allocation. 8192 square is the largest observed texture. */
#define EU4_GL_MAX_EXTENT 8192
#define EU4_GL_MAX_IMAGE_BYTES (128u * 1024u * 1024u)
#define EU4_GL_MAX_SOURCE_BYTES (4u * 1024u * 1024u)
#define EU4_GL_MAX_BUFFER_BYTES (64u * 1024u * 1024u)

static Eu4Status fail(Eu4Status status, char *reason, size_t reason_size,
                      const char *format, ...) {
    if (reason != NULL && reason_size > 0) {
        va_list arguments;
        va_start(arguments, format);
        vsnprintf(reason, reason_size, format, arguments);
        va_end(arguments);
    }
    return status;
}

#define invalid(reason, size, ...) \
    fail(EU4_INVALID_INPUT, reason, size, __VA_ARGS__)
#define unsupported(reason, size, ...) \
    fail(EU4_UNSUPPORTED, reason, size, __VA_ARGS__)
#define execution(reason, size, ...) \
    fail(EU4_EXECUTION_ERROR, reason, size, __VA_ARGS__)

/* One observation-owned collection. Freed once by eu4_gl_observation_release;
 * no reference counting, no allocator and no lifetime beyond the transaction. */
static void *take(Eu4GlObservation *observation, size_t bytes) {
    void *memory = calloc(1, bytes == 0 ? 1 : bytes);
    if (memory == NULL) return NULL;
    if (observation->allocation_count == observation->allocation_capacity) {
        size_t capacity = observation->allocation_capacity == 0
                              ? 16
                              : observation->allocation_capacity * 2;
        void **grown = realloc(observation->allocations, capacity * sizeof(void *));
        if (grown == NULL) {
            free(memory);
            return NULL;
        }
        observation->allocations = grown;
        observation->allocation_capacity = capacity;
    }
    observation->allocations[observation->allocation_count++] = memory;
    return memory;
}

static Eu4Status collect_state(Eu4GlObservation *observation, Eu4GlPhase *phase,
                               char *reason, size_t reason_size) {
    GLint read_framebuffer = 0, draw_framebuffer = 0, program = 0;
    glGetIntegerv(GL_VIEWPORT, phase->viewport);
    glGetIntegerv(GL_SCISSOR_BOX, phase->scissor);
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    phase->program = (uint32_t)program;
    glGetIntegerv(GL_DRAW_BUFFER, &phase->draw_buffer);
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw_framebuffer);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read_framebuffer);
    glGetIntegerv(GL_READ_BUFFER, &phase->read_buffer);
    phase->draw_framebuffer = draw_framebuffer;
    phase->read_framebuffer = read_framebuffer;
    if (read_framebuffer != draw_framebuffer) {
        return unsupported(reason, reason_size,
                           "read_framebuffer_differs %d/%d", (int)read_framebuffer,
                           (int)draw_framebuffer);
    }
    if (phase->program == 0) {
        return unsupported(reason, reason_size, "no_program");
    }
    GLboolean mask[4] = {0};
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    for (size_t i = 0; i < 4; i++) phase->color_mask[i] = mask[i] ? 1 : 0;
    GLint linked = 0, attributes = 0, uniforms = 0;
    glGetProgramiv(phase->program, GL_LINK_STATUS, &linked);
    glGetProgramiv(phase->program, GL_ACTIVE_ATTRIBUTES, &attributes);
    glGetProgramiv(phase->program, GL_ACTIVE_UNIFORMS, &uniforms);
    phase->linked = linked;
    phase->active_attributes = attributes;
    phase->active_uniforms = uniforms;
    phase->scissor_enabled = glIsEnabled(GL_SCISSOR_TEST) == GL_TRUE;
    phase->blend = glIsEnabled(GL_BLEND) == GL_TRUE;
    phase->depth_test = glIsEnabled(GL_DEPTH_TEST) == GL_TRUE;
    phase->stencil_test = glIsEnabled(GL_STENCIL_TEST) == GL_TRUE;
    phase->cull = glIsEnabled(GL_CULL_FACE) == GL_TRUE;
    phase->dither = glIsEnabled(GL_DITHER) == GL_TRUE;
    GLint cull_mode = 0, front_face = 0, polygon[2] = {0}, logic = 0;
    glGetIntegerv(GL_CULL_FACE_MODE, &cull_mode);
    glGetIntegerv(GL_FRONT_FACE, &front_face);
    glGetIntegerv(GL_POLYGON_MODE, polygon);
    glGetIntegerv(GL_LOGIC_OP_MODE, &logic);
    phase->cull_mode = cull_mode;
    phase->front_face = front_face;
    phase->polygon_mode[0] = polygon[0];
    phase->polygon_mode[1] = polygon[1];
    phase->logic_mode = logic;
    phase->polygon_offset = glIsEnabled(GL_POLYGON_OFFSET_FILL) == GL_TRUE;
    phase->logic_enabled = glIsEnabled(GL_COLOR_LOGIC_OP) == GL_TRUE;
    phase->multisample = glIsEnabled(GL_MULTISAMPLE) == GL_TRUE;
    phase->framebuffer_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) == GL_TRUE;
    phase->alpha_test = glIsEnabled(GL_ALPHA_TEST) == GL_TRUE;
    if (observation->context == NULL) {
        /* Identity strings are collected once; the context witness is the
         * process-local continuity value, not a portable identifier. */
        CGLContextObj context = CGLGetCurrentContext();
        if (context == NULL) {
            return invalid(reason, reason_size, "no_current_cgl_context");
        }
        GLint profile = 0;
        if (CGLDescribePixelFormat(CGLGetPixelFormat(context), 0,
                                   kCGLPFAOpenGLProfile, &profile) != kCGLNoError) {
            return execution(reason, reason_size, "context_identity_unavailable");
        }
        const char *vendor = (const char *)glGetString(GL_VENDOR);
        const char *renderer = (const char *)glGetString(GL_RENDERER);
        const char *version = (const char *)glGetString(GL_VERSION);
        if (vendor == NULL || renderer == NULL || version == NULL) {
            return execution(reason, reason_size, "context_identity_unavailable");
        }
        observation->context = context;
        observation->context_profile = profile;
        snprintf(observation->vendor, sizeof(observation->vendor), "%s", vendor);
        snprintf(observation->renderer, sizeof(observation->renderer), "%s", renderer);
        snprintf(observation->version, sizeof(observation->version), "%s", version);
    } else if (CGLGetCurrentContext() != (CGLContextObj)observation->context) {
        return unsupported(reason, reason_size, "context_changed");
    }
    return EU4_OK;
}

static Eu4Status collect_shaders(Eu4GlObservation *observation, Eu4GlPhase *phase,
                                 char *reason, size_t reason_size) {
    GLint attached = 0;
    glGetProgramiv(phase->program, GL_ATTACHED_SHADERS, &attached);
    if (attached != 2) {
        return unsupported(reason, reason_size, "shader_count_unsupported %d",
                           (int)attached);
    }
    GLuint shaders[2] = {0};
    glGetAttachedShaders(phase->program, 2, NULL, shaders);
    for (size_t i = 0; i < 2; i++) {
        GLint type = 0, size = 0;
        GLsizei length = 0;
        glGetShaderiv(shaders[i], GL_SHADER_TYPE, &type);
        glGetShaderiv(shaders[i], GL_SHADER_SOURCE_LENGTH, &size);
        if ((type != GL_VERTEX_SHADER && type != GL_FRAGMENT_SHADER) || size <= 1 ||
            size > (GLint)EU4_GL_MAX_SOURCE_BYTES) {
            return unsupported(reason, reason_size, "shader_source_unsupported %d",
                               (int)size);
        }
        uint8_t *source = take(observation, (size_t)size);
        if (source == NULL) return execution(reason, reason_size, "out_of_memory");
        glGetShaderSource(shaders[i], size, &length, (GLchar *)source);
        if (length != size - 1) {
            return unsupported(reason, reason_size, "shader_source_length %d/%d",
                               (int)length, (int)size);
        }
        unsigned char hash[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256(source, (CC_LONG)length, hash);
        if (type == GL_VERTEX_SHADER) {
            phase->vertex_source = source;
            phase->vertex_size = (size_t)length;
            memcpy(phase->vertex_digest, hash, sizeof(hash));
        } else {
            phase->fragment_source = source;
            phase->fragment_size = (size_t)length;
            memcpy(phase->fragment_digest, hash, sizeof(hash));
        }
    }
    if (phase->vertex_source == NULL || phase->fragment_source == NULL) {
        return unsupported(reason, reason_size, "shader_stages_incomplete");
    }
    return EU4_OK;
}

static Eu4Status collect_texture(Eu4GlObservation *observation, Eu4GlPhase *phase,
                                 uint32_t attachment_texture, GLint unit,
                                 int32_t *index, char *reason, size_t reason_size) {
    GLint previous_active = 0;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active);
    glActiveTexture(GL_TEXTURE0 + (GLenum)unit);
    Eu4GlTexture *texture = &phase->textures[phase->texture_count];
    memset(texture, 0, sizeof(*texture));
    texture->unit = (uint32_t)unit;
    Eu4Status status = EU4_OK;
    GLint binding = 0;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &binding);
    texture->binding = (uint32_t)binding;
    if (binding != 0 && (uint32_t)binding == attachment_texture) {
        status = unsupported(reason, reason_size, "sampler_binds_attachment %d",
                             (int)unit);
        goto restore;
    }
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &texture->width);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &texture->height);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_INTERNAL_FORMAT,
                             &texture->format);
    const GLenum params[EU4_GL_SAMPLER_PARAMS] = {
        GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S,
        GL_TEXTURE_WRAP_T, GL_TEXTURE_BASE_LEVEL, GL_TEXTURE_MAX_LEVEL,
        GL_TEXTURE_COMPARE_MODE, GL_TEXTURE_COMPARE_FUNC, GL_TEXTURE_MIN_LOD,
        GL_TEXTURE_MAX_LOD, GL_TEXTURE_LOD_BIAS, GL_TEXTURE_MAX_ANISOTROPY_EXT,
    };
    for (size_t i = 0; i < EU4_GL_SAMPLER_PARAMS; i++) {
        glGetTexParameterfv(GL_TEXTURE_2D, params[i], &texture->sampler[i]);
    }
    if (binding != 0 && texture->format == GL_RGBA8 && texture->width > 0 &&
        texture->width <= EU4_GL_MAX_EXTENT && texture->height > 0 &&
        texture->height <= EU4_GL_MAX_EXTENT) {
        size_t bytes = (size_t)texture->width * (size_t)texture->height * 4u;
        uint8_t *pixels = take(observation, bytes);
        if (pixels == NULL) {
            status = execution(reason, reason_size, "out_of_memory");
            goto restore;
        }
        glGetTexImage(GL_TEXTURE_2D, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
        texture->pixels = pixels;
        texture->pixel_bytes = bytes;
    }
    *index = (int32_t)phase->texture_count++;
restore:
    glActiveTexture((GLenum)previous_active);
    return status;
}

static Eu4Status collect_uniforms(Eu4GlObservation *observation,
                                  Eu4GlPhase *phase, uint32_t attachment_texture,
                                  char *reason, size_t reason_size) {
    GLint count = phase->active_uniforms;
    if (count <= 0) return EU4_OK;
    phase->uniforms = take(observation, (size_t)count * sizeof(Eu4GlUniform));
    phase->textures = take(observation, (size_t)count * sizeof(Eu4GlTexture));
    if (phase->uniforms == NULL || phase->textures == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    for (GLint i = 0; i < count; i++) {
        Eu4GlUniform *uniform = &phase->uniforms[i];
        GLint array_size = 0;
        GLenum type = 0;
        GLsizei length = 0;
        glGetActiveUniform(phase->program, (GLuint)i, EU4_GL_NAME_CAP, &length,
                           &array_size, &type, uniform->name);
        if (length < 0 || length >= EU4_GL_NAME_CAP) {
            return unsupported(reason, reason_size, "uniform_name_unsupported %d",
                               (int)length);
        }
        phase->uniform_count = (size_t)i + 1;
        if (type == GL_SAMPLER_2D && array_size == 1) {
            GLint location = glGetUniformLocation(phase->program, uniform->name);
            if (location < 0) {
                return unsupported(reason, reason_size, "uniform_location_missing %s",
                                   uniform->name);
            }
            GLint unit = -1;
            glGetUniformiv(phase->program, location, &unit);
            if (unit < 0 || unit >= 32) {
                return unsupported(reason, reason_size, "sampler_unit_unsupported %d",
                                   (int)unit);
            }
            int32_t index = -1;
            for (size_t j = 0; j < phase->texture_count; j++) {
                if (phase->textures[j].unit == (uint32_t)unit) {
                    index = (int32_t)j;
                    break;
                }
            }
            if (index < 0) {
                Eu4Status status = collect_texture(observation, phase,
                                                   attachment_texture, unit, &index,
                                                   reason, reason_size);
                if (status != EU4_OK) return status;
            }
            uniform->kind = EU4_GL_UNIFORM_SAMPLER;
            uniform->elements = 1;
            uniform->texture_index = (uint32_t)index;
            continue;
        }
        uint32_t components = type == GL_FLOAT ? 1
                            : type == GL_FLOAT_VEC2 ? 2
                            : type == GL_FLOAT_VEC3 ? 3
                            : type == GL_FLOAT_VEC4 ? 4
                                                    : 0;
        if (components == 0 || array_size < 1 || array_size > 512) {
            uniform->kind = EU4_GL_UNIFORM_UNSUPPORTED;
            continue;
        }
        const char *suffix = strstr(uniform->name, "[0]");
        if (array_size > 1 && suffix == NULL) {
            return unsupported(reason, reason_size, "uniform_array_unsupported %s",
                               uniform->name);
        }
        uniform->kind = EU4_GL_UNIFORM_FLOATS;
        uniform->components = components;
        uniform->elements = (uint32_t)array_size;
        uniform->value_bytes = (size_t)array_size * components * sizeof(GLfloat);
        float *values = take(observation, uniform->value_bytes);
        if (values == NULL) return execution(reason, reason_size, "out_of_memory");
        uniform->values = values;
        for (GLint element = 0; element < array_size; element++) {
            char name[EU4_GL_NAME_CAP + 16];
            if (suffix != NULL) {
                snprintf(name, sizeof(name), "%.*s[%d]", (int)(suffix - uniform->name),
                         uniform->name, (int)element);
            } else {
                snprintf(name, sizeof(name), "%s", uniform->name);
            }
            GLint location = glGetUniformLocation(phase->program, name);
            if (location < 0) {
                return unsupported(reason, reason_size, "uniform_location_missing %s",
                                   name);
            }
            glGetUniformfv(phase->program, location, values + element * components);
        }
    }
    return EU4_OK;
}

static Eu4Status collect_attributes(Eu4GlObservation *observation,
                                    Eu4GlPhase *phase, char *reason,
                                    size_t reason_size) {
    GLint count = phase->active_attributes;
    if (count <= 0) return EU4_OK;
    phase->attributes = take(observation, (size_t)count * sizeof(Eu4GlAttribute));
    if (phase->attributes == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    GLint previous_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_buffer);
    /* Instance-rate attributes are absent from a legacy context. Querying the
     * divisor there would itself produce GL_INVALID_ENUM. */
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    bool instanced = extensions != NULL &&
                     strstr(extensions, "GL_ARB_instanced_arrays") != NULL;
    Eu4Status status = EU4_OK;
    for (GLint i = 0; i < count; i++) {
        Eu4GlAttribute *attribute = &phase->attributes[i];
        GLint array_size = 0;
        GLenum type = 0;
        GLsizei length = 0;
        glGetActiveAttrib(phase->program, (GLuint)i, EU4_GL_NAME_CAP, &length,
                          &array_size, &type, attribute->name);
        if (length < 0 || length >= EU4_GL_NAME_CAP) {
            status = unsupported(reason, reason_size, "attribute_name_unsupported %d",
                                 (int)length);
            break;
        }
        GLint location = glGetAttribLocation(phase->program, attribute->name);
        if (location < 0) {
            status = unsupported(reason, reason_size, "attribute_location_missing %s",
                                 attribute->name);
            break;
        }
        attribute->location = location;
        GLint enabled = 0, components = 0, gl_type = 0, stride = 0, normalized = 0;
        GLint binding = 0;
        GLuint index = (GLuint)location;
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &enabled);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_SIZE, &components);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_TYPE, &gl_type);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &stride);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &normalized);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &binding);
        void *pointer = NULL;
        glGetVertexAttribPointerv(index, GL_VERTEX_ATTRIB_ARRAY_POINTER, &pointer);
        GLint divisor = 0;
        if (instanced) {
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_DIVISOR, &divisor);
        }
        attribute->enabled = enabled == GL_TRUE;
        attribute->normalized = normalized == GL_TRUE;
        attribute->components = (uint32_t)components;
        attribute->gl_type = (uint32_t)gl_type;
        attribute->stride = stride;
        attribute->offset = (uintptr_t)pointer;
        attribute->divisor = (uint32_t)divisor;
        attribute->buffer = (uint32_t)binding;
        phase->attribute_count = (size_t)i + 1;
        if (binding == 0) continue;
        /* Interleaved attributes share one buffer: acquire each GL buffer once
         * per phase and borrow the retained bytes. */
        bool reused = false;
        for (size_t j = 0; j < i; j++) {
            if (phase->attributes[j].buffer == (uint32_t)binding) {
                attribute->bytes = phase->attributes[j].bytes;
                attribute->byte_count = phase->attributes[j].byte_count;
                reused = true;
                break;
            }
        }
        if (reused) continue;
        glBindBuffer(GL_ARRAY_BUFFER, (GLuint)binding);
        GLint size = 0;
        glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &size);
        if (size <= 0 || size > (GLint)EU4_GL_MAX_BUFFER_BYTES) {
            status = unsupported(reason, reason_size, "buffer_extent_unsupported %d",
                                 (int)size);
            break;
        }
        uint8_t *bytes = take(observation, (size_t)size);
        if (bytes == NULL) {
            status = execution(reason, reason_size, "out_of_memory");
            break;
        }
        glGetBufferSubData(GL_ARRAY_BUFFER, 0, size, bytes);
        attribute->bytes = bytes;
        attribute->byte_count = (size_t)size;
    }
    glBindBuffer(GL_ARRAY_BUFFER, (GLuint)previous_buffer);
    return status;
}

static Eu4Status collect_attachment(Eu4GlObservation *observation,
                                    Eu4GlPhase *phase, char *reason,
                                    size_t reason_size) {
    phase->framebuffer_status = glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER);
    if (phase->framebuffer_status != GL_FRAMEBUFFER_COMPLETE) {
        return unsupported(reason, reason_size, "framebuffer_incomplete 0x%x",
                           (unsigned)phase->framebuffer_status);
    }
    GLint draw_buffer = phase->draw_buffer;
    if (draw_buffer < GL_COLOR_ATTACHMENT0 ||
        draw_buffer >= GL_COLOR_ATTACHMENT0 + 16) {
        return unsupported(reason, reason_size, "draw_buffer_unsupported 0x%x",
                           (unsigned)draw_buffer);
    }
    GLint attachment_type = 0, level = -1, name = 0;
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, (GLenum)draw_buffer,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &attachment_type);
    if (attachment_type != GL_TEXTURE) {
        return unsupported(reason, reason_size, "attachment_not_texture 0x%x",
                           (unsigned)attachment_type);
    }
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, (GLenum)draw_buffer,
                                          GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL,
                                          &level);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, (GLenum)draw_buffer,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME,
                                          &name);
    phase->attachment_type = attachment_type;
    phase->attachment_level = level;
    phase->attachment_name = (uint32_t)name;
    GLint previous_texture = 0;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous_texture);
    glBindTexture(GL_TEXTURE_2D, (GLuint)name);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_INTERNAL_FORMAT,
                             &phase->attachment_format);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_WIDTH,
                             &phase->attachment_width);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_HEIGHT,
                             &phase->attachment_height);
    glBindTexture(GL_TEXTURE_2D, (GLuint)previous_texture);
    if (phase->attachment_width <= 0 || phase->attachment_height <= 0) {
        return unsupported(reason, reason_size, "attachment_target_unsupported");
    }
    glGetIntegerv(GL_SAMPLES, &phase->attachment_samples);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &phase->depth_attachment_type);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &phase->stencil_attachment_type);
    return EU4_OK;
}

static Eu4Status observe(Eu4GlObservation *observation, int which, char *reason,
                         size_t reason_size) {
    if (observation == NULL) {
        return invalid(reason, reason_size, "no_observation");
    }
    Eu4GlPhase *phase = &observation->phase[which];
    memset(phase, 0, sizeof(*phase));
    phase->attachment_level = -1;
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        /* Before the submission this is a pre-existing error; after it, the
           error belongs to the observed draw. Both invalidate the record. */
        return execution(reason, reason_size,
                         which == 0 ? "preexisting_gl_error 0x%x"
                                    : "draw_gl_error 0x%x",
                         (unsigned)error);
    }
    Eu4Status status = collect_state(observation, phase, reason, reason_size);
    if (status != EU4_OK) return status;
    status = collect_shaders(observation, phase, reason, reason_size);
    if (status != EU4_OK) return status;

    GLint pack[6] = {0};
    const GLenum pack_keys[6] = {
        GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH, GL_PACK_SKIP_PIXELS,
        GL_PACK_SKIP_ROWS, GL_PACK_SWAP_BYTES, GL_PIXEL_PACK_BUFFER_BINDING,
    };
    for (size_t i = 0; i < 6; i++) glGetIntegerv(pack_keys[i], &pack[i]);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    for (size_t i = 0; i < 5; i++) glPixelStorei(pack_keys[i], i == 0 ? 1 : 0);

    status = collect_attachment(observation, phase, reason, reason_size);
    if (status == EU4_OK) {
        status = collect_uniforms(observation, phase, phase->attachment_name, reason,
                                  reason_size);
    }
    if (status == EU4_OK) {
        status = collect_attributes(observation, phase, reason, reason_size);
    }
    if (status == EU4_OK) {
        error = glGetError();
        if (error != GL_NO_ERROR) {
            status = execution(reason, reason_size, "observation_gl_error 0x%x",
                               (unsigned)error);
        }
    }
    if (status == EU4_OK) {
        int32_t width = phase->attachment_width;
        int32_t height = phase->attachment_height;
        size_t bytes = (size_t)width * (size_t)height * 4u;
        if (width > EU4_GL_MAX_EXTENT || height > EU4_GL_MAX_EXTENT ||
            bytes > EU4_GL_MAX_IMAGE_BYTES) {
            status = unsupported(reason, reason_size, "attachment_extent_unsupported %d/%d",
                                 (int)width, (int)height);
        } else {
            uint8_t *image = take(observation, bytes);
            if (image == NULL) {
                status = execution(reason, reason_size, "out_of_memory");
            } else {
                glReadBuffer((GLenum)phase->draw_buffer);
                glReadPixels(0, 0, width, height, GL_BGRA, GL_UNSIGNED_BYTE, image);
                if (glGetError() != GL_NO_ERROR) {
                    status = execution(reason, reason_size, "readback_failed");
                } else {
                    phase->image = image;
                    phase->image_bytes = bytes;
                }
            }
        }
    }
    glReadBuffer((GLenum)phase->read_buffer);
    for (size_t i = 0; i < 5; i++) glPixelStorei(pack_keys[i], pack[i]);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack[5]);
    return status;
}

Eu4Status eu4_gl_observe_before(Eu4GlObservation *observation, const Eu4Draw *draw,
                                char *reason, size_t reason_size) {
    if (observation == NULL || draw == NULL) {
        return invalid(reason, reason_size, "no_observation_or_draw");
    }
    if (draw->indexed) {
        return unsupported(reason, reason_size, "indexed_draw_unsupported");
    }
    observation->draw = *draw;
    observation->present[0] = false;
    observation->present[1] = false;
    Eu4Status status = observe(observation, 0, reason, reason_size);
    observation->present[0] = status == EU4_OK;
    return status;
}

Eu4Status eu4_gl_observe_after(Eu4GlObservation *observation, char *reason,
                               size_t reason_size) {
    if (observation == NULL || !observation->present[0]) {
        return invalid(reason, reason_size, "no_before_observation");
    }
    Eu4Status status = observe(observation, 1, reason, reason_size);
    observation->present[1] = status == EU4_OK;
    return status;
}

void eu4_gl_observation_release(Eu4GlObservation *observation) {
    if (observation == NULL) return;
    for (size_t i = 0; i < observation->allocation_count; i++) {
        free(observation->allocations[i]);
    }
    free(observation->allocations);
    memset(observation, 0, sizeof(*observation));
}

static void sink_text(Eu4GlSink sink, void *context, const char *text) {
    sink(context, text, strlen(text));
}

static void sink_format(Eu4GlSink sink, void *context, const char *format, ...) {
    char buffer[1024];
    va_list arguments;
    va_start(arguments, format);
    int length = vsnprintf(buffer, sizeof(buffer), format, arguments);
    va_end(arguments);
    if (length <= 0) return;
    if (length > (int)sizeof(buffer) - 1) length = (int)sizeof(buffer) - 1;
    sink(context, buffer, (size_t)length);
}

static void sink_digest_hex(Eu4GlSink sink, void *context,
                            const uint8_t digest[CC_SHA256_DIGEST_LENGTH]) {
    char text[CC_SHA256_DIGEST_LENGTH * 2 + 1];
    for (size_t i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        snprintf(text + i * 2, 3, "%02x", digest[i]);
    }
    text[CC_SHA256_DIGEST_LENGTH * 2] = 0;
    sink(context, "\"", 1);
    sink(context, text, CC_SHA256_DIGEST_LENGTH * 2);
    sink(context, "\"", 1);
}

static void sink_digest(Eu4GlSink sink, void *context, const uint8_t *bytes,
                        size_t size) {
    unsigned char hash[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes, (CC_LONG)size, hash);
    sink_digest_hex(sink, context, hash);
}

static void write_texture(Eu4GlSink sink, void *context,
                          const Eu4GlTexture *texture) {
    sink_format(sink, context, "{\"unit\":%u,\"width\":%d,\"height\":%d,\"format\":%d,"
                "\"sampler\":[", texture->unit, (int)texture->width,
                (int)texture->height, (int)texture->format);
    for (size_t i = 0; i < EU4_GL_SAMPLER_PARAMS; i++) {
        sink_format(sink, context, "%s%.9g", i == 0 ? "" : ",",
                    (double)texture->sampler[i]);
    }
    sink_text(sink, context, "]");
    if (texture->pixels != NULL) {
        sink_text(sink, context, ",\"sha256\":");
        sink_digest(sink, context, texture->pixels, texture->pixel_bytes);
    }
    sink_text(sink, context, "}");
}

static void write_phase(Eu4GlSink sink, void *context,
                        const Eu4GlPhase *phase, const Eu4Draw *draw,
                        const char *label, unsigned transition,
                        uint32_t index_type, int submitted) {
    sink_format(sink, context,
                "{\"phase\":\"%s\",\"transition\":%u,\"mode\":%u,\"first\":%d,"
                "\"count\":%u,\"index_type\":%u,\"submitted\":%d,\"gl_error\":%d,"
                "\"framebuffer_status\":%u,\"draw_buffer\":%d,\"read_buffer\":%d,"
                "\"viewport\":[%d,%d,%d,%d],\"scissor\":[%d,%d,%d,%d],"
                "\"scissor_enabled\":%d,\"blend\":%d,\"depth_test\":%d,"
                "\"stencil_test\":%d,\"cull\":%d,\"dither\":%d,"
                "\"color_mask\":[%d,%d,%d,%d],\"linked\":%d,"
                "\"active_attributes\":%d,\"active_uniforms\":%d",
                label, transition, draw->mode, (int)draw->first, draw->count,
                index_type, submitted, (int)phase->error,
                (unsigned)phase->framebuffer_status,
                (int)phase->draw_buffer, (int)phase->read_buffer,
                (int)phase->viewport[0], (int)phase->viewport[1],
                (int)phase->viewport[2], (int)phase->viewport[3],
                (int)phase->scissor[0], (int)phase->scissor[1],
                (int)phase->scissor[2], (int)phase->scissor[3],
                phase->scissor_enabled ? 1 : 0, phase->blend ? 1 : 0,
                phase->depth_test ? 1 : 0, phase->stencil_test ? 1 : 0,
                phase->cull ? 1 : 0, phase->dither ? 1 : 0,
                phase->color_mask[0], phase->color_mask[1], phase->color_mask[2],
                phase->color_mask[3], (int)phase->linked,
                (int)phase->active_attributes, (int)phase->active_uniforms);
    sink_text(sink, context, ",\"shader_sha256\":{\"vertex\":");
    sink_digest_hex(sink, context, phase->vertex_digest);
    sink_text(sink, context, ",\"pixel\":");
    sink_digest_hex(sink, context, phase->fragment_digest);
    sink_text(sink, context, "}");
    sink_format(sink, context,
                ",\"cull_mode\":%d,\"front_face\":%d,\"polygon_mode\":[%d,%d],"
                "\"polygon_offset\":%d,\"logic_enabled\":%d,\"logic_mode\":%d,"
                "\"multisample\":%d,\"framebuffer_srgb\":%d,\"alpha_test\":%d",
                (int)phase->cull_mode, (int)phase->front_face,
                (int)phase->polygon_mode[0], (int)phase->polygon_mode[1],
                phase->polygon_offset ? 1 : 0, phase->logic_enabled ? 1 : 0,
                (int)phase->logic_mode, phase->multisample ? 1 : 0,
                phase->framebuffer_srgb ? 1 : 0, phase->alpha_test ? 1 : 0);
    sink_format(sink, context,
                ",\"attachments\":{\"color_type\":%d,\"color_level\":%d,"
                "\"depth_type\":%d,\"stencil_type\":%d,\"format\":%d,"
                "\"width\":%d,\"height\":%d,\"samples\":%d}",
                (int)phase->attachment_type, (int)phase->attachment_level,
                (int)phase->depth_attachment_type,
                (int)phase->stencil_attachment_type, (int)phase->attachment_format,
                (int)phase->attachment_width, (int)phase->attachment_height,
                (int)phase->attachment_samples);
    sink_text(sink, context, ",\"uniforms\":{");
    for (size_t i = 0; i < phase->uniform_count; i++) {
        const Eu4GlUniform *uniform = &phase->uniforms[i];
        sink_format(sink, context, "%s\"%s\":", i == 0 ? "" : ",", uniform->name);
        if (uniform->kind == EU4_GL_UNIFORM_SAMPLER &&
            uniform->texture_index < phase->texture_count) {
            write_texture(sink, context, &phase->textures[uniform->texture_index]);
        } else if (uniform->kind == EU4_GL_UNIFORM_FLOATS) {
            sink_format(sink, context, "{\"components\":%u,\"elements\":%u,"
                        "\"sha256\":", uniform->components, uniform->elements);
            sink_digest(sink, context, (const uint8_t *)uniform->values,
                        uniform->value_bytes);
            sink_text(sink, context, "}");
        } else {
            sink_text(sink, context, "null");
        }
    }
    sink_text(sink, context, "},\"attributes\":{");
    for (size_t i = 0; i < phase->attribute_count; i++) {
        const Eu4GlAttribute *attribute = &phase->attributes[i];
        sink_format(sink, context,
                    "%s\"%s\":{\"location\":%d,\"enabled\":%d,\"components\":%u,"
                    "\"type\":%u,\"stride\":%d,\"normalized\":%d,\"offset\":%llu",
                    i == 0 ? "" : ",", attribute->name, (int)attribute->location,
                    attribute->enabled ? 1 : 0, attribute->components,
                    attribute->gl_type, (int)attribute->stride,
                    attribute->normalized ? 1 : 0,
                    (unsigned long long)attribute->offset);
        if (attribute->bytes != NULL) {
            sink_text(sink, context, ",\"sha256\":");
            sink_digest(sink, context, attribute->bytes, attribute->byte_count);
        }
        sink_text(sink, context, "}");
    }
    sink_text(sink, context, "}}");
}

void eu4_gl_observation_write(const Eu4GlObservation *observation, int phase,
                              const char *label, unsigned transition,
                              uint32_t index_type, int submitted,
                              Eu4GlSink sink, void *sink_context) {
    if (observation == NULL || phase < 0 || phase > 1 || sink == NULL ||
        !observation->present[phase] || label == NULL) {
        return;
    }
    write_phase(sink, sink_context, &observation->phase[phase],
                &observation->draw, label, transition, index_type, submitted);
}

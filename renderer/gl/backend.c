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
    const Eu4Workload *workload; /* prepared resources belong to this workload */
    GLuint color_texture;
    GLuint framebuffer;
    GLuint depth_texture;
    GLuint stencil_renderbuffer;
    GLuint program;
    GLuint *buffers;            /* one GL buffer per workload buffer resource */
    GLuint *textures;           /* one GL texture per canonical texture resource */
};

/* One diagnostic formatter for this backend; status is explicit. */
static Eu4Status report(Eu4Status status, char *reason, size_t size,
                        const char *format, ...) {
    if (reason != NULL && size > 0) {
        va_list args;
        va_start(args, format);
        vsnprintf(reason, size, format, args);
        va_end(args);
    }
    return status;
}

#define set_reason(reason, size, status, ...) report(status, reason, size, __VA_ARGS__)
#define fail(reason, size, ...) report(EU4_EXECUTION_ERROR, reason, size, __VA_ARGS__)
#define unsupported(reason, size, ...) report(EU4_UNSUPPORTED, reason, size, __VA_ARGS__)

/* Ordinary backend admission: the valid operations this OpenGL implementation
 * can execute faithfully. Common structural validation already ran; these are
 * capability limits only, checked before any GPU object is allocated. */
static bool same_sampler_state(const Eu4SamplerState *a, const Eu4SamplerState *b) {
    return a->min_filter == b->min_filter && a->mag_filter == b->mag_filter &&
           a->wrap_s == b->wrap_s && a->wrap_t == b->wrap_t &&
           a->wrap_r == b->wrap_r && a->min_lod == b->min_lod &&
           a->max_lod == b->max_lod && a->lod_bias == b->lod_bias &&
           a->compare_mode == b->compare_mode &&
           a->compare_func == b->compare_func && a->anisotropy == b->anisotropy &&
           a->gl_sampler_captured == b->gl_sampler_captured;
}

static Eu4Status check_supported_workload(const Eu4Workload *workload, char *reason,
                                          size_t reason_size) {
    const Eu4Target *target = &workload->target;
    const Eu4State *state = &workload->state;
    if (target->initialization != EU4_ATTACHMENT_SEED) {
        return unsupported(reason, reason_size,
                           "the OpenGL backend reconstructs seeded attachments only");
    }
    if (target->samples != 1) {
        return unsupported(reason, reason_size,
                           "only single-sample targets are reconstructed");
    }
    if (target->internal_format != 0x8058u &&
        target->internal_format != 0x8C43u) {
        return unsupported(reason, reason_size,
                           "target internal format 0x%x is not reconstructed",
                           target->internal_format);
    }
    if (target->initial_origin != EU4_ORIGIN_LOWER_LEFT) {
        return unsupported(reason, reason_size,
                           "the OpenGL backend uploads lower-left seed images only");
    }
    if (state->gl_captured == false) {
        return unsupported(reason, reason_size,
                           "the workload does not carry the captured GL render state");
    }
    if (workload->draw.indexed) {
        return unsupported(reason, reason_size, "indexed draws are not implemented");
    }
    if (workload->draw.instance_count != 1) {
        return unsupported(reason, reason_size, "instanced draws are not implemented");
    }
    if (workload->draw.mode > 6u) {
        return unsupported(reason, reason_size, "draw mode %u is not reconstructed",
                           workload->draw.mode);
    }
    GLint max_attributes = 0;
    GLint max_texture_units = 0;
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &max_attributes);
    glGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &max_texture_units);
    if (max_attributes <= 0 || max_texture_units <= 0) {
        return unsupported(reason, reason_size,
                           "the native attribute or texture-unit domain is unavailable");
    }
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        if (item->integer) {
            return unsupported(reason, reason_size,
                               "integer vertex attributes are not implemented");
        }
        if (item->divisor != 0) {
            return unsupported(reason, reason_size,
                               "instance-rate vertex attributes are not implemented");
        }
        if (item->enabled && item->name[0] == 0) {
            return unsupported(reason, reason_size,
                               "an enabled attribute has no GLSL name");
        }
        if (item->location >= (uint32_t)max_attributes) {
            return unsupported(reason, reason_size,
                               "attribute location %u exceeds the native domain",
                               item->location);
        }
    }
    for (size_t i = 0; i < workload->buffer_count; i++) {
        if (workload->buffers[i].bytes.size > (size_t)PTRDIFF_MAX) {
            return unsupported(reason, reason_size,
                               "buffer %zu exceeds the native signed size domain", i);
        }
    }
    for (size_t i = 0; i < workload->uniform_count; i++) {
        const Eu4Uniform *uniform = &workload->uniforms[i];
        if (uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1) {
            return unsupported(reason, reason_size,
                               "uniform %s type has no OpenGL submission yet",
                               uniform->name);
        }
    }
    for (size_t i = 0; i < workload->program.constant_count; i++) {
        if (workload->program.constants[i].consumed_bytes != 0) {
            return unsupported(reason, reason_size,
                               "constant block submission is not reconstructed");
        }
    }
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        const Eu4Texture *texture = &workload->textures[binding->texture_index];
        if (binding->unit >= (uint32_t)max_texture_units) {
            return unsupported(reason, reason_size,
                               "texture unit %u exceeds the native domain",
                               binding->unit);
        }
        if (binding->sampler.gl_sampler_captured == false) {
            return unsupported(reason, reason_size,
                               "texture unit %u does not carry captured sampler state",
                               binding->unit);
        }
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            if (level->compressed ||
                (level->internal_format != 0x8058u &&
                 level->internal_format != 0x8C43u)) {
                return unsupported(reason, reason_size,
                                   "texture unit %u level %u format is not reconstructed",
                                   binding->unit, level->level);
            }
            if (level->layout != EU4_LAYOUT_RGBA8) {
                return unsupported(reason, reason_size,
                                   "texture unit %u level %u is not RGBA8-ordered",
                                   binding->unit, level->level);
            }
        }
        for (size_t j = 0; j < i; j++) {
            const Eu4TextureBinding *other = &workload->texture_bindings[j];
            if (other->texture_index != binding->texture_index) continue;
            if (!same_sampler_state(&other->sampler, &binding->sampler)) {
                return unsupported(reason, reason_size,
                                   "one texture resource is bound with incompatible "
                                   "per-unit sampler state");
            }
        }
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
    }
    if (state->polygon_mode_front < GL_POINT || state->polygon_mode_front > GL_FILL ||
        state->polygon_mode_back < GL_POINT || state->polygon_mode_back > GL_FILL) {
        return unsupported(reason, reason_size, "an unsupported polygon mode was captured");
    }
    return EU4_OK;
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

static void prepare_attachment_texture(GLuint *handle, GLint internal,
                                       GLsizei width, GLsizei height,
                                       GLenum format, GLenum type, bool depth) {
    glGenTextures(1, handle);
    glBindTexture(GL_TEXTURE_2D, *handle);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    if (depth) glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_NONE);
    glTexImage2D(GL_TEXTURE_2D, 0, internal, width, height, 0, format, type, NULL);
}

static Eu4Status prepare_target(const Eu4Workload *workload,
                                Eu4GlResources *resources, char *reason,
                                size_t reason_size) {
    const Eu4Target *target = &workload->target;
    GLenum color_internal = (GLenum)target->internal_format;

    prepare_attachment_texture(&resources->color_texture, (GLint)color_internal,
                               (GLsizei)target->width, (GLsizei)target->height,
                               GL_RGBA, GL_UNSIGNED_BYTE, false);

    glGenFramebuffers(1, &resources->framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           resources->color_texture, 0);

    if (target->depth_bits > 0) {
        GLenum internal = GL_DEPTH_COMPONENT24;
        if (target->depth_bits == 32) internal = GL_DEPTH_COMPONENT32;
        else if (target->depth_bits == 16) internal = GL_DEPTH_COMPONENT16;
        prepare_attachment_texture(&resources->depth_texture, (GLint)internal,
                                   (GLsizei)target->width, (GLsizei)target->height,
                                   GL_DEPTH_COMPONENT, GL_FLOAT, true);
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
    const struct {
        GLenum attachment;
        GLenum parameter;
        GLint declared;
        bool present;
    } precisions[] = {
        {GL_DEPTH_ATTACHMENT, GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE,
         (GLint)target->depth_bits, target->depth_bits > 0},
        {GL_STENCIL_ATTACHMENT, GL_FRAMEBUFFER_ATTACHMENT_STENCIL_SIZE,
         (GLint)target->stencil_bits, target->stencil_bits > 0},
        {GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE,
         (GLint)target->color_bits[0], true},
        {GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_GREEN_SIZE,
         (GLint)target->color_bits[1], true},
        {GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_BLUE_SIZE,
         (GLint)target->color_bits[2], true},
        {GL_COLOR_ATTACHMENT0, GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE,
         (GLint)target->color_bits[3], true},
    };
    for (size_t i = 0; i < sizeof(precisions) / sizeof(precisions[0]); i++) {
        if (!precisions[i].present) continue;
        glGetFramebufferAttachmentParameteriv(GL_FRAMEBUFFER,
                                              precisions[i].attachment,
                                              precisions[i].parameter, &actual);
        if (actual != precisions[i].declared) {
            return unsupported(reason, reason_size,
                               "target attachment precision does not match the declaration");
        }
    }

    /* Authorised seed image; admission already restricted it to lower-left. */
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    glViewport(0, 0, (GLsizei)target->width, (GLsizei)target->height);
    glBindTexture(GL_TEXTURE_2D, resources->color_texture);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, (GLsizei)target->width,
                    (GLsizei)target->height,
                    target->initial_layout == EU4_LAYOUT_BGRA8 ? GL_BGRA : GL_RGBA,
                    GL_UNSIGNED_BYTE, target->initial_color.data);
    if (target->depth_bits > 0) {
        glClearDepth((GLdouble)target->initial_depth);
        glClear(GL_DEPTH_BUFFER_BIT);
    }
    if (target->stencil_bits > 0) {
        glClearStencil((GLint)target->initial_stencil);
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
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        const Eu4Texture *texture = &workload->textures[binding->texture_index];
        const Eu4SamplerState *sampler = &binding->sampler;
        if (resources->textures[binding->texture_index] != 0) continue;
        GLuint *handle = &resources->textures[binding->texture_index];
        glActiveTexture(GL_TEXTURE0 + binding->unit);
        glGenTextures(1, handle);
        glBindTexture(GL_TEXTURE_2D, *handle);
        for (size_t j = 0; j < texture->level_count; j++) {
            const Eu4TextureLevel *level = &texture->levels[j];
            /* The recorder always read levels as RGBA8, so the upload layout is
               RGBA whatever the internal format. Admission already restricted
               the represented formats to the uncompressed RGBA8 pair. */
            glTexImage2D(GL_TEXTURE_2D, (GLint)level->level,
                         (GLint)level->internal_format, (GLsizei)level->width,
                         (GLsizei)level->height, 0, GL_RGBA, GL_UNSIGNED_BYTE,
                         level->data.data);
        }
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL,
                        (GLint)texture->base_level);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL,
                        (GLint)texture->max_level);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER,
                        (GLint)sampler->min_filter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
                        (GLint)sampler->mag_filter);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, (GLint)sampler->wrap_s);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, (GLint)sampler->wrap_t);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MIN_LOD, sampler->min_lod);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_LOD, sampler->max_lod);
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_LOD_BIAS, sampler->lod_bias);
        if (sampler->compare_mode != 0) {
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE,
                            (GLint)sampler->compare_mode);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC,
                            (GLint)sampler->compare_func);
        }
        if (sampler->anisotropy > 1.0f) {
            glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                            sampler->anisotropy);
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
        glBindAttribLocation(resources->program, item->location, item->name);
    }
    glLinkProgram(resources->program);
    GLint linked = 0;
    glGetProgramiv(resources->program, GL_LINK_STATUS, &linked);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!linked) {
        char log[4096] = {0};
        GLsizei used = 0;
        glGetProgramInfoLog(resources->program, sizeof(log), &used, log);
        return fail(reason, reason_size, "program link failed: %.*s", (int)used, log);
    }
    /* Every active shader input must be a captured enabled attribute at its
       captured location. Enabled but inactive arrays are valid GL state and
       are left alone. */
    GLint active = 0;
    glGetProgramiv(resources->program, GL_ACTIVE_ATTRIBUTES, &active);
    for (GLint i = 0; i < active; i++) {
        char name[EU4_NAME_CAP] = {0};
        GLsizei length = 0;
        GLint size = 0;
        GLenum type = 0;
        glGetActiveAttrib(resources->program, (GLuint)i, sizeof(name), &length,
                          &size, &type, name);
        /* One array element per captured attribute; matrices consume several
           locations and arrays represent composite linkage the submission
           model does not establish. Admit float scalars/vectors only. */
        if (size != 1 ||
            (type != GL_FLOAT && type != 0x8B50u && type != 0x8B51u &&
             type != 0x8B52u)) {
            return unsupported(reason, reason_size,
                               "active shader input %s uses an unsupported array "
                               "or composite type", name);
        }
        const Eu4Attribute *captured = NULL;
        for (size_t j = 0; j < workload->attribute_count; j++) {
            const Eu4Attribute *item = &workload->attributes[j];
            if (item->enabled && strcmp(item->name, name) == 0) {
                captured = item;
                break;
            }
        }
        if (captured == NULL) {
            return unsupported(reason, reason_size,
                               "attribute %s is active but was not captured", name);
        }
        GLint linked_at = glGetAttribLocation(resources->program, name);
        if (linked_at != (GLint)captured->location) {
            return fail(reason, reason_size,
                        "attribute %s linked at %d, captured at %u", name,
                        (int)linked_at, captured->location);
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_buffers(const Eu4Workload *workload,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    if (workload->buffer_count > 0) {
        resources->buffers = calloc(workload->buffer_count, sizeof(GLuint));
        if (resources->buffers == NULL) {
            return fail(reason, reason_size, "out of memory");
        }
    }
    /* One GPU buffer per workload buffer resource, uploaded exactly once even
       when several attributes consume it at different offsets and strides. */
    for (size_t i = 0; i < workload->buffer_count; i++) {
        const Eu4Bytes bytes = workload->buffers[i].bytes;
        glGenBuffers(1, &resources->buffers[i]);
        glBindBuffer(GL_ARRAY_BUFFER, resources->buffers[i]);
        glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)bytes.size, bytes.data,
                     GL_STATIC_DRAW);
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
    Eu4Status status = check_supported_workload(workload, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4GlResources *resources = calloc(1, sizeof(Eu4GlResources));
    if (resources == NULL) return fail(reason, reason_size, "out of memory");
    resources->workload = workload;
    status = prepare_target(workload, resources, reason, reason_size);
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

static void apply_state(const Eu4Workload *workload) {
    const Eu4State *state = &workload->state;
    if (state->blend) {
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
    /* Front and back modes are distinct captured state: applying one value to
       GL_FRONT_AND_BACK would silently fill back-facing wireframe geometry.
       Admission already refused modes outside GL_POINT..GL_FILL. */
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
        switch (item->rows) {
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

static void bind_attributes(const Eu4Workload *workload,
                            Eu4GlResources *resources) {
    for (size_t i = 0; i < workload->attribute_count; i++) {
        const Eu4Attribute *item = &workload->attributes[i];
        GLuint index = (GLuint)item->location;
        if (item->enabled == false) {
            /* A disabled attribute reads no resource, so nothing is bound. */
            glDisableVertexAttribArray(index);
            continue;
        }
        glBindBuffer(GL_ARRAY_BUFFER, resources->buffers[item->buffer_index]);
        glEnableVertexAttribArray(index);
        glVertexAttribPointer(index, (GLint)item->components, (GLenum)item->gl_type,
                              (GLboolean)(item->normalized ? GL_TRUE : GL_FALSE),
                              item->stride, (const void *)(intptr_t)item->offset);
    }
}

Eu4Status gl_bind(Eu4GlResources *resources, char *reason, size_t reason_size) {
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload was supplied");
    }
    const Eu4Workload *workload = resources->workload;
    glBindFramebuffer(GL_FRAMEBUFFER, resources->framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    apply_state(workload);

    glUseProgram(resources->program);
    for (size_t i = 0; i < workload->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &workload->texture_bindings[i];
        glActiveTexture(GL_TEXTURE0 + binding->unit);
        glBindTexture(GL_TEXTURE_2D, resources->textures[binding->texture_index]);
    }
    Eu4Status status = bind_uniforms(workload, resources, reason, reason_size);
    if (status != EU4_OK) return status;
    bind_attributes(workload, resources);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "state restoration produced a GL error");
    }
    return EU4_OK;
}

Eu4Status gl_draw(Eu4GlResources *resources, char *reason, size_t reason_size) {
    Eu4Status status = gl_bind(resources, reason, reason_size);
    if (status != EU4_OK) return status;
    const Eu4Workload *workload = resources->workload;
    glDrawArrays((GLenum)workload->draw.mode, workload->draw.first,
                 (GLsizei)workload->draw.count);
    /* Completion and readback belong to the calling adapter: live execution
       must not inherit a GPU barrier after every draw. The trusted observer
       synchronises before its post-draw observation. */
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        return fail(reason, reason_size, "the draw produced GL error 0x%x", error);
    }
    return EU4_OK;
}

Eu4Status gl_read_color(Eu4GlResources *resources, uint8_t *pixels,
                        char *reason, size_t reason_size) {
    if (resources == NULL || pixels == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT, "no readback target");
    }
    const Eu4Workload *workload = resources->workload;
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
    const Eu4Workload *workload = resources->workload;
    if (resources->textures != NULL) {
        glDeleteTextures((GLsizei)workload->texture_count, resources->textures);
        free(resources->textures);
    }
    if (resources->buffers != NULL) {
        glDeleteBuffers((GLsizei)workload->buffer_count, resources->buffers);
        free(resources->buffers);
    }
    if (resources->stencil_renderbuffer != 0) {
        glDeleteRenderbuffers(1, &resources->stencil_renderbuffer);
    }
    if (resources->depth_texture != 0) glDeleteTextures(1, &resources->depth_texture);
    if (resources->color_texture != 0) glDeleteTextures(1, &resources->color_texture);
    if (resources->framebuffer != 0) glDeleteFramebuffers(1, &resources->framebuffer);
    free(resources);
}

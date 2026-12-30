/* Faithful OpenGL execution of one typed workload.
 *
 * Transplanted from the historical selected-draw control executor, with the
 * file interface, the global request record, the CLI and the execution-report
 * format removed. What remains is the scientific content: reconstructed targets
 * with their declared precision, authorized initial contents, the captured
 * textures, programs, uniforms and vertex data, the captured render state,
 * exactly the requested submissions through the original OpenGL API, and an
 * error-checked readback.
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
#include "../draw_semantics.h"

#ifndef GL_FRAMEBUFFER_SRGB
#define GL_FRAMEBUFFER_SRGB 0x8DB9
#endif
#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#endif
#ifndef GL_DEPTH_COMPONENT32
#define GL_DEPTH_COMPONENT32 0x81A7
#endif
#ifndef GL_DEPTH24_STENCIL8
#define GL_DEPTH24_STENCIL8 0x88F0
#endif
#ifndef GL_MAX_SAMPLES
#define GL_MAX_SAMPLES 0x8D57
#endif
#ifndef GL_HALF_FLOAT
#define GL_HALF_FLOAT 0x140B
#endif
#ifndef GL_TEXTURE_COMPARE_MODE
#define GL_TEXTURE_COMPARE_MODE 0x884C
#define GL_TEXTURE_COMPARE_FUNC 0x884D
#endif

#define GL_FORMAT_RGBA8 0x8058u
#define GL_FORMAT_RGB8 0x8051u
#define GL_FORMAT_R32F 0x822Eu
#define GL_FORMAT_SRGB8_ALPHA8 0x8C43u
#define GL_FORMAT_RGBA16F 0x881Au
#define GL_FORMAT_BC3 0x83F3u

/* One reflected native uniform of a linked program. `name` is the canonical
 * base identifier; the terminal "[0]" alias is normalized away once. */
typedef struct {
    char name[EU4_NAME_CAP];
    GLint location;
    GLenum type;
    GLint elements;
    bool array;              /* the reflected native name carried "[0]" */
} Eu4GlUniform;

/* One linked program and its reflected uniform interface. */
typedef struct {
    GLuint handle;
    Eu4GlUniform *uniforms;
    size_t uniform_count;
    Eu4Attribute *linkage;   /* the admitted attribute interface */
    size_t linkage_count;
} Eu4GlProgram;

/* Device capabilities fixed at preparation and reused by every admission. */
typedef struct {
    GLint max_attributes;
    GLint max_texture_units;
    GLint max_samples;
    bool anisotropy;
} Eu4GlCapabilities;

/* One framebuffer configuration and the storage it owns. A canonical texture
 * resource owns single-sample target-backed colour storage, so owned_color
 * stays zero then. Multisampled targets allocate renderbuffer storage and a
 * dedicated single-sample resolve FBO for readback and texture transfers. */
typedef struct {
    GLuint framebuffer;
    bool default_drawable;
    GLuint owned_color;
    bool color_renderbuffer;
    GLuint depth;
    GLuint stencil;
    GLuint resolve_framebuffer;
    GLuint resolve_color;
} Eu4GlTarget;

static GLenum target_buffer(const Eu4GlTarget *entry) {
    return entry->default_drawable ? GL_BACK : GL_COLOR_ATTACHMENT0;
}

#include "gl/readback.h"

struct Eu4GlResources {
    const Eu4Workload *workload; /* prepared resources belong to this workload */
    size_t target_count;
    size_t program_count;
    Eu4GlTarget *targets;
    GLuint *textures;            /* one GL texture per canonical texture resource */
    GLuint *buffers;             /* one GL buffer per workload buffer resource */
    uint32_t borrowed_buffer;
    Eu4GlProgram *programs;      /* one linked program per used program entry */
    size_t next_operation;       /* the only operation admissible next */
    bool execution_failed;       /* a failed operation prevents any successor */
    bool *attribute_enabled;     /* native vertex-array enable state we own */
    GLint max_attributes;
    bool anisotropy_supported;
    Eu4GlCapabilities caps;
    /* Runtime resource tables. The seed entries mirror the workload; later
     * incremental allocations append with distinct, non-recycled indices. */
    size_t buffer_capacity;
    size_t texture_capacity;
    Eu4Buffer *buffer_descriptors;
    Eu4Liveness *buffer_alive;
    Eu4Texture *texture_descriptors;
    Eu4Liveness *texture_alive;
    bool incremental;  /* immutable execution mode fixed at preparation */
};

static Eu4Status reflect_uniforms(GLuint program, Eu4GlUniform **out,
                                  size_t *out_count, char *reason,
                                  size_t reason_size);
static Eu4Status apply_uniform_interface(const Eu4Workload *workload,
                                         const Eu4GlUniform *active, size_t count,
                                         const Eu4DrawOperation *draw, bool bind,
                                         char *reason, size_t reason_size);
static void submit_clear(GLbitfield mask, const float color[4], double depth,
                         int32_t stencil);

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

static bool same_sampler_state(const Eu4SamplerState *a, const Eu4SamplerState *b) {
    return a->min_filter == b->min_filter && a->mag_filter == b->mag_filter &&
           a->wrap_s == b->wrap_s && a->wrap_t == b->wrap_t &&
           a->wrap_r == b->wrap_r && a->min_lod == b->min_lod &&
           a->max_lod == b->max_lod && a->lod_bias == b->lod_bias &&
           a->compare_mode == b->compare_mode &&
           a->compare_func == b->compare_func && a->anisotropy == b->anisotropy &&
           a->gl_sampler_captured == b->gl_sampler_captured;
}


/* A target-backed texture declares level 0 through its target. */
static bool texture_storage_only(const Eu4Texture *texture) {
    return texture->level_count == 0;
}

static Eu4Status check_target(const Eu4Target *target, size_t index,
                              GLint max_samples, char *reason,
                              size_t reason_size) {
    if (target->samples == 0 ||
        (target->samples > 1 && target->samples > (uint32_t)max_samples)) {
        return unsupported(reason, reason_size,
                           "target %zu sample count %u exceeds native support (%d)",
                           index, target->samples, (int)max_samples);
    }
    if (target->samples > 1 && target->color_texture >= 0) {
        return unsupported(reason, reason_size,
                           "target %zu multisampled colour attachment cannot alias a 2D texture",
                           index);
    }
    if (target->internal_format != GL_FORMAT_RGBA8 &&
        target->internal_format != GL_FORMAT_RGB8 &&
        target->internal_format != GL_FORMAT_SRGB8_ALPHA8 &&
        target->internal_format != GL_FORMAT_R32F) {
        return unsupported(reason, reason_size,
                           "target %zu internal format 0x%x is not reconstructed",
                           index, target->internal_format);
    }
    if (target->samples > 1 && target->internal_format == GL_FORMAT_R32F) {
        return unsupported(reason, reason_size,
                           "target %zu multisampled R32F colour attachment is not reconstructed",
                           index);
    }
    if (target->initialization == EU4_ATTACHMENT_SEED &&
        target->initial_origin != EU4_ORIGIN_LOWER_LEFT) {
        return unsupported(reason, reason_size,
                           "target %zu uploads a non-lower-left seed image", index);
    }
    if (target->depth_bits != 0 && target->depth_bits != 16 &&
        target->depth_bits != 24 && target->depth_bits != 32) {
        return unsupported(reason, reason_size,
                           "target %zu depth precision %u is not reconstructed",
                           index, target->depth_bits);
    }
    if (target->stencil_bits != 0 && target->stencil_bits != 8) {
        return unsupported(reason, reason_size,
                           "target %zu stencil precision %u is not reconstructed",
                           index, target->stencil_bits);
    }
    /* Existing attachments have no reconstructed contents; seeded, cleared and
       validated undefined attachments are admitted. */
    if (target->initialization == EU4_ATTACHMENT_EXISTING) {
        return unsupported(reason, reason_size,
                           "target %zu is an existing attachment, which is not "
                           "reconstructed; seed or clear it explicitly", index);
    }
    return EU4_OK;
}


/* The captured base/max range and effective filter decide the required chain.
 * Target-backed storage is level zero only. */
static Eu4Status check_mip_chain(const Eu4Texture *texture, size_t index,
                                 const Eu4SamplerState *sampler, char *reason,
                                 size_t reason_size) {
    const Eu4TextureLevel *base_level = NULL;
    int32_t required = 0;
    int32_t failed = 0;
    switch (eu4_gfx_mip_chain(texture, sampler->min_filter, &base_level,
                              &required, &failed)) {
        case EU4_MIP_CHAIN_OK:
            return EU4_OK;
        case EU4_MIP_CHAIN_INVALID_RANGE:
            return unsupported(reason, reason_size,
                               "texture %zu has an invalid level range", index);
        case EU4_MIP_CHAIN_TARGET_RANGE:
            return unsupported(reason, reason_size,
                               "texture %zu target storage requires levels 0..0",
                               index);
        case EU4_MIP_CHAIN_TARGET_MIP:
            return unsupported(reason, reason_size,
                               "texture %zu target storage has no mip chain",
                               index);
        case EU4_MIP_CHAIN_BASE_MISSING:
            return unsupported(reason, reason_size,
                               "texture %zu has no declared base level", index);
        case EU4_MIP_CHAIN_LEVEL_MISSING:
            return unsupported(reason, reason_size,
                               "texture %zu is missing required mip level %d",
                               index, (int)failed);
        case EU4_MIP_CHAIN_FORMAT:
            return unsupported(reason, reason_size,
                               "texture %zu mip level %d disagrees on its format",
                               index, (int)failed);
        case EU4_MIP_CHAIN_EXTENT:
            return unsupported(reason, reason_size,
                               "texture %zu mip level %d disagrees with its extent",
                               index, (int)failed);
    }
    return unsupported(reason, reason_size, "texture %zu has no valid mip chain",
                       index);
}

static Eu4Status check_draw_operation(const Eu4Workload *workload,
                                      const Eu4DrawOperation *draw, size_t ordinal,
                                      char *reason, size_t reason_size) {
    const Eu4State *state = &draw->state;
    const Eu4Draw *geometry = &draw->draw;
    if (state->gl_captured == false) {
        return unsupported(reason, reason_size,
                           "operation %zu does not carry the captured GL render state",
                           ordinal);
    }
    if (geometry->instance_count != 1) {
        return unsupported(reason, reason_size,
                           "operation %zu is an instanced draw", ordinal);
    }
    if (geometry->mode > 6u) {
        return unsupported(reason, reason_size,
                           "operation %zu draw mode %u is not reconstructed", ordinal,
                           geometry->mode);
    }
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->integer) {
            return unsupported(reason, reason_size,
                               "operation %zu uses integer vertex attributes", ordinal);
        }
        if (item->divisor != 0) {
            return unsupported(reason, reason_size,
                               "operation %zu uses instance-rate vertex attributes",
                               ordinal);
        }
        if (item->enabled && item->name[0] == 0) {
            return unsupported(reason, reason_size,
                               "operation %zu has an enabled attribute without a "
                               "GLSL name", ordinal);
        }
    }
    for (size_t i = 0; i < draw->uniform_count; i++) {
        const Eu4Uniform *uniform = &draw->uniforms[i];
        /* No retained workload supplies another form; the contract still
         * represents them and this backend refuses them precisely. */
        if (uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1) {
            return unsupported(reason, reason_size,
                               "operation %zu uniform %s type has no OpenGL "
                               "submission", ordinal, uniform->name);
        }
    }
    const Eu4Program *program = &workload->programs[draw->program];
    for (size_t i = 0; i < program->constant_count; i++) {
        if (program->constants[i].consumed_bytes != 0) {
            return unsupported(reason, reason_size,
                               "operation %zu consumes a constant block that is not "
                               "reconstructed", ordinal);
        }
    }
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &draw->texture_bindings[i];
        const Eu4Texture *texture = &workload->textures[binding->texture_index];
        if (binding->sampler.gl_sampler_captured == false) {
            return unsupported(reason, reason_size,
                               "operation %zu texture unit %u does not carry "
                               "captured sampler state", ordinal, binding->unit);
        }
        if (binding->sampler.compare_mode != 0 &&
            binding->sampler.compare_mode != GL_COMPARE_R_TO_TEXTURE) {
            return unsupported(reason, reason_size,
                               "operation %zu texture unit %u uses a sampler mode "
                               "that is not reconstructed", ordinal, binding->unit);
        }
        Eu4Status status = check_mip_chain(texture, binding->texture_index,
                                           &binding->sampler, reason, reason_size);
        if (status != EU4_OK) return status;
        for (size_t j = 0; j < i; j++) {
            const Eu4TextureBinding *other = &draw->texture_bindings[j];
            if (other->texture_index != binding->texture_index) continue;
            if (!same_sampler_state(&other->sampler, &binding->sampler)) {
                return unsupported(reason, reason_size,
                                   "operation %zu binds one texture with "
                                   "incompatible per-unit sampler state", ordinal);
            }
        }
    }
    if (state->blend) {
        const uint32_t factors[4] = {state->blend_src_rgb, state->blend_dst_rgb,
                                     state->blend_src_alpha, state->blend_dst_alpha};
        for (int i = 0; i < 4; i++) {
            if (factors[i] >= 0x8001u && factors[i] <= 0x8004u) {
                return unsupported(reason, reason_size,
                                   "operation %zu did not capture a constant blend "
                                   "colour", ordinal);
            }
        }
    }
    if (state->polygon_mode_front < GL_POINT ||
        state->polygon_mode_front > GL_FILL ||
        state->polygon_mode_back < GL_POINT ||
        state->polygon_mode_back > GL_FILL) {
        return unsupported(reason, reason_size,
                           "operation %zu captured an unsupported polygon mode",
                           ordinal);
    }
    return EU4_OK;
}

static Eu4Status check_operation(const Eu4Workload *workload,
                                 const Eu4GlCapabilities *caps,
                                 const Eu4Operation *operation, size_t ordinal,
                                 char *reason, size_t reason_size) {
    if (operation->kind == EU4_OP_DRAW) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        Eu4Status status = check_draw_operation(workload, draw, ordinal, reason,
                                                reason_size);
        if (status != EU4_OK) return status;
        for (size_t j = 0; j < draw->attribute_count; j++) {
            if (draw->attributes[j].location >= (uint32_t)caps->max_attributes) {
                return unsupported(reason, reason_size,
                                   "operation %zu attribute location %u exceeds "
                                   "the native domain", ordinal,
                                   draw->attributes[j].location);
            }
        }
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            if (!caps->anisotropy &&
                draw->texture_bindings[j].sampler.anisotropy > 1.0f) {
                return unsupported(reason, reason_size,
                                   "operation %zu requests anisotropic filtering "
                                   "that is not available", ordinal);
            }
            if (draw->texture_bindings[j].unit >=
                (uint32_t)caps->max_texture_units) {
                return unsupported(reason, reason_size,
                                   "operation %zu texture unit %u exceeds the "
                                   "native domain", ordinal,
                                   draw->texture_bindings[j].unit);
            }
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_CLEAR) {
        const Eu4Clear *clear = &operation->value.clear;
        if (clear->state.gl_captured == false) {
            return unsupported(reason, reason_size,
                               "operation %zu clear does not carry the captured GL "
                               "render state", ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_UPDATE) return EU4_OK;
    if (operation->kind == EU4_OP_BUFFER_DESTROY) return EU4_OK;
    if (operation->kind == EU4_OP_BUFFER_RECREATE) return EU4_OK;
    if (operation->kind == EU4_OP_TEXTURE_UPDATE) return EU4_OK;
    if (operation->kind == EU4_OP_TEXTURE_DESTROY) return EU4_OK;
    if (operation->kind == EU4_OP_TEXTURE_RECREATE) return EU4_OK;
    if (operation->kind == EU4_OP_FRAME) return EU4_OK;
    if (operation->kind == EU4_OP_TRANSFER) return EU4_OK;
    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                      "operation %zu has an unknown kind", ordinal);
}

/* Backend admission: the valid operations this OpenGL implementation can
 * execute faithfully, checked before any workload GPU object is allocated. */
static Eu4Status check_supported_workload(const Eu4Workload *workload,
                                          const Eu4GlCapabilities *caps,
                                          char *reason, size_t reason_size) {
    size_t targets = workload->target_count;
    for (size_t i = 0; i < targets; i++) {
        Eu4Status status = check_target(&workload->targets[(uint32_t)i],
                                        i, caps->max_samples, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    for (size_t i = 0; i < workload->operation_count; i++) {
        Eu4Status status = check_operation(workload, caps,
                                           &workload->operations[i], i, reason,
                                           reason_size);
        if (status != EU4_OK) return status;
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

static void prepare_file_texture(GLuint *handle, GLint internal, GLsizei width,
                                 GLsizei height, GLenum format, GLenum type,
                                 bool depth) {
    glGenTextures(1, handle);
    glBindTexture(GL_TEXTURE_2D, *handle);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE);
    if (depth) glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE, GL_NONE);
    glTexImage2D(GL_TEXTURE_2D, 0, internal, width, height, 0, format, type, NULL);
}

#ifndef GL_PIXEL_UNPACK_BUFFER
#define GL_PIXEL_UNPACK_BUFFER 0x88EF
#endif
#ifndef GL_PIXEL_PACK_BUFFER
#define GL_PIXEL_PACK_BUFFER 0x88ED
#endif
#ifndef GL_UNPACK_SWAP_BYTES
#define GL_UNPACK_SWAP_BYTES 0x0CF0
#endif
#ifndef GL_PACK_SWAP_BYTES
#define GL_PACK_SWAP_BYTES 0x0D00
#endif

/* This backend owns its context, so it establishes the exact transfer state it
 * needs instead of inheriting defaults. */
static void tight_unpack(void) {
    glBindBuffer(GL_PIXEL_UNPACK_BUFFER, 0);
    glPixelStorei(GL_UNPACK_ALIGNMENT, 1);
    glPixelStorei(GL_UNPACK_ROW_LENGTH, 0);
    glPixelStorei(GL_UNPACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_UNPACK_SKIP_ROWS, 0);
    glPixelStorei(GL_UNPACK_SWAP_BYTES, GL_FALSE);
}

/* Upload one declared level into the currently bound texture. */
static Eu4Status upload_level(const Eu4TextureLevel *level, GLenum target,
                              uint32_t face, char *reason, size_t reason_size) {
    uint32_t row_bytes = 0;
    uint64_t payload = 0;
    if (level->width > INT32_MAX ||
        level->height > INT32_MAX ||
        !eu4_gfx_texture_extent(level->internal_format, level->width,
                                level->height, &row_bytes, &payload) ||
        payload > INT32_MAX) {
        return unsupported(reason, reason_size,
                           "texture level extent exceeds the native parameter domain");
    }
    tight_unpack();
    const Eu4Bytes data = target == GL_TEXTURE_2D ? level->data
                                                  : level->faces[face];
    if (level->compressed) {
        glCompressedTexImage2D(target, (GLint)level->level,
                               (GLint)level->internal_format,
                               (GLsizei)level->width, (GLsizei)level->height, 0,
                               (GLsizei)payload, data.data);
    } else {
        GLenum format = GL_RGBA;
        GLenum type = GL_UNSIGNED_BYTE;
        if (level->layout == EU4_LAYOUT_BGRA8) {
            format = GL_BGRA;
        } else if (level->layout == EU4_LAYOUT_RGBA16F) {
            type = GL_HALF_FLOAT;
        } else if (level->layout == EU4_LAYOUT_L8) {
            format = GL_LUMINANCE;
        }
        glTexImage2D(target, (GLint)level->level,
                     (GLint)level->internal_format, (GLsizei)level->width,
                     (GLsizei)level->height, 0, format, type, data.data);
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size,
                    "texture level %d upload produced a GL error", level->level);
    }
    return EU4_OK;
}

static Eu4Status prepare_texture(const Eu4Texture *texture, size_t index,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    if (texture_storage_only(texture)) return EU4_OK; /* created by its target */
    GLuint *handle = &resources->textures[index];
    glGenTextures(1, handle);
    glBindTexture(texture->target, *handle);
    for (size_t i = 0; i < texture->level_count; i++) {
        const Eu4TextureLevel *level = &texture->levels[i];
        uint32_t faces = texture->target == GL_TEXTURE_CUBE_MAP
                             ? EU4_MAX_CUBE_FACES : 1u;
        for (uint32_t face = 0; face < faces; face++) {
            GLenum target = texture->target == GL_TEXTURE_CUBE_MAP
                                ? GL_TEXTURE_CUBE_MAP_POSITIVE_X + face
                                : GL_TEXTURE_2D;
            Eu4Status status = upload_level(level, target, face, reason,
                                            reason_size);
            if (status != EU4_OK) return status;
        }
    }
    glTexParameteri(texture->target, GL_TEXTURE_BASE_LEVEL, texture->base_level);
    glTexParameteri(texture->target, GL_TEXTURE_MAX_LEVEL, texture->max_level);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "texture preparation produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status allocate_buffer(GLuint *name, Eu4Bytes payload, char *reason,
                                 size_t reason_size) {
    if (payload.size > (size_t)PTRDIFF_MAX) {
        return unsupported(reason, reason_size,
                           "the buffer exceeds the native signed size domain");
    }
    glGenBuffers(1, name);
    glBindBuffer(GL_ARRAY_BUFFER, *name);
    glBufferData(GL_ARRAY_BUFFER, (GLsizeiptr)payload.size, payload.data,
                 GL_STATIC_DRAW);
    if (glGetError() != GL_NO_ERROR) {
        glDeleteBuffers(1, name);
        *name = 0;
        return fail(reason, reason_size, "buffer creation produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status prepare_buffers(Eu4GlResources *resources, GLuint borrowed, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    if (workload->buffer_count > 0) {
        resources->buffers = calloc(workload->buffer_count, sizeof(GLuint));
        if (resources->buffers == NULL) {
            return fail(reason, reason_size, "out of memory");
        }
    }
    for (size_t i = 0; i < workload->buffer_count; i++) {
        if (i == resources->borrowed_buffer) {
            resources->buffers[i] = borrowed;
            continue;
        }
        Eu4Status status = allocate_buffer(&resources->buffers[i],
                                           workload->buffers[i].bytes, reason,
                                           reason_size);
        if (status != EU4_OK) return status;
    }
    return EU4_OK;
}

static void allocate_renderbuffer(GLuint *handle, uint32_t samples,
                                  GLenum internal, uint32_t width,
                                  uint32_t height) {
    glGenRenderbuffers(1, handle);
    glBindRenderbuffer(GL_RENDERBUFFER, *handle);
    if (samples > 1) {
        glRenderbufferStorageMultisample(GL_RENDERBUFFER, (GLsizei)samples,
                                         internal, (GLsizei)width,
                                         (GLsizei)height);
    } else {
        glRenderbufferStorage(GL_RENDERBUFFER, internal, (GLsizei)width,
                              (GLsizei)height);
    }
}

/* Allocation and initialization are distinct: allocation establishes storage,
 * initialization establishes its contents once. Undefined targets receive no
 * synthetic clear or seed. */
static Eu4Status prepare_target(const Eu4Target *target, size_t index,
                                Eu4GlResources *resources, char *reason,
                                size_t reason_size) {
    const GLenum color_internal = (GLenum)target->internal_format;
    Eu4GlTarget *entry = &resources->targets[index];
    GLuint *color = target->color_texture >= 0
                        ? &resources->textures[target->color_texture]
                        : &entry->owned_color;

    if (target->drawable) {
        if (target->initialization == EU4_ATTACHMENT_SEED) {
            return unsupported(reason, reason_size,
                               "drawable target cannot initialize from a seed image");
        }
        entry->framebuffer = 0;
        entry->default_drawable = true;
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
            return unsupported(reason, reason_size,
                               "the default drawable framebuffer is incomplete");
        }
        GLint actual = 0;
        glGetIntegerv(GL_SAMPLES, &actual);
        if ((target->samples == 1 && actual != 0 && actual != 1) ||
            (target->samples > 1 && actual != (GLint)target->samples)) {
            return unsupported(reason, reason_size,
                               "drawable sample count is %d, declared %u",
                               (int)actual, target->samples);
        }
        const struct { GLenum param; GLint declared; bool exact; } checks[] = {
            {GL_RED_BITS, (GLint)target->color_bits[0], true},
            {GL_GREEN_BITS, (GLint)target->color_bits[1], true},
            {GL_BLUE_BITS, (GLint)target->color_bits[2], true},
            {GL_ALPHA_BITS, (GLint)target->color_bits[3], true},
            {GL_DEPTH_BITS, (GLint)target->depth_bits, target->depth_bits > 0},
            {GL_STENCIL_BITS, (GLint)target->stencil_bits, target->stencil_bits > 0},
        };
        for (size_t i = 0; i < sizeof(checks) / sizeof(checks[0]); i++) {
            glGetIntegerv(checks[i].param, &actual);
            if (checks[i].exact && actual != checks[i].declared) {
                return unsupported(reason, reason_size,
                                   "drawable precision 0x%x is %d, declared %d",
                                   (unsigned)checks[i].param, (int)actual,
                                   (int)checks[i].declared);
            }
        }
    } else {
        glGenFramebuffers(1, &entry->framebuffer);
        glBindFramebuffer(GL_FRAMEBUFFER, entry->framebuffer);
        if (target->samples > 1) {
            allocate_renderbuffer(&entry->owned_color, target->samples,
                                  color_internal, target->width, target->height);
            entry->color_renderbuffer = true;
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                      GL_RENDERBUFFER, entry->owned_color);
        } else {
            GLenum upload_format = color_internal == GL_FORMAT_R32F ? GL_RED : GL_RGBA;
            GLenum upload_type = color_internal == GL_FORMAT_R32F ? GL_FLOAT : GL_UNSIGNED_BYTE;
            prepare_file_texture(color, (GLint)color_internal, (GLsizei)target->width,
                                 (GLsizei)target->height, upload_format, upload_type, false);
            glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                                   *color, 0);
            if (target->color_texture >= 0) {
                const Eu4Texture *storage = &resources->workload->textures[target->color_texture];
                glBindTexture(GL_TEXTURE_2D, *color);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, storage->base_level);
                glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, storage->max_level);
            }
        }
        if (target->depth_bits == 24 && target->stencil_bits == 8) {
            allocate_renderbuffer(&entry->depth, target->samples,
                                  GL_DEPTH24_STENCIL8, target->width, target->height);
            entry->stencil = entry->depth;
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                      GL_RENDERBUFFER, entry->depth);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                      GL_RENDERBUFFER, entry->stencil);
        } else {
            if (target->depth_bits > 0) {
                GLenum internal = GL_DEPTH_COMPONENT24;
                if (target->depth_bits == 32) internal = GL_DEPTH_COMPONENT32;
                else if (target->depth_bits == 16) internal = GL_DEPTH_COMPONENT16;
                allocate_renderbuffer(&entry->depth, target->samples, internal,
                                      target->width, target->height);
                glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                          GL_RENDERBUFFER, entry->depth);
            }
            if (target->stencil_bits > 0) {
                allocate_renderbuffer(&entry->stencil, target->samples,
                                      GL_STENCIL_INDEX8, target->width,
                                      target->height);
                glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                          GL_RENDERBUFFER, entry->stencil);
            }
        }
        if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
            return unsupported(reason, reason_size,
                               "the reconstructed framebuffer is incomplete");
        }
        /* The declared sample count and precision must match what was allocated. */
        GLint actual = 0;
        glGetIntegerv(GL_SAMPLES, &actual);
        if ((target->samples == 1 && actual != 0 && actual != 1) ||
            (target->samples > 1 && actual != (GLint)target->samples)) {
            return unsupported(reason, reason_size,
                               "target sample count is %d, declared %u",
                               (int)actual, target->samples);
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
                                   "target attachment precision 0x%x is %d, declared %d",
                                   (unsigned)precisions[i].parameter, (int)actual,
                                   (int)precisions[i].declared);
            }
        }

        if (target->samples > 1) {
            glGenFramebuffers(1, &entry->resolve_framebuffer);
            glBindFramebuffer(GL_FRAMEBUFFER, entry->resolve_framebuffer);
            allocate_renderbuffer(&entry->resolve_color, 1, color_internal,
                                  target->width, target->height);
            glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                      GL_RENDERBUFFER, entry->resolve_color);
            if (glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE) {
                return unsupported(reason, reason_size,
                                   "the multisample resolve framebuffer is incomplete");
            }
        }
    }

    glBindFramebuffer(GL_FRAMEBUFFER, entry->framebuffer);
    glDrawBuffer(target_buffer(entry));
    glReadBuffer(target_buffer(entry));
    if (target->initialization != EU4_ATTACHMENT_UNDEFINED) {
        /* Initialization is not a recorded clear: establish known contents
           independently of any inherited mask, scissor, logic or conversion
           state, then issue one combined clear for the attachments present. */
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_COLOR_LOGIC_OP);
        glDisable(GL_FRAMEBUFFER_SRGB);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glDepthMask(GL_TRUE);
        glStencilMask(0xFFFFFFFFu);
        GLbitfield mask = 0;
        if (target->initialization == EU4_ATTACHMENT_SEED) {
            glViewport(0, 0, (GLsizei)target->width, (GLsizei)target->height);
            glBindTexture(GL_TEXTURE_2D, *color);
            tight_unpack();
            glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, (GLsizei)target->width,
                            (GLsizei)target->height,
                            target->initial_layout == EU4_LAYOUT_BGRA8
                                ? GL_BGRA : GL_RGBA,
                            GL_UNSIGNED_BYTE, target->initial_color.data);
        } else {
            mask |= EU4_CLEAR_COLOR;
        }
        if (target->depth_bits > 0 && target->initial_depth_present) {
            mask |= EU4_CLEAR_DEPTH;
        }
        if (target->stencil_bits > 0 && target->initial_stencil_present) {
            mask |= EU4_CLEAR_STENCIL;
        }
        if (mask != 0) {
            const float clear_color[4] = {
                target->initial_color_clear[0], target->initial_color_clear[1],
                target->initial_color_clear[2], target->initial_color_clear[3]};
            submit_clear(mask, clear_color, (double)target->initial_depth,
                         target->initial_stencil);
        }
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "target preparation produced a GL error");
    }
    return EU4_OK;
}

static bool same_attrib_linkage(const Eu4Attribute *a, size_t a_count,
                                const Eu4Attribute *b, size_t b_count) {
    size_t named = 0;
    for (size_t i = 0; i < a_count; i++) named += a[i].name[0] != 0 ? 1u : 0u;
    size_t other = 0;
    for (size_t i = 0; i < b_count; i++) other += b[i].name[0] != 0 ? 1u : 0u;
    if (named != other) return false;
    for (size_t i = 0; i < a_count; i++) {
        if (a[i].name[0] == 0) continue;
        bool found = false;
        for (size_t j = 0; j < b_count; j++) {
            if (b[j].name[0] != 0 && b[j].location == a[i].location &&
                strcmp(a[i].name, b[j].name) == 0) {
                found = true;
            }
        }
        if (!found) return false;
    }
    return true;
}

/* Record the first admitted attribute interface for a program and require
 * every later draw sharing it to agree. Only the compact descriptors are kept,
 * never the caller's draw. */
static Eu4Status record_linkage(Eu4GlProgram *entry,
                                const Eu4DrawOperation *draw, char *reason,
                                size_t reason_size) {
    if (entry->linkage != NULL) {
        if (!same_attrib_linkage(entry->linkage, entry->linkage_count,
                                 draw->attributes, draw->attribute_count)) {
            return unsupported(reason, reason_size,
                               "draws sharing a program disagree on attribute linkage");
        }
        return EU4_OK;
    }
    size_t count = draw->attribute_count;
    Eu4Attribute *copy = (Eu4Attribute *)malloc(
        sizeof(Eu4Attribute) * (count == 0 ? 1 : count));
    if (copy == NULL) return fail(reason, reason_size, "out of memory");
    if (count > 0) memcpy(copy, draw->attributes, sizeof(Eu4Attribute) * count);
    entry->linkage = copy;
    entry->linkage_count = count;
    return EU4_OK;
}

/* Every draw independently supplies a value for each active input it names;
 * linkage compatibility alone does not establish a value source. */
static Eu4Status check_attribute_values(const Eu4DrawOperation *draw,
                                        size_t ordinal, char *reason,
                                        size_t reason_size) {
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        if (item->name[0] != 0 && !item->enabled && !item->constant) {
            return unsupported(reason, reason_size,
                               "operation %zu attribute %s is disabled without "
                               "a generic value", ordinal, item->name);
        }
    }
    return EU4_OK;
}

static Eu4Status prepare_program(const Eu4Workload *workload, uint32_t index,
                                 const Eu4DrawOperation *representative,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Program *definition = &workload->programs[(uint32_t)index];
    GLuint vertex = compile_shader(GL_VERTEX_SHADER, definition->vertex, reason,
                                   reason_size);
    if (vertex == 0) return EU4_EXECUTION_ERROR;
    GLuint fragment = compile_shader(GL_FRAGMENT_SHADER, definition->fragment,
                                     reason, reason_size);
    if (fragment == 0) {
        glDeleteShader(vertex);
        return EU4_EXECUTION_ERROR;
    }
    GLuint program = glCreateProgram();
    resources->programs[index].handle = program;
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    for (size_t i = 0; i < representative->attribute_count; i++) {
        const Eu4Attribute *item = &representative->attributes[i];
        if (item->name[0] == 0) continue;
        /* A captured generic value participates in linkage exactly like an
           array: the shader's active location must be the captured one. */
        glBindAttribLocation(program, item->location, item->name);
    }
    glLinkProgram(program);
    GLint linked = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!linked) {
        char log[4096] = {0};
        GLsizei used = 0;
        glGetProgramInfoLog(program, sizeof(log), &used, log);
        return fail(reason, reason_size, "program link failed: %.*s", (int)used, log);
    }
    GLint active = 0;
    glGetProgramiv(program, GL_ACTIVE_ATTRIBUTES, &active);
    for (GLint i = 0; i < active; i++) {
        char name[EU4_NAME_CAP] = {0};
        GLsizei length = 0;
        GLint size = 0;
        GLenum type = 0;
        glGetActiveAttrib(program, (GLuint)i, sizeof(name), &length, &size, &type,
                          name);
        if (size != 1 ||
            (type != GL_FLOAT && type != 0x8B50u && type != 0x8B51u &&
             type != 0x8B52u)) {
            return unsupported(reason, reason_size,
                               "active shader input %s uses an unsupported array "
                               "or composite type", name);
        }
        const Eu4Attribute *captured = NULL;
        for (size_t j = 0; j < representative->attribute_count; j++) {
            const Eu4Attribute *item = &representative->attributes[j];
            if (item->name[0] != 0 && strcmp(item->name, name) == 0) {
                captured = item;
                break;
            }
        }
        if (captured == NULL) {
            return unsupported(reason, reason_size,
                               "attribute %s is active but was not captured", name);
        }
        if (!captured->enabled && !captured->constant) {
            return unsupported(reason, reason_size,
                               "attribute %s is active but its captured array is "
                               "disabled without a generic value", name);
        }
        GLint linked_at = glGetAttribLocation(program, name);
        if (linked_at != (GLint)captured->location) {
            return fail(reason, reason_size,
                        "attribute %s linked at %d, captured at %u", name,
                        (int)linked_at, captured->location);
        }
    }
    return reflect_uniforms(program, &resources->programs[index].uniforms,
                            &resources->programs[index].uniform_count, reason,
                            reason_size);
}

static Eu4Status prepare(const Eu4Workload *workload, uint32_t index, GLuint borrowed,
                         Eu4GlResources **out, char *reason, size_t reason_size) {
    if (workload == NULL || out == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no workload was supplied");
    }
    *out = NULL;
    GLint max_attributes = 0;
    GLint max_texture_units = 0;
    GLint max_samples = 1;
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &max_attributes);
    glGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &max_texture_units);
    glGetIntegerv(GL_MAX_SAMPLES, &max_samples);
    if (max_samples < 1) max_samples = 1;
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    if (max_attributes <= 0 || max_texture_units <= 0 || extensions == NULL) {
        return unsupported(reason, reason_size,
                           "the native attribute, texture-unit or extension domain is unavailable");
    }
    bool anisotropy =
        strstr(extensions, "GL_EXT_texture_filter_anisotropic") != NULL;
    const Eu4GlCapabilities caps = {max_attributes, max_texture_units,
                                    max_samples, anisotropy};
    Eu4Status status = check_supported_workload(workload, &caps, reason,
                                                reason_size);
    if (status != EU4_OK) return status;
    Eu4GlResources *resources = calloc(1, sizeof(Eu4GlResources));
    if (resources == NULL) return fail(reason, reason_size, "out of memory");
    resources->workload = workload;
    resources->borrowed_buffer = index;
    resources->target_count = workload->target_count;
    resources->program_count = workload->program_count;
    resources->max_attributes = max_attributes;
    resources->anisotropy_supported = anisotropy;
    resources->caps = caps;
    resources->targets = calloc(resources->target_count, sizeof(Eu4GlTarget));
    resources->textures = calloc(workload->texture_count == 0 ? 1 :
                                 workload->texture_count, sizeof(GLuint));
    resources->programs =
        calloc(resources->program_count == 0 ? 1 : resources->program_count,
               sizeof(Eu4GlProgram));
    resources->attribute_enabled = calloc((size_t)max_attributes, sizeof(bool));
    resources->buffer_capacity = workload->buffer_count;
    resources->texture_capacity = workload->texture_count;
    resources->buffer_descriptors = calloc(
        resources->buffer_capacity == 0 ? 1 : resources->buffer_capacity,
        sizeof(Eu4Buffer));
    resources->buffer_alive = calloc(
        resources->buffer_capacity == 0 ? 1 : resources->buffer_capacity,
        sizeof(bool));
    resources->texture_descriptors = calloc(
        resources->texture_capacity == 0 ? 1 : resources->texture_capacity,
        sizeof(Eu4Texture));
    resources->texture_alive = calloc(
        resources->texture_capacity == 0 ? 1 : resources->texture_capacity,
        sizeof(bool));
    if (resources->targets == NULL || resources->textures == NULL ||
        resources->programs == NULL || resources->attribute_enabled == NULL ||
        resources->buffer_descriptors == NULL || resources->buffer_alive == NULL ||
        resources->texture_descriptors == NULL || resources->texture_alive == NULL) {
        gl_release(resources);
        return fail(reason, reason_size, "out of memory");
    }
    for (size_t i = 0; i < resources->buffer_capacity; i++) {
        resources->buffer_descriptors[i] = workload->buffers[i];
        resources->buffer_alive[i] = true;
    }
    for (size_t i = 0; i < resources->texture_capacity; i++) {
        resources->texture_descriptors[i] = workload->textures[i];
        resources->texture_alive[i] = true;
    }
    while (glGetError() != GL_NO_ERROR) {}
    status = prepare_buffers(resources, borrowed, reason, reason_size);
    for (size_t i = 0; status == EU4_OK && i < workload->texture_count; i++) {
        status = prepare_texture(&workload->textures[i], i, resources, reason,
                                 reason_size);
    }
    for (size_t i = 0; status == EU4_OK && i < resources->target_count; i++) {
        status = prepare_target(&workload->targets[(uint32_t)i], i,
                                resources, reason, reason_size);
    }
    /* One effective operation traversal: the first draw referencing a program
     * links and reflects it; later draws validate compatible linkage and their
     * applicable uniform interface. */
    size_t operations = workload->operation_count;
    for (size_t i = 0; status == EU4_OK && i < operations; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation->value.draw;
        if (draw->program >= resources->program_count) {
            status = unsupported(reason, reason_size,
                                 "a draw references a program outside the table");
            break;
        }
        Eu4GlProgram *entry = &resources->programs[draw->program];
        status = check_attribute_values(draw, i, reason, reason_size);
        if (status != EU4_OK) break;
        if (entry->handle == 0) {
            status = prepare_program(workload, draw->program, draw, resources,
                                     reason, reason_size);
            if (status == EU4_OK) {
                status = record_linkage(entry, draw, reason, reason_size);
            }
        } else {
            status = record_linkage(entry, draw, reason, reason_size);
        }
        if (status != EU4_OK) break;
        if (status == EU4_OK) {
            status = apply_uniform_interface(resources->workload,
                                             entry->uniforms, entry->uniform_count,
                                             draw, false, reason, reason_size);
        }
    }
    if (status != EU4_OK) {
        gl_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
}

Eu4Status gl_prepare(const Eu4Workload *workload, Eu4GlResources **out,
                     char *reason, size_t reason_size) {
    return prepare(workload, EU4_NO_BUFFER, 0, out, reason, reason_size);
}

Eu4Status gl_prepare_with_buffer(const Eu4Workload *workload, uint32_t index,
                                 uint32_t name, Eu4GlResources **out,
                                 char *reason, size_t reason_size) {
    if (out) *out = NULL;
    if (!workload || index >= workload->buffer_count || !glIsBuffer(name))
        return unsupported(reason, reason_size, "invalid borrowed buffer");
    GLint previous = 0, size = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous);
    glBindBuffer(GL_ARRAY_BUFFER, name);
    glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &size);
    glBindBuffer(GL_ARRAY_BUFFER, (GLuint)previous);
    if (size <= 0 || (size_t)size != workload->buffers[index].bytes.size)
        return unsupported(reason, reason_size, "borrowed buffer size differs");
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *op = &workload->operations[i];
        if ((op->kind == EU4_OP_BUFFER_UPDATE && op->value.buffer_update.buffer == index) ||
            (op->kind == EU4_OP_BUFFER_DESTROY && op->value.buffer_destroy.buffer == index) ||
            (op->kind == EU4_OP_BUFFER_RECREATE && op->value.buffer_recreate.buffer == index))
            return unsupported(reason, reason_size, "borrowed buffer is modified in the workload");
    }
    return prepare(workload, index, name, out, reason, reason_size);
}

/* The state a clear is affected by. Draws apply it first and then add the
 * draw-only groups, so the two never diverge. */
static void apply_clear_state(const Eu4State *state) {
    glColorMask(state->color_mask[0] ? GL_TRUE : GL_FALSE,
                state->color_mask[1] ? GL_TRUE : GL_FALSE,
                state->color_mask[2] ? GL_TRUE : GL_FALSE,
                state->color_mask[3] ? GL_TRUE : GL_FALSE);
    glDepthMask(state->depth_write ? GL_TRUE : GL_FALSE);
    glStencilMask((GLuint)state->stencil_write_mask);
    if (state->scissor) {
        glEnable(GL_SCISSOR_TEST);
        glScissor(state->scissor_box[0], state->scissor_box[1], state->scissor_box[2],
                  state->scissor_box[3]);
    } else {
        glDisable(GL_SCISSOR_TEST);
    }
    if (state->dither) glEnable(GL_DITHER); else glDisable(GL_DITHER);
    if (state->framebuffer_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
    else glDisable(GL_FRAMEBUFFER_SRGB);
}

static void apply_state(const Eu4State *state) {
    apply_clear_state(state);
    glLineWidth(1.0f);
    glDisable(GL_LINE_SMOOTH);
    glDisable(GL_LINE_STIPPLE);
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
    if (state->depth_test) glEnable(GL_DEPTH_TEST); else glDisable(GL_DEPTH_TEST);
    glDepthFunc((GLenum)state->depth_func);
    glDepthRange(state->depth_range[0], state->depth_range[1]);
    if (state->stencil_test) glEnable(GL_STENCIL_TEST); else glDisable(GL_STENCIL_TEST);
    glStencilFunc((GLenum)state->stencil_func, state->stencil_ref,
                  (GLuint)state->stencil_value_mask);
    glStencilOp((GLenum)state->stencil_fail, (GLenum)state->stencil_zfail,
                (GLenum)state->stencil_zpass);
    if (state->cull) {
        glEnable(GL_CULL_FACE);
        glCullFace((GLenum)state->cull_mode);
        glFrontFace((GLenum)state->front_face);
    } else {
        glDisable(GL_CULL_FACE);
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
    glViewport(state->viewport[0], state->viewport[1], state->viewport[2],
               state->viewport[3]);
    if (state->multisample) glEnable(GL_MULTISAMPLE); else glDisable(GL_MULTISAMPLE);
    if (state->logic_op) {
        glEnable(GL_COLOR_LOGIC_OP);
        glLogicOp((GLenum)state->logic_mode);
    } else {
        glDisable(GL_COLOR_LOGIC_OP);
    }
}

/* The complete applicable sampler state, including the disabled values a
 * preceding draw may have changed. */
static void apply_sampler_state(Eu4GlResources *resources, GLenum target,
                                GLuint texture, const Eu4SamplerState *sampler) {
    glBindTexture(target, texture);
    glTexParameteri(target, GL_TEXTURE_MIN_FILTER, (GLint)sampler->min_filter);
    glTexParameteri(target, GL_TEXTURE_MAG_FILTER, (GLint)sampler->mag_filter);
    glTexParameteri(target, GL_TEXTURE_WRAP_S, (GLint)sampler->wrap_s);
    glTexParameteri(target, GL_TEXTURE_WRAP_T, (GLint)sampler->wrap_t);
    glTexParameteri(target, GL_TEXTURE_WRAP_R, (GLint)sampler->wrap_r);
    glTexParameterf(target, GL_TEXTURE_MIN_LOD, sampler->min_lod);
    glTexParameterf(target, GL_TEXTURE_MAX_LOD, sampler->max_lod);
    glTexParameterf(target, GL_TEXTURE_LOD_BIAS, sampler->lod_bias);
    glTexParameteri(target, GL_TEXTURE_COMPARE_MODE,
                    (GLint)sampler->compare_mode);
    glTexParameteri(target, GL_TEXTURE_COMPARE_FUNC,
                    (GLint)sampler->compare_func);
    if (resources->anisotropy_supported) {
        glTexParameterf(target, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                        sampler->anisotropy > 1.0f ? sampler->anisotropy : 1.0f);
    }
}

/* The native target a reflected sampler type consumes. The binding and the
 * resource must agree; a stale binding of the other target is not accepted. */
static GLenum sampler_target(GLenum type) {
    switch (type) {
        case GL_SAMPLER_2D: return GL_TEXTURE_2D;
        case GL_SAMPLER_CUBE: return GL_TEXTURE_CUBE_MAP;
        default: return 0;
    }
}

static bool sampler_uniform_type(GLenum type) {
    return sampler_target(type) != 0;
}

/* Exact native identifier, or the complete-array alias of a reflected array. */
static bool native_uniform_matches(const Eu4GlUniform *entry, const char *supplied) {
    return eu4_uniform_name_matches(supplied, entry->name, entry->array);
}

/* The represented scalar/vector shape of a native uniform type. */
static bool uniform_shape(GLenum type, uint32_t *rows) {
    switch (type) {
        case GL_FLOAT: *rows = 1; return true;
        case GL_FLOAT_VEC2: *rows = 2; return true;
        case GL_FLOAT_VEC3: *rows = 3; return true;
        case GL_FLOAT_VEC4: *rows = 4; return true;
        default: return false;
    }
}

/* One traversal validates and, at execution, submits the complete linked
 * interface. Supplied cardinality must equal the reflected cardinality and each
 * reflected entry must match exactly one binding with the same width and
 * extent, so no second unexpected-name traversal is required. */
static Eu4Status apply_uniform_interface(const Eu4Workload *workload,
                                         const Eu4GlUniform *active, size_t count,
                                         const Eu4DrawOperation *draw, bool bind,
                                         char *reason, size_t reason_size) {
    if (draw->uniform_count + draw->sampler_count != count) {
        return unsupported(reason, reason_size,
                           "the draw does not supply the complete active uniform set");
    }
    for (size_t i = 0; i < count; i++) {
        const Eu4GlUniform *entry = &active[i];
        size_t supplied = 0;
        for (size_t j = 0; j < draw->uniform_count; j++) {
            const Eu4Uniform *uniform = &draw->uniforms[j];
            if (!native_uniform_matches(entry, uniform->name)) continue;
            uint32_t rows = 0;
            if (++supplied > 1 || sampler_uniform_type(entry->type) ||
                !uniform_shape(entry->type, &rows) ||
                uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1 ||
                uniform->rows != rows ||
                (entry->array
                     ? uniform->elements < (uint32_t)entry->elements
                     : uniform->elements != (uint32_t)entry->elements)) {
                return unsupported(reason, reason_size,
                                   "uniform %s disagrees with the linked interface",
                                   uniform->name);
            }
            if (bind) {
                const GLfloat *values = (const GLfloat *)uniform->data.data;
                GLsizei elements = (GLsizei)entry->elements;
                switch (uniform->rows) {
                    case 1: glUniform1fv(entry->location, elements, values); break;
                    case 2: glUniform2fv(entry->location, elements, values); break;
                    case 3: glUniform3fv(entry->location, elements, values); break;
                    default: glUniform4fv(entry->location, elements, values); break;
                }
            }
        }
        for (size_t j = 0; j < draw->sampler_count; j++) {
            const Eu4SamplerBinding *sampler = &draw->samplers[j];
            if (!native_uniform_matches(entry, sampler->name)) continue;
            if (++supplied > 1 || !sampler_uniform_type(entry->type)) {
                return unsupported(reason, reason_size,
                                   "sampler %s disagrees with the linked interface",
                                   sampler->name);
            }
            const Eu4TextureBinding *texture_binding = NULL;
            for (size_t k = 0; k < draw->texture_binding_count; k++) {
                if (draw->texture_bindings[k].unit != sampler->unit) continue;
                if (texture_binding != NULL) {
                    return unsupported(reason, reason_size,
                                       "sampler %s has duplicate texture units",
                                       sampler->name);
                }
                texture_binding = &draw->texture_bindings[k];
            }
            if (texture_binding == NULL ||
                texture_binding->texture_index >= workload->texture_count) {
                return unsupported(reason, reason_size,
                                   "sampler %s has no bound texture resource",
                                   sampler->name);
            }
            if (workload->textures[texture_binding->texture_index].target !=
                sampler_target(entry->type)) {
                return unsupported(reason, reason_size,
                                   "sampler %s requires native target 0x%x but "
                                   "the bound texture has target 0x%x",
                                   sampler->name,
                                   (unsigned)sampler_target(entry->type),
                                   (unsigned)workload->textures[
                                       texture_binding->texture_index].target);
            }
            if (bind) glUniform1i(entry->location, (GLint)sampler->unit);
        }
        if (supplied != 1) {
            return unsupported(reason, reason_size,
                               "active uniform %s is %s by this draw", entry->name,
                               supplied == 0 ? "not supplied" : "supplied more than once");
        }
    }
    return EU4_OK;
}

static Eu4Status reflect_uniforms(GLuint program, Eu4GlUniform **out,
                                  size_t *out_count, char *reason,
                                  size_t reason_size) {
    GLint active = 0;
    glGetProgramiv(program, GL_ACTIVE_UNIFORMS, &active);
    if (active == 0) return EU4_OK;
    GLint maximum = 0;
    glGetProgramiv(program, GL_ACTIVE_UNIFORM_MAX_LENGTH, &maximum);
    if (maximum < 1 || maximum > EU4_NAME_CAP) {
        return unsupported(reason, reason_size,
                           "the native uniform name domain is unavailable");
    }
    Eu4GlUniform *table = (Eu4GlUniform *)calloc((size_t)active,
                                                 sizeof(Eu4GlUniform));
    if (table == NULL) return fail(reason, reason_size, "out of memory");
    for (GLint i = 0; i < active; i++) {
        char name[EU4_NAME_CAP] = {0};
        GLsizei length = 0;
        GLint size = 0;
        GLenum type = 0;
        glGetActiveUniform(program, (GLuint)i, sizeof(name), &length, &size, &type,
                           name);
        if (size < 1 || length < 1) {
            free(table);
            return unsupported(reason, reason_size,
                               "a native uniform has no representable extent");
        }
        uint32_t rows = 0;
        if (!sampler_uniform_type(type) && !uniform_shape(type, &rows)) {
            free(table);
            return unsupported(reason, reason_size,
                               "native uniform %s type 0x%x is not reconstructed",
                               name, (unsigned)type);
        }
        if (sampler_uniform_type(type) && size != 1) {
            free(table);
            return unsupported(reason, reason_size,
                               "sampler array %s is not reconstructed", name);
        }
        GLint location = glGetUniformLocation(program, name);
        if (location < 0) {
            free(table);
            return fail(reason, reason_size,
                        "native uniform %s has no location", name);
        }
        table[i].array = length > 3 && strcmp(name + length - 3, "[0]") == 0;
        if (!eu4_canonical_uniform_name(name, table[i].name)) {
            free(table);
            return unsupported(reason, reason_size,
                               "native uniform name %s is not representable", name);
        }
        table[i].location = location;
        table[i].type = type;
        table[i].elements = size;
    }
    *out = table;
    *out_count = (size_t)active;
    return EU4_OK;
}

static void bind_attributes(Eu4GlResources *resources, const Eu4DrawOperation *draw) {
    /* Reset every array this backend enabled: a captured draw binds exactly its
       own enabled arrays, and inherited enable state is not captured. */
    for (GLint i = 0; i < resources->max_attributes; i++) {
        if (!resources->attribute_enabled[i]) continue;
        glDisableVertexAttribArray((GLuint)i);
        resources->attribute_enabled[i] = false;
    }
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *item = &draw->attributes[i];
        GLuint index = (GLuint)item->location;
        if (item->enabled == false) {
            if (item->constant) {
                glVertexAttrib4f(index, item->constant_value[0],
                                 item->constant_value[1],
                                 item->constant_value[2],
                                 item->constant_value[3]);
            }
            continue;
        }
        glBindBuffer(GL_ARRAY_BUFFER, resources->buffers[item->buffer_index]);
        glEnableVertexAttribArray(index);
        resources->attribute_enabled[index] = true;
        glVertexAttribPointer(index, (GLint)item->components, (GLenum)item->gl_type,
                              (GLboolean)(item->normalized ? GL_TRUE : GL_FALSE),
                              item->stride, (const void *)(intptr_t)item->offset);
    }
}

static Eu4Status bind_draw(Eu4GlResources *resources,
                           const Eu4DrawOperation *draw, char *reason,
                           size_t reason_size) {
    const Eu4GlTarget *target_entry = &resources->targets[draw->target];
    glBindFramebuffer(GL_FRAMEBUFFER, target_entry->framebuffer);
    glDrawBuffer(target_buffer(target_entry));
    glReadBuffer(target_buffer(target_entry));
    apply_state(&draw->state);
    GLuint program = resources->programs[draw->program].handle;
    glUseProgram(program);
    Eu4Status status = apply_uniform_interface(
        resources->workload,
        resources->programs[draw->program].uniforms,
        resources->programs[draw->program].uniform_count, draw, true, reason,
        reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &draw->texture_bindings[i];
        const Eu4Texture *texture =
            &resources->texture_descriptors[binding->texture_index];
        glActiveTexture(GL_TEXTURE0 + binding->unit);
        apply_sampler_state(resources, texture->target,
                            resources->textures[binding->texture_index],
                            &binding->sampler);
    }
    bind_attributes(resources, draw);
    glBindBuffer(GL_ELEMENT_ARRAY_BUFFER,
                 draw->draw.indexed ? resources->buffers[draw->draw.index_buffer]
                                    : 0);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "state restoration produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status submit_draw(const Eu4Draw *draw, char *reason, size_t reason_size) {
    if (!draw->indexed) {
        glDrawArrays((GLenum)draw->mode, draw->first, (GLsizei)draw->count);
    } else if (draw->base_vertex != 0) {
        glDrawElementsBaseVertex((GLenum)draw->mode, (GLsizei)draw->count,
                                 (GLenum)draw->index_type,
                                 (const void *)(uintptr_t)draw->index_offset,
                                 (GLint)draw->base_vertex);
    } else {
        glDrawElements((GLenum)draw->mode, (GLsizei)draw->count,
                       (GLenum)draw->index_type,
                       (const void *)(uintptr_t)draw->index_offset);
    }
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        return fail(reason, reason_size, "the draw produced GL error 0x%x", error);
    }
    return EU4_OK;
}

static void submit_clear(GLbitfield mask, const float color[4], double depth,
                         int32_t stencil) {
    if (mask & EU4_CLEAR_COLOR) {
        glClearColor(color[0], color[1], color[2], color[3]);
    }
    if (mask & EU4_CLEAR_DEPTH) glClearDepth(depth);
    if (mask & EU4_CLEAR_STENCIL) glClearStencil((GLint)stencil);
    glClear(mask);
}

static Eu4Status execute_operation(Eu4GlResources *resources,
                                   const Eu4Operation *operation, char *reason,
                                   size_t reason_size) {
    if (operation->kind == EU4_OP_DRAW) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        Eu4Status status = bind_draw(resources, draw, reason, reason_size);
        if (status != EU4_OK) return status;
        return submit_draw(&draw->draw, reason, reason_size);
    }
    if (operation->kind == EU4_OP_CLEAR) {
        const Eu4Clear *clear = &operation->value.clear;
        const Eu4GlTarget *clear_entry = &resources->targets[clear->target];
        glBindFramebuffer(GL_FRAMEBUFFER, clear_entry->framebuffer);
        glDrawBuffer(target_buffer(clear_entry));
        glReadBuffer(target_buffer(clear_entry));
        apply_clear_state(&clear->state);
        if (glGetError() != GL_NO_ERROR) {
            return fail(reason, reason_size,
                        "clear state restoration produced a GL error");
        }
        submit_clear((GLbitfield)clear->mask, clear->color, clear->depth,
                     clear->stencil);
        if (glGetError() != GL_NO_ERROR) {
            return fail(reason, reason_size, "the clear produced a GL error");
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_UPDATE) {
        const Eu4BufferUpdate *update = &operation->value.buffer_update;
        glBindBuffer(GL_ARRAY_BUFFER, resources->buffers[update->buffer]);
        glBufferSubData(GL_ARRAY_BUFFER, (GLintptr)update->offset,
                        (GLsizeiptr)update->data.size, update->data.data);
        if (glGetError() != GL_NO_ERROR) {
            return fail(reason, reason_size, "the buffer update produced a GL error");
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_UPDATE) {
        const Eu4TextureUpdate *update = &operation->value.texture_update;
        const Eu4Texture *texture = &resources->texture_descriptors[update->texture];
        GLuint handle = resources->textures[update->texture];
        if (handle == 0) {
            return fail(reason, reason_size,
                        "a texture update references a target-created texture");
        }
        const Eu4TextureLevel *level = NULL;
        for (size_t j = 0; j < texture->level_count; j++) {
            if (texture->levels[j].level == update->level) {
                level = &texture->levels[j];
                break;
            }
        }
        if (level == NULL) {
            return fail(reason, reason_size,
                        "a texture update names a level the texture does not declare");
        }
        GLenum format = GL_RGBA;
        GLenum type = GL_UNSIGNED_BYTE;
        if (level->layout == EU4_LAYOUT_BGRA8) {
            format = GL_BGRA;
        } else if (level->layout == EU4_LAYOUT_RGBA16F) {
            type = GL_HALF_FLOAT;
        } else if (level->layout == EU4_LAYOUT_L8) {
            format = GL_LUMINANCE;
        }
        glBindTexture(GL_TEXTURE_2D, handle);
        tight_unpack();
        glTexSubImage2D(GL_TEXTURE_2D, (GLint)update->level, 0, 0,
                        (GLsizei)level->width, (GLsizei)level->height, format,
                        type, update->data.data);
        if (glGetError() != GL_NO_ERROR) {
            return fail(reason, reason_size,
                        "the texture update produced a GL error");
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_DESTROY) {
        const Eu4BufferDestroy *destroy = &operation->value.buffer_destroy;
        if (destroy->buffer >= resources->workload->buffer_count) {
            return fail(reason, reason_size, "a destroy names a missing buffer");
        }
        if (resources->buffers[destroy->buffer] != 0) {
            glDeleteBuffers(1, &resources->buffers[destroy->buffer]);
            resources->buffers[destroy->buffer] = 0;
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_RECREATE) {
        const Eu4BufferRecreate *recreate = &operation->value.buffer_recreate;
        if (recreate->buffer >= resources->workload->buffer_count) {
            return fail(reason, reason_size, "a recreate names a missing buffer");
        }
        GLuint name = 0;
        Eu4Status allocated = allocate_buffer(&name, recreate->data, reason,
                                              reason_size);
        if (allocated != EU4_OK) return allocated;
        resources->buffers[recreate->buffer] = name;
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
        const Eu4TextureDestroy *destroy = &operation->value.texture_destroy;
        if (destroy->texture >= resources->workload->texture_count) {
            return fail(reason, reason_size, "a destroy names a missing texture");
        }
        if (resources->textures[destroy->texture] != 0) {
            glDeleteTextures(1, &resources->textures[destroy->texture]);
            resources->textures[destroy->texture] = 0;
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_TEXTURE_RECREATE) {
        const Eu4TextureRecreate *recreate = &operation->value.texture_recreate;
        if (recreate->texture >= resources->workload->texture_count) {
            return fail(reason, reason_size, "a recreate names a missing texture");
        }
        const Eu4Texture *texture = &resources->texture_descriptors[recreate->texture];
        if (texture_storage_only(texture)) {
            return fail(reason, reason_size,
                        "a target-backed texture cannot be recreated");
        }
        if (texture->level_count != 1) {
            return fail(reason, reason_size,
                        "a texture recreate requires single-level storage");
        }
        Eu4Texture local = *texture;
        Eu4TextureLevel level = local.levels[0];
        level.data = recreate->data;
        local.levels = &level;
        if (resources->textures[recreate->texture] != 0) {
            glDeleteTextures(1, &resources->textures[recreate->texture]);
            resources->textures[recreate->texture] = 0;
        }
        return prepare_texture(&local, recreate->texture, resources, reason,
                               reason_size);
    }
    if (operation->kind == EU4_OP_FRAME) return EU4_OK;
    if (operation->kind == EU4_OP_TRANSFER) {
        const Eu4Transfer *transfer = &operation->value.transfer;
        const Eu4Target *src_def = &resources->workload->targets[transfer->source_target];
        const Eu4GlTarget *src_gl = &resources->targets[transfer->source_target];
        if (!transfer->dst_is_texture) {
            const Eu4GlTarget *dst_gl = &resources->targets[transfer->destination_target];
            if (transfer->scissor) {
                glEnable(GL_SCISSOR_TEST);
                glScissor(transfer->scissor_box[0], transfer->scissor_box[1],
                          transfer->scissor_box[2], transfer->scissor_box[3]);
            } else {
                glDisable(GL_SCISSOR_TEST);
            }
            if (transfer->framebuffer_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
            else glDisable(GL_FRAMEBUFFER_SRGB);
            glBindFramebuffer(GL_READ_FRAMEBUFFER, src_gl->framebuffer);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, dst_gl->framebuffer);
            glReadBuffer(target_buffer(src_gl));
            glDrawBuffer(target_buffer(dst_gl));
            glBlitFramebuffer(
                transfer->src_rect[0], transfer->src_rect[1],
                transfer->src_rect[2], transfer->src_rect[3],
                transfer->dst_rect[0], transfer->dst_rect[1],
                transfer->dst_rect[2], transfer->dst_rect[3],
                (GLbitfield)transfer->mask, (GLenum)transfer->filter);
            glBindFramebuffer(GL_FRAMEBUFFER, 0);
            GLenum error = glGetError();
            if (error != GL_NO_ERROR) {
                return fail(reason, reason_size,
                            "framebuffer blit transfer produced GL error 0x%x", error);
            }
            return EU4_OK;
        }
        GLuint dst_tex = resources->textures[transfer->destination_texture];
        if (dst_tex == 0) {
            return fail(reason, reason_size,
                        "texture transfer references an unprepared texture");
        }
        const GLint sx = transfer->src_rect[0];
        const GLint sy = transfer->src_rect[1];
        const GLsizei width = (GLsizei)(transfer->src_rect[2] - sx);
        const GLsizei height = (GLsizei)(transfer->src_rect[3] - sy);
        const GLint dx = transfer->dst_rect[0];
        const GLint dy = transfer->dst_rect[1];
        GLuint read_fbo = src_gl->framebuffer;
        GLenum read_buf = target_buffer(src_gl);
        if (src_def->samples > 1 && !src_gl->default_drawable) {
            glDisable(GL_SCISSOR_TEST);
            glDisable(GL_FRAMEBUFFER_SRGB);
            glBindFramebuffer(GL_READ_FRAMEBUFFER, src_gl->framebuffer);
            glBindFramebuffer(GL_DRAW_FRAMEBUFFER, src_gl->resolve_framebuffer);
            glReadBuffer(GL_COLOR_ATTACHMENT0);
            glDrawBuffer(GL_COLOR_ATTACHMENT0);
            glBlitFramebuffer(sx, sy, sx + width, sy + height,
                              sx, sy, sx + width, sy + height,
                              GL_COLOR_BUFFER_BIT, GL_NEAREST);
            read_fbo = src_gl->resolve_framebuffer;
            read_buf = GL_COLOR_ATTACHMENT0;
        }
        glBindFramebuffer(GL_READ_FRAMEBUFFER, read_fbo);
        glReadBuffer(read_buf);
        glBindTexture(GL_TEXTURE_2D, dst_tex);
        glCopyTexSubImage2D(GL_TEXTURE_2D, (GLint)transfer->destination_level,
                            dx, dy, sx, sy, width, height);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        GLenum error = glGetError();
        if (error != GL_NO_ERROR) {
            return fail(reason, reason_size,
                        "texture copy transfer produced GL error 0x%x", error);
        }
        return EU4_OK;
    }
    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                      "operation kind is not executable");
}

static bool grow_buffer_tables(Eu4GlResources *resources, size_t next) {
    GLuint *buffers = (GLuint *)realloc(resources->buffers,
                                        (next + 1) * sizeof(GLuint));
    Eu4Buffer *descriptors = (Eu4Buffer *)realloc(
        resources->buffer_descriptors, (next + 1) * sizeof(Eu4Buffer));
    Eu4Liveness *alive = (Eu4Liveness *)realloc(resources->buffer_alive,
                                  (next + 1) * sizeof(bool));
    if (buffers == NULL || descriptors == NULL || alive == NULL) {
        if (buffers != NULL) resources->buffers = buffers;
        if (descriptors != NULL) resources->buffer_descriptors = descriptors;
        if (alive != NULL) resources->buffer_alive = alive;
        return false;
    }
    resources->buffers = buffers;
    resources->buffer_descriptors = descriptors;
    resources->buffer_alive = alive;
    return true;
}

static bool grow_texture_tables(Eu4GlResources *resources, size_t next) {
    GLuint *textures = (GLuint *)realloc(resources->textures,
                                         (next + 1) * sizeof(GLuint));
    Eu4Texture *descriptors = (Eu4Texture *)realloc(
        resources->texture_descriptors, (next + 1) * sizeof(Eu4Texture));
    Eu4Liveness *alive = (Eu4Liveness *)realloc(resources->texture_alive,
                                  (next + 1) * sizeof(bool));
    if (textures == NULL || descriptors == NULL || alive == NULL) {
        if (textures != NULL) resources->textures = textures;
        if (descriptors != NULL) resources->texture_descriptors = descriptors;
        if (alive != NULL) resources->texture_alive = alive;
        return false;
    }
    resources->textures = textures;
    resources->texture_descriptors = descriptors;
    resources->texture_alive = alive;
    return true;
}

Eu4Status gl_incremental_create_buffer(Eu4GlResources *resources, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *index,
                                       char *reason, size_t reason_size) {
    if (resources == NULL || index == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no incremental context or index was supplied");
    }
    if (!resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the context was prepared for ordered execution");
    }
    if (payload.size != 0 && payload.data == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the buffer payload is malformed");
    }
    if (resources->buffer_capacity >= UINT32_MAX) {
        return unsupported(reason, reason_size, "the buffer table is full");
    }
    const size_t next = resources->buffer_capacity;
    if (!grow_buffer_tables(resources, next)) {
        return fail(reason, reason_size, "out of memory");
    }
    uint8_t *effective = NULL;
    if (index_buffer && payload.size > 0) {
        effective = (uint8_t *)malloc(payload.size);
        if (effective == NULL) return fail(reason, reason_size, "out of memory");
        memcpy(effective, payload.data, payload.size);
    }
    Eu4Status created = allocate_buffer(&resources->buffers[next], payload,
                                        reason, reason_size);
    if (created != EU4_OK) {
        free(effective);
        return created;
    }
    resources->buffer_descriptors[next].bytes.data = effective;
    resources->buffer_descriptors[next].bytes.size = payload.size;
    resources->buffer_alive[next] = true;
    resources->buffer_capacity = next + 1;
    *index = (uint32_t)next;
    return EU4_OK;
}

Eu4Status gl_incremental_create_texture(Eu4GlResources *resources,
                                         const Eu4Texture *texture,
                                         uint32_t *index, char *reason,
                                         size_t reason_size) {
    if (resources == NULL || texture == NULL || index == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no incremental context, texture or index was supplied");
    }
    if (!resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the context was prepared for ordered execution");
    }
    Eu4Status admitted = eu4_workload_admit_texture(texture, reason, reason_size);
    if (admitted != EU4_OK) return admitted;
    if (resources->texture_capacity >= UINT32_MAX) {
        return unsupported(reason, reason_size, "the texture table is full");
    }
    const size_t next = resources->texture_capacity;
    Eu4Texture copy = *texture;
    copy.levels = (Eu4TextureLevel *)malloc(texture->level_count *
                                            sizeof(Eu4TextureLevel));
    if (copy.levels == NULL) return fail(reason, reason_size, "out of memory");
    memcpy((void *)copy.levels, texture->levels,
           texture->level_count * sizeof(Eu4TextureLevel));
    if (!grow_texture_tables(resources, next)) {
        free((void *)copy.levels);
        return fail(reason, reason_size, "out of memory");
    }
    Eu4Status status = prepare_texture(&copy, next, resources, reason,
                                       reason_size);
    if (status != EU4_OK) {
        if (resources->textures[next] != 0) {
            glDeleteTextures(1, &resources->textures[next]);
            resources->textures[next] = 0;
        }
        free((void *)copy.levels);
        return status;
    }
    /* The native texture owns its contents; only the level extents are needed
       for later admission. */
    for (size_t level = 0; level < copy.level_count; level++) {
        ((Eu4TextureLevel *)&copy.levels[level])->data.data = NULL;
    }
    resources->texture_descriptors[next] = copy;
    resources->texture_alive[next] = true;
    resources->texture_capacity = next + 1;
    *index = (uint32_t)next;
    return EU4_OK;
}

Eu4Status gl_incremental_execute(Eu4GlResources *resources,
                                 const Eu4Operation *operation, char *reason,
                                 size_t reason_size) {
    if (resources == NULL || operation == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no incremental context or operation was supplied");
    }
    if (!resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the context was prepared for ordered execution");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; no later operation is admitted");
    }
    Eu4Workload synthetic = *resources->workload;
    synthetic.buffers = resources->buffer_descriptors;
    synthetic.buffer_count = resources->buffer_capacity;
    synthetic.textures = resources->texture_descriptors;
    synthetic.texture_count = resources->texture_capacity;
    Eu4Status status = EU4_OK;
    Eu4AdmissionState state = {
        resources->buffer_descriptors,
        resources->buffer_alive,
        resources->texture_descriptors,
        resources->texture_alive,
        resources->buffer_capacity,
        resources->texture_capacity,
        false, false, NULL, NULL};
    status = eu4_workload_admit_operation(&synthetic, &state, operation, 0,
                                          NULL, 0, reason, reason_size);
    if (status != EU4_OK) return status;
    status = check_operation(&synthetic, &resources->caps, operation, 0, reason,
                             reason_size);
    if (status != EU4_OK) return status;
    if (operation->kind == EU4_OP_CLEAR) {
        return unsupported(reason, reason_size,
                           "incremental clears are not supported");
    }
    if (operation->kind == EU4_OP_DRAW) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        Eu4GlProgram *entry = &resources->programs[draw->program];
        status = check_attribute_values(draw, 0, reason, reason_size);
        if (status != EU4_OK) return status;
        if (entry->handle == 0) {
            status = prepare_program(resources->workload, draw->program, draw,
                                     resources, reason, reason_size);
            if (status != EU4_OK) {
                /* A partially prepared native program must never be reused by
                   a later operation: native preparation failure is terminal. */
                resources->execution_failed = true;
                return status;
            }
        }
        status = record_linkage(entry, draw, reason, reason_size);
        if (status != EU4_OK) return status;
        status = apply_uniform_interface(&synthetic, entry->uniforms,
                                         entry->uniform_count, draw, false,
                                         reason, reason_size);
        if (status != EU4_OK) return status;
    }
    char detail[512] = {0};
    const Eu4Workload *saved = resources->workload;
    resources->workload = &synthetic;
    status = execute_operation(resources, operation, detail, sizeof(detail));
    resources->workload = saved;
    if (status == EU4_OK && operation->kind == EU4_OP_BUFFER_UPDATE) {
        const Eu4BufferUpdate *update = &operation->value.buffer_update;
        if (resources->buffer_descriptors[update->buffer].bytes.data != NULL) {
            memcpy((uint8_t *)resources->buffer_descriptors[update->buffer]
                       .bytes.data + update->offset,
                   update->data.data, update->data.size);
        }
    }
    if (status != EU4_OK) {
        resources->execution_failed = true;
        return set_reason(reason, reason_size, status,
                          "incremental operation: %s", detail);
    }
    if (operation->kind == EU4_OP_BUFFER_DESTROY) {
        uint32_t buffer = operation->value.buffer_destroy.buffer;
        resources->buffer_alive[buffer] = false;
        free((void *)resources->buffer_descriptors[buffer].bytes.data);
        resources->buffer_descriptors[buffer].bytes.data = NULL;
    } else if (operation->kind == EU4_OP_TEXTURE_DESTROY) {
        resources->texture_alive[operation->value.texture_destroy.texture] = false;
    }
    return EU4_OK;
}

Eu4Status gl_prepare_incremental(const Eu4Workload *workload,
                                 Eu4GlResources **out, char *reason,
                                 size_t reason_size) {
    if (out != NULL) *out = NULL;
    Eu4Status status = eu4_workload_admit_seed(workload, reason, reason_size);
    if (status == EU4_OK && workload->target_count == 0) {
        return fail(reason, reason_size, "OpenGL incremental execution needs a seeded target");
    }
    if (status == EU4_OK) {
        status = gl_prepare(workload, out, reason, reason_size);
    }
    if (status == EU4_OK) (*out)->incremental = true;
    return status;
}

Eu4Status gl_execute_operation(Eu4GlResources *resources, size_t index,
                               char *reason, size_t reason_size) {
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared resources were supplied");
    }
    if (resources->incremental) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "an incremental execution cannot use the ordered entry");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; no later operation is admitted");
    }
    if (index >= resources->workload->operation_count ||
        index != resources->next_operation) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu is not the next admissible operation", index);
    }
    const Eu4Operation *operation = &resources->workload->operations[index];
    char detail[512] = {0};
    Eu4Status status = execute_operation(resources, operation, detail,
                                         sizeof(detail));
    if (status != EU4_OK) {
        resources->execution_failed = true;
        return set_reason(reason, reason_size, status, "operation %zu: %s", index,
                          detail);
    }
    resources->next_operation++;
    return EU4_OK;
}

Eu4Status gl_bind(Eu4GlResources *resources, char *reason, size_t reason_size) {
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared workload was supplied");
    }
    if (resources->incremental || resources->workload->operation_count == 0 ||
        resources->workload->operations == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "the legacy single-draw binding requires an ordered "
                          "workload with operations");
    }
    const Eu4Operation *operation = &resources->workload->operations[0];
    if (operation->kind != EU4_OP_DRAW) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "gl_bind requires the first operation to be a draw");
    }
    return bind_draw(resources, &operation->value.draw, reason, reason_size);
}

Eu4Status gl_read_target(Eu4GlResources *resources, uint32_t target,
                         uint8_t *pixels, char *reason, size_t reason_size) {
    if (resources == NULL || pixels == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT, "no readback target");
    }
    if (target >= resources->target_count) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "target %u is not prepared", target);
    }
    const Eu4Target *definition = &resources->workload->targets[target];
    const Eu4GlTarget *entry = &resources->targets[target];
    GLenum readback;
    if (definition->samples > 1 && !entry->default_drawable) {
        GLint prev_read = 0, prev_draw = 0;
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &prev_read);
        glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &prev_draw);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_FRAMEBUFFER_SRGB);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, entry->framebuffer);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, entry->resolve_framebuffer);
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        glDrawBuffer(GL_COLOR_ATTACHMENT0);
        glBlitFramebuffer(0, 0, (GLint)definition->width, (GLint)definition->height,
                          0, 0, (GLint)definition->width, (GLint)definition->height,
                          GL_COLOR_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, entry->resolve_framebuffer);
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        readback = read_bound_color((GLsizei)definition->width, (GLsizei)definition->height, pixels);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)prev_read);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)prev_draw);
    } else {
        glBindFramebuffer(GL_FRAMEBUFFER, entry->framebuffer);
        glReadBuffer(target_buffer(entry));
        readback = read_bound_color((GLsizei)definition->width, (GLsizei)definition->height, pixels);
    }
    if (readback != GL_NO_ERROR) {
        return fail(reason, reason_size, "colour readback produced a GL error");
    }
    return EU4_OK;
}

Eu4Status gl_read_texture(Eu4GlResources *resources, uint32_t index, int32_t level,
                         uint8_t *pixels, char *reason, size_t reason_size) {
    if (index >= resources->texture_capacity || !resources->texture_alive[index] ||
        !resources->textures[index])
        return unsupported(reason, reason_size, "the texture level is not available");
    GLint previous;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous);
    glBindTexture(GL_TEXTURE_2D, resources->textures[index]);
    GLenum readback = read_bound_texture(GL_TEXTURE_2D, level, pixels);
    glBindTexture(GL_TEXTURE_2D, (GLuint)previous);
    return readback == GL_NO_ERROR ? EU4_OK : fail(reason, reason_size, "texture readback failed");
}

void gl_release(Eu4GlResources *resources) {
    if (resources == NULL) return;
    const Eu4Workload *workload = resources->workload;
    if (resources->programs != NULL) {
        for (size_t i = 0; i < resources->program_count; i++) {
            if (resources->programs[i].handle != 0) {
                glDeleteProgram(resources->programs[i].handle);
                free(resources->programs[i].linkage);
            }
            free(resources->programs[i].uniforms);
        }
        free(resources->programs);
    }
    if (resources->textures != NULL) {
        for (size_t i = 0; i < resources->texture_capacity; i++) {
            if (resources->textures[i] != 0) glDeleteTextures(1, &resources->textures[i]);
        }
        free(resources->textures);
    }
    if (resources->buffers != NULL) {
        for (size_t i = 0; i < resources->buffer_capacity; i++) {
            if (resources->buffers[i] != 0 && i != resources->borrowed_buffer)
                glDeleteBuffers(1, &resources->buffers[i]);
        }
        free(resources->buffers);
    }
    if (resources->texture_descriptors != NULL) {
        for (size_t i = workload->texture_count; i < resources->texture_capacity; i++) {
            free((void *)resources->texture_descriptors[i].levels);
        }
        free(resources->texture_descriptors);
    }
    if (resources->buffer_descriptors != NULL) {
        for (size_t i = workload->buffer_count; i < resources->buffer_capacity;
             i++) {
            free((void *)resources->buffer_descriptors[i].bytes.data);
        }
        free(resources->buffer_descriptors);
    }
    free(resources->buffer_alive);
    free(resources->texture_alive);
    if (resources->targets != NULL) {
        for (size_t i = 0; i < resources->target_count; i++) {
            if (resources->targets[i].resolve_color != 0) {
                glDeleteRenderbuffers(1, &resources->targets[i].resolve_color);
            }
            if (resources->targets[i].resolve_framebuffer != 0) {
                glDeleteFramebuffers(1, &resources->targets[i].resolve_framebuffer);
            }
            if (resources->targets[i].stencil != 0 &&
                resources->targets[i].stencil != resources->targets[i].depth) {
                glDeleteRenderbuffers(1, &resources->targets[i].stencil);
            }
            if (resources->targets[i].depth != 0) {
                glDeleteRenderbuffers(1, &resources->targets[i].depth);
            }
            if (resources->targets[i].owned_color != 0) {
                if (resources->targets[i].color_renderbuffer) {
                    glDeleteRenderbuffers(1, &resources->targets[i].owned_color);
                } else {
                    glDeleteTextures(1, &resources->targets[i].owned_color);
                }
            }
            if (resources->targets[i].framebuffer != 0) {
                glDeleteFramebuffers(1, &resources->targets[i].framebuffer);
            }
        }
        free(resources->targets);
    }
    free(resources->attribute_enabled);
    free(resources);
}

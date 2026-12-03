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

#ifndef GL_FRAMEBUFFER_SRGB
#define GL_FRAMEBUFFER_SRGB 0x8DB9
#endif
#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
#endif
#ifndef GL_DEPTH_COMPONENT32
#define GL_DEPTH_COMPONENT32 0x81A7
#endif
#ifndef GL_HALF_FLOAT
#define GL_HALF_FLOAT 0x140B
#endif
#ifndef GL_TEXTURE_COMPARE_MODE
#define GL_TEXTURE_COMPARE_MODE 0x884C
#define GL_TEXTURE_COMPARE_FUNC 0x884D
#endif

#define GL_FORMAT_RGBA8 0x8058u
#define GL_FORMAT_SRGB8_ALPHA8 0x8C43u
#define GL_FORMAT_RGBA16F 0x881Au
#define GL_FORMAT_BC3 0x83F3u

/* One reflected native uniform of a linked program. */
typedef struct {
    char name[EU4_NAME_CAP];   /* native name; arrays end in "[0]" */
    GLint location;
    GLenum type;
    GLint elements;
} Eu4GlUniform;

/* One framebuffer configuration and the storage it owns. A canonical texture
 * resource owns target-backed colour storage, so owned_color stays zero then. */
typedef struct {
    GLuint framebuffer;
    GLuint owned_color;
    GLuint depth;
    GLuint stencil;
} Eu4GlTarget;

struct Eu4GlResources {
    const Eu4Workload *workload; /* prepared resources belong to this workload */
    size_t target_count;
    size_t program_count;
    Eu4GlTarget *targets;
    GLuint *textures;            /* one GL texture per canonical texture resource */
    GLuint *buffers;             /* one GL buffer per workload buffer resource */
    GLuint *programs;            /* one linked program per used program entry */
    Eu4GlUniform **program_uniforms;
    size_t *program_uniform_counts;
    size_t next_operation;       /* the only operation admissible next */
    bool execution_failed;       /* a failed operation prevents any successor */
    bool *attribute_enabled;     /* native vertex-array enable state we own */
    GLint max_attributes;
    bool anisotropy_supported;
};

static Eu4Status reflect_uniforms(GLuint program, Eu4GlUniform **out,
                                  size_t *out_count, char *reason,
                                  size_t reason_size);
static Eu4Status apply_uniform_interface(const Eu4GlUniform *active, size_t count,
                                         const Eu4DrawOperation *draw, bool bind,
                                         char *reason, size_t reason_size);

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

/* Ordered workloads carry their tables; the single-draw form is the
 * one-operation special case of the same execution model. */
static size_t operation_count(const Eu4Workload *workload) {
    return workload->operations != NULL ? workload->operation_count : 1;
}

static Eu4Operation operation_view(const Eu4Workload *workload, size_t index,
                                   Eu4Operation *scratch) {
    if (workload->operations != NULL) return workload->operations[index];
    scratch->kind = EU4_OP_DRAW;
    scratch->value.draw = eu4_workload_single_draw_view(workload);
    return *scratch;
}

static const Eu4Program *program_at(const Eu4Workload *workload, uint32_t index) {
    if (workload->operations != NULL) return &workload->programs[index];
    return &workload->program;
}

static bool same_sampler_state(const Eu4SamplerState *a, const Eu4SamplerState *b) {
    return a->min_filter == b->min_filter && a->mag_filter == b->mag_filter &&
           a->wrap_s == b->wrap_s && a->wrap_t == b->wrap_t &&
           a->wrap_r == b->wrap_r && a->min_lod == b->min_lod &&
           a->max_lod == b->max_lod && a->lod_bias == b->lod_bias &&
           a->compare_mode == b->compare_mode &&
           a->compare_func == b->compare_func && a->anisotropy == b->anisotropy &&
           a->gl_sampler_captured == b->gl_sampler_captured;
}

static bool mipmapped_filter(uint32_t filter) {
    return filter >= 0x2700u && filter <= 0x2703u;
}

static bool sampler_supported(uint32_t compare_mode) {
    return compare_mode == 0 || compare_mode == GL_COMPARE_R_TO_TEXTURE;
}

/* A target-backed texture declares level 0 through its target. */
static bool texture_storage_only(const Eu4Texture *texture) {
    return texture->level_count == 0;
}

static Eu4Status check_target(const Eu4Target *target, size_t index, char *reason,
                              size_t reason_size) {
    if (target->samples != 1) {
        return unsupported(reason, reason_size,
                           "target %zu is not a single-sample target", index);
    }
    if (target->internal_format != GL_FORMAT_RGBA8 &&
        target->internal_format != GL_FORMAT_SRGB8_ALPHA8) {
        return unsupported(reason, reason_size,
                           "target %zu internal format 0x%x is not reconstructed",
                           index, target->internal_format);
    }
    if (target->initial_origin != EU4_ORIGIN_LOWER_LEFT) {
        return unsupported(reason, reason_size,
                           "target %zu uploads a non-lower-left seed image", index);
    }
    /* Only completely seeded or completely cleared targets are admitted. A
       partially written attachment is not treated as initialized. */
    if (target->initialization == EU4_ATTACHMENT_EXISTING) {
        return unsupported(reason, reason_size,
                           "target %zu is an existing attachment, which is not "
                           "reconstructed; seed or clear it explicitly", index);
    }
    return EU4_OK;
}

static Eu4Status check_texture(const Eu4Texture *texture, size_t index,
                               char *reason, size_t reason_size) {
    if (texture->target != GL_TEXTURE_2D) {
        return unsupported(reason, reason_size,
                           "texture %zu target 0x%x is not reconstructed", index,
                           texture->target);
    }
    if (texture->base_level < 0 || texture->max_level < texture->base_level) {
        return unsupported(reason, reason_size,
                           "texture %zu has an invalid mip level range", index);
    }
    for (size_t i = 0; i < texture->level_count; i++) {
        const Eu4TextureLevel *level = &texture->levels[i];
        switch (level->internal_format) {
            case GL_FORMAT_RGBA8:
            case GL_FORMAT_SRGB8_ALPHA8:
                if (level->compressed ||
                    (level->layout != EU4_LAYOUT_RGBA8 &&
                     level->layout != EU4_LAYOUT_BGRA8)) {
                    return unsupported(reason, reason_size,
                                       "texture %zu level %u layout is not reconstructed",
                                       index, level->level);
                }
                break;
            case GL_FORMAT_RGBA16F:
                if (level->compressed || level->layout != EU4_LAYOUT_RGBA16F) {
                    return unsupported(reason, reason_size,
                                       "texture %zu level %u layout is not reconstructed",
                                       index, level->level);
                }
                break;
            case GL_FORMAT_BC3:
                if (!level->compressed ||
                    (level->layout != EU4_LAYOUT_RGBA8 &&
                     level->layout != EU4_LAYOUT_BGRA8)) {
                    return unsupported(reason, reason_size,
                                       "texture %zu level %u layout is not reconstructed",
                                       index, level->level);
                }
                break;
            default:
                return unsupported(reason, reason_size,
                                   "texture %zu level %u format 0x%x is not reconstructed",
                                   index, level->level, level->internal_format);
        }
    }
    return EU4_OK;
}

static const Eu4TextureLevel *declared_level(const Eu4Texture *texture,
                                             int32_t level) {
    for (size_t i = 0; i < texture->level_count; i++) {
        if (texture->levels[i].level == (uint32_t)level) return &texture->levels[i];
    }
    return NULL;
}

static bool mipmapped_filter(uint32_t filter);

/* The captured base/max range and effective filter decide the required chain.
 * Target-backed storage is level zero only. */
static Eu4Status check_mip_chain(const Eu4Texture *texture, size_t index,
                                 const Eu4SamplerState *sampler, char *reason,
                                 size_t reason_size) {
    int32_t base = texture->base_level;
    bool storage = texture_storage_only(texture);
    if (storage) {
        if (base != 0 || texture->max_level != 0) {
            return unsupported(reason, reason_size,
                               "texture %zu target storage requires levels 0..0", index);
        }
        if (mipmapped_filter(sampler->min_filter)) {
            return unsupported(reason, reason_size,
                               "texture %zu target storage has no mip chain", index);
        }
        return EU4_OK;
    }
    const Eu4TextureLevel *base_level = declared_level(texture, base);
    if (base_level == NULL) {
        return unsupported(reason, reason_size,
                           "texture %zu has no declared base level", index);
    }
    uint32_t format = base_level->internal_format;
    bool mipmapped = mipmapped_filter(sampler->min_filter);
    uint32_t maximum = base_level->width > base_level->height
                           ? base_level->width
                           : base_level->height;
    int32_t deepest = 0;
    while ((maximum >> (deepest + 1)) != 0) deepest++;
    int32_t required = 0;
    if (mipmapped) {
        int32_t available = texture->max_level - base;
        required = deepest < available ? deepest : available;
    }
    for (int32_t offset = 0; offset <= required; offset++) {
        int32_t level = base + offset;
        const Eu4TextureLevel *declared = declared_level(texture, level);
        if (declared == NULL) {
            return unsupported(reason, reason_size,
                               "texture %zu is missing required mip level %d", index,
                               (int)level);
        }
        if (declared->internal_format != format) {
            return unsupported(reason, reason_size,
                               "texture %zu mip level %d disagrees on its format",
                               index, (int)level);
        }
        uint32_t width = base_level->width >> offset;
        uint32_t height = base_level->height >> offset;
        if (width == 0) width = 1;
        if (height == 0) height = 1;
        if (declared->width != width || declared->height != height) {
            return unsupported(reason, reason_size,
                               "texture %zu mip level %d disagrees with its extent",
                               index, (int)level);
        }
    }
    return EU4_OK;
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
    if (geometry->indexed && geometry->base_vertex != 0) {
        return unsupported(reason, reason_size,
                           "operation %zu uses a nonzero base vertex that the "
                           "trusted observer does not establish", ordinal);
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
    const Eu4Program *program = program_at(workload, draw->program);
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
        if (!sampler_supported(binding->sampler.compare_mode)) {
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
                                 const Eu4Operation *operation, size_t ordinal,
                                 char *reason, size_t reason_size) {
    if (operation->kind == EU4_OP_DRAW) {
        const Eu4DrawOperation *draw = &operation->value.draw;
        if (workload->operations != NULL &&
            (draw->target >= workload->target_count ||
             draw->program >= workload->program_count)) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu references a missing resource",
                              ordinal);
        }
        return check_draw_operation(workload, draw, ordinal, reason, reason_size);
    }
    if (operation->kind == EU4_OP_CLEAR) {
        const Eu4Clear *clear = &operation->value.clear;
        if (clear->target >= workload->target_count) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu clears a missing target", ordinal);
        }
        if (clear->state.gl_captured == false) {
            return unsupported(reason, reason_size,
                               "operation %zu clear does not carry the captured GL "
                               "render state", ordinal);
        }
        return EU4_OK;
    }
    if (operation->kind == EU4_OP_BUFFER_UPDATE) {
        if (operation->value.buffer_update.buffer >= workload->buffer_count) {
            return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                              "operation %zu updates a missing buffer", ordinal);
        }
        return EU4_OK;
    }
    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                      "operation %zu has an unknown kind", ordinal);
}

/* Backend admission: the valid operations this OpenGL implementation can
 * execute faithfully, checked before any workload GPU object is allocated. */
static Eu4Status check_supported_workload(const Eu4Workload *workload, char *reason,
                                          size_t reason_size) {
    GLint max_attributes = 0;
    GLint max_texture_units = 0;
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &max_attributes);
    glGetIntegerv(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS, &max_texture_units);
    if (max_attributes <= 0 || max_texture_units <= 0) {
        return unsupported(reason, reason_size,
                           "the native attribute or texture-unit domain is unavailable");
    }
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    if (extensions == NULL) {
        return unsupported(reason, reason_size, "the native extension list is unavailable");
    }
    bool anisotropy = strstr(extensions, "GL_EXT_texture_filter_anisotropic") != NULL;
    if (workload->operations != NULL) {
        for (size_t i = 0; i < workload->target_count; i++) {
            Eu4Status status = check_target(&workload->targets[i], i, reason,
                                            reason_size);
            if (status != EU4_OK) return status;
        }
    } else {
        Eu4Status status = check_target(&workload->target, 0, reason, reason_size);
        if (status != EU4_OK) return status;
    }
    for (size_t i = 0; i < workload->texture_count; i++) {
        Eu4Status status = check_texture(&workload->textures[i], i, reason,
                                         reason_size);
        if (status != EU4_OK) return status;
    }
    for (size_t i = 0; i < workload->buffer_count; i++) {
        if (workload->buffers[i].bytes.size > (size_t)PTRDIFF_MAX) {
            return unsupported(reason, reason_size,
                               "buffer %zu exceeds the native signed size domain", i);
        }
    }
    for (size_t i = 0; i < operation_count(workload); i++) {
        Eu4Operation scratch;
        const Eu4Operation operation = operation_view(workload, i, &scratch);
        Eu4Status status = check_operation(workload, &operation, i, reason,
                                           reason_size);
        if (status != EU4_OK) return status;
        if (operation.kind != EU4_OP_DRAW) continue;
        const Eu4DrawOperation *draw = &operation.value.draw;
        for (size_t j = 0; j < draw->attribute_count; j++) {
            if (draw->attributes[j].location >= (uint32_t)max_attributes) {
                return unsupported(reason, reason_size,
                                   "operation %zu attribute location %u exceeds the "
                                   "native domain", i, draw->attributes[j].location);
            }
        }
        for (size_t j = 0; j < draw->texture_binding_count; j++) {
            if (!anisotropy &&
                draw->texture_bindings[j].sampler.anisotropy > 1.0f) {
                return unsupported(reason, reason_size,
                                   "operation %zu requests anisotropic filtering "
                                   "that is not available", i);
            }
            if (draw->texture_bindings[j].unit >= (uint32_t)max_texture_units) {
                return unsupported(reason, reason_size,
                                   "operation %zu texture unit %u exceeds the native "
                                   "domain", i, draw->texture_bindings[j].unit);
            }
            const Eu4Texture *texture =
                &workload->textures[draw->texture_bindings[j].texture_index];
            if (texture_storage_only(texture)) {
                bool storage = false;
                for (size_t k = 0; k < workload->target_count; k++) {
                    if (workload->targets[k].color_texture ==
                        (int32_t)draw->texture_bindings[j].texture_index) {
                        storage = true;
                    }
                }
                if (!storage) {
                    return unsupported(reason, reason_size,
                                       "operation %zu samples texture storage with no "
                                       "declared or target-owned contents", i);
                }
            }
        }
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

static void tight_pack(void) {
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glPixelStorei(GL_PACK_ALIGNMENT, 1);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_PACK_SKIP_ROWS, 0);
    glPixelStorei(GL_PACK_SWAP_BYTES, GL_FALSE);
}

/* Upload one declared level into the currently bound texture. */
static Eu4Status upload_level(const Eu4TextureLevel *level, bool allocate,
                              char *reason, size_t reason_size) {
    tight_unpack();
    if (level->compressed) {
        size_t blocks = ((size_t)level->height + 3u) / 4u;
        size_t size = (size_t)level->row_stride * blocks;
        glCompressedTexImage2D(GL_TEXTURE_2D, (GLint)level->level,
                               (GLint)level->internal_format,
                               (GLsizei)level->width, (GLsizei)level->height, 0,
                               (GLsizei)size, level->data.data);
    } else {
        GLenum format = GL_RGBA;
        GLenum type = GL_UNSIGNED_BYTE;
        if (level->layout == EU4_LAYOUT_BGRA8) {
            format = GL_BGRA;
        } else if (level->layout == EU4_LAYOUT_RGBA16F) {
            type = GL_HALF_FLOAT;
        }
        if (allocate) {
            glTexImage2D(GL_TEXTURE_2D, (GLint)level->level,
                         (GLint)level->internal_format, (GLsizei)level->width,
                         (GLsizei)level->height, 0, format, type, level->data.data);
        } else {
            glTexSubImage2D(GL_TEXTURE_2D, (GLint)level->level, 0, 0,
                            (GLsizei)level->width, (GLsizei)level->height, format,
                            type, level->data.data);
        }
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size,
                    "texture level %u upload produced a GL error", level->level);
    }
    return EU4_OK;
}

static Eu4Status prepare_texture(const Eu4Texture *texture, size_t index,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    if (texture_storage_only(texture)) return EU4_OK; /* created by its target */
    GLuint *handle = &resources->textures[index];
    glGenTextures(1, handle);
    glBindTexture(GL_TEXTURE_2D, *handle);
    for (size_t i = 0; i < texture->level_count; i++) {
        Eu4Status status = upload_level(&texture->levels[i], true, reason,
                                        reason_size);
        if (status != EU4_OK) return status;
    }
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, texture->base_level);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, texture->max_level);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "texture preparation produced a GL error");
    }
    return EU4_OK;
}

static Eu4Status prepare_buffers(Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Workload *workload = resources->workload;
    if (workload->buffer_count > 0) {
        resources->buffers = calloc(workload->buffer_count, sizeof(GLuint));
        if (resources->buffers == NULL) {
            return fail(reason, reason_size, "out of memory");
        }
    }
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

/* Allocation and initialization are distinct: allocation establishes storage,
 * initialization establishes its contents once. */
static Eu4Status prepare_target(const Eu4Target *target, size_t index,
                                Eu4GlResources *resources, char *reason,
                                size_t reason_size) {
    GLenum color_internal = (GLenum)target->internal_format;
    Eu4GlTarget *entry = &resources->targets[index];
    GLuint *color = target->color_texture >= 0
                        ? &resources->textures[target->color_texture]
                        : &entry->owned_color;
    prepare_file_texture(color, (GLint)color_internal, (GLsizei)target->width,
                         (GLsizei)target->height, GL_RGBA, GL_UNSIGNED_BYTE, false);

    glGenFramebuffers(1, &entry->framebuffer);
    glBindFramebuffer(GL_FRAMEBUFFER, entry->framebuffer);
    glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D,
                           *color, 0);
    if (target->depth_bits > 0) {
        GLenum internal = GL_DEPTH_COMPONENT24;
        if (target->depth_bits == 32) internal = GL_DEPTH_COMPONENT32;
        else if (target->depth_bits == 16) internal = GL_DEPTH_COMPONENT16;
        prepare_file_texture(&entry->depth, (GLint)internal,
                             (GLsizei)target->width, (GLsizei)target->height,
                             GL_DEPTH_COMPONENT, GL_FLOAT, true);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D,
                               entry->depth, 0);
    }
    if (target->color_texture >= 0) {
        const Eu4Texture *storage = &resources->workload->textures[target->color_texture];
        glBindTexture(GL_TEXTURE_2D, *color);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, storage->base_level);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, storage->max_level);
    }
    if (target->stencil_bits > 0) {
        glGenRenderbuffers(1, &entry->stencil);
        glBindRenderbuffer(GL_RENDERBUFFER, entry->stencil);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_STENCIL_INDEX8,
                              (GLsizei)target->width, (GLsizei)target->height);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                  GL_RENDERBUFFER, entry->stencil);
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

    glBindFramebuffer(GL_FRAMEBUFFER, entry->framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    if (target->initialization == EU4_ATTACHMENT_SEED) {
        glViewport(0, 0, (GLsizei)target->width, (GLsizei)target->height);
        glBindTexture(GL_TEXTURE_2D, *color);
        tight_unpack();
        glTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, (GLsizei)target->width,
                        (GLsizei)target->height,
                        target->initial_layout == EU4_LAYOUT_BGRA8 ? GL_BGRA
                                                                   : GL_RGBA,
                        GL_UNSIGNED_BYTE, target->initial_color.data);
    } else if (target->initialization == EU4_ATTACHMENT_CLEAR) {
        /* Initialization is not a recorded clear: establish known contents
           independently of any inherited write mask or scissor state. */
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_COLOR_LOGIC_OP);
        glDisable(GL_FRAMEBUFFER_SRGB);
        glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
        glDepthMask(GL_TRUE);
        glStencilMask(0xFFFFFFFFu);
        glClearColor(target->initial_color_clear[0], target->initial_color_clear[1],
                     target->initial_color_clear[2], target->initial_color_clear[3]);
        glClearDepth(target->initial_depth_present ? (GLdouble)target->initial_depth
                                                   : 1.0);
        glClearStencil(target->initial_stencil_present ? target->initial_stencil : 0);
        glClear(GL_COLOR_BUFFER_BIT);
    }
    if (target->initialization != EU4_ATTACHMENT_EXISTING) {
        if (target->depth_bits > 0) {
            glClearDepth((GLdouble)target->initial_depth);
            glClear(GL_DEPTH_BUFFER_BIT);
        }
        if (target->stencil_bits > 0) {
            glClearStencil((GLint)target->initial_stencil);
            glClear(GL_STENCIL_BUFFER_BIT);
        }
    }
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "target preparation produced a GL error");
    }
    return EU4_OK;
}

static bool same_enabled_attributes(const Eu4Attribute *a, size_t a_count,
                                    const Eu4Attribute *b, size_t b_count) {
    size_t enabled = 0;
    for (size_t i = 0; i < a_count; i++) enabled += a[i].enabled ? 1u : 0u;
    size_t other = 0;
    for (size_t i = 0; i < b_count; i++) other += b[i].enabled ? 1u : 0u;
    if (enabled != other) return false;
    for (size_t i = 0; i < a_count; i++) {
        if (!a[i].enabled) continue;
        bool found = false;
        for (size_t j = 0; j < b_count; j++) {
            if (b[j].enabled && b[j].location == a[i].location &&
                strcmp(a[i].name, b[j].name) == 0) {
                found = true;
            }
        }
        if (!found) return false;
    }
    return true;
}

static Eu4Status prepare_program(const Eu4Workload *workload, uint32_t index,
                                 const Eu4DrawOperation *representative,
                                 Eu4GlResources *resources, char *reason,
                                 size_t reason_size) {
    const Eu4Program *definition = program_at(workload, index);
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
    resources->programs[index] = program;
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    for (size_t i = 0; i < representative->attribute_count; i++) {
        const Eu4Attribute *item = &representative->attributes[i];
        if (item->enabled == false) continue;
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
            if (item->enabled && strcmp(item->name, name) == 0) {
                captured = item;
                break;
            }
        }
        if (captured == NULL) {
            return unsupported(reason, reason_size,
                               "attribute %s is active but was not captured", name);
        }
        GLint linked_at = glGetAttribLocation(program, name);
        if (linked_at != (GLint)captured->location) {
            return fail(reason, reason_size,
                        "attribute %s linked at %d, captured at %u", name,
                        (int)linked_at, captured->location);
        }
    }
    return reflect_uniforms(program, &resources->program_uniforms[index],
                            &resources->program_uniform_counts[index], reason,
                            reason_size);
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
    resources->target_count = workload->operations != NULL ? workload->target_count : 1;
    resources->program_count = workload->operations != NULL ? workload->program_count : 1;
    GLint max_attributes = 0;
    glGetIntegerv(GL_MAX_VERTEX_ATTRIBS, &max_attributes);
    resources->max_attributes = max_attributes;
    resources->anisotropy_supported =
        strstr((const char *)glGetString(GL_EXTENSIONS),
               "GL_EXT_texture_filter_anisotropic") != NULL;
    resources->targets = calloc(resources->target_count, sizeof(Eu4GlTarget));
    resources->textures = calloc(workload->texture_count == 0 ? 1 :
                                 workload->texture_count, sizeof(GLuint));
    resources->programs = calloc(resources->program_count, sizeof(GLuint));
    resources->program_uniforms =
        calloc(resources->program_count, sizeof(Eu4GlUniform *));
    resources->program_uniform_counts =
        calloc(resources->program_count, sizeof(size_t));
    resources->attribute_enabled = calloc((size_t)max_attributes, sizeof(bool));
    if (resources->targets == NULL || resources->textures == NULL ||
        resources->programs == NULL || resources->program_uniforms == NULL ||
        resources->program_uniform_counts == NULL ||
        resources->attribute_enabled == NULL) {
        gl_release(resources);
        return fail(reason, reason_size, "out of memory");
    }
    while (glGetError() != GL_NO_ERROR) {}
    status = prepare_buffers(resources, reason, reason_size);
    for (size_t i = 0; status == EU4_OK && i < workload->texture_count; i++) {
        status = prepare_texture(&workload->textures[i], i, resources, reason,
                                 reason_size);
    }
    for (size_t i = 0; status == EU4_OK && i < resources->target_count; i++) {
        const Eu4Target *target = workload->operations != NULL
                                      ? &workload->targets[i]
                                      : &workload->target;
        status = prepare_target(target, i, resources, reason, reason_size);
    }
    /* A program is linked once from its captured linkage; every draw that
     * references it must agree with that linkage. */
    if (status == EU4_OK && workload->operations == NULL) {
        Eu4DrawOperation representative = eu4_workload_single_draw_view(workload);
        status = prepare_program(workload, 0, &representative, resources, reason,
                                 reason_size);
        if (status == EU4_OK) {
            status = apply_uniform_interface(resources->program_uniforms[0],
                                             resources->program_uniform_counts[0],
                                             &representative, false, reason,
                                             reason_size);
        }
    } else if (status == EU4_OK) {
        for (size_t i = 0; status == EU4_OK && i < resources->program_count; i++) {
            const Eu4DrawOperation *representative = NULL;
            for (size_t j = 0; j < operation_count(workload); j++) {
                const Eu4Operation *operation = &workload->operations[j];
                if (operation->kind != EU4_OP_DRAW ||
                    operation->value.draw.program != i) {
                    continue;
                }
                if (representative == NULL) {
                    representative = &operation->value.draw;
                } else if (!same_enabled_attributes(
                               representative->attributes,
                               representative->attribute_count,
                               operation->value.draw.attributes,
                               operation->value.draw.attribute_count)) {
                    status = unsupported(reason, reason_size,
                                         "draws sharing program %zu disagree on "
                                         "attribute linkage", i);
                }
            }
            if (status != EU4_OK || representative == NULL) continue;
            status = prepare_program(workload, (uint32_t)i, representative,
                                     resources, reason, reason_size);
            for (size_t j = 0; status == EU4_OK && j < workload->operation_count;
                 j++) {
                const Eu4Operation *operation = &workload->operations[j];
                if (operation->kind == EU4_OP_DRAW &&
                    operation->value.draw.program == i) {
                    status = apply_uniform_interface(
                        resources->program_uniforms[i],
                        resources->program_uniform_counts[i],
                        &operation->value.draw, false, reason, reason_size);
                }
            }
        }
    }
    if (status != EU4_OK) {
        gl_release(resources);
        return status;
    }
    *out = resources;
    return EU4_OK;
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
}

static void apply_state(const Eu4State *state) {
    apply_clear_state(state);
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
static void apply_sampler_state(Eu4GlResources *resources, GLuint texture,
                                const Eu4SamplerState *sampler) {
    glBindTexture(GL_TEXTURE_2D, texture);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, (GLint)sampler->min_filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, (GLint)sampler->mag_filter);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, (GLint)sampler->wrap_s);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, (GLint)sampler->wrap_t);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_R, (GLint)sampler->wrap_r);
    glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MIN_LOD, sampler->min_lod);
    glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_LOD, sampler->max_lod);
    glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_LOD_BIAS, sampler->lod_bias);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_MODE,
                    (GLint)sampler->compare_mode);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_COMPARE_FUNC,
                    (GLint)sampler->compare_func);
    if (resources->anisotropy_supported) {
        glTexParameterf(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                        sampler->anisotropy > 1.0f ? sampler->anisotropy : 1.0f);
    }
}

static bool sampler_uniform_type(GLenum type) {
    return type == GL_SAMPLER_2D;
}

/* Index name of a captured or native array binding. */
static bool uniform_index(const char *name, char base[EU4_NAME_CAP],
                          uint32_t *index) {
    const char *bracket = strchr(name, '[');
    size_t length = bracket != NULL ? (size_t)(bracket - name) : strlen(name);
    if (length == 0 || length >= EU4_NAME_CAP) return false;
    if (bracket != NULL) {
        unsigned value = 0;
        char tail = 0;
        if (sscanf(bracket, "[%u]%c", &value, &tail) != 1) return false;
        *index = value;
    } else {
        *index = 0;
    }
    memcpy(base, name, length);
    base[length] = 0;
    return true;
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
 * interface. Exactly one supplied binding per active entry; matching float
 * width, array extent and kind; no missing, duplicated or ambiguous names. */
static Eu4Status apply_uniform_interface(const Eu4GlUniform *active, size_t count,
                                         const Eu4DrawOperation *draw, bool bind,
                                         char *reason, size_t reason_size) {
    char base[EU4_NAME_CAP], supplied_base[EU4_NAME_CAP], active_base[EU4_NAME_CAP];
    uint32_t index = 0, supplied_index = 0, active_index = 0;
    for (size_t i = 0; i < count; i++) {
        const Eu4GlUniform *entry = &active[i];
        if (!uniform_index(entry->name, base, &index)) {
            return unsupported(reason, reason_size,
                               "native uniform name %s is not representable",
                               entry->name);
        }
        size_t supplied = 0;
        for (size_t j = 0; j < draw->uniform_count; j++) {
            const Eu4Uniform *uniform = &draw->uniforms[j];
            if (!uniform_index(uniform->name, supplied_base, &supplied_index) ||
                strcmp(supplied_base, base) != 0) {
                continue;
            }
            uint32_t rows = 0;
            if (++supplied > 1 || sampler_uniform_type(entry->type) ||
                !uniform_shape(entry->type, &rows) ||
                uniform->scalar != EU4_UNIFORM_FLOAT || uniform->columns != 1 ||
                uniform->rows != rows ||
                uniform->elements != (uint32_t)entry->elements) {
                return unsupported(reason, reason_size,
                                   "uniform %s disagrees with the linked interface",
                                   uniform->name);
            }
            if (bind) {
                const GLfloat *values = (const GLfloat *)uniform->data.data;
                GLsizei elements = (GLsizei)uniform->elements;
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
            if (!uniform_index(sampler->name, supplied_base, &supplied_index) ||
                strcmp(supplied_base, base) != 0) {
                continue;
            }
            if (++supplied > 1 || !sampler_uniform_type(entry->type)) {
                return unsupported(reason, reason_size,
                                   "sampler %s disagrees with the linked interface",
                                   sampler->name);
            }
            if (bind) glUniform1i(entry->location, (GLint)sampler->unit);
        }
        if (supplied != 1) {
            return unsupported(reason, reason_size,
                               "active uniform %s is %s by this draw", base,
                               supplied == 0 ? "not supplied" : "supplied more than once");
        }
    }
    for (size_t i = 0; i < draw->uniform_count + draw->sampler_count; i++) {
        bool uniform = i < draw->uniform_count;
        const char *name = uniform ? draw->uniforms[i].name
                                   : draw->samplers[i - draw->uniform_count].name;
        if (!uniform_index(name, base, &index)) {
            return unsupported(reason, reason_size,
                               "uniform name %s is not representable", name);
        }
        bool known = false;
        for (size_t j = 0; j < count; j++) {
            if (uniform_index(active[j].name, active_base, &active_index) &&
                strcmp(active_base, base) == 0) {
                known = true;
            }
        }
        if (!known) {
            return unsupported(reason, reason_size,
                               "supplied uniform %s is not active in the program",
                               name);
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
        memcpy(table[i].name, name, sizeof(table[i].name));
        table[i].location = location;
        table[i].type = type;
        table[i].elements = size;
    }
    *out = table;
    *out_count = (size_t)active;
    return EU4_OK;
}

static Eu4Status bind_uniforms(const Eu4GlUniform *active, size_t count,
                               const Eu4DrawOperation *draw, char *reason,
                               size_t reason_size) {
    return apply_uniform_interface(active, count, draw, true, reason, reason_size);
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
        if (item->enabled == false) continue;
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
    glBindFramebuffer(GL_FRAMEBUFFER, resources->targets[draw->target].framebuffer);
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    apply_state(&draw->state);
    GLuint program = resources->programs[draw->program];
    glUseProgram(program);
    Eu4Status status = bind_uniforms(resources->program_uniforms[draw->program],
                                     resources->program_uniform_counts[draw->program],
                                     draw, reason, reason_size);
    if (status != EU4_OK) return status;
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *binding = &draw->texture_bindings[i];
        glActiveTexture(GL_TEXTURE0 + binding->unit);
        apply_sampler_state(resources,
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
        glBindFramebuffer(GL_FRAMEBUFFER, resources->targets[clear->target].framebuffer);
        glDrawBuffer(GL_COLOR_ATTACHMENT0);
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        apply_clear_state(&clear->state);
        if (clear->mask & EU4_CLEAR_COLOR) {
            glClearColor(clear->color[0], clear->color[1], clear->color[2],
                         clear->color[3]);
        }
        if (clear->mask & EU4_CLEAR_DEPTH) glClearDepth((GLdouble)clear->depth);
        if (clear->mask & EU4_CLEAR_STENCIL) glClearStencil((GLint)clear->stencil);
        if (glGetError() != GL_NO_ERROR) {
            return fail(reason, reason_size,
                        "clear state restoration produced a GL error");
        }
        glClear((GLbitfield)clear->mask);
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
    return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                      "operation kind is not executable");
}

Eu4Status gl_execute_operation(Eu4GlResources *resources, size_t index,
                               char *reason, size_t reason_size) {
    if (resources == NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "no prepared resources were supplied");
    }
    if (resources->execution_failed) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "execution already failed; no later operation is admitted");
    }
    if (index >= operation_count(resources->workload) ||
        index != resources->next_operation) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "operation %zu is not the next admissible operation", index);
    }
    Eu4Operation scratch;
    const Eu4Operation operation = operation_view(resources->workload, index, &scratch);
    char detail[512] = {0};
    Eu4Status status = execute_operation(resources, &operation, detail,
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
    if (resources->workload->operations != NULL) {
        return set_reason(reason, reason_size, EU4_INVALID_INPUT,
                          "gl_bind applies to the single-draw form");
    }
    Eu4Operation scratch;
    const Eu4Operation operation = operation_view(resources->workload, 0, &scratch);
    return bind_draw(resources, &operation.value.draw, reason, reason_size);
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
    const Eu4Target *definition = resources->workload->operations != NULL
                                      ? &resources->workload->targets[target]
                                      : &resources->workload->target;
    glBindFramebuffer(GL_FRAMEBUFFER, resources->targets[target].framebuffer);
    glReadBuffer(GL_COLOR_ATTACHMENT0);
    tight_pack();
    glReadPixels(0, 0, (GLsizei)definition->width, (GLsizei)definition->height,
                 GL_BGRA, GL_UNSIGNED_BYTE, pixels);
    if (glGetError() != GL_NO_ERROR) {
        return fail(reason, reason_size, "colour readback produced a GL error");
    }
    return EU4_OK;
}

void gl_release(Eu4GlResources *resources) {
    if (resources == NULL) return;
    const Eu4Workload *workload = resources->workload;
    if (resources->program_uniforms != NULL) {
        for (size_t i = 0; i < resources->program_count; i++) {
            free(resources->program_uniforms[i]);
        }
        free(resources->program_uniforms);
    }
    free(resources->program_uniform_counts);
    if (resources->programs != NULL) {
        for (size_t i = 0; i < resources->program_count; i++) {
            if (resources->programs[i] != 0) glDeleteProgram(resources->programs[i]);
        }
        free(resources->programs);
    }
    if (resources->textures != NULL) {
        for (size_t i = 0; i < workload->texture_count; i++) {
            if (resources->textures[i] != 0) glDeleteTextures(1, &resources->textures[i]);
        }
        free(resources->textures);
    }
    if (resources->buffers != NULL) {
        for (size_t i = 0; i < workload->buffer_count; i++) {
            if (resources->buffers[i] != 0) glDeleteBuffers(1, &resources->buffers[i]);
        }
        free(resources->buffers);
    }
    if (resources->targets != NULL) {
        for (size_t i = 0; i < resources->target_count; i++) {
            if (resources->targets[i].stencil != 0) {
                glDeleteRenderbuffers(1, &resources->targets[i].stencil);
            }
            if (resources->targets[i].depth != 0) {
                glDeleteTextures(1, &resources->targets[i].depth);
            }
            if (resources->targets[i].owned_color != 0) {
                glDeleteTextures(1, &resources->targets[i].owned_color);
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

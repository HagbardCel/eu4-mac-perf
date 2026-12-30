/* Shared native observation: construct the canonical typed workload from the
 * effective GL state at one submission boundary.
 *
 * Nothing here knows why it is observing. Every portable semantic lives in
 * renderer/workload.h; this file adds process-local witnesses and retained
 * acquisition storage, and returns explicit failures instead of terminating
 * the observed application.
 */
#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>
#include <math.h>
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "capture/gl_observation.h"
#include "draw_semantics.h"

#ifndef GL_TEXTURE_MAX_ANISOTROPY_EXT
#define GL_TEXTURE_MAX_ANISOTROPY_EXT 0x84FE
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
#ifndef GL_BLEND_SRC_RGB
#define GL_BLEND_SRC_RGB 0x80C9
#define GL_BLEND_DST_RGB 0x80C8
#define GL_BLEND_SRC_ALPHA 0x80CB
#define GL_BLEND_DST_ALPHA 0x80CA
#define GL_BLEND_EQUATION_RGB 0x8009
#define GL_BLEND_EQUATION_ALPHA 0x883D
#endif
#ifndef GL_DRAW_BUFFER0
#define GL_DRAW_BUFFER0 0x8825
#endif
#ifndef GL_R32F
#define GL_R32F 0x822E
#endif
#ifndef GL_LUMINANCE8
#define GL_LUMINANCE8 0x8040
#endif

#include "gl/readback.h"
#include "sha256.h"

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

static bool extension_supported(const char *extensions, const char *token) {
    if (extensions == NULL || token == NULL || token[0] == 0) return false;
    size_t length = strlen(token);
    const char *cursor = extensions;
    while ((cursor = strstr(cursor, token)) != NULL) {
        bool starts = cursor == extensions || cursor[-1] == ' ';
        bool ends = cursor[length] == ' ' || cursor[length] == 0;
        if (starts && ends) return true;
        cursor += length;
    }
    return false;
}

/* One transaction-level finalization: consume every outstanding observation-
 * induced error. The first failure wins; a successful phase fails if any error
 * remains. Context-change failures return before this is reached. */
static Eu4Status drain_errors(Eu4Status status, char *reason,
                              size_t reason_size) {
    GLenum first = GL_NO_ERROR;
    for (GLenum error = glGetError(); error != GL_NO_ERROR;
         error = glGetError()) {
        if (first == GL_NO_ERROR) first = error;
    }
    if (first == GL_NO_ERROR || status != EU4_OK) return status;
    return execution(reason, reason_size, "observation_gl_error 0x%x",
                     (unsigned)first);
}

static GLint query_int(GLenum name) {
    GLint value = 0;
    glGetIntegerv(name, &value);
    return value;
}

static bool query_enabled(GLenum name) {
    return glIsEnabled(name) == GL_TRUE;
}

/* Context identity is established once and verified before every later
 * observation. Profiling the context first prevents profile-specific queries
 * in an unsupported profile. */
static Eu4Status collect_context(Eu4GlObservation *observation, char *reason,
                                 size_t reason_size) {
    CGLContextObj context = CGLGetCurrentContext();
    if (context == NULL) {
        return invalid(reason, reason_size, "no_current_cgl_context");
    }
    if (observation->context != NULL) {
        return context == (CGLContextObj)observation->context
                   ? EU4_OK
                   : unsupported(reason, reason_size, "context_changed");
    }
    GLint profile = 0;
    if (CGLDescribePixelFormat(CGLGetPixelFormat(context), 0,
                               kCGLPFAOpenGLProfile, &profile) != kCGLNoError) {
        return execution(reason, reason_size, "context_identity_unavailable");
    }
    /* Admission precedes every profile-specific GL query. */
    if (profile != (GLint)kCGLOGLPVersion_Legacy) {
        return unsupported(reason, reason_size, "unsupported_context_profile");
    }
    const char *vendor = (const char *)glGetString(GL_VENDOR);
    const char *renderer = (const char *)glGetString(GL_RENDERER);
    const char *version = (const char *)glGetString(GL_VERSION);
    if (!vendor || !*vendor || !renderer || !*renderer || !version || !*version) {
        return execution(reason, reason_size, "context_identity_unavailable");
    }
    observation->context = context;
    observation->context_profile = profile;
    snprintf(observation->vendor, sizeof(observation->vendor), "%s", vendor);
    snprintf(observation->renderer, sizeof(observation->renderer), "%s", renderer);
    snprintf(observation->version, sizeof(observation->version), "%s", version);
    return EU4_OK;
}

static Eu4Status pending_error(Eu4GlObservation *observation, int phase,
                               char *reason, size_t reason_size) {
    GLenum error = glGetError();
    if (error == GL_NO_ERROR) return EU4_OK;
    if (phase == 0) {
        return execution(reason, reason_size, "preexisting_gl_error 0x%x",
                         (unsigned)error);
    }
    return execution(reason, reason_size, "draw_gl_error 0x%x", (unsigned)error);
}

static Eu4Status read_attachment_image(Eu4GlObservation *observation,
                                       GLenum fbo_target, GLint fbo_name,
                                       GLenum read_buf, int width, int height,
                                       int samples, uint8_t **image_out,
                                       char *reason, size_t reason_size) {
    size_t bytes = (size_t)width * (size_t)height * 4u;
    if (bytes == 0 || bytes > EU4_GL_MAX_IMAGE_BYTES) {
        return unsupported(reason, reason_size, "attachment_extent_unsupported");
    }
    uint8_t *image = take(observation, bytes);
    if (image == NULL) return execution(reason, reason_size, "out_of_memory");
    GLint prev_read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
    GLint prev_draw_fbo = query_int(GL_DRAW_FRAMEBUFFER_BINDING);
    GLint prev_read_buf = query_int(GL_READ_BUFFER);
    GLint prev_draw_buf = query_int(GL_DRAW_BUFFER0);
    GLuint resolve_fbo = 0, resolve_rb = 0;
    bool resolved = false;
    GLint prev_rb = 0;
    bool prev_scissor = false, prev_srgb = false;
    if (fbo_name != 0 && samples > 1) {
        prev_rb = query_int(GL_RENDERBUFFER_BINDING);
        prev_scissor = query_enabled(GL_SCISSOR_TEST);
        prev_srgb = query_enabled(GL_FRAMEBUFFER_SRGB);
        glGenFramebuffers(1, &resolve_fbo);
        glGenRenderbuffers(1, &resolve_rb);
        glBindRenderbuffer(GL_RENDERBUFFER, resolve_rb);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, width, height);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, resolve_fbo);
        glFramebufferRenderbuffer(GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                  GL_RENDERBUFFER, resolve_rb);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)fbo_name);
        glReadBuffer(read_buf);
        glDrawBuffer(GL_COLOR_ATTACHMENT0);
        glDisable(GL_SCISSOR_TEST);
        glDisable(GL_FRAMEBUFFER_SRGB);
        glBlitFramebuffer(0, 0, width, height, 0, 0, width, height,
                          GL_COLOR_BUFFER_BIT, GL_NEAREST);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, resolve_fbo);
        resolved = true;
    } else if (fbo_target == GL_DRAW_FRAMEBUFFER && prev_read_fbo != fbo_name) {
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)fbo_name);
    }
    GLint selected_read_buf = query_int(GL_READ_BUFFER);
    glReadBuffer(resolved ? GL_COLOR_ATTACHMENT0 : read_buf);
    GLenum readback = read_bound_color(width, height, image);
    if (resolved) {
        if (prev_scissor) glEnable(GL_SCISSOR_TEST);
        if (prev_srgb) glEnable(GL_FRAMEBUFFER_SRGB);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)prev_read_fbo);
        glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)prev_draw_fbo);
        glReadBuffer((GLenum)prev_read_buf);
        glDrawBuffer((GLenum)prev_draw_buf);
        glBindRenderbuffer(GL_RENDERBUFFER, (GLuint)prev_rb);
        glDeleteRenderbuffers(1, &resolve_rb);
        glDeleteFramebuffers(1, &resolve_fbo);
    } else {
        glReadBuffer((GLenum)selected_read_buf);
        if (fbo_target == GL_DRAW_FRAMEBUFFER && prev_read_fbo != fbo_name) {
            glBindFramebuffer(GL_READ_FRAMEBUFFER, (GLuint)prev_read_fbo);
        }
    }
    if (readback != GL_NO_ERROR) {
        return execution(reason, reason_size, "readback_failed");
    }
    *image_out = image;
    return EU4_OK;
}

static Eu4Status read_attachment_buffer(Eu4GlObservation *observation, int phase,
                                        GLenum fbo_target, GLint fbo_name,
                                        GLenum read_buf, int width, int height,
                                        int samples, char *reason,
                                        size_t reason_size) {
    uint8_t *image = NULL;
    Eu4Status status = read_attachment_image(
        observation, fbo_target, fbo_name, read_buf, width, height, samples,
        &image, reason, reason_size);
    if (status != EU4_OK) return status;
    observation->image[phase] = image;
    observation->image_bytes[phase] = (size_t)width * (size_t)height * 4u;
    return EU4_OK;
}

static GLint fbo_attachment_property(GLenum fbo_target, GLenum attachment,
                                     GLenum property) {
    GLint value = 0;
    glGetFramebufferAttachmentParameteriv(fbo_target, attachment, property, &value);
    return value;
}

static void query_renderbuffer_info(uint32_t name, int32_t *internal_format,
                                    int32_t *width, int32_t *height) {
    GLint prev = query_int(GL_RENDERBUFFER_BINDING);
    glBindRenderbuffer(GL_RENDERBUFFER, name);
    if (internal_format) {
        glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_INTERNAL_FORMAT,
                                     internal_format);
    }
    if (width) {
        glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_WIDTH, width);
    }
    if (height) {
        glGetRenderbufferParameteriv(GL_RENDERBUFFER, GL_RENDERBUFFER_HEIGHT, height);
    }
    glBindRenderbuffer(GL_RENDERBUFFER, (GLuint)prev);
}

static bool capture_target_format(int32_t format) {
    return format == GL_RGBA8 || format == GL_RGB8 ||
           format == GL_SRGB8_ALPHA8 || format == GL_R32F;
}

static bool target_allows_seed_readback(const Eu4GlContinuity *witness) {
    return witness->samples <= 1 && witness->depth_type == GL_NONE &&
           witness->stencil_type == GL_NONE &&
           (witness->internal_format == GL_RGBA8 ||
            witness->internal_format == GL_SRGB8_ALPHA8);
}

/* Observe one framebuffer attachment configuration (draw or read FBO). When
 * `allow_read` is true, reads a pre/post image according to initialization and
 * observation settings; multisampled, depth/stencil and R32F targets never
 * acquire a single-sample seed image at phase 0 unless `drawable_image` is set. */
static Eu4Status collect_fbo_witness(Eu4GlObservation *observation, int phase,
                                     GLenum fbo_target, GLint fbo_name,
                                     GLint buffer_enum, Eu4GlContinuity *witness,
                                     bool allow_read, char *reason,
                                     size_t reason_size) {
    memset(witness, 0, sizeof(*witness));
    witness->context = observation->context;
    witness->draw_framebuffer = fbo_name;
    witness->read_framebuffer = fbo_name;
    witness->draw_buffer = buffer_enum;
    witness->read_buffer = buffer_enum;
    GLint prev_draw = query_int(GL_DRAW_FRAMEBUFFER_BINDING);
    bool switched_draw = (fbo_target == GL_READ_FRAMEBUFFER && prev_draw != fbo_name);
    if (switched_draw) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)fbo_name);

    Eu4Status status = EU4_OK;
    if (fbo_name == 0) {
        GLint extent[2] = {0};
        CGLError backing = CGLGetParameter((CGLContextObj)observation->context,
                                           kCGLCPSurfaceBackingSize, extent);
        witness->samples = query_int(GL_SAMPLES);
        if (observation->scope == EU4_GL_SCOPE_CAPTURE &&
            backing == kCGLNoError && extent[0] == 0 && extent[1] == 0) {
            if (observation->surface.valid) {
                extent[0] = observation->surface.backing[0];
                extent[1] = observation->surface.backing[1];
                observation->surface_witness_used = true;
            } else if (observation->drawable_image &&
                       observation->drawable_view_extent[0] > 0) {
                memcpy(extent, observation->drawable_view_extent, sizeof(extent));
                observation->drawable_view_extent_used = true;
            }
        }
        if (buffer_enum != GL_BACK || backing != kCGLNoError ||
            extent[0] <= 0 || extent[1] <= 0 ||
            extent[0] > EU4_GL_MAX_EXTENT || extent[1] > EU4_GL_MAX_EXTENT) {
            status = unsupported(reason, reason_size,
                "drawable_back_buffer_unobserved buffer=0x%x extent=%dx%d samples=%d cgl=%d",
                buffer_enum, extent[0], extent[1], witness->samples, backing);
        } else {
            witness->width = extent[0];
            witness->height = extent[1];
            witness->framebuffer_status = glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER);
            if (witness->framebuffer_status != GL_FRAMEBUFFER_COMPLETE) {
                status = unsupported(reason, reason_size, "drawable_incomplete");
            } else {
                witness->color_bits[0] = query_int(GL_RED_BITS);
                witness->color_bits[1] = query_int(GL_GREEN_BITS);
                witness->color_bits[2] = query_int(GL_BLUE_BITS);
                witness->color_bits[3] = query_int(GL_ALPHA_BITS);
                witness->depth_bits = query_int(GL_DEPTH_BITS);
                witness->stencil_bits = query_int(GL_STENCIL_BITS);
                witness->depth_type = witness->depth_bits > 0 ? GL_RENDERBUFFER : GL_NONE;
                witness->stencil_type = witness->stencil_bits > 0 ? GL_RENDERBUFFER : GL_NONE;
                if (witness->color_bits[0] == 8 && witness->color_bits[1] == 8 &&
                    witness->color_bits[2] == 8 && witness->color_bits[3] == 8) {
                    witness->internal_format = GL_RGBA8;
                }
                if (observation->scope == EU4_GL_SCOPE_CAPTURE &&
                    !observation->drawable_image && witness->internal_format != GL_RGBA8) {
                    status = unsupported(reason, reason_size, "drawable_format_unsupported");
                }
            }
        }
    } else {
        if (buffer_enum != GL_COLOR_ATTACHMENT0) {
            status = unsupported(reason, reason_size, "draw_buffer_unsupported 0x%x",
                                 (unsigned)buffer_enum);
        } else {
            witness->framebuffer_status = glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER);
            if (witness->framebuffer_status != GL_FRAMEBUFFER_COMPLETE) {
                status = unsupported(reason, reason_size, "framebuffer_incomplete 0x%x",
                                     (unsigned)witness->framebuffer_status);
            }
        }
        if (status == EU4_OK) {
            const GLenum kType = GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE;
            const GLenum kName = GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME;
            witness->attachment_type = fbo_attachment_property(
                GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, kType);
            GLint name = fbo_attachment_property(
                GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, kName);
            witness->attachment_name = (uint32_t)name;
            witness->samples = query_int(GL_SAMPLES);
            if (witness->attachment_type == GL_TEXTURE) {
                GLint level = fbo_attachment_property(
                    GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                    GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL);
                witness->attachment_level = level;
                if (observation->scope == EU4_GL_SCOPE_CAPTURE && level != 0) {
                    status = unsupported(reason, reason_size, "attachment_level_unsupported");
                } else {
                    GLint previous_texture = query_int(GL_TEXTURE_BINDING_2D);
                    glBindTexture(GL_TEXTURE_2D, (GLuint)name);
                    if (query_int(GL_TEXTURE_BINDING_2D) != name) {
                        glBindTexture(GL_TEXTURE_2D, (GLuint)previous_texture);
                        status = unsupported(reason, reason_size, "attachment_binding_failed");
                    } else {
                        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_INTERNAL_FORMAT,
                                                 &witness->internal_format);
                        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_WIDTH,
                                                 &witness->width);
                        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_HEIGHT,
                                                 &witness->height);
                        glBindTexture(GL_TEXTURE_2D, (GLuint)previous_texture);
                    }
                }
            } else if (witness->attachment_type == GL_RENDERBUFFER) {
                query_renderbuffer_info((uint32_t)name, &witness->internal_format,
                                        &witness->width, &witness->height);
            } else {
                status = unsupported(reason, reason_size, "attachment_not_texture 0x%x",
                                     (unsigned)witness->attachment_type);
            }
            if (status == EU4_OK) {
                const GLenum color_props[4] = {
                    GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE,
                    GL_FRAMEBUFFER_ATTACHMENT_GREEN_SIZE,
                    GL_FRAMEBUFFER_ATTACHMENT_BLUE_SIZE,
                    GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE,
                };
                for (size_t i = 0; i < 4; i++) {
                    witness->color_bits[i] = fbo_attachment_property(
                        GL_DRAW_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, color_props[i]);
                }
                witness->depth_type = fbo_attachment_property(
                    GL_DRAW_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, kType);
                if (witness->depth_type == GL_RENDERBUFFER) {
                    witness->depth_name = (uint32_t)fbo_attachment_property(
                        GL_DRAW_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, kName);
                    witness->depth_bits = fbo_attachment_property(
                        GL_DRAW_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                        GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE);
                    query_renderbuffer_info(witness->depth_name, &witness->depth_format,
                                            NULL, NULL);
                } else if (witness->depth_type != GL_NONE) {
                    status = unsupported(reason, reason_size, "depth_attachment_type_unsupported");
                }
                if (status == EU4_OK) {
                    witness->stencil_type = fbo_attachment_property(
                        GL_DRAW_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, kType);
                    if (witness->stencil_type == GL_RENDERBUFFER) {
                        witness->stencil_name = (uint32_t)fbo_attachment_property(
                            GL_DRAW_FRAMEBUFFER, GL_STENCIL_ATTACHMENT, kName);
                        witness->stencil_bits = fbo_attachment_property(
                            GL_DRAW_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                            GL_FRAMEBUFFER_ATTACHMENT_STENCIL_SIZE);
                        query_renderbuffer_info(witness->stencil_name,
                                                &witness->stencil_format, NULL, NULL);
                    } else if (witness->stencil_type != GL_NONE) {
                        status = unsupported(reason, reason_size,
                                             "stencil_attachment_type_unsupported");
                    }
                }
            }
            if (status == EU4_OK &&
                (witness->width <= 0 || witness->height <= 0 ||
                 witness->width > EU4_GL_MAX_EXTENT || witness->height > EU4_GL_MAX_EXTENT)) {
                status = unsupported(reason, reason_size, "attachment_extent_unsupported");
            }
            if (status == EU4_OK && observation->scope == EU4_GL_SCOPE_CAPTURE &&
                !capture_target_format(witness->internal_format)) {
                status = unsupported(reason, reason_size, "unsupported_target_format");
            }
        }
    }
    if (switched_draw) glBindFramebuffer(GL_DRAW_FRAMEBUFFER, (GLuint)prev_draw);
    if (status != EU4_OK || !allow_read) return status;

    if (phase == 0 && observation->skip_pre_image) return EU4_OK;
    if (phase == 1 && observation->skip_post_image) return EU4_OK;
    if (phase == 0 && !observation->drawable_image) {
        if (observation->known_attachment &&
            observation->known_attachment(observation->attachment_owner, witness)) {
            return EU4_OK;
        }
        if (observation->scope == EU4_GL_SCOPE_CAPTURE &&
            !target_allows_seed_readback(witness)) {
            return EU4_OK;
        }
    }
    return read_attachment_buffer(observation, phase, fbo_target, fbo_name,
                                  (GLenum)buffer_enum, witness->width,
                                  witness->height, witness->samples, reason,
                                  reason_size);
}

/* One attachment witness, used by both the input-state and continuity scopes. */
static Eu4Status collect_continuity(Eu4GlObservation *observation, int phase,
                                    char *reason, size_t reason_size) {
    GLint draw_fbo = query_int(GL_DRAW_FRAMEBUFFER_BINDING);
    GLint read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
    GLint read_buf = query_int(GL_READ_BUFFER);
    if (draw_fbo != read_fbo) {
        return unsupported(reason, reason_size, "read_framebuffer_differs");
    }
    /* Check every draw slot, since GL_DRAW_BUFFER reports only the first. */
    GLint draw_buf = query_int(GL_DRAW_BUFFER0);
    GLint draw_buffers = query_int(GL_MAX_DRAW_BUFFERS);
    for (GLint i = 1; i < draw_buffers; i++) {
        if (query_int(GL_DRAW_BUFFER0 + i) != GL_NONE) {
            return unsupported(reason, reason_size, "multiple_draw_buffers");
        }
    }
    Eu4Status status = collect_fbo_witness(
        observation, phase, GL_DRAW_FRAMEBUFFER, draw_fbo, draw_buf,
        &observation->continuity[phase], true, reason, reason_size);
    if (status == EU4_OK) {
        observation->continuity[phase].read_buffer = read_buf;
    }
    return status;
}

static Eu4Status collect_program(Eu4GlObservation *observation,
                                 Eu4Program *record, GLuint program,
                                 char *reason, size_t reason_size) {
    GLint linked = 0, attached = 0;
    glGetProgramiv(program, GL_LINK_STATUS, &linked);
    glGetProgramiv(program, GL_ATTACHED_SHADERS, &attached);
    if (linked != GL_TRUE) {
        return unsupported(reason, reason_size, "program_not_linked");
    }
    if (attached != 2) {
        return unsupported(reason, reason_size, "shader_stages_incomplete %d",
                           (int)attached);
    }
    GLuint shaders[2] = {0};
    glGetAttachedShaders(program, 2, NULL, shaders);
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
        if (type == GL_VERTEX_SHADER) {
            record->vertex = (Eu4Bytes){source, (size_t)length};
        } else {
            record->fragment = (Eu4Bytes){source, (size_t)length};
        }
    }
    if (record->vertex.data == NULL || record->fragment.data == NULL) {
        return unsupported(reason, reason_size, "shader_stages_incomplete");
    }
    eu4_workload_set_shader_identities(record);
    return EU4_OK;
}

/* Readback admission runs before the first image acquisition. */
static Eu4Status admit_readback(Eu4GlObservation *observation, char *reason,
                                size_t reason_size) {
    if (observation->scope != EU4_GL_SCOPE_CAPTURE) return EU4_OK;
    GLboolean mapped = GL_FALSE;
    glGetBooleanv(GL_MAP_COLOR, &mapped);
    if (mapped == GL_TRUE) {
        return unsupported(reason, reason_size, "unsupported_pixel_transfer");
    }
    GLfloat scale = 0.0f, bias = 0.0f;
    const GLenum scales[4] = {GL_RED_SCALE, GL_GREEN_SCALE, GL_BLUE_SCALE,
                              GL_ALPHA_SCALE};
    const GLenum biases[4] = {GL_RED_BIAS, GL_GREEN_BIAS, GL_BLUE_BIAS,
                              GL_ALPHA_BIAS};
    for (size_t i = 0; i < 4; i++) {
        glGetFloatv(scales[i], &scale);
        glGetFloatv(biases[i], &bias);
        if (scale != 1.0f || bias != 0.0f) {
            return unsupported(reason, reason_size, "unsupported_pixel_transfer");
        }
    }
    return EU4_OK;
}

static bool simple_uniform_name(const char *name) {
    if (strchr(name, '.') != NULL) return false;
    const char *bracket = strchr(name, '[');
    return bracket == NULL || strcmp(bracket, "[0]") == 0;
}

static bool capture_texture_format(uint32_t format, uint32_t width, uint32_t height) {
    uint32_t row = 0;
    uint64_t payload = 0;
    return width > 0 && height > 0 &&
           width <= EU4_GL_MAX_EXTENT && height <= EU4_GL_MAX_EXTENT &&
           eu4_gfx_texture_extent(format, width, height, &row, &payload) &&
           payload <= EU4_GL_MAX_IMAGE_BYTES;
}

static bool capture_texture_levels(uint32_t filter, int32_t base, int32_t max) {
    (void)filter;
    return base == 0 && max >= 0;
}

/* Lower unlit, untextured, smooth unit-width fixed-function lines to an
 * ordinary draw using the observed projection and per-vertex inputs. */
static const char line_vertex[] =
    "#version 120\n"
    "attribute vec2 LinePosition;\n"
    "attribute vec4 LineColor;\n"
    "uniform vec4 LineProjection[4];\n"
    "varying vec4 lineColor;\n"
    "void main() {\n"
    "    gl_Position = mat4(LineProjection[0], LineProjection[1],\n"
    "                       LineProjection[2], LineProjection[3])\n"
    "                  * vec4(LinePosition, 0.0, 1.0);\n"
    "    lineColor = LineColor;\n"
    "}\n";
static const char line_fragment[] =
    "#version 120\n"
    "varying vec4 lineColor;\n"
    "void main() { gl_FragColor = lineColor; }\n";

static bool lowered_line_program(const Eu4Program *program) {
    return program->vertex.size == sizeof(line_vertex) - 1 &&
        program->fragment.size == sizeof(line_fragment) - 1 &&
        memcmp(program->vertex.data, line_vertex, sizeof(line_vertex) - 1) == 0 &&
        memcmp(program->fragment.data, line_fragment, sizeof(line_fragment) - 1) == 0;
}

static Eu4Status capture_draw_domain(const Eu4Workload *workload,
                                      const Eu4DrawOperation *draw, char *reason,
                                      size_t reason_size) {
    if (!draw->state.gl_captured || draw->state.cull_effect_unobserved)
        return unsupported(reason, reason_size, "incomplete_captured_gl_state");
    uint32_t mode = draw->draw.mode;
    bool immediate_lines = mode == GL_LINES && !draw->draw.indexed &&
        lowered_line_program(&workload->programs[draw->program]);
    if (draw->draw.instance_count != 1 ||
        (!immediate_lines && mode != GL_TRIANGLES && mode != GL_TRIANGLE_STRIP &&
         mode != GL_TRIANGLE_FAN)) {
        return unsupported(reason, reason_size, "unsupported_draw_mode %u",
                           (unsigned)mode);
    }
    if (draw->state.blend) {
        const uint32_t factors[4] = {
            draw->state.blend_src_rgb, draw->state.blend_dst_rgb,
            draw->state.blend_src_alpha, draw->state.blend_dst_alpha};
        for (size_t i = 0; i < 4; i++) {
            if (factors[i] >= 0x8001u && factors[i] <= 0x8004u) {
                return unsupported(reason, reason_size,
                                   "unsupported_blend_constant");
            }
        }
    }
    if (draw->state.polygon_mode_front != GL_FILL ||
        draw->state.polygon_mode_back != GL_FILL) {
        return unsupported(reason, reason_size, "unsupported_polygon_mode");
    }
    for (size_t i = 0; i < draw->attribute_count; i++) {
        const Eu4Attribute *a = &draw->attributes[i];
        if ((!a->enabled && !a->constant) || !a->name[0] || a->integer ||
            a->divisor)
            return unsupported(reason, reason_size, "unsupported_captured_attribute");
    }
    for (size_t i = 0; i < draw->uniform_count; i++) {
        const Eu4Uniform *u = &draw->uniforms[i];
        if (u->scalar != EU4_UNIFORM_FLOAT || u->columns != 1 || u->elements > 512 ||
            !simple_uniform_name(u->name) || (u->elements > 1 && !strchr(u->name, '[')))
            return unsupported(reason, reason_size, "unsupported_captured_uniform");
    }
    for (size_t i = 0; i < draw->texture_binding_count; i++) {
        const Eu4TextureBinding *b = &draw->texture_bindings[i];
        const Eu4Texture *t = &workload->textures[b->texture_index];
        if (!b->sampler.gl_sampler_captured)
            return unsupported(reason, reason_size, "incomplete_captured_sampler_state");
        if (!capture_texture_levels(b->sampler.min_filter, t->base_level, t->max_level))
            return unsupported(reason, reason_size, "unsupported_captured_texture_levels");
    }
    return EU4_OK;
}

Eu4Status eu4_gl_capture_domain(const Eu4Workload *workload, char *reason,
                                 size_t reason_size) {
    for (size_t i = 0; i < workload->target_count; i++) {
        const Eu4Target *target = &workload->targets[i];
        if (!capture_target_format((int32_t)target->internal_format) ||
            target->samples == 0 ||
            (target->depth_bits != 0 && target->depth_bits != 16 &&
             target->depth_bits != 24 && target->depth_bits != 32) ||
            (target->stencil_bits != 0 && target->stencil_bits != 8))
            return unsupported(reason, reason_size, "unsupported_captured_target");
        const bool rgb8 = target->internal_format == GL_RGB8;
        const bool r32f = target->internal_format == GL_R32F;
        for (size_t c = 0; c < 4; c++) {
            uint32_t expected = r32f ? (c == 0 ? 32u : 0u) : (rgb8 && c == 3 ? 0u : 8u);
            if (target->color_bits[c] != expected)
                return unsupported(reason, reason_size, "unsupported_captured_color_precision");
        }
    }
    for (size_t i = 0; i < workload->program_count; i++) {
        const Eu4Program *program = &workload->programs[i];
        if (program->vertex.size >= EU4_GL_MAX_SOURCE_BYTES ||
            program->fragment.size >= EU4_GL_MAX_SOURCE_BYTES)
            return unsupported(reason, reason_size, "shader_source_unsupported");
        if (program->constant_count)
            return unsupported(reason, reason_size, "unsupported_captured_constant_binding");
    }
    for (size_t i = 0; i < workload->buffer_count; i++)
        if (workload->buffers[i].bytes.size > EU4_GL_MAX_BUFFER_BYTES)
            return unsupported(reason, reason_size, "buffer_extent_unsupported");
    for (size_t i = 0; i < workload->texture_count; i++) {
        const Eu4Texture *t = &workload->textures[i];
        if (t->level_count == 0) continue; /* target-backed texture */
        for (size_t j = 0; j < t->level_count; j++) {
            const Eu4TextureLevel *level = &t->levels[j];
            uint32_t row = 0;
            uint64_t payload = 0;
            if (!capture_texture_format(level->internal_format, level->width, level->height) ||
                !eu4_gfx_texture_extent(level->internal_format, level->width,
                                        level->height, &row, &payload))
                return unsupported(reason, reason_size, "unsupported_captured_texture");
            if (t->target == GL_TEXTURE_CUBE_MAP) {
                for (uint32_t f = 0; f < EU4_MAX_CUBE_FACES; f++) {
                    if (level->faces[f].size != (size_t)payload)
                        return invalid(reason, reason_size, "captured_texture_payload_extent");
                }
            } else if (level->data.size != (size_t)payload) {
                return invalid(reason, reason_size, "captured_texture_payload_extent");
            }
        }
    }
    for (size_t i = 0; i < workload->operation_count; i++) {
        const Eu4Operation *operation = &workload->operations[i];
        if (operation->kind == EU4_OP_DRAW) {
            Eu4Status status = capture_draw_domain(workload, &operation->value.draw,
                                                   reason, reason_size);
            if (status != EU4_OK) return status;
        } else if (operation->kind == EU4_OP_CLEAR &&
                   ((operation->value.clear.mask &
                     ~(EU4_CLEAR_COLOR | EU4_CLEAR_DEPTH | EU4_CLEAR_STENCIL)) != 0 ||
                    operation->value.clear.mask == 0 ||
                    !operation->value.clear.state.gl_captured)) {
            return unsupported(reason, reason_size, "unsupported_captured_clear");
        }
    }
    return EU4_OK;
}

static Eu4Status admit_capture_raster(char *reason, size_t reason_size) {
    if (query_enabled(GL_POLYGON_SMOOTH) || query_enabled(GL_POLYGON_STIPPLE)) {
        return unsupported(reason, reason_size, "unsupported_polygon_rasterization");
    }
    GLint clip_planes = query_int(GL_MAX_CLIP_PLANES);
    if (clip_planes > 16) clip_planes = 16;
    for (GLint i = 0; i < clip_planes; i++) {
        if (query_enabled(GL_CLIP_PLANE0 + i)) {
            return unsupported(reason, reason_size, "unsupported_clip_plane");
        }
    }
    return EU4_OK;
}

Eu4Status eu4_gl_observe_raster_state(Eu4State *state, char *reason,
                                      size_t reason_size) {
    state->blend = query_enabled(GL_BLEND);
    state->blend_src_rgb = (uint32_t)query_int(GL_BLEND_SRC_RGB);
    state->blend_dst_rgb = (uint32_t)query_int(GL_BLEND_DST_RGB);
    state->blend_src_alpha = (uint32_t)query_int(GL_BLEND_SRC_ALPHA);
    state->blend_dst_alpha = (uint32_t)query_int(GL_BLEND_DST_ALPHA);
    state->blend_eq_rgb = (uint32_t)query_int(GL_BLEND_EQUATION_RGB);
    state->blend_eq_alpha = (uint32_t)query_int(GL_BLEND_EQUATION_ALPHA);
    GLboolean mask[4] = {0};
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    for (size_t i = 0; i < 4; i++) state->color_mask[i] = mask[i] ? 1 : 0;
    state->depth_test = query_enabled(GL_DEPTH_TEST);
    state->depth_func = (uint32_t)query_int(GL_DEPTH_FUNC);
    GLboolean depth_write = GL_FALSE;
    glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_write);
    state->depth_write = depth_write == GL_TRUE;
    glGetFloatv(GL_DEPTH_RANGE, state->depth_range);
    state->stencil_test = query_enabled(GL_STENCIL_TEST);
    state->stencil_func = (uint32_t)query_int(GL_STENCIL_FUNC);
    state->stencil_ref = query_int(GL_STENCIL_REF);
    state->stencil_value_mask = (uint32_t)query_int(GL_STENCIL_VALUE_MASK);
    state->stencil_fail = (uint32_t)query_int(GL_STENCIL_FAIL);
    state->stencil_zfail = (uint32_t)query_int(GL_STENCIL_PASS_DEPTH_FAIL);
    state->stencil_zpass = (uint32_t)query_int(GL_STENCIL_PASS_DEPTH_PASS);
    state->stencil_write_mask = (uint32_t)query_int(GL_STENCIL_WRITEMASK);
    state->cull = query_enabled(GL_CULL_FACE);
    state->cull_mode = (uint32_t)query_int(GL_CULL_FACE_MODE);
    state->front_face = (uint32_t)query_int(GL_FRONT_FACE);
    GLint polygon[2] = {0};
    glGetIntegerv(GL_POLYGON_MODE, polygon);
    state->polygon_mode_front = (uint32_t)polygon[0];
    state->polygon_mode_back = (uint32_t)polygon[1];
    state->polygon_offset_fill = query_enabled(GL_POLYGON_OFFSET_FILL);
    glGetFloatv(GL_POLYGON_OFFSET_FACTOR, &state->polygon_offset_factor);
    glGetFloatv(GL_POLYGON_OFFSET_UNITS, &state->polygon_offset_units);
    state->alpha_test = query_enabled(GL_ALPHA_TEST);
    state->alpha_func = (uint32_t)query_int(GL_ALPHA_TEST_FUNC);
    glGetFloatv(GL_ALPHA_TEST_REF, &state->alpha_ref);
    state->scissor = query_enabled(GL_SCISSOR_TEST);
    glGetIntegerv(GL_SCISSOR_BOX, state->scissor_box);
    glGetIntegerv(GL_VIEWPORT, state->viewport);
    state->dither = query_enabled(GL_DITHER);
    state->multisample = query_enabled(GL_MULTISAMPLE);
    state->framebuffer_srgb = query_enabled(GL_FRAMEBUFFER_SRGB);
    state->logic_op = query_enabled(GL_COLOR_LOGIC_OP);
    state->logic_mode = (uint32_t)query_int(GL_LOGIC_OP_MODE);
    state->gl_captured = true;
    return EU4_OK;
}

/* One native buffer witness: deduplicate by actual object name, read its extent
 * and bytes once, and retain them in observation-owned storage. */
static Eu4Status observe_buffer(Eu4GlObservation *observation,
                                Eu4Workload *workload, GLuint *names,
                                GLuint binding, GLenum target, uint32_t *index,
                                char *reason, size_t reason_size) {
    for (size_t i = 0; i < workload->buffer_count; i++) {
        if (names[i] == binding) {
            *index = (uint32_t)i;
            return EU4_OK;
        }
    }
    glBindBuffer(target, binding);
    GLint size = 0;
    glGetBufferParameteriv(target, GL_BUFFER_SIZE, &size);
    if (size <= 0 || size > (GLint)EU4_GL_MAX_BUFFER_BYTES) {
        return unsupported(reason, reason_size, "buffer_extent_unsupported %d",
                           (int)size);
    }
    uint8_t *bytes = take(observation, (size_t)size);
    if (bytes == NULL) return execution(reason, reason_size, "out_of_memory");
    glGetBufferSubData(target, 0, size, bytes);
    uint32_t next = (uint32_t)workload->buffer_count;
    names[next] = binding;
    workload->buffers[next].bytes = (Eu4Bytes){bytes, (size_t)size};
    workload->buffer_count++;
    *index = next;
    return EU4_OK;
}

static Eu4Status collect_buffers_and_attributes(Eu4GlObservation *observation,
                                                Eu4Workload *workload,
                                                Eu4DrawOperation *draw,
                                                uint32_t program, int phase,
                                                GLint count, char *reason,
                                                size_t reason_size) {
    draw->attribute_count = (size_t)count;
    /* One additional slot holds an index buffer that shares no attribute. */
    draw->attributes = take(observation, (size_t)count * sizeof(Eu4Attribute));
    workload->buffers = take(observation, (size_t)(count + 1) * sizeof(Eu4Buffer));
    GLuint *names = take(observation, (size_t)(count + 1) * sizeof(GLuint));
    if (draw->attributes == NULL || workload->buffers == NULL || names == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    bool instanced = extension_supported(extensions, "GL_ARB_instanced_arrays");
    GLint maximum = 0;
    glGetProgramiv(program, GL_ACTIVE_ATTRIBUTE_MAX_LENGTH, &maximum);
    if (maximum < 1 || maximum > EU4_NAME_CAP) {
        return unsupported(reason, reason_size, "attribute_name_unsupported");
    }
    GLint previous_buffer = query_int(GL_ARRAY_BUFFER_BINDING);
    Eu4Status status = EU4_OK;
    for (GLint i = 0; i < count && status == EU4_OK; i++) {
        Eu4Attribute *attribute = &draw->attributes[i];
        GLint location = -1, components = 0, gl_type = 0, stride = 0;
        GLint normalized = 0, enabled = 0, binding = 0, divisor = 0;
        GLint array_size = 0;
        GLsizei length = 0;
        GLenum shader_type = 0;
        glGetActiveAttrib(program, (GLuint)i, EU4_NAME_CAP, &length, &array_size,
                          &shader_type, attribute->name);
        if (array_size != 1 ||
            (shader_type != GL_FLOAT && shader_type != GL_FLOAT_VEC2 &&
             shader_type != GL_FLOAT_VEC3 && shader_type != GL_FLOAT_VEC4)) {
            status = unsupported(reason, reason_size,
                                 "unsupported_attribute_type %s",
                                 attribute->name);
            break;
        }
        location = glGetAttribLocation(program, attribute->name);
        if (location < 0) {
            status = unsupported(reason, reason_size, "attribute_location_missing %s",
                                 attribute->name);
            break;
        }
        GLuint index = (GLuint)location;
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_ENABLED, &enabled);
        if (enabled != GL_TRUE) {
            attribute->location = (uint32_t)location;
            attribute->enabled = false;
            attribute->constant = true;
            attribute->normalized = false;
            attribute->integer = false;
            attribute->components = shader_type == GL_FLOAT ? 1u
                                    : shader_type == GL_FLOAT_VEC2 ? 2u
                                    : shader_type == GL_FLOAT_VEC3 ? 3u : 4u;
            attribute->gl_type = GL_FLOAT;
            attribute->stride = 0;
            attribute->offset = 0;
            attribute->divisor = 0;
            attribute->buffer_index = EU4_NO_BUFFER;
            glGetVertexAttribfv(index, GL_CURRENT_VERTEX_ATTRIB,
                                attribute->constant_value);
            continue;
        }
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_SIZE, &components);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_TYPE, &gl_type);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_STRIDE, &stride);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_NORMALIZED, &normalized);
        glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_BUFFER_BINDING, &binding);
        void *pointer = NULL;
        glGetVertexAttribPointerv(index, GL_VERTEX_ATTRIB_ARRAY_POINTER, &pointer);
        if (instanced) {
            glGetVertexAttribiv(index, GL_VERTEX_ATTRIB_ARRAY_DIVISOR, &divisor);
        }
        uintptr_t raw_offset = (uintptr_t)pointer;
        if (raw_offset > (uintptr_t)INT32_MAX) {
            status = unsupported(reason, reason_size, "attribute_offset_unsupported %s",
                                 attribute->name);
            break;
        }
        attribute->location = (uint32_t)location;
        attribute->enabled = true;
        attribute->normalized = normalized == GL_TRUE;
        attribute->integer = false; /* the supported legacy profile has no integer attributes */
        attribute->components = (uint32_t)components;
        attribute->gl_type = (uint32_t)gl_type;
        attribute->stride = stride;
        attribute->offset = (int32_t)raw_offset;
        attribute->divisor = (uint32_t)divisor;
        if (observation->scope == EU4_GL_SCOPE_CAPTURE && divisor != 0) {
            status = unsupported(reason, reason_size,
                                 "instance_rate_attribute %s", attribute->name);
            break;
        }
        if (binding == 0) {
            status = unsupported(reason, reason_size,
                                 "unsupported_attribute_source %s",
                                 attribute->name);
            break;
        }
        status = observe_buffer(observation, workload, names, (GLuint)binding,
                                GL_ARRAY_BUFFER, &attribute->buffer_index,
                                reason, reason_size);
        if (status != EU4_OK) break;
    }
    glBindBuffer(GL_ARRAY_BUFFER, (GLuint)previous_buffer);
    observation->native_buffers[phase] = names;
    observation->native_buffer_counts[phase] = workload->buffer_count;
    if (status != EU4_OK || !observation->draw.indexed) return status;
    GLint binding = query_int(GL_ELEMENT_ARRAY_BUFFER_BINDING);
    if (binding == 0) {
        return unsupported(reason, reason_size, "unbound_index_buffer");
    }
    uint32_t index = EU4_NO_BUFFER;
    Eu4Status index_status = observe_buffer(
        observation, workload, names, (GLuint)binding, GL_ELEMENT_ARRAY_BUFFER,
        &index, reason, reason_size);
    if (index_status != EU4_OK) return index_status;
    draw->draw.index_buffer = index;
    observation->draw.index_buffer = index;
    observation->native_buffer_counts[phase] = workload->buffer_count;
    return status;
}

/* Effective sampling parameters for one texture unit. The texture must stay
 * selected on the unit for the whole query set. */
static Eu4Status sampler_params(Eu4GlObservation *observation, uint32_t unit,
                                GLenum target, Eu4SamplerState *sampler,
                                char *reason, size_t reason_size) {
    const GLenum params[10] = {
        GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S,
        GL_TEXTURE_WRAP_T, GL_TEXTURE_WRAP_R, GL_TEXTURE_MIN_LOD,
        GL_TEXTURE_MAX_LOD, GL_TEXTURE_LOD_BIAS, GL_TEXTURE_COMPARE_MODE,
        GL_TEXTURE_COMPARE_FUNC,
    };
    GLfloat values[10] = {0};
    for (size_t i = 0; i < 10; i++) {
        glGetTexParameterfv(target, params[i], &values[i]);
    }
    GLfloat anisotropy = 1.0f;
    if (extension_supported((const char *)glGetString(GL_EXTENSIONS),
                            "GL_EXT_texture_filter_anisotropic")) {
        glGetTexParameterfv(target, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                            &anisotropy);
    }
    Eu4Status status = EU4_OK;
    if (observation->scope == EU4_GL_SCOPE_CAPTURE) {
        GLfloat border[4] = {0};
        glGetTexParameterfv(target, GL_TEXTURE_BORDER_COLOR, border);
        for (size_t i = 0; i < 4; i++) {
            if (border[i] != 0.0f) {
                status = unsupported(reason, reason_size,
                                     "unsupported_texture_border %u", unit);
                break;
            }
        }
    }
    if (status == EU4_OK) {
        *sampler = (Eu4SamplerState){
            .min_filter = (uint32_t)values[0],
            .mag_filter = (uint32_t)values[1],
            .wrap_s = (uint32_t)values[2],
            .wrap_t = (uint32_t)values[3],
            .wrap_r = (uint32_t)values[4],
            .min_lod = values[5],
            .max_lod = values[6],
            .lod_bias = values[7],
            .compare_mode = (uint32_t)values[8],
            .compare_func = (uint32_t)values[9],
            .anisotropy = anisotropy,
            .gl_sampler_captured = true,
        };
    }
    return status;
}

/* One native level descriptor. Extent calculation remains owned by
 * eu4_gfx_texture_extent; this helper only gathers the native fields a safe
 * readback needs, so ordinary levels and cube faces share one validation. */
typedef struct {
    GLint width;
    GLint height;
    GLint format;
    uint32_t row_bytes;
    uint64_t payload;
} NativeLevelDescriptor;

static Eu4Status query_native_level(GLenum target, GLint level, uint32_t unit,
                                    NativeLevelDescriptor *descriptor,
                                    char *reason, size_t reason_size) {
    descriptor->width = descriptor->height = descriptor->format = 0;
    descriptor->row_bytes = 0;
    descriptor->payload = 0;
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_WIDTH,
                             &descriptor->width);
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_HEIGHT,
                             &descriptor->height);
    glGetTexLevelParameteriv(target, level, GL_TEXTURE_INTERNAL_FORMAT,
                             &descriptor->format);
    Eu4Status query_status = drain_errors(EU4_OK, reason, reason_size);
    if (query_status != EU4_OK) return query_status;
    if (descriptor->width <= 0 || descriptor->height <= 0) {
        return EU4_OK; /* an unallocated level; the caller decides */
    }
    if (descriptor->width > EU4_GL_MAX_EXTENT ||
        descriptor->height > EU4_GL_MAX_EXTENT) {
        return unsupported(reason, reason_size, "attachment_extent_unsupported");
    }
    if (!eu4_gfx_texture_extent((uint32_t)descriptor->format,
                                (uint32_t)descriptor->width,
                                (uint32_t)descriptor->height,
                                &descriptor->row_bytes, &descriptor->payload) ||
        descriptor->payload == 0 ||
        descriptor->payload > EU4_GL_MAX_IMAGE_BYTES) {
        return unsupported(reason, reason_size, "unsupported_texture_format %u",
                           unit);
    }
    if (eu4_gfx_compressed_format((uint32_t)descriptor->format)) {
        GLint compressed_size = 0;
        glGetTexLevelParameteriv(target, level, GL_TEXTURE_COMPRESSED_IMAGE_SIZE,
                                 &compressed_size);
        Eu4Status compressed_status = drain_errors(EU4_OK, reason, reason_size);
        if (compressed_status != EU4_OK) return compressed_status;
        if (compressed_size <= 0 ||
            (uint64_t)compressed_size != descriptor->payload) {
            return unsupported(reason, reason_size,
                               "compressed_texture_extent_mismatch %u", unit);
        }
    }
    return EU4_OK;
}

static bool same_native_extent(const NativeLevelDescriptor *a,
                               const NativeLevelDescriptor *b) {
    return a->width == b->width && a->height == b->height &&
           a->format == b->format && a->payload == b->payload;
}

/* Every allocated level of one texture object. A cube level validates all six
 * faces before allocating or reading any payload, so an inconsistent native
 * face cannot overrun the extent derived from another face. */
static Eu4Status texture_content(Eu4GlObservation *observation, uint32_t unit,
                                 GLenum target, uint32_t min_filter,
                                 Eu4Texture *texture, char *reason,
                                 size_t reason_size) {
    GLint base_level = 0, max_level = 0;
    glGetTexParameteriv(target, GL_TEXTURE_BASE_LEVEL, &base_level);
    glGetTexParameteriv(target, GL_TEXTURE_MAX_LEVEL, &max_level);
    const bool cube = target == GL_TEXTURE_CUBE_MAP;
    GLint max_size = 0;
    glGetIntegerv(cube ? 0x851Cu : GL_MAX_TEXTURE_SIZE, &max_size);
    Eu4Status limit_status = drain_errors(EU4_OK, reason, reason_size);
    if (limit_status != EU4_OK) return limit_status;
    if (max_size <= 0) {
        return unsupported(reason, reason_size,
                           "unsupported_texture_max_size %u", unit);
    }
    GLint native_levels = 0;
    while (max_size > 0) {
        native_levels++;
        max_size >>= 1;
    }
    if (native_levels < 1) native_levels = 1;
    if (native_levels > 32) native_levels = 32;
    if (base_level < 0 || max_level < base_level) {
        return unsupported(reason, reason_size, "unsupported_texture_levels %u", unit);
    }
    GLint last_level = native_levels - 1;
    if (observation->scope == EU4_GL_SCOPE_CAPTURE) {
        if (!capture_texture_levels(min_filter, base_level, max_level)) {
            return unsupported(reason, reason_size,
                               "unsupported_texture_levels %u", unit);
        }
        if (target != GL_TEXTURE_2D && target != GL_TEXTURE_CUBE_MAP) {
            return unsupported(reason, reason_size,
                               "unsupported_texture_target %u", unit);
        }
        if (!eu4_gfx_mipmapped_filter(min_filter)) {
            last_level = base_level;
        } else if (max_level < last_level) {
            last_level = max_level;
        }
    }
    Eu4TextureLevel *levels = take(
        observation, (size_t)(last_level + 1) * sizeof(Eu4TextureLevel));
    if (levels == NULL) return execution(reason, reason_size, "out_of_memory");
    size_t allocated = 0;
    PackState pack;
    begin_tight_pack(&pack);
    const uint32_t face_count = cube ? 6u : 1u;
    for (GLint level = 0; level <= last_level; level++) {
        NativeLevelDescriptor faces[6] = {{0}};
        uint32_t present = 0;
        for (uint32_t face = 0; face < face_count; face++) {
            GLenum face_target = cube
                ? (GLenum)(GL_TEXTURE_CUBE_MAP_POSITIVE_X + face)
                : GL_TEXTURE_2D;
            Eu4Status status = query_native_level(
                face_target, level, unit, &faces[face], reason, reason_size);
            if (status != EU4_OK) {
                end_tight_pack(&pack);
                return status;
            }
            if (faces[face].width > 0) present++;
        }
        if (present == 0) continue;
        if (present != face_count) {
            end_tight_pack(&pack);
            return unsupported(reason, reason_size,
                               "cube_face_incomplete %u", unit);
        }
        const NativeLevelDescriptor first = faces[0];
        if (cube && first.width != first.height) {
            end_tight_pack(&pack);
            return unsupported(reason, reason_size,
                               "cube_texture_level_not_square %u", unit);
        }
        for (uint32_t face = 1; face < face_count; face++) {
            if (!same_native_extent(&faces[face], &first)) {
                end_tight_pack(&pack);
                return unsupported(reason, reason_size,
                                   "cube_face_extent_mismatch %u", unit);
            }
        }
        const bool compressed = eu4_gfx_compressed_format((uint32_t)first.format);
        Eu4TextureLevel level_record = {
            .level = (int32_t)level,
            .width = (uint32_t)first.width,
            .height = (uint32_t)first.height,
            .internal_format = (uint32_t)first.format,
            .layout = first.format == 0x881Au ? EU4_LAYOUT_RGBA16F
                    : first.format == GL_LUMINANCE8 ? EU4_LAYOUT_L8
                                                    : EU4_LAYOUT_RGBA8,
            .compressed = compressed,
            .row_stride = first.row_bytes,
        };
        for (uint32_t face = 0; face < face_count; face++) {
            GLenum read_target = cube
                ? (GLenum)(GL_TEXTURE_CUBE_MAP_POSITIVE_X + face)
                : GL_TEXTURE_2D;
            uint8_t *pixels = take(observation, (size_t)faces[face].payload);
            if (pixels == NULL) {
                end_tight_pack(&pack);
                return execution(reason, reason_size, "out_of_memory");
            }
            if (compressed) {
                glGetCompressedTexImage(read_target, level, pixels);
            } else if (faces[face].format == GL_LUMINANCE8) {
                glGetTexImage(read_target, level, GL_LUMINANCE,
                              GL_UNSIGNED_BYTE, pixels);
            } else {
                glGetTexImage(read_target, level, GL_RGBA,
                              faces[face].format == 0x881Au ? 0x140Bu
                                                            : GL_UNSIGNED_BYTE,
                              pixels);
            }
            Eu4Status read_status = drain_errors(EU4_OK, reason, reason_size);
            if (read_status != EU4_OK) {
                end_tight_pack(&pack);
                return read_status;
            }
            if (face_count == 1) {
                level_record.data = (Eu4Bytes){pixels, (size_t)faces[face].payload};
            } else {
                level_record.faces[face] =
                    (Eu4Bytes){pixels, (size_t)faces[face].payload};
            }
        }
        levels[allocated++] = level_record;
    }
    end_tight_pack(&pack);
    if (allocated == 0) {
        return unsupported(reason, reason_size, "unsupported_texture_format %u", unit);
    }
    texture->target = target;
    texture->base_level = base_level;
    texture->max_level = max_level;
    texture->levels = levels;
    texture->level_count = allocated;
    return EU4_OK;
}

static GLint uniform_location(GLuint program, const char *name, const char *suffix,
                              GLint element) {
    if (!suffix) return glGetUniformLocation(program, name);
    char indexed[EU4_NAME_CAP + 16];
    snprintf(indexed, sizeof(indexed), "%.*s[%d]", (int)(suffix - name), name, (int)element);
    return glGetUniformLocation(program, indexed);
}

static Eu4Status collect_interface(Eu4GlObservation *observation, GLuint program,
                                   int phase, GLint count, char *reason, size_t size) {
    GLint maximum = 0;
    glGetProgramiv(program, GL_ACTIVE_UNIFORM_MAX_LENGTH, &maximum);
    if (count < 0 || count > 4096 || (count && (maximum < 1 || maximum > EU4_NAME_CAP)))
        return unsupported(reason, size, "uniform_interface_extent_unsupported");
    Eu4GlUniformWitness *rows = take(observation, (size_t)count * sizeof(*rows));
    if (rows == NULL) return execution(reason, size, "out_of_memory");
    observation->interface[phase] = rows;
    for (GLint i = 0; i < count; i++) {
        Eu4GlUniformWitness *row = &rows[i];
        GLsizei length = 0;
        glGetActiveUniform(program, (GLuint)i, sizeof(row->name), &length,
                           &row->extent, &row->type, row->name);
        row->sampler_unit = row->probe_location = -1;
        observation->interface_count[phase]++;
        if (row->extent < 1 || row->extent > 512 || length < 1 ||
            length >= (GLsizei)sizeof(row->name) || !simple_uniform_name(row->name))
            return unsupported(reason, size, "uniform_interface_unsupported %s", row->name);
        const char *suffix = strstr(row->name, "[0]");
        if (!suffix && row->extent > 1)
            return unsupported(reason, size, "uniform_array_unsupported %s", row->name);
        row->components = row->type == GL_FLOAT ? 1 : row->type == GL_FLOAT_VEC2 ? 2 :
                          row->type == GL_FLOAT_VEC3 ? 3 : row->type == GL_FLOAT_VEC4 ? 4 : 0;
        row->locations = take(observation, (size_t)row->extent * sizeof(*row->locations));
        if (!row->locations) return execution(reason, size, "out_of_memory");
        size_t bytes = (size_t)row->extent * row->components * sizeof(float);
        float *values = bytes ? take(observation, bytes) : NULL;
        if (bytes && !values) return execution(reason, size, "out_of_memory");
        row->values = (Eu4Bytes){(const uint8_t *)values, bytes};
        for (GLint element = 0; element < row->extent; element++) {
            GLint location = uniform_location(program, row->name, suffix, element);
            row->locations[element] = location;
            if (location >= 0 && values)
                glGetUniformfv(program, location, values + (size_t)element * row->components);
        }
        if ((row->type == GL_SAMPLER_2D || row->type == GL_SAMPLER_CUBE) &&
            row->locations[0] >= 0)
            glGetUniformiv(program, row->locations[0], &row->sampler_unit);
        if (suffix && observation->uniform_probe > 0) {
            row->probe_location = uniform_location(program, row->name, suffix,
                                                    observation->uniform_probe - 1);
            if (row->probe_location >= 0 && row->components)
                glGetUniformfv(program, row->probe_location, row->probe_value);
        }
    }
    return EU4_OK;
}

static Eu4Status collect_uniforms(Eu4GlObservation *observation,
                                  Eu4Workload *workload, Eu4DrawOperation *draw,
                                  int phase, GLint count,
                                  uint32_t attachment, char *reason,
                                  size_t reason_size) {
    Eu4Uniform *uniforms = take(observation, (size_t)count * sizeof(Eu4Uniform));
    Eu4SamplerBinding *samplers = take(observation,
                                       (size_t)count * sizeof(Eu4SamplerBinding));
    Eu4TextureBinding *bindings = take(observation,
                                       (size_t)count * sizeof(Eu4TextureBinding));
    Eu4Texture *textures = take(observation, (size_t)count * sizeof(Eu4Texture));
    GLuint *texture_names = take(observation, (size_t)count * sizeof(GLuint));
    GLint max_units = query_int(GL_MAX_COMBINED_TEXTURE_IMAGE_UNITS);
    if (max_units < 1) max_units = 1;
    int32_t *binding_for_unit =
        take(observation, (size_t)max_units * sizeof(int32_t));
    uint32_t *texture_owner = take(observation, (size_t)count * sizeof(uint32_t));
    if (uniforms == NULL || samplers == NULL || bindings == NULL ||
        textures == NULL || texture_names == NULL || binding_for_unit == NULL ||
        texture_owner == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    for (GLint unit = 0; unit < max_units; unit++) binding_for_unit[unit] = -1;
    for (GLint i = 0; i < count; i++) texture_owner[i] = EU4_NO_BUFFER;
    draw->uniforms = uniforms;
    draw->samplers = samplers;
    draw->texture_bindings = bindings;
    workload->textures = textures;
    for (GLint i = 0; i < count; i++) {
        const Eu4GlUniformWitness *active = &observation->interface[phase][i];
        const char *name = active->name;
        GLint array_size = active->extent;
        GLenum type = active->type;
        GLenum sampler_target = type == GL_SAMPLER_2D ? GL_TEXTURE_2D
                              : type == GL_SAMPLER_CUBE ? GL_TEXTURE_CUBE_MAP
                                                        : 0;
        if (sampler_target != 0) {
            if (array_size != 1) {
                return unsupported(reason, reason_size,
                                   "unsupported_uniform_type %s", name);
            }
            GLint location = active->locations[0];
            GLint unit = active->sampler_unit;
            if (location < 0) {
                return unsupported(reason, reason_size,
                                   "uniform_location_missing %s", name);
            }
            if (unit < 0 || unit >= max_units) {
                return unsupported(reason, reason_size,
                                   "sampler_unit_unsupported %d", (int)unit);
            }
            if (extension_supported((const char *)glGetString(GL_EXTENSIONS),
                                    "GL_ARB_sampler_objects")) {
                return unsupported(reason, reason_size,
                                   "sampler_object_state_unobserved %s", name);
            }
            Eu4Status status = EU4_OK;
            if (binding_for_unit[unit] >= 0) {
                uint32_t existing = draw->texture_bindings[
                    binding_for_unit[unit]].texture_index;
                if (workload->textures[existing].target != sampler_target) {
                    status = unsupported(reason, reason_size,
                                         "sampler_target_conflict %s", name);
                }
            } else {
                GLint previous_active = query_int(GL_ACTIVE_TEXTURE);
                glActiveTexture(GL_TEXTURE0 + (GLenum)unit);
                GLint native = sampler_target == GL_TEXTURE_CUBE_MAP
                                   ? query_int(GL_TEXTURE_BINDING_CUBE_MAP)
                                   : query_int(GL_TEXTURE_BINDING_2D);
                if (native == 0) {
                    status = unsupported(reason, reason_size, "unbound_sampler %u",
                                         (unsigned)unit);
                } else if ((uint32_t)native == attachment) {
                    status = unsupported(reason, reason_size,
                                         "sampler_binds_attachment %u",
                                         (unsigned)unit);
                }
                uint32_t texture_index = EU4_NO_BUFFER;
                if (status == EU4_OK) {
                    for (size_t j = 0; j < workload->texture_count; j++) {
                        if (texture_names[j] == (GLuint)native) {
                            texture_index = (uint32_t)j;
                            break;
                        }
                    }
                }
                Eu4SamplerState sampler = {0};
                if (status == EU4_OK && texture_index != EU4_NO_BUFFER &&
                    texture_owner[texture_index] != EU4_NO_BUFFER) {
                    sampler = draw->texture_bindings[
                        texture_owner[texture_index]].sampler;
                } else if (status == EU4_OK) {
                    status = sampler_params(observation, (uint32_t)unit,
                                            sampler_target, &sampler, reason,
                                            reason_size);
                    if (status == EU4_OK && texture_index == EU4_NO_BUFFER) {
                        texture_index = (uint32_t)workload->texture_count;
                        Eu4Texture *texture = &workload->textures[texture_index];
                        if (sampler_target == GL_TEXTURE_2D && observation->target_texture &&
                            observation->target_texture(observation->attachment_owner, (uint32_t)native)) {
                            texture->target = GL_TEXTURE_2D;
                            GLint base = 0;
                            glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, &base);
                            if (base || sampler.min_filter >= GL_NEAREST_MIPMAP_NEAREST)
                                status = unsupported(reason, reason_size, "unsupported_target_texture_sampling");
                        } else {
                            GLint base = 0, max_l = 0;
                            glGetTexParameteriv(sampler_target, GL_TEXTURE_BASE_LEVEL, &base);
                            glGetTexParameteriv(sampler_target, GL_TEXTURE_MAX_LEVEL, &max_l);
                            if (observation->reuse_texture &&
                                observation->reuse_texture(observation->attachment_owner,
                                                           (uint32_t)native, sampler_target,
                                                           base, max_l, sampler.min_filter)) {
                                texture->target = sampler_target;
                                texture->base_level = base;
                                texture->max_level = max_l;
                                texture->level_count = 0;
                            } else {
                                status = texture_content(observation, (uint32_t)unit, sampler_target,
                                                         sampler.min_filter, texture, reason, reason_size);
                            }
                        }
                        if (status == EU4_OK) {
                            texture_names[texture_index] = (GLuint)native;
                            workload->texture_count++;
                        }
                    }
                }
                if (status == EU4_OK) {
                    uint32_t binding_index =
                        (uint32_t)draw->texture_binding_count;
                    draw->texture_bindings[binding_index] = (Eu4TextureBinding){
                        .unit = (uint32_t)unit,
                        .texture_index = texture_index,
                        .sampler = sampler,
                    };
                    draw->texture_binding_count++;
                    binding_for_unit[unit] = (int32_t)binding_index;
                    texture_owner[texture_index] = binding_index;
                }
                glActiveTexture((GLenum)previous_active);
            }
            if (status == EU4_OK) {
                Eu4SamplerBinding *binding =
                    &draw->samplers[draw->sampler_count];
                snprintf(binding->name, sizeof(binding->name), "%s", name);
                binding->unit = (uint32_t)unit;
                draw->sampler_count++;
            }
            if (status != EU4_OK) return status;
            continue;
        }
        if (active->components == 0)
            return unsupported(reason, reason_size, "unsupported_uniform_type %s", name);
        for (GLint element = 0; element < array_size; element++)
            if (active->locations[element] < 0)
                return unsupported(reason, reason_size, "uniform_location_missing %s[%d]",
                                   name, (int)element);
        Eu4Uniform *uniform = &draw->uniforms[draw->uniform_count];
        snprintf(uniform->name, sizeof(uniform->name), "%s", name);
        uniform->scalar = EU4_UNIFORM_FLOAT;
        uniform->rows = active->components;
        uniform->columns = 1;
        uniform->elements = (uint32_t)array_size;
        uniform->data = active->values;
        draw->uniform_count++;
    }
    observation->native_textures[phase] = texture_names;
    observation->native_texture_counts[phase] = workload->texture_count;
    return EU4_OK;
}

static Eu4Status fill_target_from_witness(const Eu4GlContinuity *witness,
                                          Eu4Bytes seed_image, Eu4Target *target) {
    memset(target, 0, sizeof(*target));
    target->width = (uint32_t)witness->width;
    target->height = (uint32_t)witness->height;
    target->internal_format = (uint32_t)witness->internal_format;
    target->samples = witness->samples > 1 ? (uint32_t)witness->samples : 1u;
    target->srgb = witness->internal_format == GL_SRGB8_ALPHA8;
    target->color_texture = -1;
    target->drawable = witness->draw_framebuffer == 0;
    for (size_t i = 0; i < 4; i++) {
        target->color_bits[i] = (uint32_t)witness->color_bits[i];
    }
    target->depth_bits = (uint32_t)witness->depth_bits;
    target->stencil_bits = (uint32_t)witness->stencil_bits;
    if (seed_image.data != NULL && seed_image.size > 0) {
        target->initialization = EU4_ATTACHMENT_SEED;
        target->initial_layout = EU4_LAYOUT_BGRA8;
        target->initial_origin = EU4_ORIGIN_LOWER_LEFT;
        target->initial_color = seed_image;
    } else {
        target->initialization = EU4_ATTACHMENT_UNDEFINED;
    }
    return EU4_OK;
}

static Eu4Status fill_target(Eu4GlObservation *observation, Eu4Target *target,
                             int phase, char *reason, size_t reason_size) {
    (void)reason;
    (void)reason_size;
    Eu4Bytes seed = observation->drawable_image
        ? (Eu4Bytes){NULL, 0}
        : (Eu4Bytes){observation->image[phase], observation->image_bytes[phase]};
    return fill_target_from_witness(&observation->continuity[phase], seed, target);
}

/* Common start for an observation phase: context identity and the pending GL
 * error boundary. */
static Eu4Status begin_phase(Eu4GlObservation *observation, int phase,
                             char *reason, size_t reason_size) {
    Eu4Status status = collect_context(observation, reason, reason_size);
    if (status != EU4_OK) return status;
    return pending_error(observation, phase, reason, reason_size);
}

/* One transaction-level finalization: consume observation-induced errors and
 * publish the phase only when it succeeded. */
static Eu4Status finish_phase(Eu4Status status, Eu4GlObservation *observation,
                              int phase, char *reason, size_t reason_size) {
    Eu4Status final = drain_errors(status, reason, reason_size);
    if (final == EU4_OK) {
        observation->state_present[phase] = true;
        observation->continuity_present[phase] = true;
    }
    return final;
}

static bool line_texture_units_disabled(void) {
    const GLint previous = query_int(GL_ACTIVE_TEXTURE);
    const GLint units = query_int(GL_MAX_TEXTURE_UNITS);
    if (units < 1 || units > 32) return false;
    bool disabled = true;
    for (GLint i = 0; disabled && i < units; i++) {
        glActiveTexture((GLenum)(GL_TEXTURE0 + i));
        disabled = !query_enabled(GL_TEXTURE_1D) && !query_enabled(GL_TEXTURE_2D) &&
            !query_enabled(GL_TEXTURE_3D) && !query_enabled(GL_TEXTURE_CUBE_MAP) &&
            !query_enabled(GL_TEXTURE_RECTANGLE_ARB);
    }
    glActiveTexture((GLenum)previous);
    return disabled;
}

Eu4Status eu4_gl_observe_line_begin(Eu4GlObservation *observation,
                                    char *reason, size_t size) {
    Eu4Status status = begin_phase(observation, 0, reason, size);
    if (status != EU4_OK) return status;
    Eu4Workload *workload = &observation->state[0];
    Eu4Target *target = &observation->target[0];
    Eu4Program *program = &observation->program[0];
    Eu4Operation *operation = &observation->operation[0];
    memset(workload, 0, sizeof(*workload));
    memset(target, 0, sizeof(*target));
    memset(program, 0, sizeof(*program));
    memset(operation, 0, sizeof(*operation));
    operation->kind = EU4_OP_DRAW;
    float width = 0.0f, model_view[16];
    glGetFloatv(GL_LINE_WIDTH, &width);
    glGetFloatv(GL_MODELVIEW_MATRIX, model_view);
    const float identity[16] = {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1};
    bool identity_model_view = true;
    for (size_t i = 0; i < 16; i++) {
        if (!(model_view[i] == identity[i])) {
            identity_model_view = false;
            break;
        }
    }
    if (width != 1.0f || !identity_model_view ||
        query_int(GL_RENDER_MODE) != GL_RENDER ||
        query_int(GL_CURRENT_PROGRAM) != 0 || query_int(GL_SHADE_MODEL) != GL_SMOOTH ||
        query_int(GL_LIST_INDEX) != 0 ||
        query_enabled(GL_LINE_SMOOTH) || query_enabled(GL_LINE_STIPPLE) ||
        query_enabled(GL_LIGHTING) || query_enabled(GL_FOG) || query_enabled(GL_COLOR_SUM) ||
        query_enabled(GL_VERTEX_PROGRAM_ARB) || query_enabled(GL_FRAGMENT_PROGRAM_ARB) ||
        !line_texture_units_disabled()) {
        status = unsupported(reason, size, "unsupported_immediate_line_state");
        return finish_phase(status, observation, 0, reason, size);
    }
    status = admit_capture_raster(reason, size);
    if (status == EU4_OK) status = admit_readback(observation, reason, size);
    if (status == EU4_OK) status = collect_continuity(observation, 0, reason, size);
    if (status == EU4_OK) status = fill_target(observation, target, 0, reason, size);
    if (status != EU4_OK) return finish_phase(status, observation, 0, reason, size);

    Eu4DrawOperation *draw = &operation->value.draw;
    status = eu4_gl_observe_raster_state(&draw->state, reason, size);
    if (status != EU4_OK) return finish_phase(status, observation, 0, reason, size);
    float *projection = take(observation, 16 * sizeof(float));
    draw->attributes = take(observation, 2 * sizeof(Eu4Attribute));
    draw->uniforms = take(observation, sizeof(Eu4Uniform));
    workload->buffers = take(observation, sizeof(Eu4Buffer));
    if (!projection || !draw->attributes || !draw->uniforms || !workload->buffers) {
        return finish_phase(execution(reason, size, "out_of_memory"),
                            observation, 0, reason, size);
    }
    glGetFloatv(GL_PROJECTION_MATRIX, projection);
    for (size_t i = 0; i < 16; i++) {
        if (!isfinite(projection[i]))
            return finish_phase(unsupported(reason, size, "unsupported_immediate_projection"),
                                observation, 0, reason, size);
    }
    draw->attributes[0] = (Eu4Attribute){.name = "LinePosition", .location = 0,
        .enabled = true, .components = 2, .gl_type = GL_FLOAT,
        .stride = sizeof(Eu4GlLineVertex), .offset = offsetof(Eu4GlLineVertex, position)};
    draw->attributes[1] = (Eu4Attribute){.name = "LineColor", .location = 1,
        .enabled = true, .components = 4, .gl_type = GL_FLOAT,
        .stride = sizeof(Eu4GlLineVertex), .offset = offsetof(Eu4GlLineVertex, color)};
    draw->attribute_count = 2;
    draw->uniforms[0] = (Eu4Uniform){.name = "LineProjection[0]", .scalar = EU4_UNIFORM_FLOAT,
        .rows = 4, .columns = 1, .elements = 4,
        .data = {(const uint8_t *)projection, 16 * sizeof(float)}};
    draw->uniform_count = 1;
    program->vertex = (Eu4Bytes){(const uint8_t *)line_vertex, sizeof(line_vertex) - 1};
    program->fragment = (Eu4Bytes){(const uint8_t *)line_fragment, sizeof(line_fragment) - 1};
    eu4_workload_set_shader_identities(program);
    workload->targets = target;
    workload->programs = program;
    workload->operations = operation;
    workload->target_count = workload->program_count = workload->operation_count =
        workload->buffer_count = 1;
    observation->immediate_lines = true;
    return finish_phase(EU4_OK, observation, 0, reason, size);
}

bool eu4_gl_observe_line_vertices(Eu4GlObservation *observation,
                                  const Eu4GlLineVertex *vertices, size_t count) {
    if (!observation->state_present[0] || count == 0 || count % 2 != 0 ||
        count > EU4_GL_MAX_LINE_VERTICES) return false;
    for (size_t i = 0; i < count; i++) {
        if (!isfinite(vertices[i].position[0]) || !isfinite(vertices[i].position[1]))
            return false;
        for (size_t c = 0; c < 4; c++)
            if (!(vertices[i].color[c] >= 0.0f && vertices[i].color[c] <= 1.0f))
                return false;
    }
    observation->draw = (Eu4Draw){.mode = GL_LINES, .count = (uint32_t)count,
        .index_buffer = EU4_NO_BUFFER, .instance_count = 1};
    observation->operation[0].value.draw.draw = observation->draw;
    observation->state[0].buffers[0].bytes = (Eu4Bytes){
        (const uint8_t *)vertices, count * sizeof(*vertices)};
    return true;
}

/* One complete effective-input observation, finalized at the boundary. */
static Eu4Status observe_state(Eu4GlObservation *observation, int phase,
                               char *reason, size_t reason_size) {
    Eu4Status status = begin_phase(observation, phase, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4Workload *workload = &observation->state[phase];
    memset(workload, 0, sizeof(*workload));
    Eu4Target *target = &observation->target[phase];
    Eu4Program *program_record = &observation->program[phase];
    Eu4Operation *operation = &observation->operation[phase];
    memset(target, 0, sizeof(*target));
    memset(program_record, 0, sizeof(*program_record));
    memset(operation, 0, sizeof(*operation));
    workload->targets = target;
    workload->target_count = 1;
    workload->programs = program_record;
    workload->program_count = 1;
    workload->operations = operation;
    workload->operation_count = 1;
    operation->kind = EU4_OP_DRAW;
    Eu4DrawOperation *draw = &operation->value.draw;
    draw->draw = observation->draw;
    GLint program = 0;
    if (status == EU4_OK) {
        glGetIntegerv(GL_CURRENT_PROGRAM, &program);
        if (program == 0) {
            status = unsupported(reason, reason_size, "no_program");
        }
    }
    if (status == EU4_OK) {
        observation->native_program[phase] = (uint32_t)program;
        status = collect_program(observation, program_record, (GLuint)program,
                                 reason, reason_size);
    }
    if (status == EU4_OK) {
        GLint attributes = 0, uniforms = 0;
        glGetProgramiv((GLuint)program, GL_ACTIVE_ATTRIBUTES, &attributes);
        glGetProgramiv((GLuint)program, GL_ACTIVE_UNIFORMS, &uniforms);
        observation->active_attributes[phase] = attributes;
        observation->active_uniforms[phase] = uniforms;
        status = collect_interface(observation, (GLuint)program, phase, uniforms,
                                   reason, reason_size);
    }
    if (status == EU4_OK) status = admit_readback(observation, reason, reason_size);
    if (status == EU4_OK) status = collect_continuity(observation, phase, reason, reason_size);
    if (status == EU4_OK) {
        status = fill_target(observation, target, phase, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = eu4_gl_observe_raster_state(&draw->state, reason, reason_size);
    }
    if (status == EU4_OK && observation->scope == EU4_GL_SCOPE_CAPTURE)
        status = admit_capture_raster(reason, reason_size);
    if (status == EU4_OK) {
        GLint attributes = observation->active_attributes[phase];
        GLint uniforms = observation->active_uniforms[phase];
        if (attributes < 1) {
            status = unsupported(reason, reason_size, "no_vertex_attributes");
        } else {
            status = collect_buffers_and_attributes(observation, workload, draw,
                                                    (GLuint)program, phase,
                                                    attributes, reason,
                                                    reason_size);
        }
        if (status == EU4_OK) {
            status = collect_uniforms(
                observation, workload, draw, phase,
                uniforms < 0 ? 0 : uniforms,
                observation->continuity[phase].attachment_name, reason,
                reason_size);
        }
    }
    return finish_phase(status, observation, phase, reason, reason_size);
}

Eu4Status eu4_gl_observe_before(Eu4GlObservation *observation,
                                const Eu4Draw *draw, char *reason,
                                size_t reason_size) {
    if (observation == NULL || draw == NULL) {
        return invalid(reason, reason_size, "no_observation_or_draw");
    }
    observation->draw = *draw;
    return observe_state(observation, 0, reason, reason_size);
}

Eu4Status eu4_gl_observe_present(Eu4GlObservation *observation, char *reason, size_t size) {
    Eu4Status status = begin_phase(observation, 0, reason, size);
    if (status == EU4_OK && query_int(GL_DRAW_FRAMEBUFFER_BINDING) != 0)
        status = unsupported(reason, size, "presentation_drawable_not_bound");
    if (status == EU4_OK) status = admit_readback(observation, reason, size);
    if (status == EU4_OK) status = collect_continuity(observation, 0, reason, size);
    return finish_phase(status, observation, 0, reason, size);
}

/* Read an initial colour seed only when the target is unknown, single-sample
 * seedable, and not fully overwritten by the current clear or blit. */
static Eu4Status seed_target_if_needed(Eu4GlObservation *observation,
                                       const Eu4GlContinuity *witness,
                                       bool full_color, Eu4Target *out,
                                       char *reason, size_t reason_size) {
    Eu4Status status = EU4_OK;
    bool known = observation->known_attachment &&
        observation->known_attachment(observation->attachment_owner, witness);
    if (!known && !full_color && target_allows_seed_readback(witness)) {
        status = read_attachment_buffer(
            observation, 0, GL_DRAW_FRAMEBUFFER, witness->draw_framebuffer,
            (GLenum)witness->draw_buffer, witness->width, witness->height,
            witness->samples, reason, reason_size);
    }
    if (status == EU4_OK) {
        status = fill_target_from_witness(
            witness, (Eu4Bytes){observation->image[0], observation->image_bytes[0]},
            out);
    }
    return status;
}

Eu4Status eu4_gl_observe_clear(Eu4GlObservation *observation, uint32_t mask,
                              char *reason, size_t reason_size) {
    Eu4Status status = begin_phase(observation, 0, reason, reason_size);
    if (status != EU4_OK) return status;
    status = admit_readback(observation, reason, reason_size);
    if (status == EU4_OK) {
        observation->operation[0].kind = EU4_OP_CLEAR;
        Eu4Clear *clear = &observation->operation[0].value.clear;
        clear->mask = mask;
        glGetFloatv(GL_COLOR_CLEAR_VALUE, clear->color);
        glGetDoublev(GL_DEPTH_CLEAR_VALUE, &clear->depth);
        glGetIntegerv(GL_STENCIL_CLEAR_VALUE, &clear->stencil);
        status = eu4_gl_observe_raster_state(&clear->state, reason, reason_size);
        if (status == EU4_OK &&
            (mask == 0 || (mask & ~(EU4_CLEAR_COLOR | EU4_CLEAR_DEPTH |
                                    EU4_CLEAR_STENCIL)) != 0)) {
            status = unsupported(reason, reason_size, "clear_mask_unsupported");
        }
    }
    /* First inspect attachment geometry without readback so a witnessed full
       clear never reads a redundant or invalid initial colour seed. */
    if (status == EU4_OK) {
        bool saved_skip = observation->skip_pre_image;
        observation->skip_pre_image = true;
        status = collect_continuity(observation, 0, reason, reason_size);
        observation->skip_pre_image = saved_skip;
        if (status == EU4_OK) {
            status = fill_target(observation, &observation->target[0], 0, reason, reason_size);
        }
        if (status == EU4_OK) {
            uint32_t established = eu4_gfx_effective_clear_aspects(
                &observation->target[0], &observation->operation[0].value.clear);
            status = seed_target_if_needed(
                observation, &observation->continuity[0],
                (established & EU4_ASPECT_COLOR) != 0,
                &observation->target[0], reason, reason_size);
        }
    }
    return finish_phase(status, observation, 0, reason, reason_size);
}

Eu4Status eu4_gl_observe_copy(Eu4GlObservation *observation, uint32_t target,
                              int32_t level, int32_t dx, int32_t dy,
                              int32_t x, int32_t y, int32_t width,
                              int32_t height, char *reason, size_t reason_size) {
    Eu4Status status = begin_phase(observation, 0, reason, reason_size);
    if (status != EU4_OK) return status;
    if (target != GL_TEXTURE_2D || level < 0 || width <= 0 || height <= 0 ||
        x < 0 || y < 0 || dx < 0 || dy < 0) {
        return finish_phase(unsupported(reason, reason_size, "copy_parameters_unsupported"),
                            observation, 0, reason, reason_size);
    }
    GLint read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
    GLint read_buf = query_int(GL_READ_BUFFER);
    status = collect_fbo_witness(observation, 0, GL_READ_FRAMEBUFFER, read_fbo,
                                 read_buf, &observation->continuity[0], false,
                                 reason, reason_size);
    if (status == EU4_OK) {
        status = fill_target_from_witness(&observation->continuity[0],
                                          (Eu4Bytes){NULL, 0},
                                          &observation->target[0]);
    }
    if (status == EU4_OK &&
        ((int64_t)x + width > observation->continuity[0].width ||
         (int64_t)y + height > observation->continuity[0].height)) {
        status = unsupported(reason, reason_size, "copy_source_region_out_of_bounds");
    }
    GLint dst_tex = query_int(GL_TEXTURE_BINDING_2D);
    if (status == EU4_OK && dst_tex <= 0) {
        status = unsupported(reason, reason_size, "copy_destination_unbound");
    }
    if (status == EU4_OK && read_fbo != 0 &&
        observation->continuity[0].attachment_type == GL_TEXTURE &&
        observation->continuity[0].attachment_name == (uint32_t)dst_tex) {
        status = unsupported(reason, reason_size, "copy_self_feedback");
    }
    if (status == EU4_OK) {
        observation->copy_dest_native_texture = (uint32_t)dst_tex;
        GLint dst_w = 0, dst_h = 0, dst_fmt = 0;
        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_WIDTH, &dst_w);
        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_HEIGHT, &dst_h);
        glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_INTERNAL_FORMAT, &dst_fmt);
        if (dst_w <= 0 || dst_h <= 0 || (int64_t)dx + width > dst_w ||
            (int64_t)dy + height > dst_h ||
            eu4_gfx_compressed_format((uint32_t)dst_fmt) ||
            !capture_texture_format((uint32_t)dst_fmt, (uint32_t)dst_w, (uint32_t)dst_h)) {
            status = unsupported(reason, reason_size, "copy_destination_unsupported");
        } else {
            Eu4GlContinuity *dst = &observation->dst_continuity[0];
            memset(dst, 0, sizeof(*dst));
            dst->context = observation->context;
            dst->attachment_type = GL_TEXTURE;
            dst->attachment_level = level;
            dst->attachment_name = (uint32_t)dst_tex;
            dst->internal_format = dst_fmt;
            dst->width = dst_w;
            dst->height = dst_h;
            dst->samples = 0;
            observation->copy_dst_present = true;
            GLint base = 0, max_l = 0, gen_mip = 0;
            glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, &base);
            glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, &max_l);
            glGetTexParameteriv(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, &gen_mip);
            if (gen_mip != 0) {
                status = unsupported(reason, reason_size,
                                     "copy_destination_generate_mipmap_unsupported");
            } else if ((observation->target_texture &&
                 observation->target_texture(observation->attachment_owner, (uint32_t)dst_tex)) ||
                (observation->reuse_texture &&
                 observation->reuse_texture(observation->attachment_owner, (uint32_t)dst_tex,
                                            GL_TEXTURE_2D, base, max_l, GL_NEAREST))) {
                observation->copy_dest_reused = true;
                observation->copy_dest_texture.target = GL_TEXTURE_2D;
                observation->copy_dest_texture.base_level = base;
                observation->copy_dest_texture.max_level = max_l;
                observation->copy_dest_texture.level_count = 0;
            } else {
                status = texture_content(observation, 0, GL_TEXTURE_2D, GL_NEAREST,
                                         &observation->copy_dest_texture, reason,
                                         reason_size);
            }
        }
    }
    if (status == EU4_OK) {
        observation->operation[0].kind = EU4_OP_TRANSFER;
        Eu4Transfer *transfer = &observation->operation[0].value.transfer;
        memset(transfer, 0, sizeof(*transfer));
        transfer->dst_is_texture = true;
        transfer->destination_target = EU4_NO_TARGET;
        transfer->destination_texture = EU4_NO_TEXTURE_INDEX;
        transfer->destination_level = level;
        transfer->src_rect[0] = x;
        transfer->src_rect[1] = y;
        transfer->src_rect[2] = x + width;
        transfer->src_rect[3] = y + height;
        transfer->dst_rect[0] = dx;
        transfer->dst_rect[1] = dy;
        transfer->dst_rect[2] = dx + width;
        transfer->dst_rect[3] = dy + height;
        transfer->mask = EU4_CLEAR_COLOR;
        transfer->filter = GL_NEAREST;
    }
    return finish_phase(status, observation, 0, reason, reason_size);
}

Eu4Status eu4_gl_observe_blit(Eu4GlObservation *observation,
                              int32_t sx0, int32_t sy0, int32_t sx1, int32_t sy1,
                              int32_t dx0, int32_t dy0, int32_t dx1, int32_t dy1,
                              uint32_t mask, uint32_t filter, char *reason,
                              size_t reason_size) {
    Eu4Status status = begin_phase(observation, 0, reason, reason_size);
    if (status != EU4_OK) return status;
    GLint read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
    GLint draw_fbo = query_int(GL_DRAW_FRAMEBUFFER_BINDING);
    GLint read_buf = query_int(GL_READ_BUFFER);
    GLint draw_buf = query_int(GL_DRAW_BUFFER0);
    if (read_fbo == draw_fbo) {
        return finish_phase(unsupported(reason, reason_size, "blit_self_feedback"),
                            observation, 0, reason, reason_size);
    }
    status = collect_fbo_witness(observation, 0, GL_READ_FRAMEBUFFER, read_fbo,
                                 read_buf, &observation->continuity[0], false,
                                 reason, reason_size);
    if (status == EU4_OK) {
        status = fill_target_from_witness(&observation->continuity[0],
                                          (Eu4Bytes){NULL, 0},
                                          &observation->target[0]);
    }
    bool scissor = query_enabled(GL_SCISSOR_TEST);
    int32_t scissor_box[4] = {0};
    glGetIntegerv(GL_SCISSOR_BOX, scissor_box);
    bool srgb = query_enabled(GL_FRAMEBUFFER_SRGB);
    if (status == EU4_OK) {
        bool saved_skip = observation->skip_pre_image;
        observation->skip_pre_image = true;
        status = collect_fbo_witness(observation, 0, GL_DRAW_FRAMEBUFFER, draw_fbo,
                                     draw_buf, &observation->dst_continuity[0], false,
                                     reason, reason_size);
        observation->skip_pre_image = saved_skip;
        if (status == EU4_OK) {
            observation->dst_continuity_present[0] = true;
            const int32_t dst_rect[4] = {dx0, dy0, dx1, dy1};
            bool full = (mask & EU4_CLEAR_COLOR) != 0 &&
                eu4_gfx_transfer_covers_extent(
                    dst_rect, scissor, scissor_box,
                    (uint32_t)observation->dst_continuity[0].width,
                    (uint32_t)observation->dst_continuity[0].height);
            status = seed_target_if_needed(
                observation, &observation->dst_continuity[0], full,
                &observation->dst_target[0], reason, reason_size);
        }
    }
    if (status == EU4_OK) {
        observation->operation[0].kind = EU4_OP_TRANSFER;
        Eu4Transfer *transfer = &observation->operation[0].value.transfer;
        memset(transfer, 0, sizeof(*transfer));
        transfer->dst_is_texture = false;
        transfer->destination_target = EU4_NO_TARGET;
        transfer->destination_texture = EU4_NO_TEXTURE_INDEX;
        transfer->src_rect[0] = sx0; transfer->src_rect[1] = sy0;
        transfer->src_rect[2] = sx1; transfer->src_rect[3] = sy1;
        transfer->dst_rect[0] = dx0; transfer->dst_rect[1] = dy0;
        transfer->dst_rect[2] = dx1; transfer->dst_rect[3] = dy1;
        transfer->mask = mask;
        transfer->filter = filter;
        transfer->scissor = scissor;
        memcpy(transfer->scissor_box, scissor_box, sizeof(scissor_box));
        transfer->framebuffer_srgb = srgb;
    }
    return finish_phase(status, observation, 0, reason, reason_size);
}

Eu4Status eu4_gl_observe_transfer_witness(Eu4GlObservation *observation,
                                          uint32_t destination_target,
                                          int destination_level,
                                          bool destination_overwritten,
                                          Eu4GlTransferWitness *witness,
                                          char *reason, size_t size) {
    if (observation == NULL || witness == NULL) {
        return invalid(reason, size, "transfer witness inputs are missing");
    }
    memset(witness, 0, sizeof(*witness));
    witness->destination_before = observation->continuity[0];
    Eu4GlContinuity *source = &witness->source;
    GLint read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
    GLint read_buf = query_int(GL_READ_BUFFER);
    Eu4Status status = collect_fbo_witness(observation, 0, GL_READ_FRAMEBUFFER,
                                           read_fbo, read_buf, source, false,
                                           reason, size);
    if (status != EU4_OK) return status;
    if (source->width <= 0 || source->height <= 0 ||
        source->width > EU4_GL_MAX_EXTENT || source->height > EU4_GL_MAX_EXTENT) {
        return unsupported(reason, size, "transfer source extent is unsupported");
    }
    uint8_t *pixels = NULL;
    status = read_attachment_image(observation, GL_READ_FRAMEBUFFER, read_fbo,
                                   read_buf, source->width, source->height,
                                   source->samples, &pixels, reason, size);
    if (status != EU4_OK) return status;
    if (!eu4_sha256_image(pixels, (size_t)source->width * source->height * 4u,
                          (uint32_t)source->width, (uint32_t)source->height,
                          true, true, witness->source_sha256)) {
        return execution(reason, size, "transfer source digest failed");
    }

    const Eu4GlContinuity *destination = &witness->destination_before;
    const bool known_destination = destination->width > 0 && destination->height > 0;
    const bool fully_overwritten = destination_overwritten;
    // An allocating transfer has no previous contents to read, and a fully
    // overwritten destination makes the previous contents inconsequential.
    if (!known_destination || fully_overwritten) {
        witness->present = true;
        return EU4_OK;
    }
    if (destination->width > EU4_GL_MAX_EXTENT ||
        destination->height > EU4_GL_MAX_EXTENT) {
        return unsupported(reason, size, "transfer destination extent is unsupported");
    }
    size_t bytes = (size_t)destination->width * destination->height * 4u;
    if (bytes == 0 || bytes > EU4_GL_MAX_IMAGE_BYTES) {
        return unsupported(reason, size, "transfer destination extent is unsupported");
    }
    if (destination_target == 0) {
        status = read_attachment_image(observation, GL_DRAW_FRAMEBUFFER,
                                       destination->draw_framebuffer,
                                       destination->draw_buffer,
                                       destination->width, destination->height,
                                       destination->samples, &pixels, reason, size);
    } else if (destination_target == GL_TEXTURE_2D && destination_level >= 0) {
        pixels = take(observation, bytes);
        if (pixels == NULL) return execution(reason, size, "out_of_memory");
        if (read_bound_texture(destination_target, destination_level, pixels) != GL_NO_ERROR)
            return execution(reason, size, "transfer destination readback failed");
        status = EU4_OK;
    } else {
        return unsupported(reason, size, "transfer destination readback unsupported");
    }
    if (status != EU4_OK) return status;
    if (!eu4_sha256_image(pixels, bytes, (uint32_t)destination->width,
                          (uint32_t)destination->height, true, true,
                          witness->destination_before_sha256)) {
        return execution(reason, size, "transfer destination digest failed");
    }
    witness->present = true;
    return EU4_OK;
}

Eu4Status eu4_gl_observe_destination(Eu4GlObservation *observation, int phase,
                                          uint32_t target, int level,
                                          char *reason, size_t size) {
    Eu4Status status = begin_phase(observation, phase, reason, size);
    if (status != EU4_OK) return status;
    Eu4GlContinuity *dst = &observation->continuity[phase];
    if (target == 0) {
        status = collect_fbo_witness(observation, phase, GL_DRAW_FRAMEBUFFER,
                                      query_int(GL_DRAW_FRAMEBUFFER_BINDING),
                                      query_int(GL_DRAW_BUFFER0), dst, false, reason, size);
    } else if (target != GL_TEXTURE_2D || level < 0 ||
               !(dst->attachment_name = query_int(GL_TEXTURE_BINDING_2D))) {
        status = unsupported(reason, size, "copy_destination_not_bound_2d");
    } else {
        dst->context = observation->context;
        dst->attachment_type = GL_TEXTURE;
        dst->attachment_level = level;
        glGetTexLevelParameteriv(target, level, GL_TEXTURE_WIDTH, &dst->width);
        glGetTexLevelParameteriv(target, level, GL_TEXTURE_HEIGHT, &dst->height);
        glGetTexLevelParameteriv(target, level, GL_TEXTURE_INTERNAL_FORMAT, &dst->internal_format);
    }
    if (status == EU4_OK && phase == 1) {
        // Normalized 8-bit color only. Resolving a multisample destination
        // would hide its actual sample contents.
        if (dst->samples > 1 || (dst->internal_format != GL_RGBA8 &&
            dst->internal_format != GL_RGB8 && dst->internal_format != GL_SRGB8_ALPHA8) ||
            dst->width <= 0 || dst->height <= 0 ||
            dst->width > EU4_GL_MAX_EXTENT || dst->height > EU4_GL_MAX_EXTENT ||
            (size_t)dst->width * (size_t)dst->height * 4u > EU4_GL_MAX_IMAGE_BYTES)
            status = unsupported(reason, size, "destination_not_single_sample_8_bit_color");
        if (status == EU4_OK) status = admit_readback(observation, reason, size);
        if (status == EU4_OK && target == 0) {
            status = read_attachment_buffer(observation, phase, GL_DRAW_FRAMEBUFFER,
                dst->draw_framebuffer, dst->draw_buffer, dst->width, dst->height,
                dst->samples, reason, size);
        } else if (status == EU4_OK) {
            size_t bytes = (size_t)dst->width * (size_t)dst->height * 4u;
            uint8_t *image = take(observation, bytes);
            if (!image) status = execution(reason, size, "out_of_memory");
            else if (read_bound_texture(target, level, image) != GL_NO_ERROR)
                status = execution(reason, size, "texture_readback_failed");
            else {
                observation->image[phase] = image;
                observation->image_bytes[phase] = bytes;
            }
        }
    }
    return finish_phase(status, observation, phase, reason, size);
}

Eu4Status eu4_gl_observe_after(Eu4GlObservation *observation, char *reason,
                               size_t reason_size) {
    if (observation == NULL || !observation->state_present[0]) {
        return invalid(reason, reason_size, "no_before_observation");
    }
    return observe_state(observation, 1, reason, reason_size);
}

Eu4Status eu4_gl_observe_continuity(Eu4GlObservation *observation, char *reason,
                                    size_t reason_size) {
    if (observation == NULL || !observation->state_present[0]) {
        return invalid(reason, reason_size, "no_before_observation");
    }
    Eu4Status status = begin_phase(observation, 1, reason, reason_size);
    if (status != EU4_OK) return status;
    if (observation->operation[0].kind == EU4_OP_TRANSFER) {
        GLint read_fbo = query_int(GL_READ_FRAMEBUFFER_BINDING);
        GLint read_buf = query_int(GL_READ_BUFFER);
        status = collect_fbo_witness(observation, 1, GL_READ_FRAMEBUFFER, read_fbo,
                                     read_buf, &observation->continuity[1], false,
                                     reason, reason_size);
        if (status == EU4_OK && observation->dst_continuity_present[0] &&
            !observation->operation[0].value.transfer.dst_is_texture) {
            GLint draw_fbo = query_int(GL_DRAW_FRAMEBUFFER_BINDING);
            GLint draw_buf = query_int(GL_DRAW_BUFFER0);
            status = collect_fbo_witness(observation, 1, GL_DRAW_FRAMEBUFFER, draw_fbo,
                                         draw_buf, &observation->dst_continuity[1],
                                         !observation->skip_post_image, reason,
                                         reason_size);
            if (status == EU4_OK) observation->dst_continuity_present[1] = true;
        }
    } else {
        status = collect_continuity(observation, 1, reason, reason_size);
    }
    Eu4Status final = drain_errors(status, reason, reason_size);
    if (final == EU4_OK) observation->continuity_present[1] = true;
    return final;
}

Eu4Status eu4_gl_read_before(Eu4GlObservation *observation, char *reason,
                             size_t reason_size) {
    if (!observation || !observation->state_present[0])
        return invalid(reason, reason_size, "no_before_observation");
    if (observation->image[0]) return EU4_OK;
    const Eu4GlContinuity *witness = &observation->continuity[0];
    return read_attachment_buffer(observation, 0, GL_DRAW_FRAMEBUFFER,
        witness->draw_framebuffer, (GLenum)witness->draw_buffer, witness->width,
        witness->height, witness->samples, reason, reason_size);
}

void eu4_gl_observation_release(Eu4GlObservation *observation) {
    if (observation == NULL) return;
    for (size_t i = 0; i < observation->allocation_count; i++) {
        free(observation->allocations[i]);
    }
    free(observation->allocations);
    memset(observation, 0, sizeof(*observation));
}

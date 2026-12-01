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
#include <stdarg.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "capture/gl_observation.h"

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

#define EU4_GL_MAX_EXTENT 8192
#define EU4_GL_MAX_IMAGE_BYTES (128u * 1024u * 1024u)
#define EU4_GL_MAX_SOURCE_BYTES (4u * 1024u * 1024u)
#define EU4_GL_MAX_BUFFER_BYTES (64u * 1024u * 1024u)
#define EU4_GL_MAX_COMPONENTS 16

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

static Eu4Status check_gl_error(const char *phase, char *reason,
                                size_t reason_size) {
    GLenum error = glGetError();
    if (error != GL_NO_ERROR) {
        return execution(reason, reason_size, "%s_gl_error 0x%x", phase,
                         (unsigned)error);
    }
    return EU4_OK;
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

/* The pack state and read buffer this readback changes are restored on every
 * path, and the restoration is error-checked. */
static Eu4Status read_attachment(Eu4GlObservation *observation, int phase,
                                 int width, int height, char *reason,
                                 size_t reason_size) {
    GLint pack[6] = {0};
    const GLenum keys[6] = {
        GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH, GL_PACK_SKIP_PIXELS,
        GL_PACK_SKIP_ROWS, GL_PACK_SWAP_BYTES, GL_PIXEL_PACK_BUFFER_BINDING,
    };
    for (size_t i = 0; i < 6; i++) glGetIntegerv(keys[i], &pack[i]);
    size_t bytes = (size_t)width * (size_t)height * 4u;
    if (bytes == 0 || bytes > EU4_GL_MAX_IMAGE_BYTES) {
        for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], pack[i]);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack[5]);
        return unsupported(reason, reason_size, "attachment_extent_unsupported");
    }
    uint8_t *image = take(observation, bytes);
    if (image == NULL) {
        for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], pack[i]);
        glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack[5]);
        return execution(reason, reason_size, "out_of_memory");
    }
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], i == 0 ? 1 : 0);
    glReadBuffer((GLenum)observation->continuity[phase].draw_buffer);
    glReadPixels(0, 0, width, height, GL_BGRA, GL_UNSIGNED_BYTE, image);
    GLenum readback = glGetError();
    glReadBuffer((GLenum)observation->continuity[phase].read_buffer);
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], pack[i]);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack[5]);
    if (readback != GL_NO_ERROR) {
        return execution(reason, reason_size, "readback_failed");
    }
    observation->image[phase] = image;
    observation->image_bytes[phase] = bytes;
    observation->image_present[phase] = true;
    return check_gl_error("readback_restore", reason, reason_size);
}

/* One attachment witness, used by both the input-state and continuity scopes. */
static Eu4Status collect_continuity(Eu4GlObservation *observation, int phase,
                                    char *reason, size_t reason_size) {
    Eu4GlContinuity *witness = &observation->continuity[phase];
    memset(witness, 0, sizeof(*witness));
    witness->context = observation->context;
    GLint draw_framebuffer = 0, read_framebuffer = 0;
    glGetIntegerv(GL_DRAW_FRAMEBUFFER_BINDING, &draw_framebuffer);
    glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &read_framebuffer);
    glGetIntegerv(GL_DRAW_BUFFER, &witness->draw_buffer);
    glGetIntegerv(GL_READ_BUFFER, &witness->read_buffer);
    witness->draw_framebuffer = draw_framebuffer;
    witness->read_framebuffer = read_framebuffer;
    if (draw_framebuffer != read_framebuffer) {
        return unsupported(reason, reason_size, "read_framebuffer_differs");
    }
    /* Exactly one enabled draw buffer. GL_DRAW_BUFFER alone reports only the
     * first selection, so every supported slot is checked. */
    GLint draw_buffers = 1;
    glGetIntegerv(GL_MAX_DRAW_BUFFERS, &draw_buffers);
    if (draw_buffers < 1) draw_buffers = 1;
    if (draw_buffers > 16) draw_buffers = 16;
    for (GLint i = 0; i < draw_buffers; i++) {
        GLint selection = 0;
        glGetIntegerv(GL_DRAW_BUFFER0 + i, &selection);
        if (i == 0) {
            witness->draw_buffer = selection;
        } else if (selection != GL_NONE) {
            return unsupported(reason, reason_size, "multiple_draw_buffers");
        }
    }
    if (witness->draw_buffer != GL_COLOR_ATTACHMENT0) {
        return unsupported(reason, reason_size, "draw_buffer_unsupported 0x%x",
                           (unsigned)witness->draw_buffer);
    }
    witness->framebuffer_status = glCheckFramebufferStatus(GL_DRAW_FRAMEBUFFER);
    if (witness->framebuffer_status != GL_FRAMEBUFFER_COMPLETE) {
        return unsupported(reason, reason_size, "framebuffer_incomplete 0x%x",
                           (unsigned)witness->framebuffer_status);
    }
    GLint type = 0, level = -1, name = 0;
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                          GL_COLOR_ATTACHMENT0,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &type);
    if (type != GL_TEXTURE) {
        return unsupported(reason, reason_size, "attachment_not_texture 0x%x",
                           (unsigned)type);
    }
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                          GL_COLOR_ATTACHMENT0,
                                          GL_FRAMEBUFFER_ATTACHMENT_TEXTURE_LEVEL,
                                          &level);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                          GL_COLOR_ATTACHMENT0,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_NAME,
                                          &name);
    witness->attachment_type = type;
    witness->attachment_level = level;
    witness->attachment_name = (uint32_t)name;
    GLint previous_texture = 0;
    glGetIntegerv(GL_TEXTURE_BINDING_2D, &previous_texture);
    glBindTexture(GL_TEXTURE_2D, (GLuint)name);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_INTERNAL_FORMAT,
                             &witness->internal_format);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_WIDTH,
                             &witness->width);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, level, GL_TEXTURE_HEIGHT,
                             &witness->height);
    glBindTexture(GL_TEXTURE_2D, (GLuint)previous_texture);
    if (witness->width <= 0 || witness->height <= 0 ||
        witness->width > EU4_GL_MAX_EXTENT || witness->height > EU4_GL_MAX_EXTENT) {
        return unsupported(reason, reason_size, "attachment_extent_unsupported");
    }
    glGetIntegerv(GL_SAMPLES, &witness->samples);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_DEPTH_ATTACHMENT,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &witness->depth_type);
    glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER, GL_STENCIL_ATTACHMENT,
                                          GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE,
                                          &witness->stencil_type);
    Eu4Status status = read_attachment(observation, phase, witness->width,
                                       witness->height, reason, reason_size);
    if (status != EU4_OK) return status;
    observation->continuity_present[phase] = true;
    return check_gl_error("continuity", reason, reason_size);
}

static Eu4Status collect_program(Eu4GlObservation *observation,
                                 Eu4Workload *workload, GLuint program,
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
            workload->program.vertex = (Eu4Bytes){source, (size_t)length};
        } else {
            workload->program.fragment = (Eu4Bytes){source, (size_t)length};
        }
    }
    if (workload->program.vertex.data == NULL ||
        workload->program.fragment.data == NULL) {
        return unsupported(reason, reason_size, "shader_stages_incomplete");
    }
    eu4_workload_set_shader_identities(&workload->program);
    return EU4_OK;
}

static Eu4Status collect_raster_state(Eu4Workload *workload, char *reason,
                                      size_t reason_size) {
    Eu4State *state = &workload->state;
    GLboolean mask[4] = {0};
    GLint values[16] = {0};
    GLfloat floats[2] = {0};
    state->blend = glIsEnabled(GL_BLEND) == GL_TRUE;
    glGetIntegerv(GL_BLEND_SRC_RGB, &values[0]);
    glGetIntegerv(GL_BLEND_DST_RGB, &values[1]);
    glGetIntegerv(GL_BLEND_SRC_ALPHA, &values[2]);
    glGetIntegerv(GL_BLEND_DST_ALPHA, &values[3]);
    glGetIntegerv(GL_BLEND_EQUATION_RGB, &values[4]);
    glGetIntegerv(GL_BLEND_EQUATION_ALPHA, &values[5]);
    state->blend_src_rgb = (uint32_t)values[0];
    state->blend_dst_rgb = (uint32_t)values[1];
    state->blend_src_alpha = (uint32_t)values[2];
    state->blend_dst_alpha = (uint32_t)values[3];
    state->blend_eq_rgb = (uint32_t)values[4];
    state->blend_eq_alpha = (uint32_t)values[5];
    glGetBooleanv(GL_COLOR_WRITEMASK, mask);
    for (size_t i = 0; i < 4; i++) state->color_mask[i] = mask[i] ? 1 : 0;
    state->depth_test = glIsEnabled(GL_DEPTH_TEST) == GL_TRUE;
    glGetIntegerv(GL_DEPTH_FUNC, &values[0]);
    state->depth_func = (uint32_t)values[0];
    GLboolean depth_write = GL_FALSE;
    glGetBooleanv(GL_DEPTH_WRITEMASK, &depth_write);
    state->depth_write = depth_write == GL_TRUE;
    glGetFloatv(GL_DEPTH_RANGE, floats);
    state->depth_range[0] = floats[0];
    state->depth_range[1] = floats[1];
    state->stencil_test = glIsEnabled(GL_STENCIL_TEST) == GL_TRUE;
    glGetIntegerv(GL_STENCIL_FUNC, &values[0]);
    glGetIntegerv(GL_STENCIL_REF, &values[1]);
    glGetIntegerv(GL_STENCIL_VALUE_MASK, &values[2]);
    glGetIntegerv(GL_STENCIL_FAIL, &values[3]);
    glGetIntegerv(GL_STENCIL_PASS_DEPTH_FAIL, &values[4]);
    glGetIntegerv(GL_STENCIL_PASS_DEPTH_PASS, &values[5]);
    glGetIntegerv(GL_STENCIL_WRITEMASK, &values[6]);
    state->stencil_func = (uint32_t)values[0];
    state->stencil_ref = values[1];
    state->stencil_value_mask = (uint32_t)values[2];
    state->stencil_fail = (uint32_t)values[3];
    state->stencil_zfail = (uint32_t)values[4];
    state->stencil_zpass = (uint32_t)values[5];
    state->stencil_write_mask = (uint32_t)values[6];
    state->cull = glIsEnabled(GL_CULL_FACE) == GL_TRUE;
    glGetIntegerv(GL_CULL_FACE_MODE, &values[0]);
    glGetIntegerv(GL_FRONT_FACE, &values[1]);
    state->cull_mode = (uint32_t)values[0];
    state->front_face = (uint32_t)values[1];
    GLint polygon[2] = {0};
    glGetIntegerv(GL_POLYGON_MODE, polygon);
    state->polygon_mode_front = (uint32_t)polygon[0];
    state->polygon_mode_back = (uint32_t)polygon[1];
    state->polygon_offset_fill = glIsEnabled(GL_POLYGON_OFFSET_FILL) == GL_TRUE;
    glGetFloatv(GL_POLYGON_OFFSET_FACTOR, floats);
    state->polygon_offset_factor = floats[0];
    glGetFloatv(GL_POLYGON_OFFSET_UNITS, floats);
    state->polygon_offset_units = floats[0];
    state->alpha_test = glIsEnabled(GL_ALPHA_TEST) == GL_TRUE;
    glGetIntegerv(GL_ALPHA_TEST_FUNC, &values[0]);
    state->alpha_func = (uint32_t)values[0];
    glGetFloatv(GL_ALPHA_TEST_REF, floats);
    state->alpha_ref = floats[0];
    state->scissor = glIsEnabled(GL_SCISSOR_TEST) == GL_TRUE;
    glGetIntegerv(GL_SCISSOR_BOX, state->scissor_box);
    glGetIntegerv(GL_VIEWPORT, state->viewport);
    state->dither = glIsEnabled(GL_DITHER) == GL_TRUE;
    state->multisample = glIsEnabled(GL_MULTISAMPLE) == GL_TRUE;
    state->framebuffer_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) == GL_TRUE;
    state->logic_op = glIsEnabled(GL_COLOR_LOGIC_OP) == GL_TRUE;
    glGetIntegerv(GL_LOGIC_OP_MODE, &values[0]);
    state->logic_mode = (uint32_t)values[0];
    state->gl_captured = true;
    return check_gl_error("raster_state", reason, reason_size);
}

typedef struct {
    GLuint name;
    uint32_t index;
} BufferName;

static Eu4Status collect_buffers_and_attributes(Eu4GlObservation *observation,
                                                Eu4Workload *workload,
                                                uint32_t program,
                                                GLint count, char *reason,
                                                size_t reason_size) {
    workload->attribute_count = (size_t)count;
    workload->attributes = take(observation, (size_t)count * sizeof(Eu4Attribute));
    workload->buffers = take(observation, (size_t)count * sizeof(Eu4Buffer));
    BufferName *names = take(observation, (size_t)count * sizeof(BufferName));
    if (workload->attributes == NULL || workload->buffers == NULL || names == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    const char *extensions = (const char *)glGetString(GL_EXTENSIONS);
    bool instanced = extension_supported(extensions, "GL_ARB_instanced_arrays");
    GLint previous_buffer = 0;
    glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &previous_buffer);
    Eu4Status status = EU4_OK;
    for (GLint i = 0; i < count && status == EU4_OK; i++) {
        Eu4Attribute *attribute = &workload->attributes[i];
        GLint location = -1, components = 0, gl_type = 0, stride = 0;
        GLint normalized = 0, enabled = 0, binding = 0, divisor = 0;
        GLsizei length = 0;
        glGetActiveAttrib(program, (GLuint)i, EU4_NAME_CAP, &length, NULL, NULL,
                          attribute->name);
        if (length < 0 || length >= EU4_NAME_CAP) {
            status = unsupported(reason, reason_size, "attribute_name_unsupported");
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
            status = unsupported(reason, reason_size,
                                 "unobserved_constant_attribute %s",
                                 attribute->name);
            break;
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
        attribute->location = (uint32_t)location;
        attribute->enabled = true;
        attribute->normalized = normalized == GL_TRUE;
        attribute->integer = false; /* the supported legacy profile has no integer attributes */
        attribute->components = (uint32_t)components;
        attribute->gl_type = (uint32_t)gl_type;
        attribute->stride = stride;
        attribute->offset = (int32_t)(intptr_t)pointer;
        attribute->divisor = (uint32_t)divisor;
        if (binding == 0) {
            status = unsupported(reason, reason_size,
                                 "unsupported_attribute_source %s",
                                 attribute->name);
            break;
        }
        uint32_t buffer_index = EU4_NO_BUFFER;
        for (size_t j = 0; j < workload->buffer_count; j++) {
            if (names[j].name == (GLuint)binding) {
                buffer_index = names[j].index;
                break;
            }
        }
        if (buffer_index == EU4_NO_BUFFER) {
            glBindBuffer(GL_ARRAY_BUFFER, (GLuint)binding);
            GLint size = 0;
            glGetBufferParameteriv(GL_ARRAY_BUFFER, GL_BUFFER_SIZE, &size);
            if (size <= 0 || size > (GLint)EU4_GL_MAX_BUFFER_BYTES) {
                status = unsupported(reason, reason_size,
                                     "buffer_extent_unsupported %d", (int)size);
                break;
            }
            uint8_t *bytes = take(observation, (size_t)size);
            if (bytes == NULL) {
                status = execution(reason, reason_size, "out_of_memory");
                break;
            }
            glGetBufferSubData(GL_ARRAY_BUFFER, 0, size, bytes);
            buffer_index = (uint32_t)workload->buffer_count;
            names[buffer_index].name = (GLuint)binding;
            names[buffer_index].index = buffer_index;
            workload->buffers[buffer_index].bytes =
                (Eu4Bytes){bytes, (size_t)size};
            workload->buffer_count++;
        }
        attribute->buffer_index = buffer_index;
    }
    glBindBuffer(GL_ARRAY_BUFFER, (GLuint)previous_buffer);
    if (status != EU4_OK) return status;
    return check_gl_error("attribute_restore", reason, reason_size);
}

static uint32_t uniform_shape(GLenum type, Eu4UniformScalar *scalar,
                              uint32_t *rows, uint32_t *columns) {
    *columns = 1;
    switch (type) {
        case GL_FLOAT: *scalar = EU4_UNIFORM_FLOAT; *rows = 1; return 1;
        case GL_FLOAT_VEC2: *scalar = EU4_UNIFORM_FLOAT; *rows = 2; return 1;
        case GL_FLOAT_VEC3: *scalar = EU4_UNIFORM_FLOAT; *rows = 3; return 1;
        case GL_FLOAT_VEC4: *scalar = EU4_UNIFORM_FLOAT; *rows = 4; return 1;
        case GL_INT: *scalar = EU4_UNIFORM_INT; *rows = 1; return 1;
        case GL_INT_VEC2: *scalar = EU4_UNIFORM_INT; *rows = 2; return 1;
        case GL_INT_VEC3: *scalar = EU4_UNIFORM_INT; *rows = 3; return 1;
        case GL_INT_VEC4: *scalar = EU4_UNIFORM_INT; *rows = 4; return 1;
        case GL_BOOL: *scalar = EU4_UNIFORM_BOOL; *rows = 1; return 1;
        case GL_BOOL_VEC2: *scalar = EU4_UNIFORM_BOOL; *rows = 2; return 1;
        case GL_BOOL_VEC3: *scalar = EU4_UNIFORM_BOOL; *rows = 3; return 1;
        case GL_BOOL_VEC4: *scalar = EU4_UNIFORM_BOOL; *rows = 4; return 1;
        case GL_FLOAT_MAT2: *scalar = EU4_UNIFORM_FLOAT; *rows = 2; *columns = 2; return 1;
        case GL_FLOAT_MAT3: *scalar = EU4_UNIFORM_FLOAT; *rows = 3; *columns = 3; return 1;
        case GL_FLOAT_MAT4: *scalar = EU4_UNIFORM_FLOAT; *rows = 4; *columns = 4; return 1;
        default: return 0;
    }
}

/* Effective sampling state and level-0 content for one texture unit. The
 * texture must stay selected on the unit until its content is read; the
 * readback uses tight packing and no pixel-pack buffer, and restores both. */
static Eu4Status sampler_state(Eu4GlObservation *observation, uint32_t unit,
                               Eu4SamplerState *sampler, Eu4Texture *texture,
                               Eu4TextureLevel *level, char *reason,
                               size_t reason_size) {
    GLint previous_active = 0;
    glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active);
    glActiveTexture(GL_TEXTURE0 + (GLenum)unit);
    GLint width = 0, height = 0, format = 0, base_level = 0, max_level = 0;
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_WIDTH, &width);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_HEIGHT, &height);
    glGetTexLevelParameteriv(GL_TEXTURE_2D, 0, GL_TEXTURE_INTERNAL_FORMAT, &format);
    glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_BASE_LEVEL, &base_level);
    glGetTexParameteriv(GL_TEXTURE_2D, GL_TEXTURE_MAX_LEVEL, &max_level);
    const GLenum params[10] = {
        GL_TEXTURE_MIN_FILTER, GL_TEXTURE_MAG_FILTER, GL_TEXTURE_WRAP_S,
        GL_TEXTURE_WRAP_T, GL_TEXTURE_WRAP_R, GL_TEXTURE_MIN_LOD,
        GL_TEXTURE_MAX_LOD, GL_TEXTURE_LOD_BIAS, GL_TEXTURE_COMPARE_MODE,
        GL_TEXTURE_COMPARE_FUNC,
    };
    GLfloat values[10] = {0};
    for (size_t i = 0; i < 10; i++) {
        glGetTexParameterfv(GL_TEXTURE_2D, params[i], &values[i]);
    }
    GLfloat anisotropy = 1.0f;
    if (extension_supported((const char *)glGetString(GL_EXTENSIONS),
                            "GL_EXT_texture_filter_anisotropic")) {
        glGetTexParameterfv(GL_TEXTURE_2D, GL_TEXTURE_MAX_ANISOTROPY_EXT,
                            &anisotropy);
    }
    Eu4Status status = EU4_OK;
    if (format != GL_RGBA8 || width <= 0 || height <= 0 ||
        width > EU4_GL_MAX_EXTENT || height > EU4_GL_MAX_EXTENT) {
        status = unsupported(reason, reason_size, "unsupported_texture_format %u",
                             unit);
        goto restore;
    }
    bool mipmapped = values[0] == GL_NEAREST_MIPMAP_NEAREST ||
                     values[0] == GL_LINEAR_MIPMAP_NEAREST ||
                     values[0] == GL_NEAREST_MIPMAP_LINEAR ||
                     values[0] == GL_LINEAR_MIPMAP_LINEAR;
    if (base_level != 0 || (mipmapped && max_level > 0)) {
        status = unsupported(reason, reason_size, "unsupported_texture_levels %u",
                             unit);
        goto restore;
    }
    size_t bytes = (size_t)width * (size_t)height * 4u;
    uint8_t *pixels = take(observation, bytes);
    if (pixels == NULL) {
        status = execution(reason, reason_size, "out_of_memory");
        goto restore;
    }
    GLint pack[5] = {0};
    const GLenum keys[5] = {
        GL_PACK_ALIGNMENT, GL_PACK_ROW_LENGTH, GL_PACK_SKIP_PIXELS,
        GL_PACK_SKIP_ROWS, GL_PACK_SWAP_BYTES,
    };
    for (size_t i = 0; i < 5; i++) glGetIntegerv(keys[i], &pack[i]);
    GLint pack_buffer = 0;
    glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &pack_buffer);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], i == 0 ? 1 : 0);
    glGetTexImage(GL_TEXTURE_2D, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    GLenum readback = glGetError();
    for (size_t i = 0; i < 5; i++) glPixelStorei(keys[i], pack[i]);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, (GLuint)pack_buffer);
    if (readback != GL_NO_ERROR) {
        status = execution(reason, reason_size, "texture_readback_failed");
        goto restore;
    }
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
    texture->target = GL_TEXTURE_2D;
    texture->base_level = base_level;
    texture->max_level = max_level;
    *level = (Eu4TextureLevel){
        .level = 0,
        .width = (uint32_t)width,
        .height = (uint32_t)height,
        .internal_format = GL_RGBA8,
        .layout = EU4_LAYOUT_RGBA8,
        .compressed = false,
        .row_stride = (uint32_t)width * 4u,
        .data = (Eu4Bytes){pixels, bytes},
    };
restore:
    glActiveTexture((GLenum)previous_active);
    return status;
}

static Eu4Status collect_uniforms(Eu4GlObservation *observation,
                                  Eu4Workload *workload, uint32_t program,
                                  GLint count, uint32_t attachment, char *reason,
                                  size_t reason_size) {
    Eu4Uniform *uniforms = take(observation, (size_t)count * sizeof(Eu4Uniform));
    Eu4SamplerBinding *samplers = take(observation,
                                       (size_t)count * sizeof(Eu4SamplerBinding));
    Eu4TextureBinding *bindings = take(observation,
                                       (size_t)count * sizeof(Eu4TextureBinding));
    Eu4Texture *textures = take(observation, (size_t)count * sizeof(Eu4Texture));
    if (uniforms == NULL || samplers == NULL || bindings == NULL ||
        textures == NULL) {
        return execution(reason, reason_size, "out_of_memory");
    }
    workload->uniforms = uniforms;
    workload->samplers = samplers;
    workload->texture_bindings = bindings;
    workload->textures = textures;
    for (GLint i = 0; i < count; i++) {
        char name[EU4_NAME_CAP + 16];
        GLint array_size = 0;
        GLenum type = 0;
        GLsizei length = 0;
        glGetActiveUniform(program, (GLuint)i, EU4_NAME_CAP, &length, &array_size,
                           &type, name);
        if (length < 0 || length >= EU4_NAME_CAP || name[0] == 0) {
            return unsupported(reason, reason_size, "uniform_name_unsupported");
        }
        if (type == GL_SAMPLER_2D) {
            if (array_size != 1) {
                return unsupported(reason, reason_size,
                                   "unsupported_uniform_type %s", name);
            }
            GLint location = glGetUniformLocation(program, name);
            GLint unit = -1;
            if (location < 0) {
                return unsupported(reason, reason_size,
                                   "uniform_location_missing %s", name);
            }
            glGetUniformiv(program, location, &unit);
            if (unit < 0 || unit >= 32) {
                return unsupported(reason, reason_size,
                                   "sampler_unit_unsupported %d", (int)unit);
            }
            if (extension_supported((const char *)glGetString(GL_EXTENSIONS),
                                    "GL_ARB_sampler_objects")) {
                return unsupported(reason, reason_size,
                                   "sampler_object_state_unobserved %s", name);
            }
            bool already_bound = false;
            for (size_t j = 0; j < workload->texture_binding_count; j++) {
                if (workload->texture_bindings[j].unit == (uint32_t)unit) {
                    already_bound = true;
                    break;
                }
            }
            if (!already_bound) {
                GLint previous_active = 0, binding = 0;
                glGetIntegerv(GL_ACTIVE_TEXTURE, &previous_active);
                glActiveTexture(GL_TEXTURE0 + (GLenum)unit);
                glGetIntegerv(GL_TEXTURE_BINDING_2D, &binding);
                glActiveTexture((GLenum)previous_active);
                if (binding == 0) {
                    return unsupported(reason, reason_size, "unbound_sampler %u",
                                       (unsigned)unit);
                }
                if ((uint32_t)binding == attachment) {
                    return unsupported(reason, reason_size,
                                       "sampler_binds_attachment %u",
                                       (unsigned)unit);
                }
                uint32_t texture_index = (uint32_t)workload->texture_count;
                Eu4Texture *texture = &workload->textures[texture_index];
                Eu4TextureLevel *level = take(observation, sizeof(Eu4TextureLevel));
                if (level == NULL) {
                    return execution(reason, reason_size, "out_of_memory");
                }
                Eu4SamplerState sampler = {0};
                Eu4Status status = sampler_state(observation, (uint32_t)unit,
                                                 &sampler, texture, level,
                                                 reason, reason_size);
                if (status != EU4_OK) return status;
                texture->levels = level;
                texture->level_count = 1;
                workload->texture_count++;
                uint32_t binding_index = (uint32_t)workload->texture_binding_count;
                workload->texture_bindings[binding_index] = (Eu4TextureBinding){
                    .unit = (uint32_t)unit,
                    .texture_index = texture_index,
                    .sampler = sampler,
                };
                workload->texture_binding_count++;
            }
            Eu4SamplerBinding *binding = &workload->samplers[workload->sampler_count];
            snprintf(binding->name, sizeof(binding->name), "%s", name);
            binding->unit = (uint32_t)unit;
            workload->sampler_count++;
            continue;
        }
        Eu4UniformScalar scalar = EU4_UNIFORM_FLOAT;
        uint32_t rows = 0, columns = 0;
        if (!uniform_shape(type, &scalar, &rows, &columns) || array_size < 1 ||
            array_size > 512) {
            return unsupported(reason, reason_size, "unsupported_uniform_type %s",
                               name);
        }
        const char *suffix = strstr(name, "[0]");
        if (array_size > 1 && suffix == NULL) {
            return unsupported(reason, reason_size, "uniform_array_unsupported %s",
                               name);
        }
        Eu4Uniform *uniform = &workload->uniforms[workload->uniform_count];
        snprintf(uniform->name, sizeof(uniform->name), "%s", name);
        uniform->scalar = scalar;
        uniform->rows = rows;
        uniform->columns = columns;
        uniform->elements = (uint32_t)array_size;
        size_t extent = (size_t)rows * columns * (size_t)array_size * 4u;
        uint8_t *values = take(observation, extent);
        if (values == NULL) return execution(reason, reason_size, "out_of_memory");
        uniform->data = (Eu4Bytes){values, extent};
        for (GLint element = 0; element < array_size; element++) {
            char element_name[EU4_NAME_CAP + 16];
            if (suffix != NULL) {
                snprintf(element_name, sizeof(element_name), "%.*s[%d]",
                         (int)(suffix - name), name, (int)element);
            } else {
                snprintf(element_name, sizeof(element_name), "%s", name);
            }
            GLint location = glGetUniformLocation(program, element_name);
            if (location < 0) {
                return unsupported(reason, reason_size,
                                   "uniform_location_missing %s", element_name);
            }
            float *slot = (float *)(values +
                                    (size_t)element * rows * columns * 4u);
            if (scalar == EU4_UNIFORM_FLOAT) {
                glGetUniformfv(program, location, slot);
            } else {
                glGetUniformiv(program, location, (GLint *)slot);
            }
        }
        workload->uniform_count++;
    }
    return check_gl_error("uniform", reason, reason_size);
}

static Eu4Status fill_target(Eu4GlObservation *observation, Eu4Workload *workload,
                             int phase, char *reason, size_t reason_size) {
    const Eu4GlContinuity *witness = &observation->continuity[phase];
    Eu4Target *target = &workload->target;
    target->width = (uint32_t)witness->width;
    target->height = (uint32_t)witness->height;
    target->internal_format = (uint32_t)witness->internal_format;
    target->samples = witness->samples > 1 ? (uint32_t)witness->samples : 1u;
    target->srgb = witness->internal_format == GL_SRGB8_ALPHA8;
    target->initialization = EU4_ATTACHMENT_SEED;
    target->initial_layout = EU4_LAYOUT_BGRA8;
    target->initial_origin = EU4_ORIGIN_LOWER_LEFT;
    target->initial_color =
        (Eu4Bytes){observation->image[phase], observation->image_bytes[phase]};
    const GLenum attachments[4] = {
        GL_FRAMEBUFFER_ATTACHMENT_RED_SIZE, GL_FRAMEBUFFER_ATTACHMENT_GREEN_SIZE,
        GL_FRAMEBUFFER_ATTACHMENT_BLUE_SIZE, GL_FRAMEBUFFER_ATTACHMENT_ALPHA_SIZE,
    };
    for (size_t i = 0; i < 4; i++) {
        GLint value = 0;
        glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                              GL_COLOR_ATTACHMENT0,
                                              attachments[i], &value);
        target->color_bits[i] = (uint32_t)value;
    }
    GLint value = 0;
    if (witness->depth_type != GL_NONE) {
        glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                              GL_DEPTH_ATTACHMENT,
                                              GL_FRAMEBUFFER_ATTACHMENT_DEPTH_SIZE,
                                              &value);
        target->depth_bits = (uint32_t)value;
    }
    value = 0;
    if (witness->stencil_type != GL_NONE) {
        glGetFramebufferAttachmentParameteriv(GL_DRAW_FRAMEBUFFER,
                                              GL_STENCIL_ATTACHMENT,
                                              GL_FRAMEBUFFER_ATTACHMENT_STENCIL_SIZE,
                                              &value);
        target->stencil_bits = (uint32_t)value;
    }
    return check_gl_error("target", reason, reason_size);
}

/* One complete effective-input observation. */
static Eu4Status observe_state(Eu4GlObservation *observation, int phase,
                               char *reason, size_t reason_size) {
    Eu4Status status = collect_context(observation, reason, reason_size);
    if (status != EU4_OK) return status;
    status = pending_error(observation, phase, reason, reason_size);
    if (status != EU4_OK) return status;
    status = collect_continuity(observation, phase, reason, reason_size);
    if (status != EU4_OK) return status;
    Eu4Workload *workload = &observation->state[phase];
    memset(workload, 0, sizeof(*workload));
    GLint program = 0;
    glGetIntegerv(GL_CURRENT_PROGRAM, &program);
    if (program == 0) {
        return unsupported(reason, reason_size, "no_program");
    }
    workload->draw = observation->draw;
    status = collect_program(observation, workload, (GLuint)program, reason,
                             reason_size);
    if (status != EU4_OK) return status;
    status = fill_target(observation, workload, phase, reason, reason_size);
    if (status != EU4_OK) return status;
    status = collect_raster_state(workload, reason, reason_size);
    if (status != EU4_OK) return status;
    GLint attributes = 0, uniforms = 0;
    glGetProgramiv((GLuint)program, GL_ACTIVE_ATTRIBUTES, &attributes);
    glGetProgramiv((GLuint)program, GL_ACTIVE_UNIFORMS, &uniforms);
    if (attributes < 1) {
        return unsupported(reason, reason_size, "no_vertex_attributes");
    }
    if (uniforms < 0) uniforms = 0;
    status = collect_buffers_and_attributes(observation, workload,
                                            (GLuint)program, attributes, reason,
                                            reason_size);
    if (status != EU4_OK) return status;
    status = collect_uniforms(observation, workload, (GLuint)program, uniforms,
                              observation->continuity[phase].attachment_name,
                              reason, reason_size);
    if (status != EU4_OK) return status;
    status = check_gl_error("observation", reason, reason_size);
    if (status != EU4_OK) return status;
    observation->state_present[phase] = true;
    return EU4_OK;
}

Eu4Status eu4_gl_observe_before(Eu4GlObservation *observation,
                                const Eu4Draw *draw, char *reason,
                                size_t reason_size) {
    if (observation == NULL || draw == NULL) {
        return invalid(reason, reason_size, "no_observation_or_draw");
    }
    observation->draw = *draw;
    observation->state_present[0] = false;
    observation->state_present[1] = false;
    observation->continuity_present[0] = false;
    observation->continuity_present[1] = false;
    observation->image_present[0] = false;
    observation->image_present[1] = false;
    return observe_state(observation, 0, reason, reason_size);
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
    Eu4Status status = collect_context(observation, reason, reason_size);
    if (status != EU4_OK) return status;
    status = pending_error(observation, 1, reason, reason_size);
    if (status != EU4_OK) return status;
    return collect_continuity(observation, 1, reason, reason_size);
}

void eu4_gl_observation_release(Eu4GlObservation *observation) {
    if (observation == NULL) return;
    for (size_t i = 0; i < observation->allocation_count; i++) {
        free(observation->allocations[i]);
    }
    free(observation->allocations);
    memset(observation, 0, sizeof(*observation));
}

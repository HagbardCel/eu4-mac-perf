#ifndef EU4_GL_OBSERVATION_H
#define EU4_GL_OBSERVATION_H

/* One native implementation of OpenGL state and resource observation.
 *
 * Two consumers share these primitives: the trusted qualification observer
 * (validation/gl_observer.c) and the original-process capture adapter
 * (tools/capture/gl_interpose.c). This implementation knows nothing about
 * qualification cases, draw omission, expected images, evidence publication or
 * which process it observes. A consumer supplies the draw, decides whether to
 * submit it, and owns the resulting report.
 *
 * Observations are stack-allocated. Every allocation lives in the observation's
 * own collection and is released once by eu4_gl_observation_release. Native GL
 * names are process-local witnesses only; they are not portable resource
 * identities.
 *
 * The observation reads the draw and read framebuffer binding, the draw and
 * read buffer selections, the colour attachment and its level, the uniform,
 * sampler, texture and vertex-attribute state, the program sources, and the
 * attachment contents. It temporarily changes pixel-pack state, the active
 * texture unit, texture bindings, the array buffer binding and the read buffer,
 * and restores all of them on every path.
 *
 * glGetError() consumes pending GL errors, so observation is not transparent to
 * the observed process: a pre-existing error fails the observation, and an
 * error produced by the observation invalidates it.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "workload.h"

#define EU4_GL_NAME_CAP 256
#define EU4_GL_SAMPLER_PARAMS 12

typedef enum {
    EU4_GL_UNIFORM_FLOATS = 0,
    EU4_GL_UNIFORM_SAMPLER,
    EU4_GL_UNIFORM_UNSUPPORTED
} Eu4GlUniformKind;

typedef struct {
    uint32_t unit;
    uint32_t binding;           /* GL texture name, 0 when the unit is unbound */
    int32_t width;
    int32_t height;
    int32_t format;             /* GL internal format of level 0 */
    float sampler[EU4_GL_SAMPLER_PARAMS];
    const uint8_t *pixels;      /* level-0 RGBA8 rows, NULL when unavailable */
    size_t pixel_bytes;
} Eu4GlTexture;

typedef struct {
    char name[EU4_GL_NAME_CAP];
    uint32_t kind;              /* Eu4GlUniformKind */
    uint32_t components;        /* float vector width */
    uint32_t elements;          /* array length */
    uint32_t texture_index;     /* sampler uniforms: index into `textures` */
    const float *values;        /* float vector uniforms */
    size_t value_bytes;
} Eu4GlUniform;

typedef struct {
    char name[EU4_GL_NAME_CAP];
    int32_t location;           /* attrib location as the program reports it */
    uint32_t components;
    uint32_t gl_type;
    int32_t stride;
    uintptr_t offset;
    uint32_t divisor;
    bool enabled;
    bool normalized;
    uint32_t buffer;            /* GL buffer name, 0 when no buffer is bound */
    const uint8_t *bytes;       /* whole bound buffer, shared between attributes */
    size_t byte_count;
} Eu4GlAttribute;

typedef struct {
    int32_t error;              /* pending GL error consumed at entry, else 0 */
    int32_t viewport[4];
    int32_t scissor[4];
    int32_t draw_framebuffer;
    int32_t read_framebuffer;
    int32_t draw_buffer;
    int32_t read_buffer;
    uint32_t framebuffer_status;
    bool scissor_enabled;
    bool blend;
    bool depth_test;
    bool stencil_test;
    bool cull;
    bool dither;
    bool polygon_offset;
    bool logic_enabled;
    bool multisample;
    bool framebuffer_srgb;
    bool alpha_test;
    int32_t cull_mode;
    int32_t front_face;
    int32_t polygon_mode[2];
    int32_t logic_mode;
    uint8_t color_mask[4];
    uint32_t program;
    int32_t linked;
    int32_t active_attributes;
    int32_t active_uniforms;
    int32_t attachment_type;    /* GL_FRAMEBUFFER_ATTACHMENT_OBJECT_TYPE */
    int32_t attachment_level;
    uint32_t attachment_name;   /* GL texture name backing the colour attachment */
    int32_t attachment_format;
    int32_t attachment_width;
    int32_t attachment_height;
    int32_t attachment_samples;
    int32_t depth_attachment_type;
    int32_t stencil_attachment_type;
    uint8_t vertex_digest[32];
    uint8_t fragment_digest[32];
    const uint8_t *vertex_source;
    const uint8_t *fragment_source;
    size_t vertex_size;
    size_t fragment_size;
    Eu4GlUniform *uniforms;
    size_t uniform_count;
    Eu4GlAttribute *attributes;
    size_t attribute_count;
    Eu4GlTexture *textures;
    size_t texture_count;
    const uint8_t *image;       /* BGRA8, lower-left rows, width * height * 4 */
    size_t image_bytes;
} Eu4GlPhase;

typedef struct {
    void **allocations;
    size_t allocation_count;
    size_t allocation_capacity;
    Eu4Draw draw;
    const void *context;        /* CGL context witness, process-local */
    int32_t context_profile;
    char vendor[256];
    char renderer[256];
    char version[256];
    Eu4GlPhase phase[2];        /* 0 = before submission, 1 = after */
    bool present[2];
} Eu4GlObservation;

/* Observe the effective GL state immediately before the consumer submits
 * `draw`. The consumer owns the draw decision; this function never submits.
 * Returns EU4_UNSUPPORTED for valid GL state outside the observed contract and
 * EU4_EXECUTION_ERROR for a driver, allocation or readback failure. */
Eu4Status eu4_gl_observe_before(Eu4GlObservation *observation, const Eu4Draw *draw,
                                char *reason, size_t reason_size);

/* Observe the state and attachment contents after the consumer's submission.
 * A changed context fails the observation. */
Eu4Status eu4_gl_observe_after(Eu4GlObservation *observation, char *reason,
                               size_t reason_size);

/* Serialise one phase as the observation record both consumers retain.
 * `label`, `transition`, `index_type` and `submitted` are consumer facts.
 * Bytes are written through `sink`; nothing is allocated. */
typedef void (*Eu4GlSink)(void *context, const char *bytes, size_t size);

void eu4_gl_observation_write(const Eu4GlObservation *observation, int phase,
                              const char *label, unsigned transition,
                              uint32_t index_type, int submitted,
                              Eu4GlSink sink, void *sink_context);

/* Free every allocation held by the observation. */
void eu4_gl_observation_release(Eu4GlObservation *observation);

#endif

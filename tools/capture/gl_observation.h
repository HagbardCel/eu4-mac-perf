#ifndef EU4_GL_OBSERVATION_H
#define EU4_GL_OBSERVATION_H

/* One native implementation of OpenGL state and resource observation.
 *
 * Observation constructs the canonical typed workload descriptors
 * (renderer/workload.h) from the effective GL state immediately before a
 * submission. The workload contract remains the single authority for what the
 * state means and whether it is representable; this file adds only the native
 * witnesses that contract cannot carry: process-local GL object identities,
 * context identity, before/after attachment continuity and retained
 * acquisition storage.
 *
 * Two consumers share it: the trusted qualification observer
 * (validation/gl_observer.mm) and the original-process capture adapter
 * (tools/capture/gl_interpose.mm). It knows nothing about qualification cases,
 * draw omission, expected images, evidence publication or which process it
 * observes, and it never terminates the observed process.
 *
 * Observation reads GL state and consumes pending GL errors, so it is not
 * transparent to the observed process. Every unsuccessful observation returns
 * a concise reason; acquisition never reports success for state it did not
 * acquire.
 *
 * The observation is stack-allocated. Retained storage lives in one
 * transaction-owned collection released by eu4_gl_observation_release.
 */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Process-local attachment and framebuffer witnesses. They establish
 * continuity inside one process; they are not portable resource identifiers. */
typedef struct {
    const void *context;
    int32_t draw_framebuffer;
    int32_t read_framebuffer;
    int32_t draw_buffer;
    int32_t read_buffer;
    int32_t attachment_type;
    int32_t attachment_level;
    uint32_t attachment_name;
    int32_t internal_format;
    int32_t width;
    int32_t height;
    int32_t samples;
    int32_t color_bits[4];
    int32_t depth_type;
    uint32_t depth_name;
    int32_t depth_format;
    int32_t depth_bits;
    int32_t stencil_type;
    uint32_t stencil_name;
    int32_t stencil_format;
    int32_t stencil_bits;
    uint32_t framebuffer_status;
} Eu4GlContinuity;

/* Independent Cocoa content-view geometry witness for default drawables whose
 * CGL surface backing size is not explicitly enabled (never uses GL_VIEWPORT). */
typedef struct {
    bool valid;
    int64_t window_number;
    double backing_scale;
    int32_t bounds[2];
    int32_t backing[2];
    int32_t content[2];
} Eu4GlSurfaceWitness;

typedef enum {
    EU4_GL_SCOPE_FULL = 0,      /* qualification: observe every supported input */
    EU4_GL_SCOPE_CAPTURE        /* original acquisition: narrow supported subset */
} Eu4GlScope;

typedef struct {
    char name[EU4_NAME_CAP];
    uint32_t type;
    int32_t extent;
    int32_t *locations;
    Eu4Bytes values;
    uint32_t components;
    int32_t sampler_unit, probe_location;
    float probe_value[4];
} Eu4GlUniformWitness;

typedef struct {
    float position[2];
    float color[4];
} Eu4GlLineVertex;

#define EU4_GL_MAX_LINE_VERTICES 4096u

typedef struct {
    void **allocations;
    size_t allocation_count;
    size_t allocation_capacity;

    Eu4Draw draw;
    Eu4GlScope scope;
    bool immediate_lines;
    bool skip_pre_image;
    bool skip_post_image;
    bool drawable_image, drawable_view_extent_used, surface_witness_used;
    int32_t drawable_view_extent[2];
    Eu4GlSurfaceWitness surface;
    bool (*known_attachment)(void *, const Eu4GlContinuity *);
    bool (*target_texture)(void *, uint32_t);
    bool (*reuse_texture)(void *, uint32_t name, uint32_t target,
                          int32_t base_level, int32_t max_level,
                          uint32_t min_filter);
    void *attachment_owner;
    uint32_t native_program[2];
    int32_t uniform_probe;   /* capture only: 1 + a selected zero-based element */
    Eu4GlUniformWitness *interface[2];
    size_t interface_count[2];

    const void *context;
    int32_t context_profile;
    char vendor[256];
    char renderer[256];
    char version[256];

    /* Effective input state. `state[0]` is the pre-submission observation; a
     * full post-submission observation (qualification) records `state[1]`.
     * The capture adapter records only attachment continuity afterwards. The
     * three one-element descriptor arrays are transaction-owned storage for the
     * canonical one-operation workload. */
    Eu4Workload state[2];
    Eu4Target target[2];
    Eu4Program program[2];
    Eu4Operation operation[2];
    bool state_present[2];
    int32_t active_attributes[2], active_uniforms[2];

    Eu4GlContinuity continuity[2];
    bool continuity_present[2];
    /* Blit destination framebuffer witness and target (when draw != read). */
    Eu4GlContinuity dst_continuity[2];
    bool dst_continuity_present[2];
    bool copy_dst_present;
    Eu4Target dst_target[2];
    /* Copy destination 2D texture witness (for glCopyTexSubImage2D). */
    Eu4Texture copy_dest_texture;
    uint32_t copy_dest_native_texture;
    bool copy_dest_reused;

    /* Process-local native object names aligned to the canonical resource
     * indices of each phase's observed workload. They are witnesses, not
     * portable identities. */
    const uint32_t *native_buffers[2];
    size_t native_buffer_counts[2];
    const uint32_t *native_textures[2];
    size_t native_texture_counts[2];

    const uint8_t *image[2];        /* BGRA8, lower-left rows */
    size_t image_bytes[2];
} Eu4GlObservation;

/* Collect the shared raster witness without projecting a draw or reading pixels. */
Eu4Status eu4_gl_observe_raster_state(Eu4State *state, char *reason, size_t reason_size);

/* Observe the complete effective input state before the consumer submits
 * `draw`. Returns EU4_UNSUPPORTED for GL state outside the observation scope,
 * EU4_INVALID_INPUT for a malformed argument, and EU4_EXECUTION_ERROR for a
 * driver, allocation or readback failure. */
Eu4Status eu4_gl_observe_before(Eu4GlObservation *observation,
                                const Eu4Draw *draw, char *reason,
                                size_t reason_size);

/* A destination witness before a transfer and immediate readback after it.
 * A zero texture target selects the draw framebuffer's color attachment. */
Eu4Status eu4_gl_observe_destination(Eu4GlObservation *observation, int phase,
                                    uint32_t texture_target, int level,
                                    char *reason, size_t size);

Eu4Status eu4_gl_observe_present(Eu4GlObservation *observation, char *reason, size_t size);

Eu4Status eu4_gl_observe_clear(Eu4GlObservation *observation, uint32_t mask,
                              char *reason, size_t reason_size);

Eu4Status eu4_gl_observe_copy(Eu4GlObservation *observation, uint32_t target,
                              int32_t level, int32_t dx, int32_t dy,
                              int32_t x, int32_t y, int32_t width,
                              int32_t height, char *reason, size_t reason_size);

Eu4Status eu4_gl_observe_blit(Eu4GlObservation *observation,
                              int32_t sx0, int32_t sy0, int32_t sx1, int32_t sy1,
                              int32_t dx0, int32_t dy0, int32_t dx1, int32_t dy1,
                              uint32_t mask, uint32_t filter, char *reason,
                              size_t reason_size);

/* Observe the complete effective input state again (qualification contract). */
Eu4Status eu4_gl_observe_after(Eu4GlObservation *observation, char *reason,
                               size_t reason_size);

/* Observe attachment and framebuffer continuity only. This is the capture
 * post-submission scope: the input resources have not changed and acquiring
 * them again would add readbacks without establishing anything new. */
Eu4Status eu4_gl_observe_continuity(Eu4GlObservation *observation, char *reason,
                                    size_t reason_size);

/* Read an already observed draw attachment without treating it as a seed. */
Eu4Status eu4_gl_read_before(Eu4GlObservation *observation, char *reason,
                             size_t reason_size);

/* Acquisition scope for an already admitted workload. No GL queries. */
Eu4Status eu4_gl_capture_domain(const Eu4Workload *workload, char *reason, size_t size);

/* Independently witnessed transfer inputs: the source colour contents
 * before the transfer and the destination's previous contents. */
typedef struct {
    Eu4GlContinuity source;
    char source_sha256[65];
    Eu4GlContinuity destination_before;
    char destination_before_sha256[65];
    bool present;
} Eu4GlTransferWitness;

/* Observe the fixed-function inputs before glBegin, then attach the vertices
 * collected by the interposer without issuing any GL queries inside the span. */
Eu4Status eu4_gl_observe_line_begin(Eu4GlObservation *observation, char *reason, size_t size);
bool eu4_gl_observe_line_vertices(Eu4GlObservation *observation,
                                  const Eu4GlLineVertex *vertices, size_t count);

/* Collect the source and pre-transfer destination witnesses for the selected
 * transfer. Must run after eu4_gl_observe_destination(phase 0) and before
 * forwarding the transfer. */
Eu4Status eu4_gl_observe_transfer_witness(Eu4GlObservation *observation,
                                          uint32_t destination_target,
                                          int destination_level,
                                          bool destination_overwritten,
                                          Eu4GlTransferWitness *witness,
                                          char *reason, size_t reason_size);

/* Free every allocation held by the observation. */
void eu4_gl_observation_release(Eu4GlObservation *observation);


#ifdef __cplusplus
}
#endif

#endif

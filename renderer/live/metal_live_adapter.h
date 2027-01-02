#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

/* Exclusive live Metal adapter. Pure-C++-compatible for engine reconstruction
 * callers while Objective-C++ owns Metal/CAMetalLayer.
 *
 * E.3a covers adoption, the empty incremental seed and the fallback texture.
 * E.3b adds the lazy default back buffer, buffer/texture identity, one
 * first-default-target integration checkpoint, and the retained image. Only
 * operations reached by the admitted engine path are exposed. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __OBJC__
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#include "metal/backend.h"
#endif

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Eu4LiveMetalAdapter Eu4LiveMetalAdapter;
typedef struct Eu4MetalResources Eu4MetalResources;

#ifdef __cplusplus
namespace eu4::re::gfx { struct GfxRetainedUniforms; }
#endif

typedef struct {
    const char *checkpoint_out_dir;  /* retained diagnostics directory */
    uint32_t present_indices[16];
    uint32_t present_count;
    uint64_t max_bytes;
    uint32_t resolve_caller, resolve_occurrence;
    uint32_t workload_operations;  /* zero selects image-only acquisition */
    uint32_t duration_ms;          /* capture window after adapter adoption */
    uint32_t direct_clear;
    uint32_t direct_mode, direct_first, direct_count, direct_submissions;
    uint32_t direct_caller;
    bool direct_has_mode, direct_has_first, direct_has_count;
    bool direct_has_submissions, direct_has_caller;
} Eu4LiveMetalConfig;

typedef struct {
    uint32_t index, width, height;
    uint64_t caller_rva;
    char file[64], sha256[65];
} Eu4LiveMetalFrame;

typedef struct {
    uint32_t caller, occurrence, texture, width, height, format, samples;
    bool bgra, target_backed;
    char sha256[65];
    uint32_t source_width, source_height, source_format, source_samples;
    uint32_t resolve_width, resolve_height;
    bool source_drawable, source_before_valid, destination_before_valid;
    char source_before_sha256[65], destination_before_sha256[65];
} Eu4LiveMetalDestination;

typedef struct {
    uint32_t operation, target, level, width, height;
    uint32_t clear_invocation;
    uint64_t caller_rva;
    bool top_left, texture_destination;
    char layout[8];
    char file[64], sha256[65];
} Eu4LiveMetalDirectObservation;

typedef struct {
    uint64_t ops_executed;
    bool checkpoint_reached, terminal_failure;
    uint32_t present_count, frame_count;
    uint32_t checkpoint_width, checkpoint_height;
    char checkpoint_image[64], checkpoint_image_sha256[65];
    Eu4LiveMetalFrame frames[16];
    Eu4LiveMetalDirectObservation direct;
    bool direct_observed, direct_failed;
    uint32_t direct_window_start, direct_window_submissions;
    uint64_t direct_window_caller;
    Eu4LiveMetalDestination destination;
    uint32_t workload_operations;
    char workload_sha256[65], workload_problem[128];
    bool deadline_exceeded;
} Eu4LiveMetalReport;

typedef enum {
    EU4_LIVE_METAL_EXPERIMENT_INVALID = 0,
    EU4_LIVE_METAL_EXPERIMENT_ORDINARY,
    EU4_LIVE_METAL_EXPERIMENT_PRESENTATION,
    EU4_LIVE_METAL_EXPERIMENT_RESOLVE,
    EU4_LIVE_METAL_EXPERIMENT_DIRECT,
} Eu4LiveMetalExperiment;

Eu4LiveMetalExperiment eu4_live_metal_config_experiment(
    const Eu4LiveMetalConfig *config);

#ifdef __OBJC__
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer,
                               const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);
id<MTLDevice> eu4_live_metal_device(const Eu4LiveMetalAdapter *adapter);
id<MTLCommandQueue> eu4_live_metal_queue(const Eu4LiveMetalAdapter *adapter);
id<MTLDepthStencilState> eu4_live_metal_depth_state(const Eu4LiveMetalAdapter *adapter);
#endif

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter **adapter_slot);
Eu4MetalResources *eu4_live_metal_resources(Eu4LiveMetalAdapter *adapter);
bool eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                       const Eu4State *state);
int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_ptr, uint32_t width,
                                   uint32_t height, uint32_t *texture_index,
                                   char *reason, size_t reason_size);
uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr);
/* A texture whose mip chain was projected to its base level for the bounded
 * clear-only experiment. Any later sampling path must refuse this resource. */
/* Ordinary sampleable lookup; projected textures are refused. */
uint32_t eu4_live_metal_lookup_sampleable_texture(
    const Eu4LiveMetalAdapter *adapter, const void *engine_ptr);
bool eu4_live_metal_texture_is_projected(const Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr);
/* Whether a canonical texture index is backed by a live render target. */
bool eu4_live_metal_texture_is_target_backed(const Eu4LiveMetalAdapter *adapter,
                                             uint32_t texture_index);

uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter);
int eu4_live_metal_settings_walk(int count, void *settings);

/* The lazily materialized default back buffer. It has no engine header. */
void eu4_live_metal_set_backbuffer(Eu4LiveMetalAdapter *adapter, uint32_t width,
                                   uint32_t height, uint32_t samples);
Eu4Status eu4_live_metal_default_target(Eu4LiveMetalAdapter *adapter,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size);

/* Copy the defined default colour texture into the current drawable and
 * present it through the retained layer. */
Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter, uint64_t caller_rva, char *reason,
                                size_t reason_size);

/* Reserve-before-publish ordinary buffer/texture identity. */
Eu4Status eu4_live_metal_create_buffer(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *out_index,
                                       char *reason, size_t reason_size);
Eu4Status eu4_live_metal_destroy_buffer(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr, char *reason,
                                        size_t reason_size);
uint32_t eu4_live_metal_lookup_buffer(const Eu4LiveMetalAdapter *adapter,
                                      const void *engine_ptr);
// Debugger sample: adapter identity with its low bit set when the buffer is live.
// Zero means the registry and backend cannot establish the state of this slot.
uint64_t eu4_live_metal_buffer_liveness(const Eu4LiveMetalAdapter *adapter,
                                      const void *engine_ptr, uint32_t index);
/* Bind one registered index-buffer header as the current element-array source.
 * Canonical index 0 is a valid buffer identity. */
Eu4Status eu4_live_metal_bind_index_buffer(Eu4LiveMetalAdapter *adapter,
                                           const void *engine_ptr,
                                           char *reason, size_t reason_size);
/* Current canonical Metal index-buffer identity, or EU4_NO_BUFFER if unbound. */
uint32_t eu4_live_metal_bound_index_buffer(const Eu4LiveMetalAdapter *adapter);
Eu4Status eu4_live_metal_create_texture(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        const Eu4Texture *texture,
                                        bool projected, uint32_t *out_index,
                                        char *reason, size_t reason_size);
Eu4Status eu4_live_metal_destroy_texture(Eu4LiveMetalAdapter *adapter,
                                         const void *engine_ptr, char *reason,
                                         size_t reason_size);
Eu4Status eu4_live_metal_create_render_target_texture(
    Eu4LiveMetalAdapter *adapter, const void *engine_ptr, uint32_t width,
    uint32_t height, uint32_t internal_format, uint32_t depth_bits,
    uint32_t *texture_index, uint32_t *target_index, char *reason,
    size_t reason_size);
Eu4Status eu4_live_metal_render_target_index(
    const Eu4LiveMetalAdapter *adapter, const void *engine_ptr,
    uint32_t *out_target_index, char *reason, size_t reason_size);

/* One bounded registry for engine texture bindings on Metal texture units.
 * The table retains the admitted texture identity and immutable sampler
 * header reference; draw-time translation/application stays a later seam. */
#define EU4_LIVE_MAX_TEXTURE_UNITS 32u
typedef struct {
    bool bound;
    uint32_t texture_index;
    const void *sampler_header;
    uint32_t texture_mip_levels;
} Eu4LiveMetalTextureBinding;
void eu4_live_metal_set_texture_binding(Eu4LiveMetalAdapter *adapter,
                                        uint32_t unit, uint32_t texture_index,
                                        const void *sampler_header,
                                        uint32_t texture_mip_levels);
bool eu4_live_metal_get_texture_binding(const Eu4LiveMetalAdapter *adapter,
                                        uint32_t unit,
                                        Eu4LiveMetalTextureBinding *out);

/* Registry for live engine shader headers. A slot is reserved before the
 * engine header is allocated, published once the header exists, and then
 * owns that header's stage bytes and optional linked canonical program. */
Eu4Status eu4_live_metal_reserve_shader(Eu4LiveMetalAdapter *adapter,
                                        uint32_t *slot, char *reason,
                                        size_t reason_size);
void eu4_live_metal_cancel_shader(Eu4LiveMetalAdapter *adapter, uint32_t slot);
Eu4Status eu4_live_metal_publish_shader(Eu4LiveMetalAdapter *adapter,
                                        uint32_t slot, void *header,
                                        char *reason, size_t reason_size);
Eu4Status eu4_live_metal_shader_add_stage(Eu4LiveMetalAdapter *adapter,
                                          const void *header, bool vertex,
                                          const uint8_t *source, size_t size,
                                          char *digest, size_t digest_size,
                                          char *reason, size_t reason_size);
bool eu4_live_metal_shader_ready(const Eu4LiveMetalAdapter *adapter,
                                 const void *header);
Eu4Status eu4_live_metal_shader_layout_state(
    const Eu4LiveMetalAdapter *adapter, const void *header,
    bool header_populated, bool *populated, char *reason, size_t reason_size);
void eu4_live_metal_shader_layout_done(Eu4LiveMetalAdapter *adapter,
                                       const void *header);
Eu4Status eu4_live_metal_destroy_shader(Eu4LiveMetalAdapter *adapter,
                                        const void *header, char *reason,
                                        size_t reason_size);

Eu4Status eu4_live_metal_prepare_association(Eu4LiveMetalAdapter *adapter,
                                             const char *directory,
                                             const char *association_sha256,
                                             char *reason, size_t reason_size);
#ifdef EU4_LIVE_TESTING
void eu4_live_metal_clear_prepared(Eu4LiveMetalAdapter *adapter);
#endif

#ifdef __OBJC__
Eu4Status eu4_live_metal_shader_link(Eu4LiveMetalAdapter *adapter,
                                     const void *header,
                                     const Eu4MetalProgram *program,
                                     uint32_t *program_index, char *reason,
                                     size_t reason_size);
Eu4Status eu4_live_metal_shader_translate_link(
    Eu4LiveMetalAdapter *adapter, const void *header,
    const struct Eu4ShaderAttributeInput *attributes,
    size_t attribute_count, uint32_t *program_index, char *reason,
    size_t reason_size);
Eu4Status eu4_live_metal_shader_set_attributes(
    Eu4LiveMetalAdapter *adapter, const void *header,
    const struct Eu4ShaderAttributeInput *attributes,
    size_t attribute_count, char *reason, size_t reason_size);
/* Return a program variant whose active samplers flip V on the requested
 * canonical texture units. Mask zero returns the linked canonical program. */
Eu4Status eu4_live_metal_shader_oriented_program(
    Eu4LiveMetalAdapter *adapter, const void *header, uint32_t flip_v_mask,
    uint32_t *program_index, const Eu4MetalProgram **program, char *reason,
    size_t reason_size);
Eu4Status eu4_live_metal_shader_program(const Eu4LiveMetalAdapter *adapter,
                                        const void *header,
                                        uint32_t *program_index,
                                        const Eu4MetalProgram **program,
                                        char *reason, size_t reason_size);
bool eu4_live_metal_attribute_unbound(const Eu4LiveMetalAdapter *adapter,
                                      const void *header, uint32_t program_index,
                                      uint32_t location);
Eu4Status eu4_live_metal_resolve_texture(
    Eu4LiveMetalAdapter *adapter, uint32_t target_index,
    const void *engine_texture_ptr, uint32_t width, uint32_t height,
    char *reason, size_t reason_size, uint64_t caller_rva = 0, bool *observed = nullptr);
Eu4Status eu4_live_metal_match_prepared(
    const Eu4LiveMetalAdapter *adapter, const void *header,
    const char *engine_attributes_sha256, const Eu4MetalProgram **program,
    char *reason, size_t reason_size);
#endif

#ifdef __cplusplus
/* Adapter-owned retained ordinary-uniform bytes, kept per linked program. */
eu4::re::gfx::GfxRetainedUniforms *
eu4_live_metal_retained_uniforms_for_program(Eu4LiveMetalAdapter *adapter,
                                              const void *shader,
                                              uint32_t program_index);
#endif

/* Execute one canonical operation on the adapter's current command buffer. */
Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size);
#ifdef __OBJC__
/* Live draw wrappers already resolved the executable program; pass it so
 * capture does not rescan every shader variant for each draw. */
Eu4Status eu4_live_metal_submit_op_at_program(
    Eu4LiveMetalAdapter *adapter, const Eu4Operation *op, uint64_t caller_rva,
    const Eu4MetalProgram *program, char *reason, size_t reason_size);
#endif

/* Submit, verify completion and retain the boundary image. */
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);
Eu4Status eu4_live_metal_commit_pending(Eu4LiveMetalAdapter *a, char *r, size_t n);
bool eu4_live_metal_take_direct_transition(Eu4LiveMetalAdapter *adapter);
/* Whether the next default-target clear writes the configured checkpoint. */
bool eu4_live_metal_checkpoint_due(const Eu4LiveMetalAdapter *adapter);
void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out);

#ifdef EU4_LIVE_TESTING
size_t eu4_live_test_active_adapters(void);
void eu4_live_test_set_fault(int stage);
#endif

#ifdef __cplusplus
}
#endif
#endif

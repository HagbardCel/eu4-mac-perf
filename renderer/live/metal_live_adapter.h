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
    const char *checkpoint_out_dir;  /* retained clear diagnostics directory */
} Eu4LiveMetalConfig;

/* Fixed bounded ordinal of the later presented-frame diagnostic readback. The
 * first presentation retains checkpoint-present.bgra; presentation 302 retains
 * the same default colour content as checkpoint-present-later.bgra for
 * comparison with an original GL frame request that skips 300 presentations. */
enum { EU4_LIVE_METAL_LATER_PRESENT_INDEX = 302 };

typedef struct {
    uint64_t ops_executed;
    bool checkpoint_reached;
    bool presented_reached;
    bool later_present_reached;
    bool terminal_failure;
    uint32_t present_count;
    uint32_t later_present_index;
    uint32_t checkpoint_width;
    uint32_t checkpoint_height;
    char checkpoint_image[64];
    char checkpoint_image_sha256[65];
    char presented_image[64];
    char presented_image_sha256[65];
    char later_present_image[64];
    char later_present_image_sha256[65];
} Eu4LiveMetalReport;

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
void eu4_live_metal_set_backbuffer_size(Eu4LiveMetalAdapter *adapter,
                                        uint32_t width, uint32_t height);
Eu4Status eu4_live_metal_default_target(Eu4LiveMetalAdapter *adapter,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size);

/* Copy the defined default colour texture into the current drawable and
 * present it through the retained layer. */
Eu4Status eu4_live_metal_present(Eu4LiveMetalAdapter *adapter, char *reason,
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
Eu4Status eu4_live_metal_resolve_texture(
    Eu4LiveMetalAdapter *adapter, uint32_t target_index,
    const void *engine_texture_ptr, uint32_t width, uint32_t height,
    char *reason, size_t reason_size);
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

/* Submit, verify completion and retain the boundary image. */
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);
Eu4Status eu4_live_metal_commit_pending(Eu4LiveMetalAdapter *a, char *r, size_t n);
void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out);

#ifdef EU4_LIVE_TESTING
size_t eu4_live_test_active_adapters(void);
void eu4_live_test_set_fault(int stage);
void eu4_live_test_set_later_present_index(Eu4LiveMetalAdapter *adapter,
                                           uint32_t index);
#endif

#ifdef __cplusplus
}
#endif
#endif

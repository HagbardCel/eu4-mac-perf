#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

/* Exclusive live Metal adapter. Pure-C++-compatible for engine reconstruction
 * callers while Objective-C++ owns Metal/CAMetalLayer.
 *
 * E.3a covers adoption, the empty incremental seed and the fallback texture.
 * E.3b adds the default back buffer, the target registry and the boundary
 * checkpoint. Buffers, sampled textures and shader admission are admitted only
 * when a reached engine path demands them. */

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

typedef enum {
    EU4_LIVE_TARGET_ANY = 0,
    EU4_LIVE_TARGET_DEFAULT_BACKBUFFER,
    EU4_LIVE_TARGET_OFFSCREEN
} Eu4LiveTargetRole;

/* Scientific boundary selector. It matches the REACHED engine operation,
 * independent of whether `omit_selected_op` suppresses encoding. */
typedef struct {
    bool enabled;
    Eu4OperationKind op_kind;   /* EU4_OP_CLEAR or EU4_OP_DRAW */
    Eu4LiveTargetRole target_role;
    uint32_t match_ordinal;     /* 1-based ordinal among matching operations */
    bool omit_selected_op;      /* paired causal-omission control */
} Eu4LiveCheckpointSelector;

typedef struct {
    const char *checkpoint_out_dir;  /* required when the selector is enabled */
    Eu4LiveCheckpointSelector checkpoint;
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    bool checkpoint_reached;
    bool terminal_failure;
    uint32_t checkpoint_width;
    uint32_t checkpoint_height;
    char checkpoint_kind[32];        /* "integration" or "causal" */
    char checkpoint_image[64];
    char checkpoint_image_sha256[65];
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
Eu4Status eu4_live_metal_create_texture(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        const Eu4Texture *texture,
                                        uint32_t *out_index, char *reason,
                                        size_t reason_size);
uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter);
int eu4_live_metal_settings_walk(int count, void *settings);

/* The lazily materialized default back buffer. `engine_ptr == NULL` resolves
 * the window-sized default target; a non-null pointer must be a registered
 * engine target header. */
void eu4_live_metal_set_backbuffer_size(Eu4LiveMetalAdapter *adapter,
                                        uint32_t width, uint32_t height);
Eu4Status eu4_live_metal_resolve_target(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr,
                                        uint32_t *out_target_index,
                                        char *reason, size_t reason_size);

/* Reserve-before-publish buffer creation. The registry entry appears only
 * after the backend allocation succeeds. */
Eu4Status eu4_live_metal_create_buffer(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr, Eu4Bytes payload,
                                       bool index_buffer, uint32_t *out_index,
                                       char *reason, size_t reason_size);
Eu4Status eu4_live_metal_destroy_buffer(Eu4LiveMetalAdapter *adapter,
                                        const void *engine_ptr, char *reason,
                                        size_t reason_size);
uint32_t eu4_live_metal_lookup_buffer(const Eu4LiveMetalAdapter *adapter,
                                      const void *engine_ptr);

/* Reserve-before-publish target creation for an offscreen engine target. The
 * registry entry appears only after the backend allocation succeeds. */
Eu4Status eu4_live_metal_create_target(Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr,
                                       const Eu4Target *target, bool sampleable,
                                       uint32_t *out_target_index,
                                       int32_t *out_color_texture_index,
                                       char *reason, size_t reason_size);
/* Retires the target and every sampled alias atomically. */
Eu4Status eu4_live_metal_destroy_texture_or_target(Eu4LiveMetalAdapter *adapter,
                                                   const void *engine_ptr,
                                                   char *reason,
                                                   size_t reason_size);

/* Execute one canonical operation on the adapter's current command buffer. */
Eu4Status eu4_live_metal_submit_op(Eu4LiveMetalAdapter *adapter,
                                   const Eu4Operation *op, char *reason,
                                   size_t reason_size);

/* Count one reached candidate and report whether it is the selected boundary.
 * Returns true only for the selected ordinal of the configured kind/role. */
bool eu4_live_metal_checkpoint_selected(Eu4LiveMetalAdapter *adapter,
                                        Eu4OperationKind kind,
                                        Eu4LiveTargetRole role, bool *omit);

/* Submit, verify completion and retain the boundary image. */
Eu4Status eu4_live_metal_checkpoint_readback(Eu4LiveMetalAdapter *adapter,
                                             uint32_t target_index,
                                             const char *label, char *reason,
                                             size_t reason_size);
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

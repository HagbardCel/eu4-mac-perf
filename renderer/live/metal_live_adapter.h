#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

/* Exclusive live Metal adapter: the one backend owner for a bounded live
 * session (docs/plans/stage-e3-exclusive-live-metal-integration.md). Ordinary
 * direct C functions on the opaque adapter pointer — no vtable (T11). The
 * adapter owns the device, the one command queue, the persistent empty seed
 * (T08), the incremental backend resources and the unified resource registry.
 *
 * E.3a implements adopt/shutdown and the fallback-texture creation consumed by
 * the init seam. The reserve-before-allocate registry API, checkpoint and
 * presentation arrive with E.3b/E.3c; declaring them before their owners exist
 * would expose nominal support for partially implemented functionality. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include "metal/backend.h"
#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Eu4LiveMetalAdapter Eu4LiveMetalAdapter;

/* Scientific observation selector (T15): matches the REACHED engine operation,
 * independent of whether omit_selected_op suppresses encoding. Admitted in
 * E.3b with the checkpoint path. */
typedef enum {
    EU4_LIVE_TARGET_ANY = 0,
    EU4_LIVE_TARGET_DEFAULT_BACKBUFFER,
    EU4_LIVE_TARGET_OFFSCREEN
} Eu4LiveTargetRole;

typedef struct {
    bool enabled;
    Eu4OperationKind op_kind;          /* EU4_OP_CLEAR or EU4_OP_DRAW */
    Eu4LiveTargetRole target_role;     /* default back buffer vs offscreen */
    uint32_t match_ordinal;            /* 1-based ordinal among matching ops */
    bool omit_selected_op;             /* paired causal omission control */
} Eu4LiveCheckpointSelector;

/* Operator-prepared live configuration (EU4_METAL_LIVE_CONFIG). The shim owns
 * the parsed copy and the report path; the adapter reads only what its current
 * scope admits. prepared_program_dir is required only for a shader-dependent
 * run (E.3b). */
typedef struct {
    const char *prepared_program_dir;
    const char *checkpoint_out_dir;
    Eu4LiveCheckpointSelector checkpoint;
    uint32_t present_drain_timeout_ms;
} Eu4LiveMetalConfig;

typedef struct {
    uint64_t ops_executed;
    uint64_t frames_committed;
    uint64_t frames_gpu_completed;
    uint64_t frames_presented;         /* synced via lock in addPresentedHandler: */
    double last_presented_time;        /* <0 if not yet presented */
    bool checkpoint_reached;
    bool stopped_on_unsupported;
    bool terminal_failure;
    char stop_reason[512];
} Eu4LiveMetalReport;

/* Lifecycle (owns the persistent empty seed until shutdown — T08). The
 * handed-off child-view CAMetalLayer comes from the window handoff; a nil
 * layer refuses init (metal-init-interface.md). */
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer, const Eu4LiveMetalConfig *config,
                               Eu4LiveMetalAdapter **out, char *reason,
                               size_t reason_size);
/* Releases the GPU resources, retires the registry and releases the seed
 * resources exactly once, then releases the adapter struct: the caller must
 * not use the pointer afterwards. Safe as the partial-init abandon path (a
 * partially adopted adapter is abandoned through this same entry). */
void eu4_live_metal_shutdown(Eu4LiveMetalAdapter *adapter);
void eu4_live_metal_get_report(const Eu4LiveMetalAdapter *adapter,
                               Eu4LiveMetalReport *out);

/* Init-seam services consumed by renderer/engine/gfx_init_metal through the
 * live shim. create_fallback reserves the registry slot before any backend
 * allocation (U07) and uploads the audited 4x4 all-ones substitute image.
 * create_depth_state accepts only the B1 default description. */
void *eu4_live_metal_device(Eu4LiveMetalAdapter *adapter);
void *eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                        const uint8_t description[0x28]);
int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_header,
                                   uint32_t *texture_index, char *reason,
                                   size_t reason_size);
uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter);
/* The _GfxGetGraphicsSettings replacement probe: a temporary device owned by
 * this call, released before return (metal-init-interface.md). */
int eu4_live_metal_settings_walk(int count, void *settings);

#ifdef __cplusplus
}
#endif
#endif
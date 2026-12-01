#ifndef EU4_METAL_BACKEND_H
#define EU4_METAL_BACKEND_H

/* Metal backend: one draw operation from the same typed workload the OpenGL
 * backend consumes. Preparation assumes the workload passed
 * eu4_workload_validate and only refuses the narrower Metal subset.
 *
 * Resource preparation and resource ownership are Metal's. The adapter owns
 * the device, the command queue and command submission; gl-style context and
 * presentation concerns have no Metal counterpart.
 *
 * Probe: this backend implements the pipeline features required by the
 * qualified seeded Sprite draw. Anything else is EU4_UNSUPPORTED with a
 * reason, never an approximation.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stddef.h>
#include <stdint.h>

#import <Metal/Metal.h>

#include "workload.h"
#include "program.h"

typedef struct Eu4MetalResources Eu4MetalResources;

/* Prepare resources from an already validated workload. Backend admission runs
 * before any Metal object is allocated and refuses valid operations this
 * implementation cannot execute faithfully.
 *
 * The returned resources belong to `workload` and are the execution handle;
 * the caller must keep that workload and its descriptors immutable until
 * metal_release(). */
/* A NULL program selects the manually reconstructed implementation admitted
 * by shader identity; otherwise the supplied program must implement exactly
 * this workload's original shader identities and resource contract. */
Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *program,
                        Eu4MetalResources **out, char *reason,
                        size_t reason_size);

/* Encode the draw into `command`. The caller commits and waits. The prepared
 * resources are the execution handle and identify their workload. */
Eu4Status metal_draw(Eu4MetalResources *resources, id<MTLCommandBuffer> command,
                     char *reason, size_t reason_size);

/* The actual render target, so the calling adapter reads what was rendered
 * instead of trusting a backend-provided copy. Rows are top-left. */
id<MTLTexture> metal_target_texture(Eu4MetalResources *resources);

void metal_release(Eu4MetalResources *resources);

#ifdef __cplusplus
}
#endif
#endif
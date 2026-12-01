#ifndef EU4_METAL_BACKEND_H
#define EU4_METAL_BACKEND_H

/* Metal backend: one draw operation from the same typed workload the OpenGL
 * backend consumes. Preparation assumes the workload passed
 * eu4_workload_validate and only refuses the narrower Metal subset.
 *
 * Resource preparation and resource ownership are Metal's. The adapter owns
 * the device, the command queue, command submission and readback.
 *
 * The executable program is described by `Eu4MetalProgram`. A NULL program
 * selects the manually reconstructed program admitted by the verified
 * original GLSL identities; a supplied program carries a translated
 * implementation of the same original program. The description is derived
 * executable data, not captured rendering state, and is not serialized as part
 * of the workload.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#import <Metal/Metal.h>

#include "workload.h"

/* Metal's vertex attribute and resource index domain is 0..30. */
#define EU4_METAL_MAX_LOCATION 30u
#define EU4_METAL_NO_BINDING UINT32_MAX

typedef struct {
    /* Metal Shading Language bytes for each stage. */
    Eu4Bytes vertex;
    Eu4Bytes fragment;
    char vertex_entry[EU4_NAME_CAP];
    char fragment_entry[EU4_NAME_CAP];
    /* SHA-256 of the original GLSL sources this implementation belongs to. */
    char vertex_identity[EU4_HASH_CAP];
    char fragment_identity[EU4_HASH_CAP];
    /* Required vertex interface: one bit and one component count per captured
     * attribute location. An empty name means location-only linkage (the
     * manually reconstructed Sprite program); a nonempty name must equal the
     * captured attribute name at that location. */
    uint32_t attribute_mask;
    char attribute_names[EU4_METAL_MAX_LOCATION + 1][EU4_NAME_CAP];
    uint8_t attribute_components[EU4_METAL_MAX_LOCATION + 1];
    /* One optional captured constant block and one optional sampled texture.
     * `constants_binding` is EU4_METAL_NO_BINDING when unused. Sampling state
     * is captured on the workload's texture binding record. */
    uint32_t constants_binding;
    uint32_t constants_consumed;
    bool has_sampler;
    char sampler_name[EU4_NAME_CAP];
    uint32_t sampler_unit;
    uint32_t sampler_index;
} Eu4MetalProgram;

typedef struct Eu4MetalResources Eu4MetalResources;

/* Prepare resources from an already validated workload. A NULL `program`
 * selects the manually reconstructed implementation. Backend admission runs
 * before any Metal object is allocated and refuses valid operations this
 * implementation cannot execute faithfully. */
Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *program,
                        Eu4MetalResources **out, char *reason,
                        size_t reason_size);

/* Encode the draw into `command`. The prepared resources are the execution
 * handle and identify their workload. The caller commits and waits. */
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

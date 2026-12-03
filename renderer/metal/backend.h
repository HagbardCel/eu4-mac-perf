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

/* Metal's vertex-attribute and buffer index domain is 0..30; its direct
 * sampler argument table is 0..15. */
#define EU4_METAL_MAX_BUFFER_INDEX 30u
#define EU4_METAL_MAX_SAMPLER_INDEX 15u
#define EU4_METAL_NO_BINDING UINT32_MAX
/* The one deterministic buffer index of a translated program's derived
 * ordinary-uniform block. */
#define EU4_METAL_UNIFORM_BINDING 30u

/* One required vertex input at its captured location. `components == 0` means
 * the location is absent. The manually reconstructed Sprite program uses
 * location-only linkage (empty name); a supplied program must name every
 * required attribute so its linkage is verifiable against the workload. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint8_t components;
} Eu4MetalAttribute;

/* One shader-visible sampler at its Metal texture and sampler index. An empty
 * name denotes an unused unit. */
typedef struct {
    char name[EU4_NAME_CAP];
} Eu4MetalSampler;

/* One ordinary translated uniform member in the derived layout. `stages` is the
 * source-reference-derived required stage mask. `array_length == 0` is a
 * non-array scalar/vector; a positive value is a one-dimensional array whose
 * elements each occupy one 16-byte slot. `components` is the float component
 * width of one element and `offset` its starting byte offset. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint32_t components;
    uint32_t stages;
    uint32_t offset;
    uint32_t array_length;
} Eu4MetalUniform;

typedef struct {
    /* Metal Shading Language bytes for each stage. */
    Eu4Bytes vertex;
    Eu4Bytes fragment;
    char vertex_entry[EU4_NAME_CAP];
    char fragment_entry[EU4_NAME_CAP];
    /* SHA-256 of the original GLSL sources this implementation belongs to. */
    char vertex_identity[EU4_HASH_CAP];
    char fragment_identity[EU4_HASH_CAP];
    Eu4MetalAttribute attributes[EU4_METAL_MAX_BUFFER_INDEX + 1];
    /* Sampled textures at their captured units in the Metal sampler domain. */
    Eu4MetalSampler samplers[EU4_METAL_MAX_SAMPLER_INDEX + 1];
    /* The reconstructed Sprite program's captured constant block. A supplied
     * translated program consumes no constant block; `constants_binding` is
     * EU4_METAL_NO_BINDING for it. */
    uint32_t constants_binding;
    uint32_t constants_consumed;
    /* Borrowed ordinary-uniform members and their single derived buffer index.
     * A supplied program without ordinary uniforms has no members and
     * `uniform_binding == EU4_METAL_NO_BINDING`. */
    const Eu4MetalUniform *uniforms;
    size_t uniform_count;
    uint32_t uniform_binding;
} Eu4MetalProgram;

typedef struct Eu4MetalResources Eu4MetalResources;

/* Prepare resources from an already validated workload. A NULL `program`
 * selects the manually reconstructed implementation.
 *
 * Structural program admission runs before any Metal object is allocated.
 * Compilation, resource creation and executable-interface admission necessarily
 * follow, and can still refuse the operation before any draw is encoded. The
 * caller must keep `workload` and the program's borrowed bytes immutable and
 * alive until metal_release(). */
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

#ifndef EU4_METAL_PROGRAM_H
#define EU4_METAL_PROGRAM_H

/* The executable Metal program derived from one original GLSL program.
 *
 * This is not another rendering workload. `Eu4Workload` remains the sole
 * representation of captured rendering state: target, state, attributes,
 * uniforms, textures, constants and the draw. The program description carries
 * only what cannot be represented in the original GL state: Metal source
 * bytes, entry points and the Metal binding indices the generated or
 * reconstructed implementation expects.
 *
 * The description is borrowed data, in the style of `Eu4Workload`. The
 * producer (the native adapter, for a translated artifact, or the backend
 * itself, for the manually reconstructed Sprite program) keeps it alive for
 * the duration of `metal_prepare_program`.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stddef.h>
#include <stdint.h>

#import <Metal/Metal.h>

#include "backend.h"
#include "workload.h"

/* Metal's vertex attribute and resource index domain is 0..30. */
#define EU4_METAL_MAX_LOCATION 30u
#define EU4_METAL_NO_BINDING UINT32_MAX
#define EU4_METAL_MAX_SAMPLERS 8u

typedef struct {
    char name[EU4_NAME_CAP];   /* original sampler name, as captured */
    uint32_t unit;             /* captured GL texture unit */
    uint32_t index;            /* Metal texture and sampler index */
} Eu4MetalSamplerBinding;

typedef struct {
    Eu4Bytes vertex;                    /* MSL source for the vertex stage */
    Eu4Bytes fragment;                  /* MSL source for the fragment stage */
    char vertex_entry[EU4_NAME_CAP];
    char fragment_entry[EU4_NAME_CAP];
    uint32_t attribute_mask;            /* required vertex locations, bit set */
    uint32_t constants_binding;         /* Metal buffer index, or NO_BINDING */
    uint32_t constants_consumed;        /* prefix of the captured block read */
    Eu4MetalSamplerBinding samplers[EU4_METAL_MAX_SAMPLERS];
    size_t sampler_count;
} Eu4MetalProgram;

/* Prepare the workload with a supplied program description. A NULL program
 * selects the manually reconstructed program admitted by shader identity, so
 * the qualified Sprite workload needs no artifact. */
Eu4Status metal_prepare_program(id<MTLDevice> device, const Eu4Workload *workload,
                                const Eu4MetalProgram *program,
                                Eu4MetalResources **out, char *reason,
                                size_t reason_size);

#ifdef __cplusplus
}
#endif
#endif

#ifndef EU4_METAL_PROGRAM_H
#define EU4_METAL_PROGRAM_H

/* The executable Metal program derived from one original GLSL program.
 *
 * This is not another rendering workload. `Eu4Workload` remains the sole
 * representation of captured rendering state: target, state, attributes,
 * uniforms, textures, constants and the draw. The program description carries
 * only what cannot be represented in the original GL state: Metal source
 * bytes, entry points, the original shader identities it implements, and the
 * Metal binding indices the generated or reconstructed implementation
 * expects.
 *
 * The description is borrowed data, in the style of `Eu4Workload`. The
 * producer (the native adapter, for a translated artifact, or the backend
 * itself, for the manually reconstructed Sprite program) keeps it alive for
 * the duration of `metal_prepare`.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "workload.h"

/* Metal's vertex attribute and resource index domain is 0..30. */
#define EU4_METAL_MAX_LOCATION 30u
#define EU4_METAL_NO_BINDING UINT32_MAX

typedef struct {
    char name[EU4_NAME_CAP];   /* original sampler name, as captured */
    uint32_t unit;             /* captured GL texture unit */
    uint32_t index;            /* Metal texture and sampler index */
} Eu4MetalSamplerBinding;

typedef struct {
    Eu4Bytes vertex;                    /* MSL source for the vertex stage */
    Eu4Bytes fragment;                  /* MSL source for the fragment stage */
    char vertex_identity[EU4_HASH_CAP]; /* original GLSL identities */
    char fragment_identity[EU4_HASH_CAP];
    char vertex_entry[EU4_NAME_CAP];
    char fragment_entry[EU4_NAME_CAP];
    uint32_t attribute_mask;            /* required vertex locations, bit set */
    uint32_t constants_binding;         /* Metal buffer index, or NO_BINDING */
    uint32_t constants_consumed;        /* prefix of the captured block read */
    bool has_sampler;                   /* at most one sampled texture exists */
    Eu4MetalSamplerBinding sampler;
} Eu4MetalProgram;

#ifdef __cplusplus
}
#endif
#endif

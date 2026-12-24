#ifndef EU4_METAL_BACKEND_H
#define EU4_METAL_BACKEND_H

/* Metal backend: ordered execution of the same typed workload the OpenGL
 * backend consumes. A single draw is the one-operation special case.
 * Preparation assumes the workload passed eu4_workload_validate and only
 * refuses the narrower Metal subset.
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
/* Per-draw orientation parameters for target-backed translated samplers. */
#define EU4_METAL_TARGET_SAMPLING_BINDING 27u

/* One required vertex input at its captured location. `components == 0` means
 * the location is absent. The manually reconstructed Sprite program uses
 * location-only linkage (empty name); a supplied program must name every
 * required attribute so its linkage is verifiable against the workload. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint8_t components;
} Eu4MetalAttribute;

/* One shader-visible sampler at its Metal texture and sampler index. An empty
 * name denotes an unused unit. `flip_v` records that the translated program
 * samples a render-target-backed texture whose native row origin is the top
 * while the original GLSL coordinate origin is the bottom. The derived stage
 * uses the corresponding draw parameters to reflect V. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint32_t stages;
    bool cube;
    bool flip_v;
} Eu4MetalSampler;

/* One ordinary translated uniform member in the derived layout. `stages` is the
 * source-reference-derived required stage mask. `array_length == 0` is a
 * non-array scalar/vector; a positive value is a one-dimensional array whose
 * elements each occupy one 16-byte slot. `components` is the float component
 * width of one element and `offset` its starting byte offset.
 * `captured_elements` is the captured active prefix: the original executable's
 * active interface proves that elements beyond it are never read, so the
 * derived block retains `array_length` slots and packs only the captured
 * prefix. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint32_t components;
    uint32_t stages;
    uint32_t offset;
    uint32_t array_length;
    uint32_t captured_elements;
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

/* Prepare resources from an already validated workload. `programs` is indexed
 * by canonical program-table index and may contain NULL entries: a NULL entry
 * selects the manually reconstructed implementation, which is admitted only
 * when the original shader identities match exactly. `program_count` is the
 * workload's program-table length (one for the single-draw form).
 *
 * Structural program admission runs before any Metal object is allocated.
 * Compilation, resource creation and executable-interface admission necessarily
 * follow, and can still refuse the workload before any operation is encoded.
 * The caller must keep `workload` and every supplied program's borrowed bytes
 * immutable and alive until metal_release(). */
Eu4Status metal_prepare(id<MTLDevice> device, const Eu4Workload *workload,
                        const Eu4MetalProgram *const *programs,
                        size_t program_count, Eu4MetalResources **out,
                        char *reason, size_t reason_size);

/* An empty incremental seed declares zero targets and programs and uses
 * UINT32_MAX as its output index. Keep the seed and its borrowed data alive
 * and immutable until metal_release(). */
Eu4Status metal_prepare_incremental(id<MTLDevice> device,
                                   const Eu4Workload *workload,
                                   const Eu4MetalProgram *const *programs,
                                   size_t program_count,
                                   Eu4MetalResources **out, char *reason,
                                   size_t reason_size);

/* Execute the next operation in workload order. The single-draw form is the
 * one-operation special case: callers execute index 0. Only the next admissible
 * operation may execute; a failure is sticky and prevents any successor. The
 * first admitted operation binds the command buffer, which must remain
 * encodable until the frame boundary explicitly reassociates a submitted
 * successor and every operation has been submitted; the caller owns submission
 * and completion. A rejected index does not bind or advance. */
Eu4Status metal_execute_operation(Eu4MetalResources *resources, size_t index,
                                  id<MTLCommandBuffer> command, char *reason,
                                  size_t reason_size);

/* Release the one command buffer bound to a prepared execution after the
 * adapter has submitted it and observed successful completion. */
Eu4Status metal_complete_submission(Eu4MetalResources *resources,
                                    id<MTLCommandBuffer> command, char *reason,
                                    size_t reason_size);

/* Execute the one interior frame boundary: advance the operation cursor and
 * bind the next frame's command buffer. The preceding submission must have
 * been completed and released, the operation must be the next admissible frame
 * boundary, and the successor must still be encodable. */
Eu4Status metal_frame_transition(Eu4MetalResources *resources, size_t index,
                                 id<MTLCommandBuffer> command, char *reason,
                                 size_t reason_size);

/* Incremental execution: create resources after preparation and execute newly
 * supplied typed operations without a future operation array. Allocations earn
 * distinct, non-recycled indices; a destroyed index stays dead. The seed
 * workload declares the programs and targets and remains alive until
 * metal_release(); supplied dynamic upload payloads need not: creation copies
 * the descriptor metadata, the level descriptors and, for an index buffer, the
 * effective index bytes. */
Eu4Status metal_incremental_create_buffer(Eu4MetalResources *resources,
                                          Eu4Bytes payload, bool index_buffer,
                                          uint32_t *index, char *reason,
                                          size_t reason_size);
Eu4Status metal_incremental_create_texture(Eu4MetalResources *resources,
                                           const Eu4Texture *texture,
                                           uint32_t *index, char *reason,
                                           size_t reason_size);
/* Dynamic programs copy their complete source and executable descriptors.
 * Their indices remain live until metal_release (no destruction or relink). */
Eu4Status metal_incremental_create_program(
    Eu4MetalResources *resources, const Eu4Program *program,
    const Eu4MetalProgram *metal_program, uint32_t *index, char *reason,
    size_t reason_size);

/* Input color_texture must be -1. A sampleable target exposes one texture
 * index for the same storage. Destroy the target to retire both indices. */
Eu4Status metal_incremental_create_target(
    Eu4MetalResources *resources, const Eu4Target *target, bool sampleable,
    uint32_t *target_index, int32_t *color_texture_index, char *reason,
    size_t reason_size);
Eu4Status metal_incremental_destroy_target(Eu4MetalResources *resources,
                                           uint32_t target_index, char *reason,
                                           size_t reason_size);
/* Copy the source target's colour storage into a live texture's level zero
 * origin on the existing command buffer, preserving encoder order. */
Eu4Status metal_incremental_resolve_texture(
    Eu4MetalResources *resources, uint32_t target_index, uint32_t texture_index,
    uint32_t width, uint32_t height, id<MTLCommandBuffer> command, char *reason,
    size_t reason_size);

/* Commands must retain encoded resource references. The caller owns submission,
 * completion and synchronization before external consumption of the contents. */
Eu4Status metal_incremental_execute(Eu4MetalResources *resources,
                                    const Eu4Operation *operation,
                                    id<MTLCommandBuffer> command, char *reason,
                                    size_t reason_size);
/* Release the incremental submission after the adapter observed completion.
 * No future frame operation is required. */
Eu4Status metal_incremental_complete(Eu4MetalResources *resources,
                                     id<MTLCommandBuffer> command, char *reason,
                                     size_t reason_size);

/* The actual render target, so the calling adapter reads what was rendered
 * instead of trusting a backend-provided copy. Rows are top-left. A returned
 * texture conveys storage availability; the caller checks GPU completion. */
id<MTLTexture> metal_target_texture(Eu4MetalResources *resources,
                                    uint32_t target_index);

/* Make one target's declared initialization available for readback on the
 * existing command buffer and return its persistent colour texture. The lazy
 * initialization model is unchanged: this is the same ensure_target_initialized
 * the first real operation uses. It never allocates a replacement attachment,
 * creates or submits another command buffer, or reinitializes an already
 * initialized target.
 *
 * The call associates the resource with `command` under the same one-command-
 * buffer rule as execution; another buffer is EU4_INVALID_INPUT. A resource
 * whose execution already failed is refused. A failure while encoding the
 * declared initialization is sticky and prevents later execution and readback;
 * ordinary argument rejection is not sticky. The adapter owns the encoded
 * readback and submission. */
Eu4Status metal_prepare_readback(Eu4MetalResources *resources,
                                 uint32_t target_index,
                                 id<MTLCommandBuffer> command,
                                 id<MTLTexture> *texture, char *reason,
                                 size_t reason_size);

void metal_release(Eu4MetalResources *resources);

#ifdef __cplusplus
}
#endif
#endif

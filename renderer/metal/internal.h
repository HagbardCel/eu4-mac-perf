#ifndef EU4_METAL_INTERNAL_H
#define EU4_METAL_INTERNAL_H

/* Internal Metal backend declarations shared by renderer/metal and renderer/live without
 * mutating the trusted external backend ABI (renderer/metal/backend.h). */

#ifdef __OBJC__
#import <Metal/Metal.h>

#include "metal/backend.h"

#ifdef __cplusplus
extern "C" {
#endif

id<MTLDepthStencilState> metal_new_depth_stencil_state(
    id<MTLDevice> device, const Eu4State *state, bool with_stencil,
    bool preserve_disabled_masks);

Eu4Status metal_prepare_observed(id<MTLDevice> device, const Eu4Workload *workload,
                                const Eu4MetalProgram *const *programs, size_t program_count,
                                const Eu4ObservationSchedule *schedule, Eu4MetalResources **out,
                                char *reason, size_t reason_size);

uint32_t metal_texture_format(Eu4MetalResources *resources, uint32_t texture_index,
                              bool *target_backed);
bool metal_target_drawable(Eu4MetalResources *resources, uint32_t target_index);

Eu4Status metal_incremental_encode_target_readback(
    Eu4MetalResources *resources, uint32_t target_index,
    id<MTLCommandBuffer> command, id<MTLBuffer> *buffer_out,
    NSString **layout, char *reason, size_t reason_size);

static inline Eu4Operation metal_resolve_operation(uint32_t source, uint32_t destination,
                                                   uint32_t width, uint32_t height) {
    Eu4Operation op = {};
    op.kind = EU4_OP_TRANSFER;
    Eu4Transfer *transfer = &op.value.transfer;
    transfer->source_target = source;
    transfer->dst_is_texture = true;
    transfer->destination_target = EU4_NO_TARGET;
    transfer->destination_texture = destination;
    transfer->mask = EU4_CLEAR_COLOR;
    transfer->filter = 0x2600;
    transfer->src_rect[2] = transfer->dst_rect[2] = (int32_t)width;
    transfer->src_rect[3] = transfer->dst_rect[3] = (int32_t)height;
    return op;
}

id<MTLTexture> metal_texture(Eu4MetalResources *resources,
                             uint32_t texture_index);

#ifdef __cplusplus
}
#endif

#endif

#endif

#ifndef EU4_METAL_INTERNAL_H
#define EU4_METAL_INTERNAL_H

/* Internal Metal backend declarations and command-submission helper shared
 * across renderer/metal, renderer/adapter_metal, and renderer/live without
 * mutating the trusted external backend ABI (renderer/metal/backend.h). */

#ifdef __OBJC__
#import <Metal/Metal.h>

#include <stdio.h>

#include "metal/backend.h"

#ifdef __cplusplus
extern "C" {
#endif

id<MTLDepthStencilState> metal_new_depth_stencil_state(
    id<MTLDevice> device, const Eu4State *state, bool with_stencil,
    bool preserve_disabled_masks);

id<MTLTexture> metal_texture(Eu4MetalResources *resources,
                             uint32_t texture_index);

#ifdef __cplusplus
}
#endif

static inline Eu4Status eu4_metal_submit_command(id<MTLCommandBuffer> command,
                                                 char *reason,
                                                 size_t reason_size) {
    if (command == nil) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "no Metal command buffer is available");
        }
        return EU4_EXECUTION_ERROR;
    }
    [command commit];
    [command waitUntilCompleted];
    if (command.status != MTLCommandBufferStatusCompleted) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "Metal command buffer status %ld",
                     (long)command.status);
        }
        return EU4_EXECUTION_ERROR;
    }
    if (command.error != nil) {
        if (reason != NULL && reason_size > 0) {
            snprintf(reason, reason_size, "Metal command buffer error: %s",
                     command.error.localizedDescription.UTF8String);
        }
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}
#endif

#endif

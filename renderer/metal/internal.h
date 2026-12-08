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

id<MTLTexture> metal_texture(Eu4MetalResources *resources,
                             uint32_t texture_index);

#ifdef __cplusplus
}
#endif

#endif

#endif

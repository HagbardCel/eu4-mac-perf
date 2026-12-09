// Shared Metal submission and direct target readback (E.3b extraction).
// Rendering semantics stay in the backend; this owns only the common
// command-completion check and retained-output byte path.

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdio.h>

#include "adapter_metal_common.h"

#include "metal/backend.h"
#include "adapter_io.h"
#include "sha256.h"

Eu4Status eu4_metal_submit_command(id<MTLCommandBuffer> command, char *reason,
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

Eu4Status eu4_metal_readback_target(id<MTLTexture> texture, uint32_t width,
                                    uint32_t height, const char *out_dir,
                                    const char *filename, char *digest,
                                    char *reason, size_t reason_size) {
    return readback_named(
        width, height, out_dir, filename,
        [&](uint8_t *pixels) {
            if (texture == nil || texture.storageMode != MTLStorageModeShared ||
                texture.width != width || texture.height != height) {
                snprintf(reason, reason_size,
                         "the colour target is not directly readable");
                return EU4_UNSUPPORTED;
            }
            [texture getBytes:pixels bytesPerRow:(NSUInteger)width * 4u
                  fromRegion:MTLRegionMake2D(0, 0, width, height)
                 mipmapLevel:0];
            if (digest != NULL &&
                !eu4_sha256_bytes(pixels, (size_t)width * height * 4u, digest)) {
                snprintf(reason, reason_size, "cannot hash the retained image");
                return EU4_EXECUTION_ERROR;
            }
            return EU4_OK;
        },
        reason, reason_size);
}

Eu4Status eu4_metal_submit_and_read_digest(
    Eu4MetalResources *resources, id<MTLCommandBuffer> command, uint32_t target,
    uint32_t width, uint32_t height, const char *out_dir,
    const char *filename, char *digest, uint32_t *submissions, char *reason,
    size_t reason_size) {
    id<MTLTexture> texture = nil;
    Eu4Status status = metal_prepare_readback(resources, target, command,
                                              &texture, reason, reason_size);
    if (status == EU4_OK) {
        status = eu4_metal_submit_command(command, reason, reason_size);
    }
    if (status == EU4_OK) {
        if (submissions != NULL) (*submissions)++;
        status = metal_incremental_complete(resources, command, reason,
                                            reason_size);
    }
    if (status == EU4_OK) {
        status = eu4_metal_readback_target(texture, width, height, out_dir,
                                           filename, digest, reason,
                                           reason_size);
    }
    return status;
}

/* Metal execution adapter: one implementation for development and trust. */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "metal/backend.h"

static Eu4Status write_result(const char *out_dir, const void *bytes, size_t size,
                              char *reason, size_t reason_size) {
    NSString *directory = [NSString stringWithUTF8String:out_dir];
    NSData *body = [NSData dataWithBytes:bytes length:size];
    if (![body writeToFile:[directory stringByAppendingPathComponent:@"result.bgra"]
               atomically:NO]) {
        snprintf(reason, reason_size, "cannot write result.bgra");
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

Eu4Status eu4_replay_metal(const Eu4Workload *workload, const char *out_dir,
                           Eu4MetalIdentity *identity, char *reason,
                           size_t reason_size) {
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        snprintf(reason, reason_size, "no Metal device is available");
        return EU4_UNSUPPORTED;
    }
    if (identity != NULL) {
        snprintf(identity->device, sizeof(identity->device), "%s",
                 (device.name ?: @"unknown").UTF8String);
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    Eu4MetalResources *resources = NULL;
    Eu4Status status = metal_prepare(device, workload, &resources, reason, reason_size);
    if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        status = metal_draw(workload, resources, command, reason, reason_size);
        if (status == EU4_OK) {
            [command commit];
            [command waitUntilCompleted];
            if (command.status != MTLCommandBufferStatusCompleted) {
                snprintf(reason, reason_size, "Metal command buffer status %ld",
                         (long)command.status);
                status = EU4_EXECUTION_ERROR;
            } else if (command.error != nil) {
                snprintf(reason, reason_size, "Metal command buffer error: %s",
                         command.error.localizedDescription.UTF8String);
                status = EU4_EXECUTION_ERROR;
            }
        }
    }
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK && pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        status = EU4_EXECUTION_ERROR;
    }
    if (status == EU4_OK) {
        /* Read the actual render target, not a candidate-provided copy. */
        id<MTLTexture> target = metal_target_texture(resources);
        if (target == nil || target.storageMode != MTLStorageModeShared) {
            snprintf(reason, reason_size,
                     "the colour target is not directly readable");
            status = EU4_UNSUPPORTED;
        } else {
            [target getBytes:pixels
                 bytesPerRow:(NSUInteger)workload->target.width * 4u
                  fromRegion:MTLRegionMake2D(0, 0, workload->target.width,
                                             workload->target.height)
                 mipmapLevel:0];
        }
    }
    if (status == EU4_OK) {
        status = write_result(out_dir, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    metal_release(resources);
    return status;
}

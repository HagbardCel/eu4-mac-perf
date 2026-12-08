#ifndef EU4_ADAPTER_METAL_COMMON_H
#define EU4_ADAPTER_METAL_COMMON_H

/* Shared Metal submission and target readback used by finite replay and live
 * execution. Exactly one implementation of commit/wait verification and
 * direct shared-target readback. */

#import <Metal/Metal.h>

#include <stddef.h>
#include <stdint.h>

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

Eu4Status eu4_metal_submit_command(id<MTLCommandBuffer> command, char *reason,
                                   size_t reason_size);

/* Read the declared target directly and write `out_dir/filename` as BGRA8
 * top-left rows. `digest` may be NULL; otherwise it receives the SHA-256 of the
 * retained bytes. */
Eu4Status eu4_metal_readback_target(id<MTLTexture> texture, uint32_t width,
                                    uint32_t height, const char *out_dir,
                                    const char *filename, char *digest,
                                    char *reason, size_t reason_size);

#ifdef __cplusplus
}
#endif
#endif

#ifndef EU4_ADAPTER_METAL_COMMON_H
#define EU4_ADAPTER_METAL_COMMON_H

/* Shared Metal submission and target readback used by finite replay and live
 * execution. Exactly one implementation of commit/wait verification and
 * direct shared-target readback. */

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stddef.h>
#include <stdint.h>

#include "metal/backend.h"
#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

/* Parse one translated program artifact. `retained` must outlive the
 * program's borrowed bytes. The directory form reads `program.json` and
 * confines every constituent file below it. */
Eu4Status eu4_metal_load_program_document(NSString *directory,
                                          NSDictionary *document,
                                          size_t uniform_bound,
                                          Eu4MetalProgram *program,
                                          NSMutableArray *retained,
                                          char *reason, size_t reason_size);
/* Read one indexed program document through the confined reader, verify its
 * declared digest, and parse those exact bytes. */
Eu4Status eu4_metal_load_program_file(const char *root, const char *relative,
                                      const char *document_sha256,
                                      size_t uniform_bound,
                                      Eu4MetalProgram *program,
                                      NSMutableArray *retained, char *reason,
                                      size_t reason_size);


Eu4Status eu4_metal_submit_command(id<MTLCommandBuffer> command, char *reason,
                                   size_t reason_size);

/* Encode the read in the producing command before any subsequent writes. */
Eu4Status eu4_metal_encode_readback(id<MTLCommandBuffer> command,
                                   id<MTLTexture> texture, NSUInteger level,
                                   uint32_t width, uint32_t height,
                                   id<MTLBuffer> *buffer_out, NSString **layout,
                                   char *reason, size_t reason_size);

/* Read the declared target directly and write `out_dir/filename` as BGRA8
 * top-left rows. `digest` may be NULL; otherwise it receives the SHA-256 of the
 * retained bytes. */
Eu4Status eu4_metal_readback_target(id<MTLTexture> texture, uint32_t width,
                                    uint32_t height, const char *out_dir,
                                    const char *filename, char *digest,
                                    char *reason, size_t reason_size);

/* The one consequential prepare-readback -> submit -> complete -> retain
 * sequence. `digest` and `submissions` are optional. */
Eu4Status eu4_metal_submit_and_read_digest(
    Eu4MetalResources *resources, id<MTLCommandBuffer> command, uint32_t target,
    uint32_t width, uint32_t height, const char *out_dir,
    const char *filename, char *digest, uint32_t *submissions, char *reason,
    size_t reason_size);

#ifdef __cplusplus
}
#endif
#endif

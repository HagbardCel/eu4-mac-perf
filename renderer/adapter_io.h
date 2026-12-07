#ifndef EU4_ADAPTER_IO_H
#define EU4_ADAPTER_IO_H

/* Shared adapter output, used by both native execution adapters.
 *
 * The rendered image is already in the adapter's readback buffer, so it is
 * written without copying; the adapter keeps ownership of the buffer and frees
 * it after this returns. Shared adapter code is validator-owned; the candidate
 * never supplies it.
 */

#import <Foundation/Foundation.h>

#include <stdio.h>
#include <stdlib.h>

#include "sha256.h"
#include "workload.h"

static inline Eu4Status write_named(const char *out_dir, const char *name,
                             const void *bytes, size_t size, char *reason,
                             size_t reason_size) {
    NSString *directory = [NSString stringWithUTF8String:out_dir];
    NSData *body = [NSData dataWithBytesNoCopy:(void *)bytes length:size
                                  freeWhenDone:NO];
    if (body == nil ||
        ![body writeToFile:[directory stringByAppendingPathComponent:
                             [NSString stringWithUTF8String:name]]
                atomically:NO]) {
        snprintf(reason, reason_size, "cannot write %s", name);
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

static inline Eu4Status write_result(const char *out_dir, const void *bytes, size_t size,
                              char *reason, size_t reason_size) {
    return write_named(out_dir, "result.bgra", bytes, size, reason, reason_size);
}

/* Retain one observed payload with its digest, filename and manifest record.
 * The adapters own their readback (synchronous GL, ordered Metal blit); the
 * backend-independent retention is one implementation. */
static inline Eu4Status retain_observation(
    const char *out_dir, uint32_t operation, uint32_t target, uint32_t width,
    uint32_t height, NSString *origin, const void *bytes, size_t size,
    NSMutableArray *records, char *reason, size_t reason_size) {
    char digest[65] = {0};
    if (!eu4_sha256_bytes(bytes, size, digest)) {
        snprintf(reason, reason_size, "cannot hash an observation");
        return EU4_EXECUTION_ERROR;
    }
    char name[128];
    snprintf(name, sizeof(name), "observation-%s.bgra", digest);
    Eu4Status status = write_named(out_dir, name, bytes, size, reason,
                                   reason_size);
    if (status != EU4_OK) return status;
    [records addObject:@{@"operation": @(operation),
                         @"target": @(target),
                         @"width": @(width),
                         @"height": @(height),
                         @"layout": @"BGRA8",
                         @"origin": origin,
                         @"sha256": @(digest),
                         @"file": @(name)}];
    return EU4_OK;
}

/* One observation manifest writer shared by both adapters. Records are the
 * per-boundary dictionaries each adapter builds after its own readback. */
static inline Eu4Status write_observation_manifest(const char *out_dir,
                                            NSString *execution,
                                            NSArray *records, char *reason,
                                            size_t reason_size) {
    NSDictionary *manifest = @{@"format_version": @1,
                               @"execution": execution,
                               @"observations": records ?: @[]};
    NSData *body = [NSJSONSerialization dataWithJSONObject:manifest
                                                   options:NSJSONWritingPrettyPrinted |
                                                           NSJSONWritingSortedKeys
                                                     error:NULL];
    if (body == nil) {
        snprintf(reason, reason_size, "cannot encode the observation manifest");
        return EU4_EXECUTION_ERROR;
    }
    return write_named(out_dir, "observations.json", body.bytes, body.length,
                       reason, reason_size);
}

/* One CPU readback-buffer lifetime shared by both adapters. The callback owns
 * only the native read; context creation, submission and release stay in the
 * adapter. */
template <class Read>
static inline Eu4Status readback_named(size_t width, size_t height,
                                       const char *out_dir, const char *name,
                                       Read read, char *reason,
                                       size_t reason_size) {
    size_t bytes = width * height * 4u;
    uint8_t *pixels = (uint8_t *)calloc(bytes, 1);
    if (pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        return EU4_EXECUTION_ERROR;
    }
    Eu4Status status = read(pixels);
    if (status == EU4_OK) {
        status = write_named(out_dir, name, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    return status;
}

template <class Read>
static inline Eu4Status readback_result(size_t width, size_t height, const char *out_dir,
                                 Read read, char *reason, size_t reason_size) {
    return readback_named(width, height, out_dir, "result.bgra", read, reason,
                          reason_size);
}

#endif

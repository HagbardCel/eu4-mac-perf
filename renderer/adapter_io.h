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

#include "workload.h"

static Eu4Status write_result(const char *out_dir, const void *bytes, size_t size,
                              char *reason, size_t reason_size) {
    NSString *directory = [NSString stringWithUTF8String:out_dir];
    NSData *body = [NSData dataWithBytesNoCopy:(void *)bytes length:size
                                  freeWhenDone:NO];
    if (body == nil ||
        ![body writeToFile:[directory stringByAppendingPathComponent:@"result.bgra"]
                atomically:NO]) {
        snprintf(reason, reason_size, "cannot write result.bgra");
        return EU4_EXECUTION_ERROR;
    }
    return EU4_OK;
}

/* One CPU readback-buffer lifetime shared by both adapters. The callback owns
 * only the native read; context creation, submission and release stay in the
 * adapter. */
template <class Read>
static Eu4Status readback_result(const Eu4Workload *workload, const char *out_dir,
                                 Read read, char *reason, size_t reason_size) {
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = (uint8_t *)calloc(bytes, 1);
    if (pixels == NULL) {
        snprintf(reason, reason_size, "out of memory for readback");
        return EU4_EXECUTION_ERROR;
    }
    Eu4Status status = read(pixels);
    if (status == EU4_OK) {
        status = write_result(out_dir, pixels, bytes, reason, reason_size);
    }
    free(pixels);
    return status;
}

#endif

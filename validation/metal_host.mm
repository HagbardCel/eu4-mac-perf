/* Trusted Metal replay host.
 *
 * Loads one workload through the validator's own loader, then invokes the
 * candidate's prepare/draw. The host owns the device, the command queue, the
 * completion check and the attachment readback, so a successful GPU execution
 * is established by trusted code rather than reported by the candidate.
 */
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>

#include <stdio.h>
#include <string.h>

#include "metal/backend.h"
#include "workload.h"

static BOOL write_status(NSString *directory, NSDictionary *report) {
    NSData *body = [NSJSONSerialization dataWithJSONObject:report
                                                   options:NSJSONWritingPrettyPrinted |
                                                           NSJSONWritingSortedKeys
                                                     error:NULL];
    return body != nil &&
           [body writeToFile:[directory stringByAppendingPathComponent:@"execution.json"]
                  atomically:NO];
}

static int finish(NSString *directory, Eu4Status status, int code,
                  NSDictionary *extra, NSString *reason) {
    NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:extra ?: @{}];
    report[@"execution"] = status == EU4_OK ? @"completed"
                          : status == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
    if (reason != nil) report[@"reason"] = reason;
    if (write_status(directory, report) == NO) {
        fprintf(stderr, "cannot write execution.json\n");
        return 4;
    }
    return code;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        for (int i = 1; i + 1 < argc; i += 2) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
        }
        if (input == nil || output == nil) {
            fprintf(stderr, "usage: %s --input <dir> --out <dir>\n", argv[0]);
            return 2;
        }
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
        char reason[512] = {0};
        Eu4Workload workload;
        Eu4Status status = eu4_workload_load(input.UTF8String, &workload, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            return finish(output, status, 2, nil,
                          [NSString stringWithUTF8String:reason]);
        }
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        if (device == nil) {
            eu4_workload_release(&workload);
            return finish(output, EU4_UNSUPPORTED, 3, nil,
                          @"no Metal device is available");
        }
        id<MTLCommandQueue> queue = [device newCommandQueue];
        Eu4MetalResources *resources = NULL;
        status = metal_prepare(device, &workload, &resources, reason, sizeof(reason));
        id<MTLCommandBuffer> command = nil;
        if (status == EU4_OK) {
            command = [queue commandBuffer];
            status = metal_draw(&workload, resources, command, reason, sizeof(reason));
            if (status == EU4_OK) {
                [command commit];
                [command waitUntilCompleted];
                if (command.status != MTLCommandBufferStatusCompleted) {
                    snprintf(reason, sizeof(reason), "Metal command buffer status %ld",
                             (long)command.status);
                    status = EU4_EXECUTION_ERROR;
                } else if (command.error != nil) {
                    snprintf(reason, sizeof(reason), "Metal command buffer error: %s",
                             command.error.localizedDescription.UTF8String);
                    status = EU4_EXECUTION_ERROR;
                }
            }
        }
        size_t bytes = (size_t)workload.target.width * workload.target.height * 4u;
        uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
        if (status == EU4_OK) {
            status = metal_read_color(&workload, resources, pixels, reason,
                                      sizeof(reason));
        }
        if (status == EU4_OK) {
            NSData *body = [NSData dataWithBytes:pixels length:bytes];
            [body writeToFile:[output stringByAppendingPathComponent:@"result.bgra"]
                   atomically:NO];
        }
        free(pixels);
        metal_release(resources);
        eu4_workload_release(&workload);

        NSDictionary *extra = @{
            @"gpu": @{@"completed": @(status == EU4_OK),
                      @"device": device.name ?: @"unknown"},
            @"artifact": @{@"file": @"result.bgra", @"bytes": @(bytes),
                           @"layout": @"BGRA8", @"origin": @"top_left"},
        };
        int code = status == EU4_OK ? 0 : status == EU4_UNSUPPORTED ? 3 : 4;
        return finish(output, status, code, extra,
                      [NSString stringWithUTF8String:reason]);
    }
}

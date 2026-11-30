/* Offline replay adapter.
 *
 * Loads one serialized workload, then invokes exactly one backend. Context
 * creation, command submission and readback live here because they are
 * adapter concerns; the backends only own rendering semantics.
 *
 * This is a development tool. Independent qualification compiles the same
 * backend sources into its own trusted host and never trusts this executable.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "gl/backend.h"
#include "gl/context.h"
#include "metal/backend.h"
#include "workload.h"

static void write_report(NSString *directory, NSDictionary *report) {
    NSData *body = [NSJSONSerialization dataWithJSONObject:report
                                                   options:NSJSONWritingPrettyPrinted |
                                                           NSJSONWritingSortedKeys
                                                     error:NULL];
    if (body != nil) {
        [body writeToFile:[directory stringByAppendingPathComponent:@"execution.json"]
               atomically:NO];
    }
}

static int finish(NSString *directory, Eu4Status status, NSString *reason,
                  NSDictionary *detail) {
    NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:detail ?: @{}];
    report[@"execution"] = status == EU4_OK ? @"completed"
                          : status == EU4_UNSUPPORTED ? @"unsupported"
                          : status == EU4_INVALID_INPUT ? @"invalid_input" : @"failed";
    if (reason != nil) report[@"reason"] = reason;
    write_report(directory, report);
    if (status == EU4_OK) return 0;
    if (status == EU4_UNSUPPORTED) return 3;
    if (status == EU4_INVALID_INPUT) return 2;
    return 4;
}

static int run_gl(const Eu4Workload *workload, NSString *directory) {
    char reason[512] = {0};
    Eu4GlContext *context = NULL;
    Eu4Status status = gl_context_create(&context, reason, sizeof(reason));
    if (status != EU4_OK) {
        return finish(directory, status, [NSString stringWithUTF8String:reason], nil);
    }
    gl_context_make_current(context);
    char vendor[256] = {0}, renderer[256] = {0}, version[256] = {0};
    gl_context_identity(vendor, sizeof(vendor), renderer, sizeof(renderer),
                        version, sizeof(version));

    Eu4GlResources *resources = NULL;
    status = gl_prepare(workload, &resources, reason, sizeof(reason));
    if (status == EU4_OK) {
        status = gl_draw(workload, resources, reason, sizeof(reason));
    }
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK) {
        status = gl_read_color(workload, resources, pixels, reason, sizeof(reason));
    }
    if (status == EU4_OK) {
        NSData *body = [NSData dataWithBytes:pixels length:bytes];
        [body writeToFile:[directory stringByAppendingPathComponent:@"result.bgra"]
               atomically:NO];
    }
    free(pixels);
    gl_release(resources);
    gl_context_destroy(context);

    NSMutableDictionary *detail = [NSMutableDictionary dictionaryWithDictionary:@{
        @"backend": @"gl",
        @"driver": @{@"vendor": [NSString stringWithUTF8String:vendor],
                     @"renderer": [NSString stringWithUTF8String:renderer],
                     @"version": [NSString stringWithUTF8String:version]},
    }];
    if (status == EU4_OK) {
        detail[@"artifact"] = @{@"file": @"result.bgra", @"bytes": @(bytes),
                                @"layout": @"BGRA8", @"origin": @"lower_left"};
    }
    return finish(directory, status, [NSString stringWithUTF8String:reason], detail);
}

static int run_metal(const Eu4Workload *workload, NSString *directory) {
    char reason[512] = {0};
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        return finish(directory, EU4_UNSUPPORTED,
                      @"no Metal device is available", nil);
    }
    id<MTLCommandQueue> queue = [device newCommandQueue];
    Eu4MetalResources *resources = NULL;
    Eu4Status status = metal_prepare(device, workload, &resources, reason,
                                     sizeof(reason));
    if (status == EU4_OK) {
        id<MTLCommandBuffer> command = [queue commandBuffer];
        status = metal_draw(workload, resources, command, reason, sizeof(reason));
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
    size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
    uint8_t *pixels = status == EU4_OK ? (uint8_t *)calloc(bytes, 1) : NULL;
    if (status == EU4_OK) {
        status = metal_read_color(workload, resources, pixels, reason, sizeof(reason));
    }
    if (status == EU4_OK) {
        NSData *body = [NSData dataWithBytes:pixels length:bytes];
        [body writeToFile:[directory stringByAppendingPathComponent:@"result.bgra"]
               atomically:NO];
    }
    free(pixels);
    metal_release(resources);

    NSMutableDictionary *detail = [NSMutableDictionary dictionaryWithDictionary:@{
        @"backend": @"metal",
        @"driver": @{@"device": device.name ?: @"unknown"},
        @"gpu": @{@"completed": @(status == EU4_OK)},
    }];
    if (status == EU4_OK) {
        detail[@"artifact"] = @{@"file": @"result.bgra", @"bytes": @(bytes),
                                @"layout": @"BGRA8", @"origin": @"top_left"};
    }
    return finish(directory, status, [NSString stringWithUTF8String:reason], detail);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *backend = nil;
        NSString *input = nil;
        NSString *output = nil;
        for (int i = 1; i + 1 < argc; i += 2) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--backend"]) backend = value;
            else if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
        }
        if (backend == nil || input == nil || output == nil) {
            fprintf(stderr,
                    "usage: %s --backend gl|metal --input <dir> --out <dir>\n",
                    argv[0]);
            return 2;
        }
        NSError *error = nil;
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:&error];
        Eu4Workload workload;
        char reason[512] = {0};
        Eu4Status status = eu4_workload_load(input.UTF8String, &workload, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            return finish(output, status, [NSString stringWithUTF8String:reason], nil);
        }
        int code = [backend isEqualToString:@"gl"]
                       ? run_gl(&workload, output)
                       : [backend isEqualToString:@"metal"] ? run_metal(&workload, output)
                                                            : 2;
        eu4_workload_release(&workload);
        if (code == 2) fprintf(stderr, "unknown backend\n");
        return code;
    }
}

/* Trusted replay host, compiled once per backend.
 *
 * The qualifier builds this file with exactly one of EU4_HOST_GL or
 * EU4_HOST_METAL defined, links the matching adapter and, for OpenGL, the
 * trusted observer. It loads one workload through the validator's own loader,
 * runs the shared native adapter and writes one execution report. Development
 * replay builds the same file, so there is one execution path.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "workload.h"

#if defined(EU4_HOST_GL) == defined(EU4_HOST_METAL)
#error "define exactly one of EU4_HOST_GL or EU4_HOST_METAL"
#endif

#ifdef EU4_HOST_GL
#ifdef __cplusplus
extern "C" {
#endif
void eu4_observer_configure(const char *output_dir, unsigned target_width,
                            unsigned target_height, int omit);
#ifdef __cplusplus
}
#endif
#endif

static NSString *status_name(Eu4Status status) {
    return status == EU4_OK ? @"completed"
         : status == EU4_UNSUPPORTED ? @"unsupported"
         : status == EU4_INVALID_INPUT ? @"invalid_input" : @"failed";
}

static int status_code(Eu4Status status) {
    return status == EU4_OK ? 0
         : status == EU4_UNSUPPORTED ? 3
         : status == EU4_INVALID_INPUT ? 2 : 4;
}

static int finish(NSString *directory, Eu4Status status, NSDictionary *detail,
                  NSString *reason) {
    NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:detail ?: @{}];
    report[@"execution"] = status_name(status);
    report[@"reason"] = reason ?: @"";
    NSData *body = [NSJSONSerialization dataWithJSONObject:report
                                                   options:NSJSONWritingPrettyPrinted |
                                                           NSJSONWritingSortedKeys
                                                     error:NULL];
    if (body == nil ||
        ![body writeToFile:[directory stringByAppendingPathComponent:@"execution.json"]
                atomically:NO]) {
        fprintf(stderr, "cannot write execution.json\n");
        return 4;
    }
    return status_code(status);
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *program = nil;
        NSString *mode = @"draw";
        for (int i = 1; i + 1 < argc; i += 2) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
            else if ([flag isEqualToString:@"--program"]) program = value;
            else if ([flag isEqualToString:@"--mode"]) mode = value;
        }
        if (input == nil || output == nil) {
#ifdef EU4_HOST_GL
            fprintf(stderr, "usage: %s --input <dir> --out <dir> --mode draw|omit\n",
                    argv[0]);
#else
            fprintf(stderr, "usage: %s --input <dir> --out <dir> [--program <artifact>]\n",
                    argv[0]);
#endif
            return 2;
        }
#ifdef EU4_HOST_GL
        if (program != nil) {
            fprintf(stderr, "a derived program artifact applies to the Metal backend only\n");
            return 2;
        }
#endif
        int omit = [mode isEqualToString:@"omit"] ? 1 : 0;
#ifndef EU4_HOST_GL
        (void)omit;
#endif
#ifdef EU4_HOST_GL
        if (omit == 0 && [mode isEqualToString:@"draw"] == NO) {
            fprintf(stderr, "unknown mode\n");
            return 2;
        }
#endif
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
        char reason[512] = {0};
        Eu4Workload workload;
        Eu4Status status = eu4_workload_load(input.UTF8String, &workload, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            eu4_workload_release(&workload);
            return finish(output, status, nil,
                          [NSString stringWithUTF8String:reason]);
        }
        NSDictionary *detail = nil;
#ifdef EU4_HOST_GL
        eu4_observer_configure(output.UTF8String, workload.target.width,
                               workload.target.height, omit);
        Eu4GlIdentity identity = {};
        status = eu4_replay_gl(&workload, output.UTF8String, &identity, reason,
                               sizeof(reason));
        detail = @{@"driver": @{@"vendor": @(identity.vendor),
                                @"renderer": @(identity.renderer),
                                @"version": @(identity.version)}};
#else
        Eu4MetalIdentity identity = {};
        status = program != nil
                     ? eu4_replay_metal_program(&workload, program.UTF8String,
                                                output.UTF8String, &identity,
                                                reason, sizeof(reason))
                     : eu4_replay_metal(&workload, output.UTF8String, &identity,
                                        reason, sizeof(reason));
        detail = @{@"gpu": @{@"completed": @(status == EU4_OK),
                             @"device": @(identity.device)}};
#endif
        eu4_workload_release(&workload);
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason]);
    }
}

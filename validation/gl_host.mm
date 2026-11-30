/* Trusted OpenGL replay host.
 *
 * Replaces the historical control-file CLI. It loads one workload through the
 * validator's own loader, configures the trusted observer, then runs the
 * shared native adapter, which is compiled from this validator revision. The
 * draw submission is therefore observed by the trusted endpoint rather than
 * reported by the candidate.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif
void eu4_observer_configure(const char *output_dir, unsigned target_width,
                            unsigned target_height, int omit);
#ifdef __cplusplus
}
#endif

static int finish(NSString *directory, Eu4Status status, NSDictionary *detail,
                  NSString *reason, int code) {
    NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:detail ?: @{}];
    report[@"execution"] = status == EU4_OK ? @"completed"
                          : status == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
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
    return code;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *mode = nil;
        for (int i = 1; i + 1 < argc; i += 2) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
            else if ([flag isEqualToString:@"--mode"]) mode = value;
        }
        if (input == nil || output == nil || mode == nil) {
            fprintf(stderr, "usage: %s --input <dir> --out <dir> --mode draw|omit\n",
                    argv[0]);
            return 2;
        }
        int omit = [mode isEqualToString:@"omit"] ? 1 : 0;
        if (omit == 0 && [mode isEqualToString:@"draw"] == NO) {
            fprintf(stderr, "unknown mode\n");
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
            eu4_workload_release(&workload);
            return finish(output, status, nil,
                          [NSString stringWithUTF8String:reason], 2);
        }
        eu4_observer_configure(output.UTF8String, workload.target.width,
                               workload.target.height, omit);
        Eu4GlIdentity identity = {};
        status = eu4_replay_gl(&workload, output.UTF8String, &identity, reason,
                               sizeof(reason));
        eu4_workload_release(&workload);
        NSDictionary *detail = @{
            @"driver": @{@"vendor": @(identity.vendor),
                         @"renderer": @(identity.renderer),
                         @"version": @(identity.version)},
        };
        int code = status == EU4_OK ? 0 : status == EU4_UNSUPPORTED ? 3 : 4;
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason], code);
    }
}

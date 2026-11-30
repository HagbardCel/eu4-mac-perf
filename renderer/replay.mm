/* Offline replay adapter.
 *
 * Development CLI. It loads one serialized workload and hands it to the shared
 * native adapters. Its result is not qualification: independent qualification
 * compiles the same adapters from its own revision against the candidate
 * backend.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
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

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *backend = nil;
        NSString *input = nil;
        NSString *output = nil;
        bool typed = false;
        for (int i = 1; i < argc; i++) {
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            if ([flag isEqualToString:@"--typed"]) {
                typed = true;
                continue;
            }
            if (i + 1 >= argc) break;
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--backend"]) backend = value;
            else if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
            i++;
        }
        if (backend == nil || input == nil || output == nil) {
            fprintf(stderr,
                    "usage: %s --backend gl|metal --input <dir> --out <dir> [--typed]\n",
                    argv[0]);
            return 2;
        }
        [[NSFileManager defaultManager] createDirectoryAtPath:output
                                  withIntermediateDirectories:YES
                                                   attributes:nil
                                                        error:NULL];
        char reason[512] = {0};
        Eu4Workload loaded;
        Eu4Status status = eu4_workload_load(input.UTF8String, &loaded, reason,
                                             sizeof(reason));
        if (status != EU4_OK) {
            write_report(output, @{@"execution": @"invalid_input",
                                   @"reason": [NSString stringWithUTF8String:reason]});
            return 2;
        }

        /* --typed releases the loader and executes a workload reconstructed
           entirely in memory, so no draw can depend on input files. */
        Eu4Workload memory;
        Eu4Workload *workload = &loaded;
        if (typed) {
            status = eu4_workload_clone(&loaded, &memory, reason, sizeof(reason));
            eu4_workload_release(&loaded);
            if (status != EU4_OK) {
                write_report(output, @{@"execution": @"invalid_input",
                                       @"reason": [NSString stringWithUTF8String:reason]});
                return 2;
            }
            workload = &memory;
        }

        NSMutableDictionary *report = [NSMutableDictionary dictionaryWithDictionary:@{
            @"backend": backend, @"typed": @(typed)}];
        size_t bytes = (size_t)workload->target.width * workload->target.height * 4u;
        if ([backend isEqualToString:@"gl"]) {
            Eu4GlIdentity identity = {};
            status = eu4_replay_gl(workload, output.UTF8String, &identity, reason,
                                   sizeof(reason));
            report[@"driver"] = @{@"vendor": @(identity.vendor),
                                  @"renderer": @(identity.renderer),
                                  @"version": @(identity.version)};
            report[@"artifact"] = @{@"file": @"result.bgra", @"bytes": @(bytes),
                                    @"layout": @"BGRA8", @"origin": @"lower_left"};
        } else if ([backend isEqualToString:@"metal"]) {
            Eu4MetalIdentity identity = {};
            status = eu4_replay_metal(workload, output.UTF8String, &identity, reason,
                                      sizeof(reason));
            report[@"driver"] = @{@"device": @(identity.device)};
            report[@"artifact"] = @{@"file": @"result.bgra", @"bytes": @(bytes),
                                    @"layout": @"BGRA8", @"origin": @"top_left"};
        } else {
            fprintf(stderr, "unknown backend\n");
            return 2;
        }
        report[@"execution"] = status == EU4_OK ? @"completed"
                             : status == EU4_UNSUPPORTED ? @"unsupported"
                             : status == EU4_INVALID_INPUT ? @"invalid_input" : @"failed";
        report[@"reason"] = @(reason);
        if (status != EU4_OK) {
            [report removeObjectForKey:@"artifact"];
            [report removeObjectForKey:@"driver"];
        }
        write_report(output, report);
        eu4_workload_release(workload);
        if (status == EU4_OK) return 0;
        if (status == EU4_UNSUPPORTED) return 3;
        return status == EU4_INVALID_INPUT ? 2 : 4;
    }
}

/* Trusted Metal replay host.
 *
 * Loads one workload through the validator's own loader, then runs the shared
 * native adapter compiled from this validator revision. The adapter, not the
 * candidate, creates the device and queue, submits, waits for completion and
 * reads the actual render target, so a successful GPU execution and the bytes
 * compared are established outside the code under test.
 */
#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "adapter.h"
#include "workload.h"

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
            eu4_workload_release(&workload);
            return finish(output, status, nil,
                          [NSString stringWithUTF8String:reason], 2);
        }
        Eu4MetalIdentity identity = {};
        status = eu4_replay_metal(&workload, output.UTF8String, &identity, reason,
                                  sizeof(reason));
        eu4_workload_release(&workload);
        NSDictionary *detail = @{
            @"gpu": @{@"completed": @(status == EU4_OK),
                      @"device": @(identity.device)},
        };
        int code = status == EU4_OK ? 0 : status == EU4_UNSUPPORTED ? 3 : 4;
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason], code);
    }
}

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
#include <stdlib.h>
#include <string.h>

#include "adapter.h"
#include "sha256.h"
#include "workload.h"

#if defined(EU4_HOST_GL) == defined(EU4_HOST_METAL)
#error "define exactly one of EU4_HOST_GL or EU4_HOST_METAL"
#endif

#ifdef EU4_HOST_GL
#include "../tools/capture/gl_observation.h"
extern "C" void eu4_observer_configure(const char *output_dir, int omit,
                                       const Eu4Observation *observations,
                                       size_t count);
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

static bool parse_observation_identity(const char *text, uint32_t *operation,
                                      uint32_t *target) {
    if (text == NULL || text[0] < '0' || text[0] > '9') return false;
    char *end = NULL;
    errno = 0;
    unsigned long long operation_value = strtoull(text, &end, 10);
    if (errno != 0 || end == text || *end != ':' ||
        operation_value > UINT32_MAX) {
        return false;
    }
    const char *second = end + 1;
    if (second[0] < '0' || second[0] > '9') return false;
    errno = 0;
    unsigned long long target_value = strtoull(second, &end, 10);
    if (errno != 0 || end == second || *end != '\0' ||
        target_value > UINT32_MAX) {
        return false;
    }
    *operation = (uint32_t)operation_value;
    *target = (uint32_t)target_value;
    return true;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        NSString *input = nil;
        NSString *output = nil;
        NSString *program = nil;
        NSString *mode = @"draw";
        NSMutableArray<NSString *> *observe_arguments = [NSMutableArray array];
        for (int i = 1; i < argc; i += 2) {
            if (i + 1 >= argc) {
                fprintf(stderr, "missing value for argument: %s\n", argv[i]);
                return 2;
            }
            NSString *flag = [NSString stringWithUTF8String:argv[i]];
            NSString *value = [NSString stringWithUTF8String:argv[i + 1]];
            if ([flag isEqualToString:@"--input"]) input = value;
            else if ([flag isEqualToString:@"--out"]) output = value;
            else if ([flag isEqualToString:@"--program"]) program = value;
            else if ([flag isEqualToString:@"--mode"]) mode = value;
            else if ([flag isEqualToString:@"--observe"]) {
                [observe_arguments addObject:value];
            } else {
                fprintf(stderr, "unknown argument: %s\n", argv[i]);
                return 2;
            }
        }
        if (input == nil || output == nil) {
#ifdef EU4_HOST_GL
            fprintf(stderr, "usage: %s --input <dir> --out <dir> --mode draw|omit|validate-capture "
                    "[--observe <operation>:<target> ...]\n", argv[0]);
#else
            fprintf(stderr, "usage: %s --input <dir> --out <dir> [--program <artifact>] "
                    "--mode draw|omit [--observe <operation>:<target> ...]\n",
                    argv[0]);
#endif
            return 2;
        }
#ifdef EU4_HOST_GL
        if (program != nil) {
            fprintf(stderr, "a derived program artifact applies to the Metal backend only\n");
            return 2;
        }
        int omit = [mode isEqualToString:@"omit"] ? 1 : 0;
        bool capture_admission = [mode isEqualToString:@"validate-capture"];
        if (!capture_admission && omit == 0 && [mode isEqualToString:@"draw"] == NO) {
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
        size_t observation_count = observe_arguments.count;
        Eu4Observation *observations = observation_count > 0
            ? (Eu4Observation *)calloc(observation_count, sizeof(Eu4Observation))
            : NULL;
        if (observation_count > 0 && observations == NULL) {
            eu4_workload_release(&workload);
            return finish(output, EU4_EXECUTION_ERROR, nil,
                          @"out of memory for the observation schedule");
        }
        for (size_t i = 0; i < observation_count; i++) {
            uint32_t operation = 0, target = 0;
            if (!parse_observation_identity(observe_arguments[i].UTF8String,
                                            &operation, &target)) {
                free(observations);
                eu4_workload_release(&workload);
                return finish(output, EU4_INVALID_INPUT, nil,
                              @"an observation argument is not <operation>:<target>");
            }
            observations[i].operation = operation;
            observations[i].target = target;
        }
        Eu4ObservationSchedule schedule = {observations, observation_count};
        NSDictionary *detail = nil;
#ifdef EU4_HOST_GL
        if (capture_admission) {
            status = eu4_gl_capture_domain(&workload, reason, sizeof(reason));
            free(observations);
            eu4_workload_release(&workload);
            return finish(output, status, nil, @(reason));
        }
        eu4_observer_configure(output.UTF8String, omit, observations,
                               observation_count);
        Eu4GlIdentity identity = {};
        status = eu4_replay_gl(&workload, output.UTF8String, &schedule, &identity,
                               reason, sizeof(reason));
        detail = @{@"driver": @{@"vendor": @(identity.vendor),
                                @"renderer": @(identity.renderer),
                                @"version": @(identity.version)}};
#else
        if (![mode isEqualToString:@"draw"] && ![mode isEqualToString:@"omit"]) {
            fprintf(stderr, "unknown mode\n");
            return 2;
        }
        bool omit = [mode isEqualToString:@"omit"];
        Eu4MetalIdentity identity = {};
        status = eu4_replay_metal(&workload,
                                  program != nil ? program.UTF8String : NULL,
                                  omit, output.UTF8String, &schedule, &identity,
                                  reason, sizeof(reason));
        detail = @{@"gpu": @{@"mode": omit ? @"omit" : @"draw",
                             @"prepared": @(status == EU4_OK),
                             @"completed": @(!omit && status == EU4_OK),
                             @"device": @(identity.device),
                             @"submissions": @(identity.submissions)}};
#endif
        /* Bind the retained observation manifest to the workload it describes.
           The comparison can then reject or classify incomparable scopes. */
        NSString *manifest_path = [output stringByAppendingPathComponent:
                                   @"observations.json"];
        NSData *workload_data = [NSData dataWithContentsOfFile:
            [input stringByAppendingPathComponent:@"workload.json"]];
        char digest[65];
        if (workload_data != nil &&
            eu4_sha256_bytes(workload_data.bytes, workload_data.length, digest) &&
            [[NSFileManager defaultManager] fileExistsAtPath:manifest_path]) {
            NSData *manifest_data = [NSData dataWithContentsOfFile:manifest_path];
            NSMutableDictionary *manifest = manifest_data == nil ? nil :
                [NSJSONSerialization JSONObjectWithData:manifest_data
                    options:NSJSONReadingMutableContainers error:NULL];
            if ([manifest isKindOfClass:NSMutableDictionary.class]) {
                manifest[@"input"] = input;
                manifest[@"input_sha256"] = @(digest);
                NSData *updated = [NSJSONSerialization dataWithJSONObject:manifest
                                                                  options:0 error:NULL];
                if (updated != nil) [updated writeToFile:manifest_path atomically:YES];
            }
        }
        free(observations);
        eu4_workload_release(&workload);
        return finish(output, status, detail,
                      [NSString stringWithUTF8String:reason]);
    }
}

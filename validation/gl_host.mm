/* Trusted OpenGL replay host.
 *
 * Replaces the historical control-file CLI. It loads one workload through the
 * validator's own loader, establishes the OpenGL context itself, configures
 * the trusted observer, then invokes the candidate's prepare/draw. The draw
 * submission is therefore observed by the trusted endpoint rather than
 * reported by the candidate.
 *
 * Context creation is repeated here deliberately: qualification must not
 * depend on the candidate's adapter code.
 */
#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>

#import <Foundation/Foundation.h>

#include <stdio.h>
#include <string.h>

#include "gl/backend.h"
#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif
void eu4_observer_configure(const char *output_dir, unsigned target_width,
                            unsigned target_height, int omit);
#ifdef __cplusplus
}
#endif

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
                  NSString *reason) {
    NSMutableDictionary *report = [NSMutableDictionary dictionary];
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
            return finish(output, status, 2, [NSString stringWithUTF8String:reason]);
        }

        CGLPixelFormatAttribute attributes[] = {
            kCGLPFAOpenGLProfile, (CGLPixelFormatAttribute)kCGLOGLPVersion_Legacy,
            kCGLPFAAccelerated,
            kCGLPFAColorSize, (CGLPixelFormatAttribute)24,
            kCGLPFAAlphaSize, (CGLPixelFormatAttribute)8,
            kCGLPFADepthSize, (CGLPixelFormatAttribute)24,
            kCGLPFAStencilSize, (CGLPixelFormatAttribute)8,
            (CGLPixelFormatAttribute)0};
        CGLPixelFormatObj format = NULL;
        GLint format_count = 0;
        CGLContextObj context = NULL;
        if (CGLChoosePixelFormat(attributes, &format, &format_count) != kCGLNoError ||
            format == NULL ||
            CGLCreateContext(format, NULL, &context) != kCGLNoError || context == NULL) {
            if (format != NULL) CGLDestroyPixelFormat(format);
            eu4_workload_release(&workload);
            return finish(output, EU4_UNSUPPORTED, 3,
                          @"no legacy OpenGL context is available");
        }
        CGLSetCurrentContext(context);
        eu4_observer_configure(output.UTF8String, workload.target.width,
                               workload.target.height, omit);

        Eu4GlResources *resources = NULL;
        status = gl_prepare(&workload, &resources, reason, sizeof(reason));
        if (status == EU4_OK) {
            status = gl_draw(&workload, resources, reason, sizeof(reason));
        }
        gl_release(resources);
        eu4_workload_release(&workload);
        CGLSetCurrentContext(NULL);
        CGLDestroyContext(context);
        CGLDestroyPixelFormat(format);

        int code = status == EU4_OK ? 0 : status == EU4_UNSUPPORTED ? 3 : 4;
        return finish(output, status, code,
                      [NSString stringWithUTF8String:reason]);
    }
}

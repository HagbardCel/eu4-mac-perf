/* Trusted observation endpoint for the candidate OpenGL backend.
 *
 * Only the candidate translation unit is compiled with renamed GL entry
 * points. This observer and the candidate backend share a native address
 * space, so this boundary establishes practical independence, not protection
 * against arbitrary malicious code. The trusted host configures the output
 * destination and whether the real draw is submitted; the candidate never
 * decides that.
 *
 * Every observation primitive lives in tools/capture/gl_observation.c. This
 * file owns only qualification policy: output names, restore/post phases,
 * transition numbering, draw omission and the established process failure
 * contract.
 */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "capture/gl_observation.h"
#include "capture/gl_serialize.h"

static const char *output;
static int omit_draw;
static unsigned transition;

static void die(int code, NSString *message) {
    fprintf(stderr, "%s\n", message.UTF8String);
    exit(code);
}

static void die_observation(const char *reason) {
    fprintf(stderr, "observed GL observation failed: %s\n",
            reason[0] != 0 ? reason : "unspecified");
    exit(strncmp(reason, "preexisting_gl_error", 20) == 0 ||
                 strncmp(reason, "draw_gl_error", 13) == 0
             ? 9
             : 7);
}

static void write_context(const Eu4GlObservation *observation) {
    NSString *body = [NSString stringWithFormat:@"%s\n%s\n%s\n%d\n",
                      observation->vendor, observation->renderer,
                      observation->version, (int)observation->context_profile];
    NSString *file = [NSString stringWithFormat:@"%s/observed-context.txt", output];
    NSError *error = nil;
    if (![body writeToFile:file
                atomically:NO
                encoding:NSUTF8StringEncoding
                     error:&error]) {
        die(8, [NSString stringWithFormat:@"cannot write observed-context.txt: %@",
                error]);
    }
}

static void write_phase(const Eu4GlObservation *observation, int phase,
                        NSString *label, uint32_t index_type, int submitted) {
    NSDictionary *record = eu4_gl_phase_record(observation, phase, label,
                                               transition, index_type, submitted,
                                               nil);
    NSData *row = [NSJSONSerialization dataWithJSONObject:record options:0
                                                   error:NULL];
    if (row == nil || fwrite(row.bytes, 1, row.length, stdout) != row.length ||
        fputc('\n', stdout) == EOF || fflush(stdout) != 0) {
        die(8, @"cannot write the observation record");
    }
    char path[4096];
    if (snprintf(path, sizeof(path), "%s/observed-%u-%s.bgra", output, transition,
                 label.UTF8String) >= (int)sizeof(path)) {
        die(8, @"observation output path is too long");
    }
    NSData *image = [NSData dataWithBytesNoCopy:(void *)observation->image[phase]
                                         length:observation->image_bytes[phase]
                                   freeWhenDone:NO];
    if (![image writeToFile:[NSString stringWithUTF8String:path] atomically:NO]) {
        die(8, @"cannot write the observed attachment");
    }
}

typedef struct {
    GLenum mode;
    GLint first;
    GLsizei count;
    GLenum type;            /* 0 for glDrawArrays */
    const void *indices;
} Submit;

static void submit(void *argument) {
    Submit *call = (Submit *)argument;
    if (call->type != 0) {
        glDrawElements(call->mode, call->count, call->type, call->indices);
    } else {
        glDrawArrays(call->mode, call->first, call->count);
    }
}

static void boundary(Eu4Draw draw, uint32_t index_type, Submit *call) {
    Eu4GlObservation observation = {0};
    char reason[512] = {0};
    Eu4Status status = eu4_gl_observe_before(&observation, &draw, reason,
                                             sizeof(reason));
    if (status != EU4_OK) {
        eu4_gl_observation_release(&observation);
        die_observation(reason);
    }
    if (transition == 0) write_context(&observation);
    write_phase(&observation, 0, @"restore", index_type, 0);
    if (!omit_draw) submit(call);
    glFinish();
    status = eu4_gl_observe_after(&observation, reason, sizeof(reason));
    if (status != EU4_OK) {
        eu4_gl_observation_release(&observation);
        die_observation(reason);
    }
    write_phase(&observation, 1, @"post", index_type, omit_draw ? 0 : 1);
    eu4_gl_observation_release(&observation);
    transition++;
}

extern "C" void eu4_observed_draw_arrays(GLenum mode, GLint first, GLsizei count) {
    Eu4Draw draw = {.mode = (uint32_t)mode,
                    .first = (int32_t)first,
                    .count = (uint32_t)count,
                    .indexed = false,
                    .index_buffer = EU4_NO_BUFFER,
                    .instance_count = 1};
    Submit call = {.mode = mode, .first = first, .count = count};
    boundary(draw, 0, &call);
}

extern "C" void eu4_observed_draw_elements(GLenum mode, GLsizei count, GLenum type,
                                            const void *indices) {
    (void)mode;
    (void)count;
    (void)type;
    (void)indices;
    /* The shared observation retains submission state, not index payloads.
     * Refuse explicitly rather than allow an unobserved indexed submission. */
    die_observation("indexed_draw_observation_unsupported");
}

extern "C" void eu4_observer_configure(const char *output_dir, int omit) {
    if (output_dir == NULL || output_dir[0] == 0) {
        die(2, @"the observer needs an output directory");
    }
    output = output_dir;
    omit_draw = omit;
}

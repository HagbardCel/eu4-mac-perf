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

#include "adapter.h"
#include "capture/gl_observation.h"
#include "capture/gl_serialize.h"

static const char *output;
static int omit_draw;
static unsigned transition;
static unsigned submitted_draws;
/* An empty selection observes every draw (the single-draw contract). A
 * non-empty selection observes only the scheduled operation indices, which
 * keeps an ordered run's retained evidence proportional to its declared
 * schedule. Multiple targets at one operation are one observation boundary. */
static const Eu4Observation *selection;
static size_t selection_count;
static uint32_t current_operation;
static size_t selection_cursor;
static bool observe_current = true;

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

/* The one native submission path. Observation policy decides whether to
 * surround it with pre/post observations; it never duplicates the submission. */
static void submit_draw(const Eu4Draw *draw) {
    if (draw->indexed) {
        glDrawElements((GLenum)draw->mode, (GLsizei)draw->count,
                       (GLenum)draw->index_type,
                       (const void *)(uintptr_t)draw->index_offset);
    } else {
        glDrawArrays((GLenum)draw->mode, draw->first, (GLsizei)draw->count);
    }
    submitted_draws++;
}

static void write_phase(const Eu4GlObservation *observation, int phase,
                        NSString *label, int submitted) {
    NSDictionary *rendering = eu4_gl_rendering_record(observation, phase, nil);
    if (rendering == nil) die(8, @"could not serialize observed rendering descriptors");
    NSMutableDictionary *record = [@{@"rendering": rendering, @"phase": label,
        @"operation": @(current_operation),
        @"transition": @(transition), @"submitted": @(submitted),
        @"submitted_draws": @(submitted_draws),
        @"continuity": eu4_gl_continuity_record(observation, phase),
        @"native": eu4_gl_native_record(observation, phase)} mutableCopy];
    if (transition == 0 && phase == 0)
        record[@"context"] = eu4_gl_context_record(observation);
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

static void boundary(Eu4Draw draw) {
    if (!observe_current) {
        if (!omit_draw) submit_draw(&draw);
        return;
    }
    Eu4GlObservation observation = {0};
    char reason[512] = {0};
    Eu4Status status = eu4_gl_observe_before(&observation, &draw, reason,
                                             sizeof(reason));
    if (status != EU4_OK) {
        eu4_gl_observation_release(&observation);
        die_observation(reason);
    }
    write_phase(&observation, 0, @"restore", 0);
    if (!omit_draw) submit_draw(&draw);
    glFinish();
    status = eu4_gl_observe_after(&observation, reason, sizeof(reason));
    if (status != EU4_OK) {
        eu4_gl_observation_release(&observation);
        die_observation(reason);
    }
    write_phase(&observation, 1, @"post", omit_draw ? 0 : 1);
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
    boundary(draw);
}

extern "C" void eu4_observed_draw_elements(GLenum mode, GLsizei count, GLenum type,
                                            const void *indices) {
    uintptr_t offset = (uintptr_t)indices;
    /* The trusted observer never repairs or truncates a native submission. */
    if (count <= 0 || count > INT32_MAX || offset > UINT32_MAX ||
        (type != 0x1401u && type != 0x1403u && type != 0x1405u)) {
        die_observation("invalid_indexed_submission");
    }
    Eu4Draw draw = {.mode = (uint32_t)mode,
                    .count = (uint32_t)count,
                    .indexed = true,
                    .index_type = (uint32_t)type,
                    .index_offset = (uint32_t)offset,
                    .base_vertex = 0,
                    .instance_count = 1};
    boundary(draw);
}

extern "C" void eu4_observer_configure(const char *output_dir, int omit,
                                       const Eu4Observation *observations,
                                       size_t count) {
    if (output_dir == NULL || output_dir[0] == 0) {
        die(2, @"the observer needs an output directory");
    }
    if (count > 0 && observations == NULL) {
        die(2, @"the observer selection has no operations");
    }
    output = output_dir;
    omit_draw = omit;
    selection = observations;
    selection_count = count;
    selection_cursor = 0;
    observe_current = count == 0;
}

/* The one operation/observation coordination point. The adapter sets the
 * operation before executing it; a draw boundary then observes only when the
 * declared schedule selects it. Clears and updates have no draw boundary. */
extern "C" void eu4_observer_operation(uint32_t operation) {
    current_operation = operation;
    if (selection_count == 0) {
        observe_current = true;
        return;
    }
    while (selection_cursor < selection_count &&
           selection[selection_cursor].operation < operation) {
        selection_cursor++;
    }
    observe_current = selection_cursor < selection_count &&
                      selection[selection_cursor].operation == operation;
}

/* Trusted observation endpoint for the candidate OpenGL backend.
 *
 * Only the candidate translation unit is compiled with renamed GL entry
 * points. This observer and the candidate backend share a native address
 * space, so this boundary establishes practical independence, not protection
 * against arbitrary malicious code. The trusted host configures the output
 * destination and whether the real draw is submitted; the candidate never
 * decides that.
 *
 * Every observation primitive lives in tools/capture/gl_observation.c, which is
 * compiled from this trusted checkout for both qualification and capture. This
 * file owns only qualification policy: the output names, the restore/post
 * phases, the transition numbering, draw omission, and the established process
 * failure contract.
 */
#define GL_SILENCE_DEPRECATION
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#include "capture/gl_observation.h"

static const char *output;
static int omit_draw;
static unsigned transition;

static void die(int code, const char *message) {
    fprintf(stderr, "%s\n", message);
    exit(code);
}

static void die_observation(const char *reason) {
    fprintf(stderr, "observed GL observation failed: %s\n",
            reason[0] != 0 ? reason : "unspecified");
    /* Preserve the established distinction between a consumed GL error and
       every other observation failure. */
    exit(strncmp(reason, "preexisting_gl_error", 20) == 0 ||
                 strncmp(reason, "draw_gl_error", 13) == 0 ? 9 : 7);
}

static void sink(void *context, const char *bytes, size_t size) {
    fwrite(bytes, 1, size, (FILE *)context);
}

static void write_context(const Eu4GlObservation *observation) {
    char path[4096];
    if (snprintf(path, sizeof(path), "%s/observed-context.txt", output) >=
        (int)sizeof(path)) {
        die(8, "observation output path is too long");
    }
    FILE *file = fopen(path, "wb");
    if (file == NULL) die(8, "cannot write observed-context.txt");
    fprintf(file, "%s\n%s\n%s\n%d\n", observation->vendor, observation->renderer,
            observation->version, (int)observation->context_profile);
    if (fclose(file) != 0) die(8, "cannot write observed-context.txt");
}

static void write_phase(const Eu4GlObservation *observation, int phase,
                        const char *label, uint32_t index_type, int submitted) {
    char path[4096];
    if (snprintf(path, sizeof(path), "%s/observed-%u-%s.bgra", output, transition,
                 label) >= (int)sizeof(path)) {
        die(8, "observation output path is too long");
    }
    eu4_gl_observation_write(observation, phase, label, transition, index_type,
                             submitted, sink, stdout);
    fputc('\n', stdout);
    fflush(stdout);
    const uint8_t *image = observation->phase[phase].image;
    size_t bytes = observation->phase[phase].image_bytes;
    FILE *file = fopen(path, "wb");
    if (file == NULL || image == NULL || fwrite(image, 1, bytes, file) != bytes ||
        fclose(file) != 0) {
        die(8, "cannot write the observed attachment");
    }
}

static void begin(Eu4GlObservation *observation, const Eu4Draw *draw,
                  char *reason, size_t reason_size) {
    if (eu4_gl_observe_before(observation, draw, reason, reason_size) != EU4_OK) {
        eu4_gl_observation_release(observation);
        die_observation(reason);
    }
}

static void finish(Eu4GlObservation *observation, char *reason,
                   size_t reason_size) {
    if (eu4_gl_observe_after(observation, reason, reason_size) != EU4_OK) {
        eu4_gl_observation_release(observation);
        die_observation(reason);
    }
}

void eu4_observed_draw_arrays(GLenum mode, GLint first, GLsizei count) {
    Eu4Draw draw = {(uint32_t)mode, (int32_t)first, (uint32_t)count, false, 0, 1};
    Eu4GlObservation observation = {0};
    char reason[512] = {0};
    begin(&observation, &draw, reason, sizeof(reason));
    if (transition == 0) write_context(&observation);
    write_phase(&observation, 0, "restore", 0, 0);
    if (!omit_draw) glDrawArrays(mode, first, count);
    glFinish();
    finish(&observation, reason, sizeof(reason));
    write_phase(&observation, 1, "post", 0, !omit_draw ? 1 : 0);
    eu4_gl_observation_release(&observation);
    transition++;
}

void eu4_observed_draw_elements(GLenum mode, GLsizei count, GLenum type,
                                const void *indices) {
    Eu4Draw draw = {(uint32_t)mode, 0, (uint32_t)count, true, 0, 1};
    Eu4GlObservation observation = {0};
    char reason[512] = {0};
    begin(&observation, &draw, reason, sizeof(reason));
    if (transition == 0) write_context(&observation);
    write_phase(&observation, 0, "restore", (uint32_t)type, 0);
    if (!omit_draw) glDrawElements(mode, count, type, indices);
    glFinish();
    finish(&observation, reason, sizeof(reason));
    write_phase(&observation, 1, "post", (uint32_t)type, !omit_draw ? 1 : 0);
    eu4_gl_observation_release(&observation);
    transition++;
}

void eu4_observer_configure(const char *output_dir, int omit) {
    if (output_dir == NULL || output_dir[0] == 0) {
        die(2, "the observer needs an output directory");
    }
    output = output_dir;
    omit_draw = omit;
}

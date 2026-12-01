/* Original-process interception of one OpenGL draw submission.
 *
 * This adapter owns interception policy only: selection from a bounded
 * request, a process-wide one-shot claim, exactly-once forwarding, and the
 * acquisition report. Every GL observation primitive is the shared
 * tools/capture/gl_observation.c implementation.
 *
 * The replacement is installed through Darwin's native interposition section.
 * Its own direct glDrawArrays import binds to the unwrapped implementation, so
 * the real draw is forwarded by an ordinary call; no dlsym resolution, no
 * executable patching and no symbol registry are involved.
 */
#define GL_SILENCE_DEPRECATION
#include <CommonCrypto/CommonDigest.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <fcntl.h>
#include <limits.h>
#include <pthread.h>
#include <stdarg.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <unistd.h>

#include "capture/gl_observation.h"

#define EU4_PATH_CAP 4096
#define EU4_MAX_ARTIFACTS 128

#if defined(__x86_64__)
#define EU4_PROCESS_ARCHITECTURE "x86_64"
#elif defined(__arm64__) || defined(__aarch64__)
#define EU4_PROCESS_ARCHITECTURE "arm64"
#else
#define EU4_PROCESS_ARCHITECTURE "unknown"
#endif

typedef struct {
    int enabled;
    int invalid;
    char error[256];
    char directory[EU4_PATH_CAP];
    char expected_sha256[65];
    int original_tier;
    int has_caller;
    uint64_t caller_rva;
    uint64_t caller_base;
    int has_mode;
    uint32_t mode;
    int has_first;
    int32_t first;
    int has_count;
    uint32_t count;
    int has_width;
    int32_t width;
    int has_height;
    int32_t height;
} CaptureConfig;

static CaptureConfig g_config;
static pthread_once_t g_once = PTHREAD_ONCE_INIT;
static _Atomic int g_claimed;
static _Thread_local int g_recursing;

typedef struct {
    char executable[EU4_PATH_CAP];
    char sha256[65];
    uint64_t image_base;
    int image_matched;
    int caller_known;
    uint64_t caller_rva;
    const char *architecture;
} ProcessIdentity;

typedef struct {
    char path[256];
    size_t bytes;
    char sha256[65];
} Artifact;

typedef struct {
    const char *status;
    char reason[512];
    int original_tier;
    ProcessIdentity process;
    int submission_count;
    int continuity;             /* -1 unverified, 0 failed, 1 established */
    char continuity_reason[64];
    int before_present;
    int after_present;
    Eu4GlObservation *observation;
    Artifact artifacts[EU4_MAX_ARTIFACTS];
    size_t artifact_count;
} CaptureReport;

static void json_string(FILE *file, const char *text) {
    fputc('"', file);
    for (const unsigned char *cursor = (const unsigned char *)text; *cursor; cursor++) {
        switch (*cursor) {
            case '"': fputs("\\\"", file); break;
            case '\\': fputs("\\\\", file); break;
            case '\n': fputs("\\n", file); break;
            case '\r': fputs("\\r", file); break;
            case '\t': fputs("\\t", file); break;
            default:
                if (*cursor < 0x20) fprintf(file, "\\u%04x", *cursor);
                else fputc(*cursor, file);
        }
    }
    fputc('"', file);
}

static void file_sink(void *context, const char *bytes, size_t size) {
    fwrite(bytes, 1, size, (FILE *)context);
}

static int exclusive_file(const char *path, FILE **out) {
    int descriptor = open(path, O_WRONLY | O_CREAT | O_EXCL, 0644);
    if (descriptor < 0) return 0;
    FILE *file = fdopen(descriptor, "wb");
    if (file == NULL) {
        close(descriptor);
        return 0;
    }
    *out = file;
    return 1;
}

static int hash_bytes(const void *bytes, size_t size, char hex[65]) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes, (CC_LONG)size, digest);
    for (size_t i = 0; i < sizeof(digest); i++) snprintf(hex + i * 2, 3, "%02x", digest[i]);
    hex[64] = 0;
    return 1;
}

static int hash_file(const char *path, char hex[65]) {
    FILE *file = fopen(path, "rb");
    if (file == NULL) return 0;
    CC_SHA256_CTX context;
    CC_SHA256_Init(&context);
    unsigned char buffer[1 << 16];
    size_t read = 0;
    while ((read = fread(buffer, 1, sizeof(buffer), file)) > 0) {
        CC_SHA256_Update(&context, buffer, (CC_LONG)read);
    }
    int ok = !ferror(file);
    fclose(file);
    if (!ok) return 0;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256_Final(digest, &context);
    for (size_t i = 0; i < sizeof(digest); i++) snprintf(hex + i * 2, 3, "%02x", digest[i]);
    hex[64] = 0;
    return 1;
}

static int join(const char *directory, const char *relative, char *path,
                size_t size) {
    int length = snprintf(path, size, "%s/%s", directory, relative);
    return length > 0 && length < (int)size;
}

/* Reads an optional non-negative integer. 0 = absent, 1 = present, -1 = invalid. */
static int env_integer(const char *name, uint64_t *value) {
    const char *text = getenv(name);
    if (text == NULL || text[0] == 0) return 0;
    char *end = NULL;
    unsigned long long parsed = strtoull(text, &end, 0);
    if (end == text || *end != 0) return -1;
    *value = (uint64_t)parsed;
    return 1;
}

static int is_sha256(const char *text) {
    if (strlen(text) != 64) return 0;
    for (size_t i = 0; i < 64; i++) {
        char c = text[i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}

static int current_executable(char *path, size_t size) {
    char raw[EU4_PATH_CAP];
    uint32_t length = (uint32_t)sizeof(raw);
    if (_NSGetExecutablePath(raw, &length) != 0) return 0;
    char resolved[EU4_PATH_CAP];
    if (realpath(raw, resolved) == NULL) return 0;
    if (strlen(resolved) >= size) return 0;
    snprintf(path, size, "%s", resolved);
    return 1;
}

/* dyld image zero is not necessarily the main executable. Locate it by its
 * resolved path and Mach-O file type. */
static int main_image_base(const char *executable, uint64_t *base) {
    for (uint32_t i = 0; i < _dyld_image_count(); i++) {
        const char *name = _dyld_get_image_name(i);
        if (name == NULL) continue;
        char resolved[EU4_PATH_CAP];
        if (realpath(name, resolved) == NULL) continue;
        if (strcmp(resolved, executable) != 0) continue;
        const struct mach_header *header = _dyld_get_image_header(i);
        if (header == NULL) continue;
        if (header->magic == MH_MAGIC_64) {
            const struct mach_header_64 *header64 = (const struct mach_header_64 *)header;
            if (header64->filetype != MH_EXECUTE) continue;
        } else if (header->magic != MH_MAGIC || header->filetype != MH_EXECUTE) {
            continue;
        }
        *base = (uint64_t)(uintptr_t)header;
        return 1;
    }
    return 0;
}

static void set_failure(CaptureReport *report, const char *status,
                        const char *identifier, const char *detail) {
    if (report->status != NULL && strcmp(report->status, "complete") == 0) return;
    report->status = status;
    if (detail != NULL && detail[0] != 0) {
        snprintf(report->reason, sizeof(report->reason), "%s: %s", identifier, detail);
    } else {
        snprintf(report->reason, sizeof(report->reason), "%s", identifier);
    }
}

static void set_observation_failure(CaptureReport *report, Eu4Status status,
                                    const char *reason) {
    set_failure(report, status == EU4_UNSUPPORTED ? "unsupported" : "failed",
                reason[0] != 0 ? reason : "observation_failed", NULL);
}

static void initialise(void) {
    const char *directory = getenv("EU4_GL_CAPTURE_DIR");
    if (directory == NULL || directory[0] == 0) return;
    g_config.enabled = 1;
    if (snprintf(g_config.directory, sizeof(g_config.directory), "%s", directory) >=
        (int)sizeof(g_config.directory)) {
        snprintf(g_config.error, sizeof(g_config.error),
                 "the capture directory path is too long");
        g_config.invalid = 1;
        return;
    }
    const char *expected = getenv("EU4_GL_CAPTURE_EXPECTED_SHA256");
    if (expected == NULL || !is_sha256(expected)) {
        snprintf(g_config.error, sizeof(g_config.error),
                 "EU4_GL_CAPTURE_EXPECTED_SHA256 is missing or malformed");
        g_config.invalid = 1;
        return;
    }
    snprintf(g_config.expected_sha256, sizeof(g_config.expected_sha256), "%s", expected);
    const char *tier = getenv("EU4_GL_CAPTURE_TIER");
    if (tier != NULL && strcmp(tier, "original-eu4") == 0) {
        g_config.original_tier = 1;
    } else if (tier == NULL || strcmp(tier, "synthetic") != 0) {
        snprintf(g_config.error, sizeof(g_config.error),
                 "EU4_GL_CAPTURE_TIER must be synthetic or original-eu4");
        g_config.invalid = 1;
        return;
    }
    uint64_t value = 0;
    int present = env_integer("EU4_GL_CAPTURE_CALLER_RVA", &value);
    if (present < 0) {
        snprintf(g_config.error, sizeof(g_config.error), "caller RVA is not a number");
        g_config.invalid = 1;
        return;
    }
    if (present == 1) {
        g_config.has_caller = 1;
        g_config.caller_rva = value;
        char executable[EU4_PATH_CAP];
        if (!current_executable(executable, sizeof(executable)) ||
            !main_image_base(executable, &g_config.caller_base)) {
            snprintf(g_config.error, sizeof(g_config.error),
                     "the main executable image cannot be resolved");
            g_config.invalid = 1;
            return;
        }
    }
    uint64_t parsed = 0;
    if ((present = env_integer("EU4_GL_CAPTURE_MODE", &parsed)) != 0) {
        if (present < 0 || parsed > 0xFFFFu) goto invalid_selector;
        g_config.has_mode = 1;
        g_config.mode = (uint32_t)parsed;
    }
    if ((present = env_integer("EU4_GL_CAPTURE_FIRST", &parsed)) != 0) {
        if (present < 0 || parsed > (uint64_t)INT32_MAX) goto invalid_selector;
        g_config.has_first = 1;
        g_config.first = (int32_t)parsed;
    }
    if ((present = env_integer("EU4_GL_CAPTURE_COUNT", &parsed)) != 0) {
        if (present < 0 || parsed == 0 || parsed > (uint64_t)INT32_MAX)
            goto invalid_selector;
        g_config.has_count = 1;
        g_config.count = (uint32_t)parsed;
    }
    if ((present = env_integer("EU4_GL_CAPTURE_WIDTH", &parsed)) != 0) {
        if (present < 0 || parsed == 0 || parsed > 8192) goto invalid_selector;
        g_config.has_width = 1;
        g_config.width = (int32_t)parsed;
    }
    if ((present = env_integer("EU4_GL_CAPTURE_HEIGHT", &parsed)) != 0) {
        if (present < 0 || parsed == 0 || parsed > 8192) goto invalid_selector;
        g_config.has_height = 1;
        g_config.height = (int32_t)parsed;
    }
    return;
invalid_selector:
    snprintf(g_config.error, sizeof(g_config.error),
             "a capture selector value is outside its bounded domain");
    g_config.invalid = 1;
}

static void get_config(void) {
    pthread_once(&g_once, initialise);
}

static int identity(ProcessIdentity *identity, char *reason, size_t size) {
    identity->architecture = EU4_PROCESS_ARCHITECTURE;
    if (!current_executable(identity->executable, sizeof(identity->executable))) {
        snprintf(reason, size, "process_executable_unavailable");
        return 0;
    }
    identity->image_matched = main_image_base(identity->executable, &identity->image_base);
    if (!hash_file(identity->executable, identity->sha256)) {
        snprintf(reason, size, "process_identity_unavailable");
        return 0;
    }
    return 1;
}

static int caller_matches(void *caller) {
    if (!g_config.has_caller) return 1;
    if (g_config.caller_base == 0) return 0;
    uint64_t address = (uint64_t)(uintptr_t)caller;
    if (address < g_config.caller_base) return 0;
    return address - g_config.caller_base == g_config.caller_rva;
}

static int select_draw(GLenum mode, GLint first, GLsizei count, void *caller) {
    get_config();
    if (!g_config.enabled || g_recursing) return 0;
    if (g_config.has_mode && (uint32_t)mode != g_config.mode) return 0;
    if (g_config.has_first && (int32_t)first != g_config.first) return 0;
    if (g_config.has_count && (uint32_t)count != g_config.count) return 0;
    if (!g_config.invalid && !caller_matches(caller)) return 0;
    int expected = 0;
    return atomic_compare_exchange_strong(&g_claimed, &expected, 1);
}

static int add_artifact(CaptureReport *report, const char *relative,
                        const void *bytes, size_t size) {
    if (report->artifact_count == EU4_MAX_ARTIFACTS) return 0;
    char path[EU4_PATH_CAP];
    if (!join(g_config.directory, relative, path, sizeof(path))) return 0;
    FILE *file = NULL;
    if (!exclusive_file(path, &file)) return 0;
    int ok = size == 0 || fwrite(bytes, 1, size, file) == size;
    if (fclose(file) != 0) ok = 0;
    if (!ok) {
        unlink(path);
        return 0;
    }
    Artifact *artifact = &report->artifacts[report->artifact_count++];
    snprintf(artifact->path, sizeof(artifact->path), "%s", relative);
    artifact->bytes = size;
    hash_bytes(bytes, size, artifact->sha256);
    return 1;
}

static int write_payloads(CaptureReport *report) {
    Eu4GlObservation *observation = report->observation;
    const Eu4GlPhase *before = &observation->phase[0];
    if (!add_artifact(report, "observed-0-restore.bgra", before->image,
                      before->image_bytes) ||
        !add_artifact(report, "observed-0-post.bgra", observation->phase[1].image,
                      observation->phase[1].image_bytes)) {
        return 0;
    }
    char context[1024];
    int length = snprintf(context, sizeof(context), "%s\n%s\n%s\n%d\n",
                          observation->vendor, observation->renderer,
                          observation->version,
                          (int)observation->context_profile);
    if (length <= 0 || length >= (int)sizeof(context) ||
        !add_artifact(report, "observed-context.txt", context, (size_t)length)) {
        return 0;
    }
    char blobs[EU4_PATH_CAP];
    if (!join(g_config.directory, "blobs", blobs, sizeof(blobs))) return 0;
    if (mkdir(blobs, 0755) != 0) {
        struct stat status;
        if (stat(blobs, &status) != 0 || !S_ISDIR(status.st_mode)) return 0;
    }
    if (!add_artifact(report, "blobs/shader-vertex.bin", before->vertex_source,
                      before->vertex_size) ||
        !add_artifact(report, "blobs/shader-fragment.bin", before->fragment_source,
                      before->fragment_size)) {
        return 0;
    }
    for (size_t i = 0; i < before->attribute_count; i++) {
        const Eu4GlAttribute *attribute = &before->attributes[i];
        if (attribute->buffer == 0 || attribute->bytes == NULL) continue;
        int written = 0;
        for (size_t j = 0; j < i; j++) {
            if (before->attributes[j].buffer == attribute->buffer) {
                written = 1;
                break;
            }
        }
        if (written) continue;
        char relative[64];
        snprintf(relative, sizeof(relative), "blobs/buffer-%u.bin", attribute->buffer);
        if (!add_artifact(report, relative, attribute->bytes, attribute->byte_count)) {
            return 0;
        }
    }
    for (size_t i = 0; i < before->texture_count; i++) {
        const Eu4GlTexture *texture = &before->textures[i];
        if (texture->pixels == NULL) continue;
        char relative[64];
        snprintf(relative, sizeof(relative), "blobs/texture-%u.bin", texture->unit);
        if (!add_artifact(report, relative, texture->pixels, texture->pixel_bytes)) {
            return 0;
        }
    }
    for (size_t i = 0; i < before->uniform_count; i++) {
        const Eu4GlUniform *uniform = &before->uniforms[i];
        if (uniform->kind != EU4_GL_UNIFORM_FLOATS) continue;
        char relative[64];
        snprintf(relative, sizeof(relative), "blobs/uniform-%zu.bin", i);
        if (!add_artifact(report, relative, uniform->values, uniform->value_bytes)) {
            return 0;
        }
    }
    return 1;
}

static int continuity(const Eu4GlObservation *observation, char *reason,
                      size_t size) {
    const Eu4GlPhase *before = &observation->phase[0];
    const Eu4GlPhase *after = &observation->phase[1];
    if (before->attachment_type != after->attachment_type ||
        before->attachment_name != after->attachment_name ||
        before->attachment_level != after->attachment_level ||
        before->attachment_format != after->attachment_format ||
        before->attachment_width != after->attachment_width ||
        before->attachment_height != after->attachment_height ||
        before->attachment_samples != after->attachment_samples ||
        before->depth_attachment_type != after->depth_attachment_type ||
        before->stencil_attachment_type != after->stencil_attachment_type) {
        snprintf(reason, size, "attachment_changed");
        return 0;
    }
    if (before->draw_framebuffer != after->draw_framebuffer ||
        before->read_framebuffer != after->read_framebuffer ||
        before->draw_buffer != after->draw_buffer ||
        before->read_buffer != after->read_buffer) {
        snprintf(reason, size, "framebuffer_changed");
        return 0;
    }
    return 1;
}

static int mipmapped(GLint min_filter) {
    return min_filter == GL_NEAREST_MIPMAP_NEAREST ||
           min_filter == GL_LINEAR_MIPMAP_NEAREST ||
           min_filter == GL_NEAREST_MIPMAP_LINEAR ||
           min_filter == GL_LINEAR_MIPMAP_LINEAR;
}

/* The observed data must be representable by the current rendering contract.
 * Exact span and type validation remains the loader's authority; this check
 * refuses resources the contract cannot carry at all. */
static int supported(const Eu4GlObservation *observation, char *reason,
                     size_t size) {
    const Eu4GlPhase *before = &observation->phase[0];
    const Eu4Draw *draw = &observation->draw;
    if (draw->indexed) {
        snprintf(reason, size, "indexed_draw_unsupported");
        return 0;
    }
    if (draw->mode > 6u || draw->count == 0 || draw->first < 0) {
        snprintf(reason, size, "unsupported_draw_mode");
        return 0;
    }
    if (before->draw_buffer != GL_COLOR_ATTACHMENT0) {
        snprintf(reason, size, "unsupported_draw_buffer");
        return 0;
    }
    if (before->attachment_level != 0) {
        snprintf(reason, size, "unsupported_attachment_level");
        return 0;
    }
    if (before->attachment_format != GL_RGBA8) {
        snprintf(reason, size, "unsupported_target_format");
        return 0;
    }
    if (before->attachment_samples > 1) {
        snprintf(reason, size, "multisample_target");
        return 0;
    }
    if (before->depth_attachment_type != 0) {
        snprintf(reason, size, "depth_attachment_present");
        return 0;
    }
    if (before->stencil_attachment_type != 0) {
        snprintf(reason, size, "stencil_attachment_present");
        return 0;
    }
    if (before->attribute_count == 0) {
        snprintf(reason, size, "no_vertex_attributes");
        return 0;
    }
    for (size_t i = 0; i < before->uniform_count; i++) {
        const Eu4GlUniform *uniform = &before->uniforms[i];
        if (uniform->kind == EU4_GL_UNIFORM_UNSUPPORTED) {
            snprintf(reason, size, "unsupported_uniform_type %s", uniform->name);
            return 0;
        }
        if (strlen(uniform->name) >= EU4_NAME_CAP) {
            snprintf(reason, size, "unsupported_uniform_name");
            return 0;
        }
        if (uniform->kind != EU4_GL_UNIFORM_SAMPLER) continue;
        if (uniform->texture_index >= before->texture_count) {
            snprintf(reason, size, "unsupported_texture_format %s", uniform->name);
            return 0;
        }
        const Eu4GlTexture *texture = &before->textures[uniform->texture_index];
        if (texture->binding == 0 || texture->format != GL_RGBA8 ||
            texture->pixels == NULL || texture->width <= 0 || texture->height <= 0) {
            snprintf(reason, size, "unsupported_texture_format %s", uniform->name);
            return 0;
        }
        if (texture->sampler[4] > 0.0f ||
            (mipmapped((GLint)texture->sampler[0]) && texture->sampler[5] > 0.0f)) {
            snprintf(reason, size, "unsupported_texture_levels %s", uniform->name);
            return 0;
        }
    }
    for (size_t i = 0; i < before->attribute_count; i++) {
        const Eu4GlAttribute *attribute = &before->attributes[i];
        if (strlen(attribute->name) >= EU4_NAME_CAP) {
            snprintf(reason, size, "unsupported_attribute_name");
            return 0;
        }
        if (attribute->divisor != 0) {
            snprintf(reason, size, "instance_rate_attribute %s", attribute->name);
            return 0;
        }
        if (attribute->bytes == NULL) {
            snprintf(reason, size, "unsupported_attribute_source %s",
                     attribute->name);
            return 0;
        }
        if (attribute->components < 1 || attribute->components > 4) {
            snprintf(reason, size, "unsupported_attribute_components %s",
                     attribute->name);
            return 0;
        }
        if (attribute->enabled && attribute->stride <= 0) {
            snprintf(reason, size, "unsupported_attribute_stride %s",
                     attribute->name);
            return 0;
        }
    }
    return 1;
}

static int write_report(CaptureReport *report, int complete) {
    char path[EU4_PATH_CAP];
    if (!join(g_config.directory, "observation.json", path, sizeof(path))) return 0;
    FILE *file = NULL;
    if (!exclusive_file(path, &file)) return 0;
    fprintf(file, "{\n  \"status\": ");
    json_string(file, complete ? "complete" : report->status);
    fprintf(file, ",\n  \"reason\": ");
    json_string(file, complete ? "" : report->reason);
    fprintf(file, ",\n  \"evidence_tier\": ");
    json_string(file, report->original_tier ? "original-eu4" : "synthetic");
    fprintf(file, ",\n  \"process\": {\"architecture\": ");
    json_string(file, report->process.architecture != NULL
                          ? report->process.architecture : "unknown");
    fprintf(file, ", \"executable\": ");
    json_string(file, report->process.executable);
    fprintf(file, ", \"sha256\": ");
    json_string(file, report->process.sha256);
    fprintf(file, ", \"image_base\": \"0x%llx\", \"main_image_matched\": %s",
            (unsigned long long)report->process.image_base,
            report->process.image_matched ? "true" : "false");
    if (report->process.caller_known) {
        fprintf(file, ", \"caller_rva\": \"0x%llx\"",
                (unsigned long long)report->process.caller_rva);
    }
    fprintf(file, "},\n  \"context\": {\"vendor\": ");
    json_string(file, report->observation->vendor);
    fprintf(file, ", \"renderer\": ");
    json_string(file, report->observation->renderer);
    fprintf(file, ", \"version\": ");
    json_string(file, report->observation->version);
    fprintf(file, ", \"profile\": %d},\n  \"draw\": {\"mode\": %u, \"first\": %d, "
                "\"count\": %u}",
            (int)report->observation->context_profile,
            report->observation->draw.mode, (int)report->observation->draw.first,
            report->observation->draw.count);
    fprintf(file, ",\n  \"submission_count\": %d", report->submission_count);
    fprintf(file, ",\n  \"continuity\": {\"established\": %s, \"reason\": ",
            report->continuity == 1 ? "true" : "false");
    json_string(file, report->continuity == 1 ? "" : report->continuity_reason);
    fprintf(file, "}");
    fprintf(file, ",\n  \"before\": ");
    if (report->before_present) {
        eu4_gl_observation_write(report->observation, 0, "before", 0, 0, 0,
                                 file_sink, file);
    } else {
        fputs("null", file);
    }
    fprintf(file, ",\n  \"after\": ");
    if (report->after_present) {
        eu4_gl_observation_write(report->observation, 1, "after", 0, 0, 1,
                                 file_sink, file);
    } else {
        fputs("null", file);
    }
    fprintf(file, ",\n  \"artifacts\": [");
    for (size_t i = 0; i < report->artifact_count; i++) {
        const Artifact *artifact = &report->artifacts[i];
        fprintf(file, "%s\n    {\"path\": ", i == 0 ? "" : ",");
        json_string(file, artifact->path);
        fprintf(file, ", \"bytes\": %zu, \"sha256\": ", artifact->bytes);
        json_string(file, artifact->sha256);
        fprintf(file, "}");
    }
    fprintf(file, "%s]\n}\n", report->artifact_count == 0 ? "" : "\n  ");
    if (fclose(file) != 0) {
        unlink(path);
        return 0;
    }
    return 1;
}

static void capture_draw(GLenum mode, GLint first, GLsizei count, void *caller) {
    g_recursing = 1;
    Eu4GlObservation observation = {0};
    CaptureReport report;
    memset(&report, 0, sizeof(report));
    report.status = "failed";
    report.observation = &observation;
    report.original_tier = g_config.original_tier;
    report.process.architecture = EU4_PROCESS_ARCHITECTURE;
    report.submission_count = 1;
    report.continuity = -1;
    char reason[512] = {0};
    int forwarded = 0;
    int complete = 0;

    if (g_config.invalid) {
        set_failure(&report, "failed", "configuration_invalid", g_config.error);
        goto forward;
    }
    if (!identity(&report.process, reason, sizeof(reason))) {
        set_failure(&report, "failed", reason, NULL);
        goto forward;
    }
    if (report.process.image_matched && g_config.has_caller) {
        uint64_t address = (uint64_t)(uintptr_t)caller;
        if (address >= report.process.image_base) {
            report.process.caller_known = 1;
            report.process.caller_rva = address - report.process.image_base;
        }
    }
    if (g_config.original_tier) {
        if (strcmp(report.process.sha256, g_config.expected_sha256) != 0) {
            set_failure(&report, "failed", "executable_identity_mismatch",
                        report.process.sha256);
            goto forward;
        }
    } else if (strcmp(report.process.sha256, g_config.expected_sha256) == 0) {
        set_failure(&report, "failed", "evidence_tier_mismatch",
                    "the executable is the pinned original");
        goto forward;
    }

    Eu4Draw draw = {(uint32_t)mode, (int32_t)first, (uint32_t)count, false, 0, 1};
    Eu4Status status = eu4_gl_observe_before(&observation, &draw, reason,
                                             sizeof(reason));
    if (status != EU4_OK) {
        set_observation_failure(&report, status, reason);
        goto forward;
    }
    report.before_present = 1;
    if (g_config.has_width &&
        observation.phase[0].attachment_width != g_config.width) {
        set_failure(&report, "failed", "target_extent_mismatch", NULL);
        goto forward;
    }
    if (g_config.has_height &&
        observation.phase[0].attachment_height != g_config.height) {
        set_failure(&report, "failed", "target_extent_mismatch", NULL);
        goto forward;
    }

    glDrawArrays(mode, first, count);
    forwarded = 1;

    status = eu4_gl_observe_after(&observation, reason, sizeof(reason));
    if (status != EU4_OK) {
        set_observation_failure(&report, status, reason);
        goto forward;
    }
    report.after_present = 1;

    char continuity_reason[64] = {0};
    if (!continuity(&observation, continuity_reason, sizeof(continuity_reason))) {
        snprintf(report.continuity_reason, sizeof(report.continuity_reason), "%s",
                 continuity_reason);
        set_failure(&report, "failed", continuity_reason, NULL);
        goto forward;
    }
    report.continuity = 1;
    char support_reason[256] = {0};
    if (!supported(&observation, support_reason, sizeof(support_reason))) {
        set_failure(&report, "unsupported", support_reason, NULL);
        goto forward;
    }
    if (!write_payloads(&report)) {
        set_failure(&report, "failed", "payload_write_failed", NULL);
        goto forward;
    }
    complete = 1;
    report.status = "complete";
    report.reason[0] = 0;

forward:
    if (!forwarded) glDrawArrays(mode, first, count);
    if (!write_report(&report, complete)) {
        fprintf(stderr, "eu4 gl capture: cannot write observation.json in %s\n",
                g_config.directory);
    }
    eu4_gl_observation_release(&observation);
    g_recursing = 0;
}

static void interposed_gl_draw_arrays(GLenum mode, GLint first, GLsizei count) {
    void *caller = __builtin_return_address(0);
    /* Every intercepted call forwards exactly one real submission, whether or
     * not the transaction was selected. */
    if (select_draw(mode, first, count, caller)) {
        capture_draw(mode, first, count, caller);
        return;
    }
    glDrawArrays(mode, first, count);
}

__attribute__((used)) static struct {
    const void *replacement;
    const void *replacee;
} eu4_gl_arrays_interpose __attribute__((section("__DATA,__interpose"))) = {
    (const void *)interposed_gl_draw_arrays, (const void *)glDrawArrays,
};

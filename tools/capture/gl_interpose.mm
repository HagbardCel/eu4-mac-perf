/* Original-process interception of one OpenGL draw submission.
 *
 * This adapter owns interception policy only: one prepared request, bounded
 * selection, a process-wide one-shot claim, exactly-once forwarding, and the
 * acquisition report. Every GL observation primitive is the shared
 * tools/capture/gl_observation.c implementation, and the portable meaning of
 * the observed state is the workload contract.
 *
 * Darwin's interposition section installs the replacement. Its own direct
 * glDrawArrays import binds to the unwrapped implementation, so the real draw
 * is forwarded by an ordinary call; no dlsym resolution or executable patching
 * is involved.
 *
 * The operator prepares the request directory and `blobs/`. One selected
 * transaction opens that directory once, reads `request.json` relative to it,
 * and writes every payload and the completion report through the same
 * descriptors with exclusive creation and no symlink following.
 */
#define GL_SILENCE_DEPRECATION
#import <Foundation/Foundation.h>

#include <CommonCrypto/CommonDigest.h>
#include <CoreFoundation/CFNumber.h>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <pthread.h>
#include <stdatomic.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <unistd.h>

#include "capture/gl_observation.h"
#include "capture/gl_serialize.h"

#define EU4_PATH_CAP 4096

#if defined(__x86_64__)
#define EU4_PROCESS_ARCHITECTURE "x86_64"
#elif defined(__arm64__) || defined(__aarch64__)
#define EU4_PROCESS_ARCHITECTURE "arm64"
#else
#define EU4_PROCESS_ARCHITECTURE "unknown"
#endif

typedef struct {
    int enabled;
    char directory[EU4_PATH_CAP];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    int has_caller;
    uint64_t caller_rva;
    uint64_t caller_base;
    int has_mode;
    uint32_t mode;
    int has_first;
    int32_t first;
    int has_count;
    uint32_t count;
    int has_expected_width;
    int32_t expected_width;
    int has_expected_height;
    int32_t expected_height;
} CaptureConfig;

typedef struct {
    char executable[EU4_PATH_CAP];
    char executable_sha256[65];
    char library[EU4_PATH_CAP];
    char library_sha256[65];
    uint64_t image_base;
    int image_matched;
    int caller_known;
    uint64_t caller_rva;
} Identity;

static CaptureConfig g_config;
static pthread_once_t g_once = PTHREAD_ONCE_INIT;
static _Atomic int g_claimed;
static _Thread_local int g_recursing;

static NSString *text(const char *value) {
    return [NSString stringWithUTF8String:value != NULL ? value : ""];
}

static int is_sha256(NSString *value) {
    if (![value isKindOfClass:NSString.class] || value.length != 64) return 0;
    for (NSUInteger i = 0; i < 64; i++) {
        unichar c = [value characterAtIndex:i];
        if (!((c >= '0' && c <= '9') || (c >= 'a' && c <= 'f'))) return 0;
    }
    return 1;
}

static void hash_bytes(const void *bytes, size_t size, char hex[65]) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    CC_SHA256(bytes, (CC_LONG)size, digest);
    for (size_t i = 0; i < sizeof(digest); i++) {
        snprintf(hex + i * 2, 3, "%02x", digest[i]);
    }
    hex[64] = 0;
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
    for (size_t i = 0; i < sizeof(digest); i++) {
        snprintf(hex + i * 2, 3, "%02x", digest[i]);
    }
    hex[64] = 0;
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

/* dyld image zero is not necessarily the main executable. */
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
            if (((const struct mach_header_64 *)header)->filetype != MH_EXECUTE) {
                continue;
            }
        } else if (header->magic != MH_MAGIC || header->filetype != MH_EXECUTE) {
            continue;
        }
        *base = (uint64_t)(uintptr_t)header;
        return 1;
    }
    return 0;
}

static int read_selector(NSDictionary *selection, NSString *key,
                         unsigned long long low, unsigned long long high,
                         int *present, unsigned long long *value) {
    id item = selection[key];
    *present = item != nil;
    if (item == nil) return 1;
    if (![item isKindOfClass:NSNumber.class]) return 0;
    if (CFGetTypeID((__bridge CFTypeRef)item) == CFBooleanGetTypeID()) return 0;
    long long number = [item longLongValue];
    if (number < 0 || (unsigned long long)number < low ||
        (unsigned long long)number > high) {
        return 0;
    }
    *value = (unsigned long long)number;
    return 1;
}

static void initialise(void) {
    const char *request_path = getenv("EU4_GL_CAPTURE_REQUEST");
    if (request_path == NULL || request_path[0] == 0) return;
    NSString *path = [NSString stringWithUTF8String:request_path];
    NSString *directory = [path stringByDeletingLastPathComponent];
    if (directory.length == 0 ||
        snprintf(g_config.directory, sizeof(g_config.directory), "%s",
                 directory.UTF8String) >= (int)sizeof(g_config.directory)) {
        return;
    }
    NSData *request = [NSData dataWithContentsOfFile:path];
    NSDictionary *document = request == nil ? nil :
        [NSJSONSerialization JSONObjectWithData:request options:0 error:NULL];
    if (![document isKindOfClass:NSDictionary.class]) {
        fprintf(stderr, "eu4 gl capture: the prepared request is unreadable\n");
        return;
    }
    id format = document[@"format"];
    if (![format isKindOfClass:NSNumber.class] || [format intValue] != 1) {
        fprintf(stderr, "eu4 gl capture: unsupported request format\n");
        return;
    }
    NSDictionary *executable = document[@"executable"];
    NSDictionary *library = document[@"library"];
    NSDictionary *selection = document[@"selection"];
    if (![executable isKindOfClass:NSDictionary.class] ||
        ![library isKindOfClass:NSDictionary.class] ||
        ![selection isKindOfClass:NSDictionary.class]) {
        fprintf(stderr, "eu4 gl capture: the prepared request is incomplete\n");
        return;
    }
    NSString *executable_sha = executable[@"sha256"];
    NSString *library_sha = library[@"sha256"];
    if (!is_sha256(executable_sha) || !is_sha256(library_sha)) {
        fprintf(stderr, "eu4 gl capture: the prepared identity is malformed\n");
        return;
    }
    snprintf(g_config.executable_sha256, sizeof(g_config.executable_sha256), "%s",
             executable_sha.UTF8String);
    snprintf(g_config.library_sha256, sizeof(g_config.library_sha256), "%s",
             library_sha.UTF8String);
    hash_bytes(request.bytes, request.length, g_config.request_sha256);
    unsigned long long value = 0;
    int present = 0;
    if (!read_selector(selection, @"caller_rva", 0, UINT64_MAX, &present, &value)) {
        goto invalid;
    }
    g_config.has_caller = present;
    g_config.caller_rva = value;
    if (!read_selector(selection, @"mode", 0, 0xFFFF, &present, &value)) goto invalid;
    g_config.has_mode = present;
    g_config.mode = (uint32_t)value;
    if (!read_selector(selection, @"first", 0, INT32_MAX, &present, &value)) goto invalid;
    g_config.has_first = present;
    g_config.first = (int32_t)value;
    if (!read_selector(selection, @"count", 1, INT32_MAX, &present, &value)) goto invalid;
    g_config.has_count = present;
    g_config.count = (uint32_t)value;
    if (!read_selector(selection, @"expected_width", 1, 8192, &present, &value)) {
        goto invalid;
    }
    g_config.has_expected_width = present;
    g_config.expected_width = (int32_t)value;
    if (!read_selector(selection, @"expected_height", 1, 8192, &present, &value)) {
        goto invalid;
    }
    g_config.has_expected_height = present;
    g_config.expected_height = (int32_t)value;
    if (g_config.has_caller) {
        char executable_path[EU4_PATH_CAP];
        if (!current_executable(executable_path, sizeof(executable_path)) ||
            !main_image_base(executable_path, &g_config.caller_base)) {
            fprintf(stderr, "eu4 gl capture: the main image is unavailable\n");
            return;
        }
    }
    g_config.enabled = 1;
    return;
invalid:
    fprintf(stderr, "eu4 gl capture: a request field is outside its supported domain\n");
}

static int select_draw(GLenum mode, GLint first, GLsizei count, void *caller) {
    pthread_once(&g_once, initialise);
    if (!g_config.enabled || g_recursing) return 0;
    if (g_config.has_mode && (uint32_t)mode != g_config.mode) return 0;
    if (g_config.has_first && (int32_t)first != g_config.first) return 0;
    if (g_config.has_count && (uint32_t)count != g_config.count) return 0;
    if (g_config.has_caller) {
        uint64_t address = (uint64_t)(uintptr_t)caller;
        if (g_config.caller_base == 0 || address < g_config.caller_base ||
            address - g_config.caller_base != g_config.caller_rva) {
            return 0;
        }
    }
    int expected = 0;
    return atomic_compare_exchange_strong(&g_claimed, &expected, 1);
}

static void eu4_gl_draw_arrays_replacement(GLenum mode, GLint first,
                                           GLsizei count);
static ssize_t read_fully(int descriptor, uint8_t *cursor, size_t remaining);
static NSData *read_relative(int directory, NSString *name);

static int identity_collect(Identity *identity, NSString **reason) {
    if (!current_executable(identity->executable, sizeof(identity->executable)) ||
        !hash_file(identity->executable, identity->executable_sha256)) {
        *reason = @"process_identity_unavailable";
        return 0;
    }
    identity->image_matched = main_image_base(identity->executable,
                                              &identity->image_base);
    Dl_info info;
    if (dladdr((void *)&eu4_gl_draw_arrays_replacement, &info) == 0 ||
        info.dli_fname == NULL) {
        *reason = @"library_identity_unavailable";
        return 0;
    }
    char resolved[EU4_PATH_CAP];
    if (realpath(info.dli_fname, resolved) == NULL ||
        strlen(resolved) >= sizeof(identity->library)) {
        *reason = @"library_identity_unavailable";
        return 0;
    }
    snprintf(identity->library, sizeof(identity->library), "%s", resolved);
    if (!hash_file(identity->library, identity->library_sha256)) {
        *reason = @"library_identity_unavailable";
        return 0;
    }
    return 1;
}

static NSDictionary *process_record(const Identity *identity) {
    char build[64] = {0};
    size_t length = sizeof(build);
    if (sysctlbyname("kern.osversion", build, &length, NULL, 0) != 0) build[0] = 0;
    NSMutableDictionary *process = [@{
        @"architecture": @(EU4_PROCESS_ARCHITECTURE),
        @"macos_build": text(build),
        @"executable": text(identity->executable),
        @"sha256": text(identity->executable_sha256),
        @"library": text(identity->library),
        @"library_sha256": text(identity->library_sha256),
        @"image_base": [NSString stringWithFormat:@"0x%llx",
                        (unsigned long long)identity->image_base],
        @"main_image_matched": @(identity->image_matched ? YES : NO),
    } mutableCopy];
    if (identity->caller_known) {
        process[@"caller_rva"] = [NSString stringWithFormat:@"0x%llx",
                                  (unsigned long long)identity->caller_rva];
    }
    return process;
}

static NSString *continuity_result(const Eu4GlObservation *observation) {
    const Eu4GlContinuity *before = &observation->continuity[0];
    const Eu4GlContinuity *after = &observation->continuity[1];
    if (before->context != after->context) return @"context_changed";
    if (before->draw_framebuffer != after->draw_framebuffer ||
        before->read_framebuffer != after->read_framebuffer ||
        before->draw_buffer != after->draw_buffer ||
        before->read_buffer != after->read_buffer) {
        return @"framebuffer_changed";
    }
    if (before->attachment_type != after->attachment_type ||
        before->attachment_name != after->attachment_name ||
        before->attachment_level != after->attachment_level ||
        before->internal_format != after->internal_format ||
        before->width != after->width || before->height != after->height ||
        before->samples != after->samples || before->depth_type != after->depth_type ||
        before->stencil_type != after->stencil_type) {
        return @"attachment_changed";
    }
    return nil;
}

/* Acquisition limits not already enforced by the shared observation scope. */
static NSString *acquisition_problem(const Eu4GlObservation *observation) {
    const Eu4Workload *workload = &observation->state[0];
    if (workload->state.blend) {
        const uint32_t factors[4] = {
            workload->state.blend_src_rgb, workload->state.blend_dst_rgb,
            workload->state.blend_src_alpha, workload->state.blend_dst_alpha};
        for (size_t i = 0; i < 4; i++) {
            if (factors[i] >= 0x8001u && factors[i] <= 0x8004u) {
                return @"unsupported_blend_constant";
            }
        }
    }
    for (size_t i = 0; i < workload->attribute_count; i++) {
        if (workload->attributes[i].divisor != 0) {
            return @"instance_rate_attribute";
        }
    }
    return workload->state.gl_captured ? nil : @"state_not_captured";
}

static NSData *read_relative(int directory, NSString *name) {
    int descriptor = openat(directory, name.UTF8String, O_RDONLY | O_NOFOLLOW);
    if (descriptor < 0) return nil;
    struct stat status;
    if (fstat(descriptor, &status) != 0 || status.st_size <= 0 ||
        status.st_size > (1 << 20)) {
        close(descriptor);
        return nil;
    }
    NSMutableData *data = [NSMutableData dataWithLength:(NSUInteger)status.st_size];
    ssize_t received = 0;
    size_t total = 0;
    while (total < data.length &&
           (received = read_fully(descriptor,
                                  (uint8_t *)data.mutableBytes + total,
                                  data.length - total)) > 0) {
        total += (size_t)received;
    }
    close(descriptor);
    return total == data.length ? data : nil;
}

static ssize_t read_fully(int descriptor, uint8_t *cursor, size_t remaining) {
    size_t total = 0;
    while (total < remaining) {
        ssize_t received = read(descriptor, cursor + total, remaining - total);
        if (received <= 0) break;
        total += (size_t)received;
    }
    return (ssize_t)total;
}

/* One exclusive writer for payloads and the completion report. */
static BOOL write_exclusive(int directory, int blobs, NSString *relative,
                            NSData *data, NSMutableArray *artifacts) {
    BOOL nested = [relative hasPrefix:@"blobs/"];
    NSString *name = nested ? [relative substringFromIndex:6] : relative;
    int parent = nested ? blobs : directory;
    if (parent < 0) return NO;
    int descriptor = openat(parent, name.UTF8String,
                            O_WRONLY | O_CREAT | O_EXCL | O_NOFOLLOW, 0644);
    if (descriptor < 0) return NO;
    const uint8_t *cursor = (const uint8_t *)data.bytes;
    NSUInteger remaining = data.length;
    while (remaining > 0) {
        ssize_t written = write(descriptor, cursor, remaining);
        if (written <= 0) break;
        cursor += written;
        remaining -= (NSUInteger)written;
    }
    BOOL ok = remaining == 0;
    if (close(descriptor) != 0) ok = NO;
    if (!ok) {
        unlinkat(parent, name.UTF8String, 0);
        return NO;
    }
    if (artifacts != nil) {
        char digest[65];
        hash_bytes(data.bytes, data.length, digest);
        [artifacts addObject:@{@"path": relative, @"bytes": @(data.length),
                               @"sha256": text(digest)}];
    }
    return YES;
}

static NSData *bytes_data(Eu4Bytes bytes) {
    return [NSData dataWithBytes:bytes.data length:bytes.size];
}

static BOOL write_payloads(int directory, const Eu4GlObservation *observation,
                           NSMutableArray *artifacts) {
    int blobs = openat(directory, "blobs", O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (blobs < 0) return NO;
    const Eu4Workload *workload = &observation->state[0];
    BOOL ok = YES;
    ok = ok && write_exclusive(directory, blobs, @"observed-0-restore.bgra",
                               [NSData dataWithBytesNoCopy:(void *)observation->image[0]
                                                    length:observation->image_bytes[0]
                                              freeWhenDone:NO], artifacts);
    ok = ok && write_exclusive(directory, blobs, @"observed-0-post.bgra",
                               [NSData dataWithBytesNoCopy:(void *)observation->image[1]
                                                    length:observation->image_bytes[1]
                                              freeWhenDone:NO], artifacts);
    NSString *context = [NSString stringWithFormat:@"%s\n%s\n%s\n%d\n",
                         observation->vendor, observation->renderer,
                         observation->version, (int)observation->context_profile];
    ok = ok && write_exclusive(directory, blobs, @"observed-context.txt",
                               [context dataUsingEncoding:NSUTF8StringEncoding],
                               artifacts);
    ok = ok && write_exclusive(directory, blobs, @"blobs/shader-vertex.bin",
                               bytes_data(workload->program.vertex), artifacts);
    ok = ok && write_exclusive(directory, blobs, @"blobs/shader-fragment.bin",
                               bytes_data(workload->program.fragment), artifacts);
    for (size_t i = 0; ok && i < workload->buffer_count; i++) {
        NSString *relative = [NSString stringWithFormat:@"blobs/buffer-%zu.bin", i];
        ok = write_exclusive(directory, blobs, relative,
                             bytes_data(workload->buffers[i].bytes), artifacts);
    }
    for (size_t i = 0; ok && i < workload->texture_count; i++) {
        NSString *relative = [NSString stringWithFormat:@"blobs/texture-%zu.bin", i];
        ok = write_exclusive(directory, blobs, relative,
                             bytes_data(workload->textures[i].levels[0].data),
                             artifacts);
    }
    for (size_t i = 0; ok && i < workload->uniform_count; i++) {
        NSString *relative = [NSString stringWithFormat:@"blobs/uniform-%s.bin",
                              workload->uniforms[i].name];
        ok = write_exclusive(directory, blobs, relative,
                             bytes_data(workload->uniforms[i].data), artifacts);
    }
    close(blobs);
    return ok;
}

static void eu4_gl_draw_arrays_replacement(GLenum mode, GLint first,
                                           GLsizei count) {
    void *caller = __builtin_return_address(0);
    if (!select_draw(mode, first, count, caller)) {
        glDrawArrays(mode, first, count);
        return;
    }
    g_recursing = 1;
    @autoreleasepool {
        Eu4GlObservation observation = {0};
        eu4_gl_observation_scope(&observation, EU4_GL_SCOPE_CAPTURE);
        Identity identity = {};
        NSString *failure = nil;
        NSString *failure_status = @"failed";
        NSMutableArray *artifacts = [NSMutableArray array];
        NSMutableDictionary *report = [@{
            @"request_sha256": text(g_config.request_sha256),
            @"draw": @{@"mode": @(mode), @"first": @(first), @"count": @(count)},
            @"submission_count": @0,
            @"continuity": @{@"established": @NO, @"reason": @""},
        } mutableCopy];
        char reason[512] = {0};
        int directory = open(g_config.directory,
                             O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
        NSData *request = directory >= 0 ? read_relative(directory, @"request.json")
                                         : nil;
        if (directory < 0 || request == nil) {
            failure = @"request_unavailable";
        } else {
            char digest[65];
            hash_bytes(request.bytes, request.length, digest);
            if (strcmp(digest, g_config.request_sha256) != 0) {
                failure = @"request_identity_mismatch";
            }
        }
        if (failure == nil && !identity_collect(&identity, &failure)) {
            failure_status = @"failed";
        } else if (failure == nil) {
            report[@"process"] = process_record(&identity);
            if (g_config.has_caller && identity.image_matched) {
                uint64_t address = (uint64_t)(uintptr_t)caller;
                if (address >= identity.image_base) {
                    identity.caller_known = 1;
                    identity.caller_rva = address - identity.image_base;
                    report[@"process"] = process_record(&identity);
                }
            }
            if (strcmp(identity.executable_sha256,
                       g_config.executable_sha256) != 0) {
                failure = @"executable_identity_mismatch";
            } else if (strcmp(identity.library_sha256,
                              g_config.library_sha256) != 0) {
                failure = @"library_identity_mismatch";
            }
        }
        if (failure == nil) {
            Eu4Draw draw = {.mode = (uint32_t)mode, .first = (int32_t)first,
                            .count = (uint32_t)count, .indexed = false,
                            .index_buffer = EU4_NO_BUFFER, .instance_count = 1};
            Eu4Status status = eu4_gl_observe_before(&observation, &draw, reason,
                                                     sizeof(reason));
            if (status != EU4_OK) {
                failure = text(reason);
                failure_status = status == EU4_UNSUPPORTED ? @"unsupported"
                                                            : @"failed";
            }
        }
        if (failure == nil) {
            if (g_config.has_expected_width &&
                observation.continuity[0].width != g_config.expected_width) {
                failure = @"expected_width_mismatch";
            } else if (g_config.has_expected_height &&
                       observation.continuity[0].height !=
                           g_config.expected_height) {
                failure = @"expected_height_mismatch";
            }
        }
        if (failure == nil) {
            NSString *problem = acquisition_problem(&observation);
            if (problem != nil) {
                failure = problem;
                failure_status = @"unsupported";
            } else {
                Eu4Status status = eu4_workload_validate(&observation.state[0],
                                                         reason, sizeof(reason));
                if (status != EU4_OK) {
                    failure = text(reason);
                    failure_status = status == EU4_UNSUPPORTED ? @"unsupported"
                                                                : @"failed";
                }
            }
        }

        /* Exactly one forwarding site, reached on every selected path. */
        glDrawArrays(mode, first, count);
        report[@"submission_count"] = @1;

        if (failure == nil) {
            Eu4Status status = eu4_gl_observe_continuity(&observation, reason,
                                                         sizeof(reason));
            if (status != EU4_OK) {
                failure = text(reason);
                failure_status = status == EU4_UNSUPPORTED ? @"unsupported"
                                                            : @"failed";
            } else {
                NSString *continuity = continuity_result(&observation);
                report[@"continuity"] = @{
                    @"established": @(continuity == nil),
                    @"reason": continuity ?: @""};
                if (continuity != nil) {
                    failure = continuity;
                } else if (!write_payloads(directory, &observation, artifacts)) {
                    failure = @"payload_write_failed";
                }
            }
        }

        report[@"context"] = eu4_gl_context_record(&observation);
        report[@"before"] = observation.state_present[0]
            ? eu4_gl_phase_record(&observation, 0, @"before", 0, 0, 0)
            : [NSNull null];
        report[@"after"] = observation.continuity_present[1]
            ? eu4_gl_continuity_record(&observation, 1) : [NSNull null];
        report[@"artifacts"] = artifacts;
        report[@"status"] = failure == nil ? @"complete" : failure_status;
        report[@"reason"] = failure ?: @"";
        NSData *data = [NSJSONSerialization dataWithJSONObject:report
                                                       options:NSJSONWritingPrettyPrinted |
                                                               NSJSONWritingSortedKeys
                                                         error:NULL];
        if (directory >= 0 && data != nil) {
            write_exclusive(directory, -1, @"observation.json", data, nil);
        } else {
            fprintf(stderr, "eu4 gl capture: cannot write the report\n");
        }
        if (directory >= 0) close(directory);
        eu4_gl_observation_release(&observation);
    }
    g_recursing = 0;
}

__attribute__((used)) static struct {
    const void *replacement;
    const void *replacee;
} eu4_gl_arrays_interpose __attribute__((section("__DATA,__interpose"))) = {
    (const void *)eu4_gl_draw_arrays_replacement, (const void *)glDrawArrays,
};

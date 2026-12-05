/* Observe a bounded sequence of original GL submissions. The original call
 * always runs once. Only the acquisition owns files or retains state. */
#define GL_SILENCE_DEPRECATION
#import <AppKit/AppKit.h>
#include <objc/runtime.h>

#include <CoreFoundation/CFNumber.h>
#include <atomic>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <fcntl.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/stat.h>
#include <sys/sysctl.h>
#include <time.h>
#include <unistd.h>

#include "capture/gl_observation.h"
#include "capture/gl_serialize.h"
#include "sha256.h"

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
    uint32_t submissions;
    bool start_clear;
    bool startup;
    uint32_t frames;
    uint32_t max_operations;
    uint64_t max_bytes;
    uint32_t duration_ms;
    int32_t uniform_probe;
    char directory[EU4_PATH_CAP];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    int has_caller;
    uint64_t caller_rva;
    uint64_t caller_base;
    char caller_executable[EU4_PATH_CAP];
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
static pthread_mutex_t g_transaction_lock = PTHREAD_MUTEX_INITIALIZER;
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
    eu4_sha256_hex(digest, hex);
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

/* One strict signed-64-bit integral decoder for the format and selectors. */
static int read_integer(id item, long long low, long long high,
                        long long *value) {
    if (![item isKindOfClass:NSNumber.class]) return 0;
    CFTypeRef object = (__bridge CFTypeRef)item;
    if (CFGetTypeID(object) != CFNumberGetTypeID()) return 0;
    if (CFNumberIsFloatType((CFNumberRef)object)) return 0;
    long long number = 0;
    if (!CFNumberGetValue((CFNumberRef)object, kCFNumberSInt64Type, &number)) {
        return 0;
    }
    if ([item compare:@(number)] != NSOrderedSame) return 0;
    if (number < low || number > high) return 0;
    *value = number;
    return 1;
}

static int read_selector(NSDictionary *selection, NSString *key, long long low,
                         long long high, int *present, long long *value) {
    id item = selection[key];
    *present = item != nil;
    return item == nil || read_integer(item, low, high, value);
}

/* A caller belongs to the observed process only when dladdr resolves it to the
 * main executable image and the address lies inside that image. */
static int caller_identity(void *caller, const char *executable, uint64_t base,
                           uint64_t *rva) {
    Dl_info info;
    if (base == 0 || dladdr(caller, &info) == 0 || info.dli_fname == NULL) {
        return 0;
    }
    char resolved[EU4_PATH_CAP];
    if (realpath(info.dli_fname, resolved) == NULL ||
        strcmp(resolved, executable) != 0) {
        return 0;
    }
    if (info.dli_fbase == NULL ||
        (uint64_t)(uintptr_t)info.dli_fbase != base) {
        return 0;
    }
    uint64_t address = (uint64_t)(uintptr_t)caller;
    if (address < base) return 0;
    *rva = address - base;
    return 1;
}

static NSData *read_relative(int directory, NSString *name);

static void initialise(void) {
    const char *request_path = getenv("EU4_GL_CAPTURE_REQUEST");
    if (request_path == NULL || request_path[0] == 0) return;
    struct stat status;
    if (lstat(request_path, &status) != 0 || !S_ISREG(status.st_mode)) {
        fprintf(stderr, "eu4 gl capture: the prepared request is not a regular file\n");
        return;
    }
    NSString *path = [NSString stringWithUTF8String:request_path];
    NSString *directory = [path stringByDeletingLastPathComponent];
    if (directory.length == 0 ||
        snprintf(g_config.directory, sizeof(g_config.directory), "%s",
                 directory.UTF8String) >= (int)sizeof(g_config.directory)) {
        return;
    }
    int parent = open(g_config.directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (parent < 0) return;
    NSData *request = read_relative(parent, @"request.json");
    close(parent);
    NSDictionary *document = request == nil ? nil :
        [NSJSONSerialization JSONObjectWithData:request options:0 error:NULL];
    if (![document isKindOfClass:NSDictionary.class]) {
        fprintf(stderr, "eu4 gl capture: the prepared request is unreadable\n");
        return;
    }
    long long version = 0;
    if (!read_integer(document[@"format"], 1, 1, &version)) {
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
    static const char *const keys[] = {"caller_rva", "mode", "first", "count",
                                       "expected_width", "expected_height",
                                       "submissions", "max_operations", "max_bytes", "duration_ms", "start_clear", "uniform_probe", "frames", "startup"};
    for (NSString *key in selection.allKeys) {
        BOOL known = NO;
        for (size_t i = 0; i < sizeof(keys) / sizeof(keys[0]); i++) {
            if ([key isEqualToString:@(keys[i])]) known = YES;
        }
        if (!known) {
            fprintf(stderr, "eu4 gl capture: unknown request selector\n");
            return;
        }
    }
    snprintf(g_config.executable_sha256, sizeof(g_config.executable_sha256), "%s",
             executable_sha.UTF8String);
    snprintf(g_config.library_sha256, sizeof(g_config.library_sha256), "%s",
             library_sha.UTF8String);
    long long value = 0;
    int present = 0;
    if (!eu4_sha256_bytes(request.bytes, request.length, g_config.request_sha256)) goto invalid;
    if (!read_selector(selection, @"caller_rva", 0, INT64_MAX, &present, &value)) {
        goto invalid;
    }
    g_config.has_caller = present;
    g_config.caller_rva = (uint64_t)value;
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
    if (!read_selector(selection, @"submissions", 1, 100000, &present, &value)) goto invalid;
    g_config.submissions = present ? (uint32_t)value : 1;
    if (!read_selector(selection, @"frames", 1, 16, &present, &value)) goto invalid;
    if (present && selection[@"submissions"]) goto invalid;
    g_config.frames = present ? (uint32_t)value : 0;
    if (!read_selector(selection, @"startup", 1, 1, &present, &value)) goto invalid;
    if (present && !g_config.frames) goto invalid;
    g_config.startup = present;
    if (!read_selector(selection, @"max_operations", 1, 100000, &present, &value)) goto invalid;
    g_config.max_operations = present ? (uint32_t)value : g_config.frames ? 4096 : g_config.submissions;
    if (!read_selector(selection, @"max_bytes", 1, 2LL << 30, &present, &value)) goto invalid;
    g_config.max_bytes = present ? (uint64_t)value : 256u << 20;
    if (!read_selector(selection, @"duration_ms", 1, 120000, &present, &value)) goto invalid;
    g_config.duration_ms = present ? (uint32_t)value : 30000;
    if (!read_selector(selection, @"start_clear", 1, 1, &present, &value)) goto invalid;
    g_config.start_clear = present;
    if (!read_selector(selection, @"uniform_probe", 0, 511, &present, &value)) goto invalid;
    g_config.uniform_probe = present ? (int32_t)value + 1 : 0;
    if ((g_config.start_clear || g_config.frames) &&
        (g_config.has_mode || g_config.has_first || g_config.has_count)) goto invalid;
    if (g_config.frames && (g_config.has_caller || g_config.start_clear ||
                            g_config.has_expected_width || g_config.has_expected_height)) goto invalid;
    if (g_config.has_caller) {
        char executable_path[EU4_PATH_CAP];
        if (!current_executable(executable_path, sizeof(executable_path)) ||
            !main_image_base(executable_path, &g_config.caller_base)) {
            fprintf(stderr, "eu4 gl capture: the main image is unavailable\n");
            return;
        }
        snprintf(g_config.caller_executable, sizeof(g_config.caller_executable),
                 "%s", executable_path);
    }
    g_config.enabled = 1;
    return;
invalid:
    fprintf(stderr, "eu4 gl capture: a request field is outside its supported domain\n");
}

static int select_submission(const Eu4Draw *draw, bool clear, void *caller) {
    if (!g_config.enabled || (g_config.start_clear ? !clear : !draw)) return 0;
    if (g_config.has_mode && draw->mode != g_config.mode) return 0;
    if (g_config.has_first && (draw->indexed || draw->first != g_config.first)) return 0;
    if (g_config.has_count && draw->count != g_config.count) return 0;
    if (g_config.has_caller) {
        uint64_t rva = 0;
        if (!caller_identity(caller, g_config.caller_executable,
                             g_config.caller_base, &rva) ||
            rva != g_config.caller_rva) {
            return 0;
        }
    }
    return 1;
}

static int identity_collect(Identity *identity, NSString **reason) {
    if (!current_executable(identity->executable, sizeof(identity->executable)) ||
        !hash_file(identity->executable, identity->executable_sha256)) {
        *reason = @"process_identity_unavailable";
        return 0;
    }
    identity->image_matched = main_image_base(identity->executable,
                                              &identity->image_base);
    Dl_info info;
    if (dladdr((void *)&identity_collect, &info) == 0 ||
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

/* One checked read loop for a file opened relative to the admitted directory. */
static NSData *read_relative(int directory, NSString *name) {
    int descriptor = openat(directory, name.UTF8String, O_RDONLY | O_NOFOLLOW);
    if (descriptor < 0) return nil;
    struct stat status;
    if (fstat(descriptor, &status) != 0 || !S_ISREG(status.st_mode) || status.st_size <= 0 ||
        status.st_size > (1 << 20)) {
        close(descriptor);
        return nil;
    }
    NSMutableData *data = [NSMutableData dataWithLength:(NSUInteger)status.st_size];
    uint8_t *cursor = (uint8_t *)data.mutableBytes;
    size_t total = 0;
    while (total < data.length) {
        ssize_t received = read(descriptor, cursor + total, data.length - total);
        if (received <= 0) break;
        total += (size_t)received;
    }
    close(descriptor);
    return total == data.length ? data : nil;
}

static BOOL write_exclusive(int directory, int blobs, NSString *relative,
                            NSData *data, NSMutableArray *artifacts) {
    BOOL nested = [relative hasPrefix:@"blobs/"];
    NSString *name = nested ? [relative substringFromIndex:6] : relative;
    int parent = nested ? blobs : directory;
    if (parent < 0) return NO;
    char computed[65];
    if (artifacts != nil && !eu4_sha256_bytes(data.bytes, data.length, computed)) return NO;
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
        [artifacts addObject:@{@"path": relative, @"bytes": @(data.length),
                               @"sha256": text(computed)}];
    }
    return YES;
}

static NSData *encode(NSDictionary *record) {
    return [NSJSONSerialization dataWithJSONObject:record
        options:NSJSONWritingSortedKeys error:NULL];
}

static uint64_t monotonic_ms() {
    return clock_gettime_nsec_np(CLOCK_UPTIME_RAW) / 1000000;
}

struct Transaction {
    Eu4GlAcquisition acquisition;
    NSMutableDictionary *report = [NSMutableDictionary dictionary];
    NSMutableArray *submissions = [NSMutableArray array];
    NSMutableArray *lifecycle = [NSMutableArray array];
    NSMutableArray *observations = [NSMutableArray array];
    NSMutableArray *artifacts = [NSMutableArray array];
    NSMutableDictionary *images = [NSMutableDictionary dictionary];
    int directory = -1;
    const void *context;
    uint64_t thread = 0;
    uint64_t start_ms;
    bool forwarding = false;
    NSUInteger frames = 0;
    bool drawable_needs_clear = false;
    NSString *unrepresented;
    NSUInteger observed_bytes = 0;
    NSString *failure;
    NSString *status = @"failed";
};
static std::atomic<Transaction *> g_acquisition;
static bool g_finished;

static void start(Transaction &tx, void *caller) {
    tx.start_ms = monotonic_ms();
    tx.context = CGLGetCurrentContext();
    pthread_threadid_np(NULL, &tx.thread);
    tx.directory = open(g_config.directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    NSData *request = tx.directory < 0 ? nil : read_relative(tx.directory, @"request.json");
    char digest[65];
    Identity identity = {};
    NSString *identity_failure = nil;
    if (request == nil || !eu4_sha256_bytes(request.bytes, request.length, digest) ||
        strcmp(digest, g_config.request_sha256) != 0) {
        tx.failure = @"request_identity_mismatch";
    } else if (identity_collect(&identity, &identity_failure)) {
        identity.caller_known = identity.image_matched &&
            caller_identity(caller, identity.executable, identity.image_base,
                            &identity.caller_rva);
        tx.report[@"process"] = process_record(&identity);
        if (strcmp(identity.executable_sha256, g_config.executable_sha256) != 0)
            tx.failure = @"executable_identity_mismatch";
        else if (strcmp(identity.library_sha256, g_config.library_sha256) != 0)
            tx.failure = @"library_identity_mismatch";
    } else {
        tx.failure = identity_failure;
    }
    tx.report[@"pid"] = @(getpid());
    tx.report[@"thread"] = @(tx.thread);
    tx.report[@"request_sha256"] = text(g_config.request_sha256);
}

static void record_image(Transaction &tx, const Eu4GlObservation &observation, int phase) {
    NSUInteger i = tx.acquisition.operations.count - 1;
    NSUInteger target = [tx.acquisition.targets indexOfObjectPassingTest:
        ^BOOL(NSDictionary *record, NSUInteger, BOOL *) {
            return [record[@"id"] isEqual:tx.acquisition.output];
        }];
    NSString *file = phase == 0
        ? [NSString stringWithFormat:@"frame-%lu-pre.bgra", (unsigned long)tx.frames]
        : [NSString stringWithFormat:@"observed-%lu-post.bgra", (unsigned long)i];
    NSData *pixels = [NSData dataWithBytes:observation.image[phase] length:observation.image_bytes[phase]];
    char digest[65];
    if (!eu4_sha256_bytes(pixels.bytes, pixels.length, digest)) {
        tx.failure = @"image_digest_failed";
        return;
    }
    tx.images[file] = pixels;
    [tx.observations addObject:@{@"operation": @(i), @"target": @(target),
        @"width": @(observation.continuity[phase].width), @"height": @(observation.continuity[phase].height),
        @"layout": @"BGRA8", @"origin": @"lower_left", @"sha256": text(digest), @"file": file}];
}

static void finish(Transaction &tx) {
    tx.report[@"duration_ms"] = @(monotonic_ms() - tx.start_ms);
    if (!tx.failure && monotonic_ms() - tx.start_ms >= g_config.duration_ms) {
        tx.failure = @"duration_limit";
        tx.status = @"incomplete";
    }
    if (tx.failure == nil && tx.unrepresented == nil) {
        NSData *manifest = encode(eu4_gl_workload(tx.acquisition));
        char digest[65];
        if (!manifest || !eu4_sha256_bytes(manifest.bytes, manifest.length, digest)) {
            tx.failure = @"workload_serialization_failed";
        } else {
            NSData *observations = encode(@{@"format_version": @1, @"execution": @"reference",
                @"input_sha256": text(digest), @"observations": tx.observations});
            NSUInteger bytes = manifest.length + observations.length;
            for (NSData *data in tx.acquisition.payloads.allValues) bytes += data.length;
            for (NSData *data in tx.images.allValues) bytes += data.length;
            tx.report[@"retained_bytes"] = @(bytes);
            if (bytes > g_config.max_bytes) {
                tx.failure = @"byte_limit";
                tx.status = @"incomplete";
            } else {
                int blobs = openat(tx.directory, "blobs", O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
                BOOL ok = blobs >= 0;
                for (NSString *path in tx.acquisition.payloads)
                    if (ok) ok = write_exclusive(tx.directory, blobs, path,
                                                tx.acquisition.payloads[path], nil);
                if (blobs >= 0) close(blobs);
                for (NSString *path in tx.images)
                    if (ok) ok = write_exclusive(tx.directory, -1, path, tx.images[path], tx.artifacts);
                if (!ok || !observations ||
                    !write_exclusive(tx.directory, -1, @"observations.json", observations, tx.artifacts) ||
                    !write_exclusive(tx.directory, -1, @"workload.json", manifest, tx.artifacts))
                    tx.failure = @"payload_write_failed";
            }
        }
    }
    if (tx.unrepresented && tx.failure == nil) {
        tx.failure = tx.unrepresented;
        tx.status = @"unsupported";
    }
    for (NSString *path in tx.images) {
        if (tx.failure && [path hasPrefix:@"frame-"] &&
            ![tx.artifacts filteredArrayUsingPredicate:
                [NSPredicate predicateWithFormat:@"path == %@", path]].count &&
            !write_exclusive(tx.directory, -1, path, tx.images[path], tx.artifacts)) {
            tx.failure = @"frame_image_write_failed";
            tx.status = @"failed";
        }
    }
    tx.report[@"frame_count"] = @(tx.frames);
    tx.report[@"requested_boundary_reached"] = @(g_config.frames
        ? tx.frames == g_config.frames : tx.submissions.count == g_config.submissions);
    tx.report[@"artifacts"] = tx.artifacts;
    tx.report[@"submissions"] = tx.submissions;
    tx.report[@"lifecycle"] = tx.lifecycle;
    tx.report[@"submission_count"] = @(tx.submissions.count);
    tx.report[@"operation_count"] = @(tx.acquisition.operations.count);
    tx.report[@"status"] = tx.failure ? tx.status : @"complete";
    tx.report[@"reason"] = tx.failure ?: @"";
    tx.report[@"stop"] = tx.failure ?: (g_config.frames ? @"frame_count" : @"submission_count");
    if (tx.directory >= 0) {
        NSData *data = encode(tx.report);
        if (data) write_exclusive(tx.directory, -1, @"observation.json", data, nil);
        close(tx.directory);
    }
}

static void close_transaction() {
    finish(*g_acquisition.load());
    delete g_acquisition.load();
    g_acquisition = nullptr;
    g_finished = true;
}

static void acquisition_deadline(void *) {
    pthread_mutex_lock(&g_transaction_lock);
    @autoreleasepool {
        if (g_acquisition) {
            Transaction &tx = *g_acquisition.load();
            if (!tx.failure) {
                tx.failure = @"duration_limit";
                tx.status = @"incomplete";
            }
            if (!tx.forwarding) close_transaction();
        }
    }
    pthread_mutex_unlock(&g_transaction_lock);
}

static void begin_transaction(void *caller, NSString *boundary) {
    g_acquisition = new Transaction{};
    start(*g_acquisition.load(), caller);
    g_acquisition.load()->report[@"start"] = boundary;
    dispatch_after_f(dispatch_time(DISPATCH_TIME_NOW,
        (int64_t)g_config.duration_ms * NSEC_PER_MSEC),
        dispatch_get_global_queue(QOS_CLASS_UTILITY, 0), nullptr, acquisition_deadline);
}

/* Only the documented Cocoa message is used as a presentation boundary.
 * Match the SDL context to the actual current CGL context before reading. */
using ContextMethod = void (*)(NSOpenGLContext *, SEL);
static ContextMethod g_flush;
static ContextMethod g_current;

static void observe_present(NSOpenGLContext *context, SEL selector) {
    if (g_recursing || !CGLGetCurrentContext() || context.CGLContextObj != CGLGetCurrentContext()) {
        g_flush(context, selector);
        return;
    }
    g_recursing = 1;
    pthread_once(&g_once, initialise);
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        uint64_t thread = 0;
        pthread_threadid_np(NULL, &thread);
        Transaction *tx = g_acquisition.load();
        bool selected = tx && !tx->failure && g_config.frames &&
            tx->context == context.CGLContextObj && tx->thread == thread;
        if (selected) {
            Eu4GlObservation observation = {};
            observation.scope = EU4_GL_SCOPE_CAPTURE;
            observation.drawable_image = true;
            char reason[512] = {};
            Eu4Status status = eu4_gl_observe_present(&observation, reason, sizeof(reason));
            NSMutableDictionary *event = [@{@"sequence": @(tx->submissions.count),
                @"kind": @"NSOpenGLContext.flushBuffer", @"thread": @(thread),
                @"side": @"before_swap", @"frame": @(tx->frames)} mutableCopy];
            NSDictionary *drawable = tx->acquisition.target_ids[@"drawable"];
            const Eu4GlContinuity &witness = observation.continuity[0];
            bool replayable = status == EU4_OK && !tx->unrepresented && !tx->drawable_needs_clear &&
                tx->observed_bytes + observation.image_bytes[0] <= g_config.max_bytes &&
                [drawable[@"width"] intValue] == witness.width &&
                [drawable[@"height"] intValue] == witness.height &&
                tx->acquisition.operations.count < g_config.max_operations;
            if (replayable) {
                event[@"first_operation"] = @(tx->acquisition.operations.count);
                tx->acquisition.output = drawable[@"id"];
                [tx->acquisition.operations addObject:@{@"kind": @"frame"}];
                event[@"operation_end"] = @(tx->acquisition.operations.count);
                event[@"before"] = eu4_gl_continuity_record(&observation, 0);
                record_image(*tx, observation, 0);
                event[@"image"] = tx->observations.lastObject[@"file"];
                tx->observed_bytes += observation.image_bytes[0];
            } else if (status == EU4_OK &&
                       tx->observed_bytes + observation.image_bytes[0] <= g_config.max_bytes) {
                NSString *path = [NSString stringWithFormat:@"frame-%lu-pre.bgra",
                                  (unsigned long)tx->frames];
                tx->images[path] = [NSData dataWithBytes:observation.image[0]
                                                 length:observation.image_bytes[0]];
                tx->observed_bytes += observation.image_bytes[0];
                event[@"image"] = path;
                event[@"before"] = eu4_gl_continuity_record(&observation, 0);
            } else {
                event[@"reason"] = status == EU4_OK ? @"byte_limit" : text(reason);
                if (status == EU4_OK) {
                    tx->failure = @"byte_limit";
                    tx->status = @"incomplete";
                }
            }
            eu4_gl_observation_release(&observation);
            tx->forwarding = true;
            pthread_mutex_unlock(&g_transaction_lock);
            g_flush(context, selector);
            pthread_mutex_lock(&g_transaction_lock);
            tx->forwarding = false;
            event[@"forwarded"] = @YES;
            [tx->submissions addObject:event];
            tx->frames++;
            tx->drawable_needs_clear = true;
            if (!replayable)
                tx->unrepresented = tx->unrepresented ?: @"drawable_continuity_unrepresented";
            if (tx->failure || tx->frames == g_config.frames) close_transaction();
        } else {
            pthread_mutex_unlock(&g_transaction_lock);
            g_flush(context, selector);
            pthread_mutex_lock(&g_transaction_lock);
            if (!g_finished && !g_acquisition && g_config.enabled && g_config.frames &&
                !g_config.startup && CGLGetCurrentContext() == context.CGLContextObj)
                begin_transaction(nullptr, @"after_present");
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
    g_recursing = 0;
}

static void observe_activation(NSOpenGLContext *context, SEL selector) {
    g_current(context, selector);
    if (g_recursing || !CGLGetCurrentContext()) return;
    pthread_once(&g_once, initialise);
    pthread_mutex_lock(&g_transaction_lock);
    if (g_config.enabled && g_config.startup && !g_finished && !g_acquisition) {
        @autoreleasepool {
            begin_transaction(nullptr, @"context_activation");
            g_acquisition.load()->report[@"context_class"] = NSStringFromClass(context.class);
        }
    }
    pthread_mutex_unlock(&g_transaction_lock);
}

__attribute__((constructor)) static void install_cocoa_observation() {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    Class context = objc_getClass("NSOpenGLContext");
    Method flush = class_getInstanceMethod(context, @selector(flushBuffer));
    Method current = class_getInstanceMethod(context, @selector(makeCurrentContext));
    if (flush) g_flush = (ContextMethod)method_setImplementation(flush, (IMP)observe_present);
    if (current) g_current = (ContextMethod)method_setImplementation(current, (IMP)observe_activation);
}

template <class Forward>
static void capture_submission(const Eu4Draw *draw, GLbitfield mask, void *caller,
                               NSString *kind, Forward forward, NSString *unsupported = nil,
                               NSDictionary *(^describe)(void) = nil) {
    if (g_recursing) {
        forward();
        return;
    }
    pthread_once(&g_once, initialise);
    pthread_mutex_lock(&g_transaction_lock);
    if (!g_finished && !g_acquisition && !g_config.frames &&
        select_submission(draw, [kind isEqualToString:@"glClear"], caller)) {
        @autoreleasepool { begin_transaction(caller, draw ? @"selected_draw" : @"selected_clear"); }
    }
    if (!g_acquisition) {
        pthread_mutex_unlock(&g_transaction_lock);
        forward();
        return;
    }
    g_recursing = 1;
    @autoreleasepool {
        Transaction &tx = *g_acquisition.load();
        uint64_t thread = 0;
        pthread_threadid_np(NULL, &thread);
        if (thread != tx.thread || CGLGetCurrentContext() != tx.context) {
            if (!tx.failure) {
                tx.status = @"incomplete";
                tx.failure = @"context_or_thread_changed";
            }
            pthread_mutex_unlock(&g_transaction_lock);
            g_recursing = 0;
            forward();
            return;
        }
        if (tx.failure == nil && monotonic_ms() - tx.start_ms >= g_config.duration_ms) {
            tx.status = @"incomplete";
            tx.failure = @"duration_limit";
        }
        if (tx.failure == nil && (g_config.frames ? tx.submissions.count : tx.acquisition.operations.count) >=
            g_config.max_operations) {
            tx.status = @"incomplete";
            tx.failure = @"operation_limit";
        }
        if (tx.failure == nil && unsupported) {
            tx.status = @"unsupported";
            tx.failure = unsupported;
        }
        Eu4GlObservation observation = {};
        observation.scope = EU4_GL_SCOPE_CAPTURE;
        observation.known_attachment = eu4_gl_known_attachment;
        observation.target_texture = eu4_gl_target_texture;
        observation.attachment_owner = &tx.acquisition;
        observation.uniform_probe = g_config.uniform_probe;
        observation.skip_post_image = g_config.frames || tx.submissions.count + 1 != g_config.submissions;
        NSMutableDictionary *event = [@{@"sequence": @(tx.submissions.count),
            @"kind": kind,
            @"thread": @(thread), @"first_operation": @(tx.acquisition.operations.count)}
            mutableCopy];
        if (describe) event[@"native"] = describe();
        char reason[512] = {};
        if (tx.failure == nil) {
            Eu4Status result = draw
                ? eu4_gl_observe_before(&observation, draw, reason, sizeof(reason))
                : eu4_gl_observe_clear(&observation, mask, reason, sizeof(reason));
            if (draw && observation.native_program[0])
                event[@"interface"] = eu4_gl_interface_record(&observation);
            const Eu4GlContinuity &witness = observation.continuity[0];
            if (result == EU4_OK && tx.submissions.count == 0 &&
                g_config.has_expected_width && witness.width != g_config.expected_width) {
                tx.failure = @"expected_width_mismatch";
            } else if (result == EU4_OK && tx.submissions.count == 0 &&
                g_config.has_expected_height && witness.height != g_config.expected_height) {
                tx.failure = @"expected_height_mismatch";
            } else if (result != EU4_OK) {
                tx.failure = text(reason);
                tx.status = result == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
            }
            if (result == EU4_OK && !witness.draw_framebuffer && tx.drawable_needs_clear) {
                const Eu4Clear &clear = observation.operation[0].value.clear;
                bool full = !draw && !clear.state.scissor &&
                    clear.state.color_mask[0] && clear.state.color_mask[1] &&
                    clear.state.color_mask[2] && clear.state.color_mask[3];
                if (full) tx.drawable_needs_clear = false;
                else {
                    tx.failure = @"post_swap_drawable_contents_unknown";
                    tx.status = @"unsupported";
                }
            }
            if (result == EU4_OK) {
                event[@"before"] = eu4_gl_continuity_record(&observation, 0);
                event[@"active_attributes"] = @(observation.active_attributes[0]);
                event[@"active_uniforms"] = @(observation.active_uniforms[0]);
            }
        }

        tx.forwarding = true;
        pthread_mutex_unlock(&g_transaction_lock);
        forward();
        pthread_mutex_lock(&g_transaction_lock);
        tx.forwarding = false;
        event[@"forwarded"] = @YES;

        if (tx.failure == nil) {
            Eu4Status result = eu4_gl_observe_continuity(&observation, reason, sizeof(reason));
            if (result != EU4_OK) {
                tx.failure = text(reason);
                tx.status = result == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
            } else {
                event[@"after"] = eu4_gl_continuity_record(&observation, 1);
                tx.failure = continuity_result(&observation);
                if (!tx.failure) tx.failure = eu4_gl_append(tx.acquisition, &observation, event);
                if (!tx.failure && !observation.skip_post_image) record_image(tx, observation, 1);
            }
        }
        if (g_config.frames && tx.failure && [tx.status isEqual:@"unsupported"]) {
            event[@"reason"] = tx.failure;
            tx.unrepresented = tx.unrepresented ?: tx.failure;
            tx.failure = nil;
            tx.status = @"failed";
        }
        event[@"operation_end"] = @(tx.acquisition.operations.count);
        [tx.submissions addObject:event];
        if (!tx.report[@"context"] && observation.context)
            tx.report[@"context"] = eu4_gl_context_record(&observation);
        if (!tx.failure) {
            NSUInteger bytes = 0;
            for (NSDictionary *resource in tx.acquisition.resources)
                bytes += [resource[@"bytes"] unsignedIntegerValue];
            if (bytes + observation.image_bytes[1] > g_config.max_bytes ||
                tx.acquisition.operations.count > g_config.max_operations ||
                monotonic_ms() - tx.start_ms >= g_config.duration_ms) {
                tx.status = @"incomplete";
                tx.failure = bytes + observation.image_bytes[1] > g_config.max_bytes ? @"byte_limit" :
                    tx.acquisition.operations.count > g_config.max_operations ? @"operation_limit" :
                    @"duration_limit";
            }
        }
        eu4_gl_observation_release(&observation);
        if (tx.failure || (!g_config.frames && tx.submissions.count == g_config.submissions))
            close_transaction();
    }
    g_recursing = 0;
    pthread_mutex_unlock(&g_transaction_lock);
}

static void capture_arrays(GLenum mode, GLint first, GLsizei count) {
    Eu4Draw draw = {.mode = mode, .first = first, .count = (uint32_t)count,
                    .index_buffer = EU4_NO_BUFFER, .instance_count = 1};
    capture_submission(&draw, 0, __builtin_return_address(0), @"glDrawArrays",
                 [&] { glDrawArrays(mode, first, count); });
}

static void capture_elements(GLenum mode, GLsizei count, GLenum type,
                             const void *indices) {
    uintptr_t offset = (uintptr_t)indices;
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .index_buffer = EU4_NO_BUFFER,
                    .index_offset = (uint32_t)offset, .instance_count = 1};
    capture_submission(&draw, 0, __builtin_return_address(0), @"glDrawElements",
                 [&] { glDrawElements(mode, count, type, indices); },
                 offset > UINT32_MAX ? @"index_offset_unsupported" : nil);
}

static void capture_end() {
    capture_submission(nullptr, 0, __builtin_return_address(0), @"glEnd",
                       [] { glEnd(); }, @"immediate_mode_unrepresented");
}

static void capture_clear(GLbitfield mask) {
    capture_submission(nullptr, mask, __builtin_return_address(0), @"glClear",
                       [&] { glClear(mask); });
}

static GLint binding(GLenum name) {
    GLint value = 0;
    glGetIntegerv(name, &value);
    return value;
}

static void capture_copy(GLenum target, GLint level, GLint dx, GLint dy, GLint x,
                         GLint y, GLsizei width, GLsizei height) {
    capture_submission(nullptr, 0, __builtin_return_address(0), @"glCopyTexSubImage2D",
        [&] { glCopyTexSubImage2D(target, level, dx, dy, x, y, width, height); },
        @"framebuffer_copy_unrepresented", ^NSDictionary *{
            return @{@"read_framebuffer": @(binding(GL_READ_FRAMEBUFFER_BINDING)),
                @"read_buffer": @(binding(GL_READ_BUFFER)), @"texture_target": @(target),
                @"destination_texture": target == GL_TEXTURE_2D
                    ? @(binding(GL_TEXTURE_BINDING_2D)) : (id)[NSNull null],
                @"level": @(level), @"source_region": @[@(x), @(y), @(width), @(height)],
                @"destination_offset": @[@(dx), @(dy)]};
        });
}

/* Observe only forwarded lifecycle calls. Bytes come from effective GL storage
 * before consumption; upload pointers and mapped ranges are never dereferenced. */
static void lifecycle(NSString *kind, GLuint name, NSString *action, bool new_storage,
                      bool resolved = false) {
    if (g_recursing || !name) return;
    pthread_mutex_lock(&g_transaction_lock);
    @autoreleasepool {
        if (g_acquisition && !g_acquisition.load()->failure) {
            Transaction &tx = *g_acquisition.load();
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            if (thread != tx.thread || CGLGetCurrentContext() != tx.context) {
                tx.status = @"incomplete";
                tx.failure = @"resource_context_or_thread_changed";
            } else {
                if ([kind isEqual:@"texture"] && ![action isEqual:@"delete"] &&
                    eu4_gl_target_texture(&tx.acquisition, name)) {
                    tx.status = @"unsupported";
                    tx.failure = @"target_texture_cpu_mutation_unrepresented";
                }
                NSString *key = [NSString stringWithFormat:@"%@/%u", kind, name];
                unsigned generation = [tx.acquisition.generations[key] unsignedIntValue];
                if (new_storage) tx.acquisition.generations[key] = @(++generation);
                [tx.lifecycle addObject:@{@"before_submission": @(tx.submissions.count),
                    @"kind": kind, @"name": @(name), @"generation": @(generation),
                    @"action": action, @"resolved": @(resolved)}];
                if (tx.lifecycle.count > g_config.max_operations * 16u) {
                    tx.status = @"incomplete";
                    tx.failure = @"lifecycle_limit";
                }
            }
        }
    }
    pthread_mutex_unlock(&g_transaction_lock);
}

static GLuint buffer_binding(GLenum target) {
    if (g_recursing || !g_acquisition) return 0;
    if (target == GL_ARRAY_BUFFER) return (GLuint)binding(GL_ARRAY_BUFFER_BINDING);
    if (target == GL_ELEMENT_ARRAY_BUFFER) return (GLuint)binding(GL_ELEMENT_ARRAY_BUFFER_BINDING);
    return 0;
}

static GLuint texture_binding(GLenum target) {
    return !g_recursing && g_acquisition && target == GL_TEXTURE_2D
        ? (GLuint)binding(GL_TEXTURE_BINDING_2D) : 0;
}

using BufferData = void (*)(GLenum, GLsizeiptr, const void *, GLenum);
using BufferSubData = void (*)(GLenum, GLintptr, GLsizeiptr, const void *);
using DeleteBuffers = void (*)(GLsizei, const GLuint *);
static std::atomic<BufferData> g_buffer_data_arb;
static std::atomic<BufferSubData> g_buffer_sub_data_arb;
static std::atomic<DeleteBuffers> g_delete_buffers_arb;

template <bool arb>
static void capture_buffer_data(GLenum target, GLsizeiptr size, const void *data, GLenum usage) {
    GLuint name = buffer_binding(target);
    (arb ? g_buffer_data_arb.load() : glBufferData)(target, size, data, usage);
    lifecycle(@"buffer", name, @"storage", true, arb);
}

template <bool arb>
static void capture_buffer_sub_data(GLenum target, GLintptr offset, GLsizeiptr size,
                                    const void *data) {
    GLuint name = buffer_binding(target);
    (arb ? g_buffer_sub_data_arb.load() : glBufferSubData)(target, offset, size, data);
    lifecycle(@"buffer", name, @"content", false, arb);
}

template <bool arb>
static void capture_delete_buffers(GLsizei count, const GLuint *names) {
    (arb ? g_delete_buffers_arb.load() : glDeleteBuffers)(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsBuffer(names[i])) lifecycle(@"buffer", names[i], @"delete", true, arb);
}

static void capture_tex_image(GLenum target, GLint level, GLint internal, GLsizei width,
                              GLsizei height, GLint border, GLenum format, GLenum type,
                              const void *pixels) {
    GLuint name = texture_binding(target);
    glTexImage2D(target, level, internal, width, height, border, format, type, pixels);
    if (level == 0) lifecycle(@"texture", name, @"storage", true);
}

static void capture_tex_sub_image(GLenum target, GLint level, GLint x, GLint y,
                                  GLsizei width, GLsizei height, GLenum format,
                                  GLenum type, const void *pixels) {
    GLuint name = texture_binding(target);
    glTexSubImage2D(target, level, x, y, width, height, format, type, pixels);
    if (level == 0) lifecycle(@"texture", name, @"content", false);
}

static void capture_delete_textures(GLsizei count, const GLuint *names) {
    glDeleteTextures(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsTexture(names[i])) lifecycle(@"texture", names[i], @"delete", true);
}

using CompressedImage = void (*)(GLenum, GLint, GLenum, GLsizei, GLsizei,
                                GLint, GLsizei, const void *);
static std::atomic<CompressedImage> g_compressed_image;

static void capture_compressed_image(GLenum target, GLint level, GLenum format,
                                     GLsizei width, GLsizei height, GLint border,
                                     GLsizei size, const void *data) {
    GLuint name = texture_binding(target);
    g_compressed_image.load()(target, level, format, width, height, border, size, data);
    if (level == 0) lifecycle(@"texture", name, @"storage", true, true);
}

using BaseVertex = void (*)(GLenum, GLsizei, GLenum, const void *, GLint);
using Instanced = void (*)(GLenum, GLsizei, GLenum, const void *, GLsizei);
using Blit = void (*)(GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLbitfield, GLenum);
static std::atomic<BaseVertex> g_base_vertex;
static std::atomic<Instanced> g_instanced;
static std::atomic<Blit> g_blit;

static void capture_base_vertex(GLenum mode, GLsizei count, GLenum type,
                                const void *indices, GLint base) {
    uintptr_t offset = (uintptr_t)indices;
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .index_buffer = EU4_NO_BUFFER,
                    .index_offset = (uint32_t)offset, .base_vertex = base, .instance_count = 1};
    capture_submission(&draw, 0, __builtin_return_address(0), @"glDrawElementsBaseVertex",
        [&] { g_base_vertex.load()(mode, count, type, indices, base); },
        offset > UINT32_MAX || base != 0 ? @"base_vertex_or_offset_unsupported" : nil);
}

static void capture_instanced(GLenum mode, GLsizei count, GLenum type,
                              const void *indices, GLsizei instances) {
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .instance_count = (uint32_t)instances};
    capture_submission(&draw, 0, __builtin_return_address(0), @"glDrawElementsInstancedARB",
        [&] { g_instanced.load()(mode, count, type, indices, instances); },
        @"instanced_draw_unsupported");
}

static void capture_blit(GLint sx, GLint sy, GLint ex, GLint ey, GLint dx, GLint dy,
                         GLint fx, GLint fy, GLbitfield mask, GLenum filter) {
    capture_submission(nullptr, 0, __builtin_return_address(0), @"glBlitFramebufferEXT",
        [&] { g_blit.load()(sx, sy, ex, ey, dx, dy, fx, fy, mask, filter); },
        @"framebuffer_blit_unrepresented", ^NSDictionary *{
            return @{@"read_framebuffer": @(binding(GL_READ_FRAMEBUFFER_BINDING)),
                @"draw_framebuffer": @(binding(GL_DRAW_FRAMEBUFFER_BINDING)),
                @"read_buffer": @(binding(GL_READ_BUFFER)), @"draw_buffer": @(binding(GL_DRAW_BUFFER)),
                @"source_region": @[@(sx), @(sy), @(ex), @(ey)],
                @"destination_region": @[@(dx), @(dy), @(fx), @(fy)],
                @"mask": @(mask), @"filter": @(filter)};
        });
}

template <class Function>
static void *resolve_route(void *handle, const char *name, Function wrapper,
                           std::atomic<Function> &original) {
    void *symbol = dlsym(handle, name);
    if (!symbol || symbol == (void *)wrapper) return symbol;
    Function expected = nullptr;
    if (original.compare_exchange_strong(expected, (Function)symbol) || expected == (Function)symbol)
        return (void *)wrapper;
    return symbol;
}

static void *capture_lookup(void *handle, const char *name) {
    /* Keep relative lookups in the original call frame. Only a concrete GL
     * handle and a small set of observed engine resolver names are routed. */
    if ((intptr_t)handle > 0 && name && getenv("EU4_GL_CAPTURE_REQUEST")) {
        if (strcmp(name, "glDrawElementsBaseVertex") == 0)
            return resolve_route(handle, name, capture_base_vertex, g_base_vertex);
        if (strcmp(name, "glDrawElementsInstancedARB") == 0)
            return resolve_route(handle, name, capture_instanced, g_instanced);
        if (strcmp(name, "glBufferDataARB") == 0)
            return resolve_route(handle, name, capture_buffer_data<true>, g_buffer_data_arb);
        if (strcmp(name, "glBufferSubDataARB") == 0)
            return resolve_route(handle, name, capture_buffer_sub_data<true>, g_buffer_sub_data_arb);
        if (strcmp(name, "glDeleteBuffersARB") == 0)
            return resolve_route(handle, name, capture_delete_buffers<true>, g_delete_buffers_arb);
        if (strcmp(name, "glCompressedTexImage2D") == 0)
            return resolve_route(handle, name, capture_compressed_image, g_compressed_image);
        if (strcmp(name, "glBlitFramebufferEXT") == 0)
            return resolve_route(handle, name, capture_blit, g_blit);
    }
    [[clang::musttail]] return dlsym(handle, name);
}

__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} interpositions[] __attribute__((section("__DATA,__interpose"))) = {
    {(const void *)capture_arrays, (const void *)glDrawArrays},
    {(const void *)capture_elements, (const void *)glDrawElements},
    {(const void *)capture_clear, (const void *)glClear},
    {(const void *)capture_end, (const void *)glEnd},
    {(const void *)capture_copy, (const void *)glCopyTexSubImage2D},
    {(const void *)capture_lookup, (const void *)dlsym},
    {(const void *)capture_buffer_data<false>, (const void *)glBufferData},
    {(const void *)capture_buffer_sub_data<false>, (const void *)glBufferSubData},
    {(const void *)capture_delete_buffers<false>, (const void *)glDeleteBuffers},
    {(const void *)capture_tex_image, (const void *)glTexImage2D},
    {(const void *)capture_tex_sub_image, (const void *)glTexSubImage2D},
    {(const void *)capture_delete_textures, (const void *)glDeleteTextures},
};

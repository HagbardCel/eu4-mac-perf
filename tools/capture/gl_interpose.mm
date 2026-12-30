/* Observe a bounded sequence of original GL submissions. The original call
 * always runs once. Only the acquisition owns files or retains state. */
#define GL_SILENCE_DEPRECATION
#import <AppKit/AppKit.h>
#include <objc/runtime.h>

#include <CoreFoundation/CFNumber.h>
#include <algorithm>
#include <atomic>
#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>
#include <dispatch/dispatch.h>
#include <fcntl.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/socket.h>
#include <sys/stat.h>
#include <dlfcn.h>
#include <sys/sysctl.h>
#include <time.h>
#include <unistd.h>

#include <math.h>
#include <execinfo.h>
#include "capture/gl_observation.h"
#include "capture/gl_serialize.h"
#include "capture/gl_shadow_upload.h"
#include "draw_semantics.h"
#include "live/live_patch.h"
#include "live/readable_range.h"
#include "process_identity.h"
#include "workload_io.h"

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
    bool startup, workload;
    uint32_t frames;
    uint32_t max_operations;
    uint64_t max_bytes;
    uint32_t duration_ms, skip_presentations, present_indices[16], present_count, transfer;
    uint32_t shadow_after;
    bool shadow_consumer;
    int32_t uniform_probe;
    char directory[EU4_PATH_CAP];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    char observer_sha256[65];
    char candidate_path[EU4_PATH_CAP];
    bool gl_live, resolve_effect;
    uint64_t caller_base;
    NSDictionary<NSString *, NSNumber *> *selectors;
} CaptureConfig;

static CaptureConfig g_config;
static pthread_once_t g_once = PTHREAD_ONCE_INIT;
static pthread_mutex_t g_transaction_lock = PTHREAD_MUTEX_INITIALIZER;
static _Thread_local int g_recursing;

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
    if (!eu4_is_sha256_string(executable_sha) || !eu4_is_sha256_string(library_sha)) {
        fprintf(stderr, "eu4 gl capture: the prepared identity is malformed\n");
        return;
    }
    NSString *mode = document[@"mode"];
    if (mode != nil) {
        if (![mode isKindOfClass:NSString.class] || ![mode isEqualToString:@"gl-live"]) {
            fprintf(stderr, "eu4 gl capture: the request mode is not supported\n");
            return;
        }
        NSDictionary *observer = document[@"observer"];
        NSString *observer_sha = [observer isKindOfClass:NSDictionary.class] ? observer[@"sha256"] : nil;
        NSString *candidate_path = library[@"path"];
        if (![observer isKindOfClass:NSDictionary.class] ||
            !eu4_is_sha256_string(observer_sha) ||
            ![candidate_path isKindOfClass:NSString.class] || candidate_path.length == 0 ||
            candidate_path.UTF8String == NULL ||
            strlen(candidate_path.UTF8String) >= sizeof(g_config.candidate_path) ||
            snprintf(g_config.candidate_path, sizeof(g_config.candidate_path), "%s",
                     candidate_path.UTF8String) >= (int)sizeof(g_config.candidate_path)) {
            fprintf(stderr, "eu4 gl capture: the reconstructed-GL identity is malformed\n");
            return;
        }
        snprintf(g_config.observer_sha256, sizeof(g_config.observer_sha256), "%s",
                 observer_sha.UTF8String);
        g_config.gl_live = true;
    } else if (document[@"observer"] != nil) {
        fprintf(stderr, "eu4 gl capture: an original capture carries no candidate observer\n");
        return;
    }
    NSDictionary *bounds = @{
        @"caller_rva": @[@0, @(INT64_MAX)], @"mode": @[@0, @0xffff],
        @"first": @[@0, @(INT32_MAX)], @"count": @[@1, @(INT32_MAX)],
        @"expected_width": @[@1, @8192], @"expected_height": @[@1, @8192],
        @"submissions": @[@1, @100000], @"max_operations": @[@1, @100000],
        @"max_bytes": @[@1, @(2LL << 30)], @"duration_ms": @[@1, @120000],
        @"start_clear": @[@1, @1], @"uniform_probe": @[@0, @511],
        @"frames": @[@1, @16], @"startup": @[@1, @1], @"skip_presentations": @[@1, @100000],
        @"transfer": @[@1, @3],
        @"shadow_after": @[@1, @100000],
        @"shadow_consumer": @[@1, @1],
    };
    uint32_t effect_caller = 0, occurrence = 0;
    g_config.resolve_effect = selection[@"function"] != nil;
    if (g_config.resolve_effect && !eu4_io_resolve_selection(selection, &effect_caller, &occurrence))
        return;
    NSString *intent = selection[@"intent"];
    g_config.workload = [intent isEqual:@"workload"];
    if (intent && (!selection[@"present_indices"] ||
                   (!g_config.workload && ![intent isEqual:@"observation"]))) return;
    for (NSString *key in selection) {
        if ([key isEqual:@"intent"]) continue;
        if (g_config.resolve_effect && [@[@"function", @"resource", @"phase", @"occurrence"] containsObject:key])
            continue;
        if ([key isEqual:@"present_indices"]) {
            if (!eu4_io_present_indices(selection[key], g_config.present_indices, &g_config.present_count))
                return;
            continue;
        }
        NSArray *range = bounds[key];
        if (!range || !read_integer(selection[key], [range[0] longLongValue],
                                    [range[1] longLongValue], &version)) return;
    }
    snprintf(g_config.executable_sha256, sizeof(g_config.executable_sha256), "%s", executable_sha.UTF8String);
    snprintf(g_config.library_sha256, sizeof(g_config.library_sha256), "%s", library_sha.UTF8String);
    if (!eu4_sha256_bytes(request.bytes, request.length, g_config.request_sha256)) return;
    g_config.selectors = selection;
    g_config.frames = [selection[@"frames"] unsignedIntValue];
    if (g_config.present_count) g_config.frames = g_config.present_count;
    g_config.transfer = g_config.resolve_effect ? 1 : [selection[@"transfer"] unsignedIntValue];
    g_config.submissions = g_config.resolve_effect ? occurrence :
                           ([selection[@"submissions"] unsignedIntValue] ?: 1);
    g_config.max_operations = [selection[@"max_operations"] unsignedIntValue] ?:
        (g_config.frames ? 4096 : (g_config.submissions > 4096 ? g_config.submissions : 4096));
    g_config.max_bytes = [selection[@"max_bytes"] unsignedLongLongValue] ?: 256u << 20;
    g_config.duration_ms = [selection[@"duration_ms"] unsignedIntValue] ?: 30000;
    g_config.startup = g_config.workload || selection[@"startup"] != nil;
    g_config.start_clear = selection[@"start_clear"] != nil;
    g_config.uniform_probe = selection[@"uniform_probe"] ? [selection[@"uniform_probe"] intValue] + 1 : 0;
    if ((g_config.start_clear || g_config.frames) &&
        (selection[@"mode"] || selection[@"first"] || selection[@"count"])) return;
    g_config.skip_presentations = [selection[@"skip_presentations"] unsignedIntValue];
    g_config.shadow_after = [selection[@"shadow_after"] unsignedIntValue];
    g_config.shadow_consumer = selection[@"shadow_consumer"] != nil;
    if (g_config.shadow_consumer && !g_config.shadow_after) return;
    if (g_config.shadow_after && (g_config.gl_live || !getenv("EU4_GL_SHADOW_FD") ||
                                 selection.count != (g_config.shadow_consumer ? 2 : 1))) return;
    if (g_config.shadow_consumer) g_config.frames = 1;
    if ((g_config.startup && !g_config.frames) ||
        (g_config.skip_presentations && (!g_config.frames || g_config.startup))) return;
    if (g_config.frames && (selection[@"submissions"] || selection[@"caller_rva"] ||
                            g_config.start_clear || selection[@"expected_width"] ||
                            selection[@"expected_height"])) return;
    if (g_config.present_count && ((!g_config.workload && g_config.startup) || g_config.skip_presentations)) return;
    if (g_config.transfer && (g_config.frames || g_config.start_clear || selection[@"mode"] ||
                              selection[@"first"] || selection[@"count"] ||
                              selection[@"uniform_probe"])) return;
    char binary[EU4_PATH_CAP];
    if (!eu4_current_executable(binary, sizeof(binary)) ||
        !eu4_main_image_base(binary, &g_config.caller_base)) return;
    g_config.enabled = g_config.shadow_after == 0;
}

/* Both images must be present in this process; a loaded name alone does not
 * establish reconstructed rendering, which the active-context comparison owns. */
static bool candidate_loaded(void) {
    if (!g_config.gl_live) return false;
    char expected[EU4_PATH_CAP];
    if (realpath(g_config.candidate_path, expected) == NULL) return false;
    for (uint32_t i = 0; i < _dyld_image_count(); i++) {
        const char *name = _dyld_get_image_name(i);
        if (name == NULL) continue;
        char resolved[EU4_PATH_CAP];
        if (realpath(name, resolved) == NULL || strcmp(resolved, expected) != 0) continue;
        char digest[65] = {0};
        return eu4_hash_file(expected, digest) &&
               strcmp(digest, g_config.library_sha256) == 0;
    }
    return false;
}

static NSString *installed_sites(void) {
    void *module = dlopen(g_config.candidate_path, RTLD_NOLOAD | RTLD_FIRST | RTLD_LAZY);
    if (!module) return nil;
    const char *record = (const char *)dlsym(module, "eu4_gl_live_installed");
    NSString *sites = record && strnlen(record, 8192) < 8192 ? text(record) : nil;
    dlclose(module);
    return sites.length ? sites : nil;
}

/* Shared caller identity helpers for original and reconstructed graphics
 * entry points. Raw callers stay available for native transfer boundaries;
 * logical callers identify the engine frame outside the GL wrapper. */
static bool caller_rva(const void *address, uint64_t *rva) {
    return g_config.caller_base != 0 &&
           eu4_caller_identity(address, g_config.caller_base, rva);
}

static bool caller_library_symbol(const void *address, const char *name) {
    void *symbol = dlsym(RTLD_DEFAULT, name);
    if (symbol == nullptr) return false;
    Dl_info info = {};
    return dladdr(address, &info) && info.dli_saddr == symbol;
}

static bool caller_original_clear(const void *address) {
    uint64_t rva = 0;
    if (caller_rva(address, &rva) && rva >= 0x15ea552 && rva < 0x15ea6b5)
        return true;
    /* A synthetic fixture exposes GfxClear because it cannot place code at the
     * pinned EU4 RVA. Only the current main image can supply that fallback. */
    static void *const symbol =
        [] { return dlsym(RTLD_DEFAULT, "GfxClear"); }();
    Dl_info info = {};
    return symbol != nullptr && dladdr(address, &info) &&
           info.dli_saddr == symbol &&
           (void *)info.dli_fbase == (void *)(uintptr_t)g_config.caller_base;
}

static bool caller_reconstructed_clear(const void *address) {
    static void *const symbol =
        [] { return dlsym(RTLD_DEFAULT, "eu4_gl_live_clear"); }();
    Dl_info info = {};
    return symbol != nullptr && dladdr(address, &info) &&
           info.dli_saddr == symbol;
}

static bool caller_pinned_wrapper(const void *address) {
    uint64_t rva = 0;
    if (caller_rva(address, &rva)) {
        if ((rva >= 0x15ea552 && rva < 0x15ea6b5) ||
            (rva >= 0x15ea789 && rva < 0x15eaa77) ||
            (rva >= 0x15eaa77 && rva < 0x15eac96) ||
            (rva >= 0x15eac9c && rva < 0x15ead87) ||
            (rva >= 0x15ece13 && rva < 0x15ece63))
            return true;
    }
    return caller_original_clear(address);
}

static bool caller_reconstructed_wrapper(const void *address) {
    static void *const symbols[] = {
        dlsym(RTLD_DEFAULT, "eu4_gl_live_draw"),
        dlsym(RTLD_DEFAULT, "eu4_gl_live_draw_indexed"),
        dlsym(RTLD_DEFAULT, "eu4_gl_live_clear"),
        dlsym(RTLD_DEFAULT, "eu4_gl_live_resolve")};
    Dl_info info = {};
    if (!dladdr(address, &info)) return false;
    for (void *symbol : symbols)
        if (symbol != nullptr && info.dli_saddr == symbol) return true;
    return false;
}

static uint32_t g_selected_clear_invocations;

static bool requested_clear_caller(uint64_t *caller) {
    NSNumber *selected = g_config.start_clear ? g_config.selectors[@"caller_rva"] : nil;
    if (selected == nil) return false;
    *caller = [selected unsignedLongLongValue];
    return *caller != 0;
}

/* One stack walk shared by ordinary logical-caller normalization and the
 * clear-boundary observer. A boundary is recognized only on the stack; no
 * caller address is manufactured from the capture shape. */
static void *discover_engine_caller(void *fallback, bool clear,
                                    bool *original, bool *reconstructed) {
    if (original != nullptr) *original = false;
    if (reconstructed != nullptr) *reconstructed = false;
    if (g_config.caller_base == 0) return fallback;
    void *stack[64];
    const int count = backtrace(stack, 64);
    bool inside = false;
    for (int i = 0; i < count; ++i) {
        bool orig = false, recon = false;
        bool boundary;
        if (clear) {
            orig = caller_original_clear(stack[i]);
            recon = caller_reconstructed_clear(stack[i]);
            boundary = orig || recon;
        } else {
            boundary = caller_pinned_wrapper(stack[i]) ||
                       caller_reconstructed_wrapper(stack[i]);
        }
        if (!inside) {
            if (boundary) {
                inside = true;
                if (original != nullptr) *original = orig;
                if (reconstructed != nullptr) *reconstructed = recon;
            }
            continue;
        }
        uint64_t rva = 0;
        if (clear) {
            if (!orig && !recon && caller_rva(stack[i], &rva) &&
                !caller_pinned_wrapper(stack[i]) &&
                !caller_reconstructed_wrapper(stack[i]))
                return stack[i];
        } else if (caller_rva(stack[i], &rva) &&
                   !caller_pinned_wrapper(stack[i])) {
            return stack[i];
        }
    }
    if (original != nullptr) *original = false;
    if (reconstructed != nullptr) *reconstructed = false;
    return fallback;
}

static void *logical_engine_caller(void *caller) {
    return discover_engine_caller(caller, false, nullptr, nullptr);
}

/* Recognize the selected `_GfxClear` boundary itself and return the engine
 * caller outside any wrapper. An unrecognized return address yields no
 * boundary evidence. */
static void *clear_engine_caller(void *fallback, bool *original,
                                 bool *reconstructed) {
    return discover_engine_caller(fallback, true, original, reconstructed);
}

static int select_submission(const Eu4Draw *draw, bool clear, void *caller) {
    if (!g_config.enabled || (g_config.start_clear ? !clear : !draw)) return 0;
    if (g_config.selectors[@"mode"] && draw->mode != [g_config.selectors[@"mode"] unsignedIntValue]) return 0;
    if (g_config.selectors[@"first"] && (draw->indexed || draw->first != [g_config.selectors[@"first"] intValue])) return 0;
    if (g_config.selectors[@"count"] && draw->count != [g_config.selectors[@"count"] unsignedIntValue]) return 0;
    if (g_config.selectors[@"caller_rva"]) {
        uint64_t rva = 0;
        if (!caller_rva(caller, &rva) ||
            rva != [g_config.selectors[@"caller_rva"] unsignedLongLongValue]) {
            return 0;
        }
    }
    return 1;
}

// The original _GfxPresent call to SDL returns at this pinned-image RVA.
static constexpr uint64_t kPresentSwapReturn = 0x15ea6db;
static uint32_t g_engine_presentations;
static uint32_t g_matching_transfers;

static const void *engine_present_caller() {
    void *stack[64];
    const int count = backtrace(stack, 64);
    bool present = false;
    for (int i = 1; i < count; ++i) {
        uint64_t rva = 0;
        if (caller_rva(stack[i], &rva)) {
            if (present) return stack[i];
            present = rva == kPresentSwapReturn;
        } else if (!present &&
                   caller_library_symbol(stack[i], "eu4_gl_live_present")) {
            present = true;
        }
    }
    return nullptr;
}

static bool resolve_copy_boundary(const void *caller) {
    constexpr uint64_t kPinnedResolveReturn = 0x15ece4c;
    uint64_t rva = 0;
    return (caller_rva(caller, &rva) && rva == kPinnedResolveReturn) ||
           caller_library_symbol(caller, "eu4_gl_live_resolve");
}

static const void *transfer_caller(void *caller) {
    NSNumber *selector = g_config.selectors[@"caller_rva"];
    if (!selector) return caller;
    uint64_t rva = 0;
    return caller_rva(caller, &rva) &&
                   rva == selector.unsignedLongLongValue ? caller : nullptr;
}

static NSDictionary *process_record(const Eu4ProcessIdentity *identity, bool caller_known,
                                    uint64_t caller_rva) {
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
    if (caller_known) {
        process[@"caller_rva"] = [NSString stringWithFormat:@"0x%llx",
                                  (unsigned long long)caller_rva];
    }
    return process;
}

static NSString *continuity_pair_result(const Eu4GlContinuity *before,
                                        const Eu4GlContinuity *after) {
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
        before->samples != after->samples ||
        before->depth_type != after->depth_type ||
        before->depth_name != after->depth_name ||
        before->depth_format != after->depth_format ||
        before->depth_bits != after->depth_bits ||
        before->stencil_type != after->stencil_type ||
        before->stencil_name != after->stencil_name ||
        before->stencil_format != after->stencil_format ||
        before->stencil_bits != after->stencil_bits ||
        memcmp(before->color_bits, after->color_bits, sizeof(before->color_bits)) != 0) {
        return @"attachment_changed";
    }
    return nil;
}

static NSString *continuity_result(const Eu4GlObservation *observation) {
    NSString *error = continuity_pair_result(&observation->continuity[0],
                                             &observation->continuity[1]);
    if (error) return error;
    if (observation->dst_continuity_present[0]) {
        if (!observation->dst_continuity_present[1]) return @"attachment_changed";
        return continuity_pair_result(&observation->dst_continuity[0],
                                      &observation->dst_continuity[1]);
    }
    return nil;
}

/* Independent Cocoa content-view geometry witness (never queries GL_VIEWPORT). */
static void collect_surface_witness(NSOpenGLContext *cocoa,
                                    Eu4GlSurfaceWitness *out) {
    memset(out, 0, sizeof(*out));
    if (!NSThread.isMainThread) return;
    NSOpenGLContext *ctx = cocoa ?: NSOpenGLContext.currentContext;
    if (!ctx || !ctx.CGLContextObj ||
        ctx.CGLContextObj != CGLGetCurrentContext()) return;
    NSView *view = ctx.view;
    NSWindow *window = view.window;
    if (!view || !window || view != window.contentView) return;
    double scale = (double)window.backingScaleFactor;
    if (!isfinite(scale) || scale <= 0.0) return;
    NSSize bounds = view.bounds.size;
    NSSize backing = [view convertRectToBacking:view.bounds].size;
    NSSize content = [window contentRectForFrameRect:window.frame].size;
    long long bw = llround(bounds.width), bh = llround(bounds.height);
    long long kw = llround(backing.width), kh = llround(backing.height);
    long long cw = llround(content.width), ch = llround(content.height);
    if (bw <= 0 || bh <= 0 || kw <= 0 || kh <= 0 || cw <= 0 || ch <= 0 ||
        bw > 8192 || bh > 8192 || kw > 8192 || kh > 8192) return;
    if (bw != cw || bh != ch ||
        llround(bw * scale) != kw || llround(bh * scale) != kh) return;
    out->valid = true;
    out->window_number = (int64_t)window.windowNumber;
    out->backing_scale = scale;
    out->bounds[0] = (int32_t)bw;
    out->bounds[1] = (int32_t)bh;
    out->backing[0] = (int32_t)kw;
    out->backing[1] = (int32_t)kh;
    out->content[0] = (int32_t)cw;
    out->content[1] = (int32_t)ch;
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
    CGLShareGroupObj share_group = NULL;
    uint64_t thread = 0;
    uint64_t start_ms;
    bool forwarding = false;
    NSUInteger frames = 0;
    bool drawable_needs_clear = false;
    NSString *unrepresented;
    NSUInteger metadata_bytes = 0;
    bool projection_valid = true;
    NSString *failure;
    NSString *status = @"failed";
#if defined(__x86_64__)
    GLuint shadow_buffer = 0;
    NSData *shadow_bytes;
    NSDictionary *shadow_boundary, *shadow_draw;
    NSMutableArray *shadow_hashes;
    NSString *shadow_pre, *shadow_post, *shadow_ack;
#endif
};
static std::atomic<Transaction *> g_acquisition;
static bool g_finished;
static uint32_t g_presentations;

static void start(Transaction &tx, void *caller) {
    tx.start_ms = monotonic_ms();
    tx.acquisition.byte_limit = g_config.max_bytes;
    tx.context = CGLGetCurrentContext();
    tx.share_group = tx.context ? CGLGetShareGroup((CGLContextObj)tx.context) : NULL;
    pthread_threadid_np(NULL, &tx.thread);
    tx.directory = open(g_config.directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    NSData *request = tx.directory < 0 ? nil : read_relative(tx.directory, @"request.json");
    char digest[65];
    Eu4ProcessIdentity identity = {};
    const char *identity_failure = NULL;
    if (request == nil || !eu4_sha256_bytes(request.bytes, request.length, digest) ||
        strcmp(digest, g_config.request_sha256) != 0) {
        tx.failure = @"request_identity_mismatch";
    } else if (eu4_collect_process_identity((const void *)&start, &identity, &identity_failure)) {
        uint64_t caller_rva = 0;
        bool caller_known = identity.image_matched &&
            eu4_caller_identity(caller, identity.image_base, &caller_rva);
        tx.report[@"process"] = process_record(&identity, caller_known, caller_rva);
        if (g_config.gl_live) {
            bool loaded = candidate_loaded();
            tx.report[@"process"][@"candidate_library"] = text(g_config.candidate_path);
            tx.report[@"process"][@"candidate_library_sha256"] =
                text(g_config.library_sha256);
            tx.report[@"process"][@"candidate_loaded"] = @(loaded ? YES : NO);
            tx.report[@"gl_installation"] = loaded ? installed_sites() : nil;
            if (strcmp(identity.executable_sha256, g_config.executable_sha256) != 0)
                tx.failure = @"executable_identity_mismatch";
            else if (strcmp(identity.library_sha256, g_config.observer_sha256) != 0)
                tx.failure = @"observer_identity_mismatch";
            else if (!loaded)
                tx.failure = @"candidate_library_not_loaded";
            else if (!tx.report[@"gl_installation"])
                tx.failure = @"candidate_installation_unverified";
        } else if (strcmp(identity.executable_sha256, g_config.executable_sha256) != 0)
            tx.failure = @"executable_identity_mismatch";
        else if (strcmp(identity.library_sha256, g_config.library_sha256) != 0)
            tx.failure = @"library_identity_mismatch";
    } else {
        tx.failure = text(identity_failure);
    }
    tx.report[@"pid"] = @(getpid());
    tx.report[@"thread"] = @(tx.thread);
    tx.report[@"request_sha256"] = text(g_config.request_sha256);
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_refused(const char *site, const char *reason) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    @autoreleasepool {
        pthread_once(&g_once, initialise);
        if (!g_config.enabled || !g_config.gl_live) return;
        Transaction tx{};
        start(tx, nullptr);
        if (tx.directory < 0) return;
        if (!tx.failure) {
            tx.report[@"status"] = @"unsupported";
            tx.report[@"reason"] = text(reason);
            tx.report[@"projection"] = @"unavailable";
            tx.report[@"gl_refusal"] = text(site);
            NSData *data = encode(tx.report);
            if (data) write_exclusive(tx.directory, -1, @"observation.json", data, nil);
        }
        close(tx.directory);
    }
}

static bool retain_metadata(Transaction &tx, NSMutableArray *rows, NSDictionary *record) {
    NSData *encoded = encode(record);
    if (!encoded || encoded.length + 1 > (16u << 20) - tx.metadata_bytes) {
        tx.failure = @"metadata_limit";
        tx.status = @"incomplete";
        return false;
    }
    tx.metadata_bytes += encoded.length + 1;
    [rows addObject:record];
    return true;
}

static NSString *record_image(Transaction &tx, const Eu4GlObservation &observation,
                              int phase, bool reference = true,
                              NSDictionary *event = nil) {
    NSUInteger i = reference ? tx.acquisition.operations.count - (phase == 0 ? 2 : 1) : 0;
    NSString *file = g_config.transfer ? @"destination-post.bgra" : phase == 0
        ? [NSString stringWithFormat:@"frame-%lu-pre.bgra", (unsigned long)tx.frames]
        : [NSString stringWithFormat:@"observed-%lu-post.bgra", (unsigned long)i];
    NSUInteger size = observation.image_bytes[phase];
    if (!eu4_retained_bytes_fit(tx.acquisition.byte_limit, tx.acquisition.bytes, size)) {
        tx.failure = @"byte_limit";
        tx.status = @"incomplete";
        return nil;
    }
    NSData *pixels = [NSData dataWithBytes:observation.image[phase] length:size];
    char digest[65];
    if (!eu4_sha256_bytes(pixels.bytes, pixels.length, digest)) {
        tx.failure = @"image_digest_failed";
        return nil;
    }
    tx.images[file] = pixels;
    tx.acquisition.bytes += size;
    const Eu4GlContinuity &image_witness =
        (phase == 1 && observation.dst_continuity_present[1])
            ? observation.dst_continuity[1]
            : observation.continuity[phase];
    if (reference) {
        NSMutableDictionary *record = [@{
            @"operation": @(i), @"width": @(image_witness.width),
            @"height": @(image_witness.height), @"layout": @"BGRA8",
            @"origin": @"lower_left", @"sha256": text(digest), @"file": file} mutableCopy];
        NSString *destination_texture = event[@"destination_texture"];
        if (phase == 1 && destination_texture != nil) {
            NSUInteger texture_index = [tx.acquisition.textures
                indexOfObjectPassingTest:^BOOL(NSDictionary *item, NSUInteger, BOOL *) {
                    return [item[@"id"] isEqual:destination_texture];
                }];
            if (texture_index == NSNotFound) {
                tx.failure = @"observation_texture_identity";
                tx.acquisition.output = nil;
                tx.images[file] = nil;
                tx.acquisition.bytes -= size;
                return nil;
            }
            record[@"texture"] = @(texture_index);
            record[@"level"] = event[@"native"][@"level"];
        } else {
            NSUInteger target = [tx.acquisition.targets indexOfObjectPassingTest:
                ^BOOL(NSDictionary *item, NSUInteger, BOOL *) {
                    return [item[@"id"] isEqual:tx.acquisition.output];
                }];
            record[@"target"] = @(target);
        }
        [tx.observations addObject:record];
    }
    return file;
}

#if defined(__x86_64__)
static void finish_shadow(Transaction &tx, bool ready);
static void release_shadow(NSString *ack);
#endif

static void finish(Transaction &tx) {
    tx.report[@"duration_ms"] = @(monotonic_ms() - tx.start_ms);
    if (!tx.failure && monotonic_ms() - tx.start_ms >= g_config.duration_ms) {
        tx.failure = @"duration_limit";
        tx.status = @"incomplete";
    }
    if (!tx.failure && tx.unrepresented) {
        tx.failure = tx.unrepresented;
        tx.status = @"unsupported";
    }
    if (!tx.failure && tx.projection_valid && tx.acquisition.operations.count &&
        tx.acquisition.output &&
        ![tx.acquisition.operations.lastObject[@"kind"] isEqual:@"frame"] &&
        ([tx.acquisition.target_defined[tx.acquisition.output] unsignedIntValue] &
         EU4_ASPECT_COLOR) == 0) {
        tx.failure = @"unknown_attachment_initialization";
        tx.status = @"unsupported";
        tx.projection_valid = false;
    }
    bool observed = g_config.transfer ? tx.images[@"destination-post.bgra"] != nil :
        g_config.frames ? tx.frames == g_config.frames :
        tx.submissions.count == g_config.submissions;
    NSData *manifest = nil, *observations = nil;
    if (tx.projection_valid && tx.acquisition.operations.count && tx.acquisition.output &&
        (!tx.failure || [tx.status isEqual:@"unsupported"])) {
        manifest = encode(eu4_gl_workload(tx.acquisition));
        observations = eu4_observation_manifest(manifest, tx.observations);
        if (!observations || !eu4_retained_bytes_fit(
                tx.acquisition.byte_limit, tx.acquisition.bytes,
                manifest.length + observations.length)) {
            tx.failure = observations ? @"byte_limit" : @"workload_serialization_failed";
            tx.status = observations ? @"incomplete" : @"failed";
            manifest = nil;
        }
    }
    BOOL ok = YES;
    if (manifest) {
        int blobs = openat(tx.directory, "blobs", O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
        ok = blobs >= 0;
        for (NSString *path in tx.acquisition.payloads)
            if (ok) ok = write_exclusive(tx.directory, blobs, path, tx.acquisition.payloads[path], nil);
        if (blobs >= 0) close(blobs);
    }
    for (NSString *path in tx.images)
        if (ok && (manifest || g_config.transfer || [path hasPrefix:@"frame-"]))
            ok = write_exclusive(tx.directory, -1, path, tx.images[path], tx.artifacts);
    if (ok && manifest)
        ok = write_exclusive(tx.directory, -1, @"observations.json", observations, tx.artifacts) &&
             write_exclusive(tx.directory, -1, @"workload.json", manifest, tx.artifacts);
    if (!ok) {
        tx.failure = @"payload_write_failed";
        tx.status = @"failed";
    }
#if defined(__x86_64__)
    if (g_config.shadow_consumer) {
        finish_shadow(tx, manifest && ok && !tx.failure);
        observed = tx.shadow_ack != nil;
    }
#endif
    tx.report[@"retained_bytes"] = @(tx.acquisition.bytes + (manifest ? manifest.length + observations.length : 0));
    tx.report[@"frame_count"] = @(tx.frames);
    tx.report[@"requested_boundary_reached"] = @(observed);
    tx.report[@"projection"] = !manifest || !ok ? @"unavailable" : tx.failure ? @"prefix" : @"complete";
    tx.report[@"artifacts"] = tx.artifacts;
    tx.report[@"submissions"] = tx.submissions;
    tx.report[@"lifecycle"] = tx.lifecycle;
    tx.report[@"submission_count"] = @(tx.submissions.count);
    tx.report[@"operation_count"] = @(tx.acquisition.operations.count);
    tx.report[@"status"] = tx.failure ? tx.status : @"complete";
    tx.report[@"reason"] = tx.failure ?: @"";
    tx.report[@"stop"] = tx.failure ?: (g_config.shadow_consumer ? @"upload_consumer" :
        g_config.transfer ? @"transfer_index" : g_config.frames ? @"frame_count" : @"submission_count");
    if (tx.directory >= 0) {
        NSData *data = encode(tx.report);
        if (data) write_exclusive(tx.directory, -1, @"observation.json", data, nil);
        close(tx.directory);
    }
#if defined(__x86_64__)
    if (g_config.shadow_consumer) release_shadow(tx.shadow_ack);
#endif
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

#if defined(__x86_64__)
// This tail bridge reproduces exactly the six bytes checked by live_patch.
// The original body executes once, with its normal calling convention.
extern "C" {
__attribute__((visibility("hidden"))) uintptr_t eu4_shadow_upload_body;
uint64_t eu4_shadow_original_upload(void **, const void *, const void *, int32_t, uint32_t, int32_t);
}
asm(".text\n"
    ".private_extern _eu4_shadow_original_upload\n"
    "_eu4_shadow_original_upload:\n"
    "pushq %rbp\n"
    "movq %rsp, %rbp\n"
    "pushq %r15\n"
    "jmpq *_eu4_shadow_upload_body(%rip)\n");

static int g_shadow_fd = -1;
static uint32_t g_shadow_presentations;
static uint32_t g_shadow_engine_presents;
static std::atomic<uint32_t> g_shadow_flushes;
static CGLContextObj g_shadow_context;
static NSDictionary *g_shadow_frame;
static bool g_shadow_taken;
static bool g_shadow_rejected;

static void shadow_note_rejection(const char *reason) {
    if (!g_shadow_rejected) {
        fprintf(stderr, "eu4 shadow: first upload rejection: %s\n", reason);
        g_shadow_rejected = true;
    }
}

static NSString *shadow_exchange(NSDictionary *input, NSDictionary *before,
                                 NSDictionary *after, NSDictionary *boundary,
                                 NSMutableArray *hashes) {
    NSData *encoded = encode(@{@"input": input, @"before": before ?: NSNull.null,
                               @"after": after, @"boundary": boundary});
    if (!encoded) return nil;
    NSMutableData *line = [encoded mutableCopy];
    [line appendBytes:"\n" length:1];
    const uint8_t *bytes = static_cast<const uint8_t *>(line.bytes);
    for (size_t offset = 0; offset < line.length;) {
        ssize_t n = send(g_shadow_fd, bytes + offset, line.length - offset, 0);
        if (n <= 0) return nil;
        offset += static_cast<size_t>(n);
    }
    char sha[65] = {};
    if (!eu4_sha256_bytes(encoded.bytes, encoded.length, sha)) return nil;
    [hashes addObject:@(sha)];
    char reply[256];
    size_t size = 0;
    while (size < sizeof reply) {
        if (recv(g_shadow_fd, reply + size, 1, 0) != 1) return nil;
        if (reply[size++] == '\n') break;
    }
    if (!size || reply[size - 1] != '\n') return nil;
    id result = [NSJSONSerialization JSONObjectWithData:[NSData dataWithBytes:reply length:size]
                                                options:0 error:nullptr];
    if (![result isKindOfClass:NSDictionary.class] ||
        ![result[@"sequence"] isEqual:input[@"sequence"]]) return nil;
    NSString *status = result[@"status"];
    return [status isEqual:@"continue"] || [status isEqual:@"stop"] ? status : nil;
}

static void finish_shadow(Transaction &tx, bool ready) {
    if (ready && !tx.shadow_ack && tx.shadow_draw) {
        NSMutableDictionary *artifacts = [NSMutableDictionary dictionary];
        for (NSDictionary *file in tx.artifacts) artifacts[file[@"path"]] = file;
        NSMutableDictionary *boundary = [tx.shadow_boundary mutableCopy];
        // The GL draw pairing comes from the resource allocation and its
        // enabled attribute (or index binding), independent of the EU4 site.
        [boundary removeObjectForKey:@"entry_rva"];
        [boundary removeObjectForKey:@"caller_rva"];
        boundary[@"workload"] = artifacts[@"workload.json"];
        boundary[@"allocation"] = tx.shadow_draw[@"allocation"];
        NSMutableDictionary *draw = [tx.shadow_draw mutableCopy];
        [draw removeObjectForKey:@"allocation"];
        tx.shadow_ack = shadow_exchange(draw, artifacts[tx.shadow_pre],
                                        artifacts[tx.shadow_post], boundary, tx.shadow_hashes);
    }
    if (!tx.failure && !tx.shadow_ack) {
        tx.failure = tx.shadow_draw ? @"consumer_ack_missing" : @"upload_consumer_unobserved";
        tx.status = @"incomplete";
    }
    if (g_shadow_frame) [tx.artifacts addObject:g_shadow_frame];
    tx.report[@"shadow_ack"] = tx.shadow_ack ?: @"missing";
    tx.report[@"shadow_rows_sha256"] = tx.shadow_hashes;
    tx.report[@"shadow_boundary"] = tx.shadow_boundary;
}

static void release_shadow(NSString *ack) {
    // The existing monitored owner now has observation.json. Keep the
    // original parked after a confirmed stop until the owner settles it or
    // the socket's existing receive deadline expires.
    if ([ack isEqual:@"stop"]) {
        char byte = 0;
        (void)recv(g_shadow_fd, &byte, 1, MSG_PEEK);
    }
    shutdown(g_shadow_fd, SHUT_RDWR);
}

static uint64_t observed_upload(void **handle, const void *vertex, const void *data,
                                int32_t count, uint32_t offset, int32_t mode) {
    using namespace eu4::shadow;
    const auto original = [&] { return eu4_shadow_original_upload(handle, vertex, data, count, offset, mode); };
    if (!NSThread.isMainThread || g_shadow_taken || !g_shadow_context ||
        CGLGetCurrentContext() != g_shadow_context) return original();
    if (!eu4_live_range_readable(handle, sizeof *handle) ||
        !eu4_live_range_readable(*handle, sizeof(Master)) ||
        !eu4_live_range_readable(vertex, sizeof(Vertex))) {
        shadow_note_rejection("engine header extent");
        return original();
    }
    UploadState view;
    view.handle = handle;
    view.master = *handle;
    view.vertex = vertex;
    view.shader = read<const void *>(view.master, kGfxDrawShaderOffset);
    view.buffer = read<GLuint>(vertex, kGfxVertexBufferIdentityOffset);
    const int32_t stride = read<int32_t>(vertex, kGfxVertexBufferStrideOffset);
    const int32_t effective = count < 1 ? read<int32_t>(vertex, kGfxVertexBufferCountOffset) : count;
    const uint64_t size = stride > 0 && effective > 0 ? uint64_t(stride) * effective : 0;
    if (!view.buffer || size == 0 || size > upload_limit || !eu4_live_range_readable(data, size) ||
        (view.shader && !eu4_live_range_readable(view.shader, sizeof(Shader)))) {
        shadow_note_rejection("vertex payload or shader header extent");
        return original();
    }
    if (view.shader) {
        view.count = read<int32_t>(view.shader, kGfxShaderAttributeCountOffset);
        view.attributes = read<const void *>(view.shader, kGfxShaderAttributeBaseOffset);
        if (view.count < 0 || view.count > 16 ||
            (view.count && !eu4_live_range_readable(view.attributes, view.count * kGfxShaderAttributeStride))) {
            shadow_note_rejection("attribute array extent");
            return original();
        }
    }
    @autoreleasepool {
        GLint binding = 0;
        glGetIntegerv(GL_ARRAY_BUFFER_BINDING, &binding);
        if (static_cast<GLuint>(binding) != view.buffer) view.other = static_cast<GLuint>(binding);
        NSDictionary *before = view.observe();
        if (!before) {
            shadow_note_rejection("initial GL buffer or attribute state");
            return original();
        }
        g_shadow_taken = true;
        Transaction standalone{};
        Transaction *active = nullptr;
        if (g_config.shadow_consumer) {
            pthread_mutex_lock(&g_transaction_lock);
            active = g_acquisition.load();
            if (active && !active->failure && active->directory >= 0) active->forwarding = true;
            else active = nullptr;
            pthread_mutex_unlock(&g_transaction_lock);
            if (!active) return original();
        }
        Transaction &tx = active ? *active : standalone;
        if (!active) start(tx, __builtin_return_address(0));
        if (!active && (tx.failure || tx.directory < 0)) {
            if (tx.directory >= 0) close(tx.directory);
            return original();
        }
        uint64_t caller = 0;
        eu4_caller_identity(__builtin_return_address(0), g_config.caller_base, &caller);
        NSMutableDictionary *boundary = [@{@"thread": @(tx.thread), @"owner": @"original-gl",
                                   @"presentation": @(g_shadow_presentations),
                                   @"engine_presentation": @(g_shadow_engine_presents),
                                   @"entry_rva": @"0x15ebd81",
                                   @"caller_rva": [NSString stringWithFormat:@"0x%llx", caller]} mutableCopy];
        NSMutableArray *hashes = [NSMutableArray array];
        NSDictionary *update = @{@"sequence": @1, @"call": @"_GfxUpdateVertexBuffer",
                                 @"count": @(count), @"offset": @(offset), @"mode": @(mode),
                                 @"data": bytes(data, size)};
        NSString *ack = shadow_exchange(@{@"sequence": @0, @"call": @"begin", @"upload": before},
                                        nil, before, boundary, hashes);
        const uint64_t returned = original();
        NSDictionary *after = [ack isEqual:@"continue"] ? view.observe() : nil;
        if (after && active) {
            pthread_mutex_lock(&g_transaction_lock);
            NSString *key = [NSString stringWithFormat:@"buffer/%u", view.buffer];
            boundary[@"allocation"] = [NSString stringWithFormat:@"%@/%@", key,
                tx.acquisition.generations[key] ?: @0];
            pthread_mutex_unlock(&g_transaction_lock);
        }
        if (after) ack = shadow_exchange(update, before, after, boundary, hashes);
        else ack = nil;
        if (active) {
            pthread_mutex_lock(&g_transaction_lock);
            tx.forwarding = false;
            tx.shadow_boundary = boundary;
            tx.shadow_hashes = hashes;
            if ([ack isEqual:@"continue"] && !tx.failure) {
                tx.shadow_buffer = view.buffer;
                tx.shadow_bytes = [[NSData alloc] initWithBase64EncodedString:after[@"resources"][@"vertices"]
                                                                     options:0];
            } else {
                if ([ack isEqual:@"stop"]) tx.shadow_ack = ack;
                close_transaction();
            }
            pthread_mutex_unlock(&g_transaction_lock);
            return returned;
        }
        if (g_shadow_frame) [tx.artifacts addObject:g_shadow_frame];
        tx.report[@"artifacts"] = tx.artifacts;
        tx.report[@"status"] = ack ? @"complete" : @"incomplete";
        tx.report[@"shadow_ack"] = ack ?: @"missing";
        tx.report[@"shadow_rows_sha256"] = hashes;
        tx.report[@"shadow_boundary"] = boundary;
        NSData *record = encode(tx.report);
        if (record) write_exclusive(tx.directory, -1, @"observation.json", record, nil);
        close(tx.directory);
        shutdown(g_shadow_fd, SHUT_RDWR);
        return returned;
    }
}

static int32_t shadow_consumer_binding(const Eu4GlObservation &observation,
                                       const Transaction &tx, uint32_t *buffer) {
    if (!tx.shadow_buffer || !tx.shadow_bytes || observation.immediate_lines) return -2;
    const Eu4DrawOperation &draw = observation.operation[0].value.draw;
    const Eu4Workload &workload = observation.state[0];
    auto reads_upload = [&](uint32_t index) {
        return index < workload.buffer_count &&
               observation.native_buffers[0][index] == tx.shadow_buffer;
    };
    int32_t binding = -2;
    if (draw.draw.indexed && reads_upload(draw.draw.index_buffer)) {
        *buffer = draw.draw.index_buffer;
        binding = -1;
    } else {
        for (size_t i = 0; i < draw.attribute_count; ++i) {
            const Eu4Attribute &attribute = draw.attributes[i];
            if (attribute.enabled && reads_upload(attribute.buffer_index)) {
                *buffer = attribute.buffer_index;
                binding = static_cast<int32_t>(attribute.location);
                break;
            }
        }
    }
    return binding;
}

static void shadow_observe_present(NSOpenGLContext *context) {
    const uint32_t flushes = ++g_shadow_flushes;
    uint64_t caller = 0;
    if (g_shadow_taken || g_shadow_context || !NSThread.isMainThread ||
        !context.CGLContextObj || context.CGLContextObj != CGLGetCurrentContext()) {
        if (flushes == 300 || flushes == 900)
            fprintf(stderr, "eu4 shadow: Cocoa swap %u not on the selected context\n", flushes);
        return;
    }
    if (eu4_caller_identity(engine_present_caller(), g_config.caller_base, &caller))
        ++g_shadow_engine_presents;
    ++g_shadow_presentations;
    if (g_shadow_presentations == 1 || g_shadow_presentations == 300 || g_shadow_presentations == 900)
        fprintf(stderr, "eu4 shadow: presentation %u (%u engine sites)\n",
                g_shadow_presentations, g_shadow_engine_presents);
    if (g_shadow_presentations != g_config.shadow_after) return;
    Eu4GlObservation observation = {};
    observation.scope = EU4_GL_SCOPE_CAPTURE;
    observation.drawable_image = true;
    collect_surface_witness(context, &observation.surface);
    char reason[128];
    if (eu4_gl_observe_present(&observation, reason, sizeof reason) == EU4_OK &&
        observation.image[0] && observation.image_bytes[0] == 1728 * 1117 * 4) {
        int directory = open(g_config.directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
        if (directory >= 0) {
            NSMutableArray *artifacts = [NSMutableArray array];
            NSData *pixels = [NSData dataWithBytes:observation.image[0] length:observation.image_bytes[0]];
            if (write_exclusive(directory, -1, @"shadow-anchor.bgra", pixels, artifacts))
                g_shadow_frame = artifacts.firstObject;
            close(directory);
        }
    }
    eu4_gl_observation_release(&observation);
    fprintf(stderr, "eu4 shadow: anchor %u readback %s\n", g_shadow_presentations,
            g_shadow_frame ? "retained" : reason);
    g_shadow_context = context.CGLContextObj;
}

static void install_shadow_upload() {
    const char *fd = getenv("EU4_GL_SHADOW_FD");
    char *end = nullptr;
    const long channel = strtol(fd, &end, 10);
    if (end == fd || *end != '\0' || channel < 3 || channel > INT32_MAX) return;
    Eu4ProcessIdentity identity = {};
    uint64_t lo = 0, hi = 0;
    if (!eu4_collect_process_identity(reinterpret_cast<const void *>(&install_shadow_upload), &identity, nullptr) ||
        !identity.image_matched ||
        strcmp(identity.executable_sha256, g_config.executable_sha256) != 0 ||
        strcmp(identity.library_sha256, g_config.library_sha256) != 0 ||
        !eu4_text_range(identity.image_base, &lo, &hi, nullptr)) return;
    constexpr uint32_t entry = 0x15ebd81;
    static const uint8_t prefix[] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
    Eu4LiveSite site{entry, "_GfxUpdateVertexBuffer", sizeof(prefix), prefix, 0,
                     "replacement", "observe", reinterpret_cast<void (*)(void)>(&observed_upload)};
    const int yes = 1;
    timeval timeout{10, 0};
    const int socket = static_cast<int>(channel);
    if (setsockopt(socket, SOL_SOCKET, SO_NOSIGPIPE, &yes, sizeof yes) ||
        setsockopt(socket, SOL_SOCKET, SO_RCVTIMEO, &timeout, sizeof timeout) ||
        setsockopt(socket, SOL_SOCKET, SO_SNDTIMEO, &timeout, sizeof timeout)) return;
    eu4_shadow_upload_body = identity.image_base + entry + sizeof(prefix);
    static Eu4PatchTx patch{};
    if (eu4_patch_install(&patch, reinterpret_cast<uint8_t *>(identity.image_base),
                          lo, hi, &site, 1, nullptr, nullptr, nullptr)) {
        g_shadow_fd = socket;
        fprintf(stderr, "eu4 shadow: verified upload entry installed\n");
    } else {
        fprintf(stderr, "eu4 shadow: upload entry refused during install\n");
    }
}
#endif

static void observe_present(NSOpenGLContext *context, SEL selector) {
    if (g_recursing) {
        g_flush(context, selector);
        return;
    }
    g_recursing = 1;
    pthread_once(&g_once, initialise);
#if defined(__x86_64__)
    if (g_shadow_fd >= 0) {
        @autoreleasepool { shadow_observe_present(context); }
        g_flush(context, selector);
        if (g_config.shadow_consumer && NSThread.isMainThread &&
            g_shadow_context && g_shadow_context == context.CGLContextObj) {
            pthread_mutex_lock(&g_transaction_lock);
            @autoreleasepool {
                if (g_acquisition) close_transaction();
                if (!g_finished) {
                    begin_transaction(nullptr, @"after_present");
                    g_acquisition.load()->drawable_needs_clear = true;
                }
            }
            pthread_mutex_unlock(&g_transaction_lock);
        }
        g_recursing = 0;
        return;
    }
#endif
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        uint64_t thread = 0;
        pthread_threadid_np(NULL, &thread);
        bool current = context.CGLContextObj && context.CGLContextObj == CGLGetCurrentContext();
        uint64_t caller_rva = 0;
        bool requested = false;
        if (current && g_config.enabled && g_config.frames && !g_finished) {
            const void *caller = engine_present_caller();
            if (eu4_caller_identity(caller, g_config.caller_base, &caller_rva)) {
                ++g_engine_presentations;
                Transaction *active = g_acquisition.load();
                NSUInteger emitted = active ? active->frames : 0;
                requested = emitted < g_config.present_count &&
                            g_config.present_indices[emitted] == g_engine_presentations;
                if (requested && !active) begin_transaction(nullptr, @"engine_present");
            }
        }
        Transaction *tx = g_acquisition.load();
        bool selected = tx && !tx->failure && g_config.frames && current &&
            tx->context == context.CGLContextObj && tx->thread == thread;
        if (tx && !tx->failure && !selected && (!g_config.present_count || requested || g_config.workload)) {
            tx->failure = @"presentation_continuity_unestablished";
            tx->status = @"incomplete";
            if (!tx->forwarding) close_transaction();
        }
        bool capture = selected && (!g_config.present_count || requested || g_config.workload);
        bool image_required = capture && (!g_config.workload || requested);
        bool preserve_only = capture && !image_required;
        if (capture) {
            Eu4GlObservation observation = {};
            observation.scope = EU4_GL_SCOPE_CAPTURE;
            observation.drawable_image = true;
            observation.skip_pre_image = preserve_only;
            collect_surface_witness(context, &observation.surface);
            // A 1x content view and matching viewport can witness a diagnostic-only region
            // if independent surface geometry was unavailable; never admitted for replay.
            NSView *view = NSThread.isMainThread ? context.view : nil;
            NSWindow *window = view.window;
            NSSize size = view.bounds.size;
            GLint viewport[4] = {};
            if (!observation.surface.valid && view && view == window.contentView &&
                window.backingScaleFactor == 1)
                glGetIntegerv(GL_VIEWPORT, viewport);
            if (!observation.surface.valid && !viewport[0] && !viewport[1] &&
                viewport[2] == size.width && viewport[3] == size.height &&
                viewport[2] > 0 && viewport[3] > 0) {
                observation.drawable_view_extent[0] = viewport[2];
                observation.drawable_view_extent[1] = viewport[3];
            }
            char reason[512] = {};
            Eu4Status status = eu4_gl_observe_present(&observation, reason, sizeof(reason));
            NSDictionary *drawable = tx->acquisition.target_ids[@"drawable"];
            const Eu4GlContinuity &witness = observation.continuity[0];
            bool color_defined = drawable &&
                ([tx->acquisition.target_defined[drawable[@"id"]] unsignedIntValue] &
                 EU4_ASPECT_COLOR) != 0;
            bool replayable = status == EU4_OK && !observation.drawable_view_extent_used &&
                !tx->unrepresented && !tx->drawable_needs_clear && color_defined &&
                eu4_gl_drawable_matches(tx->acquisition, &witness) &&
                tx->acquisition.operations.count < g_config.max_operations;
            // A work load capture preserves an unselected swap as a frame
            // boundary only when the transaction can represent its effect.
            // Swaps with no rendered drawable content (or before the target is
            // known) cannot change the retained scene and are not observations.
            if (preserve_only && (!drawable || !replayable)) {
                if (drawable) {
                    if (status != EU4_OK) {
                        tx->failure = text(reason);
                        tx->status = status == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
                    } else if (color_defined && !tx->drawable_needs_clear &&
                               !tx->unrepresented &&
                               (!eu4_gl_drawable_matches(tx->acquisition, &witness) ||
                                observation.drawable_view_extent_used ||
                                tx->acquisition.operations.count >= g_config.max_operations)) {
                        tx->unrepresented = tx->unrepresented ?: @"drawable_continuity_unrepresented";
                    }
                    // The forwarded swap destroys the drawable's established
                    // contents even when no canonical boundary can be retained.
                    tx->drawable_needs_clear = true;
                    tx->acquisition.target_defined[drawable[@"id"]] = @0;
                }
                eu4_gl_observation_release(&observation);
                tx->forwarding = true;
                pthread_mutex_unlock(&g_transaction_lock);
                g_flush(context, selector);
                pthread_mutex_lock(&g_transaction_lock);
                tx->forwarding = false;
                if (tx->failure) close_transaction();
            } else {
                NSMutableDictionary *event = [@{@"sequence": @(tx->submissions.count),
                    @"kind": @"NSOpenGLContext.flushBuffer", @"thread": @(thread),
                    @"side": @"before_swap", @"frame": @(tx->frames),
                    @"selected": @(image_required ? YES : NO),
                    @"context": [NSString stringWithFormat:@"%p", tx->context],
                    @"first_operation": @(tx->acquisition.operations.count)} mutableCopy];
                if (caller_rva) {
                    event[@"engine_present_index"] = @(g_engine_presentations);
                    event[@"engine_caller_rva"] = [NSString stringWithFormat:@"0x%llx",
                                                   (unsigned long long)caller_rva];
                }
                if (replayable) {
                    tx->acquisition.output = drawable[@"id"];
                    [tx->acquisition.operations addObject:@{@"kind": @"frame"}];
                }
                event[@"operation_end"] = @(tx->acquisition.operations.count);
                if (status == EU4_OK) {
                    if (!tx->report[@"context"])
                        tx->report[@"context"] = eu4_gl_context_record(&observation);
                    event[@"before"] = eu4_gl_continuity_record(&observation, 0);
                    if (observation.surface_witness_used)
                        event[@"surface"] = eu4_gl_surface_record(&observation.surface);
                    if (observation.drawable_view_extent_used)
                        event[@"view_region"] = @{@"window": @(window.windowNumber), @"scale": @1,
                            @"viewport": @[@0, @0, @(viewport[2]), @(viewport[3])]};
                    if (image_required)
                        event[@"image"] = record_image(*tx, observation, 0, replayable);
                }
                if (image_required && !event[@"image"])
                    event[@"image_failure"] = status == EU4_OK ? tx->failure : text(reason);
                if (!replayable)
                    event[@"reason"] = status == EU4_OK ? @"drawable_continuity_unrepresented" : text(reason);
                eu4_gl_observation_release(&observation);
                tx->forwarding = true;
                pthread_mutex_unlock(&g_transaction_lock);
                g_flush(context, selector);
                pthread_mutex_lock(&g_transaction_lock);
                tx->forwarding = false;
                event[@"forwarded"] = @YES;
                retain_metadata(*tx, tx->submissions, event);
                if (image_required) tx->frames++;
                tx->drawable_needs_clear = true;
                if (drawable) tx->acquisition.target_defined[drawable[@"id"]] = @0;
                if (!replayable && (!g_config.present_count || g_config.workload))
                    tx->unrepresented = tx->unrepresented ?: @"drawable_continuity_unrepresented";
                if (image_required && g_config.present_count && !event[@"image"] && !tx->failure) {
                    tx->failure = event[@"image_failure"];
                    tx->status = status == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
                }
                if (tx->failure || (image_required && tx->frames == g_config.frames))
                    close_transaction();
            }
        } else {
            pthread_mutex_unlock(&g_transaction_lock);
            g_flush(context, selector);
            pthread_mutex_lock(&g_transaction_lock);
            if (!g_finished && !g_acquisition && g_config.enabled && g_config.frames &&
                !g_config.startup && !g_config.present_count && current && CGLGetCurrentContext() == context.CGLContextObj &&
                ++g_presentations == g_config.skip_presentations + 1) {
                begin_transaction(nullptr, @"after_present");
                g_acquisition.load()->report[@"start_presentation"] = @(g_presentations);
            }
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
    g_recursing = 0;
}

static bool reanchor_empty_transaction(Transaction &tx, CGLContextObj current,
                                       uint64_t thread) {
    if (!g_config.frames || tx.failure || tx.forwarding || !current || tx.frames != 0 ||
        current == tx.context)
        return false;
    if (tx.acquisition.operations.count != 0 || tx.artifacts.count != 0)
        return false;
    const NSUInteger dropped = tx.submissions.count;
    const bool empty = dropped == 0 && tx.lifecycle.count == 0 && !tx.drawable_needs_clear;
    if (!empty && !g_config.startup)
        return false;
    const CGLShareGroupObj new_share = CGLGetShareGroup(current);
    if (tx.share_group == NULL || new_share == NULL || tx.share_group == new_share)
        return false;
    tx.context = current;
    tx.share_group = new_share;
    tx.thread = thread;
    if (dropped != 0) {
        [tx.submissions removeAllObjects];
        NSUInteger prior = [tx.report[@"skipped_startup_probe_submissions"] unsignedIntegerValue];
        tx.report[@"skipped_startup_probe_submissions"] = @(prior + dropped);
    }
    tx.unrepresented = nil;
    tx.projection_valid = true;
    tx.metadata_bytes = 0;
    [tx.lifecycle removeAllObjects];
    [tx.observations removeAllObjects];
    [tx.images removeAllObjects];
    tx.acquisition = Eu4GlAcquisition();
    tx.acquisition.byte_limit = g_config.max_bytes;
    if (!empty) {
        tx.drawable_needs_clear = true;
        tx.report[@"skipped_startup_drawable_invalidated"] = @YES;
    }
    [tx.report removeObjectForKey:@"context"];
    [tx.report removeObjectForKey:@"context_class"];
    if (NSThread.isMainThread) {
        NSOpenGLContext *cocoa = [NSOpenGLContext currentContext];
        if (cocoa && cocoa.CGLContextObj == current)
            tx.report[@"context_class"] = NSStringFromClass(cocoa.class);
    }
    tx.report[@"thread"] = @(tx.thread);
    tx.report[@"activated_context"] = [NSString stringWithFormat:@"%p", tx.context];
    NSUInteger skipped = [tx.report[@"skipped_startup_contexts"] unsignedIntegerValue];
    tx.report[@"skipped_startup_contexts"] = @(skipped + 1);
    return true;
}
static void observe_activation(NSOpenGLContext *context, SEL selector) {
    g_current(context, selector);
    CGLContextObj current = CGLGetCurrentContext();
    if (g_recursing || !current) return;
    pthread_once(&g_once, initialise);
    pthread_mutex_lock(&g_transaction_lock);
    if (g_config.enabled && g_config.frames && !g_finished) {
        Transaction *tx = g_acquisition.load();
        if (!tx && g_config.startup) {
            @autoreleasepool {
                begin_transaction(nullptr, @"context_activation");
                g_acquisition.load()->report[@"context_class"] = NSStringFromClass(context.class);
                g_acquisition.load()->report[@"activated_context"] =
                    [NSString stringWithFormat:@"%p", current];
            }
        } else if (tx) {
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            @autoreleasepool { reanchor_empty_transaction(*tx, current, thread); }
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
#if defined(__x86_64__)
    if (getenv("EU4_GL_SHADOW_FD")) {
        pthread_once(&g_once, initialise);
        if (flush && g_config.shadow_after) install_shadow_upload();
        if (g_shadow_fd < 0) fprintf(stderr, "eu4 shadow: original producer unavailable\n");
    }
#endif
}

enum CaptureSubmissionKind {
    CAP_DRAW = 0,
    CAP_CLEAR,
    CAP_COPY,
    CAP_BLIT,
    CAP_COPY_IMAGE,
    CAP_UNSUPPORTED
};

struct TransferArgs {
    uint32_t target;
    int32_t level;
    int32_t sx0, sy0, sx1, sy1;
    int32_t dx0, dy0, dx1, dy1;
    uint32_t mask, filter;
};

static void prepare_observation(Eu4GlObservation &observation, Transaction &tx) {
    observation.scope = EU4_GL_SCOPE_CAPTURE;
    observation.known_attachment = eu4_gl_known_attachment;
    observation.target_texture = eu4_gl_target_texture;
    observation.reuse_texture = eu4_gl_reuse_texture;
    observation.attachment_owner = &tx.acquisition;
    observation.uniform_probe = g_config.uniform_probe;
    observation.skip_post_image = g_config.frames || tx.submissions.count + 1 != g_config.submissions;
    collect_surface_witness(nil, &observation.surface);
}

template <class Forward>
static void capture_submission(CaptureSubmissionKind cap_kind, const Eu4Draw *draw,
                               GLbitfield mask, const TransferArgs *transfer,
                               void *caller, NSString *kind, Forward forward,
                               NSString *unsupported = nil,
                               NSDictionary *(^describe)(void) = nil,
                               Eu4GlObservation *immediate = nullptr,
                               NSUInteger immediate_sequence = 0,
                               bool fatal = false) {
    if (g_recursing) {
        forward();
        return;
    }
    pthread_once(&g_once, initialise);
    if ((!g_config.enabled && !(g_config.shadow_consumer && g_acquisition)) ||
        (g_config.present_count && !g_config.workload)) {
        forward();
        return;
    }
    void *raw_caller = caller;
    uint64_t selected_clear_caller = 0;
    const bool qualified_clear = cap_kind == CAP_CLEAR && g_config.enabled &&
        requested_clear_caller(&selected_clear_caller);
    bool clear_original = false, clear_reconstructed = false;
    void *clear_caller = nullptr;
    uint64_t clear_caller_rva = 0;
    uint32_t clear_invocation = 0;
    bool clear_rejected = false;
    if (qualified_clear) {
        clear_caller = clear_engine_caller(raw_caller, &clear_original,
                                           &clear_reconstructed);
        const bool boundary = (clear_original || clear_reconstructed) &&
            caller_rva(clear_caller, &clear_caller_rva);
        if (!boundary) {
            clear_caller = nullptr;
            clear_original = clear_reconstructed = false;
        } else if (clear_caller_rva != selected_clear_caller) {
            clear_caller = nullptr;
            clear_original = clear_reconstructed = false;
            clear_rejected = true;
        }
    }
    pthread_mutex_lock(&g_transaction_lock);
    if (clear_caller != nullptr && !g_finished)
        clear_invocation = ++g_selected_clear_invocations;
    if (!g_finished && !g_acquisition && !g_config.frames) {
        @autoreleasepool {
            if (g_config.transfer) {
                unsigned selector = cap_kind == CAP_COPY ? 1 : cap_kind == CAP_BLIT ? 2 :
                                    cap_kind == CAP_COPY_IMAGE ? 3 : 0;
                if (selector == g_config.transfer &&
                    (!g_config.resolve_effect || resolve_copy_boundary(raw_caller))) {
                    const void *matched = transfer_caller(logical_engine_caller(raw_caller));
                    if (matched && ++g_matching_transfers == g_config.submissions)
                        begin_transaction(const_cast<void *>(matched), @"selected_transfer");
                }
            } else if (!clear_rejected) {
                void *logical_caller = qualified_clear && clear_caller
                    ? clear_caller : logical_engine_caller(raw_caller);
                if (select_submission(draw, cap_kind == CAP_CLEAR, logical_caller))
                    begin_transaction(logical_caller, draw ? @"selected_draw" : @"selected_clear");
            }
        }
    }
    if (!g_acquisition) {
        pthread_mutex_unlock(&g_transaction_lock);
        forward();
        return;
    }
    g_recursing = 1;
    @autoreleasepool {
        Transaction &tx = *g_acquisition.load();
        const bool direct_transfer = !g_config.transfer && !g_config.frames &&
            transfer != nullptr && (cap_kind == CAP_COPY || cap_kind == CAP_BLIT) &&
            tx.submissions.count + 1 == g_config.submissions;
        uint64_t thread = 0;
        pthread_threadid_np(NULL, &thread);
        CGLContextObj current = CGLGetCurrentContext();
        reanchor_empty_transaction(tx, current, thread);
        if (thread != tx.thread || current != tx.context) {
            if (!tx.failure) {
                tx.status = @"incomplete";
                tx.failure = @"context_or_thread_changed";
                if (!tx.forwarding) close_transaction();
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
        if (tx.failure == nil && unsupported && !g_config.transfer) {
            tx.status = fatal ? @"failed" : @"unsupported";
            tx.failure = unsupported;
        }
        if (immediate && !tx.failure && (immediate->attachment_owner != &tx.acquisition ||
                                        immediate_sequence != tx.submissions.count)) {
            tx.status = @"unsupported";
            tx.failure = @"immediate_line_continuity_unestablished";
        }
        Eu4GlObservation local = {};
        Eu4GlObservation &observation = immediate ? *immediate : local;
        if (!immediate) prepare_observation(observation, tx);
        NSMutableDictionary *event = [@{@"sequence": @(tx.submissions.count),
            @"kind": kind,
            @"thread": @(thread), @"first_operation": @(tx.acquisition.operations.count)}
            mutableCopy];
        if (qualified_clear && clear_invocation != 0) {
            event[@"clear_boundary"] = @{
                @"entry": @"_GfxClear",
                @"implementation": clear_reconstructed ? @"reconstructed" : @"original",
                @"caller": [NSString stringWithFormat:@"0x%llx",
                            (unsigned long long)clear_caller_rva],
                @"invocation": @(clear_invocation)};
        }
        if (describe) event[@"native"] = describe();
        char reason[512] = {};
#if defined(__x86_64__)
        int32_t shadow_binding = -2;
        uint32_t shadow_buffer = EU4_NO_BUFFER;
#endif
        const bool destination = g_config.transfer && transfer;
        Eu4GlTransferWitness transfer_witness = {};
        auto observe_destination = [&](int phase) {
            Eu4Status status = eu4_gl_observe_destination(&observation, phase, transfer->target,
                                                         transfer->level, reason, sizeof(reason));
            if (status == EU4_OK)
                event[phase ? @"dst_after" : @"dst_before"] = eu4_gl_continuity_record(&observation, phase);
            else {
                tx.failure = text(reason);
                tx.status = status == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
            }
        };
        if (destination && !tx.failure) {
            event[@"transfer_index"] = @(g_matching_transfers);
            if (cap_kind == CAP_BLIT && !(transfer->mask & GL_COLOR_BUFFER_BIT)) {
                tx.failure = @"blit_has_no_color_destination";
                tx.status = @"unsupported";
            } else {
                observe_destination(0);
                if (!tx.failure) {
                    bool overwritten = cap_kind == CAP_COPY_IMAGE;
                    if (!overwritten && transfer &&
                        (cap_kind == CAP_COPY || cap_kind == CAP_BLIT) &&
                        observation.continuity[0].width > 0 &&
                        observation.continuity[0].height > 0) {
                        int32_t dx0 = transfer->dx0, dy0 = transfer->dy0;
                        int32_t dx1 = cap_kind == CAP_COPY
                            ? dx0 + transfer->sx1 : transfer->dx1;
                        int32_t dy1 = cap_kind == CAP_COPY
                            ? dy0 + transfer->sy1 : transfer->dy1;
                        uint32_t mask = transfer->mask ? transfer->mask : EU4_CLEAR_COLOR;
                        overwritten = (mask & EU4_CLEAR_COLOR) != 0 &&
                            dx0 <= 0 && dy0 <= 0 &&
                            dx1 >= observation.continuity[0].width &&
                            dy1 >= observation.continuity[0].height;
                    }
                    Eu4Status witness_status = eu4_gl_observe_transfer_witness(
                        &observation, transfer->target, transfer->level,
                        overwritten, &transfer_witness, reason, sizeof(reason));
                    if (witness_status != EU4_OK) {
                        // Input-correspondence evidence is optional for a
                        // diagnostic observation; its absence makes the result
                        // ineligible for GPU qualification, not unusable.
                        event[@"resolve_witness_unavailable"] = text(reason);
                    } else {
                        event[@"source_before"] = eu4_gl_continuity_dict(
                            &transfer_witness.source, @"before");
                        event[@"source_before_sha256"] = [NSString stringWithUTF8String:
                            transfer_witness.source_sha256];
                        event[@"dst_before_sha256"] = [NSString stringWithUTF8String:
                            transfer_witness.destination_before_sha256];
                    }
                }
            }
        }
        if (!destination && tx.failure == nil) {
            Eu4Status result = EU4_UNSUPPORTED;
            if (immediate) {
                result = EU4_OK;
            } else if (cap_kind == CAP_DRAW) {
                result = eu4_gl_observe_before(&observation, draw, reason, sizeof(reason));
            } else if (cap_kind == CAP_CLEAR) {
                result = eu4_gl_observe_clear(&observation, mask, reason, sizeof(reason));
            } else if (cap_kind == CAP_COPY && transfer) {
                result = eu4_gl_observe_copy(&observation, transfer->target,
                    transfer->level, transfer->dx0, transfer->dy0,
                    transfer->sx0, transfer->sy0, transfer->sx1, transfer->sy1,
                    reason, sizeof(reason));
            } else if (cap_kind == CAP_BLIT && transfer) {
                result = eu4_gl_observe_blit(&observation,
                    transfer->sx0, transfer->sy0, transfer->sx1, transfer->sy1,
                    transfer->dx0, transfer->dy0, transfer->dx1, transfer->dy1,
                    transfer->mask, transfer->filter, reason, sizeof(reason));
            }
            if (cap_kind == CAP_DRAW && observation.native_program[0])
                event[@"interface"] = eu4_gl_interface_record(&observation, result != EU4_OK || tx.unrepresented);
            const Eu4GlContinuity &witness = observation.continuity[0];
            if (result == EU4_OK && tx.submissions.count == 0 &&
                g_config.selectors[@"expected_width"] && witness.width != [g_config.selectors[@"expected_width"] intValue]) {
                tx.failure = @"expected_width_mismatch";
            } else if (result == EU4_OK && tx.submissions.count == 0 &&
                g_config.selectors[@"expected_height"] && witness.height != [g_config.selectors[@"expected_height"] intValue]) {
                tx.failure = @"expected_height_mismatch";
            } else if (result != EU4_OK) {
                tx.failure = text(reason);
                tx.status = result == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
            }
            bool touches_drawable = !witness.draw_framebuffer ||
                (observation.dst_continuity_present[0] && !observation.dst_continuity[0].draw_framebuffer);
            if (result == EU4_OK && touches_drawable && tx.drawable_needs_clear) {
                bool established_color = false;
                if (cap_kind == CAP_CLEAR) {
                    uint32_t est = eu4_gfx_effective_clear_aspects(
                        &observation.target[0], &observation.operation[0].value.clear);
                    established_color = (est & EU4_ASPECT_COLOR) != 0;
                } else if (cap_kind == CAP_BLIT && observation.dst_continuity_present[0] &&
                           !observation.dst_continuity[0].draw_framebuffer &&
                           witness.draw_framebuffer) {
                    const Eu4Transfer &t = observation.operation[0].value.transfer;
                    established_color = (t.mask & EU4_CLEAR_COLOR) != 0 &&
                        eu4_gfx_transfer_covers_extent(
                            t.dst_rect, t.scissor, t.scissor_box,
                            observation.dst_target[0].width,
                            observation.dst_target[0].height);
                }
                if (established_color) tx.drawable_needs_clear = false;
                else {
                    tx.failure = @"post_swap_drawable_contents_unknown";
                    tx.status = @"unsupported";
                }
            }
            if (result == EU4_OK) {
                event[@"before"] = eu4_gl_continuity_record(&observation, 0);
                if (observation.dst_continuity_present[0] || observation.copy_dst_present)
                    event[@"dst_before"] = eu4_gl_continuity_dict(&observation.dst_continuity[0], @"before");
                if (observation.surface_witness_used)
                    event[@"surface"] = eu4_gl_surface_record(&observation.surface);
                event[@"active_attributes"] = @(observation.active_attributes[0]);
                event[@"active_uniforms"] = @(observation.active_uniforms[0]);
            }
#if defined(__x86_64__)
            if (result == EU4_OK && !tx.failure && !tx.unrepresented && cap_kind == CAP_DRAW &&
                (shadow_binding = shadow_consumer_binding(observation, tx, &shadow_buffer)) >= -1) {
                Eu4Bytes buffer = observation.state[0].buffers[shadow_buffer].bytes;
                if (buffer.size != tx.shadow_bytes.length ||
                    memcmp(buffer.data, tx.shadow_bytes.bytes, buffer.size) != 0) {
                    tx.failure = @"uploaded_bytes_changed_before_consumer";
                    tx.status = @"incomplete";
                } else if (eu4_gl_read_before(&observation, reason, sizeof(reason)) != EU4_OK) {
                    tx.failure = text(reason);
                    tx.status = @"unsupported";
                } else {
                    tx.shadow_pre = record_image(tx, observation, 0, false);
                    observation.skip_post_image = false;
                }
            }
#endif
        }

        tx.forwarding = true;
        pthread_mutex_unlock(&g_transaction_lock);
        forward();
        pthread_mutex_lock(&g_transaction_lock);
        tx.forwarding = false;
        event[@"forwarded"] = @YES;

        if (destination && !tx.failure) {
            observe_destination(1);
            const auto &before = observation.continuity[0];
            const auto &after = observation.continuity[1];
            if (!tx.failure) {
                tx.failure = cap_kind == CAP_COPY_IMAGE
                    ? (before.attachment_name == after.attachment_name &&
                       before.attachment_level == after.attachment_level ? nil : @"attachment_changed")
                    : continuity_result(&observation);
                if (!tx.failure) {
                    if (observation.surface_witness_used)
                        event[@"surface"] = eu4_gl_surface_record(&observation.surface);
                    event[@"image"] = record_image(tx, observation, 1, false, event);
                    event[@"side"] = @"after_transfer";
                }
            }
        }
        if (!destination && tx.failure == nil) {
            Eu4Status result = eu4_gl_observe_continuity(&observation, reason, sizeof(reason));
            if (result == EU4_OK && direct_transfer &&
                (cap_kind == CAP_COPY || cap_kind == CAP_COPY_IMAGE)) {
                /* A texture-copy destination is not a framebuffer attachment,
                 * so the continuity observer cannot supply it. Blit
                 * destinations are already observed and read back above. */
                const Eu4GlContinuity source_after = observation.continuity[1];
                result = eu4_gl_observe_destination(&observation, 1,
                    transfer->target, transfer->level,
                    reason, sizeof(reason));
                if (result == EU4_OK) {
                    observation.dst_continuity[1] = observation.continuity[1];
                    observation.dst_continuity_present[1] = true;
                    observation.continuity[1] = source_after;
                }
            }
            if (result != EU4_OK) {
                tx.failure = text(reason);
                tx.status = result == EU4_UNSUPPORTED ? @"unsupported" : @"failed";
            } else {
                event[@"after"] = eu4_gl_continuity_record(&observation, 1);
                if (observation.dst_continuity_present[1])
                    event[@"dst_after"] = eu4_gl_continuity_dict(&observation.dst_continuity[1], @"after");
                tx.failure = continuity_result(&observation);
                if (!tx.failure && !tx.unrepresented) {
                    NSUInteger start = tx.acquisition.operations.count;
                    tx.failure = eu4_gl_append(tx.acquisition, &observation, event);
                    if (tx.failure) {
                        tx.projection_valid = false;
                        tx.status = [tx.failure isEqual:@"byte_limit"] ? @"incomplete" : @"unsupported";
                    } else {
                        event[@"updates"] = [tx.acquisition.operations subarrayWithRange:
                            NSMakeRange(start, tx.acquisition.operations.count - start - 1)];
                        if (cap_kind == CAP_CLEAR) event[@"mask"] = @(mask);
                        NSString *post_image = !observation.skip_post_image && observation.image[1]
                            ? record_image(tx, observation, 1, true, event) : nil;
                        (void)post_image;
#if defined(__x86_64__)
                        if (shadow_binding >= -1 && post_image && tx.shadow_pre && !tx.failure) {
                            tx.shadow_draw = @{@"sequence": @2, @"call": @"draw",
                                @"operation": @(tx.acquisition.operations.count - 1),
                                @"attribute": @(shadow_binding),
                                @"allocation": event[@"native_buffers"][shadow_buffer]};
                            tx.shadow_post = post_image;
                        }
#endif
                    }
                }
            }
        }
        if (tx.failure) event[@"reason"] = tx.failure;
        // A bounded interface probe can outlive replay refusal without resuming projection.
        if ((g_config.frames || g_config.uniform_probe) && tx.failure &&
            [tx.status isEqual:@"unsupported"]) {
            tx.unrepresented = tx.unrepresented ?: tx.failure;
            tx.failure = nil;
            tx.status = @"failed";
        }
        event[@"operation_end"] = @(tx.acquisition.operations.count);
        retain_metadata(tx, tx.submissions, event);
        if (!tx.report[@"context"] && observation.context)
            tx.report[@"context"] = eu4_gl_context_record(&observation);
        if (!tx.failure && tx.acquisition.operations.count > g_config.max_operations) {
            tx.status = @"incomplete";
            tx.failure = @"operation_limit";
        }
        eu4_gl_observation_release(&observation);
        bool shadow_done = false;
#if defined(__x86_64__)
        shadow_done = tx.shadow_draw != nil;
#endif
        if (shadow_done || tx.failure || destination ||
            (!g_config.frames && tx.submissions.count == g_config.submissions))
            close_transaction();
    }
    g_recursing = 0;
    pthread_mutex_unlock(&g_transaction_lock);
}

static void capture_arrays(GLenum mode, GLint first, GLsizei count) {
    Eu4Draw draw = {.mode = mode, .first = first, .count = (uint32_t)count,
                    .index_buffer = EU4_NO_BUFFER, .instance_count = 1};
    capture_submission(CAP_DRAW, &draw, 0, nullptr, __builtin_return_address(0), @"glDrawArrays",
                 [&] { glDrawArrays(mode, first, count); });
}

static void capture_elements(GLenum mode, GLsizei count, GLenum type,
                             const void *indices) {
    uintptr_t offset = (uintptr_t)indices;
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .index_buffer = EU4_NO_BUFFER,
                    .index_offset = (uint32_t)offset, .instance_count = 1};
    capture_submission(CAP_DRAW, &draw, 0, nullptr, __builtin_return_address(0), @"glDrawElements",
                 [&] { glDrawElements(mode, count, type, indices); },
                 offset > UINT32_MAX ? @"index_offset_unsupported" : nil);
}

struct ImmediateLines {
    Transaction *owner;
    NSUInteger sequence;
    Eu4GlObservation before;
    GLfloat color[4];
    size_t count;
    bool unrepresented;
    Eu4Status status;
    Eu4GlLineVertex vertices[EU4_GL_MAX_LINE_VERTICES];
    char reason[512];
};
static thread_local ImmediateLines g_lines;

static void capture_begin(GLenum mode) {
    if (!g_recursing && mode == GL_LINES && g_acquisition.load()) {
        pthread_mutex_lock(&g_transaction_lock);
        @autoreleasepool {
            Transaction *tx = g_acquisition.load();
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            if (tx && !tx->failure && !tx->unrepresented && !g_lines.owner &&
                tx->thread == thread && tx->context == CGLGetCurrentContext()) {
                g_recursing = 1;
                g_lines.owner = tx;
                g_lines.sequence = tx->submissions.count;
                g_lines.count = 0;
                g_lines.unrepresented = false;
                g_lines.reason[0] = 0;
                prepare_observation(g_lines.before, *tx);
                glGetFloatv(GL_CURRENT_COLOR, g_lines.color);
                g_lines.status = eu4_gl_observe_line_begin(
                    &g_lines.before, g_lines.reason, sizeof(g_lines.reason));
                g_recursing = 0;
            }
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
    glBegin(mode);
}

static void capture_vertex2f(GLfloat x, GLfloat y) {
    if (g_lines.owner && g_lines.count <= EU4_GL_MAX_LINE_VERTICES) {
        if (g_lines.count < EU4_GL_MAX_LINE_VERTICES) {
            Eu4GlLineVertex &vertex = g_lines.vertices[g_lines.count];
            vertex.position[0] = x;
            vertex.position[1] = y;
            memcpy(vertex.color, g_lines.color, sizeof(vertex.color));
        }
        g_lines.count++;
    }
    glVertex2f(x, y);
}

static void capture_color4f(GLfloat r, GLfloat g, GLfloat b, GLfloat a) {
    if (g_lines.owner) {
        g_lines.color[0] = r;
        g_lines.color[1] = g;
        g_lines.color[2] = b;
        g_lines.color[3] = a;
    }
    glColor4f(r, g, b, a);
}

// Other linked legacy entry points can emit a vertex or change its primary
// color. Keep forwarding them and refuse an incomplete immediate span.
namespace {
template <auto Function> struct UnrepresentedImmediate;
template <typename... Args, void (*Function)(Args...)>
struct UnrepresentedImmediate<Function> {
    static void call(Args... args) {
        if (g_lines.owner) g_lines.unrepresented = true;
        Function(args...);
    }
};
}

static void capture_end() {
    @autoreleasepool {
        NSString *failure = @"immediate_mode_unrepresented";
        Transaction *owner = g_lines.owner;
        Eu4Status status = g_lines.status;
        g_lines.owner = nullptr;
        bool fatal = false;
        if (owner && owner == g_acquisition.load()) {
            fatal = status != EU4_OK && status != EU4_UNSUPPORTED;
            if (g_lines.reason[0]) {
                failure = text(g_lines.reason);
            } else if (status == EU4_OK && !g_lines.unrepresented &&
                       g_lines.before.context == CGLGetCurrentContext() &&
                       eu4_gl_observe_line_vertices(&g_lines.before, g_lines.vertices, g_lines.count)) {
                // glEnd closes the span before the common post-draw GL observation.
                glEnd();
                capture_submission(CAP_DRAW, &g_lines.before.draw, 0, nullptr,
                    __builtin_return_address(0), @"glEnd", [] {}, nil, nil,
                    &g_lines.before, g_lines.sequence);
                eu4_gl_observation_release(&g_lines.before);
                return;
            } else if (status == EU4_OK) {
                failure = @"unsupported_immediate_line_vertices";
            }
        }
        eu4_gl_observation_release(&g_lines.before);
        capture_submission(CAP_UNSUPPORTED, nullptr, 0, nullptr, __builtin_return_address(0), @"glEnd",
                           [] { glEnd(); }, failure, nil, nullptr, 0, fatal);
    }
}

static void capture_clear(GLbitfield mask) {
    capture_submission(CAP_CLEAR, nullptr, mask, nullptr, __builtin_return_address(0), @"glClear",
                       [&] { glClear(mask); });
}

static GLint binding(GLenum name) {
    GLint value = 0;
    glGetIntegerv(name, &value);
    return value;
}

static NSDictionary *copy_arguments(GLenum target, GLint level, GLint dx, GLint dy,
                                         GLint x, GLint y, GLsizei width, GLsizei height) {
    return @{@"read_framebuffer": @(binding(GL_READ_FRAMEBUFFER_BINDING)),
        @"read_buffer": @(binding(GL_READ_BUFFER)), @"texture_target": @(target),
        @"destination_texture": target == GL_TEXTURE_2D
            ? @(binding(GL_TEXTURE_BINDING_2D)) : (id)[NSNull null],
        @"level": @(level), @"source_region": @[@(x), @(y), @(width), @(height)],
        @"destination_offset": @[@(dx), @(dy)]};
}

static void capture_copy(GLenum target, GLint level, GLint dx, GLint dy, GLint x,
                         GLint y, GLsizei width, GLsizei height) {
    TransferArgs args = {target, level, x, y, width, height, dx, dy, 0, 0, 0, 0};
    capture_submission(CAP_COPY, nullptr, 0, &args, __builtin_return_address(0),
        @"glCopyTexSubImage2D",
        [&] { glCopyTexSubImage2D(target, level, dx, dy, x, y, width, height); },
        nil, ^NSDictionary *{ return copy_arguments(target, level, dx, dy, x, y, width, height); });
}

/* Observe only forwarded lifecycle calls. Bytes come from effective GL storage
 * before consumption; upload pointers and mapped ranges are never dereferenced. */
static void lifecycle(NSString *kind, GLuint name, NSString *action, bool new_storage,
                      bool resolved = false) {
    if (g_recursing || !name) return;
    if (g_config.present_count && !g_config.workload) return;
    pthread_mutex_lock(&g_transaction_lock);
    @autoreleasepool {
        if (g_acquisition && !g_acquisition.load()->failure) {
            Transaction &tx = *g_acquisition.load();
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            CGLContextObj current = CGLGetCurrentContext();
            reanchor_empty_transaction(tx, current, thread);
            if (thread != tx.thread || current != tx.context) {
                tx.status = @"incomplete";
                tx.failure = @"resource_context_or_thread_changed";
                tx.report[@"resource_conflict"] = @{@"thread": @(thread),
                    @"context": [NSString stringWithFormat:@"%p", current],
                    @"previous_context": [NSString stringWithFormat:@"%p", tx.context],
                    @"share_group_distinct": @(tx.share_group && current &&
                        tx.share_group != CGLGetShareGroup(current)),
                    @"kind": kind, @"name": @(name), @"action": action};
            } else {
#if defined(__x86_64__)
                if (tx.shadow_buffer && name == tx.shadow_buffer && [kind isEqual:@"buffer"]) {
                    tx.status = @"incomplete";
                    tx.failure = @"uploaded_buffer_changed_before_consumer";
                }
#endif
                if ([kind isEqual:@"texture"] && ![action isEqual:@"delete"] &&
                    eu4_gl_target_texture(&tx.acquisition, name)) {
                    tx.status = @"unsupported";
                    tx.failure = @"target_texture_mutation_unrepresented";
                }
                if ([kind isEqual:@"renderbuffer"] && ![action isEqual:@"delete"] &&
                    eu4_gl_target_renderbuffer(&tx.acquisition, name)) {
                    tx.status = @"unsupported";
                    tx.failure = @"target_renderbuffer_mutation_unrepresented";
                }
                NSString *key = [NSString stringWithFormat:@"%@/%u", kind, name];
                unsigned generation = [tx.acquisition.generations[key] unsignedIntValue];
                if (new_storage) {
                    tx.acquisition.generations[key] = @(++generation);
                    [tx.acquisition.cpu_texture_writes removeObject:key];
                    [tx.acquisition.opaque_texture_writes removeObject:key];
                } else if ([kind isEqual:@"texture"]) {
                    if ([action isEqual:@"content"])
                        [tx.acquisition.cpu_texture_writes addObject:key];
                    else if ([action isEqual:@"opaque"])
                        [tx.acquisition.opaque_texture_writes addObject:key];
                }
                retain_metadata(tx, tx.lifecycle, @{@"before_submission": @(tx.submissions.count),
                    @"kind": kind, @"name": @(name), @"generation": @(generation),
                    @"action": action, @"resolved": @(resolved)});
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

static bool cube_face_target(GLenum target) {
    return target >= GL_TEXTURE_CUBE_MAP_POSITIVE_X &&
           target <= GL_TEXTURE_CUBE_MAP_NEGATIVE_Z;
}

static GLuint texture_binding(GLenum target) {
    if (g_recursing || !g_acquisition) return 0;
    if (target == GL_TEXTURE_2D) return (GLuint)binding(GL_TEXTURE_BINDING_2D);
    if (target == GL_TEXTURE_CUBE_MAP || cube_face_target(target))
        return (GLuint)binding(GL_TEXTURE_BINDING_CUBE_MAP);
    return 0;
}

static GLuint renderbuffer_binding(GLenum target) {
    return !g_recursing && g_acquisition && target == GL_RENDERBUFFER
        ? (GLuint)binding(GL_RENDERBUFFER_BINDING) : 0;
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

static void record_tex_storage(GLuint name, GLenum target, GLint level,
                               bool pbo, bool resolved = false) {
    if (!name) return;
    if (target == GL_TEXTURE_2D && level == 0 && !pbo)
        lifecycle(@"texture", name, @"storage", true, resolved);
    else
        lifecycle(@"texture", name, @"opaque", false, resolved);
}

static void capture_tex_image(GLenum target, GLint level, GLint internal, GLsizei width,
                              GLsizei height, GLint border, GLenum format, GLenum type,
                              const void *pixels) {
    GLuint name = texture_binding(target);
    bool pbo = name && binding(GL_PIXEL_UNPACK_BUFFER_BINDING) != 0;
    glTexImage2D(target, level, internal, width, height, border, format, type, pixels);
    record_tex_storage(name, target, level, pbo);
}

static void capture_tex_sub_image(GLenum target, GLint level, GLint x, GLint y,
                                  GLsizei width, GLsizei height, GLenum format,
                                  GLenum type, const void *pixels) {
    GLuint name = texture_binding(target);
    GLint gen_mip = 0;
    if (name && target == GL_TEXTURE_2D && level == 0)
        glGetTexParameteriv(GL_TEXTURE_2D, GL_GENERATE_MIPMAP, &gen_mip);
    glTexSubImage2D(target, level, x, y, width, height, format, type, pixels);
    if (!name) return;
    bool ok = target == GL_TEXTURE_2D && level == 0 && pixels &&
        !binding(GL_PIXEL_UNPACK_BUFFER_BINDING) && !gen_mip;
    lifecycle(@"texture", name, ok ? @"content" : @"opaque", false);
}

static void capture_copy_image(GLenum target, GLint level, GLenum internal,
                               GLint x, GLint y, GLsizei width, GLsizei height,
                               GLint border) {
    TransferArgs args = {target, level, x, y, width, height, 0, 0, 0, 0, 0, 0};
    capture_submission(CAP_COPY_IMAGE, nullptr, 0, &args, __builtin_return_address(0),
        @"glCopyTexImage2D",
        [&] { glCopyTexImage2D(target, level, internal, x, y, width, height, border); },
        @"copy_tex_image_unrepresented",
        ^NSDictionary *{ return copy_arguments(target, level, 0, 0, x, y, width, height); });
}

static void capture_delete_textures(GLsizei count, const GLuint *names) {
    glDeleteTextures(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsTexture(names[i])) lifecycle(@"texture", names[i], @"delete", true);
}

using CompressedImage = void (*)(GLenum, GLint, GLenum, GLsizei, GLsizei, GLint, GLsizei, const void *);
using CompressedSubImage = void (*)(GLenum, GLint, GLint, GLint, GLsizei, GLsizei, GLenum, GLsizei, const void *);
using GenMipmap = void (*)(GLenum);
using RbStorage = void (*)(GLenum, GLenum, GLsizei, GLsizei);
using RbStorageMsaa = void (*)(GLenum, GLsizei, GLenum, GLsizei, GLsizei);
using DeleteRbs = void (*)(GLsizei, const GLuint *);
static std::atomic<CompressedImage> g_compressed_image;
static std::atomic<CompressedSubImage> g_compressed_sub_image;
static std::atomic<GenMipmap> g_gen_mipmap, g_gen_mipmap_ext;
static std::atomic<RbStorage> g_rb_storage, g_rb_storage_ext;
static std::atomic<RbStorageMsaa> g_rb_storage_msaa, g_rb_storage_msaa_ext;
static std::atomic<DeleteRbs> g_delete_rbs, g_delete_rbs_ext;

template <class Fn, Fn Direct, std::atomic<Fn> *Dynamic>
static Fn dispatch_gl() {
    if constexpr (Dynamic != nullptr) return Dynamic->load();
    else return Direct;
}

template <CompressedImage Direct, std::atomic<CompressedImage> *Dynamic>
static void capture_compressed_image(GLenum target, GLint level, GLenum format,
                                     GLsizei width, GLsizei height, GLint border,
                                     GLsizei size, const void *data) {
    GLuint name = texture_binding(target);
    bool pbo = name && binding(GL_PIXEL_UNPACK_BUFFER_BINDING) != 0;
    dispatch_gl<CompressedImage, Direct, Dynamic>()(
        target, level, format, width, height, border, size, data);
    record_tex_storage(name, target, level, pbo, Dynamic != nullptr);
}

template <CompressedSubImage Direct, std::atomic<CompressedSubImage> *Dynamic>
static void capture_compressed_sub_image(GLenum target, GLint level, GLint x, GLint y,
                                         GLsizei width, GLsizei height, GLenum format,
                                         GLsizei size, const void *data) {
    GLuint name = texture_binding(target);
    dispatch_gl<CompressedSubImage, Direct, Dynamic>()(
        target, level, x, y, width, height, format, size, data);
    if (name) lifecycle(@"texture", name, @"opaque", false, Dynamic != nullptr);
}

template <GenMipmap Direct, std::atomic<GenMipmap> *Dynamic>
static void capture_generate_mipmap(GLenum target) {
    GLuint name = texture_binding(target);
    dispatch_gl<GenMipmap, Direct, Dynamic>()(target);
    if (name) lifecycle(@"texture", name, @"opaque", false, Dynamic != nullptr);
}

template <RbStorage Direct, std::atomic<RbStorage> *Dynamic>
static void capture_rb_storage(GLenum target, GLenum format, GLsizei width, GLsizei height) {
    GLuint name = renderbuffer_binding(target);
    dispatch_gl<RbStorage, Direct, Dynamic>()(target, format, width, height);
    lifecycle(@"renderbuffer", name, @"storage", true, Dynamic != nullptr);
}

template <RbStorageMsaa Direct, std::atomic<RbStorageMsaa> *Dynamic>
static void capture_rb_storage_msaa(GLenum target, GLsizei samples, GLenum format,
                                    GLsizei width, GLsizei height) {
    GLuint name = renderbuffer_binding(target);
    dispatch_gl<RbStorageMsaa, Direct, Dynamic>()(target, samples, format, width, height);
    lifecycle(@"renderbuffer", name, @"storage", true, Dynamic != nullptr);
}

template <DeleteRbs Direct, std::atomic<DeleteRbs> *Dynamic>
static void capture_delete_rbs(GLsizei count, const GLuint *names) {
    dispatch_gl<DeleteRbs, Direct, Dynamic>()(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsRenderbuffer(names[i]))
                lifecycle(@"renderbuffer", names[i], @"delete", true, Dynamic != nullptr);
}

using BaseVertex = void (*)(GLenum, GLsizei, GLenum, const void *, GLint);
using Instanced = void (*)(GLenum, GLsizei, GLenum, const void *, GLsizei);
using Blit = void (*)(GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLint, GLbitfield, GLenum);
static std::atomic<BaseVertex> g_base_vertex;
static std::atomic<Instanced> g_instanced;
static std::atomic<Blit> g_blit_ext, g_blit_core;

static void capture_base_vertex(GLenum mode, GLsizei count, GLenum type,
                                const void *indices, GLint base) {
    uintptr_t offset = (uintptr_t)indices;
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .index_buffer = EU4_NO_BUFFER,
                    .index_offset = (uint32_t)offset, .base_vertex = base, .instance_count = 1};
    capture_submission(CAP_DRAW, &draw, 0, nullptr, __builtin_return_address(0), @"glDrawElementsBaseVertex",
        [&] { g_base_vertex.load()(mode, count, type, indices, base); },
        offset > UINT32_MAX ? @"index_offset_unsupported" : nil);
}

static void capture_instanced(GLenum mode, GLsizei count, GLenum type,
                              const void *indices, GLsizei instances) {
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .instance_count = (uint32_t)instances};
    capture_submission(CAP_UNSUPPORTED, &draw, 0, nullptr, __builtin_return_address(0), @"glDrawElementsInstancedARB",
        [&] { g_instanced.load()(mode, count, type, indices, instances); },
        @"instanced_draw_unsupported");
}

template <Blit Direct, std::atomic<Blit> *Runtime, bool Core = false>
static void capture_blit(GLint sx, GLint sy, GLint ex, GLint ey, GLint dx, GLint dy,
                         GLint fx, GLint fy, GLbitfield mask, GLenum filter) {
    TransferArgs args = {0, 0, sx, sy, ex, ey, dx, dy, fx, fy, mask, filter};
    capture_submission(CAP_BLIT, nullptr, 0, &args, __builtin_return_address(0),
        Core ? @"glBlitFramebuffer" : @"glBlitFramebufferEXT",
        [&] {
            if constexpr (Direct != nullptr) Direct(sx, sy, ex, ey, dx, dy, fx, fy, mask, filter);
            else Runtime->load()(sx, sy, ex, ey, dx, dy, fx, fy, mask, filter);
        },
        nil, ^NSDictionary *{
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
    /* Keep relative lookups (RTLD_NEXT/RTLD_SELF) in the original call frame.
     * Concrete handles and RTLD_DEFAULT route the small set of GL resolvers
     * used by both original EU4 and reconstructed G functions. */
    if (((intptr_t)handle > 0 || handle == RTLD_DEFAULT) && name &&
        getenv("EU4_GL_CAPTURE_REQUEST")) {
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
            return resolve_route(handle, name, capture_compressed_image<nullptr, &g_compressed_image>, g_compressed_image);
        if (strcmp(name, "glCompressedTexSubImage2D") == 0)
            return resolve_route(handle, name, capture_compressed_sub_image<nullptr, &g_compressed_sub_image>, g_compressed_sub_image);
        if (strcmp(name, "glGenerateMipmap") == 0)
            return resolve_route(handle, name, capture_generate_mipmap<nullptr, &g_gen_mipmap>, g_gen_mipmap);
        if (strcmp(name, "glGenerateMipmapEXT") == 0)
            return resolve_route(handle, name, capture_generate_mipmap<nullptr, &g_gen_mipmap_ext>, g_gen_mipmap_ext);
        if (strcmp(name, "glRenderbufferStorage") == 0)
            return resolve_route(handle, name, capture_rb_storage<nullptr, &g_rb_storage>, g_rb_storage);
        if (strcmp(name, "glRenderbufferStorageEXT") == 0)
            return resolve_route(handle, name, capture_rb_storage<nullptr, &g_rb_storage_ext>, g_rb_storage_ext);
        if (strcmp(name, "glRenderbufferStorageMultisample") == 0)
            return resolve_route(handle, name, capture_rb_storage_msaa<nullptr, &g_rb_storage_msaa>, g_rb_storage_msaa);
        if (strcmp(name, "glRenderbufferStorageMultisampleEXT") == 0)
            return resolve_route(handle, name, capture_rb_storage_msaa<nullptr, &g_rb_storage_msaa_ext>, g_rb_storage_msaa_ext);
        if (strcmp(name, "glDeleteRenderbuffers") == 0)
            return resolve_route(handle, name, capture_delete_rbs<nullptr, &g_delete_rbs>, g_delete_rbs);
        if (strcmp(name, "glDeleteRenderbuffersEXT") == 0)
            return resolve_route(handle, name, capture_delete_rbs<nullptr, &g_delete_rbs_ext>, g_delete_rbs_ext);
        if (strcmp(name, "glBlitFramebufferEXT") == 0)
            return resolve_route(handle, name, capture_blit<nullptr, &g_blit_ext>, g_blit_ext);
        if (strcmp(name, "glBlitFramebuffer") == 0)
            return resolve_route(handle, name, capture_blit<nullptr, &g_blit_core, true>, g_blit_core);
    }
    [[clang::musttail]] return dlsym(handle, name);
}

#define EU4_REFUSE_IMMEDIATE(fn) \
    {(const void *)UnrepresentedImmediate<fn>::call, (const void *)fn}
#define EU4_REFUSE_IMMEDIATE_PAIR(fn) EU4_REFUSE_IMMEDIATE(fn), EU4_REFUSE_IMMEDIATE(fn##v)
#define EU4_REFUSE_IMMEDIATE_VERTEX(prefix) \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##d), EU4_REFUSE_IMMEDIATE_PAIR(prefix##f), \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##i), EU4_REFUSE_IMMEDIATE_PAIR(prefix##s)
#define EU4_REFUSE_IMMEDIATE_COLOR(prefix) \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##b), EU4_REFUSE_IMMEDIATE_PAIR(prefix##d), \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##i), EU4_REFUSE_IMMEDIATE_PAIR(prefix##s), \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##ub), EU4_REFUSE_IMMEDIATE_PAIR(prefix##ui), \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##us)
#define EU4_REFUSE_IMMEDIATE_ATTRIB123(prefix) \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##d), EU4_REFUSE_IMMEDIATE_PAIR(prefix##f), \
    EU4_REFUSE_IMMEDIATE_PAIR(prefix##s)
#define EU4_REFUSE_IMMEDIATE_ATTRIB4() \
    EU4_REFUSE_IMMEDIATE_PAIR(glVertexAttrib4d), EU4_REFUSE_IMMEDIATE_PAIR(glVertexAttrib4f), \
    EU4_REFUSE_IMMEDIATE_PAIR(glVertexAttrib4s), EU4_REFUSE_IMMEDIATE(glVertexAttrib4iv), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4bv), EU4_REFUSE_IMMEDIATE(glVertexAttrib4ubv), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4uiv), EU4_REFUSE_IMMEDIATE(glVertexAttrib4usv), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nbv), EU4_REFUSE_IMMEDIATE(glVertexAttrib4Niv), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nsv), EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nub), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nubv), EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nuiv), \
    EU4_REFUSE_IMMEDIATE(glVertexAttrib4Nusv)

__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} interpositions[] __attribute__((section("__DATA,__interpose"))) = {
    {(const void *)capture_arrays, (const void *)glDrawArrays},
    {(const void *)capture_elements, (const void *)glDrawElements},
    {(const void *)capture_clear, (const void *)glClear},
    {(const void *)capture_begin, (const void *)glBegin},
    {(const void *)capture_vertex2f, (const void *)glVertex2f},
    {(const void *)capture_color4f, (const void *)glColor4f},
    {(const void *)capture_end, (const void *)glEnd},
    EU4_REFUSE_IMMEDIATE_ATTRIB123(glVertexAttrib1),
    EU4_REFUSE_IMMEDIATE_ATTRIB123(glVertexAttrib2),
    EU4_REFUSE_IMMEDIATE_ATTRIB123(glVertexAttrib3),
    EU4_REFUSE_IMMEDIATE_ATTRIB4(),
    EU4_REFUSE_IMMEDIATE(glVertex2fv), EU4_REFUSE_IMMEDIATE_PAIR(glVertex2d),
    EU4_REFUSE_IMMEDIATE_PAIR(glVertex2i), EU4_REFUSE_IMMEDIATE_PAIR(glVertex2s),
    EU4_REFUSE_IMMEDIATE_VERTEX(glVertex3), EU4_REFUSE_IMMEDIATE_VERTEX(glVertex4),
    EU4_REFUSE_IMMEDIATE_COLOR(glColor3), EU4_REFUSE_IMMEDIATE_PAIR(glColor3f),
    EU4_REFUSE_IMMEDIATE_COLOR(glColor4), EU4_REFUSE_IMMEDIATE(glColor4fv),
    EU4_REFUSE_IMMEDIATE(glArrayElement),
    EU4_REFUSE_IMMEDIATE(glCallList), EU4_REFUSE_IMMEDIATE(glCallLists),
    EU4_REFUSE_IMMEDIATE_PAIR(glEvalCoord1d), EU4_REFUSE_IMMEDIATE_PAIR(glEvalCoord1f),
    EU4_REFUSE_IMMEDIATE_PAIR(glEvalCoord2d), EU4_REFUSE_IMMEDIATE_PAIR(glEvalCoord2f),
    EU4_REFUSE_IMMEDIATE(glEvalPoint1), EU4_REFUSE_IMMEDIATE(glEvalPoint2),
    {(const void *)capture_copy, (const void *)glCopyTexSubImage2D},
    {(const void *)capture_copy_image, (const void *)glCopyTexImage2D},
    {(const void *)capture_blit<glBlitFramebufferEXT, nullptr>, (const void *)glBlitFramebufferEXT},
    {(const void *)capture_blit<glBlitFramebuffer, nullptr, true>, (const void *)glBlitFramebuffer},
    {(const void *)capture_lookup, (const void *)dlsym},
    {(const void *)capture_buffer_data<false>, (const void *)glBufferData},
    {(const void *)capture_buffer_sub_data<false>, (const void *)glBufferSubData},
    {(const void *)capture_delete_buffers<false>, (const void *)glDeleteBuffers},
    {(const void *)capture_tex_image, (const void *)glTexImage2D},
    {(const void *)capture_tex_sub_image, (const void *)glTexSubImage2D},
    {(const void *)capture_delete_textures, (const void *)glDeleteTextures},
    {(const void *)capture_compressed_image<glCompressedTexImage2D, nullptr>, (const void *)glCompressedTexImage2D},
    {(const void *)capture_compressed_sub_image<glCompressedTexSubImage2D, nullptr>, (const void *)glCompressedTexSubImage2D},
    {(const void *)capture_generate_mipmap<glGenerateMipmap, nullptr>, (const void *)glGenerateMipmap},
    {(const void *)capture_generate_mipmap<glGenerateMipmapEXT, nullptr>, (const void *)glGenerateMipmapEXT},
    {(const void *)capture_rb_storage<glRenderbufferStorage, nullptr>, (const void *)glRenderbufferStorage},
    {(const void *)capture_rb_storage<glRenderbufferStorageEXT, nullptr>, (const void *)glRenderbufferStorageEXT},
    {(const void *)capture_rb_storage_msaa<glRenderbufferStorageMultisample, nullptr>, (const void *)glRenderbufferStorageMultisample},
    {(const void *)capture_rb_storage_msaa<glRenderbufferStorageMultisampleEXT, nullptr>, (const void *)glRenderbufferStorageMultisampleEXT},
    {(const void *)capture_delete_rbs<glDeleteRenderbuffers, nullptr>, (const void *)glDeleteRenderbuffers},
    {(const void *)capture_delete_rbs<glDeleteRenderbuffersEXT, nullptr>, (const void *)glDeleteRenderbuffersEXT},
};

#undef EU4_REFUSE_IMMEDIATE_ATTRIB4
#undef EU4_REFUSE_IMMEDIATE_ATTRIB123
#undef EU4_REFUSE_IMMEDIATE_COLOR
#undef EU4_REFUSE_IMMEDIATE_VERTEX
#undef EU4_REFUSE_IMMEDIATE_PAIR
#undef EU4_REFUSE_IMMEDIATE

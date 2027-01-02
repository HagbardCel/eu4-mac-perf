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
#include <sys/stat.h>
#include <dlfcn.h>
#include <sys/sysctl.h>
#include <time.h>
#include <unistd.h>

#include <math.h>
#include <execinfo.h>
#include "capture/gl_observation.h"
#include "capture/scenario_writer.h"
#include "capture/gl_serialize.h"
#include "gl/drawable.h"
#include "live/gl_live_sites.h"
#include "live/shadow_contract.h"
#include "draw_semantics.h"
#include "process_identity.h"
#include "workload_io.h"

#ifdef EU4_LIVE_TESTING
// The test host omits the interpose table that references these replacements.
#pragma clang diagnostic ignored "-Wunused-function"
#endif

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
    int32_t uniform_probe;
    char directory[EU4_PATH_CAP];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    char observer_sha256[65];
    char candidate_path[EU4_PATH_CAP];
    bool gl_live, gl_shadow, resolve_effect;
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
        if (![mode isKindOfClass:NSString.class] ||
            (![mode isEqualToString:@"gl-live"] && ![mode isEqualToString:@"gl-shadow"])) {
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
        g_config.gl_shadow = [mode isEqualToString:@"gl-shadow"];
    } else if (document[@"observer"] != nil) {
        fprintf(stderr, "eu4 gl capture: an original capture carries no candidate observer\n");
        return;
    }
    NSDictionary *bounds = @{
        @"caller_rva": @[@0, @(INT64_MAX)], @"mode": @[@0, @0xffff],
        @"first": @[@0, @(INT32_MAX)], @"count": @[@1, @(INT32_MAX)],
        @"expected_width": @[@1, @8192], @"expected_height": @[@1, @8192],
        @"submissions": @[@1, @100000], @"max_operations": @[@1, @100000],
        @"max_bytes": @[@1, @(8LL << 30)], @"duration_ms": @[@1, @120000],
        @"start_clear": @[@1, @1], @"uniform_probe": @[@0, @511],
        @"frames": @[@1, @16], @"startup": @[@1, @1], @"skip_presentations": @[@1, @100000],
        @"transfer": @[@1, @3],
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
    g_config.enabled = 1;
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

// Observer-owned shadow report: installed coverage comes from the admitted
// candidate, reached/outcome counts from the entry calls, and the earliest
// issue from the shadow. The O presentation witness is retained independently.
static char g_shadow_hooks_record[8192];
static char g_shadow_installed_record[8192];
static NSMutableArray *g_shadow_invocations;
static NSMutableArray *g_shadow_post_issue_invocations;
static NSMutableArray *g_shadow_site_selectors;
static int g_shadow_present_site = -1;
static const NSUInteger kShadowInvocationBound = 65536;
static const uint64_t kShadowReceiptReserve = 64u << 10;
static bool g_shadow_invocation_overflow;
// Records of clean matched frames, folded into per-site counters.
static NSMutableDictionary<NSNumber *, NSMutableDictionary *> *g_shadow_compacted_sites;
static NSUInteger g_shadow_compacted;
// (invocation, site) of each top-level call through the first issue, in order:
// folded frames keep no rows that could bind a replay scenario to them.
static CC_SHA256_CTX g_shadow_top_level;
static bool g_shadow_issue_set;

struct ShadowActiveFrame {
    uint64_t invocation;
    uint64_t thread;
    char selector[64];
};
static ShadowActiveFrame g_shadow_active_frames[64];
static int g_shadow_active_depth;
static char g_shadow_issue_kind[64];
static char g_shadow_issue_selector[64];
static char g_shadow_issue_reason[512];
static uint32_t g_shadow_issue_entry;
static uint64_t g_shadow_issue_invocation, g_shadow_issue_parent, g_shadow_issue_thread;
static uint64_t g_shadow_issue_caller;
static char g_shadow_issue_detail[4097];
static bool g_shadow_issue_frame_seen;
static uint64_t g_shadow_issue_frame_invocation;
static bool g_shadow_last_consumed;
static uint64_t g_shadow_last_present_invocation;
static char g_shadow_last_g_digest[65];
static int32_t g_shadow_last_g_width, g_shadow_last_g_height;
static NSData *g_shadow_last_g_frame;
static char g_shadow_issue_frame_g_sha[65];
static CGLContextObj g_shadow_context;
static Eu4GlDrawableSpec g_shadow_drawable_observation;
static bool g_shadow_drawable_observed;
static char g_shadow_issue_frame_sha[65];
static int32_t g_shadow_issue_frame_width, g_shadow_issue_frame_height;
static NSData *g_shadow_last_frame;
static char g_shadow_last_digest[65];
static int32_t g_shadow_last_width, g_shadow_last_height;
static bool g_shadow_last_valid;
static uint64_t g_shadow_presentation_count, g_shadow_missing;
static bool g_shadow_duration_reached;
static double g_shadow_issue_ms;
static uint64_t g_shadow_issue_presentation;
static uint64_t g_shadow_present_invocation;
static uint64_t g_shadow_present_thread;
static CGLContextObj g_shadow_present_context;
static bool g_shadow_present_active;
static bool g_shadow_present_observed;
static bool g_shadow_close_pending;

struct Transaction {
    Eu4GlAcquisition acquisition;
    NSMutableDictionary *report = [NSMutableDictionary dictionary];
    NSMutableArray *submissions = [NSMutableArray array];
    NSMutableArray *lifecycle = [NSMutableArray array];
    NSMutableArray *observations = [NSMutableArray array];
    NSMutableArray *artifacts = [NSMutableArray array];
    NSMutableDictionary *images = [NSMutableDictionary dictionary];
    NSMutableArray *shadow_effects = [NSMutableArray array];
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
};
static std::atomic<Transaction *> g_acquisition;
static bool g_finished;
static uint32_t g_presentations;
static Eu4ScenarioWriter g_scenario;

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
            tx.report[@"gl_installation"] =
                (g_config.gl_shadow && g_shadow_installed_record[0] != 0)
                    ? text(g_shadow_installed_record)
                    : (loaded ? installed_sites() : nil);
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
        if (!g_config.enabled || !g_config.gl_live || g_config.gl_shadow) return;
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

static void close_transaction();
static void begin_transaction(void *caller, NSString *boundary);
static void shadow_write_issue_frame(Transaction &tx);
static void shadow_copy_string(char *dest, size_t size, const char *source);
static void shadow_adopt_transaction_context(Transaction &tx, CGLContextObj current,
                                             uint64_t thread);

static const char *shadow_outcome_text(int outcome) {
    switch (outcome) {
        case EU4_SHADOW_OUTCOME_DISPATCHED: return "dispatched";
        case EU4_SHADOW_OUTCOME_DISPATCH_FAILED: return "dispatch_failed";
        case EU4_SHADOW_OUTCOME_NESTED: return "nested";
        case EU4_SHADOW_OUTCOME_UNIMPLEMENTED: return "unimplemented";
        case EU4_SHADOW_OUTCOME_PREPARATION_FAILED: return "preparation_failed";
        case EU4_SHADOW_OUTCOME_MISSING_PRODUCER: return "missing_producer";
        default: return "pending";
    }
}

static NSMutableDictionary *shadow_invocation_record(
        int site, uint64_t thread, uint64_t caller, uint64_t parent) {
    return [@{
        @"site": @(site),
        @"parent": @(parent),
        @"thread": @(thread),
        @"caller_rva": [NSString stringWithFormat:@"0x%llx",
                        (unsigned long long)caller],
    } mutableCopy];
}

static NSString *shadow_site_selector(int site) {
    if (site < 0 || g_shadow_site_selectors == nil ||
        (NSUInteger)site >= g_shadow_site_selectors.count)
        return nil;
    return g_shadow_site_selectors[(NSUInteger)site];
}

// Records of the current frame follow the retained presentations contiguously.
static NSMutableDictionary *shadow_sequence_record(uint64_t invocation) {
    if (invocation <= g_shadow_compacted ||
        invocation - g_shadow_compacted > g_shadow_invocations.count) return nil;
    id record = g_shadow_invocations[(NSUInteger)(invocation - g_shadow_compacted - 1)];
    return [record isKindOfClass:NSMutableDictionary.class] ? record : nil;
}

static void shadow_set_present_comparison(uint64_t invocation,
                                          NSString *comparison) {
    NSMutableDictionary *record = shadow_sequence_record(invocation);
    if (record == nil || [record[@"site"] intValue] != g_shadow_present_site)
        return;
    if (record[@"comparison"] == nil) record[@"comparison"] = comparison;
}

static void shadow_mark_incomplete(Transaction *tx, NSString *reason) {
    if (tx == nullptr) return;
    if (!tx->failure) {
        tx->failure = reason;
        tx->status = @"incomplete";
    }
}

static void shadow_request_close(Transaction *tx) {
    if (tx == nullptr) return;
    if (tx->forwarding) {
        g_shadow_close_pending = true;
        return;
    }
    if (g_acquisition.load() == tx) close_transaction();
}

static bool shadow_context_current(void) {
    return g_config.gl_shadow && g_shadow_context != nullptr &&
           CGLGetCurrentContext() == g_shadow_context;
}

static void shadow_record_issue(const char *kind, const char *selector,
                                uint32_t entry_rva, uint64_t invocation,
                                uint64_t parent, uint64_t thread, uint64_t caller,
                                const char *reason, const char *detail) {
    g_shadow_issue_set = true;
    shadow_copy_string(g_shadow_issue_kind, sizeof g_shadow_issue_kind,
                       kind != nullptr ? kind : "unknown");
    shadow_copy_string(g_shadow_issue_selector, sizeof g_shadow_issue_selector,
                       selector != nullptr ? selector : "unknown");
    shadow_copy_string(g_shadow_issue_reason, sizeof g_shadow_issue_reason,
                       reason != nullptr ? reason : "shadow issue");
    g_shadow_issue_entry = entry_rva;
    g_shadow_issue_invocation = invocation;
    g_shadow_issue_parent = parent;
    g_shadow_issue_thread = thread;
    g_shadow_issue_caller = caller;
    shadow_copy_string(g_shadow_issue_detail, sizeof g_shadow_issue_detail,
                       detail != nullptr ? detail : "");
    Transaction *tx = g_acquisition.load();
    g_shadow_issue_ms = tx != nullptr ? monotonic_ms() - tx->start_ms : 0;
    g_shadow_issue_presentation = g_shadow_presentation_count;
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_context(void *context) {
    g_shadow_context = (CGLContextObj)context;
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_incomplete(const char *reason) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return;
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        Transaction *tx = g_acquisition.load();
        if (tx != nullptr)
            shadow_mark_incomplete(tx, text(reason != nullptr ? reason
                                                              : "shadow acquisition incomplete"));
        pthread_mutex_unlock(&g_transaction_lock);
    }
}

extern "C" __attribute__((visibility("default")))
int eu4_gl_capture_shadow_drawable(Eu4GlDrawableSpec *out) {
    if (out == nullptr) return 1;
    memset(out, 0, sizeof *out);
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return 1;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return 1;
    @autoreleasepool {
        Eu4GlObservation observation = {};
        observation.scope = EU4_GL_SCOPE_CAPTURE;
        observation.skip_pre_image = true;
        NSOpenGLContext *cocoa = NSOpenGLContext.currentContext;
        collect_surface_witness(cocoa, &observation.surface);
        char reason[512] = {};
        Eu4Status status = eu4_gl_observe_present(&observation, reason, sizeof reason);
        if (status == EU4_OK && observation.continuity_present[0]) {
            const Eu4GlContinuity &witness = observation.continuity[0];
            out->valid = 1;
            out->width = witness.width;
            out->height = witness.height;
            out->samples = witness.samples > 1 ? witness.samples : 1;
            for (int i = 0; i < 4; ++i) out->color_bits[i] = witness.color_bits[i];
            out->internal_format = witness.internal_format;
            out->srgb = witness.internal_format == GL_SRGB8_ALPHA8 ? 1 : 0;
            GLint encoding = GL_LINEAR;
            glGetFramebufferAttachmentParameteriv(
                GL_DRAW_FRAMEBUFFER, GL_BACK_LEFT,
                GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
            if (glGetError() == GL_NO_ERROR) {
                out->color_encoding = encoding;
                out->encoding_observed = 1;
            } else {
                out->color_encoding = witness.internal_format == GL_SRGB8_ALPHA8
                    ? GL_SRGB : GL_LINEAR;
                out->encoding_observed = 0;
            }
            out->framebuffer_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) ? 1 : 0;
            out->srgb = (out->color_encoding == GL_SRGB ||
                         witness.internal_format == GL_SRGB8_ALPHA8) ? 1 : 0;
            out->depth_bits = witness.depth_bits;
            out->stencil_bits = witness.stencil_bits;
            out->depth_format = witness.depth_format;
            out->stencil_format = witness.stencil_format;
        }
        eu4_gl_observation_release(&observation);
        return out->valid ? 0 : 1;
    }
}

extern "C" __attribute__((visibility("default")))
int eu4_gl_capture_shadow_start(const char *installed, const char *hooks) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return 1;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return 1;
    int ok = 1;
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        shadow_copy_string(g_shadow_installed_record, sizeof g_shadow_installed_record,
                           installed != nullptr ? installed : "");
        shadow_copy_string(g_shadow_hooks_record, sizeof g_shadow_hooks_record,
                           hooks != nullptr ? hooks : "");
        g_shadow_active_depth = 0;
        g_shadow_close_pending = false;
        g_shadow_drawable_observed = false;
        g_shadow_compacted = 0;
        g_shadow_compacted_sites = [NSMutableDictionary dictionary];
        CC_SHA256_Init(&g_shadow_top_level);
        if (g_shadow_invocations == nil) g_shadow_invocations = [NSMutableArray array];
        if (g_shadow_post_issue_invocations == nil)
            g_shadow_post_issue_invocations = [NSMutableArray array];
        g_shadow_site_selectors = [NSMutableArray array];
        g_shadow_present_site = -1;
        for (NSString *line in [text(g_shadow_hooks_record) componentsSeparatedByString:@"\n"]) {
            if (line.length == 0) continue;
            NSString *selector = [[line componentsSeparatedByString:@" "] firstObject];
            if (selector.length == 0) continue;
            if ([selector isEqualToString:@"present"])
                g_shadow_present_site = (int)g_shadow_site_selectors.count;
            [g_shadow_site_selectors addObject:selector];
        }
        if (g_acquisition == nullptr && !g_finished)
            begin_transaction(nullptr, @"shadow_start");
        Transaction *tx = g_acquisition.load();
        if (tx != nullptr && tx->failure == nil) {
            tx->report[@"shadow_hooks"] = text(g_shadow_hooks_record);
            if (!g_scenario.active() && !g_scenario.open(tx->directory))
                shadow_mark_incomplete(tx, @"shadow_scenario_unrecorded");
            ok = 0;
        } else if (tx != nullptr) {
            close_transaction();
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
    return ok;
}

static uint64_t shadow_active_invocation() {
    return g_shadow_active_depth > 0
        ? g_shadow_active_frames[g_shadow_active_depth - 1].invocation : 0;
}

static int shadow_site_for_invocation(uint64_t invocation) {
    if (invocation == 0) return -1;
    const NSUInteger prefix = g_shadow_invocations.count + g_shadow_compacted;
    NSDictionary *record = nil;
    if (invocation <= prefix) {
        record = shadow_sequence_record(invocation);
    } else if (g_shadow_post_issue_invocations != nil &&
               invocation > prefix) {
        const NSUInteger index = (NSUInteger)(invocation - prefix - 1);
        if (index < g_shadow_post_issue_invocations.count)
            record = g_shadow_post_issue_invocations[index];
    }
    return [record isKindOfClass:NSDictionary.class]
        ? [record[@"site"] intValue] : -1;
}

static BOOL shadow_parent_owns_child(NSString *parent, NSString *child) {
    if (parent == nil || child == nil) return NO;
#define EU4_GL_SHADOW_DELEGATED_MATCH(parent_selector, child_selector) \
    if ([parent isEqualToString:@#parent_selector] && \
        [child isEqualToString:@#child_selector]) return YES;
    EU4_GL_SHADOW_DELEGATED_CHILDREN(EU4_GL_SHADOW_DELEGATED_MATCH)
#undef EU4_GL_SHADOW_DELEGATED_MATCH
    return NO;
}

static int shadow_entered_impl(int site, uint64_t *invocation,
                               uint64_t thread, uint64_t caller,
                               int nested, uint64_t parent) {
    int admitted = 0;
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        Transaction *active = g_acquisition.load();
        if (active != nullptr && invocation != nullptr &&
            !(parent == 0 && (g_shadow_duration_reached || g_shadow_close_pending))) {
            admitted = 1;
            if (active->context == nullptr) {
                CGLContextObj current = CGLGetCurrentContext();
                if (current != nullptr) {
                    shadow_adopt_transaction_context(*active, current, thread);
                }
            }
            NSString *selector = shadow_site_selector(site);
            if (selector == nil) {
                shadow_mark_incomplete(active, @"shadow_site_id_unavailable");
                selector = @"unknown";
            }
            const bool delegated = nested &&
                shadow_parent_owns_child(
                    selector != nil ? shadow_site_selector(
                        shadow_site_for_invocation(parent)) : nil,
                    selector);
            if (nested && !delegated)
                shadow_mark_incomplete(active, @"undelegated_nested_shadow_call");
            const char *selector_text = selector.UTF8String;
            const NSUInteger expected = g_shadow_invocations.count + g_shadow_compacted +
                (g_shadow_issue_set ? g_shadow_post_issue_invocations.count : 0) + 1;
            *invocation = expected;
            if (parent == 0) active->forwarding = true;
            if (parent == 0 && !g_shadow_issue_set) {
                const uint64_t call[2] = {expected, static_cast<uint64_t>(site)};
                CC_SHA256_Update(&g_shadow_top_level, call, sizeof call);
            }
            if (g_shadow_active_depth < 64) {
                ShadowActiveFrame &frame = g_shadow_active_frames[g_shadow_active_depth];
                frame.invocation = *invocation;
                frame.thread = thread;
                shadow_copy_string(frame.selector, sizeof frame.selector, selector_text);
                ++g_shadow_active_depth;
            } else {
                shadow_mark_incomplete(active, @"shadow_active_depth_overflow");
            }
            bool present_unavailable = false;
            if (!nested && site == g_shadow_present_site) {
                if (g_shadow_present_active) {
                    ++g_shadow_missing;
                    shadow_mark_incomplete(active, @"shadow_presentation_ambiguous");
                    present_unavailable = true;
                } else {
                    g_shadow_present_active = true;
                    g_shadow_present_observed = false;
                    g_shadow_present_invocation = *invocation;
                    g_shadow_present_thread = thread;
                    g_shadow_present_context = CGLGetCurrentContext();
                    if (g_shadow_present_context == nullptr ||
                        g_shadow_present_context == g_shadow_context) {
                        ++g_shadow_missing;
                        shadow_mark_incomplete(active, @"shadow_presentation_context_unavailable");
                        g_shadow_present_active = false;
                        present_unavailable = true;
                    }
                }
            }
            NSMutableDictionary *record = shadow_invocation_record(
                site, thread, caller, parent);
            record[@"id"] = @(expected);
            record[@"disposition"] = nested
                ? (delegated ? @"delegated" : @"undelegated")
                : @"independent";
            if (nested && delegated) {
                record[@"parent_owned"] = @YES;
                record[@"delegated"] = @YES;
            }
            NSMutableArray *target = g_shadow_issue_set
                ? g_shadow_post_issue_invocations : g_shadow_invocations;
            if (target == nil) target = [NSMutableArray array];
            if (target.count >= kShadowInvocationBound) {
                g_shadow_invocation_overflow = true;
                shadow_mark_incomplete(active, @"shadow_invocation_overflow");
            } else {
                if (!g_shadow_issue_set) record[@"outcome"] = @"pending";
                [target addObject:record];
                if (!g_shadow_issue_set && g_shadow_invocations == nil)
                    g_shadow_invocations = target;
                if (g_shadow_issue_set && g_shadow_post_issue_invocations == nil)
                    g_shadow_post_issue_invocations = target;
                if (present_unavailable && !g_shadow_issue_set)
                    record[@"comparison"] = @"missing";
            }
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
    return admitted;
}

extern "C" __attribute__((visibility("default")))
int eu4_gl_capture_shadow_entered(int site, uint64_t *invocation,
                                  uint64_t thread, uint64_t caller,
                                  int nested, uint64_t parent) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return 0;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return 0;
    return shadow_entered_impl(site, invocation, thread, caller, nested, parent);
}

// Drop retained rows that belong to folded invocations and renumber the rest.
static void shadow_drop_rows(NSMutableArray *rows, NSString *order,
                             NSSet<NSNumber *> *folded, NSUInteger *bytes) {
    NSMutableArray *kept = [NSMutableArray array];
    for (NSDictionary *row in rows) {
        if ([folded containsObject:row[@"invocation"]]) {
            if (bytes != nullptr)
                *bytes -= [NSJSONSerialization dataWithJSONObject:row options:0
                                                            error:NULL].length + 1;
            continue;
        }
        NSMutableDictionary *next = [row mutableCopy];
        next[order] = @(kept.count);
        [kept addObject:next];
    }
    [rows setArray:kept];
}

// Folding discards rows, so whatever the reader would reject on them is decided
// here first: a row made for a call outside the engine context or on a startup
// path, an original effect the candidate did not repeat, and a top-level call
// without a caller.
static NSString *shadow_frame_problem(Transaction &tx) {
    NSString *engine = [NSString stringWithFormat:@"%p", tx.context];
    NSMutableSet<NSNumber *> *dispatched = [NSMutableSet set];
    for (NSDictionary *record in g_shadow_invocations) {
        if ([record[@"parent"] unsignedLongLongValue] != 0) continue;
        if ([record[@"caller_rva"] isEqual:@"0x0"]) return @"shadow_call_without_caller";
        [dispatched addObject:record[@"id"]];
    }
    for (NSArray *rows in @[tx.submissions, tx.lifecycle, tx.shadow_effects])
        for (NSDictionary *row in rows) {
            if ([row[@"invocation"] unsignedLongLongValue] == 0 ||
                [row[@"role"] isEqual:@"G"])
                continue;
            if (![row[@"context"] isEqual:engine] || row[@"startup_path"] != nil)
                return @"shadow_row_outside_engine_context";
        }
    for (NSDictionary *effect in tx.shadow_effects) {
        if (![effect[@"role"] isEqual:@"O"] ||
            ![dispatched containsObject:effect[@"invocation"]])
            continue;
        bool repeated = false;
        for (NSDictionary *other in tx.shadow_effects)
            if ([other[@"role"] isEqual:@"G"] &&
                [other[@"invocation"] isEqual:effect[@"invocation"]] &&
                [other[@"kind"] isEqual:effect[@"kind"]] &&
                [other[@"occurrence"] isEqual:effect[@"occurrence"]]) {
                repeated = true;
                break;
            }
        if (!repeated) return @"shadow_effect_missing";
    }
    return nil;
}

// A clean matched frame keeps its presentation record; every other record
// becomes a per-site counter, with its GL rows. Anything unclean keeps the
// complete records.
static void shadow_compact(Transaction &tx) {
    NSMutableArray *kept = [NSMutableArray array];
    for (NSDictionary *record in g_shadow_invocations) {
        const bool nested = [record[@"parent"] unsignedLongLongValue] != 0;
        const bool present = [record[@"site"] intValue] == g_shadow_present_site;
        if (![record[@"outcome"] isEqual:nested ? @"nested" : @"dispatched"] ||
            (present && ![record[@"comparison"] isEqual:@"matched"]))
            return;
    }
    NSString *problem = shadow_frame_problem(tx);
    if (problem != nil) {
        shadow_mark_incomplete(&tx, problem);
        return;
    }
    NSMutableSet<NSNumber *> *folded = [NSMutableSet set];
    for (NSMutableDictionary *record in g_shadow_invocations) {
        if ([record[@"site"] intValue] == g_shadow_present_site) {
            [kept addObject:record];
            continue;
        }
        NSMutableDictionary *site = g_shadow_compacted_sites[record[@"site"]];
        if (site == nil) {
            site = [@{@"site": record[@"site"], @"reached": @0, @"nested": @0,
                      @"first_invocation": record[@"id"],
                      @"first_thread": record[@"thread"],
                      @"first_caller_rva": record[@"caller_rva"],
                      @"first_parent": record[@"parent"]} mutableCopy];
            g_shadow_compacted_sites[record[@"site"]] = site;
        }
        site[@"reached"] = @([site[@"reached"] unsignedLongLongValue] + 1);
        if ([record[@"parent"] unsignedLongLongValue] != 0)
            site[@"nested"] = @([site[@"nested"] unsignedLongLongValue] + 1);
        [folded addObject:record[@"id"]];
    }
    if (folded.count == 0) return;
    g_shadow_compacted += folded.count;
    [g_shadow_invocations setArray:kept];
    // Lifecycle rows name their position among the submissions; move it with them.
    NSMutableArray<NSNumber *> *position = [NSMutableArray arrayWithObject:@0];
    for (NSDictionary *row in tx.submissions)
        [position addObject:@(position.lastObject.unsignedIntegerValue +
            ([folded containsObject:row[@"invocation"]] ? 0 : 1))];
    for (NSUInteger i = 0; i < tx.lifecycle.count; ++i) {
        NSMutableDictionary *row = [tx.lifecycle[i] mutableCopy];
        row[@"before_submission"] =
            position[[row[@"before_submission"] unsignedIntegerValue]];
        tx.lifecycle[i] = row;
    }
    shadow_drop_rows(tx.lifecycle, @"order", folded, &tx.metadata_bytes);
    shadow_drop_rows(tx.submissions, @"sequence", folded, &tx.metadata_bytes);
    shadow_drop_rows(tx.shadow_effects, @"order", folded, nullptr);
}

static void shadow_left_impl(const char *selector, uint64_t invocation) {
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        if (g_shadow_active_depth > 0 &&
            g_shadow_active_frames[g_shadow_active_depth - 1].invocation == invocation)
            --g_shadow_active_depth;
        if (selector != nullptr && strcmp(selector, "present") == 0 &&
            g_shadow_present_active && g_shadow_present_invocation == invocation) {
            if (!g_shadow_present_observed) {
                ++g_shadow_missing;
                shadow_mark_incomplete(g_acquisition.load(),
                                       @"shadow_presentation_missing");
                shadow_set_present_comparison(invocation, @"missing");
            }
            g_shadow_present_active = false;
            g_shadow_present_observed = false;
            Transaction *tx = g_acquisition.load();
            if (g_shadow_active_depth == 0 && tx != nullptr && !tx->failure &&
                !g_shadow_issue_set)
                shadow_compact(*tx);
        }
        if (g_shadow_active_depth == 0) {
            Transaction *tx = g_acquisition.load();
            if (tx != nullptr) {
                tx->forwarding = false;
                if (g_shadow_close_pending) {
                    g_shadow_close_pending = false;
                    close_transaction();
                }
            }
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_left(const char *selector, uint64_t invocation) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return;
    shadow_left_impl(selector, invocation);
}

static void shadow_outcome_impl(uint64_t invocation, int outcome) {
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        NSMutableDictionary *record = shadow_sequence_record(invocation);
        if (record != nil && record[@"outcome"] != nil)
            record[@"outcome"] = text(shadow_outcome_text(outcome));
        pthread_mutex_unlock(&g_transaction_lock);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_outcome(uint64_t invocation, int outcome) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return;
    shadow_outcome_impl(invocation, outcome);
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_issue(const char *kind, const char *selector,
                                 uint32_t entry_rva, uint64_t invocation,
                                 uint64_t parent, uint64_t thread, uint64_t caller,
                                 const char *reason, const char *detail) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return;
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        const char *issue_kind = kind != nullptr ? kind : "";
        const bool restoration = strcmp(issue_kind, "restoration_failure") == 0;
        const bool isolation = strcmp(issue_kind, "isolation_failure") == 0;
        const bool uncertain = strcmp(issue_kind, "unsupported_dependency") == 0;
        const bool terminal = restoration || isolation || uncertain;
        if (!g_shadow_issue_set) {
            shadow_record_issue(kind, selector, entry_rva, invocation, parent, thread,
                                caller, reason, detail);
            Transaction *tx = g_acquisition.load();
            if (tx != nullptr && strcmp(g_shadow_issue_selector, "present") == 0 &&
                g_shadow_present_active && g_shadow_present_observed &&
                g_shadow_last_present_invocation == g_shadow_present_invocation) {
                shadow_write_issue_frame(*tx);
            }
        }
        if (terminal) {
            Transaction *tx = g_acquisition.load();
            if (tx != nullptr) {
                if (restoration) {
                    if (!tx->failure) {
                        tx->failure = @"shadow_restoration_failure";
                        tx->status = @"failed";
                    }
                    tx->report[@"shadow_restoration_failure"] =
                        text(reason != nullptr ? reason : "context restoration failed");
                } else if (isolation) {
                    if (!tx->failure) {
                        tx->failure = @"shadow_isolation_failure";
                        tx->status = @"failed";
                    }
                    tx->report[@"shadow_isolation_failure"] =
                        text(reason != nullptr ? reason : "shadow isolation failed");
                } else {
                    shadow_mark_incomplete(tx, @"shadow_unsupported_dependency");
                    tx->report[@"shadow_unsupported_dependency"] =
                        text(reason != nullptr ? reason : "unsupported shadow dependency");
                }
                close_transaction();
            }
        } else if (g_shadow_issue_frame_seen &&
                   strcmp(g_shadow_issue_selector, "present") == 0) {
            // Keep the transaction open until the active invocation settles so
            // its dispatch outcome is retained before publication.
            shadow_request_close(g_acquisition.load());
        }
        pthread_mutex_unlock(&g_transaction_lock);
    }
}

extern "C" __attribute__((visibility("default")))
int eu4_gl_capture_shadow_presented(const void *g_pixels, size_t g_size,
                                    uint32_t width, uint32_t height,
                                    const char *digest, uint64_t invocation,
                                    char *o_digest, size_t o_digest_size,
                                    uint32_t *o_width, uint32_t *o_height) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return -1;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return -1;
    int result = -1;
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        if (g_shadow_last_valid && !g_shadow_last_consumed &&
            invocation != 0 && g_shadow_last_present_invocation == invocation) {
            if (o_digest != nullptr && o_digest_size > 0)
                snprintf(o_digest, o_digest_size, "%s", g_shadow_last_digest);
            if (o_width != nullptr) *o_width = (uint32_t)g_shadow_last_width;
            if (o_height != nullptr) *o_height = (uint32_t)g_shadow_last_height;
            g_shadow_last_consumed = true;
            if (digest != nullptr)
                snprintf(g_shadow_last_g_digest, sizeof g_shadow_last_g_digest,
                         "%s", digest);
            if (g_shadow_last_width == (int32_t)width &&
                g_shadow_last_height == (int32_t)height &&
                digest != nullptr && strcmp(g_shadow_last_digest, digest) == 0) {
                g_shadow_last_g_frame = nil;
                result = 0;
            } else {
                if (g_pixels != nullptr && g_size ==
                    (size_t)width * (size_t)height * 4u) {
                    g_shadow_last_g_frame = [NSData dataWithBytes:g_pixels length:g_size];
                    g_shadow_last_g_width = width;
                    g_shadow_last_g_height = height;
                    if (digest != nullptr)
                        snprintf(g_shadow_last_g_digest, sizeof g_shadow_last_g_digest,
                                 "%s", digest);
                }
                result = 1;
            }
        } else {
            ++g_shadow_missing;
            result = -1;
        }
        if (result == 0)
            shadow_set_present_comparison(invocation, @"matched");
        else if (result == 1)
            shadow_set_present_comparison(invocation, @"mismatched");
        else
            shadow_set_present_comparison(invocation, @"missing");
        pthread_mutex_unlock(&g_transaction_lock);
    }
    return result;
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

static void shadow_copy_string(char *dest, size_t size, const char *source) {
    if (size == 0) return;
    size_t used = 0;
    if (source != nullptr)
        while (used + 1 < size && source[used] != '\0') {
            dest[used] = source[used];
            ++used;
        }
    dest[used] = '\0';
}

static uint64_t shadow_retained_bytes(const Transaction &tx) {
    uint64_t retained = 0;
    for (NSDictionary *artifact in tx.artifacts) {
        NSNumber *bytes = artifact[@"bytes"];
        if ([bytes isKindOfClass:NSNumber.class]) retained += bytes.unsignedLongLongValue;
    }
    return retained;
}

// Keeps the replay scenario of a run that found an issue; a clean or
// unreplayable one is removed.
static void shadow_settle_scenario(Transaction &tx) {
    if (!g_scenario.active()) return;
    const uint64_t bytes = g_scenario.bytes();
    std::fprintf(stderr, "eu4_gl_capture: %s\n", g_scenario.summary().c_str());
    char digest[65] = {};
    const bool written = g_scenario.finish(digest);
    if (written && g_shadow_issue_set) {
        [tx.artifacts addObject:@{@"path": @EU4_SCENARIO_FILE, @"bytes": @(bytes),
                                  @"sha256": text(digest)}];
    } else {
        unlinkat(tx.directory, EU4_SCENARIO_FILE, 0);
        // The last batches may pass the limit after the last append.
        if (g_shadow_issue_set)
            shadow_mark_incomplete(&tx, g_scenario.over_limit()
                ? @"shadow_scenario_byte_limit" : @"shadow_scenario_unrecorded");
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_gl_capture_shadow_record(int tag, const uint64_t *words, size_t count,
                                  const void *payload, size_t size) {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    pthread_once(&g_once, initialise);
    if (!g_config.gl_shadow) return;
    pthread_mutex_lock(&g_transaction_lock);
    Transaction *tx = g_acquisition.load();
    if (tx != nullptr && g_scenario.active()) {
        // The issue frames and the receipt still have to fit afterwards.
        const uint64_t reserved = kShadowReceiptReserve +
            2 * static_cast<uint64_t>(g_shadow_last_frame.length);
        const uint64_t limit = g_config.max_bytes > reserved
            ? g_config.max_bytes - reserved : 0;
        if (!g_scenario.append(tag, words, count, payload, size, limit)) {
            @autoreleasepool {
                shadow_mark_incomplete(tx, g_scenario.over_limit()
                    ? @"shadow_scenario_byte_limit" : @"shadow_scenario_unrecorded");
            }
            std::fprintf(stderr, "eu4_gl_capture: %s\n", g_scenario.summary().c_str());
            char digest[65];
            g_scenario.finish(digest);
            unlinkat(tx->directory, EU4_SCENARIO_FILE, 0);
        }
    }
    pthread_mutex_unlock(&g_transaction_lock);
}

static void shadow_write_issue_frame(Transaction &tx) {
    if (g_shadow_issue_frame_seen || !g_shadow_last_valid || g_shadow_last_frame == nil) return;
    const uint64_t retained = shadow_retained_bytes(tx) + g_scenario.bytes();
    const size_t candidate_size = g_shadow_last_g_frame.length;
    if (retained + g_shadow_last_frame.length + candidate_size +
            kShadowReceiptReserve > g_config.max_bytes) {
        tx.failure = @"byte_limit";
        tx.status = @"incomplete";
        return;
    }
    if (!write_exclusive(tx.directory, -1, @"frame-0-pre.bgra", g_shadow_last_frame,
                         tx.artifacts)) {
        tx.failure = @"payload_write_failed";
        tx.status = @"failed";
        return;
    }
    if (g_shadow_last_g_frame != nil &&
        g_shadow_last_g_width == g_shadow_last_width &&
        g_shadow_last_g_height == g_shadow_last_height) {
        if (!write_exclusive(tx.directory, -1, @"frame-0-g.bgra", g_shadow_last_g_frame,
                             tx.artifacts)) {
            tx.failure = @"payload_write_failed";
            tx.status = @"failed";
            return;
        }
        snprintf(g_shadow_issue_frame_g_sha, sizeof g_shadow_issue_frame_g_sha, "%s",
                 g_shadow_last_g_digest);
    }
    g_shadow_issue_frame_seen = true;
    g_shadow_issue_frame_invocation = g_shadow_last_present_invocation;
    snprintf(g_shadow_issue_frame_sha, sizeof g_shadow_issue_frame_sha, "%s",
             g_shadow_last_digest);
    g_shadow_issue_frame_width = g_shadow_last_width;
    g_shadow_issue_frame_height = g_shadow_last_height;
}

static NSArray *shadow_invocation_copy(NSArray *source) {
    NSMutableArray *copies = [NSMutableArray array];
    if (source != nil)
        for (NSDictionary *record in source)
            if ([record isKindOfClass:NSDictionary.class]) [copies addObject:[record copy]];
    return copies;
}

static NSDictionary *shadow_report(const Transaction &tx) {
    NSMutableDictionary *report = [NSMutableDictionary dictionary];
    report[@"installed"] = text(g_shadow_hooks_record);
    report[@"engine_context"] = tx.context != nullptr
        ? [NSString stringWithFormat:@"%p", tx.context] : @"";
    report[@"invocations"] = shadow_invocation_copy(g_shadow_invocations);
    if (tx.shadow_effects.count > 0)
        report[@"effects"] = [tx.shadow_effects copy];
    report[@"invocation_truncated"] = @(g_shadow_invocation_overflow ? YES : NO);
    if (g_shadow_compacted > 0)
        report[@"compacted"] = @{@"count": @(g_shadow_compacted),
                                 @"sites": g_shadow_compacted_sites.allValues};
    if (g_shadow_post_issue_invocations.count > 0)
        report[@"post_issue"] = shadow_invocation_copy(g_shadow_post_issue_invocations);
    if (g_shadow_issue_set) {
        CC_SHA256_CTX calls = g_shadow_top_level;
        unsigned char digest[CC_SHA256_DIGEST_LENGTH];
        CC_SHA256_Final(digest, &calls);
        char hex[65];
        eu4_sha256_hex(digest, hex);
        report[@"top_level_sha256"] = text(hex);
        report[@"issue"] = @{
            @"kind": text(g_shadow_issue_kind),
            @"selector": text(g_shadow_issue_selector),
            @"entry_rva": [NSString stringWithFormat:@"0x%x", g_shadow_issue_entry],
            @"invocation": @(g_shadow_issue_invocation),
            @"parent": @(g_shadow_issue_parent),
            @"thread": @(g_shadow_issue_thread),
            @"detail": text(g_shadow_issue_detail),
            @"caller_rva": [NSString stringWithFormat:@"0x%llx",
                            (unsigned long long)g_shadow_issue_caller],
            @"reason": text(g_shadow_issue_reason),
            @"site_presentation": @(g_shadow_issue_presentation),
            @"issue_ms": @(g_shadow_issue_ms),
            @"frame": @(g_shadow_issue_frame_seen ? YES : NO),
        };
    }
    if (g_shadow_issue_frame_seen) {
        NSMutableDictionary *frame = [@{
            @"file": @"frame-0-pre.bgra",
            @"sha256": text(g_shadow_issue_frame_sha),
            @"width": @(g_shadow_issue_frame_width),
            @"height": @(g_shadow_issue_frame_height),
            @"layout": @"BGRA8", @"origin": @"lower_left",
            @"presentation_invocation": @(g_shadow_issue_frame_invocation),
        } mutableCopy];
        if (g_shadow_issue_frame_g_sha[0] != 0) {
            frame[@"candidate_file"] = @"frame-0-g.bgra";
            frame[@"candidate_sha256"] = text(g_shadow_issue_frame_g_sha);
        }
        report[@"frame"] = frame;
    }
    bool clean_prefix = true;
    NSUInteger present_records = 0, matched_presents = 0;
    for (NSDictionary *record in g_shadow_invocations ?: @[]) {
        const char *outcome = [record[@"outcome"] UTF8String];
        const bool nested = [record[@"parent"] unsignedLongLongValue] != 0;
        const bool site_present = [record[@"site"] intValue] == g_shadow_present_site;
        if (site_present) {
            present_records++;
            if ([record[@"comparison"] isEqual:@"matched"]) matched_presents++;
            if (outcome == nullptr || strcmp(outcome, "dispatched") != 0 ||
                ![record[@"comparison"] isEqual:@"matched"])
                clean_prefix = false;
        } else if (nested) {
            if (outcome == nullptr || strcmp(outcome, "nested") != 0)
                clean_prefix = false;
        } else if (outcome == nullptr || strcmp(outcome, "dispatched") != 0) {
            clean_prefix = false;
        }
    }
    NSString *outcome = @"incomplete";
    bool attributed = false;
    if (g_shadow_issue_set) {
        NSMutableDictionary *record = shadow_sequence_record(g_shadow_issue_invocation);
        NSString *issue_outcome = record != nil ? record[@"outcome"] : nil;
        if (strcmp(g_shadow_issue_kind, "missing_producer") == 0)
            attributed = [issue_outcome isEqual:@"missing_producer"];
        else if (strcmp(g_shadow_issue_kind, "missing_implementation") == 0)
            attributed = [issue_outcome isEqual:@"unimplemented"];
        else
            attributed = [issue_outcome isEqual:@"dispatch_failed"];
    }
    const bool discrepancy_kind = g_shadow_issue_set && attributed &&
        (strcmp(g_shadow_issue_kind, "missing_producer") == 0 ||
         strcmp(g_shadow_issue_kind, "missing_implementation") == 0 ||
         strcmp(g_shadow_issue_kind, "cpu_divergence") == 0 ||
         strcmp(g_shadow_issue_kind, "resource_divergence") == 0 ||
         strcmp(g_shadow_issue_kind, "frame_divergence") == 0 ||
         strcmp(g_shadow_issue_kind, "candidate_refusal") == 0);
    if (g_shadow_issue_set && g_shadow_issue_frame_seen && discrepancy_kind)
        outcome = @"discrepancy";
    else if (!g_shadow_issue_set && g_shadow_duration_reached && !tx.failure &&
             !g_shadow_invocation_overflow && clean_prefix &&
             present_records > 0 && matched_presents == present_records &&
             g_shadow_missing == 0) outcome = @"clean_coverage";
    report[@"outcome"] = outcome;
    const uint64_t retained = shadow_retained_bytes(tx);
    report[@"limits"] = [@{
        @"duration_ms": @(g_config.duration_ms),
        @"max_bytes": @(g_config.max_bytes),
        @"elapsed_ms": @(monotonic_ms() - tx.start_ms),
        @"retained_bytes": @(retained),
    } mutableCopy];
    return report;
}

static NSData *shadow_finalize_retained(NSMutableDictionary *report,
                                        uint64_t payload_bytes,
                                        uint64_t max_bytes, bool *fits) {
    uint64_t retained = payload_bytes;
    NSData *data = nil;
    for (int iteration = 0; iteration < 12; ++iteration) {
        report[@"retained_bytes"] = @(retained);
        NSMutableDictionary *shadow = report[@"gl_shadow"];
        NSMutableDictionary *limits = shadow[@"limits"];
        if (limits != nil) limits[@"retained_bytes"] = @(retained);
        data = encode(report);
        if (data == nil) { *fits = false; return nil; }
        const uint64_t total = payload_bytes + data.length;
        if (total == retained) {
            *fits = total <= max_bytes;
            return data;
        }
        retained = total;
    }
    *fits = false;
    return data;
}

static NSData *shadow_minimal_receipt(Transaction &tx, uint64_t payload_bytes,
                                      bool *fits) {
    NSMutableDictionary *full = tx.report;
    NSMutableDictionary *minimal = [NSMutableDictionary dictionary];
    for (NSString *key in @[@"pid", @"thread", @"request_sha256", @"process",
                             @"gl_installation", @"artifacts", @"frame",
                             @"start", @"duration_ms", @"frame_count",
                             @"requested_boundary_reached"]) {
        if (full[key] != nil) minimal[key] = full[key];
    }
    minimal[@"projection"] = @"not_requested";
    minimal[@"status"] = @"incomplete";
    minimal[@"reason"] = @"byte_limit";
    minimal[@"stop"] = @"byte_limit";
    minimal[@"submission_count"] = @0;
    minimal[@"operation_count"] = @0;
    NSMutableDictionary *shadow = [NSMutableDictionary dictionary];
    NSDictionary *full_shadow = full[@"gl_shadow"];
    for (NSString *key in @[@"installed", @"engine_context"]) {
        if (full_shadow[key] != nil) shadow[key] = full_shadow[key];
    }
    shadow[@"outcome"] = @"incomplete";
    shadow[@"receipt_truncated"] = @YES;
    NSMutableDictionary *limits = [full_shadow[@"limits"] mutableCopy] ?:
        [NSMutableDictionary dictionary];
    limits[@"retained_bytes"] = @0;
    shadow[@"limits"] = limits;
    minimal[@"gl_shadow"] = shadow;
    NSData *data = shadow_finalize_retained(minimal, payload_bytes,
                                            g_config.max_bytes, fits);
    if (*fits) return data;
    // Drop the optional payloads before giving up on the incomplete receipt.
    for (NSDictionary *artifact in tx.artifacts) {
        NSString *path = artifact[@"path"];
        if ([path isKindOfClass:NSString.class] && tx.directory >= 0)
            unlinkat(tx.directory, path.UTF8String, 0);
    }
    [minimal removeObjectForKey:@"artifacts"];
    [minimal removeObjectForKey:@"frame"];
    return shadow_finalize_retained(minimal, 0, g_config.max_bytes, fits);
}

static void finish(Transaction &tx) {
    tx.report[@"duration_ms"] = @(monotonic_ms() - tx.start_ms);
    if (!tx.failure && !g_config.gl_shadow &&
        monotonic_ms() - tx.start_ms >= g_config.duration_ms) {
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
    bool observed = g_config.gl_shadow
        ? (g_shadow_issue_set ? g_shadow_issue_frame_seen
                              : (g_shadow_duration_reached && !tx.failure &&
                                 g_shadow_missing == 0))
        : g_config.transfer ? tx.images[@"destination-post.bgra"] != nil :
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
    if (g_config.gl_shadow) {
        shadow_settle_scenario(tx);
        tx.report[@"gl_shadow"] = shadow_report(tx);
    }
    uint64_t retained_bytes = tx.acquisition.bytes +
        (manifest ? manifest.length + observations.length : 0);
    if (g_config.gl_shadow) retained_bytes = shadow_retained_bytes(tx);
    tx.report[@"retained_bytes"] = @(retained_bytes);
    tx.report[@"frame_count"] = @(tx.frames);
    tx.report[@"requested_boundary_reached"] = @(observed);
    tx.report[@"projection"] = g_config.gl_shadow ? @"not_requested" :
        !manifest || !ok ? @"unavailable" : tx.failure ? @"prefix" : @"complete";
    tx.report[@"artifacts"] = tx.artifacts;
    tx.report[@"submissions"] = tx.submissions;
    tx.report[@"lifecycle"] = tx.lifecycle;
    tx.report[@"submission_count"] = @(tx.submissions.count);
    tx.report[@"operation_count"] = @(tx.acquisition.operations.count);
    tx.report[@"status"] = tx.failure ? tx.status : @"complete";
    tx.report[@"reason"] = tx.failure ?: @"";
    tx.report[@"stop"] = g_config.gl_shadow
        ? (g_shadow_issue_set ? @"shadow_issue" : @"shadow_duration")
        : tx.failure ?: (g_config.transfer ? @"transfer_index" : g_config.frames ? @"frame_count" : @"submission_count");
    if (tx.directory >= 0) {
        NSData *data = nil;
        if (g_config.gl_shadow) {
            bool fits = false;
            const uint64_t payload_bytes = shadow_retained_bytes(tx);
            data = shadow_finalize_retained(tx.report, payload_bytes,
                                            g_config.max_bytes, &fits);
            if (!fits) {
                data = shadow_minimal_receipt(tx, payload_bytes, &fits);
                if (!fits) data = nil;
            }
        } else {
            data = encode(tx.report);
        }
        if (data) write_exclusive(tx.directory, -1, @"observation.json", data, nil);
        close(tx.directory);
    }
}

static void close_transaction() {
    finish(*g_acquisition.load());
    delete g_acquisition.load();
    g_acquisition = nullptr;
    g_shadow_close_pending = false;
    g_finished = true;
}

static void acquisition_deadline(void *) {
    pthread_mutex_lock(&g_transaction_lock);
    @autoreleasepool {
        if (g_acquisition) {
            Transaction &tx = *g_acquisition.load();
            if (g_config.gl_shadow) {
                if (!g_shadow_issue_set) {
                    g_shadow_duration_reached = true;
                    shadow_request_close(&tx);
                } else if (!g_shadow_issue_frame_seen) {
                    if (!tx.failure) {
                        tx.failure = @"shadow_issue_frame_missing";
                        tx.status = @"incomplete";
                    }
                    shadow_request_close(&tx);
                }
            } else {
                if (!tx.failure) {
                    tx.failure = @"duration_limit";
                    tx.status = @"incomplete";
                }
                if (!tx.forwarding) close_transaction();
            }
        }
    }
    pthread_mutex_unlock(&g_transaction_lock);
}

static void begin_transaction(void *caller, NSString *boundary) {
    g_acquisition = new Transaction{};
    start(*g_acquisition.load(), caller);
    g_acquisition.load()->report[@"start"] = boundary;
    // dispatch_after may fire a tenth of the interval late.
    static dispatch_source_t deadline;
    deadline = dispatch_source_create(DISPATCH_SOURCE_TYPE_TIMER, 0, DISPATCH_TIMER_STRICT,
                                      dispatch_get_global_queue(QOS_CLASS_USER_INITIATED, 0));
    dispatch_source_set_timer(deadline, dispatch_time(DISPATCH_TIME_NOW,
        (int64_t)g_config.duration_ms * NSEC_PER_MSEC), DISPATCH_TIME_FOREVER, 0);
    dispatch_source_set_event_handler_f(deadline, acquisition_deadline);
    dispatch_resume(deadline);
}

/* Only the documented Cocoa message is used as a presentation boundary.
 * Match the SDL context to the actual current CGL context before reading. */
using ContextMethod = void (*)(NSOpenGLContext *, SEL);
static ContextMethod g_flush;
static ContextMethod g_current;

static void observe_present(NSOpenGLContext *context, SEL selector) {
    if (g_recursing) {
        g_flush(context, selector);
        return;
    }
    g_recursing = 1;
    pthread_once(&g_once, initialise);
    @autoreleasepool {
        pthread_mutex_lock(&g_transaction_lock);
        uint64_t thread = 0;
        pthread_threadid_np(NULL, &thread);
        bool current = context.CGLContextObj && context.CGLContextObj == CGLGetCurrentContext();
        if (g_config.gl_shadow) {
            if (g_shadow_context != nullptr &&
                context.CGLContextObj == g_shadow_context) {
                // G's private drawable mirrors the presentation transition but
                // is not an original engine presentation.
                pthread_mutex_unlock(&g_transaction_lock);
                g_flush(context, selector);
                g_recursing = 0;
                return;
            }
            Transaction *tx = g_acquisition.load();
            bool close = false;
            if (tx != nullptr && g_shadow_present_active) {
                const bool matching = current && context.CGLContextObj &&
                    context.CGLContextObj == g_shadow_present_context &&
                    CGLGetCurrentContext() == g_shadow_present_context &&
                    g_shadow_present_context != g_shadow_context &&
                    thread == g_shadow_present_thread;
                if (g_shadow_present_observed) {
                    ++g_shadow_missing;
                    shadow_mark_incomplete(tx, @"shadow_presentation_ambiguous");
                    close = true;
                } else if (!matching) {
                    ++g_shadow_missing;
                    shadow_mark_incomplete(tx, @"shadow_presentation_correspondence");
                    close = true;
                } else {
                    Eu4GlObservation observation = {};
                    observation.scope = EU4_GL_SCOPE_CAPTURE;
                    observation.drawable_image = true;
                    collect_surface_witness(context, &observation.surface);
                    char reason[512] = {};
                    Eu4Status status = eu4_gl_observe_present(&observation, reason,
                                                              sizeof reason);
                    const Eu4GlContinuity &witness = observation.continuity[0];
                    const bool valid = status == EU4_OK && observation.image[0] &&
                        observation.image_bytes[0] > 0 && observation.continuity_present[0] &&
                        witness.context == g_shadow_present_context &&
                        witness.draw_framebuffer == 0 && witness.width > 0 &&
                        witness.height > 0;
                    if (valid) {
                        char digest[65] = {};
                        if (eu4_sha256_bytes(observation.image[0],
                                             observation.image_bytes[0], digest)) {
                            g_shadow_last_frame = [NSData dataWithBytes:observation.image[0]
                                                               length:observation.image_bytes[0]];
                            snprintf(g_shadow_last_digest, sizeof g_shadow_last_digest,
                                     "%s", digest);
                            g_shadow_last_width = witness.width;
                            g_shadow_last_height = witness.height;
                            g_shadow_last_valid = true;
                            g_shadow_last_consumed = false;
                            g_shadow_last_g_frame = nil;
                            g_shadow_last_present_invocation = g_shadow_present_invocation;
                            g_shadow_present_observed = true;
                            ++g_shadow_presentation_count;
                            if (g_shadow_issue_set && !g_shadow_issue_frame_seen &&
                                strcmp(g_shadow_issue_selector, "present") != 0) {
                                shadow_write_issue_frame(*tx);
                                close = g_shadow_issue_frame_seen;
                            }
                        } else {
                            g_shadow_last_valid = false;
                            ++g_shadow_missing;
                            shadow_mark_incomplete(tx, @"shadow_presentation_unobserved");
                            close = true;
                        }
                    } else {
                        g_shadow_last_valid = false;
                        ++g_shadow_missing;
                        shadow_mark_incomplete(tx, @"shadow_presentation_unobserved");
                        if (g_shadow_issue_set && !g_shadow_issue_frame_seen)
                            tx->report[@"shadow_issue_frame_missing"] =
                                text(reason[0] ? reason : "presentation_unobserved");
                        close = true;
                    }
                    eu4_gl_observation_release(&observation);
                }
            }
            pthread_mutex_unlock(&g_transaction_lock);
            g_flush(context, selector);
            pthread_mutex_lock(&g_transaction_lock);
            if (close && g_acquisition.load() == tx) shadow_request_close(tx);
            pthread_mutex_unlock(&g_transaction_lock);
            g_recursing = 0;
            return;
        }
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
static void shadow_adopt_transaction_context(Transaction &tx, CGLContextObj current,
                                             uint64_t thread) {
    if (!g_config.gl_shadow || tx.context != nullptr || current == nullptr) return;
    tx.context = current;
    tx.share_group = CGLGetShareGroup(current);
    tx.thread = thread;
    tx.report[@"thread"] = @(thread);
    tx.report[@"context"] = [NSString stringWithFormat:@"%p", current];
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

#ifndef EU4_LIVE_TESTING
__attribute__((constructor)) static void install_cocoa_observation() {
    if (!getenv("EU4_GL_CAPTURE_REQUEST")) return;
    Class context = objc_getClass("NSOpenGLContext");
    Method flush = class_getInstanceMethod(context, @selector(flushBuffer));
    Method current = class_getInstanceMethod(context, @selector(makeCurrentContext));
    if (flush) g_flush = (ContextMethod)method_setImplementation(flush, (IMP)observe_present);
    if (current) g_current = (ContextMethod)method_setImplementation(current, (IMP)observe_activation);
}
#endif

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

/* Documented pre-engine startup work that is independent of the engine frame:
 * SDL's splash GL renderer path and the _GfxGetGraphicsSettings probe. Pinned
 * function ranges come from the admitted executable and the _GfxPresent dossier. */
struct ShadowStartupPath {
    uint64_t first;
    uint64_t last;
    const char *name;
};
#define EU4_GL_SHADOW_STARTUP_ROW(first, last, name) {first, last, name},
static const ShadowStartupPath kShadowStartupPaths[] = {
    EU4_GL_SHADOW_STARTUP_PATHS(EU4_GL_SHADOW_STARTUP_ROW)
};
#undef EU4_GL_SHADOW_STARTUP_ROW

static NSString *shadow_independent_startup_path(Transaction *tx, uint64_t caller_rva,
                                                 CGLContextObj current, void *caller) {
    if (tx == nullptr || g_shadow_issue_set || current == nullptr)
        return nil;
    if (tx->context != nullptr && current == (CGLContextObj)tx->context) return nil;
    for (const ShadowStartupPath &path : kShadowStartupPaths)
        if (caller_rva >= path.first && caller_rva < path.last)
            return text(path.name);
    if (caller_rva == 0 && caller != nullptr) {
        Dl_info info = {};
        if (dladdr(caller, &info) != 0 && info.dli_fname != nullptr &&
            strstr(info.dli_fname, "AppKit.framework") != nullptr)
            return @EU4_GL_SHADOW_APPKIT_STARTUP;
    }
    return nil;
}

static bool shadow_effect_known_attachment(void *, const Eu4GlContinuity *) {
    return true;
}

static bool shadow_effect_reuse_texture(void *, uint32_t, uint32_t, int32_t, int32_t,
                                        uint32_t) {
    return true;
}

static NSDictionary *shadow_effect_target(const Eu4GlContinuity &w) {
    return @{
        @"default_drawable": @(w.draw_framebuffer == 0),
        @"draw_buffer": @(w.draw_buffer),
        @"attachment_type": @(w.attachment_type),
        @"attachment_level": @(w.attachment_level),
        @"format": @(w.internal_format),
        @"width": @(w.width),
        @"height": @(w.height),
        @"samples": @(w.samples),
        @"color_bits": @[@(w.color_bits[0]), @(w.color_bits[1]),
                         @(w.color_bits[2]), @(w.color_bits[3])],
        @"depth_type": @(w.depth_type),
        @"depth_format": @(w.depth_format),
        @"depth_bits": @(w.depth_bits),
        @"stencil_type": @(w.stencil_type),
        @"stencil_format": @(w.stencil_format),
        @"stencil_bits": @(w.stencil_bits),
        @"framebuffer_status": @(w.framebuffer_status),
    };
}

static BOOL shadow_effect_equal(NSDictionary *expected, NSDictionary *actual,
                                NSString *key) {
    id a = expected[key], b = actual[key];
    if (a == nil || b == nil) return NO;
    NSData *encoded_a = encode(a), *encoded_b = encode(b);
    return encoded_a != nil && encoded_b != nil && [encoded_a isEqualToData:encoded_b];
}

static NSDictionary *shadow_matching_o_effect(Transaction &tx, uint64_t invocation,
                                              NSString *kind, uint64_t occurrence) {
    for (NSDictionary *record in tx.shadow_effects) {
        if (![record[@"role"] isEqual:@"O"]) continue;
        if ([record[@"invocation"] unsignedLongLongValue] != invocation) continue;
        if (![record[@"kind"] isEqual:kind]) continue;
        if ([record[@"occurrence"] unsignedLongLongValue] != occurrence) continue;
        return record;
    }
    return nil;
}

static uint64_t shadow_effect_occurrence(Transaction &tx, NSString *role,
                                         uint64_t invocation, NSString *kind) {
    uint64_t count = 0;
    for (NSDictionary *record in tx.shadow_effects) {
        if (![record[@"role"] isEqual:role]) continue;
        if ([record[@"invocation"] unsignedLongLongValue] != invocation) continue;
        if (![record[@"kind"] isEqual:kind]) continue;
        ++count;
    }
    return count;
}

static bool shadow_capture_effect(Transaction &tx, CaptureSubmissionKind cap_kind,
                                  GLbitfield mask, const TransferArgs *transfer,
                                  uint64_t invocation, uint64_t thread,
                                  CGLContextObj context, NSString *role,
                                  NSString *startup_path = nil,
                                  bool post_issue = false) {
    NSString *kind = nil;
    if (cap_kind == CAP_CLEAR) kind = @"clear";
    else if (cap_kind == CAP_COPY || cap_kind == CAP_COPY_IMAGE ||
             cap_kind == CAP_BLIT) kind = @"transfer";
    if (kind == nil) return true;
    Eu4GlObservation observation = {};
    observation.scope = EU4_GL_SCOPE_CAPTURE;
    observation.skip_pre_image = true;
    observation.skip_post_image = true;
    observation.known_attachment = shadow_effect_known_attachment;
    observation.reuse_texture = shadow_effect_reuse_texture;
    if (!g_shadow_drawable_observed) {
        const bool previous = g_recursing;
        g_recursing = true;
        Eu4GlDrawableSpec drawable = {};
        if (eu4_gl_capture_shadow_drawable(&drawable) == 0) {
            g_shadow_drawable_observation = drawable;
            g_shadow_drawable_observed = true;
        }
        g_recursing = previous;
    }
    if (g_shadow_drawable_observed) {
        observation.drawable_image = true;
        observation.drawable_view_extent[0] = g_shadow_drawable_observation.width;
        observation.drawable_view_extent[1] = g_shadow_drawable_observation.height;
    }
    char reason[512] = {};
    Eu4Status status = EU4_UNSUPPORTED;
    if (cap_kind == CAP_CLEAR) {
        status = eu4_gl_observe_clear(&observation, mask, reason, sizeof reason);
    } else if (cap_kind == CAP_BLIT && transfer != nullptr) {
        status = eu4_gl_observe_blit(&observation,
            transfer->sx0, transfer->sy0, transfer->sx1, transfer->sy1,
            transfer->dx0, transfer->dy0, transfer->dx1, transfer->dy1,
            transfer->mask, transfer->filter, reason, sizeof reason);
    } else if (transfer != nullptr) {
        status = eu4_gl_observe_copy(&observation, transfer->target, transfer->level,
            transfer->dx0, transfer->dy0, transfer->sx0, transfer->sy0,
            transfer->sx1, transfer->sy1, reason, sizeof reason);
    }
    if (status != EU4_OK) {
        tx.failure = @"shadow_effect_observation_failed";
        tx.status = @"incomplete";
        [tx.shadow_effects addObject:@{
            @"role": role, @"kind": kind, @"invocation": @(invocation),
            @"thread": @(thread), @"order": @(tx.shadow_effects.count),
            @"reason": text(reason[0] ? reason : "effect observation refused"),
        }];
        eu4_gl_observation_release(&observation);
        return false;
    }
    NSMutableDictionary *operation = nil;
    NSMutableDictionary *effect = [NSMutableDictionary dictionary];
    if (cap_kind == CAP_CLEAR) {
        const Eu4Clear &clear = observation.operation[0].value.clear;
        operation = [canonical_clear(clear, @"target") mutableCopy];
        effect[@"target"] = shadow_effect_target(observation.continuity[0]);
    } else {
        const Eu4Transfer &xf = observation.operation[0].value.transfer;
        operation = [canonical_transfer(xf, @"source") mutableCopy];
        operation[@"destination_level"] = @(xf.destination_level);
        operation[@"destination_is_texture"] = @(xf.dst_is_texture);
        effect[@"source"] = shadow_effect_target(observation.continuity[0]);
        if (observation.dst_continuity_present[0] || observation.copy_dst_present)
            effect[@"destination"] = shadow_effect_target(observation.dst_continuity[0]);
    }
    const uint64_t occurrence = shadow_effect_occurrence(tx, role, invocation, kind);
    NSMutableDictionary *record = [@{
        @"role": role, @"kind": kind, @"invocation": @(invocation),
        @"thread": @(thread), @"context": context != nullptr
            ? [NSString stringWithFormat:@"%p", context] : @"",
        @"order": @(tx.shadow_effects.count),
        @"occurrence": @(occurrence),
        @"operation": operation,
    } mutableCopy];
    if (startup_path != nil) record[@"startup_path"] = startup_path;
    if (post_issue) record[@"post_issue"] = @YES;
    [record addEntriesFromDictionary:effect];
    if ([role isEqual:@"G"]) {
        NSDictionary *original = shadow_matching_o_effect(tx, invocation, kind, occurrence);
        if (original == nil) {
            record[@"unmatched"] = @YES;
            tx.failure = @"shadow_effect_unmatched";
            tx.status = @"incomplete";
        } else {
            BOOL equal = shadow_effect_equal(original, record, @"operation");
            if ([original[@"target"] isKindOfClass:NSDictionary.class] ||
                [record[@"target"] isKindOfClass:NSDictionary.class])
                equal = equal && shadow_effect_equal(original, record, @"target");
            if ([original[@"source"] isKindOfClass:NSDictionary.class] ||
                [record[@"source"] isKindOfClass:NSDictionary.class])
                equal = equal && shadow_effect_equal(original, record, @"source");
            if ([original[@"destination"] isKindOfClass:NSDictionary.class] ||
                [record[@"destination"] isKindOfClass:NSDictionary.class])
                equal = equal && shadow_effect_equal(original, record, @"destination");
            if (!equal) {
                record[@"mismatch"] = @YES;
                tx.failure = @"shadow_effect_divergence";
                tx.status = @"incomplete";
            }
        }
    }
    [tx.shadow_effects addObject:record];
    eu4_gl_observation_release(&observation);
    return true;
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
    if (shadow_context_current()) {
        if (g_config.gl_shadow && g_acquisition.load() != nullptr) {
            @autoreleasepool {
                pthread_mutex_lock(&g_transaction_lock);
                Transaction *tx = g_acquisition.load();
                const uint64_t invocation = shadow_active_invocation();
                if (tx != nullptr && !tx->failure && invocation != 0) {
                    uint64_t thread = 0;
                    pthread_threadid_np(NULL, &thread);
                    g_recursing = 1;
                    shadow_capture_effect(*tx, cap_kind, mask, transfer,
                                          invocation, thread,
                                          CGLGetCurrentContext(), @"G");
                    g_recursing = 0;
                }
                pthread_mutex_unlock(&g_transaction_lock);
            }
        }
        const int was_recursing = g_recursing;
        g_recursing = 1;
        forward();
        g_recursing = was_recursing;
        return;
    }
    if (g_config.gl_shadow) {
        bool close = false;
        pthread_mutex_lock(&g_transaction_lock);
        Transaction *tx = g_acquisition.load();
        if (tx != nullptr && !tx->failure) {
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            CGLContextObj current_context = CGLGetCurrentContext();
            uint64_t active_invocation = shadow_active_invocation();
            uint64_t caller_rva = 0;
            (void)eu4_caller_identity(caller, g_config.caller_base, &caller_rva);
            NSString *startup_path = shadow_independent_startup_path(
                tx, caller_rva, current_context, caller);
            const bool post_issue = g_shadow_issue_set;
            const bool engine_context = current_context != nullptr &&
                current_context == tx->context;
            const bool owned = active_invocation != 0 && engine_context;
            NSMutableDictionary *event = [@{
                @"sequence": @(tx->submissions.count),
                @"kind": kind != nil ? kind : @"gl",
                @"thread": @(thread),
                @"context": current_context != nullptr
                    ? [NSString stringWithFormat:@"%p", current_context] : @"",
                @"invocation": @(active_invocation),
                @"forwarded": @YES,
            } mutableCopy];
            if (post_issue) event[@"post_issue"] = @YES;
            if (caller_rva != 0)
                event[@"caller_rva"] = [NSString stringWithFormat:@"0x%llx",
                                         (unsigned long long)caller_rva];
            if (startup_path != nil) {
                event[@"startup_path"] = startup_path;
                if (caller != nullptr) {
                    Dl_info info = {};
                    if (dladdr(caller, &info) != 0 && info.dli_fname != nullptr)
                        event[@"startup_image"] = text(info.dli_fname);
                }
            }
            if (describe != nil) {
                g_recursing = 1;
                NSDictionary *arguments = describe();
                g_recursing = 0;
                if (arguments != nil) event[@"arguments"] = arguments;
            }
            NSString *blocked = unsupported;
            if (blocked == nil && immediate != nullptr)
                blocked = @"immediate_mode_unobserved_in_shadow";
            const ShadowActiveFrame *active_frame = g_shadow_active_depth > 0
                ? &g_shadow_active_frames[g_shadow_active_depth - 1] : nullptr;
            // O may use immediate mode inside an owned call; the resource and
            // frame comparison judges the reconstruction.
            const bool owned_immediate = owned && active_frame != nullptr && !fatal &&
                (immediate != nullptr || (kind != nil && [kind isEqualToString:@"glEnd"]));
            if (post_issue) {
                // The issue is already attributed. O continues to the next
                // presentation as O-only evidence; its work is not shadowed.
                if (blocked != nil) event[@"unsupported"] = blocked;
            } else if (!owned && startup_path == nil) {
                tx->status = @"incomplete";
                tx->failure = @"unowned_shadow_work";
                event[@"unowned"] = kind != nil ? kind : @"gl";
                close = true;
            } else if (blocked != nil && !owned_immediate) {
                if (startup_path != nil) {
                    event[@"startup_unobserved"] = blocked;
                } else {
                    tx->status = fatal ? @"failed" : @"unsupported";
                    tx->failure = blocked;
                    event[@"unsupported"] = blocked;
                    close = true;
                }
            }
            if (!tx->failure &&
                (cap_kind == CAP_CLEAR || cap_kind == CAP_COPY ||
                 cap_kind == CAP_COPY_IMAGE || cap_kind == CAP_BLIT)) {
                g_recursing = 1;
                shadow_capture_effect(*tx, cap_kind, mask, transfer,
                                      active_invocation, thread, current_context, @"O",
                                      startup_path, post_issue);
                g_recursing = 0;
            }
            retain_metadata(*tx, tx->submissions, event);
        }
        pthread_mutex_unlock(&g_transaction_lock);
        const int was_recursing = g_recursing;
        g_recursing = 1;
        forward();
        g_recursing = was_recursing;
        if (close) {
            pthread_mutex_lock(&g_transaction_lock);
            if (g_acquisition.load() == tx && tx != nullptr) shadow_request_close(tx);
            pthread_mutex_unlock(&g_transaction_lock);
        }
        return;
    }
    if (g_config.present_count && !g_config.workload) {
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
                        if (!observation.skip_post_image && observation.image[1])
                            record_image(tx, observation, 1, true, event);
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
        if (tx.failure || (!g_config.gl_shadow &&
                (destination || (!g_config.frames &&
                 tx.submissions.count == g_config.submissions))))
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
                      bool resolved = false, void *caller = nullptr) {
    if (g_recursing || !name) return;
    if (shadow_context_current()) return;
    if (g_config.present_count && !g_config.workload) return;
    pthread_mutex_lock(&g_transaction_lock);
    @autoreleasepool {
        if (g_acquisition && !g_acquisition.load()->failure) {
            Transaction &tx = *g_acquisition.load();
            uint64_t thread = 0;
            pthread_threadid_np(NULL, &thread);
            CGLContextObj current = CGLGetCurrentContext();
            if (g_config.gl_shadow) {
                uint64_t caller_rva = 0;
                if (caller != nullptr)
                    eu4_caller_identity(caller, g_config.caller_base, &caller_rva);
                const uint64_t active_invocation = shadow_active_invocation();
                NSString *startup_path = shadow_independent_startup_path(
                    &tx, caller_rva, current, caller);
                const bool post_issue = g_shadow_issue_set;
                NSMutableDictionary *event = [@{
                    @"before_submission": @(tx.submissions.count),
                    @"kind": kind, @"name": @(name), @"action": action,
                    @"thread": @(thread),
                    @"context": current != nullptr
                        ? [NSString stringWithFormat:@"%p", current] : @"",
                    @"invocation": @(active_invocation),
                    @"order": @(tx.lifecycle.count),
                    @"resolved": @(resolved),
                } mutableCopy];
                if (post_issue) event[@"post_issue"] = @YES;
                if (caller_rva != 0)
                    event[@"caller_rva"] = [NSString stringWithFormat:@"0x%llx",
                                             (unsigned long long)caller_rva];
                if (startup_path != nil) {
                    event[@"startup_path"] = startup_path;
                    if (caller != nullptr) {
                        Dl_info info = {};
                        if (dladdr(caller, &info) != 0 && info.dli_fname != nullptr)
                            event[@"startup_image"] = text(info.dli_fname);
                    }
                }
                if (!post_issue && active_invocation == 0 && startup_path == nil) {
                    tx.failure = @"unowned_shadow_resource_mutation";
                    tx.status = @"incomplete";
                    event[@"unowned"] = @"resource_mutation";
                }
                retain_metadata(tx, tx.lifecycle, event);
                pthread_mutex_unlock(&g_transaction_lock);
                return;
            }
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
    lifecycle(@"buffer", name, @"storage", true, arb, __builtin_return_address(0));
}

template <bool arb>
static void capture_buffer_sub_data(GLenum target, GLintptr offset, GLsizeiptr size,
                                    const void *data) {
    GLuint name = buffer_binding(target);
    (arb ? g_buffer_sub_data_arb.load() : glBufferSubData)(target, offset, size, data);
    lifecycle(@"buffer", name, @"content", false, arb, __builtin_return_address(0));
}

template <bool arb>
static void capture_delete_buffers(GLsizei count, const GLuint *names) {
    (arb ? g_delete_buffers_arb.load() : glDeleteBuffers)(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsBuffer(names[i])) lifecycle(@"buffer", names[i], @"delete", true, arb, __builtin_return_address(0));
}

static void record_tex_storage(GLuint name, GLenum target, GLint level,
                               bool pbo, bool resolved = false) {
    if (!name) return;
    if (target == GL_TEXTURE_2D && level == 0 && !pbo)
        lifecycle(@"texture", name, @"storage", true, resolved, __builtin_return_address(0));
    else
        lifecycle(@"texture", name, @"opaque", false, resolved, __builtin_return_address(0));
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
    lifecycle(@"texture", name, ok ? @"content" : @"opaque", false, false, __builtin_return_address(0));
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
            if (!glIsTexture(names[i])) lifecycle(@"texture", names[i], @"delete", true, false, __builtin_return_address(0));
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
    if (name) lifecycle(@"texture", name, @"opaque", false, Dynamic != nullptr, __builtin_return_address(0));
}

template <GenMipmap Direct, std::atomic<GenMipmap> *Dynamic>
static void capture_generate_mipmap(GLenum target) {
    GLuint name = texture_binding(target);
    dispatch_gl<GenMipmap, Direct, Dynamic>()(target);
    if (name) lifecycle(@"texture", name, @"opaque", false, Dynamic != nullptr, __builtin_return_address(0));
}

template <RbStorage Direct, std::atomic<RbStorage> *Dynamic>
static void capture_rb_storage(GLenum target, GLenum format, GLsizei width, GLsizei height) {
    GLuint name = renderbuffer_binding(target);
    dispatch_gl<RbStorage, Direct, Dynamic>()(target, format, width, height);
    lifecycle(@"renderbuffer", name, @"storage", true, Dynamic != nullptr, __builtin_return_address(0));
}

template <RbStorageMsaa Direct, std::atomic<RbStorageMsaa> *Dynamic>
static void capture_rb_storage_msaa(GLenum target, GLsizei samples, GLenum format,
                                    GLsizei width, GLsizei height) {
    GLuint name = renderbuffer_binding(target);
    dispatch_gl<RbStorageMsaa, Direct, Dynamic>()(target, samples, format, width, height);
    lifecycle(@"renderbuffer", name, @"storage", true, Dynamic != nullptr, __builtin_return_address(0));
}

template <DeleteRbs Direct, std::atomic<DeleteRbs> *Dynamic>
static void capture_delete_rbs(GLsizei count, const GLuint *names) {
    dispatch_gl<DeleteRbs, Direct, Dynamic>()(count, names);
    if (!g_recursing && g_acquisition && names)
        for (GLsizei i = 0; i < count; i++)
            if (!glIsRenderbuffer(names[i]))
                lifecycle(@"renderbuffer", names[i], @"delete", true, Dynamic != nullptr, __builtin_return_address(0));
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
    pthread_once(&g_once, initialise);
    // A workload cannot replay instancing. A shadow run builds none: like any
    // draw, this one is judged by ownership and by the target it leaves.
    const bool shadow = g_config.gl_shadow;
    Eu4Draw draw = {.mode = mode, .count = (uint32_t)count, .indexed = true,
                    .index_type = type, .instance_count = (uint32_t)instances};
    capture_submission(shadow ? CAP_DRAW : CAP_UNSUPPORTED, &draw, 0, nullptr,
        __builtin_return_address(0), @"glDrawElementsInstancedARB",
        [&] { g_instanced.load()(mode, count, type, indices, instances); },
        shadow ? nil : @"instanced_draw_unsupported");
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

#ifndef EU4_LIVE_TESTING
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
#endif

#undef EU4_REFUSE_IMMEDIATE_ATTRIB4
#undef EU4_REFUSE_IMMEDIATE_ATTRIB123
#undef EU4_REFUSE_IMMEDIATE_COLOR
#undef EU4_REFUSE_IMMEDIATE_VERTEX
#undef EU4_REFUSE_IMMEDIATE_PAIR
#undef EU4_REFUSE_IMMEDIATE

#ifdef EU4_LIVE_TESTING
// Small native-test helpers for the shadow observer deadline settlement. The
// validation checks and assertions live in validation/shadow_controls.mm.
static void shadow_probe_clear_state(void) {
    pthread_mutex_lock(&g_transaction_lock);
    Transaction *tx = g_acquisition.load();
    if (tx != nullptr) {
        if (tx->directory >= 0) close(tx->directory);
        delete tx;
        g_acquisition = nullptr;
    }
    g_finished = false;
    g_shadow_close_pending = false;
    pthread_mutex_unlock(&g_transaction_lock);
}

static int shadow_probe_setup_state(const char *directory) {
    shadow_probe_clear_state();
    pthread_mutex_lock(&g_transaction_lock);
    g_config.gl_shadow = true;
    g_config.enabled = 1;
    g_config.duration_ms = 1000;
    g_config.max_bytes = 1u << 20;
    g_config.transfer = 0;
    g_config.frames = 0;
    g_config.present_count = 0;
    g_config.workload = false;
    g_config.startup = false;
    shadow_copy_string(g_shadow_hooks_record, sizeof g_shadow_hooks_record,
                       "present wrapper 00000000 00000000 _GfxPresent\n");
    g_shadow_installed_record[0] = 0;
    g_shadow_invocations = [NSMutableArray array];
    g_shadow_post_issue_invocations = [NSMutableArray array];
    g_shadow_compacted = 0;
    g_shadow_compacted_sites = [NSMutableDictionary dictionary];
    g_shadow_site_selectors = [NSMutableArray arrayWithObjects:@"present", @"draw", nil];
    g_shadow_present_site = 0;
    g_shadow_active_depth = 0;
    g_shadow_presentation_count = 0;
    g_shadow_missing = 0;
    g_shadow_duration_reached = false;
    g_shadow_issue_set = false;
    g_shadow_issue_frame_seen = false;
    g_shadow_close_pending = false;
    g_shadow_invocation_overflow = false;
    g_shadow_present_active = false;
    g_shadow_present_observed = false;
    g_shadow_last_valid = false;
    g_shadow_last_consumed = false;
    g_shadow_context = nullptr;
    g_shadow_drawable_observed = false;
    g_finished = false;
    Transaction *tx = new Transaction{};
    tx->start_ms = monotonic_ms();
    tx->acquisition.byte_limit = g_config.max_bytes;
    tx->report[@"mode"] = @"gl-shadow";
    tx->report[@"pid"] = @(getpid());
    tx->report[@"thread"] = @(1);
    tx->directory = open(directory, O_RDONLY | O_DIRECTORY | O_NOFOLLOW);
    if (tx->directory < 0) {
        delete tx;
        pthread_mutex_unlock(&g_transaction_lock);
        return 0;
    }
    g_acquisition = tx;
    pthread_mutex_unlock(&g_transaction_lock);
    return 1;
}

extern "C" int eu4_gl_capture_shadow_probe_setup(const char *directory) {
    if (directory == nullptr) return 0;
    @autoreleasepool {
        return shadow_probe_setup_state(directory);
    }
}

extern "C" void eu4_gl_capture_shadow_probe_cleanup(void) {
    @autoreleasepool {
        shadow_probe_clear_state();
    }
}

extern "C" int eu4_gl_capture_shadow_probe_enter(int site, uint64_t *invocation) {
    return shadow_entered_impl(site, invocation, 42, 0x1234, 0, 0);
}

extern "C" void eu4_gl_capture_shadow_probe_deadline(void) {
    acquisition_deadline(nullptr);
}

extern "C" int eu4_gl_capture_shadow_probe_pending(void) {
    Transaction *tx = g_acquisition.load();
    return tx != nullptr && tx->forwarding && g_shadow_duration_reached &&
           g_shadow_close_pending;
}

extern "C" int eu4_gl_capture_shadow_probe_open(void) {
    return g_acquisition.load() != nullptr;
}

static void shadow_probe_instanced_original(GLenum, GLsizei, GLenum, const void *, GLsizei) {}

// One instanced draw on the current context through the routed wrapper. Its
// original does nothing, so no program or buffer is needed.
extern "C" void eu4_gl_capture_shadow_probe_instanced(void) {
    g_instanced.store(shadow_probe_instanced_original);
    capture_instanced(GL_TRIANGLES, 6, GL_UNSIGNED_SHORT, nullptr, 2);
}

// One submission, lifecycle row and matched effect pair owned by the invocation.
// `defect` makes one of them something the reader would reject.
extern "C" void eu4_gl_capture_shadow_probe_rows(uint64_t invocation, int defect) {
    Transaction *tx = g_acquisition.load();
    if (tx == nullptr) return;
    NSString *engine = [NSString stringWithFormat:@"%p", tx->context];
    retain_metadata(*tx, tx->lifecycle, @{@"invocation": @(invocation),
        @"context": defect == 2 ? @"0x1" : engine,
        @"order": @(tx->lifecycle.count), @"before_submission": @(tx->submissions.count)});
    NSMutableDictionary *submission = [@{@"invocation": @(invocation),
        @"context": engine, @"sequence": @(tx->submissions.count)} mutableCopy];
    if (defect == 3) submission[@"startup_path"] = @"sdl_gl_splash";
    retain_metadata(*tx, tx->submissions, submission);
    for (NSString *role in defect == 1 ? @[@"O"] : @[@"O", @"G"])
        [tx->shadow_effects addObject:@{@"invocation": @(invocation), @"role": role,
            @"kind": @"clear", @"occurrence": @0, @"context": engine,
            @"order": @(tx->shadow_effects.count)}];
    if (defect == 4) shadow_sequence_record(invocation)[@"caller_rva"] = @"0x0";
}

extern "C" void eu4_gl_capture_shadow_probe_settle(int site, uint64_t invocation) {
    if (site == 0) {
        g_shadow_present_observed = true;
        shadow_set_present_comparison(invocation, @"matched");
    }
    shadow_outcome_impl(invocation, EU4_SHADOW_OUTCOME_DISPATCHED);
    shadow_left_impl(site == 0 ? "present" : "draw", invocation);
}
#endif  // EU4_LIVE_TESTING

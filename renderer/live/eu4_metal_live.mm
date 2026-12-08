// Exclusive live Metal initialization shim (E.3a):
// Reuses process_identity.h, workload_io.h, live_patch.{h,cpp}, and direct typed
// engine/adapter operations; mutex-synchronizes all milestone/ownership state and
// translates single typed native status/stop enums at JSON serialization time.

#define GL_SILENCE_DEPRECATION

#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <OpenGL/gl.h>
#include <dlfcn.h>
#include <mach-o/loader.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <atomic>
#include <cstddef>
#include <cstring>

#include "engine/gfx_init_metal.hpp"
#include "eu4_metal_live.h"
#include "live/live_patch.h"
#include "live/metal_live_adapter.h"
#include "metal/internal.h"
#include "process_identity.h"
#include "workload_io.h"

namespace {

using eu4::re::gfx::gfx_load_pointer;

constexpr uint32_t kSdlWindowOpenGL = 0x2u;
constexpr uint32_t kRvaMasterSlot = eu4::re::gfx::kGfxInitMasterSlotRva;
constexpr uint32_t kRvaSdlCreateWindowDefault = 0x12d4430u;
constexpr uint8_t kPinnedUuid[16] = {
    0x3d, 0x5a, 0x84, 0x61, 0xd5, 0x65, 0x39, 0xcf,
    0xa5, 0xaf, 0x6b, 0xf4, 0x03, 0xb8, 0x5b, 0xb9,
};

enum class MasterState : uint8_t { None, Failed, Active };
enum class LiveStatus : uint8_t { Installed, Initialized, Stopped, Shutdown, Failed };
enum class StopKind : uint8_t {
    None, Boundary, PrematureStop, ProhibitedGL, GlTrap, Invariant, ShimFailed, PatchFailed
};

const char *status_str(LiveStatus s) {
    static constexpr const char *kNames[] = {"installed", "initialized", "stopped", "shutdown", "failed"};
    return kNames[static_cast<size_t>(s)];
}

const char *stop_str(StopKind k) {
    static constexpr const char *kNames[] = {
        "", "expected_unsupported_engine_boundary", "premature_stop",
        "prohibited_gl_dependency", "gl_trap", "engine_invariant_failure",
        "shim_failed", "patch_failed",
    };
    return kNames[static_cast<size_t>(k)];
}

struct Eu4LiveRequest {
    char report_path[1024];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    bool valid;
};

struct LiveRuntime {
    MasterState master_state = MasterState::None;
    LiveStatus status = LiveStatus::Installed;
    StopKind boundary_kind = StopKind::None;
    StopKind boundary_disp = StopKind::None;
    char boundary[64] = "";
    uint64_t boundary_rva = 0;
    bool has_caller_rva = false;
    uint64_t caller_rva = 0;
    bool init_attempted = false;
    bool init_succeeded = false;
    bool handoff_verified = false;
    bool shutdown_entered = false;
    bool shutdown_completed = false;
    uint64_t gl_trap_count = 0;
    uint64_t prohibited_gl_count = 0;
    uint64_t invariant_failure_count = 0;
    uint64_t premature_stop_count = 0;
    NSMutableArray *events = nil;
    NSDictionary *init_witness = nil;
    void *primary_window = nullptr;
    __strong CAMetalLayer *live_layer = nil;
    __strong NSView *live_child = nil;
    eu4::re::gfx::GfxInitMetalState init = {};
};

Eu4LiveRequest g_request = {};
Eu4ProcessIdentity g_identity = {};
Eu4PatchTx g_tx = {};
bool g_exec_identity_verified = false;
const uint8_t *g_image = nullptr;
size_t g_text_start = 0, g_text_end = 0;

pthread_mutex_t g_report_lock = PTHREAD_MUTEX_INITIALIZER;
std::atomic<bool> g_stopping{false};
LiveRuntime g_rt;

#ifdef EU4_LIVE_TESTING
void (*g_stop_terminate)(void) = nullptr;
#endif

NSString *ptr_hex(const void *p) {
    return [NSString stringWithFormat:@"0x%llx",
            static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(p))];
}

NSString *bytes_hex(const void *p, size_t n) {
    const auto *b = static_cast<const uint8_t *>(p);
    NSMutableString *s = [NSMutableString stringWithCapacity:n * 2];
    for (size_t i = 0; i < n; ++i) [s appendFormat:@"%02x", b[i]];
    return s;
}

id rva_hex_or_null(bool present, uint64_t rva) {
    return present ? [NSString stringWithFormat:@"0x%llx", static_cast<unsigned long long>(rva)]
                   : [NSNull null];
}

uint64_t now_ms() {
    timespec ts = {};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return static_cast<uint64_t>(ts.tv_sec) * 1000ull +
           static_cast<uint64_t>(ts.tv_nsec) / 1000000ull;
}

id ns_str_or_null(const char *s) {
    return (s != nullptr && s[0] != '\0') ? @(s) : [NSNull null];
}

bool write_report_locked() {
    if (!g_request.valid || g_request.report_path[0] == '\0') return true;
    @autoreleasepool {
        const char *phase = g_rt.shutdown_entered
                                ? "shutdown"
                                : (g_rt.master_state == MasterState::Active ? "after_init" : "before_init");
        const char *kind_s = stop_str(g_rt.boundary_kind);
        const char *disp_s = stop_str(g_rt.boundary_disp);
        NSMutableDictionary *payload = [@{
            @"schema" : @"eu4-metal-live-report/v1",
            @"pid" : @(getpid()),
            @"request_sha256" : @(g_request.request_sha256),
            @"executable_sha256" : @(g_identity.executable_sha256),
            @"library_sha256" : @(g_identity.library_sha256),
            @"executable_identity_verified" : @(g_exec_identity_verified),
            @"status" : @(status_str(g_rt.status)),
            @"phase" : @(phase),
            @"context_active" : @(g_rt.master_state == MasterState::Active),
            @"init_attempted" : @(g_rt.init_attempted),
            @"init_succeeded" : @(g_rt.init_succeeded),
            @"handoff_verified" : @(g_rt.handoff_verified),
            @"shutdown_entered" : @(g_rt.shutdown_entered),
            @"shutdown_completed" : @(g_rt.shutdown_completed),
            @"boundary_kind" : ns_str_or_null(kind_s),
            @"boundary_disposition" : ns_str_or_null(disp_s),
            @"boundary" : ns_str_or_null(g_rt.boundary),
            @"boundary_rva" : rva_hex_or_null(g_rt.boundary_rva != 0, g_rt.boundary_rva),
            @"caller_rva" : rva_hex_or_null(g_rt.has_caller_rva, g_rt.caller_rva),
            @"gl_trap_count" : @(g_rt.gl_trap_count),
            @"prohibited_gl_count" : @(g_rt.prohibited_gl_count),
            @"invariant_failure_count" : @(g_rt.invariant_failure_count),
            @"premature_stop_count" : @(g_rt.premature_stop_count),
            @"events" : g_rt.events != nil ? g_rt.events : [NSMutableArray array],
        } mutableCopy];
        if (g_rt.init_witness != nil) payload[@"init_witness"] = g_rt.init_witness;
        NSData *json = [NSJSONSerialization dataWithJSONObject:payload
                                                       options:NSJSONWritingSortedKeys
                                                         error:nil];
        if (json == nil) return false;
        NSString *dest = @(g_request.report_path);
        NSString *tmp = [dest stringByAppendingString:@".tmp"];
        if (![json writeToFile:tmp atomically:NO] ||
            std::rename(tmp.UTF8String, g_request.report_path) != 0) {
            std::remove(tmp.UTF8String);
            return false;
        }
        return true;
    }
}

bool append_event_locked(const char *kind, uint64_t rva, const char *symbol, const char *reason) {
    if (g_rt.events == nil) g_rt.events = [[NSMutableArray alloc] init];
    if (g_rt.events.count < 64) {
        [g_rt.events addObject:@{
            @"kind" : @(kind ? kind : ""),
            @"symbol" : @(symbol ? symbol : ""),
            @"rva" : @(rva),
            @"t_ms" : @(now_ms()),
            @"reason" : @(reason ? reason : ""),
        }];
    }
    return write_report_locked();
}

void record_event(const char *kind, uint64_t rva, const char *symbol, const char *reason) {
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool { (void)append_event_locked(kind, rva, symbol, reason); }
    pthread_mutex_unlock(&g_report_lock);
}

void format_caller(const void *ret_addr, char *out, size_t cap, uint64_t *rva_out, bool *in_text) {
    uint64_t rva = 0;
    if (g_identity.image_matched && eu4_caller_identity(ret_addr, g_identity.image_base, &rva) &&
        rva >= g_text_start && rva < g_text_end) {
        *rva_out = rva;
        *in_text = true;
        std::snprintf(out, cap, "caller_rva=0x%llx", static_cast<unsigned long long>(rva));
    } else {
        *rva_out = 0;
        *in_text = false;
        std::snprintf(out, cap, "caller_outside_text=0x%llx",
                      static_cast<unsigned long long>(reinterpret_cast<uintptr_t>(ret_addr)));
    }
}

__attribute__((noreturn)) void stop_ex(StopKind disp, uint64_t rva, const char *symbol,
                                       const char *reason, const void *ret_addr) {
    bool expected = false;
    if (!g_stopping.compare_exchange_strong(expected, true)) _exit(1);
    uint64_t caller_rva = 0;
    bool in_text = false;
    char caller_buf[96] = "";
    if (ret_addr != nullptr) format_caller(ret_addr, caller_buf, sizeof caller_buf, &caller_rva, &in_text);

    bool report_ok = true;
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool {
        StopKind classified = disp;
        if (disp == StopKind::Boundary) {
            const bool active_ok = g_rt.master_state == MasterState::Active &&
                                   g_rt.init_succeeded && g_rt.handoff_verified &&
                                   g_rt.gl_trap_count == 0 && g_rt.prohibited_gl_count == 0 &&
                                   g_rt.invariant_failure_count == 0;
            classified = active_ok ? StopKind::Boundary : StopKind::PrematureStop;
        }
        if (classified == StopKind::GlTrap) g_rt.gl_trap_count++;
        else if (classified == StopKind::ProhibitedGL) g_rt.prohibited_gl_count++;
        else if (classified == StopKind::Invariant) g_rt.invariant_failure_count++;
        else if (classified == StopKind::PrematureStop) g_rt.premature_stop_count++;

        g_rt.boundary_kind = classified;
        g_rt.boundary_disp = (disp == StopKind::GlTrap) ? StopKind::ProhibitedGL : disp;
        std::snprintf(g_rt.boundary, sizeof g_rt.boundary, "%s", symbol ? symbol : "");
        g_rt.boundary_rva = rva;
        g_rt.has_caller_rva = in_text;
        g_rt.caller_rva = caller_rva;
        char full[384];
        std::snprintf(full, sizeof full, "%s%s%s", reason ? reason : "",
                      caller_buf[0] ? "; " : "", caller_buf);
        g_rt.status = LiveStatus::Stopped;
        report_ok = append_event_locked(stop_str(classified), rva, symbol, full);
    }
    pthread_mutex_unlock(&g_report_lock);
    if (!report_ok) {
        std::fprintf(stderr, "eu4_metal_live: failed to publish terminal boundary report\n");
        _exit(1);
    }
#ifdef EU4_LIVE_TESTING
    if (g_stop_terminate != nullptr) g_stop_terminate();
#endif
    _exit(0);
}

// ---------------------------------------------------------------------------
// SDL window / layer / witness helpers
// ---------------------------------------------------------------------------

using SdlCreateWindowFn = void *(*)(const char *, int, int, int, int, uint32_t);
using SdlGetWindowFlagsFn = uint32_t (*)(void *);
using SdlGetWindowFromIdFn = void *(*)(uint32_t);
using SdlGetWindowSizeFn = void (*)(void *, int *, int *);
using SdlGetVersionFn = void (*)(uint8_t[3]);
using SdlGetWmInfoFn = int (*)(void *, void *);

SdlGetWindowFlagsFn g_sdl_get_window_flags = nullptr;
SdlGetWindowFromIdFn g_sdl_get_window_from_id = nullptr;
SdlGetWindowSizeFn g_sdl_get_window_size = nullptr;
SdlGetVersionFn g_sdl_get_version = nullptr;
SdlGetWmInfoFn g_sdl_get_wm_info = nullptr;

struct SdlSysWm {
    uint8_t version[4];
    int32_t subsystem;
    uint8_t info[64];
};

void *master_slot() {
    return g_image != nullptr ? const_cast<uint8_t *>(g_image) + kRvaMasterSlot : nullptr;
}

NSDictionary *capture_init_witness(const void *master, const void *slot, const void *window,
                                   Eu4LiveMetalAdapter *adapter, CAMetalLayer *layer) {
    using namespace eu4::re::gfx;
    if (master == nullptr || adapter == nullptr || window == nullptr) return nil;
    const auto *m = static_cast<const uint8_t *>(master);
    const void *self = gfx_load_pointer(master);
    const void *current = gfx_load_pointer(slot);
    const void *stored_adapter = gfx_load_pointer(master, kGfxInitBackendContextOffset);
    const auto *blend = static_cast<const uint8_t *>(gfx_load_pointer(master, kGfxInitBlendSlotOffset));
    const auto *depth = static_cast<const uint8_t *>(gfx_load_pointer(master, kGfxInitDepthSlotOffset));
    const auto *raster = static_cast<const uint8_t *>(gfx_load_pointer(master, kGfxInitRasterSlotOffset));
    const void *fallback = gfx_load_pointer(master, kGfxInitFallbackSlotOffset);
    if (self != master || current != master || stored_adapter != adapter ||
        gfx_load_pointer(master, kGfxInitWindowOffset) != window || !blend || !depth || !raster) return nil;

    id<MTLDevice> device = eu4_live_metal_device(adapter);
    id<MTLCommandQueue> queue = eu4_live_metal_queue(adapter);
    id<MTLDepthStencilState> native_depth = eu4_live_metal_depth_state(adapter);
    if (device == nil || layer.device != device || queue.device != device || native_depth.device != device) return nil;

    const uint32_t index = eu4_live_metal_lookup_texture(adapter, fallback);
    if (index == EU4_NO_TEXTURE_INDEX) return nil;
    id<MTLTexture> tex = metal_texture(eu4_live_metal_resources(adapter), index);
    if (tex.device != device || tex.width != 4 || tex.height != 4 || tex.mipmapLevelCount != 1 ||
        tex.pixelFormat != MTLPixelFormatBGRA8Unorm) return nil;

    return @{
        @"master_ptr" : ptr_hex(master), @"master_self_ptr" : ptr_hex(self), @"global_master_ptr" : ptr_hex(current),
        @"adapter_ptr" : ptr_hex(stored_adapter), @"owner_ptr" : ptr_hex(adapter),
        @"layer_device_ptr" : ptr_hex((__bridge const void *)layer.device),
        @"backend_device_ptr" : ptr_hex((__bridge const void *)device),
        @"queue_device_ptr" : ptr_hex((__bridge const void *)queue.device),
        @"native_depth_ptr" : ptr_hex((__bridge const void *)native_depth),
        @"fallback_ptr" : ptr_hex(fallback), @"fallback_index" : @(index),
        @"fallback_texture" : @[@(tex.width), @(tex.height), @(tex.mipmapLevelCount), @(tex.pixelFormat)],
        @"caps_hex" : bytes_hex(m + kGfxInitCapsOffset, 11),
        @"descriptors_hex" : @[bytes_hex(blend + 0x24, 0x24), bytes_hex(depth + 0x24, 0x28),
                               bytes_hex(raster + 0x10, 0x1a)],
        @"snapshots_hex" : bytes_hex(m + kGfxInitBlendSnapshotOffset, 0x58),
    };
}

NSView *take_handoff_locked(bool clear_history) {
    NSView *child = g_rt.live_child;
    g_rt.live_child = nil;
    g_rt.live_layer = nil;
    if (clear_history) g_rt.handoff_verified = false;
    return child;
}

bool attach_handoff(void *window) {
    if (pthread_main_np() == 0) {
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "off_main_thread");
        return false;
    }
    if (window == nullptr || !g_sdl_get_wm_info || !g_sdl_get_version || !g_sdl_get_window_flags) {
        return false;
    }
    if ((g_sdl_get_window_flags(window) & kSdlWindowOpenGL) != 0) {
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "window_flags_still_opengl");
        return false;
    }
    SdlSysWm info = {};
    g_sdl_get_version(info.version);
    if (g_sdl_get_wm_info(window, &info) != 1 || info.subsystem != 4) {
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "not_cocoa_window");
        return false;
    }
    void *raw = nullptr;
    std::memcpy(&raw, info.info, sizeof raw);
    NSWindow *ns_window = (__bridge NSWindow *)raw;
    if (ns_window == nil || ns_window.contentView == nil) {
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "no_content_view");
        return false;
    }
    NSView *content = ns_window.contentView;
    if (!content.wantsLayer) content.wantsLayer = YES;
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "no_metal_device");
        return false;
    }
    NSView *child = [[NSView alloc] initWithFrame:content.bounds];
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.device = device;
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    child.layer = layer;
    child.wantsLayer = YES;
    child.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
    [content addSubview:child];
    if (child.layer != layer || child.superview != content) {
        [child removeFromSuperview];
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "metal_layer_attach_failed");
        return false;
    }
    pthread_mutex_lock(&g_report_lock);
    g_rt.live_child = child;
    g_rt.live_layer = layer;
    g_rt.handoff_verified = true;
    @autoreleasepool { (void)append_event_locked("handoff_ok", 0x15e8ea0, "_GfxInit", "layer_attached"); }
    pthread_mutex_unlock(&g_report_lock);
    return true;
}

bool is_owned_master_header(const void *ptr) {
    if (ptr == nullptr) return false;
    pthread_mutex_lock(&g_report_lock);
    const void *master = g_rt.master_state == MasterState::Active ? g_rt.init.master : nullptr;
    using namespace eu4::re::gfx;
    const bool owned = gfx_load_pointer(master, kGfxInitBlendSlotOffset) == ptr ||
                       gfx_load_pointer(master, kGfxInitDepthSlotOffset) == ptr ||
                       gfx_load_pointer(master, kGfxInitRasterSlotOffset) == ptr ||
                       gfx_load_pointer(master, kGfxInitFallbackSlotOffset) == ptr;
    pthread_mutex_unlock(&g_report_lock);
    return owned;
}

// ---------------------------------------------------------------------------
// Replaced engine & SDL entries
// ---------------------------------------------------------------------------

void *wrapper_sdl_create_window(const char *title, int x, int y, int w, int h, uint32_t flags) {
    if (pthread_main_np() == 0) {
        stop_ex(StopKind::Invariant, 0x12cadf0, "_SDL_CreateWindow",
                "SDL_CreateWindow invoked off main thread", __builtin_return_address(0));
    }
    pthread_mutex_lock(&g_report_lock);
    const bool duplicate = g_rt.primary_window != nullptr || g_rt.master_state == MasterState::Active;
    pthread_mutex_unlock(&g_report_lock);
    if (duplicate) {
        stop_ex(StopKind::Invariant, 0x12cadf0, "_SDL_CreateWindow",
                "unexpected secondary SDL_CreateWindow call", __builtin_return_address(0));
    }
    if ((flags & kSdlWindowOpenGL) == 0) {
        stop_ex(StopKind::Invariant, 0x12cadf0, "_SDL_CreateWindow",
                "primary window missing expected OpenGL flag", __builtin_return_address(0));
    }
    // In SDL 2.0.14 macOS, SDL_CreateWindow_REAL re-adds SDL_WINDOW_OPENGL unless
    // SDL_VIDEO_EXTERNAL_CONTEXT is enabled when METAL/VULKAN flags are absent.
    setenv("SDL_VIDEO_EXTERNAL_CONTEXT", "1", 1);
    auto original = reinterpret_cast<SdlCreateWindowFn>(
        const_cast<uint8_t *>(g_image) + kRvaSdlCreateWindowDefault);
    void *win = original(title, x, y, w, h, flags & ~kSdlWindowOpenGL);
    if (win == nullptr || !g_sdl_get_window_flags ||
        (g_sdl_get_window_flags(win) & kSdlWindowOpenGL) != 0) {
        stop_ex(StopKind::Invariant, 0x12cadf0, "_SDL_CreateWindow",
                "SDL window failed to clear OpenGL flag", __builtin_return_address(0));
    }
    pthread_mutex_lock(&g_report_lock);
    g_rt.primary_window = win;
    @autoreleasepool { (void)append_event_locked("window_created", 0x12cadf0, "_SDL_CreateWindow", "opengl_flag_cleared"); }
    pthread_mutex_unlock(&g_report_lock);
    return win;
}

int wrapper_swap_interval(int) { return 0; }

void *wrapper_create_renderer_splash(void *window, int, uint32_t) {
    pthread_mutex_lock(&g_report_lock);
    const bool bad = pthread_main_np() == 0 || g_rt.primary_window == nullptr ||
                     window != g_rt.primary_window || g_rt.master_state == MasterState::Active;
    pthread_mutex_unlock(&g_report_lock);
    if (bad) {
        stop_ex(StopKind::Invariant, 0x13cc309, "SDL_CreateRenderer splash callsite",
                "unexpected splash renderer window, thread or state", __builtin_return_address(0));
    }
    record_event("splash_renderer_skipped", 0x13cc309,
                 "SDL_CreateRenderer splash callsite", "returned_null");
    return nullptr;
}

int wrapper_settings(int, int, int count, void *settings) {
    (void)eu4_live_metal_settings_walk(count, settings);
    return 1;
}

void *wrapper_init(void *handle, uint8_t *success) {
    if (success != nullptr) *success = 0;
    if (pthread_main_np() == 0) {
        stop_ex(StopKind::Invariant, 0x15e8ea0, "_GfxInit",
                "init invoked off main thread", __builtin_return_address(0));
    }
    eu4::re::gfx::GfxInitMetalState prior_failed{};
    __strong NSView *prior_child = nil;
    pthread_mutex_lock(&g_report_lock);
    if (g_rt.master_state == MasterState::Active) {
        pthread_mutex_unlock(&g_report_lock);
        stop_ex(StopKind::Invariant, 0x15e8ea0, "_GfxInit",
                "reentered _GfxInit while context active", __builtin_return_address(0));
    }
    if (g_rt.master_state == MasterState::Failed) {
        // Fullscreen retry at 0x149ae0a overwrites CGraphics+0x80; retire prior failed master cleanly.
        prior_failed = g_rt.init;
        g_rt.init = {};
        g_rt.master_state = MasterState::None;
        prior_child = take_handoff_locked(true);
    }
    g_rt.init_witness = nil;
    g_rt.init_attempted = true;
    void *primary_window = g_rt.primary_window;
    pthread_mutex_unlock(&g_report_lock);
    if (prior_child != nil) [prior_child removeFromSuperview];
    eu4::re::gfx::gfx_init_teardown(master_slot(), &prior_failed);

    eu4::re::gfx::GfxInitMetalState st{};
    st.image = g_image;
    void *master = eu4::re::gfx::gfx_init_begin(&st);
    if (master == nullptr) {
        pthread_mutex_lock(&g_report_lock);
        g_rt.status = LiveStatus::Failed;
        @autoreleasepool { (void)append_event_locked("init_failed", 0x15e8ea0, "_GfxInit", "master allocation failed"); }
        pthread_mutex_unlock(&g_report_lock);
        return nullptr;
    }
    if (void *slot = master_slot()) std::memcpy(slot, &master, sizeof master);

    void *window = nullptr;
    if (handle != nullptr && g_sdl_get_window_from_id != nullptr && primary_window != nullptr) {
        uint32_t window_id = 0;
        std::memcpy(&window_id, handle, sizeof window_id);
        void *resolved = g_sdl_get_window_from_id(window_id);
        if (resolved == primary_window) window = resolved;
    }
    int width = 0, height = 0;
    if (window != nullptr && g_sdl_get_window_size != nullptr) g_sdl_get_window_size(window, &width, &height);

    auto fail_with_master = [&](const char *msg) -> void * {
        pthread_mutex_lock(&g_report_lock);
        NSView *child = take_handoff_locked(true);
        g_rt.init = st;
        g_rt.master_state = MasterState::Failed;
        g_rt.status = LiveStatus::Failed;
        @autoreleasepool { (void)append_event_locked("init_failed", 0x15e8ea0, "_GfxInit", msg); }
        pthread_mutex_unlock(&g_report_lock);
        if (child != nil) [child removeFromSuperview];
        return master;
    };

    if (window == nullptr || width <= 0 || height <= 0) {
        return fail_with_master(window == nullptr ? "primary window unavailable" : "nonpositive window dimensions");
    }
    if (!attach_handoff(window)) return fail_with_master("window handoff failed");

    char reason[256] = "";
    pthread_mutex_lock(&g_report_lock);
    CAMetalLayer *layer = g_rt.live_layer;
    pthread_mutex_unlock(&g_report_lock);
    if (eu4_live_metal_adopt(layer, &st.ctx, reason, sizeof reason) != EU4_OK) {
        return fail_with_master(reason);
    }
    // Once fill starts it owns rollback of the adopted adapter.
    st.window = window;
    st.width = width;
    st.height = height;
    if (eu4::re::gfx::gfx_init_fill(handle, &st, reason, sizeof reason) != 0) {
        return fail_with_master(reason);
    }

    NSDictionary *witness = capture_init_witness(master, master_slot(), window, st.ctx, layer);
    if (witness == nil) {
        eu4::re::gfx::gfx_init_teardown(master_slot(), &st);
        stop_ex(StopKind::Invariant, 0x15e8ea0, "_GfxInit", "initialization postcondition failed",
                __builtin_return_address(0));
    }
    pthread_mutex_lock(&g_report_lock);
    g_rt.init = st;
    g_rt.master_state = MasterState::Active;
    g_rt.init_succeeded = true;
    g_rt.init_witness = witness;
    g_rt.status = LiveStatus::Initialized;
    @autoreleasepool { (void)append_event_locked("init_success", 0x15e8ea0, "_GfxInit", ""); }
    pthread_mutex_unlock(&g_report_lock);
    if (success != nullptr) *success = 1;
    return master;
}

void *require_active_master(void *arg, bool indirect, uint64_t rva, const char *symbol, const void *ret_addr) {
    pthread_mutex_lock(&g_report_lock);
    void *master = g_rt.master_state == MasterState::Active ? g_rt.init.master : nullptr;
    pthread_mutex_unlock(&g_report_lock);
    if (pthread_main_np() == 0 || master == nullptr || (indirect ? gfx_load_pointer(arg) : arg) != master) {
        stop_ex(StopKind::Invariant, rva, symbol, "invalid master or inactive context", ret_addr);
    }
    return master;
}

void apply_state(void *handle, void *state, std::size_t slot_offset,
                 int (*apply)(void *, const void *, int), uint64_t rva,
                 const char *symbol, const void *ret_addr) {
    void *master = require_active_master(handle, true, rva, symbol, ret_addr);
    if (state == nullptr) state = gfx_load_pointer(master, slot_offset);
    if (apply(master, state, 0) != 0) {
        stop_ex(StopKind::Invariant, rva, symbol, "unsupported state or wireframe active", ret_addr);
    }
}

int wrapper_set_blend(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitBlendSlotOffset,
                eu4::re::gfx::gfx_apply_blend, 0x15ea0bf, "_GfxSetBlendState", __builtin_return_address(0));
    return 1;
}
int wrapper_set_depth(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitDepthSlotOffset,
                eu4::re::gfx::gfx_apply_depth, 0x15ea261, "_GfxSetDepthStencilState", __builtin_return_address(0));
    return 1;
}
int wrapper_set_raster(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 0x15ea35a, "_GfxSetRasterizerState", __builtin_return_address(0));
    return 1;
}

void check_destroy_state(void *ptr, uint64_t rva, const char *sym, const void *ra) {
    if (ptr == nullptr) return;
    if (is_owned_master_header(ptr)) {
        stop_ex(StopKind::Invariant, rva, sym, "attempted destroy of master default header", ra);
    }
    stop_ex(StopKind::Boundary, rva, sym, "non-null state destruction outside E.3a", ra);
}
void wrapper_destroy_blend(void *p) { check_destroy_state(p, 0x15ec3dd, "_GfxDestroyBlendState", __builtin_return_address(0)); }
void wrapper_destroy_depth(void *p) { check_destroy_state(p, 0x15ec419, "_GfxDestroyDepthStencilState", __builtin_return_address(0)); }
void wrapper_destroy_raster(void *p) { check_destroy_state(p, 0x15ec42a, "_GfxDestroyRasterizerState", __builtin_return_address(0)); }

void wrapper_shutdown(void *master) {
    const void *ra = __builtin_return_address(0);
    if (pthread_main_np() == 0) {
        stop_ex(StopKind::Invariant, 0x15ea42c, "_GfxShutdown", "shutdown off main thread", ra);
    }
    pthread_mutex_lock(&g_report_lock);
    const MasterState mstate = g_rt.master_state;
    void *expected_master = g_rt.init.master;
    Eu4LiveMetalAdapter *expected_ctx = g_rt.init.ctx;
    pthread_mutex_unlock(&g_report_lock);

    if (mstate == MasterState::None || master == nullptr || master != expected_master) {
        stop_ex(StopKind::Invariant, 0x15ea42c, "_GfxShutdown", "invalid master or unowned pointer", ra);
    }
    const void *slot_ctx = gfx_load_pointer(master, eu4::re::gfx::kGfxInitBackendContextOffset);
    const bool was_active = (mstate == MasterState::Active);
    if (was_active ? (slot_ctx == nullptr || slot_ctx != expected_ctx) : (slot_ctx != nullptr || expected_ctx != nullptr)) {
        stop_ex(StopKind::Invariant, 0x15ea42c, "_GfxShutdown", "unexpected backend context at shutdown", ra);
    }

    eu4::re::gfx::GfxInitMetalState teardown_state{};
    __strong NSView *detach_child = nil;
    pthread_mutex_lock(&g_report_lock);
    g_rt.shutdown_entered = true;
    teardown_state = g_rt.init;
    g_rt.init = {};
    g_rt.master_state = MasterState::None;
    g_rt.primary_window = nullptr;
    detach_child = take_handoff_locked(false);
    @autoreleasepool { (void)append_event_locked("shutdown_entered", 0x15ea42c, "_GfxShutdown", ""); }
    pthread_mutex_unlock(&g_report_lock);

    eu4::re::gfx::gfx_init_teardown(master_slot(), &teardown_state);
    if (detach_child != nil) [detach_child removeFromSuperview];

    pthread_mutex_lock(&g_report_lock);
    g_rt.shutdown_completed = true;
    g_rt.status = was_active ? LiveStatus::Shutdown : LiveStatus::Failed;
    @autoreleasepool { (void)append_event_locked("shutdown_completed", 0x15ea42c, "_GfxShutdown", ""); }
    pthread_mutex_unlock(&g_report_lock);
}

int wrapper_reset(void *master) {
    require_active_master(master, false, 0x15ea46b, "_GfxReset", __builtin_return_address(0));
    return 1;
}

void wrapper_on_reset_master(void *master) {
    constexpr uint64_t rva = 0x15ea49b;
    const void *ra = __builtin_return_address(0);
    require_active_master(master, false, rva, "_GfxOnResetMasterContext", ra);
    using namespace eu4::re::gfx;
    if (gfx_apply_blend(master, gfx_load_pointer(master, kGfxInitBlendSlotOffset), 1) != 0 ||
        gfx_apply_depth(master, gfx_load_pointer(master, kGfxInitDepthSlotOffset), 1) != 0 ||
        gfx_apply_raster(master, gfx_load_pointer(master, kGfxInitRasterSlotOffset), 1) != 0) {
        stop_ex(StopKind::Invariant, rva, "_GfxOnResetMasterContext", "default state apply failed", ra);
    }
}

// ---------------------------------------------------------------------------
// Single-source GL import traps (__DATA,__interpose) & guarded entries
// ---------------------------------------------------------------------------

#define EU4_GL_IMPORTS(X)                                                                 \
    X(glAlphaFunc) X(glBegin) X(glBindTexture) X(glBlendFunc) X(glClear)                  \
    X(glClearColor) X(glColor4f) X(glColorMask) X(glCopyTexSubImage2D) X(glCullFace)      \
    X(glDeleteTextures) X(glDepthFunc) X(glDepthMask) X(glDisable) X(glDrawArrays)        \
    X(glDrawElements) X(glEnable) X(glEnd) X(glFrontFace) X(glGenTextures)                \
    X(glGetBooleanv) X(glGetError) X(glGetFloatv) X(glGetIntegerv) X(glGetString)         \
    X(glGetTexImage) X(glLineWidth) X(glLoadIdentity) X(glMatrixMode) X(glOrtho)          \
    X(glPixelStorei) X(glPolygonMode) X(glReadPixels) X(glScissor) X(glStencilFunc)       \
    X(glStencilMask) X(glStencilOp) X(glTexEnvf) X(glTexImage2D) X(glTexParameterf)       \
    X(glTexParameteri) X(glTexSubImage2D) X(glVertex2f) X(glViewport)

#define EU4_LIVE_GL_TRAP(name)                                                            \
    __attribute__((noinline)) static void trap_##name(void) {                             \
        stop_ex(StopKind::GlTrap, 0, #name, "imported GL entry reached",                  \
                __builtin_return_address(0));                                             \
    }
EU4_GL_IMPORTS(EU4_LIVE_GL_TRAP)
#undef EU4_LIVE_GL_TRAP

#define EU4_LIVE_INTERPOSE(name) {(const void *)trap_##name, (const void *)name},
__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} g_interpose[] __attribute__((section("__DATA,__interpose"))) = {
    EU4_GL_IMPORTS(EU4_LIVE_INTERPOSE)
};
#undef EU4_LIVE_INTERPOSE

#define EU4_GUARD_SITES(X)                                                                           \
    X(guard_create_blend, 0x15e9d11, "_GfxCreateBlendState", 6, kPrologue6R14, StopKind::Boundary)   \
    X(guard_create_depth, 0x15e9d61, "_GfxCreateDepthStencilState", 6, kPrologue6R14, StopKind::Boundary) \
    X(guard_create_raster, 0x15e9db2, "_GfxCreateRasterizerState", 6, kPrologue6R14, StopKind::Boundary) \
    X(guard_set_viewport, 0x15ea4f8, "_GfxSetViewPort", 8, kSetViewPort8, StopKind::Boundary)        \
    X(guard_clear, 0x15ea552, "_GfxClear", 6, kPrologue6, StopKind::Boundary)                        \
    X(guard_present, 0x15ea6cb, "_GfxPresent", 11, kPresent11, StopKind::Boundary)                   \
    X(guard_begin_scene, 0x15ea6df, "_GfxBeginScene", 6, kPrologue6, StopKind::Boundary)             \
    X(guard_set_prim, 0x15ea76f, "_GfxSetPrimitiveType", 6, kPrologue6Rbx, StopKind::Boundary)       \
    X(guard_draw, 0x15ea789, "_GfxDraw", 6, kPrologue6, StopKind::Boundary)                          \
    X(guard_draw_indexed, 0x15eaa77, "_GfxDrawIndexed", 6, kPrologue6, StopKind::Boundary)           \
    X(guard_draw_indexed_inst, 0x15eac9c, "_GfxDrawIndexedInstanced", 6, kPrologue6, StopKind::Boundary) \
    X(guard_draw_2d_lines, 0x15ead87, "_GfxDraw2dLines", 6, kPrologue6, StopKind::Boundary)          \
    X(guard_create_shader, 0x15eae97, "_GfxCreateShader", 5, kPrologue5, StopKind::Boundary)         \
    X(guard_add_vs, 0x15eafae, "_GfxAddVertexShader", 6, kPrologue6, StopKind::Boundary)             \
    X(guard_build_vs, 0x15eb352, "_GfxBuildAndAddVertexShader", 6, kPrologue6, StopKind::Boundary)   \
    X(guard_add_ps, 0x15eb425, "_GfxAddPixelShader", 6, kPrologue6, StopKind::Boundary)              \
    X(guard_build_ps, 0x15eb7ae, "_GfxBuildAndAddPixelShader", 6, kPrologue6, StopKind::Boundary)    \
    X(guard_link_shader, 0x15eb884, "_GfxLinkShader", 7, kLinkShader7, StopKind::Boundary)           \
    X(guard_destroy_shader, 0x15ebb1c, "_GfxDestroyShader", 5, kDestroyShader5, StopKind::Boundary)  \
    X(guard_set_shader, 0x15ebbb0, "_GfxSetShader", 6, kPrologue6, StopKind::Boundary)               \
    X(guard_create_vb, 0x15ebcb3, "_GfxCreateVertexBuffer", 6, kPrologue6, StopKind::Boundary)       \
    X(guard_destroy_vb, 0x15ebd4c, "_GfxDestroyVertexBuffer", 5, kDestroyVB5, StopKind::Boundary)    \
    X(guard_update_vb, 0x15ebd81, "_GfxUpdateVertexBuffer", 6, kPrologue6, StopKind::Boundary)       \
    X(guard_update_vb_multi, 0x15ebe5f, "_GfxUpdateVertexBufferMultiple", 6, kPrologue6, StopKind::Boundary) \
    X(guard_set_vbs, 0x15ebf41, "_GfxSetVertexBuffers", 6, kPrologue6, StopKind::Boundary)           \
    X(guard_create_ib, 0x15ec154, "_GfxCreateIndexBuffer", 6, kPrologue6, StopKind::Boundary)        \
    X(guard_destroy_ib, 0x15ec1e6, "_GfxDestroyIndexBuffer", 5, kDestroyIB5, StopKind::Boundary)     \
    X(guard_update_ib, 0x15ec23c, "_GfxUpdateIndexBuffer", 6, kPrologue6R14, StopKind::Boundary)     \
    X(guard_set_ib, 0x15ec28e, "_GfxSetIndexBuffer", 5, kSetIB5, StopKind::Boundary)                 \
    X(guard_init_tex, 0x15ec43b, "_GfxInitializeTexture", 6, kPrologue6, StopKind::Boundary)         \
    X(guard_create_tex, 0x15ec61d, "_GfxCreateTexture", 6, kPrologue6, StopKind::Boundary)           \
    X(guard_update_tex, 0x15ec66f, "_GfxUpdateTexture", 9, kUpdateTex9, StopKind::Boundary)          \
    X(guard_gen_mips, 0x15ec6fd, "_GfxGenerateMipMaps", 5, kGenMips5, StopKind::Boundary)           \
    X(guard_update_tex_rect, 0x15ec72f, "_GfxUpdateTextureRectangle", 6, kPrologue6, StopKind::Boundary) \
    X(guard_clear_tex, 0x15ec836, "_GfxClearTexture", 9, kClearTex9, StopKind::Boundary)             \
    X(guard_init_rt, 0x15ec8e2, "_GfxInitializeRenderTargetTexture", 6, kPrologue6, StopKind::Boundary) \
    X(guard_create_rt, 0x15ecb7f, "_GfxCreateRenderTargetTexture", 6, kPrologue6, StopKind::Boundary) \
    X(guard_set_tex, 0x15ecbf2, "_GfxSetTextures", 6, kPrologue6, StopKind::Boundary)                \
    X(guard_resolve, 0x15ece13, "_GfxResolve", 5, kResolve5, StopKind::Boundary)                     \
    X(guard_resolve_tex, 0x15ece63, "_GfxResolveTexture", 6, kPrologue6, StopKind::Boundary)         \
    X(guard_create_sampler, 0x15ecf12, "_GfxCreateSampler", 6, kPrologue6, StopKind::Boundary)       \
    X(guard_set_rt, 0x15ed004, "_GfxSetRenderTarget", 6, kPrologue6, StopKind::Boundary)             \
    X(guard_set_scissor, 0x15ed0aa, "_GfxSetScissorRectangle", 8, kSetScissor8, StopKind::Boundary)  \
    X(guard_screenshot, 0x15ed1b5, "_GfxWriteScreenshot", 6, kPrologue6, StopKind::Boundary)         \
    X(guard_write_tga, 0x15ed272, "_GfxWriteTextureAsTGA", 9, kWriteTGA9, StopKind::Boundary)        \
    X(guard_get_tex_buf, 0x15ed31d, "_GfxGetTextureBuffer", 5, kGetTexBuf5, StopKind::Boundary)      \
    X(guard_sdl_gl_load, 0x1359a60, "_SDL_GL_LoadLibrary_REAL", 6, kPrologue6Rbx, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_ctx, 0x135d970, "_SDL_GL_CreateContext_REAL", 6, kPrologue6R14, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_make, 0x135cd80, "_SDL_GL_MakeCurrent_REAL", 6, kPrologue6, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_del, 0x135dc30, "_SDL_GL_DeleteContext_REAL", 6, kPrologue6Rbx, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_swapiv, 0x135daf0, "_SDL_GL_SetSwapInterval_REAL", 6, kPrologue6Rbx, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_proc, 0x135cf70, "_SDL_GL_GetProcAddress_REAL", 7, kGetProcAddr7, StopKind::ProhibitedGL) \
    X(guard_sdl_gl_swapwin, 0x135dba0, "_SDL_GL_SwapWindow_REAL", 6, kPrologue6Rbx, StopKind::ProhibitedGL) \
    X(guard_nsgl_proc, 0x15d25a2, "_NSGLGetProcAddress", 6, kPrologue6Rbx, StopKind::ProhibitedGL)   \
    X(guard_glew_init, 0x15d2708, "_glewInit", 5, kPopRbp5, StopKind::ProhibitedGL)                  \
    X(guard_sdl_create_renderer, 0x12e15c0, "_SDL_CreateRenderer_REAL", 6, kPrologue6, StopKind::ProhibitedGL)

constexpr uint8_t kPrologue6[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
constexpr uint8_t kPrologue6Rbx[6] = {0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
constexpr uint8_t kPrologue6R14[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
constexpr uint8_t kPrologue5[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
constexpr uint8_t kPopRbp5[5] = {0x55, 0x48, 0x89, 0xe5, 0x5d};
constexpr uint8_t kLinkShader7[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xf7};
constexpr uint8_t kGetProcAddr7[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xfe};
constexpr uint8_t kDestroyShader5[5] = {0x48, 0x85, 0xff, 0x74, 0x1c};
constexpr uint8_t kDestroyState7[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x85, 0xff};
constexpr uint8_t kPresent11[11] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0xbf, 0x78, 0x01, 0x00, 0x00};
constexpr uint8_t kCreateWin11[11] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0x05, 0x5d, 0x76, 0xaf, 0x00};
constexpr uint8_t kSetViewPort8[8] = {0x55, 0x48, 0x89, 0xe5, 0xf3, 0x0f, 0x6f, 0x06};
constexpr uint8_t kClearTex9[9] = {0x48, 0x85, 0xff, 0x0f, 0x84, 0xa2, 0x00, 0x00, 0x00};
constexpr uint8_t kSetScissor8[8] = {0x55, 0x48, 0x89, 0xe5, 0x0f, 0xbf, 0x56, 0x04};
constexpr uint8_t kDestroyVB5[5] = {0x48, 0x85, 0xff, 0x74, 0x2f};
constexpr uint8_t kDestroyIB5[5] = {0x48, 0x85, 0xff, 0x74, 0x50};
constexpr uint8_t kSetIB5[5] = {0x48, 0x85, 0xf6, 0x74, 0x28};
constexpr uint8_t kUpdateTex9[9] = {0x4d, 0x85, 0xc9, 0x0f, 0x84, 0x84, 0x00, 0x00, 0x00};
constexpr uint8_t kGenMips5[5] = {0x48, 0x85, 0xf6, 0x74, 0x2c};
constexpr uint8_t kResolve5[5] = {0x48, 0x85, 0xf6, 0x74, 0x4a};
constexpr uint8_t kWriteTGA9[9] = {0x48, 0x85, 0xff, 0x0f, 0x84, 0x9f, 0x00, 0x00, 0x00};
constexpr uint8_t kGetTexBuf5[5] = {0x48, 0x85, 0xff, 0x74, 0x65};

#define EU4_LIVE_GUARD(fn, rva, sym, len, pfx, kind)                                      \
    __attribute__((noinline)) static void fn(void) {                                      \
        stop_ex((kind), (rva), (sym), "guarded engine/GL entry reached",                  \
                __builtin_return_address(0));                                             \
    }
EU4_GUARD_SITES(EU4_LIVE_GUARD)
#undef EU4_LIVE_GUARD

}  // namespace

const Eu4LiveSite *eu4_live_sites(int *count) {
    // The attributed constructor can run before C++ global initializers.
    // Materialize the inventory here before any constructor reads it.
#define FN_PTR(f) reinterpret_cast<void (*)(void)>(f)
#define EU4_GUARD_ROW(fn, rva, sym, len, pfx, kind) \
        {(rva), (sym), (len), (pfx), 0, "guard", stop_str(kind), FN_PTR(fn)},
#define EU4_TRAP_ROW(name) {0, #name, 0, nullptr, 0, "gl_trap", "prohibited_gl_dependency", FN_PTR(trap_##name)},
    static const Eu4LiveSite sites[] = {
        {0x15ed388, "_GfxGetGraphicsSettings", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_settings)},
        {0x15e8ea0, "_GfxInit", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_init)},
        {0x15ea0bf, "_GfxSetBlendState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_set_blend)},
        {0x15ea261, "_GfxSetDepthStencilState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_set_depth)},
        {0x15ea35a, "_GfxSetRasterizerState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_set_raster)},
        {0x15ec3dd, "_GfxDestroyBlendState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_blend)},
        {0x15ec419, "_GfxDestroyDepthStencilState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_depth)},
        {0x15ec42a, "_GfxDestroyRasterizerState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_raster)},
        {0x15ea42c, "_GfxShutdown", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_shutdown)},
        {0x15ea46b, "_GfxReset", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_reset)},
        {0x15ea49b, "_GfxOnResetMasterContext", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_on_reset_master)},
        {0x12cadf0, "_SDL_CreateWindow", 11, kCreateWin11, 0, "replacement", "replacement", FN_PTR(wrapper_sdl_create_window)},
        {0x13cc1e4, "SDL_GL_SetSwapInterval callsite", 5, nullptr, 0x12cb110, "callsite", "replacement", FN_PTR(wrapper_swap_interval)},
        {0x13cc309, "SDL_CreateRenderer splash callsite", 5, nullptr, 0x12ca0d0, "callsite", "replacement", FN_PTR(wrapper_create_renderer_splash)},
        EU4_GUARD_SITES(EU4_GUARD_ROW)
        EU4_GL_IMPORTS(EU4_TRAP_ROW)
    };
#undef EU4_TRAP_ROW
#undef EU4_GUARD_ROW
#undef FN_PTR
    if (count != nullptr) *count = static_cast<int>(sizeof sites / sizeof sites[0]);
    return sites;
}

namespace {


// ---------------------------------------------------------------------------
// Configuration & pinned Mach-O admission
// ---------------------------------------------------------------------------

bool load_request(const char *path) {
    g_request = {};
    if (path == nullptr || path[0] == '\0') return false;
    @autoreleasepool {
        NSData *data = [NSData dataWithContentsOfFile:@(path)];
        if (data == nil || !eu4_sha256_bytes(data.bytes, data.length, g_request.request_sha256)) return false;
        id obj = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        NSDictionary *dict = [obj isKindOfClass:NSDictionary.class] ? obj : nil;
        char schema[32] = "";
        if (dict == nil || dict.count != 4 || !eu4_io_name(dict, @"schema", schema, sizeof schema) ||
            std::strcmp(schema, "eu4-metal-live/v1") != 0 ||
            !eu4_io_name(dict, @"report_path", g_request.report_path, sizeof g_request.report_path) ||
            g_request.report_path[0] == '\0' ||
            !eu4_is_sha256_string(dict[@"executable_sha256"]) || !eu4_is_sha256_string(dict[@"library_sha256"]) ||
            !eu4_io_name(dict, @"executable_sha256", g_request.executable_sha256, sizeof g_request.executable_sha256) ||
            !eu4_io_name(dict, @"library_sha256", g_request.library_sha256, sizeof g_request.library_sha256)) {
            return false;
        }
        g_request.valid = true;
        return true;
    }
}

bool is_eu4_executable(const char *path) {
    const char *base = std::strrchr(path, '/');
    return std::strcmp(base != nullptr ? base + 1 : path, "eu4") == 0;
}

bool verify_pinned_macho() {
    if (!g_identity.image_matched || g_identity.image_base == 0 || !is_eu4_executable(g_identity.executable)) {
        return false;
    }
    const auto *header = reinterpret_cast<const struct mach_header_64 *>(g_identity.image_base);
    if (header->magic != MH_MAGIC_64 || header->filetype != MH_EXECUTE || header->cputype != CPU_TYPE_X86_64) {
        return false;
    }
    bool uuid_ok = false, text_ok = false;
    const uint8_t *cursor = reinterpret_cast<const uint8_t *>(header + 1);
    const uint8_t *end = cursor + header->sizeofcmds;
    for (uint32_t i = 0; i < header->ncmds && cursor + sizeof(load_command) <= end; i++) {
        const auto *cmd = reinterpret_cast<const load_command *>(cursor);
        if (cmd->cmdsize < sizeof(load_command) || cursor + cmd->cmdsize > end) return false;
        if (cmd->cmd == LC_UUID && cmd->cmdsize >= sizeof(uuid_command)) {
            uuid_ok = std::memcmp(reinterpret_cast<const uuid_command *>(cursor)->uuid, kPinnedUuid, 16) == 0;
        } else if (cmd->cmd == LC_SEGMENT_64 && cmd->cmdsize >= sizeof(segment_command_64)) {
            const auto *seg = reinterpret_cast<const segment_command_64 *>(cursor);
            if (std::strncmp(seg->segname, "__TEXT", sizeof seg->segname) == 0 && seg->vmaddr == 0x100000000ULL &&
                seg->fileoff == 0 && (seg->initprot & (VM_PROT_READ | VM_PROT_EXECUTE)) == (VM_PROT_READ | VM_PROT_EXECUTE) &&
                cmd->cmdsize >= sizeof(*seg) + seg->nsects * sizeof(section_64)) {
                const auto *sects = reinterpret_cast<const section_64 *>(seg + 1);
                for (uint32_t s = 0; s < seg->nsects; s++) {
                    if (std::strncmp(sects[s].sectname, "__text", sizeof sects[s].sectname) == 0 &&
                        sects[s].addr >= seg->vmaddr && sects[s].addr + sects[s].size <= seg->vmaddr + seg->vmsize) {
                        g_text_start = static_cast<size_t>(sects[s].addr - seg->vmaddr);
                        g_text_end = g_text_start + static_cast<size_t>(sects[s].size);
                        text_ok = g_text_end > g_text_start;
                    }
                }
            }
        }
        cursor += cmd->cmdsize;
    }
    g_exec_identity_verified = uuid_ok && text_ok;
    return g_exec_identity_verified;
}

bool resolve_sdl() {
    g_sdl_get_window_flags = reinterpret_cast<SdlGetWindowFlagsFn>(dlsym(RTLD_DEFAULT, "SDL_GetWindowFlags"));
    g_sdl_get_window_from_id = reinterpret_cast<SdlGetWindowFromIdFn>(dlsym(RTLD_DEFAULT, "SDL_GetWindowFromID"));
    g_sdl_get_window_size = reinterpret_cast<SdlGetWindowSizeFn>(dlsym(RTLD_DEFAULT, "SDL_GetWindowSize"));
    g_sdl_get_version = reinterpret_cast<SdlGetVersionFn>(dlsym(RTLD_DEFAULT, "SDL_GetVersion"));
    g_sdl_get_wm_info = reinterpret_cast<SdlGetWmInfoFn>(dlsym(RTLD_DEFAULT, "SDL_GetWindowWMInfo"));
    return g_sdl_get_window_flags && g_sdl_get_window_from_id && g_sdl_get_window_size &&
           g_sdl_get_version && g_sdl_get_wm_info;
}

__attribute__((noreturn)) void fail_request(StopKind kind, uint32_t rva, const char *reason) {
    if (g_request.valid && g_request.report_path[0] != '\0') {
        pthread_mutex_lock(&g_report_lock);
        g_rt.boundary_kind = g_rt.boundary_disp = kind;
        std::snprintf(g_rt.boundary, sizeof g_rt.boundary, "eu4_metal_live");
        g_rt.status = LiveStatus::Failed;
        @autoreleasepool { (void)append_event_locked(stop_str(kind), rva, "eu4_metal_live", reason); }
        pthread_mutex_unlock(&g_report_lock);
    }
    std::fprintf(stderr, "eu4_metal_live: %s\n", reason);
    _exit(1);
}

}  // namespace

__attribute__((constructor)) static void eu4_live_constructor(void) {
    int site_count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&site_count);
#ifdef EU4_LIVE_TESTING
    if (site_count == 0 || sites[0].rva == 0) {
        std::fprintf(stderr, "eu4_metal_live: patch inventory unavailable in constructor\n");
        _exit(1);
    }
#endif
    const char *config_path = std::getenv("EU4_METAL_LIVE_CONFIG");
    if (config_path == nullptr) {
        char exe[EU4_PATH_CAP] = "";
        if (eu4_current_executable(exe, sizeof exe) && is_eu4_executable(exe)) {
            std::fprintf(stderr, "eu4_metal_live: missing EU4_METAL_LIVE_CONFIG\n");
            _exit(1);
        }
        return;  // Non-eu4 test binaries leave binary patches inactive with GL traps active.
    }
    if (!load_request(config_path)) {
        std::fprintf(stderr, "eu4_metal_live: invalid live request at %s\n", config_path);
        _exit(1);
    }
    const char *id_reason = nullptr;
    if (!eu4_collect_process_identity(reinterpret_cast<const void *>(&eu4_live_sites), &g_identity, &id_reason)) {
        fail_request(StopKind::ShimFailed, 0, id_reason ? id_reason : "process identity unavailable");
    }
    if (pthread_main_np() == 0) fail_request(StopKind::ShimFailed, 0, "constructor must run on main thread");
    if (std::strcmp(g_identity.executable_sha256, g_request.executable_sha256) != 0) {
        fail_request(StopKind::ShimFailed, 0, "executable_identity_mismatch");
    }
    if (std::strcmp(g_identity.library_sha256, g_request.library_sha256) != 0) {
        fail_request(StopKind::ShimFailed, 0, "library_identity_mismatch");
    }
    if (!verify_pinned_macho()) {
        fail_request(StopKind::ShimFailed, 0, "loaded image failed pinned EU4 UUID or __text check");
    }
    g_image = reinterpret_cast<const uint8_t *>(g_identity.image_base);
    if (!resolve_sdl()) fail_request(StopKind::ShimFailed, 0, "SDL window-info symbols unavailable");
    int failed = -1;
    if (!eu4_patch_install(&g_tx, g_image, g_text_start, g_text_end, sites, site_count, nullptr, nullptr, &failed)) {
        if (failed >= 0 && failed < site_count) {
            char msg[256];
            std::snprintf(msg, sizeof msg, "patch verification failed: %s @ 0x%x", sites[failed].symbol, sites[failed].rva);
            fail_request(StopKind::PatchFailed, sites[failed].rva, msg);
        }
        fail_request(StopKind::PatchFailed, 0, "patch transaction install failed (restored)");
    }
    record_event("shim_installed", 0, "eu4_metal_live", "patch_bytes_verified");
}

#ifdef EU4_LIVE_TESTING
extern "C" {
void eu4_live_test_set_stop_terminate(void (*terminate)(void)) { g_stop_terminate = terminate; }
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path) {
    pthread_mutex_lock(&g_report_lock);
    g_stopping.store(false);
    g_rt = LiveRuntime{};
    g_rt.master_state = active ? MasterState::Active : MasterState::None;
    g_rt.init_attempted = g_rt.init_succeeded = init_ok;
    g_rt.handoff_verified = handoff_ok;
    g_request.valid = report_path != nullptr && report_path[0] != '\0';
    if (g_request.valid) {
        std::snprintf(g_request.report_path, sizeof g_request.report_path, "%s", report_path);
        std::memset(g_request.request_sha256, 'a', 64);
        g_request.request_sha256[64] = '\0';
    }
    const char *reason = nullptr;
    eu4_collect_process_identity(reinterpret_cast<const void *>(&eu4_live_sites), &g_identity, &reason);
    pthread_mutex_unlock(&g_report_lock);
}
void eu4_live_test_set_witness(void *master, const void *slot, const void *window, void *adapter, void *layer) {
    NSDictionary *witness = capture_init_witness(master, slot, window,
                                                 static_cast<Eu4LiveMetalAdapter *>(adapter),
                                                 (__bridge CAMetalLayer *)layer);
    pthread_mutex_lock(&g_report_lock);
    g_rt.init.master = master;
    g_rt.init_witness = witness;
    pthread_mutex_unlock(&g_report_lock);
}
bool eu4_live_test_write_report(void) {
    pthread_mutex_lock(&g_report_lock);
    bool ok = write_report_locked();
    pthread_mutex_unlock(&g_report_lock);
    return ok;
}
}
#endif

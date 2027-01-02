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
#include <mach/mach_vm.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>

#include <algorithm>
#include <atomic>
#include <cstddef>
#include <cstring>
#include <string>
#include <vector>

#include "engine/gfx_clear.hpp"
#include "engine/gfx_init_metal.hpp"
#include "engine/gfx_set_depth_state.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "adapter_metal_common.h"
#include "eu4_metal_live.h"
#include "live/gl_live_runtime.h"
#include "live/live_patch.h"
#include "live/readable_range.h"
#include "live/metal_live_adapter.h"
#include "metal/backend.h"
#include "metal/shader_translate.h"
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
    None, Boundary, PrematureStop, ProhibitedGL, GlTrap, Invariant,
    ExecutionFailed, ShimFailed, PatchFailed
};

const char *status_str(LiveStatus s) {
    static constexpr const char *kNames[] = {"installed", "initialized", "stopped", "shutdown", "failed"};
    return kNames[static_cast<size_t>(s)];
}

const char *stop_str(StopKind k) {
    static constexpr const char *kNames[] = {
        "", "expected_unsupported_engine_boundary", "premature_stop",
        "prohibited_gl_dependency", "gl_trap", "engine_invariant_failure",
        "execution_failed", "shim_failed", "patch_failed",
    };
    return kNames[static_cast<size_t>(k)];
}

struct Eu4LiveRequest {
    char report_path[1024];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    char checkpoint_out_dir[1024];
    char prepared_programs_dir[1024];
    char prepared_association_sha256[65];
    Eu4LiveMetalConfig config = {};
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
    uint64_t texture_init_invocations = 0;
    NSMutableArray *events = nil;
    NSDictionary *init_witness = nil;
    Eu4LiveMetalReport final_report = {};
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

/* Engine state headers created by the replacement `_GfxCreate*State` entries.
 * They are ordinary `operator new` blocks owned by the engine; the registry
 * separates them from master-owned default headers at destruction. */
std::vector<void *> g_created_states;  // guarded by g_report_lock

bool remember_created_state_locked(void *header) {
    if (header == nullptr) return false;
    try {
        g_created_states.push_back(header);
    } catch (...) {
        return false;
    }
    return true;
}

bool take_created_state_locked(void *header) {
    for (size_t i = 0; i < g_created_states.size(); i++) {
        if (g_created_states[i] != header) continue;
        g_created_states[i] = g_created_states.back();
        g_created_states.pop_back();
        return true;
    }
    return false;
}

/* One engine attribute-link record, decoded once for prepared association. */
constexpr size_t kEngineAttributeCap = 64;
struct EngineAttribute {
    char name[EU4_NAME_CAP] = "";
    uint32_t index = 0;
    uint32_t location = 0;
    uint32_t components = 0;
    uint32_t gl_type = 0;
    uint32_t element_offset = 0;
    uint32_t slot = 0;
    uint32_t divisor = 0;
    bool normalized = false;
};

struct EngineAttributeLayout {
    EngineAttribute records[kEngineAttributeCap] = {};
    size_t count = 0;
    uint8_t raw[kEngineAttributeCap * eu4::re::gfx::kGfxShaderAttributeStride] = {};
    char canonical_sha256[65] = "";
};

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
        Eu4LiveMetalReport live = g_rt.final_report;
        if (g_rt.init.ctx) eu4_live_metal_get_report(g_rt.init.ctx, &live);
        payload[@"ops_executed"] = @(live.ops_executed);
        payload[@"terminal_failure"] = @(live.terminal_failure);
        payload[@"checkpoint_reached"] = @(live.checkpoint_reached);
        payload[@"checkpoint_image"] = ns_str_or_null(live.checkpoint_image);
        payload[@"checkpoint_image_sha256"] =
            ns_str_or_null(live.checkpoint_image_sha256);
        payload[@"present_count"] = @(live.present_count);
        NSMutableArray *frames = [NSMutableArray arrayWithCapacity:live.frame_count];
        for (uint32_t i = 0; i < live.frame_count; ++i) {
            const Eu4LiveMetalFrame &frame = live.frames[i];
            [frames addObject:@{@"index": @(frame.index), @"width": @(frame.width),
                @"height": @(frame.height), @"layout": @"BGRA8", @"origin": @"top_left",
                @"caller_rva": rva_hex_or_null(frame.caller_rva != 0, frame.caller_rva),
                @"file": @(frame.file), @"sha256": @(frame.sha256)}];
        }
        payload[@"presented_frames"] = frames;
        if (live.direct_observed) {
            const Eu4LiveMetalDirectObservation &item = live.direct;
            NSMutableDictionary *direct = [@{
                @"operation": @(item.operation),
                @"width": @(item.width), @"height": @(item.height),
                @"layout": @(item.layout),
                @"origin": item.top_left ? @"top_left" : @"lower_left",
                @"caller_rva": rva_hex_or_null(item.caller_rva != 0, item.caller_rva),
                @"clear_invocation": @(item.clear_invocation),
                @"file": @(item.file), @"sha256": @(item.sha256)} mutableCopy];
            if (item.texture_destination) {
                direct[@"texture"] = @(item.target);
                direct[@"level"] = @(item.level);
            } else direct[@"target"] = @(item.target);
            payload[@"direct_observation"] = direct;
            payload[@"direct_window"] = @{
                @"start": @(live.direct_window_start),
                @"submissions": @(live.direct_window_submissions),
                @"caller_rva": rva_hex_or_null(live.direct_window_caller != 0,
                                               live.direct_window_caller)};
        }
        payload[@"direct_failed"] = @(live.direct_failed);
        const auto &dst = live.destination;
        if (dst.occurrence) {
            payload[@"destination"] = @{@"caller_rva": @(dst.caller), @"occurrence": @(dst.occurrence),
                @"function": @"_GfxResolve", @"resource": @"destination", @"phase": @"after",
                @"texture": @(dst.texture), @"level": @0, @"native": @"metal_incremental_resolve_texture",
                @"width": @(dst.width), @"height": @(dst.height), @"samples": @(dst.samples),
                @"format": @(dst.format), @"layout": dst.bgra ? @"BGRA8" : @"RGBA8",
                @"origin": @"lower_left",
                @"file": @"destination-post.bgra", @"sha256": @(dst.sha256),
                @"source_width": @(dst.source_width), @"source_height": @(dst.source_height),
                @"source_format": @(dst.source_format), @"source_samples": @(dst.source_samples),
                @"resolve_width": @(dst.resolve_width), @"resolve_height": @(dst.resolve_height),
                @"source_drawable": @(dst.source_drawable ? YES : NO),
                @"source_before_sha256": dst.source_before_valid
                    ? @(dst.source_before_sha256) : [NSNull null],
                @"destination_before_sha256": dst.destination_before_valid
                    ? @(dst.destination_before_sha256) : [NSNull null]};
        }
        if (live.workload_sha256[0]) {
            payload[@"workload_sha256"] = @(live.workload_sha256);
            payload[@"workload_operations"] = @(live.workload_operations);
        }
        if (live.workload_problem[0]) payload[@"workload_problem"] = @(live.workload_problem);
        payload[@"deadline_exceeded"] = @(live.deadline_exceeded ? YES : NO);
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
    constexpr NSUInteger kEventCap = 64;
    if (g_rt.events.count >= kEventCap) [g_rt.events removeObjectAtIndex:0];
    [g_rt.events addObject:@{
        @"kind" : @(kind ? kind : ""),
        @"symbol" : @(symbol ? symbol : ""),
        @"rva" : @(rva),
        @"t_ms" : @(now_ms()),
        @"reason" : @(reason ? reason : ""),
    }];
    return write_report_locked();
}

void record_event(const char *kind, uint64_t rva, const char *symbol, const char *reason) {
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool { (void)append_event_locked(kind, rva, symbol, reason); }
    pthread_mutex_unlock(&g_report_lock);
}

void publish_report() {
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool { (void)write_report_locked(); }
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
    if (eu4_gl_live_shadow_trap) {
        eu4_gl_live_record_shadow_failure(reason);
        throw Eu4GlLiveFailure{};
    }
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
    if (eu4_live_metal_adopt(layer, &g_request.config, &st.ctx, reason,
                             sizeof reason) != EU4_OK) {
        return fail_with_master(reason);
    }
    eu4_live_metal_set_backbuffer(st.ctx, static_cast<uint32_t>(width),
                                  static_cast<uint32_t>(height), 1);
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

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_blend_state(void *handle, void *state) {
    constexpr uint64_t rva = 0x15ea0bf;
    const void *ra = __builtin_return_address(0);
    using namespace eu4::re::gfx;
    void *master = require_active_master(handle, true, rva,
                                         "_GfxSetBlendState", ra);
    if (state == nullptr) {
        state = const_cast<void *>(gfx_load_pointer(
            master, kGfxInitBlendSlotOffset));
    }
    if (!eu4_live_range_readable(master, kGfxInitMasterSize) ||
        state == nullptr ||
        !eu4_live_range_readable(state, 0x24)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetBlendState",
                "the blend state or master is unreadable", ra);
    }
    // Exclusive Metal has no GL state to toggle; preserve the original
    // master snapshot store that the draw seam consumes.
    std::memcpy(static_cast<uint8_t *>(master) +
                    kGfxInitBlendSnapshotOffset,
                state, 0x24);
}
void metal_depth_noop_bool(void *, bool) {}
void metal_depth_noop_u32(void *, uint32_t) {}
void metal_depth_noop_stencil_func(void *, uint32_t, uint32_t) {}
void metal_depth_noop_stencil_op(void *, uint32_t, uint32_t, uint32_t) {}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_depth_state(void *handle, void *state) {
    using namespace eu4::re::gfx;
    const void *ret_addr = __builtin_return_address(0);
    void *master = require_active_master(handle, true, 0x15ea261,
                                         "_GfxSetDepthStencilState", ret_addr);
    if (state == nullptr) {
        state = gfx_load_pointer(master, kGfxInitDepthSlotOffset);
    }
    if (state == nullptr ||
        !eu4_live_range_readable(state, kGfxDepthSnapshotSize) ||
        !eu4_live_range_readable(master, kGfxDepthMasterExtent)) {
        stop_ex(StopKind::Boundary, 0x15ea261, "_GfxSetDepthStencilState",
                "the depth-state header or master is unreadable", ret_addr);
    }
    const GfxDepthStateEffects effects = {
        nullptr, metal_depth_noop_bool, metal_depth_noop_bool,
        metal_depth_noop_u32, metal_depth_noop_bool, metal_depth_noop_u32,
        metal_depth_noop_stencil_func, metal_depth_noop_stencil_op};
    char reason[192] = "";
    if (gfx_set_depth_state(reinterpret_cast<void *const *>(handle), state,
                            &effects, reason, sizeof reason) != EU4_OK) {
        stop_ex(StopKind::Boundary, 0x15ea261, "_GfxSetDepthStencilState",
                reason[0] ? reason : "the depth-state update was refused", ret_addr);
    }
}
extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_rasterizer_state(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 0x15ea35a, "_GfxSetRasterizerState", __builtin_return_address(0));
}

Eu4LiveMetalAdapter *active_adapter() {
    pthread_mutex_lock(&g_report_lock);
    Eu4LiveMetalAdapter *adapter =
        g_rt.master_state == MasterState::Active ? g_rt.init.ctx : nullptr;
    pthread_mutex_unlock(&g_report_lock);
    return adapter;
}

void *require_active_adapter(uint64_t rva, const char *symbol, const void *ra) {
    Eu4LiveMetalAdapter *adapter = active_adapter();
    if (adapter == nullptr) {
        stop_ex(StopKind::Invariant, rva, symbol, "no active backend adapter", ra);
    }
    return adapter;
}

template <typename Create>
void *create_engine_state(void *handle, const void *description,
                          size_t description_size, uint64_t rva,
                          const char *symbol, const void *ra, Create create) {
    require_active_master(handle, false, rva, symbol, ra);
    if (!eu4_live_range_readable(description, description_size)) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the state descriptor range is unreadable", ra);
    }
    void *header = create(description);
    pthread_mutex_lock(&g_report_lock);
    const bool remembered = remember_created_state_locked(header);
    pthread_mutex_unlock(&g_report_lock);
    if (!remembered) {
        if (header != nullptr) eu4::re::gfx::gfx_destroy_state(header);
        stop_ex(StopKind::Invariant, rva, symbol, "state header could not be registered", ra);
    }
    return header;
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_rasterizer_state(void *handle, const void *description) {
    return create_engine_state(handle, description, eu4::re::gfx::kGfxRasterDescriptorSize, 0x15e9db2, "_GfxCreateRasterizerState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_rasterizer_state);
}

void store_u32_at(void *base, size_t offset, uint32_t value);

constexpr uint32_t kRvaGlVbCount = 0x223857c;
constexpr uint32_t kRvaGlIbCount = 0x2238584;

void adjust_vb_count(int delta) {
    if (g_image == nullptr) return;
    auto *count = reinterpret_cast<int32_t *>(
        const_cast<uint8_t *>(g_image) + kRvaGlVbCount);
    *count += delta;
}

void adjust_ib_count(int delta) {
    if (g_image == nullptr) return;
    auto *count = reinterpret_cast<int32_t *>(
        const_cast<uint8_t *>(g_image) + kRvaGlIbCount);
    *count += delta;
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_vertex_buffer(void *handle, const void *data, uint32_t size,
                                          uint32_t stride, uint32_t usage,
                                          const char *name) {
    constexpr uint64_t rva = 0x15ebcb3;
    const void *ra = __builtin_return_address(0);
    (void)usage;
    (void)name;
    require_active_master(handle, false, rva, "_GfxCreateVertexBuffer", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxCreateVertexBuffer", ra));
    const uint64_t bytes = static_cast<uint64_t>(size) * stride;
    if (bytes > UINT32_MAX) {
        stop_ex(StopKind::Invariant, rva, "_GfxCreateVertexBuffer",
                "vertex buffer byte count overflows the admitted extent", ra);
    }
    auto *header = static_cast<uint8_t *>(
        ::operator new(eu4::re::gfx::kGfxVertexBufferHeaderSize, std::nothrow));
    if (header == nullptr) {
        stop_ex(StopKind::Invariant, rva, "_GfxCreateVertexBuffer",
                "vertex buffer header allocation failed", ra);
    }
    std::memset(header, 0, eu4::re::gfx::kGfxVertexBufferHeaderSize);
    store_u32_at(header, eu4::re::gfx::kGfxVertexBufferStrideOffset, stride);
    store_u32_at(header, eu4::re::gfx::kGfxVertexBufferCountOffset, size);
    /* A null source is an allocation without established contents. The
     * zero-filled backing is live storage, not a claim that the original
     * resource contained zeros; a consumer must not read it before an update. */
    uint8_t *staging = nullptr;
    const uint8_t *payload = static_cast<const uint8_t *>(data);
    if (payload != nullptr && !eu4_live_range_readable(payload, static_cast<size_t>(bytes))) {
        ::operator delete(header);
        stop_ex(StopKind::Boundary, rva, "_GfxCreateVertexBuffer",
                "the vertex payload range is unreadable", ra);
    }
    if (payload == nullptr && bytes != 0) {
        staging = static_cast<uint8_t *>(calloc(1, static_cast<size_t>(bytes)));
        if (staging == nullptr) {
            ::operator delete(header);
            stop_ex(StopKind::Invariant, rva, "_GfxCreateVertexBuffer",
                    "vertex buffer staging allocation failed", ra);
        }
        payload = staging;
    }
    uint32_t index = EU4_NO_BUFFER;
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_create_buffer(
        adapter, header, Eu4Bytes{payload, static_cast<size_t>(bytes)}, false,
        &index, reason, sizeof reason);
    free(staging);
    if (status != EU4_OK) {
        ::operator delete(header);
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxCreateVertexBuffer",
                reason[0] ? reason : "vertex buffer creation failed", ra);
    }
    store_u32_at(header, eu4::re::gfx::kGfxVertexBufferIdentityOffset, index);
    adjust_vb_count(1);
    return header;
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_index_buffer(void *handle, const void *data,
                                         uint32_t count) {
    constexpr uint64_t rva = 0x15ec154;
    const void *ra = __builtin_return_address(0);
    (void)handle;
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxCreateIndexBuffer", ra));
    const uint64_t bytes = static_cast<uint64_t>(count) * 2u;
    uint8_t *staging = nullptr;
    const uint8_t *payload = static_cast<const uint8_t *>(data);
    if (payload != nullptr && bytes != 0 &&
        !eu4_live_range_readable(payload, static_cast<size_t>(bytes))) {
        stop_ex(StopKind::Boundary, rva, "_GfxCreateIndexBuffer",
                "the index payload range is unreadable", ra);
    }
    if (payload == nullptr && bytes != 0) {
        staging = static_cast<uint8_t *>(calloc(1, static_cast<size_t>(bytes)));
        if (staging == nullptr) {
            stop_ex(StopKind::Invariant, rva, "_GfxCreateIndexBuffer",
                    "index buffer staging allocation failed", ra);
        }
        payload = staging;
    }
    auto *header = static_cast<uint8_t *>(::operator new(8, std::nothrow));
    if (header == nullptr) {
        free(staging);
        stop_ex(StopKind::Invariant, rva, "_GfxCreateIndexBuffer",
                "index buffer header allocation failed", ra);
    }
    std::memset(header, 0, 8);
    store_u32_at(header, 0, count);
    uint32_t index = EU4_NO_BUFFER;
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_create_buffer(
        adapter, header, Eu4Bytes{payload, static_cast<size_t>(bytes)}, true,
        &index, reason, sizeof reason);
    free(staging);
    if (status != EU4_OK) {
        ::operator delete(header);
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxCreateIndexBuffer",
                reason[0] ? reason : "index buffer creation failed", ra);
    }
    store_u32_at(header, 4, index);
    adjust_ib_count(1);
    return header;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_destroy_vertex_buffer(void *header) {
    if (header == nullptr) return;
    constexpr uint64_t rva = 0x15ebd4c;
    const void *ra = __builtin_return_address(0);
    Eu4LiveMetalAdapter *adapter = active_adapter();
    if (adapter == nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxDestroyVertexBuffer",
                "vertex buffer destruction requires an active backend owner", ra);
    }
    char reason[160] = "";
    if (eu4_live_metal_destroy_buffer(adapter, header, reason,
                                      sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxDestroyVertexBuffer",
                reason[0] ? reason : "vertex buffer retirement failed", ra);
    }
    adjust_vb_count(-1);
    ::operator delete(header);
}

extern "C" __attribute__((visibility("default")))
uint64_t eu4_metal_live_vertex_buffer_liveness(uint64_t header, uint32_t index) {
    if (pthread_mutex_trylock(&g_report_lock) != 0) return 0;
    Eu4LiveMetalAdapter *adapter =
        g_rt.master_state == MasterState::Active ? g_rt.init.ctx : nullptr;
    pthread_mutex_unlock(&g_report_lock);
    return eu4_live_metal_buffer_liveness(adapter,
                                         reinterpret_cast<const void *>(header), index);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_destroy_shader(void *shader) {
    if (shader == nullptr) return;
    constexpr uint64_t rva = 0x15ebb1c;
    const void *ra = __builtin_return_address(0);
    Eu4LiveMetalAdapter *adapter = active_adapter();
    if (adapter == nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxDestroyShader",
                "shader destruction requires an active backend owner", ra);
    }
    if (!eu4_live_range_readable(shader, 0x78)) {
        stop_ex(StopKind::Boundary, rva, "_GfxDestroyShader",
                "the shader header is unreadable", ra);
    }
    void *attributes = nullptr;
    std::memcpy(&attributes, static_cast<const uint8_t *>(shader) + 0x10,
                sizeof attributes);
    char reason[192] = "";
    if (eu4_live_metal_destroy_shader(adapter, shader, reason,
                                      sizeof reason) != EU4_OK) {
        stop_ex(StopKind::Boundary, rva, "_GfxDestroyShader", reason, ra);
    }
    if (attributes != nullptr) ::operator delete(attributes);
    store_u32_at(shader, 0, 0);
    store_u32_at(shader, 4, 0);
    store_u32_at(shader, 8, 0);
    const void *null_attribute_base = nullptr;
    std::memcpy(static_cast<uint8_t *>(shader) + 0x10, &null_attribute_base,
                sizeof null_attribute_base);
    store_u32_at(shader, 0x18, 0);
    ::operator delete(shader);
}

void check_destroy_state(void *ptr, uint64_t rva, const char *sym, const void *ra) {
    if (ptr == nullptr) return;
    if (is_owned_master_header(ptr)) {
        stop_ex(StopKind::Invariant, rva, sym, "attempted destroy of master default header", ra);
    }
    pthread_mutex_lock(&g_report_lock);
    const bool owned = take_created_state_locked(ptr);
    pthread_mutex_unlock(&g_report_lock);
    if (!owned) {
        stop_ex(StopKind::Boundary, rva, sym,
                "non-null state destruction outside the admitted creation set", ra);
    }
    eu4::re::gfx::gfx_destroy_state(ptr);
}
void wrapper_destroy_blend(void *p) { check_destroy_state(p, 0x15ec3dd, "_GfxDestroyBlendState", __builtin_return_address(0)); }
void wrapper_destroy_depth(void *p) { check_destroy_state(p, 0x15ec419, "_GfxDestroyDepthStencilState", __builtin_return_address(0)); }
void wrapper_destroy_raster(void *p) { check_destroy_state(p, 0x15ec42a, "_GfxDestroyRasterizerState", __builtin_return_address(0)); }

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_shutdown(void *master) {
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
    eu4_live_metal_get_report(g_rt.init.ctx, &g_rt.final_report);
    g_rt.init = {};
    g_rt.master_state = MasterState::None;
    g_rt.primary_window = nullptr;
    g_rt.texture_init_invocations = 0;
    g_created_states.clear();
    detach_child = take_handoff_locked(false);
    @autoreleasepool { (void)append_event_locked("shutdown_entered", 0x15ea42c, "_GfxShutdown", ""); }
    pthread_mutex_unlock(&g_report_lock);

    eu4::re::gfx::gfx_init_teardown(master_slot(), &teardown_state);
    /* Created CGraphics state headers remain engine-owned; their destruction
     * path is the engine's `_GfxDestroy*State`, not this shutdown hook. */
    if (detach_child != nil) [detach_child removeFromSuperview];

    pthread_mutex_lock(&g_report_lock);
    g_rt.shutdown_completed = true;
    g_rt.status = was_active ? LiveStatus::Shutdown : LiveStatus::Failed;
    @autoreleasepool { (void)append_event_locked("shutdown_completed", 0x15ea42c, "_GfxShutdown", ""); }
    pthread_mutex_unlock(&g_report_lock);
}

extern "C" __attribute__((visibility("default")))
int eu4_metal_live_reset(void *master) {
    require_active_master(master, false, 0x15ea46b, "_GfxReset", __builtin_return_address(0));
    return 1;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_on_reset_master_context(void *master) {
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

void store_u32_at(void *base, size_t offset, uint32_t value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

uint32_t load_u32_at(const void *base, size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

int32_t load_i32_at(const void *base, size_t offset) {
    int32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

float load_f32_at(const void *base, size_t offset) {
    float value = 0.0f;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

void store_ptr_at(void *base, size_t offset, const void *value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

/* Validate a bounded NUL-terminated engine source string and return its
 * extent. The adapter owns the single retained copy. */
bool source_extent(const char *source, size_t limit, size_t *length,
                   char *reason, size_t reason_size) {
    if (source == nullptr || length == nullptr) return false;
    size_t current = 0;
    while (current < limit) {
        const uintptr_t address = reinterpret_cast<uintptr_t>(source + current);
        const size_t page = 4096u - (address & 0xfffu);
        const size_t chunk = page < limit - current ? page : limit - current;
        if (!eu4_live_range_readable(source + current, chunk)) {
            std::snprintf(reason, reason_size, "the shader source range is unreadable");
            return false;
        }
        const void *nul = std::memchr(source + current, 0, chunk);
        if (nul != nullptr) {
            *length = current + static_cast<size_t>(
                static_cast<const char *>(nul) - (source + current));
            return true;
        }
        current += chunk;
    }
    std::snprintf(reason, reason_size,
                  "the shader source is not NUL-terminated within the admitted bound");
    return false;
}

/* A required engine name must terminate within the admitted capacity; a
 * truncated name is not an identity. */
bool copy_engine_name(const void *pointer, char *out, size_t capacity) {
    if (pointer == nullptr || out == nullptr || capacity < 2) return false;
    size_t length = 0;
    while (length + 1 < capacity) {
        if (!eu4_live_range_readable(static_cast<const uint8_t *>(pointer) + length, 1)) return false;
        const char value = static_cast<const char *>(pointer)[length];
        if (value == '\0') {
            out[length] = '\0';
            return length != 0;
        }
        out[length++] = value;
    }
    out[capacity - 1] = '\0';
    return false;
}

/* One checked decode of the engine attribute-link inputs. Observation and
 * prepared association use this exact representation. */
bool decode_attribute_layout(const void *shader, EngineAttributeLayout *out,
                             char *reason, size_t reason_size) {
    using namespace eu4::re::gfx;
    if (shader == nullptr || out == nullptr) return false;
    *out = EngineAttributeLayout{};
    const auto *header = static_cast<const uint8_t *>(shader);
    const void *pointer = nullptr;
    uint32_t count = 0;
    std::memcpy(&pointer, header + kGfxShaderAttributeBaseOffset,
                sizeof pointer);
    std::memcpy(&count, header + kGfxShaderAttributeCountOffset,
                sizeof count);
    if (count > kEngineAttributeCap ||
        (count != 0 && !eu4_live_range_readable(
                               pointer, static_cast<size_t>(count) *
                                            kGfxShaderAttributeStride))) {
        std::snprintf(reason, reason_size,
                      "the engine attribute layout is unreadable or oversized");
        return false;
    }
    out->count = count;
    const size_t raw_size =
        static_cast<size_t>(count) * kGfxShaderAttributeStride;
    if (raw_size != 0) std::memcpy(out->raw, pointer, raw_size);
    std::string canonical;
    for (uint32_t i = 0; i < count; i++) {
        /* Decode the retained bytes. The name string is the separately
         * retained pointer-dependent input; the numeric fields are the
         * checked E.0a layout record. The byte at +0x20 is the ordinary
         * divisor flag and +0x21 is normalization; the overlapping 32-bit
         * read is not an independent divisor. */
        const auto *record =
            out->raw + static_cast<size_t>(i) * kGfxShaderAttributeStride;
        EngineAttribute &attribute = out->records[i];
        void *name_pointer = nullptr;
        std::memcpy(&name_pointer, record, sizeof name_pointer);
        char raw_name[EU4_NAME_CAP] = "";
        if (!copy_engine_name(name_pointer, raw_name, sizeof raw_name)) {
            std::snprintf(reason, reason_size,
                          "an engine attribute name is unreadable or truncated");
            return false;
        }
        std::memcpy(&attribute.index, record + 0x08, sizeof attribute.index);
        std::memcpy(&attribute.location,
                    record + kGfxShaderAttributeLocationOffset,
                    sizeof attribute.location);
        std::memcpy(&attribute.components, record + 0x10, sizeof attribute.components);
        std::memcpy(&attribute.gl_type, record + 0x14, sizeof attribute.gl_type);
        std::memcpy(&attribute.element_offset, record + 0x18,
                    sizeof attribute.element_offset);
        std::memcpy(&attribute.slot, record + 0x1c, sizeof attribute.slot);
        attribute.divisor = record[0x20];
        attribute.normalized = record[0x21] != 0;
        /* The engine link name is a format string, not the translated source
         * semantic name (for example in_TEXCOORD%d versus in_TEXCOORD0). The
         * retained record does not carry the format argument, and several
         * locations legitimately share the same format string. Preserve the
         * raw name; location and components are the established ABI identity. */
        std::snprintf(attribute.name, sizeof attribute.name, "%s", raw_name);
        if (attribute.name[0] == '\0' ||
            attribute.location > EU4_METAL_MAX_BUFFER_INDEX ||
            attribute.components == 0 || attribute.components > 4 ||
            attribute.gl_type == 0 || attribute.slot > 3) {
            std::snprintf(reason, reason_size,
                          "an engine attribute record is outside the admitted domain");
            return false;
        }
    }
    std::sort(out->records, out->records + count,
              [](const EngineAttribute &a, const EngineAttribute &b) {
                  return a.location < b.location;
              });
    for (size_t i = 0; i < count; i++) {
        if (i != 0 && out->records[i].location == out->records[i - 1].location) {
            std::snprintf(reason, reason_size,
                          "two engine attributes share one location");
            return false;
        }
        char line[256];
        std::snprintf(line, sizeof line, "%s|%u|%u|%u|%u|%u|%u|%u|%u\n",
                      out->records[i].name, out->records[i].index,
                      out->records[i].location, out->records[i].components,
                      out->records[i].gl_type, out->records[i].element_offset,
                      out->records[i].slot, out->records[i].divisor,
                      out->records[i].normalized ? 1u : 0u);
        canonical += line;
    }
    if (!eu4_sha256_bytes(canonical.data(), canonical.size(),
                          out->canonical_sha256)) {
        return false;
    }
    return true;
}

void capture_stage(bool vertex, void *shader, const char *source, uint64_t rva,
                   const void *ra) {
    const char *symbol = vertex ? "_GfxAddVertexShader" : "_GfxAddPixelShader";
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, symbol, ra));
    size_t length = 0;
    char reason[192] = "";
    if (!source_extent(source, 1u << 20, &length, reason, sizeof reason)) {
        stop_ex(StopKind::Boundary, rva, symbol, reason, ra);
    }
    char digest[65] = "";
    const Eu4Status status = eu4_live_metal_shader_add_stage(
        adapter, shader, vertex, reinterpret_cast<const uint8_t *>(source),
        length, digest, sizeof digest, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, symbol, reason, ra);
    }
    record_event("shader_stage_retained", rva, symbol, digest);
}

/* Reserve the bounded shader record before allocating the engine header, then
 * publish the header exactly once. */
extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_shader(void *handle) {
    constexpr uint64_t rva = 0x15eae97;
    const void *ra = __builtin_return_address(0);
    require_active_master(handle, false, rva, "_GfxCreateShader", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxCreateShader", ra));
    uint32_t slot = UINT32_MAX;
    char reason[192] = "";
    if (eu4_live_metal_reserve_shader(adapter, &slot, reason, sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxCreateShader", reason, ra);
    }
    static uint32_t shader_id = 0;
    if (++shader_id == 0) ++shader_id;
    auto *header = static_cast<uint8_t *>(::operator new(0x78, std::nothrow));
    if (header == nullptr) {
        eu4_live_metal_cancel_shader(adapter, slot);
        stop_ex(StopKind::Invariant, rva, "_GfxCreateShader",
                "shader header allocation failed", ra);
    }
    std::memset(header, 0, 0x78);
    store_u32_at(header, 0, shader_id);
    if (eu4_live_metal_publish_shader(adapter, slot, header, reason,
                                      sizeof reason) != EU4_OK) {
        ::operator delete(header);
        eu4_live_metal_cancel_shader(adapter, slot);
        stop_ex(StopKind::Invariant, rva, "_GfxCreateShader", reason, ra);
    }
    return header;
}

/* Narrow one-time admission for the retained layout writer. The callsite patch
 * leaves the original entry intact; a populated layout is refused before the
 * writer can replace owned storage. */
using AddVertexLayoutFn = void (*)(void *, void *, const void *);
void wrapper_add_vertex_layout(void *handle, void *shader, const void *elements) {
    constexpr uint64_t rva = 0x1511f65;
    const void *ra = __builtin_return_address(0);
    require_active_master(handle, false, rva, "_GfxAddVertexLayout", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxAddVertexLayout", ra));
    if (!eu4_live_range_readable(shader, 0x78)) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the shader header is unreadable", ra);
    }
    bool populated = false;
    char reason[192] = "";
    if (eu4_live_metal_shader_layout_state(
            adapter, shader, false, &populated, reason, sizeof reason) != EU4_OK) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout", reason, ra);
    }
    if (populated) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the engine layout was already populated", ra);
    }
    const void *header_layout = nullptr;
    uint32_t header_count = 0;
    std::memcpy(&header_layout, static_cast<const uint8_t *>(shader) + 0x10,
                sizeof header_layout);
    std::memcpy(&header_count, static_cast<const uint8_t *>(shader) + 0x18,
                sizeof header_count);
    if (header_layout != nullptr || header_count != 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the engine layout was already populated", ra);
    }
    if (elements == nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the element collection is missing", ra);
    }
    bool terminated = false;
    for (uint32_t i = 0; i < 64u; i++) {
        const auto *element = static_cast<const uint8_t *>(elements) +
                              static_cast<size_t>(i) * 0x20u;
        if (!eu4_live_range_readable(element, 0x20)) break;
        if (load_u32_at(element, 8) == 7u) {
            terminated = true;
            break;
        }
    }
    if (!terminated) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the element collection has no admitted terminator", ra);
    }
    auto original = reinterpret_cast<AddVertexLayoutFn>(
        const_cast<uint8_t *>(g_image) + 0x15eaec7u);
    original(handle, shader, elements);
    eu4_live_metal_shader_layout_done(adapter, shader);
}

uint32_t gl_wrap(uint32_t value) {
    static constexpr uint32_t kTable[] = {0x8370u, 0x812fu, 0x812du, 0x8370u};
    const uint32_t index = value - 1u;
    return index < 4u ? kTable[index] : 0x2901u;
}

uint32_t gl_filter(uint32_t value) {
    static constexpr uint32_t kTable[] = {0x2601u, 0x2600u, 0x2601u, 0x2601u};
    return value < 4u ? kTable[value] : 0x2600u;
}

/* Narrow startup sampler-header reconstruction. Only the wrap, filter,
 * anisotropy and identity fields established by the startup descriptor are
 * reconstructed; sampler execution and shader-visible sampling remain
 * unqualified, and the sampling/lifecycle entries stay guarded. */
extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_sampler(void *handle, const void *info) {
    constexpr uint64_t rva = 0x15ecf12;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxCreateSampler", ra);
    if (!eu4_live_range_readable(info, 0x28)) {
        stop_ex(StopKind::Boundary, rva, "_GfxCreateSampler",
                "the sampler descriptor range is unreadable", ra);
    }
    static uint32_t sampler_id = 0;
    if (++sampler_id == 0) ++sampler_id;
    auto *header = static_cast<uint8_t *>(::operator new(0x2c, std::nothrow));
    if (header == nullptr) {
        stop_ex(StopKind::Invariant, rva, "_GfxCreateSampler",
                "sampler header allocation failed", ra);
    }
    std::memset(header, 0, 0x2c);
    store_u32_at(header, 0, sampler_id);
    store_u32_at(header, 4, load_u32_at(info, 0));
    store_u32_at(header, 8, load_u32_at(info, 4));
    store_u32_at(header, 0x0c, load_u32_at(info, 0x0c));
    store_u32_at(header, 0x10, load_u32_at(info, 8));
    const int32_t max_anisotropy = static_cast<int32_t>(
        load_u32_at(master, eu4::re::gfx::kGfxInitSourceOffset + 0));
    int32_t anisotropy = static_cast<int32_t>(load_u32_at(info, 0x10));
    if (anisotropy < 0) anisotropy = max_anisotropy;
    if (anisotropy == 0) anisotropy = 1;
    if (anisotropy > max_anisotropy) anisotropy = max_anisotropy;
    const float anisotropy_value = static_cast<float>(anisotropy);
    std::memcpy(header + 0x14, &anisotropy_value, sizeof anisotropy_value);
    store_u32_at(header, 0x18, gl_wrap(load_u32_at(info, 0x20)));
    store_u32_at(header, 0x1c, gl_wrap(load_u32_at(info, 0x24)));
    const uint32_t mag = gl_filter(load_u32_at(info, 0x14));
    const uint32_t min = gl_filter(load_u32_at(info, 0x18));
    const uint32_t mip_type = load_u32_at(info, 0x1c);
    store_u32_at(header, 0x20, mag);
    store_u32_at(header, 0x24, min);
    store_u32_at(header, 0x28,
                 (mip_type < 4u && min == 0x2601u) ? 0x2701u : 0x2700u);
    return header;
}

extern "C" __attribute__((visibility("default")))
int eu4_metal_live_add_vertex_shader(void *unused, void *shader, const char *source) {
    (void)unused;
    constexpr uint64_t rva = 0x15eafae;
    capture_stage(true, shader, source, rva, __builtin_return_address(0));
    return 1;
}

extern "C" __attribute__((visibility("default")))
int eu4_metal_live_add_pixel_shader(void *unused, void *shader, const char *source) {
    (void)unused;
    constexpr uint64_t rva = 0x15eb425;
    capture_stage(false, shader, source, rva, __builtin_return_address(0));
    return 1;
}

/* The final stage-add boundary consumes the original generated bytes. A
 * prepared association is admitted only for one exact stage/interface pair. */
extern "C" __attribute__((visibility("default")))
int eu4_metal_live_link_shader(void *handle, void *shader) {
    constexpr uint64_t rva = 0x15eb884;
    const void *ra = __builtin_return_address(0);
    require_active_master(handle, false, rva, "_GfxLinkShader", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxLinkShader", ra));
    EngineAttributeLayout layout = {};
    char reason[1024] = "";
    if (!eu4_live_metal_shader_ready(adapter, shader)) {
        stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                "link reached without admitted stages or after link", ra);
    }
    if (!eu4_live_range_readable(shader, 0x78) ||
        !decode_attribute_layout(shader, &layout, reason, sizeof reason)) {
        stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                reason[0] ? reason : "the shader header is unreadable", ra);
    }
    Eu4ShaderAttributeInput inputs[kEngineAttributeCap] = {};
    if (layout.count > kEngineAttributeCap) {
        stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                "the engine attribute layout exceeds the translation capacity", ra);
    }
    for (size_t i = 0; i < layout.count; i++) {
        const EngineAttribute &record = layout.records[i];
        std::snprintf(inputs[i].name, sizeof inputs[i].name, "%s", record.name);
        inputs[i].index = record.index;
        inputs[i].location = record.location;
        inputs[i].components = record.components;
    }
    const Eu4Status attributes_status = eu4_live_metal_shader_set_attributes(
        adapter, shader, inputs, layout.count, reason, sizeof reason);
    if (attributes_status != EU4_OK) {
        stop_ex(attributes_status == EU4_EXECUTION_ERROR
                    ? StopKind::ExecutionFailed : StopKind::Boundary,
                rva, "_GfxLinkShader",
                reason[0] ? reason
                          : "the engine attribute layout could not be retained", ra);
    }
    const Eu4MetalProgram *selected = nullptr;
    bool prepared = false;
    char prepared_reason[sizeof reason] = "";
    if (g_request.prepared_programs_dir[0] != '\0') {
        const Eu4Status prepared_status = eu4_live_metal_prepare_association(
            adapter, g_request.prepared_programs_dir,
            g_request.prepared_association_sha256, reason, sizeof reason);
        if (prepared_status != EU4_OK) {
            stop_ex(prepared_status == EU4_EXECUTION_ERROR
                        ? StopKind::ExecutionFailed : StopKind::Boundary,
                    rva, "_GfxLinkShader", reason, ra);
        }
        const Eu4Status match = eu4_live_metal_match_prepared(
            adapter, shader, layout.canonical_sha256, &selected, reason,
            sizeof reason);
        if (match == EU4_OK) {
            prepared = true;
        } else if (match != EU4_UNSUPPORTED) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader", reason, ra);
        } else {
            std::snprintf(prepared_reason, sizeof prepared_reason, "%s", reason);
        }
    }
    uint32_t program_index = EU4_NO_PROGRAM;
    if (prepared) {
        for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
             location++) {
            const Eu4MetalAttribute *required = &selected->attributes[location];
            if (required->components == 0) continue;
            bool matched = false;
            for (size_t i = 0; i < layout.count; i++) {
                const EngineAttribute &record = layout.records[i];
                if (record.location == location &&
                    record.components >= required->components) {
                    matched = true;
                    break;
                }
            }
            if (!matched) {
                stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                        "a prepared attribute has no compatible engine layout record", ra);
            }
        }
        const Eu4Status linked = eu4_live_metal_shader_link(
            adapter, shader, selected, &program_index, reason,
            sizeof reason);
        if (linked != EU4_OK) {
            stop_ex(linked == EU4_EXECUTION_ERROR
                        ? StopKind::ExecutionFailed : StopKind::Boundary,
                    rva, "_GfxLinkShader",
                    reason[0] ? reason : "the prepared program could not be admitted", ra);
        }
    } else {
        const Eu4Status linked = eu4_live_metal_shader_translate_link(
            adapter, shader, inputs, layout.count, &program_index, reason,
            sizeof reason);
        if (linked != EU4_OK) {
            if (linked != EU4_EXECUTION_ERROR && prepared_reason[0]) {
                char translated_reason[sizeof reason] = "";
                std::snprintf(translated_reason, sizeof translated_reason, "%s", reason);
                std::snprintf(reason, sizeof reason, "%s; live translation refused: %s",
                              prepared_reason, translated_reason);
            }
            stop_ex(linked == EU4_EXECUTION_ERROR
                        ? StopKind::ExecutionFailed : StopKind::Boundary,
                    rva, "_GfxLinkShader",
                    reason[0] ? reason
                              : "the translated program could not be admitted", ra);
        }
        const Eu4MetalProgram *translated = nullptr;
        if (eu4_live_metal_shader_program(adapter, shader, &program_index,
                                          &translated, reason,
                                          sizeof reason) != EU4_OK ||
            translated == nullptr) {
            stop_ex(StopKind::Invariant, rva, "_GfxLinkShader",
                    reason[0] ? reason : "the translated program is unavailable", ra);
        }
        selected = translated;
    }
    for (size_t i = 0; i < 6; i++) {
        store_u32_at(shader, 0x1c + i * 4, 0xffffffffu);
    }
    for (size_t i = 0; i < 16; i++) {
        store_u32_at(shader, 0x34 + i * 4, 0xffffffffu);
    }
    store_u32_at(shader, 0x74, 0xffffffffu);
    for (size_t i = 0; i < selected->uniform_count; i++) {
        const char *name = selected->uniforms[i].name;
        if (std::strncmp(name, "UNIFORM", 7) == 0 && name[7] >= '0' &&
            name[7] <= '5' && (name[8] == '\0' ||
            (name[8] == '[' && name[9] == '0' && name[10] == ']'))) {
            store_u32_at(shader, 0x1c + (name[7] - '0') * 4, 0);
        }
    }
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        if (selected->samplers[unit].name[0] != 0) {
            store_u32_at(shader, 0x34 + unit * 4, 0);
        }
    }
    store_u32_at(shader, 0x04, 1);
    store_u32_at(shader, 0x08, 1);
    record_event("shader_linked", rva, "_GfxLinkShader",
                 prepared ? "prepared_program_admitted"
                          : "translated_program_admitted");
    return 1;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_initialize_texture(void *handle, void *header,
                                       const void *description,
                                       const void *images, uint32_t count) {
    constexpr uint64_t rva = 0x15ec43b;
    const void *ra = __builtin_return_address(0);
    pthread_mutex_lock(&g_report_lock);
    const uint64_t invocation = ++g_rt.texture_init_invocations;
    pthread_mutex_unlock(&g_report_lock);
    (void)handle;  // The original initializer does not consume a master argument.
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxInitializeTexture", ra));
    // The admitted destination is the fresh 0x44-byte header allocated by the
    // retained _GfxCreateTexture wrapper. CTextureHandler::ReloadTexture also
    // reaches this entry with an existing store; that path is refused once the
    // header is registered rather than silently reinterpreting its contents.
    if (g_exec_identity_verified) {
        uint64_t caller = 0;
        bool in_text = false;
        char caller_text[96] = "";
        format_caller(ra, caller_text, sizeof caller_text, &caller, &in_text);
        if (!in_text || caller != 0x15ec663) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "texture initialization is outside the verified _GfxCreateTexture callsite", ra);
        }
    }
    if (header == nullptr || !eu4_live_range_readable(header, 0x44)) {
        stop_ex(StopKind::Invariant, rva, "_GfxInitializeTexture",
                "no readable engine texture header was supplied", ra);
    }
    if (eu4_live_metal_lookup_texture(adapter, header) != EU4_NO_TEXTURE_INDEX) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture reinitialization is outside the admitted creation path", ra);
    }
    if (!eu4_live_range_readable(description, 0x14) || count == 0 || count > 256u ||
        !eu4_live_range_readable(images, static_cast<size_t>(count) * 0x20u)) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "the texture descriptor or image records are unreadable", ra);
    }
    const uint32_t width = load_u32_at(description, 0);
    const uint32_t height = load_u32_at(description, 4);
    const uint32_t format = load_u32_at(description, 0xc);
    const uint32_t cube = load_u32_at(description, 0x10);
    {
        char info[192];
        std::snprintf(info, sizeof info,
                      "inv=%llu w=%u h=%u fmt=%u cube=%u count=%u image0=(%u,%u,%u,%u) payload=%u",
                      static_cast<unsigned long long>(invocation), width, height,
                      format, cube, count,
                      load_u32_at(images, 0), load_u32_at(images, 4),
                      load_u32_at(images, 8), load_u32_at(images, 0xc),
                      load_u32_at(images, 0x10));
        record_event("texture_descriptor", rva, "_GfxInitializeTexture", info);
    }
    if (width == 0 || height == 0 || cube > 1u) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture shape is outside the admitted 2-D or cube path", ra);
    }
    const bool is_cube = cube == 1u;
    if (is_cube && (width != height || count % 6u != 0u)) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "a cube texture must be square with six faces per level", ra);
    }
    const uint32_t levels_per_face = is_cube ? count / 6u : count;
    /* The engine format table establishes eight admitted startup formats:
     *   1..6 -> block-compressed S3TC DXT1/DXT3/DXT5 and their sRGB variants
     *           (no pixel format/type writes; DXT1 is 8 bytes per 4x4 block
     *           and 4 bits per pixel, DXT3/DXT5 16 bytes and 8 bits);
     *   9    -> GL_RGB  / GL_BGR  / UNSIGNED_BYTE, three payload bytes;
     *   11   -> GL_RGBA8/ GL_BGRA / UNSIGNED_BYTE, four payload bytes;
     *   16   -> GL_LUMINANCE/GL_LUMINANCE/UNSIGNED_BYTE, one payload byte.
     * Formats 9, 11 and 16 are uploaded as BGRA8; formats 1..6 stay
     * compressed. */
    static constexpr uint32_t kCompressedInternal[6] = {
        0x83f1u, 0x8c4du, 0x83f2u, 0x8c4eu, 0x83f3u, 0x8c4fu};
    const bool compressed = format >= 1u && format <= 6u;
    const uint64_t block_bytes = format <= 2u ? 8u : 16u;
    uint32_t internal_format = 0, gl_format = 0, gl_type = 0;
    uint32_t header_bpp = 0, bytes_per_pixel = 0;
    bool writes_pixel_fields = false;
    if (compressed) {
        internal_format = kCompressedInternal[format - 1u];
        header_bpp = format <= 2u ? 0u : 1u;
    } else if (format == 9u) {
        internal_format = 0x8051u;
        gl_format = 0x80e0u;
        gl_type = 0x1401u;
        header_bpp = 3u;
        bytes_per_pixel = 3u;
        writes_pixel_fields = true;
    } else if (format == 11u) {
        internal_format = 0x8058u;
        gl_format = 0x80e1u;
        gl_type = 0x1401u;
        header_bpp = 4u;
        bytes_per_pixel = 4u;
        writes_pixel_fields = true;
    } else if (format == 16u) {
        internal_format = 0x1909u;
        gl_format = 0x1909u;
        gl_type = 0x1401u;
        header_bpp = 1u;
        bytes_per_pixel = 1u;
        writes_pixel_fields = true;
    } else {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture format is outside the admitted startup formats", ra);
    }
    struct TextureLevelInput {
        uint32_t width = 0;
        uint32_t height = 0;
        uint32_t row_stride = 0;
        uint64_t payload_extent = 0;
        const uint8_t *pixels[EU4_MAX_CUBE_FACES] = {};
        bool present[EU4_MAX_CUBE_FACES] = {};
    };
    const uint32_t face_count = is_cube ? EU4_MAX_CUBE_FACES : 1u;
    std::vector<TextureLevelInput> inputs(levels_per_face);
    uint32_t previous_width = 0, previous_height = 0;
    for (uint32_t i = 0; i < count; i++) {
        const auto *record = static_cast<const uint8_t *>(images) +
                             static_cast<size_t>(i) * 0x20u;
        const uint32_t level_index = load_u32_at(record, 0);
        const uint32_t record_face = load_u32_at(record, 4);
        const uint32_t expected_face = is_cube ? i / levels_per_face : 0u;
        const uint32_t level_in_chain = is_cube ? i % levels_per_face : i;
        const uint32_t level_width = load_u32_at(record, 8);
        const uint32_t level_height = load_u32_at(record, 0xc);
        const uint64_t level_payload = load_u32_at(record, 0x10);
        const void *payload = nullptr;
        std::memcpy(&payload, record + 0x18, sizeof payload);
        if (level_index != level_in_chain || record_face != expected_face ||
            level_width == 0 || level_height == 0 ||
            level_width > UINT32_MAX / 4u || level_height > UINT32_MAX / 4u) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a texture level is outside the admitted 2-D or cube extent", ra);
        }
        if (level_in_chain == 0) {
            if (level_width != width || level_height != height) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "the base texture level disagrees with its descriptor", ra);
            }
        } else {
            if (previous_width == 1 && previous_height == 1) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "a mip chain cannot repeat its terminal 1x1 level", ra);
            }
            const uint32_t expected_width = previous_width > 1 ? previous_width / 2 : 1;
            const uint32_t expected_height = previous_height > 1 ? previous_height / 2 : 1;
            if (level_width != expected_width || level_height != expected_height) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "the texture mip sequence is not the admitted halving chain", ra);
            }
        }
        uint64_t level_row_stride = 0;
        uint64_t level_extent = 0;
        if (compressed) {
            const uint64_t blocks_x =
                (static_cast<uint64_t>(level_width) + 3u) / 4u;
            const uint64_t blocks_y =
                (static_cast<uint64_t>(level_height) + 3u) / 4u;
            level_row_stride = blocks_x * block_bytes;
            level_extent = level_row_stride * blocks_y;
            if (level_row_stride > UINT32_MAX || level_extent > UINT32_MAX) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "a compressed texture level exceeds its byte domain", ra);
            }
        } else {
            const uint64_t level_pixels =
                static_cast<uint64_t>(level_width) * level_height;
            level_row_stride = static_cast<uint64_t>(level_width) * bytes_per_pixel;
            level_extent = level_pixels * bytes_per_pixel;
            if (level_pixels > UINT32_MAX / bytes_per_pixel ||
                level_extent > UINT32_MAX) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "a texture level exceeds its byte domain", ra);
            }
        }
        if (level_payload != level_extent ||
            level_payload > SIZE_MAX / 4u || payload == nullptr ||
            !eu4_live_range_readable(payload, static_cast<size_t>(level_payload))) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a texture level payload is outside the admitted format", ra);
        }
        TextureLevelInput &input = inputs[level_in_chain];
        if (input.width == 0) {
            input.width = level_width;
            input.height = level_height;
            input.row_stride = static_cast<uint32_t>(level_row_stride);
            input.payload_extent = level_payload;
        } else if (input.width != level_width || input.height != level_height ||
                   input.row_stride != static_cast<uint32_t>(level_row_stride) ||
                   input.payload_extent != level_payload) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a cube texture level disagrees across its faces", ra);
        }
        const uint32_t face_slot = is_cube ? expected_face : 0u;
        if (input.present[face_slot]) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a texture level is supplied more than once", ra);
        }
        input.pixels[face_slot] = static_cast<const uint8_t *>(payload);
        input.present[face_slot] = true;
        previous_width = level_width;
        previous_height = level_height;
    }
    for (uint32_t index = 0; index < levels_per_face; index++) {
        const TextureLevelInput &input = inputs[index];
        if (input.width == 0 || input.height == 0) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a declared mip level is missing", ra);
        }
        for (uint32_t face = 0; face < face_count; face++) {
            if (input.pixels[face] == nullptr || !input.present[face]) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "a cube texture face is missing from its mip level", ra);
            }
        }
    }
    const bool expand_pixels = format == 9u || format == 16u;
    std::vector<uint8_t> staged;
    if (expand_pixels) {
        uint64_t total_staged = 0;
        for (uint32_t index = 0; index < levels_per_face; index++) {
            const uint64_t pixels =
                static_cast<uint64_t>(inputs[index].width) * inputs[index].height;
            if (pixels > SIZE_MAX / 4u) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "texture staging extent is outside the address space", ra);
            }
            const uint64_t face_bytes = pixels * 4u;
            if (face_bytes > SIZE_MAX / face_count) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "texture staging extent is outside the address space", ra);
            }
            const uint64_t level_bytes = face_bytes * face_count;
            if (level_bytes > SIZE_MAX - total_staged) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "texture staging extent is outside the address space", ra);
            }
            total_staged += level_bytes;
        }
        try {
            staged.resize(static_cast<size_t>(total_staged));
        } catch (...) {
            stop_ex(StopKind::Invariant, rva, "_GfxInitializeTexture",
                    "texture staging allocation failed", ra);
        }
    }
    std::vector<Eu4TextureLevel> levels(levels_per_face);
    size_t stage_offset = 0;
    for (uint32_t index = 0; index < levels_per_face; index++) {
        const TextureLevelInput &input = inputs[index];
        Eu4TextureLevel &level = levels[index];
        level.level = static_cast<int32_t>(index);
        level.width = input.width;
        level.height = input.height;
        level.internal_format = compressed ? internal_format : 0x8058u;
        level.layout = compressed ? EU4_LAYOUT_RGBA8 : EU4_LAYOUT_BGRA8;
        level.compressed = compressed;
        level.row_stride = compressed ? input.row_stride : input.width * 4u;
        const size_t pixel_count =
            static_cast<size_t>(input.width) * input.height;
        const size_t staged_bytes = pixel_count * 4u;
        for (uint32_t face = 0; face < face_count; face++) {
            const uint8_t *pixels = input.pixels[face];
            const size_t upload_bytes =
                compressed ? static_cast<size_t>(input.payload_extent)
                           : staged_bytes;
            uint8_t *destination = const_cast<uint8_t *>(pixels);
            if (expand_pixels) {
                destination = staged.data() + stage_offset;
                stage_offset += staged_bytes;
                if (format == 9u) {
                    for (size_t p = 0; p < pixel_count; p++) {
                        destination[p * 4 + 0] = pixels[p * 3 + 0];
                        destination[p * 4 + 1] = pixels[p * 3 + 1];
                        destination[p * 4 + 2] = pixels[p * 3 + 2];
                        destination[p * 4 + 3] = 0xffu;
                    }
                } else {
                    for (size_t p = 0; p < pixel_count; p++) {
                        destination[p * 4 + 0] = pixels[p];
                        destination[p * 4 + 1] = pixels[p];
                        destination[p * 4 + 2] = pixels[p];
                        destination[p * 4 + 3] = 0xffu;
                    }
                }
            }
            if (is_cube) {
                level.faces[face] = {destination, upload_bytes};
            } else {
                level.data = {destination, upload_bytes};
            }
        }
    }
    Eu4Texture texture = {};
    texture.target = is_cube ? 0x8513u : 0x0de1u;
    texture.base_level = 0;
    texture.max_level = static_cast<int32_t>(levels_per_face - 1u);
    texture.levels = levels.data();
    texture.level_count = levels.size();
    const bool projected = levels_per_face > 1u;
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_create_texture(
        adapter, header, &texture, projected, &index, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxInitializeTexture",
                reason[0] ? reason : "texture creation failed", ra);
    }
    if (projected) {
        char projection[112];
        if (is_cube) {
            std::snprintf(projection, sizeof projection,
                          "levels=%u faces=%u projected_to_base_level",
                          levels_per_face, face_count);
        } else {
            std::snprintf(projection, sizeof projection,
                          "levels=%u projected_to_base_level", count);
        }
        record_event("texture_mips_projected", rva, "_GfxInitializeTexture",
                     projection);
    }
    auto *header_bytes = static_cast<uint8_t *>(header);
    header_bytes[0x19] = 0;
    header_bytes[0x1a] = 0;
    header_bytes[0x18] = cube == 1u ? 1u : 0u;
    store_u32_at(header, 0x1c, internal_format);
    if (writes_pixel_fields) {
        store_u32_at(header, 0x20, gl_format);
        store_u32_at(header, 0x24, gl_type);
    }
    store_u32_at(header, 0x28, width);
    store_u32_at(header, 0x2c, height);
    store_u32_at(header, 0x30, format);
    store_u32_at(header, 0x34, header_bpp);
    store_u32_at(header, 0x38, width);
    store_u32_at(header, 0x3c, height);
    store_u32_at(header, 0x40, load_u32_at(description, 8));
    store_u32_at(header, 4, index);
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_render_target_texture(void *handle,
                                                   uint32_t width,
                                                   uint32_t height,
                                                   uint32_t format,
                                                   uint32_t depth_flag,
                                                   uint32_t samples) {
    constexpr uint64_t rva = 0x15ecb7f;
    const void *ra = __builtin_return_address(0);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxCreateRenderTargetTexture", ra));
    if (width == 0 || height == 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxCreateRenderTargetTexture",
                "a render target has a zero extent", ra);
    }
    if (samples >= 2u) {
        if (handle == nullptr || !eu4_live_range_readable(handle, 0x193u)) {
            stop_ex(StopKind::Boundary, rva, "_GfxCreateRenderTargetTexture",
                    "the render target master is unreadable", ra);
        }
        if (static_cast<const uint8_t *>(handle)[0x192] != 0) {
            stop_ex(StopKind::Boundary, rva, "_GfxCreateRenderTargetTexture",
                    "multisampled render targets are outside the admitted Metal path", ra);
        }
    }
    uint32_t internal_format = 0, header_bpp = 0;
    if (format == 20u) {
        internal_format = 0x822eu;
        header_bpp = 4;
    } else if (format == 11u) {
        internal_format = 0x8058u;
        header_bpp = 4;
    } else if (format == 9u) {
        internal_format = 0x8051u;
        header_bpp = 3;
    } else {
        stop_ex(StopKind::Boundary, rva, "_GfxCreateRenderTargetTexture",
                "the render target format is outside the admitted Metal targets", ra);
    }
    auto *header = static_cast<uint8_t *>(
        ::operator new(0x44, std::nothrow));
    if (header == nullptr) {
        stop_ex(StopKind::Invariant, rva, "_GfxCreateRenderTargetTexture",
                "render target header allocation failed", ra);
    }
    std::memset(header, 0, 0x1c);
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
    uint32_t target_index = EU4_NO_TARGET;
    char reason[256] = "";
    const Eu4Status status = eu4_live_metal_create_render_target_texture(
        adapter, header, width, height, internal_format,
        depth_flag != 0 ? 32u : 0u, &texture_index, &target_index, reason,
        sizeof reason);
    if (status != EU4_OK) {
        ::operator delete(header);
        stop_ex(status == EU4_UNSUPPORTED ? StopKind::Boundary
                                          : StopKind::ExecutionFailed,
                rva, "_GfxCreateRenderTargetTexture",
                reason[0] ? reason : "render target creation failed", ra);
    }
    store_u32_at(header, 0x04, texture_index);
    const uint32_t framebuffer_identity = target_index + 1u;
    store_u32_at(header, 0x08, framebuffer_identity);
    store_u32_at(header, 0x0c, framebuffer_identity);
    store_u32_at(header, 0x10, depth_flag != 0 ? framebuffer_identity : 0u);
    header[0x19] = 1;
    header[0x1a] = depth_flag != 0 ? 1 : 0;
    store_u32_at(header, 0x28, width);
    store_u32_at(header, 0x2c, height);
    store_u32_at(header, 0x30, format);
    store_u32_at(header, 0x34, header_bpp);
    store_u32_at(header, 0x40, 0);
    char info[160];
    std::snprintf(info, sizeof info,
                  "w=%u h=%u fmt=%u depth=%u texture=%u target=%u", width,
                  height, format, depth_flag != 0 ? 1u : 0u, texture_index,
                  target_index);
    record_event("render_target_created", rva,
                 "_GfxCreateRenderTargetTexture", info);
    return header;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_resolve(void *handle, void *header) {
    if (header == nullptr) return;
    constexpr uint64_t rva = 0x15ece13;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxResolve",
                "the resolve handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva, "_GfxResolve", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxResolve", ra));
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, kGfxInitMasterSize) ||
        !eu4_live_range_readable(header, 0x30)) {
        stop_ex(StopKind::Boundary, rva, "_GfxResolve",
                "the resolve master or texture header is unreadable", ra);
    }
    const uint32_t width = load_u32_at(header, 0x28);
    const uint32_t height = load_u32_at(header, 0x2c);
    const void *bound_target = gfx_load_pointer(master, kGfxDrawTargetOffset);
    uint32_t target_index = EU4_NO_TARGET;
    char reason[192] = "";
    if (bound_target == nullptr) {
        if (eu4_live_metal_default_target(adapter, &target_index, reason,
                                          sizeof reason) != EU4_OK) {
            stop_ex(StopKind::ExecutionFailed, rva, "_GfxResolve",
                    reason[0] ? reason : "default target resolution failed", ra);
        }
    } else {
        if (!eu4_live_range_readable(bound_target, 0x44)) {
            stop_ex(StopKind::Boundary, rva, "_GfxResolve",
                    "the bound render target header is unreadable", ra);
        }
        if (eu4_live_metal_render_target_index(adapter, bound_target,
                                               &target_index, reason,
                                               sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, "_GfxResolve",
                    reason[0] ? reason
                              : "the bound render target is not registered", ra);
        }
        if (load_u32_at(bound_target, 0x0c) != target_index + 1u) {
            stop_ex(StopKind::Boundary, rva, "_GfxResolve",
                    "the bound render target identity does not match the adapter", ra);
        }
    }
    uint64_t caller_rva = 0;
    eu4_caller_identity(ra, g_identity.image_base, &caller_rva);
    bool observed = false;
    const Eu4Status status = eu4_live_metal_resolve_texture(
        adapter, target_index, header, width, height, reason, sizeof reason, caller_rva, &observed);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, "_GfxResolve",
                reason[0] ? reason : "resolve was rejected by Metal", ra);
    }
    if (observed) record_event("destination_observed", rva, "_GfxResolve", "post_transfer_readback");
    if (eu4_live_metal_take_direct_transition(adapter) && !observed) publish_report();
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_clear_texture(void *header) {
    constexpr uint64_t rva = 0x15ec836;
    const void *ra = __builtin_return_address(0);
    if (header == nullptr) return;
    if (!eu4_live_range_readable(header, 0x1c)) {
        stop_ex(StopKind::Boundary, rva, "_GfxClearTexture",
                "the texture header is unreadable", ra);
    }
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxClearTexture", ra));
    auto *bytes = static_cast<uint8_t *>(header);
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_destroy_texture(adapter, header,
                                                            reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, "_GfxClearTexture",
                reason[0] ? reason : "texture retirement was refused", ra);
    }
    if (bytes[0x1a] != 0) {
        store_u32_at(header, 0x10, 0);
        bytes[0x1a] = 0;
    }
    if (bytes[0x19] != 0) {
        store_u32_at(header, 0x08, 0);
        bytes[0x19] = 0;
    }
    if (bytes[0x1b] != 0) {
        store_u32_at(header, 0x14, 0);
        bytes[0x1b] = 0;
    }
    store_u32_at(header, 0x0c, 0);
    store_u32_at(header, 0x04, 0);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_update_texture(void *handle, const void *data,
                                   int32_t width, int32_t height, void *unused,
                                   void *header) {
    constexpr uint64_t rva = 0x15ec66f;
    const void *ra = __builtin_return_address(0);
    (void)handle;
    (void)unused;
    if (header == nullptr) return;
    if (!eu4_live_range_readable(header, 0x38)) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateTexture",
                "the update-texture header is unreadable", ra);
    }
    if (width <= 0 || height <= 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateTexture",
                "zero or negative texture extents are outside the admitted in-place upload", ra);
    }
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxUpdateTexture", ra));
    const uint32_t index = eu4_live_metal_lookup_texture(adapter, header);
    if (index == EU4_NO_TEXTURE_INDEX) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateTexture",
                "the updated texture header is not registered", ra);
    }
    if (load_u32_at(header, 0x18) != 0 ||
        load_u32_at(header, 0x1c) != 0x8058u ||
        load_u32_at(header, 0x20) != 0x80e1u ||
        load_u32_at(header, 0x24) != 0x1401u ||
        load_u32_at(header, 0x28) != static_cast<uint32_t>(width) ||
        load_u32_at(header, 0x2c) != static_cast<uint32_t>(height) ||
        load_u32_at(header, 0x34) != 4u) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateTexture",
                "texture storage redefinition is outside the admitted in-place RGBA8 upload", ra);
    }
    const uint64_t payload =
        static_cast<uint64_t>(static_cast<uint32_t>(width)) *
        static_cast<uint64_t>(static_cast<uint32_t>(height)) * 4u;
    if (payload > SIZE_MAX || data == nullptr ||
        !eu4_live_range_readable(data, static_cast<size_t>(payload))) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateTexture",
                "the update-texture pixels are null or unreadable", ra);
    }
    Eu4Operation operation = {};
    operation.kind = EU4_OP_TEXTURE_UPDATE;
    operation.value.texture_update.texture = index;
    operation.value.texture_update.level = 0;
    operation.value.texture_update.data.data =
        const_cast<uint8_t *>(static_cast<const uint8_t *>(data));
    operation.value.texture_update.data.size = static_cast<size_t>(payload);
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_submit_op(adapter, &operation,
                                                      reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, "_GfxUpdateTexture",
                reason[0] ? reason : "texture update was refused", ra);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_viewport(void *handle, const void *rectangle) {
    constexpr uint64_t rva = 0x15ea4f8;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxSetViewPort", ra);
    if (!eu4_live_range_readable(rectangle, eu4::re::gfx::kGfxInitViewportSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetViewPort",
                "the viewport rectangle range is unreadable", ra);
    }
    std::memcpy(static_cast<uint8_t *>(master) + eu4::re::gfx::kGfxInitViewportOffset,
                rectangle, eu4::re::gfx::kGfxInitViewportSize);
}

extern "C" __attribute__((visibility("default")))
int eu4_metal_live_begin_scene(void *handle) {
    constexpr uint64_t rva = 0x15ea6df;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxBeginScene", ra);
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, kGfxInitMasterSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxBeginScene",
                "the engine master is unreadable", ra);
    }
    const void *shader = gfx_load_pointer(master, kGfxDrawShaderOffset);
    if (shader != nullptr) {
        if (!eu4_live_range_readable(
                shader, kGfxShaderAttributeCountOffset + sizeof(std::int32_t))) {
            stop_ex(StopKind::Boundary, rva, "_GfxBeginScene",
                    "the current shader attribute header is unreadable", ra);
        }
        const std::int32_t attribute_count =
            load_i32_at(shader, kGfxShaderAttributeCountOffset);
        if (attribute_count > 0) {
            const std::uint64_t records_bytes =
                static_cast<std::uint64_t>(attribute_count) *
                kGfxShaderAttributeStride;
            const void *records =
                gfx_load_pointer(shader, kGfxShaderAttributeBaseOffset);
            if (records == nullptr || records_bytes > SIZE_MAX ||
                !eu4_live_range_readable(
                    records, static_cast<std::size_t>(records_bytes))) {
                stop_ex(StopKind::Boundary, rva, "_GfxBeginScene",
                        "the current shader attribute array is unreadable", ra);
            }
        }
        // Metal encodes enabled attributes from the current shader at draw time;
        // clearing the master's current-shader pointer retires the GL array state.
        store_ptr_at(master, kGfxDrawShaderOffset, nullptr);
    }
    if (gfx_apply_blend(master, gfx_load_pointer(master, kGfxInitBlendSlotOffset), 0) != 0) {
        stop_ex(StopKind::Invariant, rva, "_GfxBeginScene",
                "default blend state apply failed", ra);
    }
    return 1;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_render_target(void *handle, void *target) {
    constexpr uint64_t rva = 0x15ed004;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxSetRenderTarget", ra);
    using namespace eu4::re::gfx;
    uint32_t width = load_u32_at(master, kGfxInitWindowSizeOffset);
    uint32_t height = load_u32_at(master, kGfxInitWindowSizeOffset + 4);
    uint32_t target_index = EU4_NO_TARGET;
    if (target != nullptr) {
        if (!eu4_live_range_readable(target, 0x44)) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetRenderTarget",
                    "the render target header is unreadable", ra);
        }
        Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
            require_active_adapter(rva, "_GfxSetRenderTarget", ra));
        char reason[160] = "";
        if (eu4_live_metal_render_target_index(adapter, target, &target_index,
                                               reason, sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetRenderTarget",
                    reason[0] ? reason
                              : "the render target header is not registered",
                    ra);
        }
        if (load_u32_at(target, 0x0c) != target_index + 1u) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetRenderTarget",
                    "the render target header identity does not match the adapter",
                    ra);
        }
        width = load_u32_at(target, 0x28);
        height = load_u32_at(target, 0x2c);
    }
    const uint32_t old_x =
        load_u32_at(master, kGfxInitViewportOffset + 8);
    const uint32_t old_y =
        load_u32_at(master, kGfxInitViewportOffset + 0xc);
    store_u32_at(master, kGfxInitViewportOffset, height);
    store_u32_at(master, kGfxInitViewportOffset + 4, width);
    store_u32_at(master, kGfxInitViewportOffset + 8, old_x);
    store_u32_at(master, kGfxInitViewportOffset + 0xc, old_y);
    store_u32_at(master, kGfxInitViewportOffset + 0x10, 0);
    store_u32_at(master, kGfxInitViewportOffset + 0x14, 0);
    store_ptr_at(master, kGfxDrawTargetOffset, target);
    if (target != nullptr) {
        char info[128];
        std::snprintf(info, sizeof info, "w=%u h=%u target=%u target_index=%u",
                      width, height, target_index + 1u, target_index);
        record_event("render_target_bound", rva, "_GfxSetRenderTarget", info);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_clear(void *handle, uint32_t flags, const float *color) {
    constexpr uint64_t rva = 0x15ea552;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxClear", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxClear", ra));
    if (!eu4_live_range_readable(master, eu4::re::gfx::kGfxInitMasterSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "the clear master is unreadable", ra);
    }
    if (color != nullptr && !eu4_live_range_readable(color, sizeof(float) * 4u)) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "the clear colour is unreadable", ra);
    }
    const void *bound_target =
        gfx_load_pointer(master, eu4::re::gfx::kGfxDrawTargetOffset);
    Eu4Clear clear = {};
    if (!eu4::re::gfx::gfx_clear_translate(master, flags, color, &clear)) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "clear is outside the admitted translation domain", ra);
    }
    char reason[256] = "";
    if (bound_target == nullptr) {
        if (eu4_live_metal_default_target(adapter, &clear.target, reason,
                                          sizeof reason) != EU4_OK) {
            stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                    reason[0] ? reason : "default target resolution failed", ra);
        }
    } else {
        if (!eu4_live_range_readable(bound_target, 0x44)) {
            stop_ex(StopKind::Boundary, rva, "_GfxClear",
                    "the bound render target header is unreadable", ra);
        }
        if (eu4_live_metal_render_target_index(adapter, bound_target,
                                               &clear.target, reason,
                                               sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, "_GfxClear",
                    reason[0] ? reason
                              : "the bound render target is not registered",
                    ra);
        }
        if (load_u32_at(bound_target, 0x0c) != clear.target + 1u) {
            stop_ex(StopKind::Boundary, rva, "_GfxClear",
                    "the bound render target identity does not match the adapter",
                    ra);
        }
    }
    Eu4Operation operation = {};
    operation.kind = EU4_OP_CLEAR;
    operation.value.clear = clear;
    uint64_t caller_rva = 0;
    eu4_caller_identity(ra, g_identity.image_base, &caller_rva);
    const bool checkpoint_due =
        bound_target == nullptr && eu4_live_metal_checkpoint_due(adapter);
    if (eu4_live_metal_submit_op_at_program(adapter, &operation, caller_rva,
                                            nullptr, reason, sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                reason[0] ? reason : "canonical clear admission failed", ra);
    }
    const Eu4Status submitted =
        checkpoint_due && !eu4_live_metal_checkpoint_due(adapter)
            ? EU4_OK
            : checkpoint_due
                ? eu4_live_metal_checkpoint_readback(adapter, clear.target, "clear",
                                                      reason, sizeof reason)
                : eu4_live_metal_commit_pending(adapter, reason, sizeof reason);
    if (submitted != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                reason[0] ? reason : "clear submission failed", ra);
    }
    if (checkpoint_due) {
        @autoreleasepool {
            record_event("checkpoint_committed", rva, "_GfxClear", "payload_verified");
        }
    }
    if (eu4_live_metal_take_direct_transition(adapter) && !checkpoint_due)
        publish_report();
    (void)ra;
}

void wrapper_draw_common(void *handle, int32_t count_arg, int32_t first_arg,
                         bool indexed, int32_t base_vertex) {
    const uint64_t rva = indexed ? 0x15eaa77 : 0x15ea789;
    const char *symbol = indexed ? "_GfxDrawIndexed" : "_GfxDraw";
    using namespace eu4::re::gfx;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the engine handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva, symbol, ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, symbol, ra));
    if (!eu4_live_range_readable(master, kGfxDrawMasterMinSize)) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the engine master is unreadable", ra);
    }
    const void *shader = gfx_load_pointer(master, kGfxDrawShaderOffset);
    if (shader == nullptr) {
        @autoreleasepool {
            record_event("draw_without_shader", rva, symbol, "returned_without_effect");
        }
        return;
    }
    if (!eu4_live_range_readable(shader, kGfxDrawShaderMinSize)) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the current shader header is unreadable", ra);
    }
    uint32_t index_buffer = EU4_NO_BUFFER;
    if (indexed) {
        if (base_vertex != 0) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "nonzero indexed base vertex is unsupported", ra);
        }
        index_buffer = eu4_live_metal_bound_index_buffer(adapter);
        if (index_buffer == EU4_NO_BUFFER) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the indexed draw has no bound index buffer", ra);
        }
    }
    char reason[256] = "";
    EngineAttributeLayout engine_layout = {};
    if (!decode_attribute_layout(shader, &engine_layout, reason, sizeof reason)) {
        stop_ex(StopKind::Boundary, rva, symbol,
                reason[0] ? reason : "the engine attribute layout is unreadable", ra);
    }
    uint32_t program_index = EU4_NO_PROGRAM;
    const Eu4MetalProgram *program = nullptr;
    if (eu4_live_metal_shader_program(adapter, shader, &program_index, &program,
                                      reason, sizeof reason) != EU4_OK ||
        program == nullptr) {
        stop_ex(StopKind::Boundary, rva, symbol,
                reason[0] ? reason : "the shader has no linked Metal program", ra);
    }

    GfxVertexLayout layouts[kGfxDrawMaxAttributes] = {};
    Eu4Attribute unbound[kGfxDrawMaxAttributes] = {};
    size_t layout_count = 0, unbound_count = 0;
    for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX; location++) {
        const Eu4MetalAttribute &required = program->attributes[location];
        if (required.components == 0) continue;
        const EngineAttribute *record = nullptr;
        for (size_t i = 0; i < engine_layout.count; i++) {
            if (engine_layout.records[i].location == location) {
                record = &engine_layout.records[i];
                break;
            }
        }
        if (record == nullptr) {
            if (!eu4_live_metal_attribute_unbound(adapter, shader, program_index,
                                                  location)) {
                stop_ex(StopKind::Boundary, rva, symbol,
                        "a program attribute has no engine layout record and no unbound provenance", ra);
            }
            /* The translator assigned a free location because the engine binds
               no record for this declared input. The original GL linker leaves
               the array disabled there; carry the verified generic default in
               the canonical constant-attribute representation. */
            if (layout_count + unbound_count >= kGfxDrawMaxAttributes) {
                stop_ex(StopKind::Boundary, rva, symbol,
                        "the program attribute interface exceeds the draw seam capacity", ra);
            }
            Eu4Attribute &attribute = unbound[unbound_count++];
            attribute.location = location;
            attribute.enabled = false;
            attribute.constant = true;
            attribute.components = required.components;
            attribute.gl_type = 0x1406u;
            attribute.buffer_index = EU4_NO_BUFFER;
            attribute.constant_value[3] = 1.0f;
            std::snprintf(attribute.name, sizeof attribute.name, "%s", required.name);
            continue;
        }
        if (record->components < required.components) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "a program attribute has no compatible engine layout record", ra);
        }
        if (layout_count >= kGfxDrawMaxAttributes ||
            record->element_offset > static_cast<uint32_t>(INT32_MAX)) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the engine attribute layout exceeds the draw seam capacity", ra);
        }
        GfxVertexLayout &layout = layouts[layout_count++];
        layout.slot = record->slot;
        layout.location = record->location;
        const char *name = required.name[0] != '\0' ? required.name : record->name;
        std::snprintf(layout.name, sizeof layout.name, "%s", name);
        layout.components = record->components;
        layout.gl_type = record->gl_type;
        layout.normalized = record->normalized;
        layout.integer = false;
        layout.divisor = record->divisor;
        layout.element_offset = static_cast<int32_t>(record->element_offset);
    }
    if (layout_count == 0) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the linked program declares no vertex attributes", ra);
    }

    GfxUniformBinding bindings[kGfxDrawMaxUniformSlots] = {};
    size_t binding_count = 0;
    const bool cb_dirty =
        static_cast<const uint8_t *>(master)[kDirtyOffset] != 0;
    GfxRetainedUniforms *retained = eu4_live_metal_retained_uniforms_for_program(
        adapter, shader, program_index);
    if (retained == nullptr) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the retained uniform storage is unavailable", ra);
    }
    for (uint32_t slot = 0; slot < kSlotCount; slot++) {
        const int32_t location =
            load_i32_at(shader, kGfxDrawShaderSlotLocationsOffset + slot * 4u);
        if (location < 0) continue;
        GfxUniformBinding &binding = bindings[binding_count++];
        binding.slot = slot;
        binding.location = location;
        binding.vec4_count =
            load_u32_at(master, kWordCountBase + slot * kSlotStride);
        if (cb_dirty) {
            const void *cb_header =
                gfx_load_pointer(master, kBufferBase + slot * kSlotStride);
            if (cb_header == nullptr ||
                !eu4_live_range_readable(cb_header, kGfxDrawCbHeaderMinSize)) {
                stop_ex(StopKind::Boundary, rva, symbol,
                        "an active constant-buffer header is unreadable", ra);
            }
            if (binding.vec4_count == 0 ||
                binding.vec4_count > kGfxDrawMaxUniformVec4s) {
                stop_ex(StopKind::Boundary, rva, symbol,
                        "an active constant-buffer extent is outside the seam domain", ra);
            }
            const uint32_t dwords = load_u32_at(cb_header, 0);
            const void *payload = gfx_load_pointer(cb_header, 8);
            const uint64_t payload_bytes =
                static_cast<uint64_t>(binding.vec4_count) * 16u;
            if (payload == nullptr ||
                static_cast<uint64_t>(dwords) * 4u < payload_bytes ||
                !eu4_live_range_readable(payload,
                                         static_cast<size_t>(payload_bytes))) {
                stop_ex(StopKind::Boundary, rva, symbol,
                        "an active constant-buffer payload is unreadable", ra);
            }
            binding.cb_header = cb_header;
            binding.cb_header_size = kGfxDrawCbHeaderMinSize;
            binding.cb_payload = payload;
            binding.cb_payload_size = static_cast<size_t>(payload_bytes);
        } else if (binding.vec4_count == 0 && retained->initialized) {
            for (const GfxRetainedUniformSlot &saved : retained->slots) {
                if (saved.present && saved.slot == slot && saved.byte_count != 0 &&
                    saved.byte_count % 16u == 0) {
                    binding.vec4_count =
                        static_cast<uint32_t>(saved.byte_count / 16u);
                    break;
                }
            }
        }
    }
    if (binding_count == 0) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "no active shader uniform slot", ra);
    }

    const void *master_target = gfx_load_pointer(master, kGfxDrawTargetOffset);
    uint32_t target_index = EU4_NO_TARGET;
    if (master_target == nullptr) {
        if (eu4_live_metal_default_target(adapter, &target_index, reason,
                                          sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    reason[0] ? reason : "the default target is unavailable", ra);
        }
    } else {
        if (!eu4_live_range_readable(master_target, 0x44)) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the bound render target header is unreadable", ra);
        }
        if (eu4_live_metal_render_target_index(adapter, master_target,
                                               &target_index, reason,
                                               sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    reason[0] ? reason
                              : "the bound render target is not registered",
                    ra);
        }
        if (load_u32_at(master_target, 0x0c) != target_index + 1u) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the bound render target identity does not match the adapter",
                    ra);
        }
    }

    GfxVertexStreamBinding vertex_streams[kGfxDrawMaxVertexSlots] = {};
    uint32_t used_stream_mask = 0;
    for (size_t i = 0; i < layout_count; i++) {
        if (layouts[i].slot < kGfxDrawMaxVertexSlots) {
            used_stream_mask |= 1u << layouts[i].slot;
        }
    }
    for (uint32_t slot = 0; slot < kGfxDrawMaxVertexSlots; slot++) {
        if ((used_stream_mask & (1u << slot)) == 0) continue;
        const void *vertex_buffer = gfx_load_pointer(
            master, kGfxDrawVertexBuffer0Offset + static_cast<size_t>(slot) * 8u);
        if (vertex_buffer == nullptr ||
            !eu4_live_range_readable(vertex_buffer, kGfxVertexBufferHeaderSize)) {
            std::snprintf(reason, sizeof reason,
                          "the vertex buffer header for slot %u is unreadable", slot);
            stop_ex(StopKind::Boundary, rva, symbol, reason, ra);
        }
        const uint32_t vb_index =
            eu4_live_metal_lookup_buffer(adapter, vertex_buffer);
        if (vb_index == EU4_NO_BUFFER) {
            std::snprintf(reason, sizeof reason,
                          "the vertex buffer for slot %u is not a registered Metal resource",
                          slot);
            stop_ex(StopKind::Boundary, rva, symbol, reason, ra);
        }
        vertex_streams[slot] = {.buffer = vertex_buffer, .buffer_index = vb_index};
    }

    Eu4State state = {};
    state.gl_captured = true;
    const uint8_t *blend = static_cast<const uint8_t *>(master) +
                           kGfxInitBlendSnapshotOffset;
    const uint8_t *depth = static_cast<const uint8_t *>(master) +
                           kGfxInitDepthSnapshotOffset;
    const uint8_t *raster = static_cast<const uint8_t *>(master) +
                            kGfxInitRasterSnapshotOffset;
    state.blend = blend[0] != 0;
    state.alpha_test = blend[1] != 0;
    state.alpha_ref = 0.0f;
    state.alpha_func = load_u32_at(blend, 0x1c);
    state.blend_src_rgb = load_u32_at(blend, 0x04);
    state.blend_dst_rgb = load_u32_at(blend, 0x08);
    state.blend_eq_rgb = load_u32_at(blend, 0x0c);
    state.blend_src_alpha = load_u32_at(blend, 0x10);
    state.blend_dst_alpha = load_u32_at(blend, 0x14);
    state.blend_eq_alpha = load_u32_at(blend, 0x18);
    if (blend[2] == 0) {
        state.blend_src_alpha = state.blend_src_rgb;
        state.blend_dst_alpha = state.blend_dst_rgb;
        state.blend_eq_alpha = state.blend_eq_rgb;
    }
    for (size_t i = 0; i < 4; i++) state.color_mask[i] = blend[0x20 + i];

    state.depth_test = depth[0] != 0;
    state.depth_write = depth[1] != 0;
    state.depth_func = load_u32_at(depth, 0x04);
    state.depth_range[0] = 0.0f;
    state.depth_range[1] = 1.0f;
    state.stencil_test = depth[0x08] != 0;
    state.stencil_value_mask = load_u32_at(depth, 0x0c);
    state.stencil_write_mask = load_u32_at(depth, 0x10);
    state.stencil_func = load_u32_at(depth, 0x14);
    state.stencil_fail = load_u32_at(depth, 0x18);
    state.stencil_zfail = load_u32_at(depth, 0x1c);
    state.stencil_zpass = load_u32_at(depth, 0x20);
    state.stencil_ref = 0;

    state.cull_mode = load_u32_at(raster, 0x00);
    state.polygon_mode_front = load_u32_at(raster, 0x04);
    state.polygon_mode_back = state.polygon_mode_front;
    state.front_face = load_u32_at(raster, 0x08);
    state.scissor = raster[0x0c] != 0;
    state.cull = raster[0x0d] != 0;
    if (state.scissor) {
        stop_ex(StopKind::Boundary, rva, symbol,
                "the master retains no scissor rectangle for the draw", ra);
    }
    state.dither = true;
    state.multisample = true;
    state.viewport[0] = load_i32_at(master, kGfxInitViewportOffset + 0x10);
    state.viewport[1] = load_i32_at(master, kGfxInitViewportOffset + 0x14);
    state.viewport[2] = load_i32_at(master, kGfxInitViewportOffset + 0x04);
    state.viewport[3] = load_i32_at(master, kGfxInitViewportOffset + 0x00);

    Eu4SamplerBinding sampler_bindings[kGfxDrawMaxSamplers] = {};
    Eu4TextureBinding texture_bindings[kGfxDrawMaxSamplers] = {};
    size_t sampler_count = 0;
    for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
        const Eu4MetalSampler &required = program->samplers[unit];
        if (required.name[0] == '\0') continue;
        if (sampler_count >= kGfxDrawMaxSamplers) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "program sampler count exceeds seam capacity", ra);
        }
        Eu4LiveMetalTextureBinding binding = {};
        if (!eu4_live_metal_get_texture_binding(adapter, unit, &binding) ||
            !binding.bound || binding.texture_index == EU4_NO_TEXTURE_INDEX) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "a program sampler unit has no bound texture", ra);
        }
        if (binding.sampler_header == nullptr ||
            !eu4_live_range_readable(binding.sampler_header, kGfxSamplerHeaderSize)) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "a bound sampler header is unreadable", ra);
        }
        const float min_lod = load_f32_at(binding.sampler_header, kGfxSamplerMinLodOffset);
        const float anisotropy =
            load_f32_at(binding.sampler_header, kGfxSamplerAnisotropyOffset);
        if (!std::isfinite(min_lod) || !std::isfinite(anisotropy)) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the bound sampler carries a non-finite parameter", ra);
        }
        Eu4SamplerBinding &sampler_binding = sampler_bindings[sampler_count];
        Eu4TextureBinding &texture_binding = texture_bindings[sampler_count];
        std::snprintf(sampler_binding.name, sizeof sampler_binding.name, "%s",
                      required.name);
        sampler_binding.unit = unit;
        texture_binding.unit = unit;
        texture_binding.texture_index = binding.texture_index;
        texture_binding.sampler.min_filter =
            load_u32_at(binding.sampler_header,
                        binding.texture_mip_levels >= 2u
                            ? kGfxSamplerMipFilterOffset
                            : kGfxSamplerMinFilterOffset);
        texture_binding.sampler.mag_filter =
            load_u32_at(binding.sampler_header, kGfxSamplerMagFilterOffset);
        texture_binding.sampler.wrap_s =
            load_u32_at(binding.sampler_header, kGfxSamplerWrapSOffset);
        texture_binding.sampler.wrap_t =
            load_u32_at(binding.sampler_header, kGfxSamplerWrapTOffset);
        texture_binding.sampler.wrap_r = texture_binding.sampler.wrap_t;
        texture_binding.sampler.min_lod = min_lod;
        texture_binding.sampler.max_lod = 1000.0f;
        texture_binding.sampler.lod_bias = 0.0f;
        texture_binding.sampler.compare_mode = 0;
        texture_binding.sampler.compare_func = 0x207u;
        texture_binding.sampler.anisotropy = anisotropy;
        texture_binding.sampler.gl_sampler_captured = true;
        sampler_count++;
    }

    Eu4Program program_view = {};
    program_view.constant_count =
        program->constants_binding == EU4_METAL_NO_BINDING ? 0u : 1u;
    GfxDrawInputs inputs = {};
    inputs.master = master;
    inputs.master_size = kGfxDrawMasterMinSize;
    inputs.shader = shader;
    inputs.shader_size = kGfxDrawShaderMinSize;
    inputs.program_index = program_index;
    inputs.program = &program_view;
    inputs.target = master_target;
    inputs.target_index = target_index;
    inputs.vertex_buffer = vertex_streams[0].buffer;
    inputs.vertex_buffer_index = vertex_streams[0].buffer_index;
    inputs.vertex_streams = vertex_streams;
    inputs.indexed = indexed;
    inputs.index_buffer = index_buffer;
    inputs.base_vertex = indexed ? base_vertex : 0;
    inputs.layouts = layouts;
    inputs.layout_count = layout_count;
    inputs.uniform = {};
    inputs.uniform_bindings = bindings;
    inputs.uniform_binding_count = binding_count;
    if (sampler_count != 0) {
        inputs.samplers = sampler_bindings;
        inputs.sampler_count = sampler_count;
        inputs.texture_bindings = texture_bindings;
        inputs.texture_binding_count = sampler_count;
    }
    inputs.state = state;

    // A dirty draw uploads the active constant buffers to the current GL
    // program regardless of which program supplied the previously retained
    // values; prepare against a fresh record for that case and let commit
    // overwrite the adapter's per-program retained values after submission.
    GfxRetainedUniforms dirty_uniforms = {};
    GfxRetainedUniforms *prepare_retained =
        cb_dirty ? &dirty_uniforms : retained;
    GfxDrawScratch scratch = {};
    GfxDrawPrepared prepared = {};
    Eu4Status status = gfx_draw_prepare(
        static_cast<void *const *>(handle), count_arg,
        indexed ? 0 : first_arg, &inputs,
        prepare_retained, &scratch, &prepared, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(StopKind::Boundary, rva, symbol,
                reason[0] ? reason : "the canonical draw could not be prepared", ra);
    }
    if (!prepared.has_operation) return;
    if (unbound_count != 0) {
        if (layout_count + unbound_count > kGfxDrawMaxAttributes) {
            stop_ex(StopKind::Boundary, rva, symbol,
                    "the combined attribute interface exceeds the draw seam capacity", ra);
        }
        for (size_t i = 0; i < unbound_count; i++) {
            scratch.attributes[layout_count + i] = unbound[i];
        }
        prepared.operation.value.draw.attributes = scratch.attributes.data();
        prepared.operation.value.draw.attribute_count = layout_count + unbound_count;
    }
    uint64_t caller_rva = 0;
    eu4_caller_identity(ra, g_identity.image_base, &caller_rva);
    status = eu4_live_metal_submit_op_at_program(
        adapter, &prepared.operation, caller_rva, program, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, symbol,
                reason[0] ? reason : "the canonical draw was rejected by Metal", ra);
    }
    gfx_draw_commit_state(static_cast<void *const *>(handle), retained, &prepared);
    if (eu4_live_metal_take_direct_transition(adapter)) publish_report();
}

void wrapper_draw(void *handle, int32_t count_arg, int32_t first_arg) {
    wrapper_draw_common(handle, count_arg, first_arg, false, 0);
}

// ---------------------------------------------------------------------------
// Single-source GL import traps (__DATA,__interpose) & guarded entries
// ---------------------------------------------------------------------------

#define EU4_GL_IMPORTS(X)                                                                 \
    X(glAlphaFunc) X(glBegin) X(glBindTexture) X(glBlendFunc) X(glClear)                  \
    X(glClearColor) X(glColor4f) X(glColorMask) X(glCopyTexSubImage2D) X(glCullFace)      \
    X(glDeleteTextures) X(glDepthFunc) X(glDepthMask) X(glDisable) X(glDrawArrays)        \
    X(glDrawElements) X(glEnable) X(glEnd) X(glFrontFace) X(glGenTextures)                \
    X(glGetBooleanv) X(glGetError) X(glGetFloatv) X(glGetIntegerv)                        \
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

/* BuildGLSL reads GL_VENDOR at return RVA 0x15eff24 to choose between the
 * texture-LOD extension and the NO_SHADER_TEXTURE_LOD define. The retained
 * authentic context reports "Apple"; this is the one admitted GL string
 * reader and value, not general GL admission. */
bool vendor_query_admitted(uint32_t caller_rva, uint32_t name) {
    return name == 0x1f00u && caller_rva == 0x15eff24u;
}

extern "C" const GLubyte *wrapper_gl_get_string(GLenum name) {
    uint64_t caller_rva = 0;
    bool in_text = false;
    char caller_text[96] = "";
    format_caller(__builtin_return_address(0), caller_text, sizeof caller_text,
                  &caller_rva, &in_text);
    if (!in_text || !vendor_query_admitted(static_cast<uint32_t>(caller_rva),
                                           static_cast<uint32_t>(name))) {
        stop_ex(StopKind::GlTrap, 0, "glGetString",
                "GL string query outside the admitted vendor reader",
                __builtin_return_address(0));
    }
    record_event("gl_vendor_supplied", 0, "glGetString", "Apple");
    return reinterpret_cast<const GLubyte *>("Apple");
}

#ifndef EU4_METAL_SHADOW  // the original keeps its GL while M shadows it
#define EU4_LIVE_INTERPOSE(name) {(const void *)trap_##name, (const void *)name},
__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} g_interpose[] __attribute__((section("__DATA,__interpose"))) = {
    EU4_GL_IMPORTS(EU4_LIVE_INTERPOSE)
    {(const void *)wrapper_gl_get_string, (const void *)glGetString},
};
#undef EU4_LIVE_INTERPOSE
#endif

#define EU4_GUARD_SITES(X)                                                                           \
    X(guard_draw_indexed_inst, 0x15eac9c, "_GfxDrawIndexedInstanced", 6, kPrologue6, StopKind::Boundary) \
    X(guard_draw_2d_lines, 0x15ead87, "_GfxDraw2dLines", 6, kPrologue6, StopKind::Boundary)          \
    X(guard_update_vb_multi, 0x15ebe5f, "_GfxUpdateVertexBufferMultiple", 6, kPrologue6, StopKind::Boundary) \
    X(guard_destroy_ib, 0x15ec1e6, "_GfxDestroyIndexBuffer", 5, kDestroyIB5, StopKind::Boundary)     \
    X(guard_gen_mips, 0x15ec6fd, "_GfxGenerateMipMaps", 5, kGenMips5, StopKind::Boundary)           \
    X(guard_update_tex_rect, 0x15ec72f, "_GfxUpdateTextureRectangle", 6, kPrologue6, StopKind::Boundary) \
    X(guard_init_rt, 0x15ec8e2, "_GfxInitializeRenderTargetTexture", 6, kPrologue6, StopKind::Boundary) \
    X(guard_resolve_tex, 0x15ece63, "_GfxResolveTexture", 6, kPrologue6, StopKind::Boundary)         \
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
constexpr uint8_t kDestroyShader6[6] = {0x48, 0x85, 0xff, 0x74, 0x1c, 0x55};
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

/* Stable externally resolvable identity for the admitted Metal replacement.
 * The debugger observer resolves this exported entry and independently follows
 * the installed original entry to it; the returned object, caller capture and
 * active-master/descriptor/ownership checks stay in the one wrapper body. */
extern "C" __attribute__((visibility("default")))
void eu4_metal_live_draw(void *handle, int32_t count_arg, int32_t first_arg) {
    wrapper_draw(handle, count_arg, first_arg);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_draw_indexed(void *handle, int32_t count_arg,
                                 uint64_t ignored, int32_t base_vertex) {
    (void)ignored;
    wrapper_draw_common(handle, count_arg, 0, true, base_vertex);
}

extern "C" __attribute__((visibility("default")))
int eu4_metal_live_present(void *handle) {
    constexpr uint64_t rva = 0x15ea6cb;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxPresent", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxPresent", ra));
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, kGfxInitWindowOffset + sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxPresent",
                "the engine master is unreadable through its window", ra);
    }
    const void *window = gfx_load_pointer(master, kGfxInitWindowOffset);
    pthread_mutex_lock(&g_report_lock);
    const void *expected_window = g_rt.init.window;
    pthread_mutex_unlock(&g_report_lock);
    if (window == nullptr || expected_window == nullptr ||
        window != expected_window) {
        stop_ex(StopKind::Invariant, rva, "_GfxPresent",
                "the master window differs from the active init window", ra);
    }
    char reason[192] = "";
    uint64_t caller_rva = 0;
    eu4_caller_identity(ra, g_identity.image_base, &caller_rva);
    if (caller_rva < g_text_start || caller_rva >= g_text_end) caller_rva = 0;
    const Eu4Status status = eu4_live_metal_present(adapter, caller_rva, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_UNSUPPORTED ? StopKind::Boundary
                                          : StopKind::ExecutionFailed,
                rva, "_GfxPresent",
                reason[0] ? reason : "native presentation refused", ra);
    }
    record_event("presented", rva, "_GfxPresent", "drawable_blit_submitted");
    (void)eu4_live_metal_take_direct_transition(adapter);
    return 1;
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_depth_stencil_state(void *handle,
                                                const void *description) {
    return create_engine_state(handle, description,
                               eu4::re::gfx::kGfxDepthDescriptorSize, 0x15e9d61,
                               "_GfxCreateDepthStencilState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_depth_state);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_vertex_buffers(void *handle, int32_t count, void *const *buffers,
                                uint32_t first_slot, const uint32_t *offsets,
                                const uint32_t *strides) {
    constexpr uint64_t rva = 0x15ebf41;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetVertexBuffers",
                "the engine handle is unreadable", ra);
    }
    require_active_master(handle, true, rva, "_GfxSetVertexBuffers", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxSetVertexBuffers", ra));
    using namespace eu4::re::gfx;
    if (count < 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetVertexBuffers",
                "the vertex-buffer count is negative", ra);
    }
    const uint32_t n = static_cast<uint32_t>(count);
    if (!gfx_vertex_binding_admitted(n, first_slot)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetVertexBuffers",
                "vertex slot range outside the four-slot master", ra);
    }
    if (!eu4_live_binding_inputs_readable(n, buffers, offsets, strides,
                                          kGfxVertexBufferHeaderSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetVertexBuffers",
                "the vertex binding inputs are unreadable", ra);
    }
    for (uint32_t i = 0; i < n; i++) {
        if (buffers[i] != nullptr &&
            eu4_live_metal_lookup_buffer(adapter, buffers[i]) == EU4_NO_BUFFER) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetVertexBuffers",
                    "the vertex buffer is not a registered Metal resource", ra);
        }
    }
    char reason[192] = "";
    const Eu4Status status = gfx_set_vertex_buffers(
        static_cast<void *const *>(handle), buffers, n, first_slot, offsets, strides,
        reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_UNSUPPORTED ? StopKind::Boundary : StopKind::Invariant,
                rva, "_GfxSetVertexBuffers",
                reason[0] ? reason : "vertex binding refused", ra);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_update_vertex_buffer(void *handle, void *buffer,
                                         const void *data, int32_t count_arg,
                                         uint32_t offset, int32_t mode) {
    constexpr uint64_t rva = 0x15ebd81;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the engine handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva, "_GfxUpdateVertexBuffer", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxUpdateVertexBuffer", ra));
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, kGfxDrawVertexDirtyOffset + 1) ||
        !eu4_live_range_readable(buffer, kGfxVertexBufferHeaderSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the master or vertex-buffer header is unreadable", ra);
    }
    const int32_t stride = load_i32_at(buffer, kGfxVertexBufferStrideOffset);
    const int32_t fallback_count = load_i32_at(buffer, kGfxVertexBufferCountOffset);
    const int32_t elements = eu4::re::gfx::gfx_effective_upload_count(fallback_count, count_arg);
    if (stride <= 0 || elements <= 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the vertex-buffer upload extent is outside the admitted domain", ra);
    }
    const uint64_t bytes =
        static_cast<uint64_t>(stride) * static_cast<uint64_t>(elements);
    if (bytes > SIZE_MAX ||
        data == nullptr ||
        !eu4_live_range_readable(data, static_cast<size_t>(bytes))) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the vertex-buffer payload is null or unreadable", ra);
    }
    const uint32_t vb_index = eu4_live_metal_lookup_buffer(adapter, buffer);
    if (vb_index == EU4_NO_BUFFER) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the vertex buffer is not a registered Metal resource", ra);
    }
    const uint64_t destination = mode == 0 ? 0u : static_cast<uint64_t>(offset);
    if (destination > SIZE_MAX || bytes > SIZE_MAX - destination) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                "the vertex-buffer Metal upload range overflows", ra);
    }
    Eu4Operation operation = {};
    operation.kind = EU4_OP_BUFFER_UPDATE;
    operation.value.buffer_update.buffer = vb_index;
    operation.value.buffer_update.offset = static_cast<size_t>(destination);
    operation.value.buffer_update.data.data = static_cast<const uint8_t *>(data);
    operation.value.buffer_update.data.size = static_cast<size_t>(bytes);
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_submit_op(adapter, &operation, reason,
                                                       sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, "_GfxUpdateVertexBuffer",
                reason[0] ? reason : "vertex buffer update was rejected by Metal", ra);
    }
    const void *shader = gfx_load_pointer(master, kGfxDrawShaderOffset);
    if (shader != nullptr) {
        if (!eu4_live_range_readable(
                shader, kGfxShaderAttributeCountOffset + sizeof(std::int32_t))) {
            stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                    "the current shader attribute header is unreadable", ra);
        }
        const int32_t attribute_count =
            load_i32_at(shader, kGfxShaderAttributeCountOffset);
        if (attribute_count > 0) {
            const uint64_t records_bytes =
                static_cast<uint64_t>(attribute_count) * kGfxShaderAttributeStride;
            const void *records =
                gfx_load_pointer(shader, kGfxShaderAttributeBaseOffset);
            if (records == nullptr || records_bytes > SIZE_MAX ||
                !eu4_live_range_readable(records,
                                         static_cast<size_t>(records_bytes))) {
                stop_ex(StopKind::Boundary, rva, "_GfxUpdateVertexBuffer",
                        "the current shader attribute array is unreadable", ra);
            }
        }
    }
    static_cast<uint8_t *>(master)[kGfxDrawVertexDirtyOffset] = 1;
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_update_index_buffer(void *handle, const void *buffer,
                                        const void *data, int32_t count_arg) {
    constexpr uint64_t rva = 0x15ec23c;
    const void *ra = __builtin_return_address(0);
    (void)handle;  // The original function does not consume its first argument.
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxUpdateIndexBuffer", ra));
    if (!eu4_live_range_readable(buffer, 8)) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateIndexBuffer",
                "the index-buffer header is unreadable", ra);
    }
    const uint32_t ib_index = eu4_live_metal_lookup_buffer(adapter, buffer);
    if (ib_index == EU4_NO_BUFFER) {
        if (load_u32_at(buffer, 4) == 0) return;
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateIndexBuffer",
                "the index buffer is not a registered Metal resource", ra);
    }
    const int32_t fallback_count = load_i32_at(buffer, 0);
    const int32_t elements = eu4::re::gfx::gfx_effective_upload_count(fallback_count, count_arg);
    if (elements <= 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateIndexBuffer",
                "the index-buffer upload extent is outside the admitted domain", ra);
    }
    const uint64_t bytes = static_cast<uint64_t>(elements) * 2u;
    if (bytes > SIZE_MAX || data == nullptr ||
        !eu4_live_range_readable(data, static_cast<size_t>(bytes))) {
        stop_ex(StopKind::Boundary, rva, "_GfxUpdateIndexBuffer",
                "the index-buffer payload is null or unreadable", ra);
    }
    Eu4Operation operation = {};
    operation.kind = EU4_OP_BUFFER_UPDATE;
    operation.value.buffer_update.buffer = ib_index;
    operation.value.buffer_update.offset = 0;
    operation.value.buffer_update.data.data = static_cast<const uint8_t *>(data);
    operation.value.buffer_update.data.size = static_cast<size_t>(bytes);
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_submit_op(adapter, &operation, reason,
                                                       sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, "_GfxUpdateIndexBuffer",
                reason[0] ? reason : "index buffer update was rejected by Metal", ra);
    }
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_index_buffer(void *handle, void *buffer) {
    /* The original returns before touching the handle or master on a null
     * element-array header. */
    if (buffer == nullptr) return;
    constexpr uint64_t rva = 0x15ec28e;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetIndexBuffer",
                "the engine handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva,
                                         "_GfxSetIndexBuffer", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxSetIndexBuffer", ra));
    if (!eu4_live_range_readable(master, 0x6c)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetIndexBuffer",
                "the engine master is unreadable", ra);
    }
    if (!eu4_live_range_readable(buffer, 8)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetIndexBuffer",
                "the index-buffer header is null or unreadable", ra);
    }
    const uint32_t count = load_u32_at(buffer, 0);
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_bind_index_buffer(
        adapter, buffer, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetIndexBuffer",
                reason[0] ? reason : "index-buffer binding refused", ra);
    }
    store_u32_at(master, 0x68, count);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_shader(void *handle, void *shader) {
    constexpr uint64_t rva = 0x15ebbb0;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetShader",
                "the engine handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva, "_GfxSetShader", ra);
    (void)require_active_adapter(rva, "_GfxSetShader", ra);
    using namespace eu4::re::gfx;
    if (!eu4_live_range_readable(master, kGfxDrawVertexDirtyOffset + 1)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetShader",
                "the engine master is unreadable", ra);
    }
    if (shader != nullptr) {
        const void *previous = gfx_load_pointer(master, kGfxDrawShaderOffset);
        if (previous != shader && previous != nullptr) {
            if (!eu4_live_range_readable(
                    previous, kGfxShaderAttributeCountOffset + sizeof(std::uint32_t))) {
                stop_ex(StopKind::Boundary, rva, "_GfxSetShader",
                        "the old shader header is unreadable", ra);
            }
            const std::uint32_t count =
                load_u32_at(previous, kGfxShaderAttributeCountOffset);
            if (static_cast<std::int32_t>(count) > 0) {
                const void *records =
                    gfx_load_pointer(previous, kGfxShaderAttributeBaseOffset);
                const std::uint64_t bytes =
                    static_cast<std::uint64_t>(count) * kGfxShaderAttributeStride;
                if (records == nullptr || bytes > SIZE_MAX ||
                    !eu4_live_range_readable(records, static_cast<std::size_t>(bytes))) {
                    stop_ex(StopKind::Boundary, rva, "_GfxSetShader",
                            "the old shader attribute array is unreadable", ra);
                }
            }
        }
        if (!eu4_live_range_readable(shader, kGfxShaderHeaderSize)) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetShader",
                    "the shader header is unreadable", ra);
        }
    }
    char reason[192] = "";
    const Eu4Status status = gfx_set_shader(
        static_cast<void *const *>(handle), shader, nullptr, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_UNSUPPORTED ? StopKind::Boundary : StopKind::Invariant,
                rva, "_GfxSetShader",
                reason[0] ? reason : "shader replacement refused", ra);
    }
}

void metal_set_texture_binding(void *context,
                               const eu4::re::gfx::GfxTextureBindEffect *effect) {
    auto *adapter = static_cast<Eu4LiveMetalAdapter *>(context);
    if (adapter == nullptr || effect == nullptr ||
        effect->unit >= EU4_LIVE_MAX_TEXTURE_UNITS) {
        stop_ex(StopKind::Invariant, 0x15ecbf2, "_GfxSetTextures",
                "texture binding is outside the Metal binding table",
                __builtin_return_address(0));
    }
    eu4_live_metal_set_texture_binding(adapter, effect->unit,
                                       effect->texture_name, effect->sampler,
                                       effect->texture_mip_levels);
}

extern "C" __attribute__((visibility("default")))
void eu4_metal_live_set_textures(void *handle, uint32_t count,
                                 void *const *textures, uint32_t flags,
                                 uint32_t base_unit, void *const *samplers) {
    using namespace eu4::re::gfx;
    constexpr uint64_t rva = 0x15ecbf2;
    const void *ra = __builtin_return_address(0);
    if (!eu4_live_range_readable(handle, sizeof(void *))) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                "the engine handle is unreadable", ra);
    }
    void *master = require_active_master(handle, true, rva, "_GfxSetTextures", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxSetTextures", ra));
    if (!eu4_live_range_readable(master, kGfxSetTexturesMasterExtent)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                "the engine master is unreadable", ra);
    }
    if ((flags & 3u) != 0 && count != 0) {
        if (textures == nullptr) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                    "the texture array is null", ra);
        }
        const uint64_t bytes =
            static_cast<uint64_t>(count) * sizeof(void *);
        if (bytes > SIZE_MAX || !eu4_live_range_readable(
                                    textures, static_cast<size_t>(bytes))) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                    "the texture array is unreadable", ra);
        }
        if (samplers != nullptr &&
            !eu4_live_range_readable(samplers, static_cast<size_t>(bytes))) {
            stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                    "the sampler array is unreadable", ra);
        }
        const void *fallback =
            gfx_load_pointer(master, kGfxMasterFallbackTextureOffset);
        for (uint32_t i = 0; i < count; ++i) {
            const void *texture = textures[i];
            if (texture == nullptr) texture = fallback;
            if (texture == nullptr ||
                !eu4_live_range_readable(texture, kGfxTextureHeaderSize)) {
                stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                        "a texture header is null or unreadable", ra);
            }
            if (eu4_live_metal_lookup_sampleable_texture(adapter, texture) ==
                EU4_NO_TEXTURE_INDEX) {
                stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                        eu4_live_metal_texture_is_projected(adapter, texture)
                            ? "a projected texture is not sampleable"
                            : "a texture is not a registered Metal resource",
                        ra);
            }
            const void *sampler = samplers != nullptr ? samplers[i] : nullptr;
            if (sampler != nullptr &&
                !eu4_live_range_readable(sampler, kGfxSamplerHeaderSize)) {
                stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                        "a sampler header is unreadable", ra);
            }
            uint32_t unit = base_unit + i;
            if (sampler != nullptr) {
                std::memcpy(&unit,
                            static_cast<const uint8_t *>(sampler) +
                                kGfxSamplerTextureUnitOffset,
                            sizeof unit);
            }
            if ((flags & 1u) != 0 && unit >= EU4_LIVE_MAX_TEXTURE_UNITS) {
                stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                        "texture unit is outside the Metal binding table", ra);
            }
            if ((flags & 2u) != 0) {
                const uint32_t shifted = unit + 0x0fu;
                if (shifted < unit ||
                    shifted >= EU4_LIVE_MAX_TEXTURE_UNITS) {
                    stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                            "shifted texture unit is outside the Metal binding table",
                            ra);
                }
            }
        }
    }
    GfxTextureEffects effects = {adapter, metal_set_texture_binding};
    char reason[192] = "";
    if (gfx_set_textures(static_cast<void *const *>(handle), count, textures,
                         flags, base_unit, samplers, &effects, reason,
                         sizeof reason) != EU4_OK) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetTextures",
                reason[0] ? reason : "texture binding refused", ra);
    }
}

extern "C" __attribute__((visibility("default")))
void *eu4_metal_live_create_blend_state(void *handle, const void *description) {
    return create_engine_state(handle, description,
                               eu4::re::gfx::kGfxBlendDescriptorSize, 0x15e9d11,
                               "_GfxCreateBlendState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_blend_state);
}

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
        {0x15ea0bf, "_GfxSetBlendState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_blend_state)},
        {0x15ea261, "_GfxSetDepthStencilState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_depth_state)},
        {0x15ea35a, "_GfxSetRasterizerState", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_rasterizer_state)},
        {0x15ec3dd, "_GfxDestroyBlendState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_blend)},
        {0x15ec419, "_GfxDestroyDepthStencilState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_depth)},
        {0x15ec42a, "_GfxDestroyRasterizerState", 7, kDestroyState7, 0, "destroy_guard", "expected_unsupported_engine_boundary", FN_PTR(wrapper_destroy_raster)},
        {0x15e9d11, "_GfxCreateBlendState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_blend_state)},
        {0x15e9d61, "_GfxCreateDepthStencilState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_depth_stencil_state)},
        {0x15e9db2, "_GfxCreateRasterizerState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_rasterizer_state)},
        {0x15ea6df, "_GfxBeginScene", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_begin_scene)},
        {0x15ea552, "_GfxClear", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_clear)},
        {0x15ea6cb, "_GfxPresent", 11, kPresent11, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_present)},
        {0x15ea789, "_GfxDraw", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_draw)},
        {0x15eaa77, "_GfxDrawIndexed", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_draw_indexed)},
        {0x15ea4f8, "_GfxSetViewPort", 8, kSetViewPort8, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_viewport)},
        {0x15eae97, "_GfxCreateShader", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_shader)},
        {0x1511f65, "_GfxAddVertexLayout callsite", 5, nullptr, 0x15eaec7, "callsite", "replacement", FN_PTR(wrapper_add_vertex_layout)},
        {0x15eafae, "_GfxAddVertexShader", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_add_vertex_shader)},
        {0x15eb425, "_GfxAddPixelShader", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_add_pixel_shader)},
        {0x15eb884, "_GfxLinkShader", 7, kLinkShader7, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_link_shader)},
        {0x15ebb1c, "_GfxDestroyShader", 6, kDestroyShader6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_destroy_shader)},
        {0x15ec43b, "_GfxInitializeTexture", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_initialize_texture)},
        {0x15ecb7f, "_GfxCreateRenderTargetTexture", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_render_target_texture)},
        {0x15ecf12, "_GfxCreateSampler", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_sampler)},
        {0x15ebcb3, "_GfxCreateVertexBuffer", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_vertex_buffer)},
        {0x15ec154, "_GfxCreateIndexBuffer", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_create_index_buffer)},
        {0x15ec836, "_GfxClearTexture", 9, kClearTex9, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_clear_texture)},
        {0x15ec66f, "_GfxUpdateTexture", 9, kUpdateTex9, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_update_texture)},
        {0x15ebd4c, "_GfxDestroyVertexBuffer", 5, kDestroyVB5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_destroy_vertex_buffer)},
        {0x15ebd81, "_GfxUpdateVertexBuffer", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_update_vertex_buffer)},
        {0x15ec23c, "_GfxUpdateIndexBuffer", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_update_index_buffer)},
        {0x15ec28e, "_GfxSetIndexBuffer", 5, kSetIB5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_index_buffer)},
        {0x15ece13, "_GfxResolve", 5, kResolve5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_resolve)},
        {0x15ebbb0, "_GfxSetShader", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_shader)},
        {0x15ecbf2, "_GfxSetTextures", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_textures)},
        {0x15ebf41, "_GfxSetVertexBuffers", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_vertex_buffers)},
        {0x15ed004, "_GfxSetRenderTarget", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_set_render_target)},
        {0x15ea42c, "_GfxShutdown", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_shutdown)},
        {0x15ea46b, "_GfxReset", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_reset)},
        {0x15ea49b, "_GfxOnResetMasterContext", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(eu4_metal_live_on_reset_master_context)},
        {0x12cadf0, "_SDL_CreateWindow", 11, kCreateWin11, 0, "replacement", "replacement", FN_PTR(wrapper_sdl_create_window)},
        {0x13cc1e4, "SDL_GL_SetSwapInterval callsite", 5, nullptr, 0x12cb110, "callsite", "replacement", FN_PTR(wrapper_swap_interval)},
        {0x13cc309, "SDL_CreateRenderer splash callsite", 5, nullptr, 0x12ca0d0, "callsite", "replacement", FN_PTR(wrapper_create_renderer_splash)},
        EU4_GUARD_SITES(EU4_GUARD_ROW)
        {0, "glGetString", 0, nullptr, 0, "gl_trap", "prohibited_gl_dependency", FN_PTR(wrapper_gl_get_string)},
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
        if (dict == nil || dict.count < 4 ||
            !eu4_io_name(dict, @"schema", schema, sizeof schema) ||
            std::strcmp(schema, "eu4-metal-live/v1") != 0 ||
            !eu4_io_name(dict, @"report_path", g_request.report_path, sizeof g_request.report_path) ||
            g_request.report_path[0] == '\0' ||
            !eu4_is_sha256_string(dict[@"executable_sha256"]) || !eu4_is_sha256_string(dict[@"library_sha256"]) ||
            !eu4_io_name(dict, @"executable_sha256", g_request.executable_sha256, sizeof g_request.executable_sha256) ||
            !eu4_io_name(dict, @"library_sha256", g_request.library_sha256, sizeof g_request.library_sha256)) {
            return false;
        }
        if (dict[@"prepared_programs_dir"] != nil &&
            (!eu4_io_name(dict, @"prepared_programs_dir",
                          g_request.prepared_programs_dir,
                          sizeof g_request.prepared_programs_dir) ||
             g_request.prepared_programs_dir[0] == '\0' ||
             !eu4_io_name(dict, @"prepared_association_sha256",
                          g_request.prepared_association_sha256,
                          sizeof g_request.prepared_association_sha256) ||
             !eu4_is_sha256_string(dict[@"prepared_association_sha256"]))) {
            return false;
        }
        const char *slash = std::strrchr(g_request.report_path, '/');
        if (slash == nullptr || slash == g_request.report_path ||
            static_cast<size_t>(slash - g_request.report_path) >=
                sizeof g_request.checkpoint_out_dir) {
            return false;
        }
        const size_t directory_extent = static_cast<size_t>(slash - g_request.report_path);
        std::memcpy(g_request.checkpoint_out_dir, g_request.report_path, directory_extent);
        g_request.checkpoint_out_dir[directory_extent] = '\0';
        g_request.config.checkpoint_out_dir = g_request.checkpoint_out_dir;
        const bool selected = dict[@"present_indices"] != nil;
        uint32_t max_bytes = 0;
        if (selected && !eu4_io_present_indices(
                dict[@"present_indices"], g_request.config.present_indices,
                &g_request.config.present_count)) return false;
        NSDictionary *resolve = [dict[@"effect"] isKindOfClass:NSDictionary.class] ? dict[@"effect"] : nil;
        if (dict[@"effect"] && (!resolve || selected || !eu4_io_resolve_selection(resolve,
                &g_request.config.resolve_caller, &g_request.config.resolve_occurrence))) return false;
        const bool direct_clear = dict[@"start_clear"] != nil;
        const bool direct_mode = dict[@"mode"] != nil;
        const bool direct_first = dict[@"first"] != nil;
        const bool direct_count = dict[@"count"] != nil;
        const bool direct_caller = dict[@"caller_rva"] != nil;
        const bool direct_submissions = dict[@"submissions"] != nil;
        const bool direct = direct_clear || direct_mode || direct_first || direct_count ||
                            direct_caller || direct_submissions;
        if (selected && resolve) return false;
        if (direct_clear) {
            uint32_t one = 0;
            if (!eu4_io_field(dict, @"start_clear", &one) || one != 1) return false;
            g_request.config.direct_clear = 1;
        }
        if (direct_mode) {
            if (!eu4_io_field(dict, @"mode", &g_request.config.direct_mode) ||
                g_request.config.direct_mode > 0xffff) return false;
            g_request.config.direct_has_mode = true;
        }
        if (direct_first) {
            if (!eu4_io_field(dict, @"first", &g_request.config.direct_first) ||
                g_request.config.direct_first > 0x7fffffff) return false;
            g_request.config.direct_has_first = true;
        }
        if (direct_count) {
            if (!eu4_io_field(dict, @"count", &g_request.config.direct_count) ||
                !g_request.config.direct_count || g_request.config.direct_count > 0x7fffffff) return false;
            g_request.config.direct_has_count = true;
        }
        if (direct_caller) {
            id value = dict[@"caller_rva"];
            if (![value isKindOfClass:NSNumber.class]) return false;
            double raw = [value doubleValue];
            if (raw < 1 || raw > 4294967295.0 || raw != floor(raw)) return false;
            g_request.config.direct_caller = (uint32_t)raw;
            g_request.config.direct_has_caller = true;
        }
        if (direct_submissions) {
            if (!eu4_io_field(dict, @"submissions", &g_request.config.direct_submissions) ||
                !g_request.config.direct_submissions || g_request.config.direct_submissions > 100000) return false;
            g_request.config.direct_has_submissions = true;
        }
        if (direct && direct_clear && (direct_mode || direct_first || direct_count)) return false;
        if (eu4_live_metal_config_experiment(&g_request.config) ==
            EU4_LIVE_METAL_EXPERIMENT_INVALID)
            return false;
        if (dict[@"max_bytes"] && ((!selected && !resolve && !direct) || !eu4_io_field(dict, @"max_bytes", &max_bytes) ||
                                 !max_bytes || max_bytes > (1u << 31))) return false;
        g_request.config.max_bytes = max_bytes;
        if (dict[@"workload_operations"] && ((!selected && !direct) ||
            !eu4_io_field(dict, @"workload_operations", &g_request.config.workload_operations) ||
            !g_request.config.workload_operations || g_request.config.workload_operations > 100000))
            return false;
        if (direct && !g_request.config.workload_operations) return false;
        if (dict[@"duration_ms"] && ((!selected && resolve == nil && !direct) ||
            !eu4_io_field(dict, @"duration_ms", &g_request.config.duration_ms) ||
            !g_request.config.duration_ms || g_request.config.duration_ms > 120000))
            return false;
        const size_t expected = 4 + selected + (resolve != nil) + (dict[@"max_bytes"] != nil) +
                                (dict[@"workload_operations"] != nil) +
                                (dict[@"duration_ms"] != nil) +
                                (dict[@"prepared_programs_dir"] != nil ? 2 : 0) +
                                direct_clear + direct_mode + direct_first + direct_count +
                                direct_caller + direct_submissions;
        if (dict.count != expected) return false;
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
    uint64_t lo = 0, hi = 0;
    uint8_t uuid[16] = {};
    g_exec_identity_verified = eu4_text_range(g_identity.image_base, &lo, &hi, uuid) &&
                               std::memcmp(uuid, kPinnedUuid, 16) == 0;
    if (g_exec_identity_verified) {
        g_text_start = static_cast<size_t>(lo);
        g_text_end = static_cast<size_t>(hi);
    }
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

#ifdef EU4_METAL_SHADOW
// The shadow supplies the adapter and the master that `_GfxInit` would create.
extern "C" void eu4_metal_live_shadow_attach(const eu4::re::gfx::GfxInitMetalState *init) {
    g_rt.init = *init;
    g_rt.master_state = MasterState::Active;
}
#endif

__attribute__((constructor)) static void eu4_live_constructor(void) {
#ifdef EU4_METAL_SHADOW
    return;  // the shadow installs its own hooks
#endif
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
bool eu4_live_test_gl_vendor_admitted(uint64_t caller_rva, uint32_t name) {
    return vendor_query_admitted(static_cast<uint32_t>(caller_rva), name);
}
bool eu4_live_test_set_prepared(const char *directory,
                                const char *association_sha256) {
    if (directory == nullptr || association_sha256 == nullptr) return false;
    std::snprintf(g_request.prepared_programs_dir,
                  sizeof g_request.prepared_programs_dir, "%s", directory);
    std::snprintf(g_request.prepared_association_sha256,
                  sizeof g_request.prepared_association_sha256, "%s",
                  association_sha256);
    eu4_live_metal_clear_prepared(active_adapter());
    return true;
}
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path) {
    pthread_mutex_lock(&g_report_lock);
    g_stopping.store(false);
    g_rt = LiveRuntime{};
    g_created_states.clear();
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
    g_rt.init.ctx = static_cast<Eu4LiveMetalAdapter *>(adapter);
    g_rt.init_witness = witness;
    pthread_mutex_unlock(&g_report_lock);
}

bool eu4_live_test_load_request(const char *path) {
    if (!load_request(path)) return false;
    std::snprintf(g_identity.executable_sha256, sizeof g_identity.executable_sha256,
                  "%s", g_request.executable_sha256);
    std::snprintf(g_identity.library_sha256, sizeof g_identity.library_sha256,
                  "%s", g_request.library_sha256);
    g_exec_identity_verified = true;
    pthread_mutex_lock(&g_report_lock);
    g_rt = LiveRuntime{};
    g_rt.master_state = MasterState::Active;
    g_rt.status = LiveStatus::Initialized;
    g_rt.init_attempted = g_rt.init_succeeded = g_rt.handoff_verified = true;
    pthread_mutex_unlock(&g_report_lock);
    return true;
}
void eu4_live_test_get_config(Eu4LiveMetalConfig *out) {
    if (out != nullptr) *out = g_request.config;
}
void eu4_live_test_set_report_adapter(void *adapter) {
    pthread_mutex_lock(&g_report_lock);
    g_rt.init.ctx = static_cast<Eu4LiveMetalAdapter *>(adapter);
    pthread_mutex_unlock(&g_report_lock);
}
bool eu4_live_test_write_report(void) {
    pthread_mutex_lock(&g_report_lock);
    bool ok = write_report_locked();
    pthread_mutex_unlock(&g_report_lock);
    return ok;
}

bool eu4_live_test_complete_direct(void *adapter) {
    if (adapter != nullptr &&
        eu4_live_metal_take_direct_transition(
            static_cast<Eu4LiveMetalAdapter *>(adapter))) {
        pthread_mutex_lock(&g_report_lock);
        const bool ok = write_report_locked();
        pthread_mutex_unlock(&g_report_lock);
        return ok;
    }
    return eu4_live_test_write_report();
}
}
#endif

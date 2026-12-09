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

#include "engine/gfx_clear.hpp"
#include "engine/gfx_init_metal.hpp"
#include "engine/gfx_state.hpp"
#include "adapter_metal_common.h"
#include "eu4_metal_live.h"
#include "live/live_patch.h"
#include "live/metal_live_adapter.h"
#include "metal/backend.h"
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
    PlannedCheckpoint, ExecutionFailed, ShimFailed, PatchFailed
};

const char *status_str(LiveStatus s) {
    static constexpr const char *kNames[] = {"installed", "initialized", "stopped", "shutdown", "failed"};
    return kNames[static_cast<size_t>(s)];
}

const char *stop_str(StopKind k) {
    static constexpr const char *kNames[] = {
        "", "expected_unsupported_engine_boundary", "premature_stop",
        "prohibited_gl_dependency", "gl_trap", "engine_invariant_failure",
        "planned_checkpoint", "execution_failed", "shim_failed", "patch_failed",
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
    char prepared_programs_index_sha256[65];
    bool shader_observation;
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
    char checkpoint_witness[64] = "";
    char checkpoint_witness_sha256[65] = "";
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

/* Engine state headers created by the replacement `_GfxCreate*State` entries.
 * They are ordinary `operator new` blocks owned by the engine; the registry
 * separates them from master-owned default headers at destruction. */
// ponytail: fixed 32-header registry; grow it only when a reached path creates
// more state headers than the CGraphics startup path.
constexpr size_t kCreatedStateCap = 32;
void *g_created_states[kCreatedStateCap] = {};
size_t g_created_state_count = 0;  // guarded by g_report_lock

bool remember_created_state_locked(void *header) {
    if (header == nullptr || g_created_state_count >= kCreatedStateCap) return false;
    g_created_states[g_created_state_count++] = header;
    return true;
}

bool take_created_state_locked(void *header) {
    for (size_t i = 0; i < g_created_state_count; i++) {
        if (g_created_states[i] != header) continue;
        g_created_states[i] = g_created_states[--g_created_state_count];
        return true;
    }
    return false;
}

/* One engine attribute-link record, decoded once for observation and prepared
 * association. */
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
    uint8_t raw[kEngineAttributeCap * 0x28] = {};
    size_t raw_size = 0;
    char canonical_sha256[65] = "";
    char raw_sha256[65] = "";
};

/* Prepared translated programs loaded once from the index. The retained
 * array owns every artifact byte buffer and uniform member table. */
constexpr size_t kPreparedProgramCap = 16;
struct PreparedProgram {
    Eu4MetalProgram program = {};
    char engine_attributes_sha256[65] = "";
    char document_sha256[65] = "";
    char observation_report_sha256[65] = "";
    uint32_t shader_index = 0;
};
PreparedProgram g_prepared_programs[kPreparedProgramCap] = {};
size_t g_prepared_program_count = 0;
bool g_prepared_programs_loaded = false;
NSMutableArray *g_prepared_programs_retained = nil;
uint32_t g_captured_shader_count = 0;  // guarded by g_report_lock

#ifdef EU4_LIVE_TESTING
void (*g_stop_terminate)(void) = nullptr;
#endif

bool range_readable(const void *ptr, size_t size) {
    if (ptr == nullptr || size == 0) return false;
    uintptr_t current = reinterpret_cast<uintptr_t>(ptr);
    const uintptr_t end = current + size;
    if (end < current) return false;
    while (current < end) {
        mach_vm_address_t address = current;
        mach_vm_size_t region = 0;
        vm_region_basic_info_data_64_t info = {};
        mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
        mach_port_t object = MACH_PORT_NULL;
        const kern_return_t status = mach_vm_region(
            mach_task_self(), &address, &region, VM_REGION_BASIC_INFO_64,
            reinterpret_cast<vm_region_info_t>(&info), &count, &object);
        if (object != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), object);
        if (status != KERN_SUCCESS || address > current || region == 0 ||
            (info.protection & VM_PROT_READ) == 0 ||
            region > UINTPTR_MAX - static_cast<uintptr_t>(address)) {
            return false;
        }
        const uintptr_t region_end = static_cast<uintptr_t>(address + region);
        if (region_end <= current) return false;
        current = region_end < end ? region_end : end;
    }
    return true;
}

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
        Eu4LiveMetalReport live = {};
        eu4_live_metal_get_report(g_rt.init.ctx, &live);
        payload[@"ops_executed"] = @(live.ops_executed);
        payload[@"terminal_failure"] = @(live.terminal_failure);
        payload[@"checkpoint_reached"] = @(live.checkpoint_reached);
        payload[@"checkpoint_image"] = ns_str_or_null(live.checkpoint_image);
        payload[@"checkpoint_image_sha256"] =
            ns_str_or_null(live.checkpoint_image_sha256);
        payload[@"checkpoint_witness"] = ns_str_or_null(g_rt.checkpoint_witness);
        payload[@"checkpoint_witness_sha256"] =
            ns_str_or_null(g_rt.checkpoint_witness_sha256);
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
    g_rt.checkpoint_witness[0] = '\0';
    g_rt.checkpoint_witness_sha256[0] = '\0';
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
    eu4_live_metal_set_backbuffer_size(st.ctx, static_cast<uint32_t>(width),
                                       static_cast<uint32_t>(height));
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
    if (!range_readable(description, description_size)) {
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

void *wrapper_create_blend(void *handle, const void *description) {
    return create_engine_state(handle, description, eu4::re::gfx::kGfxBlendDescriptorSize, 0x15e9d11, "_GfxCreateBlendState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_blend_state);
}
void *wrapper_create_depth(void *handle, const void *description) {
    return create_engine_state(handle, description, eu4::re::gfx::kGfxDepthDescriptorSize, 0x15e9d61, "_GfxCreateDepthStencilState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_depth_state);
}
void *wrapper_create_raster(void *handle, const void *description) {
    return create_engine_state(handle, description, eu4::re::gfx::kGfxRasterDescriptorSize, 0x15e9db2, "_GfxCreateRasterizerState",
                               __builtin_return_address(0),
                               eu4::re::gfx::gfx_create_rasterizer_state);
}

void store_u32_at(void *base, size_t offset, uint32_t value);

constexpr uint32_t kRvaGlVbCount = 0x223857c;

void adjust_vb_count(int delta) {
    if (g_image == nullptr) return;
    auto *count = reinterpret_cast<int32_t *>(
        const_cast<uint8_t *>(g_image) + kRvaGlVbCount);
    *count += delta;
}

void *wrapper_create_vertex_buffer(void *handle, const void *data, uint32_t size,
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
    auto *header = static_cast<uint8_t *>(::operator new(12, std::nothrow));
    if (header == nullptr) {
        stop_ex(StopKind::Invariant, rva, "_GfxCreateVertexBuffer",
                "vertex buffer header allocation failed", ra);
    }
    std::memset(header, 0, 12);
    store_u32_at(header, 0, stride);
    store_u32_at(header, 4, size);
    /* A null source is an allocation without established contents. The
     * zero-filled backing is live storage, not a claim that the original
     * resource contained zeros; a consumer must not read it before an update. */
    uint8_t *staging = nullptr;
    const uint8_t *payload = static_cast<const uint8_t *>(data);
    if (payload != nullptr && !range_readable(payload, static_cast<size_t>(bytes))) {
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
    store_u32_at(header, 8, index);
    adjust_vb_count(1);
    return header;
}

void wrapper_destroy_vertex_buffer(void *header) {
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
    /* Created CGraphics state headers remain engine-owned; their destruction
     * path is the engine's `_GfxDestroy*State`, not this shutdown hook. */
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

void store_u32_at(void *base, size_t offset, uint32_t value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

uint32_t load_u32_at(const void *base, size_t offset) {
    uint32_t value = 0;
    std::memcpy(&value, static_cast<const uint8_t *>(base) + offset, sizeof value);
    return value;
}

void store_ptr_at(void *base, size_t offset, const void *value) {
    std::memcpy(static_cast<uint8_t *>(base) + offset, &value, sizeof value);
}

/* Publish the boundary witness: the retained image bytes are hashed again and
 * must agree with the adapter report before the provenance record is written. */
bool write_checkpoint_witness(Eu4LiveMetalAdapter *adapter, const void *master,
                              const Eu4Clear *clear) {
    if (adapter == nullptr || master == nullptr || clear == nullptr) return false;
    Eu4LiveMetalReport live = {};
    eu4_live_metal_get_report(adapter, &live);
    if (!live.checkpoint_reached || live.checkpoint_image[0] == '\0' ||
        g_request.checkpoint_out_dir[0] == '\0') {
        return false;
    }
    @autoreleasepool {
        NSString *directory = @(g_request.checkpoint_out_dir);
        NSString *image_name = @(live.checkpoint_image);
        NSData *image = [NSData dataWithContentsOfFile:
            [directory stringByAppendingPathComponent:image_name]];
        char digest[65] = {0};
        if (image == nil || !eu4_sha256_bytes(image.bytes, image.length, digest) ||
            std::strcmp(digest, live.checkpoint_image_sha256) != 0) {
            return false;
        }
        NSArray *scissor = @[@(clear->state.scissor_box[0]),
                             @(clear->state.scissor_box[1]),
                             @(clear->state.scissor_box[2]),
                             @(clear->state.scissor_box[3])];
        NSDictionary *witness = @{
            @"schema" : @"eu4-metal-live-checkpoint/v1",
            @"pid" : @(getpid()),
            @"request_sha256" : @(g_request.request_sha256),
            @"executable_sha256" : @(g_identity.executable_sha256),
            @"library_sha256" : @(g_identity.library_sha256),
            @"boundary" : @{
                @"symbol" : @"_GfxClear",
                @"rva" : @"0x15ea552",
                @"op_kind" : @"clear",
                @"target_role" : @"default_backbuffer",
                @"kind" : @"integration",
            },
            @"operation" : @{
                @"mask" : @(clear->mask),
                @"color" : @[@(clear->color[0]), @(clear->color[1]),
                              @(clear->color[2]), @(clear->color[3])],
                @"depth" : @(clear->depth),
                @"stencil" : @(clear->stencil),
                @"scissor" : scissor,
            },
            @"target" : @{
                @"engine_ptr" : [NSNull null],
                @"width" : @(live.checkpoint_width),
                @"height" : @(live.checkpoint_height),
                @"internal_format" : @"0x8058",
                @"samples" : @1,
                @"depth_bits" : @32,
                @"stencil_bits" : @8,
                @"prior_color" : @"undefined",
                @"prior_depth" : @"undefined",
                @"prior_stencil" : @"undefined",
            },
            @"image" : @{
                @"file" : image_name,
                @"sha256" : @(digest),
                @"bytes" : @(image.length),
                @"width" : @(live.checkpoint_width),
                @"height" : @(live.checkpoint_height),
                @"layout" : @"BGRA8",
                @"origin" : @"top_left",
            },
            @"counters" : @{@"ops_executed" : @(live.ops_executed)},
        };
        NSData *json = [NSJSONSerialization dataWithJSONObject:witness
                                                       options:NSJSONWritingSortedKeys
                                                         error:nil];
        if (json == nil) return false;
        NSString *name = @"checkpoint-clear.json";
        if (![json writeToFile:[directory stringByAppendingPathComponent:name]
                    atomically:NO]) {
            return false;
        }
        char json_digest[65] = {0};
        if (!eu4_sha256_bytes(json.bytes, json.length, json_digest)) return false;
        std::snprintf(g_rt.checkpoint_witness, sizeof g_rt.checkpoint_witness,
                      "%s", name.UTF8String);
        std::snprintf(g_rt.checkpoint_witness_sha256,
                      sizeof g_rt.checkpoint_witness_sha256, "%s", json_digest);
        return true;
    }
}

/* Copy a bounded NUL-terminated engine source string. The scan checks each
 * page before reading it, so a malformed or unterminated string cannot fault.
 * The adapter retains and hashes its own copy. */
bool copy_engine_source(const char *source, size_t limit, NSMutableData **out,
                        char *reason, size_t reason_size) {
    if (source == nullptr || out == nullptr) return false;
    size_t length = 0;
    while (length < limit) {
        const uintptr_t address = reinterpret_cast<uintptr_t>(source + length);
        const size_t page = 4096u - (address & 0xfffu);
        const size_t chunk = page < limit - length ? page : limit - length;
        if (!range_readable(source + length, chunk)) {
            std::snprintf(reason, reason_size, "the shader source range is unreadable");
            return false;
        }
        const void *nul = std::memchr(source + length, 0, chunk);
        if (nul != nullptr) {
            length += static_cast<size_t>(static_cast<const char *>(nul) -
                                          (source + length));
            break;
        }
        length += chunk;
    }
    if (length >= limit) {
        std::snprintf(reason, reason_size,
                      "the shader source is not NUL-terminated within the admitted bound");
        return false;
    }
    NSMutableData *data = [NSMutableData dataWithBytes:source length:length];
    if (data == nil) {
        std::snprintf(reason, reason_size, "the shader source could not be retained");
        return false;
    }
    *out = data;
    return true;
}

/* A required engine name must terminate within the admitted capacity; a
 * truncated name is not an identity. */
bool copy_engine_name(const void *pointer, char *out, size_t capacity) {
    if (pointer == nullptr || out == nullptr || capacity < 2) return false;
    size_t length = 0;
    while (length + 1 < capacity) {
        if (!range_readable(static_cast<const uint8_t *>(pointer) + length, 1)) return false;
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

bool write_retained_json(NSString *directory, NSString *name, NSDictionary *payload) {
    NSData *body = [NSJSONSerialization dataWithJSONObject:payload
                                                   options:NSJSONWritingSortedKeys
                                                     error:nil];
    return body != nil && [body writeToFile:
        [directory stringByAppendingPathComponent:name] atomically:NO];
}

/* One checked decode of the engine attribute-link inputs. Observation and
 * prepared association use this exact representation. */
bool decode_attribute_layout(const void *shader, EngineAttributeLayout *out,
                             char *reason, size_t reason_size) {
    if (shader == nullptr || out == nullptr) return false;
    *out = EngineAttributeLayout{};
    const auto *header = static_cast<const uint8_t *>(shader);
    const void *pointer = nullptr;
    uint32_t count = 0;
    std::memcpy(&pointer, header + 0x10, sizeof pointer);
    std::memcpy(&count, header + 0x18, sizeof count);
    if (count > kEngineAttributeCap ||
        (count != 0 && !range_readable(pointer, static_cast<size_t>(count) * 0x28u))) {
        std::snprintf(reason, reason_size,
                      "the engine attribute layout is unreadable or oversized");
        return false;
    }
    out->count = count;
    out->raw_size = static_cast<size_t>(count) * 0x28u;
    if (out->raw_size != 0) std::memcpy(out->raw, pointer, out->raw_size);
    if (!eu4_sha256_bytes(out->raw, out->raw_size, out->raw_sha256)) return false;
    std::string canonical;
    for (uint32_t i = 0; i < count; i++) {
        const auto *record = static_cast<const uint8_t *>(pointer) +
                             static_cast<size_t>(i) * 0x28u;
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
        std::memcpy(&attribute.location, record + 0x0c, sizeof attribute.location);
        std::memcpy(&attribute.components, record + 0x10, sizeof attribute.components);
        std::memcpy(&attribute.gl_type, record + 0x14, sizeof attribute.gl_type);
        std::memcpy(&attribute.element_offset, record + 0x18,
                    sizeof attribute.element_offset);
        std::memcpy(&attribute.slot, record + 0x1c, sizeof attribute.slot);
        std::memcpy(&attribute.divisor, record + 0x20, sizeof attribute.divisor);
        attribute.normalized = record[0x21] != 0;
        const char *slot = std::strstr(raw_name, "%d");
        if (slot != nullptr) {
            for (const char *c = raw_name; *c != '\0'; c++) {
                if (*c == '%' && c != slot) {
                    std::snprintf(reason, reason_size,
                                  "an engine attribute name has an unsupported format");
                    return false;
                }
            }
            const size_t prefix = static_cast<size_t>(slot - raw_name);
            if (prefix >= sizeof attribute.name ||
                std::snprintf(attribute.name, sizeof attribute.name, "%.*s%u%s",
                              static_cast<int>(prefix), raw_name, attribute.index,
                              slot + 2) < 0) {
                return false;
            }
        } else {
            if (std::strchr(raw_name, '%') != nullptr) {
                std::snprintf(reason, reason_size,
                              "an engine attribute name has an unsupported format");
                return false;
            }
            std::snprintf(attribute.name, sizeof attribute.name, "%s", raw_name);
        }
        for (size_t j = 0; j < i; j++) {
            if (std::strcmp(out->records[j].name, attribute.name) == 0) {
                std::snprintf(reason, reason_size,
                              "two engine attributes share one name");
                return false;
            }
        }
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
    NSMutableData *retained = nil;
    char reason[192] = "";
    if (!copy_engine_source(source, 1u << 20, &retained, reason, sizeof reason)) {
        stop_ex(StopKind::Boundary, rva, symbol, reason, ra);
    }
    char digest[65] = "";
    const Eu4Status status = eu4_live_metal_shader_add_stage(
        adapter, shader, vertex, static_cast<const uint8_t *>(retained.bytes),
        retained.length, digest, sizeof digest, reason, sizeof reason);
    if (status != EU4_OK) {
        stop_ex(status == EU4_EXECUTION_ERROR ? StopKind::ExecutionFailed
                                              : StopKind::Boundary,
                rva, symbol, reason, ra);
    }
    record_event("shader_stage_retained", rva, symbol, digest);
}

/* Reserve the bounded shader record before allocating the engine header, then
 * publish the header exactly once. */
void *wrapper_create_shader(void *handle) {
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
    const void *layout = nullptr;
    uint32_t count = 0;
    std::memcpy(&layout, static_cast<const uint8_t *>(shader) + 0x10, sizeof layout);
    std::memcpy(&count, static_cast<const uint8_t *>(shader) + 0x18, sizeof count);
    if (layout != nullptr || count != 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxAddVertexLayout",
                "the engine layout was already populated", ra);
    }
    auto original = reinterpret_cast<AddVertexLayoutFn>(
        const_cast<uint8_t *>(g_image) + 0x15eaec7u);
    original(handle, shader, elements);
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
void *wrapper_create_sampler(void *handle, const void *info) {
    constexpr uint64_t rva = 0x15ecf12;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxCreateSampler", ra);
    if (!range_readable(info, 0x28)) {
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

bool ensure_prepared_programs(char *reason, size_t reason_size) {
    if (g_prepared_programs_loaded) return true;
    @autoreleasepool {
        NSString *root = @(g_request.prepared_programs_dir);
        NSString *index_path = [root stringByAppendingPathComponent:@"index.json"];
        NSData *index_data = [NSData dataWithContentsOfFile:index_path];
        char digest[65] = "";
        if (index_data == nil ||
            !eu4_sha256_bytes(index_data.bytes, index_data.length, digest) ||
            std::strcmp(digest, g_request.prepared_programs_index_sha256) != 0) {
            std::snprintf(reason, reason_size,
                          "the prepared program index is missing or differs from its binding");
            return false;
        }
        id parsed = [NSJSONSerialization JSONObjectWithData:index_data options:0
                                                      error:NULL];
        uint32_t format = 0;
        if (![parsed isKindOfClass:NSDictionary.class] ||
            !eu4_io_field(parsed, @"format_version", &format) || format != 2u ||
            ![parsed[@"programs"] isKindOfClass:NSArray.class]) {
            std::snprintf(reason, reason_size,
                          "the prepared program index is malformed");
            return false;
        }
        NSArray *entries = parsed[@"programs"];
        if (entries.count == 0 || entries.count > kPreparedProgramCap) {
            std::snprintf(reason, reason_size,
                          "the prepared program index is empty or oversized");
            return false;
        }
        g_prepared_programs_retained = [NSMutableArray array];
        for (id item in entries) {
            if (![item isKindOfClass:NSDictionary.class]) {
                std::snprintf(reason, reason_size, "a prepared program entry is invalid");
                return false;
            }
            NSDictionary *entry = (NSDictionary *)item;
            NSString *artifact = eu4_io_string(entry, @"artifact");
            NSDictionary *observation = entry[@"observation"];
            char document_sha[65] = "", engine_sha[65] = "";
            char report_sha[65] = "", vertex_sha[65] = "", fragment_sha[65] = "";
            uint32_t bound = 0, shader_index = 0;
            if (artifact == nil || !artifact.length ||
                ![observation isKindOfClass:NSDictionary.class] ||
                !eu4_io_name(entry, @"document_sha256", document_sha,
                             sizeof document_sha) ||
                !eu4_is_sha256_string(entry[@"document_sha256"]) ||
                !eu4_io_name(entry, @"engine_attributes_sha256", engine_sha,
                             sizeof engine_sha) ||
                !eu4_is_sha256_string(entry[@"engine_attributes_sha256"]) ||
                !eu4_io_field(entry, @"uniform_bound", &bound) || bound > 6 ||
                !eu4_io_name(observation, @"report_sha256", report_sha,
                             sizeof report_sha) ||
                !eu4_is_sha256_string(observation[@"report_sha256"]) ||
                !eu4_io_field(observation, @"shader_index", &shader_index) ||
                !eu4_io_name(observation, @"vertex_sha256", vertex_sha,
                             sizeof vertex_sha) ||
                !eu4_is_sha256_string(observation[@"vertex_sha256"]) ||
                !eu4_io_name(observation, @"fragment_sha256", fragment_sha,
                             sizeof fragment_sha) ||
                !eu4_is_sha256_string(observation[@"fragment_sha256"])) {
                std::snprintf(reason, reason_size,
                              "a prepared program entry is incomplete");
                return false;
            }
            Eu4MetalProgram program = {};
            char detail[256] = "";
            const Eu4Status status = eu4_metal_load_program_file(
                g_request.prepared_programs_dir, artifact.UTF8String,
                document_sha, bound, &program, g_prepared_programs_retained,
                detail, sizeof detail);
            if (status != EU4_OK) {
                std::snprintf(reason, reason_size, "%s",
                              detail[0] ? detail : "a prepared program is invalid");
                return false;
            }
            if (std::strcmp(program.vertex_identity, vertex_sha) != 0 ||
                std::strcmp(program.fragment_identity, fragment_sha) != 0) {
                std::snprintf(reason, reason_size,
                              "a prepared program disagrees with its observation provenance");
                return false;
            }
            for (size_t i = 0; i < g_prepared_program_count; i++) {
                if (std::strcmp(g_prepared_programs[i].program.vertex_identity,
                                program.vertex_identity) == 0 &&
                    std::strcmp(g_prepared_programs[i].program.fragment_identity,
                                program.fragment_identity) == 0) {
                    std::snprintf(reason, reason_size,
                                  "the prepared program index duplicates a stage pair");
                    return false;
                }
            }
            PreparedProgram &stored = g_prepared_programs[g_prepared_program_count++];
            stored.program = program;
            std::snprintf(stored.engine_attributes_sha256,
                          sizeof stored.engine_attributes_sha256, "%s", engine_sha);
            std::snprintf(stored.document_sha256, sizeof stored.document_sha256,
                          "%s", document_sha);
            std::snprintf(stored.observation_report_sha256,
                          sizeof stored.observation_report_sha256, "%s", report_sha);
            stored.shader_index = shader_index;
        }
        g_prepared_programs_loaded = true;
        return true;
    }
}

int wrapper_add_vertex_shader(void *unused, void *shader, const char *source) {
    (void)unused;
    constexpr uint64_t rva = 0x15eafae;
    capture_stage(true, shader, source, rva, __builtin_return_address(0));
    return 1;
}

int wrapper_add_pixel_shader(void *unused, void *shader, const char *source) {
    (void)unused;
    constexpr uint64_t rva = 0x15eb425;
    capture_stage(false, shader, source, rva, __builtin_return_address(0));
    return 1;
}

bool retain_shader_observation(Eu4LiveMetalAdapter *adapter, void *shader,
                               const EngineAttributeLayout &layout,
                               uint64_t rva, const void *ra) {
    const uint8_t *vertex = nullptr, *fragment = nullptr;
    size_t vertex_size = 0, fragment_size = 0;
    const char *vertex_sha = nullptr, *fragment_sha = nullptr;
    if (!eu4_live_metal_shader_stage(adapter, shader, true, &vertex, &vertex_size,
                                     &vertex_sha) ||
        !eu4_live_metal_shader_stage(adapter, shader, false, &fragment,
                                     &fragment_size, &fragment_sha) ||
        vertex == nullptr || fragment == nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                "the retained shader stages are incomplete", ra);
    }
    @autoreleasepool {
        NSMutableArray *attributes = [NSMutableArray arrayWithCapacity:layout.count];
        for (size_t i = 0; i < layout.count; i++) {
            const EngineAttribute &record = layout.records[i];
            [attributes addObject:@{
                @"name" : @(record.name),
                @"index" : @(record.index),
                @"location" : @(record.location),
                @"components" : @(record.components),
                @"gl_type" : @(record.gl_type),
                @"element_offset" : @(record.element_offset),
                @"slot" : @(record.slot),
                @"divisor" : @(record.divisor),
                @"normalized" : @(record.normalized),
            }];
        }
        pthread_mutex_lock(&g_report_lock);
        const uint32_t shader_index = g_captured_shader_count;
        pthread_mutex_unlock(&g_report_lock);
        NSString *root = @(g_request.checkpoint_out_dir);
        NSString *directory = [root stringByAppendingPathComponent:
            [NSString stringWithFormat:@"shader-%u", shader_index]];
        if (![NSFileManager.defaultManager createDirectoryAtPath:directory
                                     withIntermediateDirectories:YES
                                                      attributes:nil
                                                           error:nil]) {
            stop_ex(StopKind::ExecutionFailed, rva, "_GfxLinkShader",
                    "the shader observation directory could not be created", ra);
        }
        NSData *vertex_data = [NSData dataWithBytesNoCopy:(void *)vertex
                                                   length:vertex_size
                                             freeWhenDone:NO];
        NSData *fragment_data = [NSData dataWithBytesNoCopy:(void *)fragment
                                                     length:fragment_size
                                               freeWhenDone:NO];
        NSData *raw_data = [NSData dataWithBytes:layout.raw length:layout.raw_size];
        if (vertex_data == nil || fragment_data == nil || raw_data == nil ||
            ![vertex_data writeToFile:[directory stringByAppendingPathComponent:@"vertex.glsl"]
                           atomically:NO] ||
            ![fragment_data writeToFile:[directory stringByAppendingPathComponent:@"fragment.glsl"]
                             atomically:NO] ||
            ![raw_data writeToFile:[directory stringByAppendingPathComponent:@"attributes.bin"]
                        atomically:NO]) {
            stop_ex(StopKind::ExecutionFailed, rva, "_GfxLinkShader",
                    "the shader stages or attributes could not be retained", ra);
        }
        uint64_t caller_rva = 0;
        bool caller_in_text = false;
        char caller_text[96] = "";
        format_caller(ra, caller_text, sizeof caller_text, &caller_rva,
                      &caller_in_text);
        NSDictionary *observation = @{
            @"schema" : @"eu4-live-shader-observation/v1",
            @"index" : @(shader_index),
            @"vertex" : @{@"sha256" : @(vertex_sha), @"bytes" : @(vertex_size)},
            @"fragment" : @{@"sha256" : @(fragment_sha), @"bytes" : @(fragment_size)},
            @"attributes" : attributes,
            @"engine_attributes_sha256" : @(layout.canonical_sha256),
            @"attributes_sha256" : @(layout.raw_sha256),
            @"attributes_file" : @"attributes.bin",
            @"link_caller_rva" : caller_in_text
                ? [NSString stringWithFormat:@"0x%llx",
                   static_cast<unsigned long long>(caller_rva)]
                : (id)[NSNull null],
        };
        if (!write_retained_json(directory, @"link.json", observation)) {
            stop_ex(StopKind::ExecutionFailed, rva, "_GfxLinkShader",
                    "the shader observation could not be retained", ra);
        }
    }
    return true;
}

/* The final stage-add boundary consumes the original generated bytes. A
 * prepared association is admitted only for one exact stage/interface pair;
 * observation mode retains the inputs and marks a diagnostic link only. */
int wrapper_link_shader(void *handle, void *shader) {
    constexpr uint64_t rva = 0x15eb884;
    const void *ra = __builtin_return_address(0);
    require_active_master(handle, false, rva, "_GfxLinkShader", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxLinkShader", ra));
    EngineAttributeLayout layout = {};
    char reason[256] = "";
    if (!decode_attribute_layout(shader, &layout, reason, sizeof reason)) {
        stop_ex(StopKind::Boundary, rva, "_GfxLinkShader", reason, ra);
    }
    if (g_request.prepared_programs_dir[0] != '\0') {
        if (!ensure_prepared_programs(reason, sizeof reason)) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader", reason, ra);
        }
        const uint8_t *vertex = nullptr, *fragment = nullptr;
        size_t vertex_size = 0, fragment_size = 0;
        const char *vertex_sha = nullptr, *fragment_sha = nullptr;
        if (!eu4_live_metal_shader_stage(adapter, shader, true, &vertex,
                                         &vertex_size, &vertex_sha) ||
            !eu4_live_metal_shader_stage(adapter, shader, false, &fragment,
                                         &fragment_size, &fragment_sha)) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                    "the reached shader stages are incomplete", ra);
        }
        const PreparedProgram *selected = nullptr;
        for (size_t i = 0; i < g_prepared_program_count; i++) {
            const PreparedProgram *candidate = &g_prepared_programs[i];
            if (std::strcmp(candidate->program.vertex_identity, vertex_sha) == 0 &&
                std::strcmp(candidate->program.fragment_identity, fragment_sha) == 0 &&
                std::strcmp(candidate->engine_attributes_sha256,
                            layout.canonical_sha256) == 0) {
                if (selected != nullptr) {
                    stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                            "more than one prepared program matches the stage/interface pair", ra);
                }
                selected = candidate;
            }
        }
        if (selected == nullptr) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                    "no prepared program matches the reached stage/interface pair", ra);
        }
        for (uint32_t location = 0; location <= EU4_METAL_MAX_BUFFER_INDEX;
             location++) {
            const Eu4MetalAttribute *required = &selected->program.attributes[location];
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
        uint32_t program_index = EU4_NO_PROGRAM;
        const Eu4Status linked = eu4_live_metal_shader_link(
            adapter, shader, &selected->program, &program_index, reason,
            sizeof reason);
        if (linked != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                    reason[0] ? reason : "the prepared program could not be admitted", ra);
        }
        for (size_t i = 0; i < 6; i++) {
            store_u32_at(shader, 0x1c + i * 4, 0xffffffffu);
        }
        for (size_t i = 0; i < 16; i++) {
            store_u32_at(shader, 0x34 + i * 4, 0xffffffffu);
        }
        store_u32_at(shader, 0x74, 0xffffffffu);
        for (size_t i = 0; i < selected->program.uniform_count; i++) {
            const char *name = selected->program.uniforms[i].name;
            if (std::strncmp(name, "UNIFORM", 7) == 0 && name[7] >= '0' &&
                name[7] <= '5' && (name[8] == '\0' ||
                (name[8] == '[' && name[9] == '0' && name[10] == ']'))) {
                store_u32_at(shader, 0x1c + (name[7] - '0') * 4, 0);
            }
        }
        for (uint32_t unit = 0; unit <= EU4_METAL_MAX_SAMPLER_INDEX; unit++) {
            if (selected->program.samplers[unit].name[0] != 0) {
                store_u32_at(shader, 0x34 + unit * 4, 0);
            }
        }
        store_u32_at(shader, 0x04, 1);
        store_u32_at(shader, 0x08, 1);
        char detail[96];
        std::snprintf(detail, sizeof detail, "shader-%u", selected->shader_index);
        record_event("shader_linked", rva, "_GfxLinkShader", detail);
        return 1;
    }
    if (g_request.shader_observation) {
        if (!retain_shader_observation(adapter, shader, layout, rva, ra)) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
                    "the shader observation could not be retained", ra);
        }
        if (eu4_live_metal_shader_observe_link(adapter, shader, reason,
                                               sizeof reason) != EU4_OK) {
            stop_ex(StopKind::Boundary, rva, "_GfxLinkShader", reason, ra);
        }
        store_u32_at(shader, 0x04, 1);
        store_u32_at(shader, 0x08, 1);
        pthread_mutex_lock(&g_report_lock);
        const uint32_t shader_index = g_captured_shader_count++;
        pthread_mutex_unlock(&g_report_lock);
        char detail[96];
        std::snprintf(detail, sizeof detail, "shader-%u", shader_index);
        record_event("shader_inputs_retained", rva, "_GfxLinkShader", detail);
        return 1;
    }
    stop_ex(StopKind::Boundary, rva, "_GfxLinkShader",
            "shader inputs retained; prepared admission is not configured", ra);
}

void wrapper_initialize_texture(void *handle, void *header,
                                    const void *description, const void *images,
                                    uint32_t count) {
    constexpr uint64_t rva = 0x15ec43b;
    const void *ra = __builtin_return_address(0);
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
    if (header == nullptr) {
        stop_ex(StopKind::Invariant, rva, "_GfxInitializeTexture",
                "no engine texture header was supplied", ra);
    }
    if (eu4_live_metal_lookup_texture(adapter, header) != EU4_NO_TEXTURE_INDEX) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture reinitialization is outside the admitted creation path", ra);
    }
    if (!range_readable(description, 0x14) || count == 0 || count > 32u ||
        !range_readable(images, static_cast<size_t>(count) * 0x20u)) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "the texture descriptor or image records are unreadable", ra);
    }
    const uint32_t width = load_u32_at(description, 0);
    const uint32_t height = load_u32_at(description, 4);
    const uint32_t format = load_u32_at(description, 0xc);
    const uint32_t cube = load_u32_at(description, 0x10);
    {
        char info[160];
        std::snprintf(info, sizeof info,
                      "w=%u h=%u fmt=%u cube=%u count=%u image0=(%u,%u,%u,%u) payload=%u",
                      width, height, format, cube, count,
                      load_u32_at(images, 0), load_u32_at(images, 4),
                      load_u32_at(images, 8), load_u32_at(images, 0xc),
                      load_u32_at(images, 0x10));
        record_event("texture_descriptor", rva, "_GfxInitializeTexture", info);
    }
    if (width == 0 || height == 0 || cube != 0) {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture shape is outside the admitted 2-D path", ra);
    }
    /* The engine format table establishes two startup formats:
     *   9  -> GL_RGB  / GL_BGR  / UNSIGNED_BYTE, three payload bytes;
     *   11 -> GL_RGBA8/ GL_BGRA / UNSIGNED_BYTE, four payload bytes.
     * Both are uploaded as BGRA8 by this admitted path. */
    uint32_t internal_format = 0, gl_format = 0, bytes_per_pixel = 0;
    if (format == 9u) {
        internal_format = 0x8051u; gl_format = 0x80e0u; bytes_per_pixel = 3;
    } else if (format == 11u) {
        internal_format = 0x8058u; gl_format = 0x80e1u; bytes_per_pixel = 4;
    } else {
        stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                "texture format is outside the admitted startup formats", ra);
    }
    Eu4TextureLevel level = {};
    uint32_t previous_width = 0, previous_height = 0;
    for (uint32_t i = 0; i < count; i++) {
        const auto *record = static_cast<const uint8_t *>(images) +
                             static_cast<size_t>(i) * 0x20u;
        const uint32_t level_index = load_u32_at(record, 0);
        const uint32_t level_width = load_u32_at(record, 8);
        const uint32_t level_height = load_u32_at(record, 0xc);
        const uint64_t level_payload = load_u32_at(record, 0x10);
        const void *payload = nullptr;
        std::memcpy(&payload, record + 0x18, sizeof payload);
        if (level_index != i || load_u32_at(record, 4) != 0 ||
            level_width == 0 || level_height == 0 ||
            level_width > UINT32_MAX / 4u || level_height > UINT32_MAX / 4u) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a texture level is outside the admitted 2-D extent", ra);
        }
        if (i == 0) {
            if (level_width != width || level_height != height) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "the base texture level disagrees with its descriptor", ra);
            }
        } else {
            const uint32_t expected_width = previous_width > 1 ? previous_width / 2 : 1;
            const uint32_t expected_height = previous_height > 1 ? previous_height / 2 : 1;
            if (level_width != expected_width || level_height != expected_height) {
                stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                        "the texture mip sequence is not the admitted halving chain", ra);
            }
        }
        const uint64_t level_pixels =
            static_cast<uint64_t>(level_width) * level_height;
        if (level_pixels > UINT32_MAX / bytes_per_pixel ||
            level_payload != level_pixels * bytes_per_pixel ||
            level_payload > SIZE_MAX / 4u || payload == nullptr ||
            !range_readable(payload, static_cast<size_t>(level_payload))) {
            stop_ex(StopKind::Boundary, rva, "_GfxInitializeTexture",
                    "a texture level payload is outside the admitted format", ra);
        }
        previous_width = level_width;
        previous_height = level_height;
        if (i != 0) continue;
        const uint8_t *bgra = static_cast<const uint8_t *>(payload);
        if (format == 9u) {
            auto *expanded = static_cast<uint8_t *>(
                malloc(static_cast<size_t>(level_pixels) * 4u));
            if (expanded == nullptr) {
                stop_ex(StopKind::Invariant, rva, "_GfxInitializeTexture",
                        "texture staging allocation failed", ra);
            }
            for (size_t p = 0; p < static_cast<size_t>(level_pixels); p++) {
                expanded[p * 4 + 0] = bgra[p * 3 + 0];
                expanded[p * 4 + 1] = bgra[p * 3 + 1];
                expanded[p * 4 + 2] = bgra[p * 3 + 2];
                expanded[p * 4 + 3] = 0xffu;
            }
            bgra = expanded;
        }
        level.level = 0;
        level.width = level_width;
        level.height = level_height;
        level.internal_format = 0x8058u;
        level.layout = EU4_LAYOUT_BGRA8;
        level.compressed = false;
        level.row_stride = level_width * 4u;
        level.data = {bgra, static_cast<size_t>(level_pixels) * 4u};
    }
    store_u32_at(header, 0x18, 0);
    store_u32_at(header, 0x1c, internal_format);
    store_u32_at(header, 0x20, gl_format);
    store_u32_at(header, 0x24, 0x1401u);
    store_u32_at(header, 0x28, width);
    store_u32_at(header, 0x2c, height);
    store_u32_at(header, 0x30, format);
    store_u32_at(header, 0x34, bytes_per_pixel);
    store_u32_at(header, 0x38, load_u32_at(images, 8));
    store_u32_at(header, 0x3c, load_u32_at(images, 0xc));
    store_u32_at(header, 0x40, load_u32_at(description, 8));
    if (count > 1) {
        char projection[96];
        std::snprintf(projection, sizeof projection,
                      "levels=%u projected_to_base_level", count);
        record_event("texture_mips_projected", rva, "_GfxInitializeTexture",
                     projection);
    }
    Eu4Texture texture = {};
    texture.target = 0x0de1u;
    texture.base_level = 0;
    texture.max_level = 0;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t index = EU4_NO_TEXTURE_INDEX;
    char reason[192] = "";
    const Eu4Status status = eu4_live_metal_create_texture(
        adapter, header, &texture, &index, reason, sizeof reason);
    if (level.data.data != nullptr && format == 9u) free((void *)level.data.data);
    if (status != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxInitializeTexture",
                reason[0] ? reason : "texture creation failed", ra);
    }
    if (count > 1) eu4_live_metal_mark_texture_projected(adapter, header);
    store_u32_at(header, 4, index);
}

void wrapper_set_viewport(void *handle, const void *rectangle) {
    constexpr uint64_t rva = 0x15ea4f8;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxSetViewPort", ra);
    if (!range_readable(rectangle, eu4::re::gfx::kGfxInitViewportSize)) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetViewPort",
                "the viewport rectangle range is unreadable", ra);
    }
    std::memcpy(static_cast<uint8_t *>(master) + eu4::re::gfx::kGfxInitViewportOffset,
                rectangle, eu4::re::gfx::kGfxInitViewportSize);
}

int wrapper_begin_scene(void *handle) {
    constexpr uint64_t rva = 0x15ea6df;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxBeginScene", ra);
    using namespace eu4::re::gfx;
    if (gfx_load_pointer(master, kGfxDrawShaderOffset) != nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxBeginScene",
                "current-shader attribute disable is outside the admitted path", ra);
    }
    if (gfx_apply_blend(master, gfx_load_pointer(master, kGfxInitBlendSlotOffset), 0) != 0) {
        stop_ex(StopKind::Invariant, rva, "_GfxBeginScene",
                "default blend state apply failed", ra);
    }
    return 1;
}

void wrapper_set_render_target(void *handle, void *target) {
    constexpr uint64_t rva = 0x15ed004;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxSetRenderTarget", ra);
    if (target != nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxSetRenderTarget",
                "offscreen render target is outside the admitted path", ra);
    }
    using namespace eu4::re::gfx;
    const uint32_t width = load_u32_at(master, kGfxInitWindowSizeOffset);
    const uint32_t height = load_u32_at(master, kGfxInitWindowSizeOffset + 4);
    store_u32_at(master, kGfxInitViewportOffset, height);
    store_u32_at(master, kGfxInitViewportOffset + 4, width);
    store_u32_at(master, kGfxInitViewportOffset + 0x10, 0);
    store_u32_at(master, kGfxInitViewportOffset + 0x14, 0);
    store_ptr_at(master, kGfxDrawTargetOffset, nullptr);
}

void wrapper_clear(void *handle, uint32_t flags, const float *color) {
    constexpr uint64_t rva = 0x15ea552;
    const void *ra = __builtin_return_address(0);
    void *master = require_active_master(handle, false, rva, "_GfxClear", ra);
    Eu4LiveMetalAdapter *adapter = static_cast<Eu4LiveMetalAdapter *>(
        require_active_adapter(rva, "_GfxClear", ra));
    if (g_request.shader_observation) {
        record_event("shader_observation_complete", rva, "_GfxClear",
                     "first_clear_reached");
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "shader observation complete at the first clear", ra);
    }
    const bool selected = eu4_live_metal_checkpoint_selected(adapter);
    if (!selected) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "rendering continuation requires an admitted submission boundary", ra);
    }
    if (gfx_load_pointer(master, eu4::re::gfx::kGfxDrawTargetOffset) != nullptr) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "clear targets an unregistered render target", ra);
    }
    Eu4Clear clear = {};
    if (!eu4::re::gfx::gfx_clear_translate(master, flags, color, &clear)) {
        stop_ex(StopKind::Boundary, rva, "_GfxClear",
                "clear is outside the admitted full default-target domain", ra);
    }
    char reason[256] = "";
    if (eu4_live_metal_default_target(adapter, &clear.target, reason,
                                      sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                reason[0] ? reason : "default target resolution failed", ra);
    }
    Eu4Operation operation = {};
    operation.kind = EU4_OP_CLEAR;
    operation.value.clear = clear;
    if (eu4_live_metal_submit_op(adapter, &operation, reason,
                                 sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                reason[0] ? reason : "canonical clear admission failed", ra);
    }
    if (eu4_live_metal_checkpoint_readback(adapter, clear.target, "clear", reason,
                                          sizeof reason) != EU4_OK) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                reason[0] ? reason : "checkpoint readback failed", ra);
    }
    if (!write_checkpoint_witness(adapter, master, &clear)) {
        stop_ex(StopKind::ExecutionFailed, rva, "_GfxClear",
                "checkpoint witness could not be published", ra);
    }
    @autoreleasepool {
        record_event("checkpoint_committed", rva, "_GfxClear", "payload_verified");
    }
    stop_ex(StopKind::PlannedCheckpoint, rva, "_GfxClear", "checkpoint committed", ra);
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

#define EU4_LIVE_INTERPOSE(name) {(const void *)trap_##name, (const void *)name},
__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} g_interpose[] __attribute__((section("__DATA,__interpose"))) = {
    EU4_GL_IMPORTS(EU4_LIVE_INTERPOSE)
    {(const void *)wrapper_gl_get_string, (const void *)glGetString},
};
#undef EU4_LIVE_INTERPOSE

#define EU4_GUARD_SITES(X)                                                                           \
    X(guard_present, 0x15ea6cb, "_GfxPresent", 11, kPresent11, StopKind::Boundary)                   \
    X(guard_set_prim, 0x15ea76f, "_GfxSetPrimitiveType", 6, kPrologue6Rbx, StopKind::Boundary)       \
    X(guard_draw, 0x15ea789, "_GfxDraw", 6, kPrologue6, StopKind::Boundary)                          \
    X(guard_draw_indexed, 0x15eaa77, "_GfxDrawIndexed", 6, kPrologue6, StopKind::Boundary)           \
    X(guard_draw_indexed_inst, 0x15eac9c, "_GfxDrawIndexedInstanced", 6, kPrologue6, StopKind::Boundary) \
    X(guard_draw_2d_lines, 0x15ead87, "_GfxDraw2dLines", 6, kPrologue6, StopKind::Boundary)          \
    X(guard_destroy_shader, 0x15ebb1c, "_GfxDestroyShader", 5, kDestroyShader5, StopKind::Boundary)  \
    X(guard_set_shader, 0x15ebbb0, "_GfxSetShader", 6, kPrologue6, StopKind::Boundary)               \
    X(guard_update_vb, 0x15ebd81, "_GfxUpdateVertexBuffer", 6, kPrologue6, StopKind::Boundary)       \
    X(guard_update_vb_multi, 0x15ebe5f, "_GfxUpdateVertexBufferMultiple", 6, kPrologue6, StopKind::Boundary) \
    X(guard_set_vbs, 0x15ebf41, "_GfxSetVertexBuffers", 6, kPrologue6, StopKind::Boundary)           \
    X(guard_create_ib, 0x15ec154, "_GfxCreateIndexBuffer", 6, kPrologue6, StopKind::Boundary)        \
    X(guard_destroy_ib, 0x15ec1e6, "_GfxDestroyIndexBuffer", 5, kDestroyIB5, StopKind::Boundary)     \
    X(guard_update_ib, 0x15ec23c, "_GfxUpdateIndexBuffer", 6, kPrologue6R14, StopKind::Boundary)     \
    X(guard_set_ib, 0x15ec28e, "_GfxSetIndexBuffer", 5, kSetIB5, StopKind::Boundary)                 \
    X(guard_update_tex, 0x15ec66f, "_GfxUpdateTexture", 9, kUpdateTex9, StopKind::Boundary)          \
    X(guard_gen_mips, 0x15ec6fd, "_GfxGenerateMipMaps", 5, kGenMips5, StopKind::Boundary)           \
    X(guard_update_tex_rect, 0x15ec72f, "_GfxUpdateTextureRectangle", 6, kPrologue6, StopKind::Boundary) \
    X(guard_clear_tex, 0x15ec836, "_GfxClearTexture", 9, kClearTex9, StopKind::Boundary)             \
    X(guard_init_rt, 0x15ec8e2, "_GfxInitializeRenderTargetTexture", 6, kPrologue6, StopKind::Boundary) \
    X(guard_create_rt, 0x15ecb7f, "_GfxCreateRenderTargetTexture", 6, kPrologue6, StopKind::Boundary) \
    X(guard_set_tex, 0x15ecbf2, "_GfxSetTextures", 6, kPrologue6, StopKind::Boundary)                \
    X(guard_resolve, 0x15ece13, "_GfxResolve", 5, kResolve5, StopKind::Boundary)                     \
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
        {0x15e9d11, "_GfxCreateBlendState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(wrapper_create_blend)},
        {0x15e9d61, "_GfxCreateDepthStencilState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(wrapper_create_depth)},
        {0x15e9db2, "_GfxCreateRasterizerState", 6, kPrologue6R14, 0, "replacement", "replacement", FN_PTR(wrapper_create_raster)},
        {0x15ea6df, "_GfxBeginScene", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_begin_scene)},
        {0x15ea552, "_GfxClear", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_clear)},
        {0x15ea4f8, "_GfxSetViewPort", 8, kSetViewPort8, 0, "replacement", "replacement", FN_PTR(wrapper_set_viewport)},
        {0x15eae97, "_GfxCreateShader", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_create_shader)},
        {0x1511f65, "_GfxAddVertexLayout callsite", 5, nullptr, 0x15eaec7, "callsite", "replacement", FN_PTR(wrapper_add_vertex_layout)},
        {0x15eafae, "_GfxAddVertexShader", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_add_vertex_shader)},
        {0x15eb425, "_GfxAddPixelShader", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_add_pixel_shader)},
        {0x15eb884, "_GfxLinkShader", 7, kLinkShader7, 0, "replacement", "replacement", FN_PTR(wrapper_link_shader)},
        {0x15ec43b, "_GfxInitializeTexture", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_initialize_texture)},
        {0x15ecf12, "_GfxCreateSampler", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_create_sampler)},
        {0x15ebcb3, "_GfxCreateVertexBuffer", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_create_vertex_buffer)},
        {0x15ebd4c, "_GfxDestroyVertexBuffer", 5, kDestroyVB5, 0, "replacement", "replacement", FN_PTR(wrapper_destroy_vertex_buffer)},
        {0x15ed004, "_GfxSetRenderTarget", 6, kPrologue6, 0, "replacement", "replacement", FN_PTR(wrapper_set_render_target)},
        {0x15ea42c, "_GfxShutdown", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_shutdown)},
        {0x15ea46b, "_GfxReset", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_reset)},
        {0x15ea49b, "_GfxOnResetMasterContext", 5, kPrologue5, 0, "replacement", "replacement", FN_PTR(wrapper_on_reset_master)},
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

bool parse_checkpoint(id value) {
    g_request.config.checkpoint_enabled = false;
    g_request.config.checkpoint_out_dir = g_request.checkpoint_out_dir;
    if (value == nil) return true;
    if (![value isKindOfClass:NSNumber.class]) return false;
    bool enabled = false;
    if (!eu4_io_decode(value, &enabled)) return false;
    g_request.config.checkpoint_enabled = enabled;
    return true;
}

bool load_request(const char *path) {
    g_request = {};
    if (path == nullptr || path[0] == '\0') return false;
    @autoreleasepool {
        NSData *data = [NSData dataWithContentsOfFile:@(path)];
        if (data == nil || !eu4_sha256_bytes(data.bytes, data.length, g_request.request_sha256)) return false;
        id obj = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        NSDictionary *dict = [obj isKindOfClass:NSDictionary.class] ? obj : nil;
        char schema[32] = "";
        if (dict == nil || dict.count < 4 || dict.count > 9 ||
            !eu4_io_name(dict, @"schema", schema, sizeof schema) ||
            std::strcmp(schema, "eu4-metal-live/v1") != 0 ||
            !eu4_io_name(dict, @"report_path", g_request.report_path, sizeof g_request.report_path) ||
            g_request.report_path[0] == '\0' ||
            !eu4_is_sha256_string(dict[@"executable_sha256"]) || !eu4_is_sha256_string(dict[@"library_sha256"]) ||
            !eu4_io_name(dict, @"executable_sha256", g_request.executable_sha256, sizeof g_request.executable_sha256) ||
            !eu4_io_name(dict, @"library_sha256", g_request.library_sha256, sizeof g_request.library_sha256)) {
            return false;
        }
        if (dict[@"checkpoint_out_dir"] != nil &&
            (!eu4_io_name(dict, @"checkpoint_out_dir", g_request.checkpoint_out_dir,
                          sizeof g_request.checkpoint_out_dir) ||
             g_request.checkpoint_out_dir[0] == '\0')) {
            return false;
        }
        if (dict[@"prepared_programs_dir"] != nil &&
            (!eu4_io_name(dict, @"prepared_programs_dir",
                          g_request.prepared_programs_dir,
                          sizeof g_request.prepared_programs_dir) ||
             g_request.prepared_programs_dir[0] == '\0' ||
             !eu4_io_name(dict, @"prepared_programs_index_sha256",
                          g_request.prepared_programs_index_sha256,
                          sizeof g_request.prepared_programs_index_sha256) ||
             !eu4_is_sha256_string(dict[@"prepared_programs_index_sha256"]))) {
            return false;
        }
        if (dict[@"shader_observation"] != nil &&
            !eu4_io_decode(dict[@"shader_observation"],
                           &g_request.shader_observation)) {
            return false;
        }
        if (!parse_checkpoint(dict[@"checkpoint"])) return false;
        g_request.config.checkpoint_out_dir = g_request.checkpoint_out_dir;
        if (g_request.config.checkpoint_enabled && g_request.checkpoint_out_dir[0] == '\0') {
            return false;
        }
        const size_t expected = 4 + (dict[@"checkpoint_out_dir"] != nil ? 1 : 0) +
                                (dict[@"checkpoint"] != nil ? 1 : 0) +
                                (dict[@"prepared_programs_dir"] != nil ? 2 : 0) +
                                (dict[@"shader_observation"] != nil ? 1 : 0);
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
bool eu4_live_test_gl_vendor_admitted(uint64_t caller_rva, uint32_t name) {
    return vendor_query_admitted(static_cast<uint32_t>(caller_rva), name);
}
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
    g_rt.init.ctx = static_cast<Eu4LiveMetalAdapter *>(adapter);
    g_rt.init_witness = witness;
    pthread_mutex_unlock(&g_report_lock);
}

void eu4_live_test_set_checkpoint(const char *out_dir) {
    pthread_mutex_lock(&g_report_lock);
    std::snprintf(g_request.checkpoint_out_dir,
                  sizeof g_request.checkpoint_out_dir, "%s",
                  out_dir != nullptr ? out_dir : "");
    g_request.config.checkpoint_out_dir = g_request.checkpoint_out_dir;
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

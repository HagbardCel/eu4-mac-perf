// Bounded live shim: the x86-64 ABI wrappers, the audited RVA patch
// transaction and the dispatch-classified GL fail-stop guards that make the
// original executable run exclusively on the reconstructed Metal backend
// (docs/plans/stage-e3-exclusive-live-metal-integration.md §2.1-§2.2,
// docs/knowledge/gfx/e0d-live-patching-abi.md). The shim activates only for
// the pinned executable with EU4_METAL_LIVE_CONFIG set; every other process
// that loads it is untouched. Patch sites are the E.0d-verified windows:
// eight complete entry replacements, the two audited startup callsites, the
// consequential unreplaced entries as entry guards, and every imported GL
// stub as an interpose trap.

#define GL_SILENCE_DEPRECATION

#import <AppKit/AppKit.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <OpenGL/gl.h>

#include <dlfcn.h>
#include <libkern/OSCacheControl.h>
#include <mach-o/dyld.h>
#include <mach-o/loader.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <pthread.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include <atomic>
#include <cstddef>
#include <cstdio>
#include <cstring>
#include <new>
#include <string>

#include "../engine/gfx_init_metal.hpp"
#include "eu4_metal_live.h"
#include "live/metal_live_adapter.h"

using eu4::re::gfx::GfxInitMetalServices;
using eu4::re::gfx::GfxInitMetalState;

__attribute__((noinline)) void eu4_live_stop_ex(const char *kind, uint64_t rva,
                                                const char *symbol,
                                                const char *reason);

namespace {

// ---------------------------------------------------------------------------
// Request (EU4_METAL_LIVE_CONFIG) and milestone report
// ---------------------------------------------------------------------------

constexpr size_t kRequestPathCap = 1024;

struct Eu4LiveRequest {
    char report_path[kRequestPathCap];
    char executable_sha256[65];
    char library_sha256[65];
    char prepared_program_dir[kRequestPathCap];
    char checkpoint_out_dir[kRequestPathCap];
    bool checkpoint_enabled;
    bool omit_selected_op;
    int checkpoint_op_kind;
    int checkpoint_target_role;
    uint32_t match_ordinal;
    uint32_t present_drain_timeout_ms;
    bool valid;
};

Eu4LiveRequest g_request = {};
void (*g_stop_terminate)(void) = nullptr;

// The report is the owner-facing milestone record: lifecycle status, the
// adapter report snapshot and the bounded event stream. Engine shutdown
// ("shutdown"), guard stops ("stopped") and shim failure ("failed") are
// distinct outcomes; external termination is observed by the owner, never
// claimed here (plan §2.2, U11).
pthread_mutex_t g_report_lock = PTHREAD_MUTEX_INITIALIZER;
char g_status[16] = "";
std::atomic<bool> g_stopping{false};
Eu4LiveMetalReport g_report = {.last_presented_time = -1.0};
constexpr int kEventCap = 64;

struct LiveEvent {
    char kind[24];
    char symbol[48];
    uint64_t rva;
    char reason[192];
    uint64_t t_ms;
};
LiveEvent g_events[kEventCap];
int g_event_count = 0;

uint64_t now_ms() {
    timespec ts = {};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ull + (uint64_t)ts.tv_nsec / 1000000ull;
}

void json_escape(char *out, size_t cap, const char *text) {
    size_t o = 0;
    if (cap == 0) {
        return;
    }
    for (const char *p = text; *p != '\0' && o + 6 < cap; p++) {
        unsigned char c = (unsigned char)*p;
        if (c == '"' || c == '\\') {
            out[o++] = '\\';
            out[o++] = (char)c;
        } else if (c == '\n') {
            out[o++] = '\\';
            out[o++] = 'n';
        } else if (c == '\r') {
            out[o++] = '\\';
            out[o++] = 'r';
        } else if (c == '\t') {
            out[o++] = '\\';
            out[o++] = 't';
        } else if (c < 0x20) {
            o += (size_t)std::snprintf(out + o, cap - o, "\\u%04x", c);
        } else {
            out[o++] = (char)c;
        }
    }
    out[o] = '\0';
}

void write_report_locked() {
    char body[16384];
    size_t o = 0;
    char escaped[2048];
    o += (size_t)std::snprintf(body + o, sizeof body - o,
                               "{\"schema\":\"eu4-metal-live-report/v1\","
                               "\"status\":\"");
    json_escape(escaped, sizeof escaped, g_status);
    o += (size_t)std::snprintf(body + o, sizeof body - o, "%s\",\"pid\":%d",
                               escaped, (int)getpid());
    json_escape(escaped, sizeof escaped, g_request.executable_sha256);
    o += (size_t)std::snprintf(body + o, sizeof body - o,
                               ",\"executable_sha256\":\"%s\"", escaped);
    json_escape(escaped, sizeof escaped, g_request.library_sha256);
    o += (size_t)std::snprintf(
        body + o, sizeof body - o,
        ",\"library_sha256\":\"%s\",\"report\":{"
        "\"ops_executed\":%llu,\"frames_committed\":%llu,"
        "\"frames_gpu_completed\":%llu,\"frames_presented\":%llu,"
        "\"last_presented_time\":%.17g,\"checkpoint_reached\":%s,"
        "\"stopped_on_unsupported\":%s,\"terminal_failure\":%s,"
        "\"stop_reason\":\"",
        escaped,
        (unsigned long long)g_report.ops_executed,
        (unsigned long long)g_report.frames_committed,
        (unsigned long long)g_report.frames_gpu_completed,
        (unsigned long long)g_report.frames_presented, g_report.last_presented_time,
        g_report.checkpoint_reached ? "true" : "false",
        g_report.stopped_on_unsupported ? "true" : "false",
        g_report.terminal_failure ? "true" : "false");
    json_escape(escaped, sizeof escaped, g_report.stop_reason);
    o += (size_t)std::snprintf(body + o, sizeof body - o, "%s\",", escaped);
    o += (size_t)std::snprintf(body + o, sizeof body - o, "\"events\":[");
    for (int i = 0; i < g_event_count; i++) {
        const LiveEvent &event = g_events[i];
        char kind[64], symbol[128], reason[512];
        json_escape(kind, sizeof kind, event.kind);
        json_escape(symbol, sizeof symbol, event.symbol);
        json_escape(reason, sizeof reason, event.reason);
        o += (size_t)std::snprintf(
            body + o, sizeof body - o,
            "%s{\"kind\":\"%s\",\"symbol\":\"%s\",\"rva\":%llu,\"t_ms\":%llu,"
            "\"reason\":\"%s\"}",
            i == 0 ? "" : ",", kind, symbol, (unsigned long long)event.rva,
            (unsigned long long)event.t_ms, reason);
    }
    o += (size_t)std::snprintf(body + o, sizeof body - o, "]}}");

    char tmp[kRequestPathCap + 8];
    std::snprintf(tmp, sizeof tmp, "%s.tmp", g_request.report_path);
    FILE *file = std::fopen(tmp, "wb");
    if (file == nullptr) {
        return;
    }
    std::fwrite(body, 1, o, file);
    std::fclose(file);
    std::rename(tmp, g_request.report_path);
}

void report_event_locked(const char *kind, uint64_t rva, const char *symbol,
                         const char *reason) {
    if (g_event_count < kEventCap) {
        LiveEvent &event = g_events[g_event_count++];
        std::snprintf(event.kind, sizeof event.kind, "%s", kind);
        std::snprintf(event.symbol, sizeof event.symbol, "%s", symbol);
        event.rva = rva;
        std::snprintf(event.reason, sizeof event.reason, "%s", reason);
        event.t_ms = now_ms();
    }
    write_report_locked();
}

void report_event(const char *kind, uint64_t rva, const char *symbol,
                  const char *reason) {
    pthread_mutex_lock(&g_report_lock);
    report_event_locked(kind, rva, symbol, reason);
    pthread_mutex_unlock(&g_report_lock);
}

// The single fail-stop path. Reentrant entry crashes outright: a second stop
// while the first settlement runs means an inconsistent backend, never a
// second report.
void stop_ex(const char *kind, uint64_t rva, const char *symbol,
             const char *reason) {
    bool expected = false;
    if (!g_stopping.compare_exchange_strong(expected, true)) {
        _exit(1);
    }
    pthread_mutex_lock(&g_report_lock);
    std::snprintf(g_status, sizeof g_status, "stopped");
    g_report.stopped_on_unsupported = true;
    std::snprintf(g_report.stop_reason, sizeof g_report.stop_reason, "%s",
                  reason);
    report_event_locked(kind, rva, symbol, reason);
    pthread_mutex_unlock(&g_report_lock);
    if (g_stop_terminate != nullptr) {
        g_stop_terminate();
    }
    _exit(0);
}

}  // namespace

__attribute__((noinline)) void eu4_live_stop_ex(const char *kind, uint64_t rva,
                                                const char *symbol,
                                                const char *reason) {
    stop_ex(kind, rva, symbol, reason);
}

namespace {

// ---------------------------------------------------------------------------
// Engine state owned by the shim
// ---------------------------------------------------------------------------

const uint8_t *g_image = nullptr;
Eu4LiveMetalAdapter *g_adapter = nullptr;
__strong CAMetalLayer *g_live_layer = nil;
__strong NSView *g_live_child = nil;
GfxInitMetalState g_init = {};
GfxInitMetalServices g_services = {};

typedef void *(*SdlGetWindowFromIdFn)(uint32_t);
typedef void (*SdlGetWindowSizeFn)(void *, int *, int *);
typedef void (*SdlGetVersionFn)(uint8_t version[3]);
typedef int (*SdlGetWmInfoFn)(void *, void *);
void attach_handoff(void *window);

SdlGetWindowFromIdFn g_sdl_get_window_from_id = nullptr;
SdlGetWindowSizeFn g_sdl_get_window_size = nullptr;
SdlGetVersionFn g_sdl_get_version = nullptr;
SdlGetWmInfoFn g_sdl_get_wm_info = nullptr;

// SDL 2.0.14 SDL_SysWMinfo on x86-64: the Cocoa NSWindow* is the first field
// of the union (verified layout, subsystem 4 = Cocoa).
struct SdlSysWm {
    uint8_t version[3];
    uint8_t pad0;
    int32_t subsystem;
    uint8_t info[64];
};
static_assert(sizeof(SdlSysWm) == 72, "SDL 2.0.14 SysWMinfo is 72 bytes");
static_assert(offsetof(SdlSysWm, subsystem) == 4, "subsystem is at byte 4");
static_assert(offsetof(SdlSysWm, info) == 8, "info union is at byte 8");

void *master_slot() {
    return const_cast<uint8_t *>(g_image) + eu4::re::gfx::kGfxInitMasterSlotRva;
}

// ---------------------------------------------------------------------------
// Adapter service trampolines (the pure-C++ init seam reaches the adapter
// through these; the device argument is the adapter's own device).
// ---------------------------------------------------------------------------

void *trampoline_create_depth_state(void *device, const uint8_t description[0x28]) {
    (void)device;
    return eu4_live_metal_create_depth_state(g_adapter, description);
}

int trampoline_create_fallback(const void *engine_header, uint32_t *texture_index) {
    return eu4_live_metal_create_fallback(g_adapter, engine_header, texture_index,
                                          nullptr, 0);
}

uint32_t trampoline_max_texture(void *device) {
    (void)device;
    return eu4_live_metal_max_texture(g_adapter);
}

GfxInitMetalServices build_services() {
    GfxInitMetalServices services = {};
    services.resolve_window =
        reinterpret_cast<void *(*)(std::uint32_t)>(g_sdl_get_window_from_id);
    services.query_window_size = reinterpret_cast<void (*)(void *, int *, int *)>(
        g_sdl_get_window_size);
    services.create_depth_state = trampoline_create_depth_state;
    services.create_fallback = trampoline_create_fallback;
    services.max_texture_dimension = trampoline_max_texture;
    services.image = const_cast<uint8_t *>(g_image);
    return services;
}

// ---------------------------------------------------------------------------
// Entry wrappers (the eight replacements)
// ---------------------------------------------------------------------------

int wrapper_settings(int display, int windowed, int count, void *settings) {
    (void)display;
    (void)windowed;
    (void)eu4_live_metal_settings_walk(count, settings);
    return 1;
}

void *wrapper_init(void *handle, uint8_t *success) {
    if (success != nullptr) {
        *success = 0;
    }
    if (g_init.succeeded) {
        eu4_live_stop_ex("guard_stop", 0x15e8ea0, "_GfxInit",
                         "reentered after successful initialization");
        return g_init.master;
    }
    if (g_init.master == nullptr) {
        GfxInitMetalServices empty = {};
        g_init.master = eu4::re::gfx::gfx_init_begin(empty);
        if (g_init.master == nullptr) {
            report_event("init_failed", 0x15e8ea0, "_GfxInit",
                         "the engine allocator refused the master");
            return nullptr;
        }
        *(void **)master_slot() = g_init.master;
    }
    Eu4LiveMetalConfig config = {};
    if (g_request.prepared_program_dir[0] != '\0') {
        config.prepared_program_dir = g_request.prepared_program_dir;
    }
    config.present_drain_timeout_ms = g_request.present_drain_timeout_ms;
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    // The established display procedure owns the SDL_CreateWindow callsite
    // (the operator's placement dylib patches it before this shim loads),
    // so the child-view handoff resolves the already-created window here.
    if (g_live_layer == nullptr && handle != nullptr &&
        g_sdl_get_window_from_id != nullptr) {
        uint32_t window_id = 0;
        std::memcpy(&window_id, handle, sizeof window_id);
        void *window = g_sdl_get_window_from_id(window_id);
        if (window != nullptr) {
            attach_handoff(window);
        }
    }
    Eu4Status status = eu4_live_metal_adopt(g_live_layer, &config, &adapter, reason,
                                            sizeof reason);
    if (status != EU4_OK) {
        report_event("init_failed", 0x15e8ea0, "_GfxInit", reason);
        return g_init.master;
    }
    g_adapter = adapter;
    g_services = build_services();
    g_services.device = eu4_live_metal_device(adapter);
    int fill = eu4::re::gfx::gfx_init_fill(g_init.master, handle, g_services,
                                           &g_init, reason, sizeof reason);
    if (fill != 0) {
        eu4::re::gfx::gfx_init_rollback(&g_init);
        eu4_live_metal_shutdown(adapter);
        g_adapter = nullptr;
        report_event("init_failed", 0x15e8ea0, "_GfxInit", reason);
        return g_init.master;
    }
    // The backend-context token the replaced shutdown entry retires.
    std::memcpy(reinterpret_cast<uint8_t *>(g_init.master) +
                    eu4::re::gfx::kGfxInitBackendContextOffset,
                &adapter, sizeof adapter);
    g_init.succeeded = true;
    if (success != nullptr) {
        *success = 1;
    }
    report_event("init_success", 0x15e8ea0, "_GfxInit", "");
    return g_init.master;
}

void apply_state(void *handle, void *state, std::size_t slot_offset,
                 int (*apply)(void *, const void *, int), int force,
                 uint64_t rva, const char *symbol) {
    void *master = nullptr;
    if (handle != nullptr) {
        std::memcpy(&master, handle, sizeof master);
    }
    if (master == nullptr) {
        return;
    }
    if (state == nullptr) {
        std::memcpy(&state, reinterpret_cast<uint8_t *>(master) + slot_offset,
                    sizeof state);
    }
    int result = apply(master, state, force);
    if (result != 0 && g_init.succeeded) {
        eu4_live_stop_ex("guard_stop", rva, symbol,
                         "unsupported engine state on the bounded live path");
    }
}

int wrapper_set_blend(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitBlendSlotOffset,
                eu4::re::gfx::gfx_apply_blend, 0, 0x15ea0bf,
                "_GfxSetBlendState");
    return 1;
}

int wrapper_set_depth(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitDepthSlotOffset,
                eu4::re::gfx::gfx_apply_depth, 0, 0x15ea261,
                "_GfxSetDepthStencilState");
    return 1;
}

int wrapper_set_raster(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 0, 0x15ea35a,
                "_GfxSetRasterizerState");
    return 1;
}

void wrapper_shutdown(void *master) {
    pthread_mutex_lock(&g_report_lock);
    std::snprintf(g_status, sizeof g_status, "shutdown");
    report_event_locked("shutdown_observed", 0x15ea42c, "_GfxShutdown", "");
    pthread_mutex_unlock(&g_report_lock);
    if (master != nullptr && master != g_init.master) {
        eu4_live_stop_ex("guard_stop", 0x15ea42c, "_GfxShutdown",
                         "unexpected master at shutdown");
        return;
    }
    if (master != nullptr) {
        void *token = nullptr;
        std::memcpy(&token,
                    reinterpret_cast<uint8_t *>(master) +
                        eu4::re::gfx::kGfxInitBackendContextOffset,
                    sizeof token);
        if (token != nullptr) {
            std::memset(reinterpret_cast<uint8_t *>(master) +
                            eu4::re::gfx::kGfxInitBackendContextOffset,
                        0, sizeof token);
            g_adapter = nullptr;
            eu4_live_metal_shutdown(reinterpret_cast<Eu4LiveMetalAdapter *>(token));
        }
    }
    eu4::re::gfx::gfx_init_teardown(master_slot(), &g_init);
    g_init = {};
}

int wrapper_reset(void *master) {
    (void)master;
    // The original sets al=1; the audited caller tests al (E.0d).
    return 1;
}

void wrapper_on_reset_master(void *master) {
    // The original passes the master as its own self-handle to the setters;
    // reset forces every default state back regardless of snapshots.
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitBlendSlotOffset,
                eu4::re::gfx::gfx_apply_blend, 1, 0x15ea49b,
                "_GfxOnResetMasterContext");
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitDepthSlotOffset,
                eu4::re::gfx::gfx_apply_depth, 1, 0x15ea49b,
                "_GfxOnResetMasterContext");
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 1, 0x15ea49b,
                "_GfxOnResetMasterContext");
}

// ---------------------------------------------------------------------------
// Window handoff: the audited primary-window callsite keeps SDL's window and
// attaches a child-view CAMetalLayer the adapter adopts. The OpenGL window
// flag is cleared; no foreground activation ever happens (background
// isolation is mandatory for live acquisition, AGENTS.md §14).
// ---------------------------------------------------------------------------

void attach_handoff(void *window) {
    if (g_sdl_get_wm_info == nullptr || g_sdl_get_version == nullptr) {
        report_event("handoff_failed", 0x15e8ea0, "_GfxInit",
                     "the SDL window-info runtime is unavailable");
        return;
    }
    SdlSysWm info = {};
    g_sdl_get_version(info.version);
    if (g_sdl_get_wm_info(window, &info) != 1 || info.subsystem != 4) {
        report_event("handoff_failed", 0x15e8ea0, "_GfxInit",
                     "the SDL window is not a Cocoa window");
        return;
    }
    void *raw = nullptr;
    std::memcpy(&raw, info.info, sizeof raw);
    NSWindow *ns_window = (__bridge NSWindow *)raw;
    if (ns_window == nil || ns_window.contentView == nil) {
        report_event("handoff_failed", 0x15e8ea0, "_GfxInit",
                     "the Cocoa window has no content view");
        return;
    }
    NSView *content = ns_window.contentView;
    // SDL's view is surface-backed by default; force it layer-backed so the
    // CAMetalLayer child composites (verified historical behavior).
    if (!content.wantsLayer) {
        content.wantsLayer = YES;
    }
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    if (device == nil) {
        report_event("handoff_failed", 0x15e8ea0, "_GfxInit",
                     "no Metal device is available");
        return;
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
    if (child.layer != layer) {
        report_event("handoff_failed", 0x15e8ea0, "_GfxInit",
                     "the CAMetalLayer attach failed");
        return;
    }
    if (!ns_window.isVisible) {
        [ns_window orderFront:nil];
    }
    g_live_layer = layer;
    g_live_child = child;
    report_event("handoff_ok", 0x15e8ea0, "_GfxInit", "layer_attached");
}

int wrapper_swap_interval(int interval) {
    (void)interval;
    // The audited bypass: the historical implementation returns zero and the
    // audited caller ignores the result (E.0d).
    return 0;
}

// ---------------------------------------------------------------------------
// Fail-stop guards on the consequential unreplaced entries and every imported
// GL stub. Each wrapper takes no arguments and stops before any effect.
// ---------------------------------------------------------------------------

// The caller's return address attributes a guard or trap to the engine path
// that reached it (E.3a boundary reporting).
#define EU4_LIVE_CALLER_DETAIL(buf, size)                                          \
    do {                                                                           \
        uintptr_t frame = (uintptr_t)__builtin_frame_address(0);                   \
        uintptr_t return_address =                                                 \
            *reinterpret_cast<uintptr_t *>(frame + 8);                             \
        if (return_address >= (uintptr_t)g_image &&                                \
            return_address < (uintptr_t)g_image + 0x1c48000) {                     \
            std::snprintf((buf), (size), "caller_rva=0x%llx",                      \
                          (unsigned long long)(return_address -                    \
                                               (uintptr_t)g_image));               \
        } else {                                                                   \
            std::snprintf((buf), (size), "caller_outside_image=0x%llx",            \
                          (unsigned long long)return_address);                     \
        }                                                                          \
    } while (0)

#define EU4_LIVE_GUARD(fn, rva, sym)                                               \
    __attribute__((noinline)) static void fn(void) {                               \
        char caller[96];                                                           \
        EU4_LIVE_CALLER_DETAIL(caller, sizeof caller);                             \
        char reason[256];                                                          \
        std::snprintf(reason, sizeof reason,                                        \
                      "unsupported engine entry on the bounded live path; %s",     \
                      caller);                                                      \
        eu4_live_stop_ex("guard_stop", (rva), (sym), reason);                      \
    }

EU4_LIVE_GUARD(guard_clear, 0x15ea552, "_GfxClear")
EU4_LIVE_GUARD(guard_present, 0x15ea6cb, "_GfxPresent")
EU4_LIVE_GUARD(guard_begin_scene, 0x15ea6df, "_GfxBeginScene")
EU4_LIVE_GUARD(guard_draw, 0x15ea789, "_GfxDraw")
EU4_LIVE_GUARD(guard_draw_indexed, 0x15eaa77, "_GfxDrawIndexed")
EU4_LIVE_GUARD(guard_draw_indexed_instanced, 0x15eac9c, "_GfxDrawIndexedInstanced")
EU4_LIVE_GUARD(guard_draw_2d_lines, 0x15ead87, "_GfxDraw2dLines")
EU4_LIVE_GUARD(guard_create_shader, 0x15eae97, "_GfxCreateShader")
EU4_LIVE_GUARD(guard_add_vertex_shader, 0x15eafae, "_GfxAddVertexShader")
EU4_LIVE_GUARD(guard_add_pixel_shader, 0x15eb425, "_GfxAddPixelShader")
EU4_LIVE_GUARD(guard_build_and_add_vertex, 0x15eb352, "_GfxBuildAndAddVertexShader")
EU4_LIVE_GUARD(guard_build_and_add_pixel, 0x15eb7ae, "_GfxBuildAndAddPixelShader")
EU4_LIVE_GUARD(guard_link_shader, 0x15eb884, "_GfxLinkShader")
EU4_LIVE_GUARD(guard_destroy_shader, 0x15ebb1c, "_GfxDestroyShader")
EU4_LIVE_GUARD(guard_set_shader, 0x15ebbb0, "_GfxSetShader")
EU4_LIVE_GUARD(guard_create_vertex_buffer, 0x15ebcb3, "_GfxCreateVertexBuffer")
EU4_LIVE_GUARD(guard_set_textures, 0x15ecbf2, "_GfxSetTextures")
EU4_LIVE_GUARD(guard_swap_window, 0x12cb130, "SDL_GL_SwapWindow")

#define EU4_LIVE_GL_TRAP(name)                                                     \
    __attribute__((noinline)) static void trap_##name(void) {                      \
        char caller[96];                                                           \
        EU4_LIVE_CALLER_DETAIL(caller, sizeof caller);                             \
        char reason[256];                                                          \
        std::snprintf(reason, sizeof reason,                                       \
                      "imported GL entry reached on the bounded live path; %s",    \
                      caller);                                                     \
        eu4_live_stop_ex("gl_trap", 0, #name, reason);                             \
    }

EU4_LIVE_GL_TRAP(glAlphaFunc)
EU4_LIVE_GL_TRAP(glBegin)
EU4_LIVE_GL_TRAP(glBindTexture)
EU4_LIVE_GL_TRAP(glBlendFunc)
EU4_LIVE_GL_TRAP(glClear)
EU4_LIVE_GL_TRAP(glClearColor)
EU4_LIVE_GL_TRAP(glColor4f)
EU4_LIVE_GL_TRAP(glColorMask)
EU4_LIVE_GL_TRAP(glCopyTexSubImage2D)
EU4_LIVE_GL_TRAP(glCullFace)
EU4_LIVE_GL_TRAP(glDeleteTextures)
EU4_LIVE_GL_TRAP(glDepthFunc)
EU4_LIVE_GL_TRAP(glDepthMask)
EU4_LIVE_GL_TRAP(glDisable)
EU4_LIVE_GL_TRAP(glDrawArrays)
EU4_LIVE_GL_TRAP(glDrawElements)
EU4_LIVE_GL_TRAP(glEnable)
EU4_LIVE_GL_TRAP(glEnd)
EU4_LIVE_GL_TRAP(glFrontFace)
EU4_LIVE_GL_TRAP(glGenTextures)
EU4_LIVE_GL_TRAP(glGetBooleanv)
EU4_LIVE_GL_TRAP(glGetError)
EU4_LIVE_GL_TRAP(glGetFloatv)
EU4_LIVE_GL_TRAP(glGetIntegerv)
EU4_LIVE_GL_TRAP(glGetString)
EU4_LIVE_GL_TRAP(glGetTexImage)
EU4_LIVE_GL_TRAP(glLineWidth)
EU4_LIVE_GL_TRAP(glLoadIdentity)
EU4_LIVE_GL_TRAP(glMatrixMode)
EU4_LIVE_GL_TRAP(glOrtho)
EU4_LIVE_GL_TRAP(glPixelStorei)
EU4_LIVE_GL_TRAP(glPolygonMode)
EU4_LIVE_GL_TRAP(glReadPixels)
EU4_LIVE_GL_TRAP(glScissor)
EU4_LIVE_GL_TRAP(glStencilFunc)
EU4_LIVE_GL_TRAP(glStencilMask)
EU4_LIVE_GL_TRAP(glStencilOp)
EU4_LIVE_GL_TRAP(glTexEnvf)
EU4_LIVE_GL_TRAP(glTexImage2D)
EU4_LIVE_GL_TRAP(glTexParameterf)
EU4_LIVE_GL_TRAP(glTexParameteri)
EU4_LIVE_GL_TRAP(glTexSubImage2D)
EU4_LIVE_GL_TRAP(glVertex2f)
EU4_LIVE_GL_TRAP(glViewport)

// Every imported GL stub in the executable binds to a trap. Interposition
// replaces the import bindings process-wide; already-resolved in-image
// pointers are covered by the enclosing-entry guards above (plan §2.1).
__attribute__((used)) static const struct {
    const void *replacement;
    const void *replacee;
} g_interpose[] __attribute__((section("__DATA,__interpose"))) = {
    {(const void *)trap_glAlphaFunc, (const void *)glAlphaFunc},
    {(const void *)trap_glBegin, (const void *)glBegin},
    {(const void *)trap_glBindTexture, (const void *)glBindTexture},
    {(const void *)trap_glBlendFunc, (const void *)glBlendFunc},
    {(const void *)trap_glClear, (const void *)glClear},
    {(const void *)trap_glClearColor, (const void *)glClearColor},
    {(const void *)trap_glColor4f, (const void *)glColor4f},
    {(const void *)trap_glColorMask, (const void *)glColorMask},
    {(const void *)trap_glCopyTexSubImage2D, (const void *)glCopyTexSubImage2D},
    {(const void *)trap_glCullFace, (const void *)glCullFace},
    {(const void *)trap_glDeleteTextures, (const void *)glDeleteTextures},
    {(const void *)trap_glDepthFunc, (const void *)glDepthFunc},
    {(const void *)trap_glDepthMask, (const void *)glDepthMask},
    {(const void *)trap_glDisable, (const void *)glDisable},
    {(const void *)trap_glDrawArrays, (const void *)glDrawArrays},
    {(const void *)trap_glDrawElements, (const void *)glDrawElements},
    {(const void *)trap_glEnable, (const void *)glEnable},
    {(const void *)trap_glEnd, (const void *)glEnd},
    {(const void *)trap_glFrontFace, (const void *)glFrontFace},
    {(const void *)trap_glGenTextures, (const void *)glGenTextures},
    {(const void *)trap_glGetBooleanv, (const void *)glGetBooleanv},
    {(const void *)trap_glGetError, (const void *)glGetError},
    {(const void *)trap_glGetFloatv, (const void *)glGetFloatv},
    {(const void *)trap_glGetIntegerv, (const void *)glGetIntegerv},
    {(const void *)trap_glGetString, (const void *)glGetString},
    {(const void *)trap_glGetTexImage, (const void *)glGetTexImage},
    {(const void *)trap_glLineWidth, (const void *)glLineWidth},
    {(const void *)trap_glLoadIdentity, (const void *)glLoadIdentity},
    {(const void *)trap_glMatrixMode, (const void *)glMatrixMode},
    {(const void *)trap_glOrtho, (const void *)glOrtho},
    {(const void *)trap_glPixelStorei, (const void *)glPixelStorei},
    {(const void *)trap_glPolygonMode, (const void *)glPolygonMode},
    {(const void *)trap_glReadPixels, (const void *)glReadPixels},
    {(const void *)trap_glScissor, (const void *)glScissor},
    {(const void *)trap_glStencilFunc, (const void *)glStencilFunc},
    {(const void *)trap_glStencilMask, (const void *)glStencilMask},
    {(const void *)trap_glStencilOp, (const void *)glStencilOp},
    {(const void *)trap_glTexEnvf, (const void *)glTexEnvf},
    {(const void *)trap_glTexImage2D, (const void *)glTexImage2D},
    {(const void *)trap_glTexParameterf, (const void *)glTexParameterf},
    {(const void *)trap_glTexParameteri, (const void *)glTexParameteri},
    {(const void *)trap_glTexSubImage2D, (const void *)glTexSubImage2D},
    {(const void *)trap_glVertex2f, (const void *)glVertex2f},
    {(const void *)trap_glViewport, (const void *)glViewport},
};

// ---------------------------------------------------------------------------
// The audited site table (E.0d verified windows and prefixes). Patch rows
// (rva != 0) belong to the patch transaction; gl_trap rows (rva == 0) are
// interpose bindings that host controls exercise directly.
// ---------------------------------------------------------------------------

const uint8_t kPrologue6[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
const uint8_t kPrologue5[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
const uint8_t kLinkShader5[5] = {0x55, 0x48, 0x89, 0xe5, 0x48};
const uint8_t kDestroyShader5[5] = {0x48, 0x85, 0xff, 0x74, 0x1c};
const uint8_t kPresent11[11] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0xbf,
                                0x78, 0x01, 0x00, 0x00};
const uint8_t kSwapWindow5[5] = {0x55, 0x48, 0x89, 0xe5, 0x5d};
const uint8_t kSwapIntervalCall5[5] = {0xe8, 0x27, 0xef, 0xef, 0xff};

Eu4LiveSite g_sites[] = {
    // The eight complete entry replacements.
    {0x15ed388, "_GfxGetGraphicsSettings", 6, 6, kPrologue6, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_settings)},
    {0x15e8ea0, "_GfxInit", 6, 6, kPrologue6, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_init)},
    {0x15ea0bf, "_GfxSetBlendState", 6, 6, kPrologue6, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_set_blend)},
    {0x15ea261, "_GfxSetDepthStencilState", 6, 6, kPrologue6, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_set_depth)},
    {0x15ea35a, "_GfxSetRasterizerState", 6, 6, kPrologue6, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_set_raster)},
    {0x15ea42c, "_GfxShutdown", 5, 5, kPrologue5, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_shutdown)},
    {0x15ea46b, "_GfxReset", 5, 5, kPrologue5, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_reset)},
    {0x15ea49b, "_GfxOnResetMasterContext", 5, 5, kPrologue5, 0, "replacement",
     reinterpret_cast<void (*)(void)>(wrapper_on_reset_master)},
    // The audited startup callsite. The SDL_CreateWindow callsite is owned by
    // the operator's placement procedure; the shim resolves the window at
    // _GfxInit time instead of claiming that patch window.
    {0x13cc1e4, "SDL_GL_SetSwapInterval callsite", 0, 5, kSwapIntervalCall5,
     0x12cb110, "callsite",
     reinterpret_cast<void (*)(void)>(wrapper_swap_interval)},
    // Entry guards on consequential unreplaced engine entries and the window
    // swap (the frontend presents through the window swap; E.3c replaces it).
    {0x15ea552, "_GfxClear", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_clear)},
    {0x15ea6cb, "_GfxPresent", 11, 11, kPresent11, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_present)},
    {0x15ea6df, "_GfxBeginScene", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_begin_scene)},
    {0x15ea789, "_GfxDraw", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_draw)},
    {0x15eaa77, "_GfxDrawIndexed", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_draw_indexed)},
    {0x15eac9c, "_GfxDrawIndexedInstanced", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_draw_indexed_instanced)},
    {0x15ead87, "_GfxDraw2dLines", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_draw_2d_lines)},
    {0x15eae97, "_GfxCreateShader", 5, 5, kPrologue5, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_create_shader)},
    {0x15eafae, "_GfxAddVertexShader", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_add_vertex_shader)},
    {0x15eb352, "_GfxBuildAndAddVertexShader", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_build_and_add_vertex)},
    {0x15eb425, "_GfxAddPixelShader", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_add_pixel_shader)},
    {0x15eb7ae, "_GfxBuildAndAddPixelShader", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_build_and_add_pixel)},
    {0x15eb884, "_GfxLinkShader", 5, 5, kLinkShader5, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_link_shader)},
    {0x15ebb1c, "_GfxDestroyShader", 5, 5, kDestroyShader5, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_destroy_shader)},
    {0x15ebbb0, "_GfxSetShader", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_set_shader)},
    {0x15ebcb3, "_GfxCreateVertexBuffer", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_create_vertex_buffer)},
    {0x15ecbf2, "_GfxSetTextures", 6, 6, kPrologue6, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_set_textures)},
    {0x12cb130, "SDL_GL_SwapWindow", 5, 5, kSwapWindow5, 0, "guard",
     reinterpret_cast<void (*)(void)>(guard_swap_window)},
#define EU4_LIVE_TRAP_ENTRY(name) \
    {0, #name, 0, 0, nullptr, 0, "gl_trap", reinterpret_cast<void (*)(void)>(trap_##name)},
    EU4_LIVE_TRAP_ENTRY(glAlphaFunc)
    EU4_LIVE_TRAP_ENTRY(glBegin)
    EU4_LIVE_TRAP_ENTRY(glBindTexture)
    EU4_LIVE_TRAP_ENTRY(glBlendFunc)
    EU4_LIVE_TRAP_ENTRY(glClear)
    EU4_LIVE_TRAP_ENTRY(glClearColor)
    EU4_LIVE_TRAP_ENTRY(glColor4f)
    EU4_LIVE_TRAP_ENTRY(glColorMask)
    EU4_LIVE_TRAP_ENTRY(glCopyTexSubImage2D)
    EU4_LIVE_TRAP_ENTRY(glCullFace)
    EU4_LIVE_TRAP_ENTRY(glDeleteTextures)
    EU4_LIVE_TRAP_ENTRY(glDepthFunc)
    EU4_LIVE_TRAP_ENTRY(glDepthMask)
    EU4_LIVE_TRAP_ENTRY(glDisable)
    EU4_LIVE_TRAP_ENTRY(glDrawArrays)
    EU4_LIVE_TRAP_ENTRY(glDrawElements)
    EU4_LIVE_TRAP_ENTRY(glEnable)
    EU4_LIVE_TRAP_ENTRY(glEnd)
    EU4_LIVE_TRAP_ENTRY(glFrontFace)
    EU4_LIVE_TRAP_ENTRY(glGenTextures)
    EU4_LIVE_TRAP_ENTRY(glGetBooleanv)
    EU4_LIVE_TRAP_ENTRY(glGetError)
    EU4_LIVE_TRAP_ENTRY(glGetFloatv)
    EU4_LIVE_TRAP_ENTRY(glGetIntegerv)
    EU4_LIVE_TRAP_ENTRY(glGetString)
    EU4_LIVE_TRAP_ENTRY(glGetTexImage)
    EU4_LIVE_TRAP_ENTRY(glLineWidth)
    EU4_LIVE_TRAP_ENTRY(glLoadIdentity)
    EU4_LIVE_TRAP_ENTRY(glMatrixMode)
    EU4_LIVE_TRAP_ENTRY(glOrtho)
    EU4_LIVE_TRAP_ENTRY(glPixelStorei)
    EU4_LIVE_TRAP_ENTRY(glPolygonMode)
    EU4_LIVE_TRAP_ENTRY(glReadPixels)
    EU4_LIVE_TRAP_ENTRY(glScissor)
    EU4_LIVE_TRAP_ENTRY(glStencilFunc)
    EU4_LIVE_TRAP_ENTRY(glStencilMask)
    EU4_LIVE_TRAP_ENTRY(glStencilOp)
    EU4_LIVE_TRAP_ENTRY(glTexEnvf)
    EU4_LIVE_TRAP_ENTRY(glTexImage2D)
    EU4_LIVE_TRAP_ENTRY(glTexParameterf)
    EU4_LIVE_TRAP_ENTRY(glTexParameteri)
    EU4_LIVE_TRAP_ENTRY(glTexSubImage2D)
    EU4_LIVE_TRAP_ENTRY(glVertex2f)
    EU4_LIVE_TRAP_ENTRY(glViewport)
#undef EU4_LIVE_TRAP_ENTRY
};

constexpr int kSiteCount = (int)(sizeof g_sites / sizeof g_sites[0]);

// ---------------------------------------------------------------------------
// The patch transaction (E.0d replacement boundary): verify the whole set
// before any write, relay through a nearby page when the wrapper is out of
// rel32 range, install under page protection and invalidate the instruction
// cache. Any preflight or commit failure leaves the original text intact.
// ---------------------------------------------------------------------------

size_t page_bytes() {
    static size_t cached = 0;
    if (cached == 0) {
        long value = sysconf(_SC_PAGESIZE);
        cached = value > 0 ? (size_t)value : 4096;
    }
    return cached;
}

bool rel32_fits(const void *site, const void *dest) {
    int64_t relative = (int64_t)(intptr_t)dest - ((int64_t)(intptr_t)site + 5);
    return relative >= INT32_MIN && relative <= INT32_MAX;
}

void *allocate_near(const void *site) {
    static const int64_t offsets[] = {0x01000000, -0x01000000, 0x04000000,
                                      -0x04000000, 0x10000000, -0x10000000,
                                      0x40000000, -0x40000000};
    size_t page = page_bytes();
    for (size_t i = 0; i < sizeof offsets / sizeof offsets[0]; i++) {
        int64_t candidate = (int64_t)(intptr_t)site + offsets[i];
        if (candidate <= 0) {
            continue;
        }
        void *hint = (void *)(candidate & ~((int64_t)page - 1));
        void *mapping = mmap(hint, page, PROT_READ | PROT_WRITE,
                             MAP_PRIVATE | MAP_ANON, -1, 0);
        if (mapping == MAP_FAILED) {
            continue;
        }
        if (rel32_fits(site, mapping)) {
            return mapping;
        }
        munmap(mapping, page);
    }
    return nullptr;
}

void encode_relay(void *relay, const void *target) {
    uint8_t *bytes = reinterpret_cast<uint8_t *>(relay);
    bytes[0] = 0x48;
    bytes[1] = 0xb8;  // movabs rax, target
    std::memcpy(bytes + 2, &target, sizeof target);
    bytes[10] = 0xff;
    bytes[11] = 0xe0;  // jmp rax
}

bool encode_jump(const void *site, const void *dest, uint8_t opcode, int length,
                 uint8_t *out) {
    if (!rel32_fits(site, dest) || length < 5 || length > 11) {
        return false;
    }
    int32_t relative =
        (int32_t)((int64_t)(intptr_t)dest - ((int64_t)(intptr_t)site + 5));
    out[0] = opcode;
    std::memcpy(out + 1, &relative, sizeof relative);
    for (int i = 5; i < length; i++) {
        out[i] = 0x90;
    }
    return true;
}

struct PatchSlot {
    const void *address;
    int length;
    uint8_t opcode;
    uint8_t saved[11];
    uint8_t encoded[11];
    void *relay;
    bool live;
};
PatchSlot g_slots[kSiteCount];
int g_slot_count = 0;
bool g_prepared = false;

bool protect_page(const void *begin, vm_prot_t protection) {
    return mach_vm_protect(mach_task_self(),
                           (mach_vm_address_t)(uintptr_t)begin, page_bytes(),
                           false, protection) == KERN_SUCCESS;
}

// Verifies every patch row (rva != 0) against its audited prefix, page
// containment, non-overlap and callsite destination. gl_trap rows are
// interpose bindings and are not patch sites.
int preflight() {
    size_t page = page_bytes();
    for (int i = 0; i < kSiteCount; i++) {
        const Eu4LiveSite &site = g_sites[i];
        if (site.rva == 0) {
            continue;
        }
        const uint8_t *address = g_image + site.rva;
        int length = site.length != 0 ? site.length : 5;
        if (site.prefix == nullptr ||
            std::memcmp(address, site.prefix, site.prefix_len) != 0) {
            return i;
        }
        if ((uintptr_t)address + (uintptr_t)length >
            ((uintptr_t)address & ~((uintptr_t)page - 1)) + page) {
            return i;
        }
        for (int j = 0; j < i; j++) {
            const Eu4LiveSite &other = g_sites[j];
            if (other.rva == 0) {
                continue;
            }
            uintptr_t other_begin = (uintptr_t)(g_image + other.rva);
            uintptr_t other_end =
                other_begin + (other.length != 0 ? other.length : 5);
            uintptr_t begin = (uintptr_t)address;
            if (begin < other_end && other_begin < begin + (uintptr_t)length) {
                return i;
            }
        }
        if (site.length == 0) {
            // Callsite: verify the original rel32 destination.
            int32_t relative = 0;
            std::memcpy(&relative, address + 1, sizeof relative);
            uint32_t target = (uint32_t)((int64_t)site.rva + 5 + relative);
            if (address[0] != 0xe8 || target != site.callsite_target) {
                return i;
            }
        } else if (site.length < 5 || site.length > 11) {
            return i;
        }
    }
    return -1;
}

bool prepare() {
    g_slot_count = 0;
    for (int i = 0; i < kSiteCount; i++) {
        const Eu4LiveSite &site = g_sites[i];
        if (site.rva == 0) {
            continue;
        }
        PatchSlot &slot = g_slots[g_slot_count];
        slot.address = g_image + site.rva;
        slot.length = site.length != 0 ? site.length : 5;
        slot.opcode = site.length != 0 ? 0xe9 : 0xe8;
        slot.relay = nullptr;
        slot.live = false;
        std::memcpy(slot.saved, slot.address, (size_t)slot.length);
        const void *dest = reinterpret_cast<const void *>(site.wrapper);
        if (!rel32_fits(slot.address, dest)) {
            slot.relay = allocate_near(slot.address);
            if (slot.relay == nullptr) {
                return false;
            }
            encode_relay(slot.relay, dest);
            sys_icache_invalidate(slot.relay, 12);
            if (mprotect(slot.relay, page_bytes(), PROT_READ | PROT_EXEC) != 0) {
                munmap(slot.relay, page_bytes());
                slot.relay = nullptr;
                return false;
            }
            dest = slot.relay;
        }
        if (!encode_jump(slot.address, dest, slot.opcode, slot.length,
                         slot.encoded)) {
            return false;
        }
        g_slot_count++;
    }
    g_prepared = true;
    return true;
}

bool commit() {
    if (!g_prepared) {
        return false;
    }
    uintptr_t pages[kSiteCount];
    int page_of[kSiteCount];
    int page_count = 0;
    for (int i = 0; i < g_slot_count; i++) {
        uintptr_t begin =
            (uintptr_t)g_slots[i].address & ~((uintptr_t)page_bytes() - 1);
        page_of[i] = -1;
        for (int p = 0; p < page_count; p++) {
            if (pages[p] == begin) {
                page_of[i] = p;
                break;
            }
        }
        if (page_of[i] < 0) {
            pages[page_count] = begin;
            page_of[i] = page_count++;
        }
    }
    for (int p = 0; p < page_count; p++) {
        if (!protect_page((void *)pages[p],
                          VM_PROT_READ | VM_PROT_WRITE | VM_PROT_EXECUTE |
                              VM_PROT_COPY)) {
            return false;
        }
        for (int i = 0; i < g_slot_count; i++) {
            if (page_of[i] != p) {
                continue;
            }
            std::memcpy((void *)g_slots[i].address, g_slots[i].encoded,
                        (size_t)g_slots[i].length);
            sys_icache_invalidate((void *)g_slots[i].address,
                                  (size_t)g_slots[i].length);
            g_slots[i].live = true;
        }
        if (!protect_page((void *)pages[p], VM_PROT_READ | VM_PROT_EXECUTE)) {
            return false;
        }
    }
    g_prepared = false;
    return true;
}

// Restores every live slot and releases its relay. A protection failure
// during restoration prevents continuation (E.0d replacement boundary).
void restore() {
    for (int i = g_slot_count - 1; i >= 0; i--) {
        if (!g_slots[i].live) {
            continue;
        }
        uintptr_t begin =
            (uintptr_t)g_slots[i].address & ~((uintptr_t)page_bytes() - 1);
        if (!protect_page((void *)begin,
                          VM_PROT_READ | VM_PROT_WRITE | VM_PROT_EXECUTE |
                              VM_PROT_COPY)) {
            _exit(2);
        }
        std::memcpy((void *)g_slots[i].address, g_slots[i].saved,
                    (size_t)g_slots[i].length);
        sys_icache_invalidate((void *)g_slots[i].address,
                              (size_t)g_slots[i].length);
        g_slots[i].live = false;
        if (!protect_page((void *)begin, VM_PROT_READ | VM_PROT_EXECUTE)) {
            _exit(2);
        }
    }
    for (int i = 0; i < g_slot_count; i++) {
        if (g_slots[i].relay != nullptr) {
            munmap(g_slots[i].relay, page_bytes());
            g_slots[i].relay = nullptr;
        }
    }
    g_slot_count = 0;
}

// ---------------------------------------------------------------------------
// Request parsing
// ---------------------------------------------------------------------------

const char *skip_ws(const char *p) {
    while (*p == ' ' || *p == '\t' || *p == '\n' || *p == '\r') {
        p++;
    }
    return p;
}

bool find_value(const char *buffer, const char *key, const char **value) {
    const std::string needle = std::string("\"") + key + "\"";
    const char *p = buffer;
    while ((p = std::strstr(p, needle.c_str())) != nullptr) {
        const char *after = skip_ws(p + needle.size());
        if (*after != ':') {
            p += needle.size();
            continue;
        }
        *value = skip_ws(after + 1);
        return true;
    }
    return false;
}

bool json_string(const char *buffer, const char *key, char *out, size_t cap) {
    const char *value = nullptr;
    if (!find_value(buffer, key, &value) || *value != '"' || cap == 0) {
        return false;
    }
    value++;
    size_t o = 0;
    while (*value != '\0' && *value != '"' && o + 1 < cap) {
        out[o++] = *value++;
    }
    out[o] = '\0';
    return *value == '"';
}

bool json_int(const char *buffer, const char *key, long *out) {
    const char *value = nullptr;
    if (!find_value(buffer, key, &value)) {
        return false;
    }
    char *end = nullptr;
    long parsed = std::strtol(value, &end, 10);
    if (end == value) {
        return false;
    }
    *out = parsed;
    return true;
}

bool json_bool(const char *buffer, const char *key, bool *out) {
    const char *value = nullptr;
    if (!find_value(buffer, key, &value)) {
        return false;
    }
    if (std::strncmp(value, "true", 4) == 0) {
        *out = true;
        return true;
    }
    if (std::strncmp(value, "false", 5) == 0) {
        *out = false;
        return true;
    }
    return false;
}

bool parse_request(const char *buffer) {
    const char *schema = nullptr;
    if (!find_value(buffer, "schema", &schema) ||
        std::strncmp(schema, "\"eu4-metal-live/v1\"", 19) != 0) {
        return false;
    }
    if (!json_string(buffer, "report_path", g_request.report_path,
                     sizeof g_request.report_path) ||
        g_request.report_path[0] == '\0') {
        return false;
    }
    // The report path is known: a later refusal can still be reported.
    g_request.valid = true;
    json_string(buffer, "executable_sha256", g_request.executable_sha256,
                sizeof g_request.executable_sha256);
    json_string(buffer, "library_sha256", g_request.library_sha256,
                sizeof g_request.library_sha256);
    json_string(buffer, "prepared_program_dir", g_request.prepared_program_dir,
                sizeof g_request.prepared_program_dir);
    json_string(buffer, "checkpoint_out_dir", g_request.checkpoint_out_dir,
                sizeof g_request.checkpoint_out_dir);
    // Checkpoint fields are optional with E.3a defaults; an enabled selector
    // is E.3b scope and is refused rather than silently ignored.
    long enabled = 0;
    if (json_int(buffer, "checkpoint_enabled", &enabled) && enabled != 0) {
        return false;
    }
    long ordinal = 0;
    if (json_int(buffer, "match_ordinal", &ordinal) && ordinal >= 0 &&
        ordinal <= (long)UINT32_MAX) {
        g_request.match_ordinal = (uint32_t)ordinal;
    }
    long drain = 0;
    if (json_int(buffer, "present_drain_timeout_ms", &drain) && drain >= 0 &&
        drain <= (long)UINT32_MAX) {
        g_request.present_drain_timeout_ms = (uint32_t)drain;
    }
    json_bool(buffer, "omit_selected_op", &g_request.omit_selected_op);
    long op_kind = 0;
    if (json_int(buffer, "checkpoint_op_kind", &op_kind)) {
        g_request.checkpoint_op_kind = (int)op_kind;
    }
    long role = 0;
    if (json_int(buffer, "checkpoint_target_role", &role)) {
        g_request.checkpoint_target_role = (int)role;
    }
    return true;
}

bool read_config(const char *path, char **out_buffer) {
    FILE *file = std::fopen(path, "rb");
    if (file == nullptr) {
        return false;
    }
    std::fseek(file, 0, SEEK_END);
    long size = std::ftell(file);
    std::fseek(file, 0, SEEK_SET);
    if (size <= 0 || size > 1024 * 1024) {
        std::fclose(file);
        return false;
    }
    char *buffer = new (std::nothrow) char[(size_t)size + 1];
    if (buffer == nullptr) {
        std::fclose(file);
        return false;
    }
    size_t read = std::fread(buffer, 1, (size_t)size, file);
    std::fclose(file);
    if (read != (size_t)size) {
        delete[] buffer;
        return false;
    }
    buffer[read] = '\0';
    *out_buffer = buffer;
    return true;
}

bool image_identity() {
    const struct mach_header_64 *header =
        reinterpret_cast<const struct mach_header_64 *>(_dyld_get_image_header(0));
    if (header == nullptr || header->magic != MH_MAGIC_64) {
        return false;
    }
    const char *name = _dyld_get_image_name(0);
    if (name == nullptr) {
        return false;
    }
    const char *base = std::strrchr(name, '/');
    base = base != nullptr ? base + 1 : name;
    return std::strcmp(base, "eu4") == 0;
}

bool resolve_sdl() {
    g_sdl_get_window_from_id = reinterpret_cast<SdlGetWindowFromIdFn>(
        dlsym(RTLD_DEFAULT, "SDL_GetWindowFromID"));
    g_sdl_get_window_size = reinterpret_cast<SdlGetWindowSizeFn>(
        dlsym(RTLD_DEFAULT, "SDL_GetWindowSize"));
    g_sdl_get_version =
        reinterpret_cast<SdlGetVersionFn>(dlsym(RTLD_DEFAULT, "SDL_GetVersion"));
    g_sdl_get_wm_info = reinterpret_cast<SdlGetWmInfoFn>(
        dlsym(RTLD_DEFAULT, "SDL_GetWindowWMInfo"));
    return g_sdl_get_window_from_id != nullptr && g_sdl_get_window_size != nullptr &&
           g_sdl_get_version != nullptr && g_sdl_get_wm_info != nullptr;
}

void fail_request(const char *reason) {
    if (g_request.valid && g_request.report_path[0] != '\0') {
        pthread_mutex_lock(&g_report_lock);
        std::snprintf(g_status, sizeof g_status, "failed");
        g_report.terminal_failure = true;
        std::snprintf(g_report.stop_reason, sizeof g_report.stop_reason, "%s",
                      reason);
        report_event_locked("shim_failed", 0, "eu4_metal_live", reason);
        pthread_mutex_unlock(&g_report_lock);
    }
    std::fprintf(stderr, "eu4_metal_live: %s\n", reason);
    _exit(1);
}

}  // namespace

__attribute__((constructor)) static void eu4_live_constructor(void) {
    const char *config_path = std::getenv("EU4_METAL_LIVE_CONFIG");
    if (config_path == nullptr) {
        return;
    }
    char *buffer = nullptr;
    if (!read_config(config_path, &buffer)) {
        std::fprintf(stderr, "eu4_metal_live: cannot read %s\n", config_path);
        _exit(1);
    }
    bool parsed = parse_request(buffer);
    delete[] buffer;
    if (!parsed) {
        fail_request("the live request is invalid or enables E.3b scope");
    }
    if (!image_identity()) {
        fail_request("the loaded image is not the pinned eu4 executable");
    }
    g_image = reinterpret_cast<const uint8_t *>(_dyld_get_image_header(0));
    if (!resolve_sdl()) {
        fail_request("the SDL window-info runtime is unavailable");
    }
    int failed = preflight();
    if (failed >= 0) {
        const Eu4LiveSite &site = g_sites[failed];
        const uint8_t *address = g_image + site.rva;
        char actual[64], expected[64];
        size_t used = 0;
        for (size_t b = 0; b < site.prefix_len && b < 8; ++b) {
            used += (size_t)std::snprintf(actual + used, sizeof actual - used,
                                          "%s%02x", b ? " " : "", address[b]);
        }
        used = 0;
        for (size_t b = 0; b < site.prefix_len && b < 8; ++b) {
            used += (size_t)std::snprintf(expected + used, sizeof expected - used,
                                          "%s%02x", b ? " " : "", site.prefix[b]);
        }
        char reason[512];
        std::snprintf(reason, sizeof reason,
                      "a patch window failed its audited prefix or range check: "
                      "%s @ 0x%x window %u; actual %s; expected %s",
                      site.symbol, site.rva, (unsigned)site.length, actual,
                      expected);
        fail_request(reason);
    }
    if (!prepare()) {
        fail_request("the patch transaction could not be prepared");
    }
    if (!commit()) {
        restore();
        fail_request("the patch commit failed and the original text was restored");
    }
    char detail[128];
    std::snprintf(detail, sizeof detail, "image_base=%p sites=%d",
                  (const void *)g_image, g_slot_count);
    report_event("shim_installed", 0, "eu4_metal_live", detail);
}

// ---------------------------------------------------------------------------
// Host-control surface
// ---------------------------------------------------------------------------

const Eu4LiveSite *eu4_live_sites(int *count) {
    if (count != nullptr) {
        *count = kSiteCount;
    }
    return g_sites;
}

void eu4_live_test_set_stop_terminate(void (*terminate)(void)) {
    g_stop_terminate = terminate;
}
void eu4_live_test_set_report_path(const char *path) {
    pthread_mutex_lock(&g_report_lock);
    std::snprintf(g_request.report_path, sizeof g_request.report_path, "%s", path);
    g_request.valid = true;
    pthread_mutex_unlock(&g_report_lock);
}

// Clears the one-shot stop latch and report state so a host control can
// deliberately exercise each required guard in a single process.
void eu4_live_test_reset_stop_state(void) {
    pthread_mutex_lock(&g_report_lock);
    g_status[0] = '\0';
    g_event_count = 0;
    g_report = {.last_presented_time = -1.0};
    pthread_mutex_unlock(&g_report_lock);
    g_stopping.store(false);
}
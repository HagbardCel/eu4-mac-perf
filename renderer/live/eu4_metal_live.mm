// Exclusive live Metal initialization shim (E.3a):
// Reuses process_identity.h and workload_io.h for identity/JSON admission,
// completes Mach-O UUID/__text and page-preserving patching with zero-clobber
// relays, enforces dispatch-classified guards + 44 __DATA,__interpose traps,
// clears SDL_WINDOW_OPENGL + hands off CAMetalLayer, and writes reports via
// Foundation JSON serialization.

#define GL_SILENCE_DEPRECATION

#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <OpenGL/gl.h>

#include <dispatch/dispatch.h>
#include <dlfcn.h>
#include <libkern/OSCacheControl.h>
#include <mach-o/loader.h>
#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <pthread.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include <atomic>
#include <cstddef>
#include <cstdio>
#include <cstring>

#include "engine/gfx_init_metal.hpp"
#include "eu4_metal_live.h"
#include "live/metal_live_adapter.h"
#include "process_identity.h"
#include "workload_io.h"

namespace {

constexpr size_t kSiteCountMax = 64;
constexpr uint32_t kSdlWindowOpenGL = 0x2u;
constexpr uint32_t kRvaMasterSlot = eu4::re::gfx::kGfxInitMasterSlotRva;
constexpr uint32_t kRvaSdlCreateWindowDefault = 0x12d4430u;
constexpr uint8_t kPinnedUuid[16] = {
    0x3d, 0x5a, 0x84, 0x61, 0xd5, 0x65, 0x39, 0xcf,
    0xa5, 0xaf, 0x6b, 0xf4, 0x03, 0xb8, 0x5b, 0xb9,
};

struct Eu4LiveRequest {
    char report_path[1024];
    char request_sha256[65];
    char executable_sha256[65];
    char library_sha256[65];
    bool valid;
};

Eu4LiveRequest g_request = {};
Eu4ProcessIdentity g_identity = {};
void (*g_stop_terminate)(void) = nullptr;

pthread_mutex_t g_report_lock = PTHREAD_MUTEX_INITIALIZER;
std::atomic<bool> g_stopping{false};
char g_status[24] = "";
char g_boundary_kind[32] = "";
char g_boundary[64] = "";
char g_boundary_rva[24] = "";
char g_caller_rva[24] = "";
bool g_init_attempted = false;
bool g_init_succeeded = false;
bool g_handoff_verified = false;
bool g_shutdown_entered = false;
bool g_shutdown_completed = false;
bool g_exec_identity_verified = false;
uint64_t g_gl_trap_count = 0;
uint64_t g_pre_init_guard_count = 0;
NSMutableArray *g_events = nil;

const uint8_t *g_image = nullptr;
size_t g_text_start = 0;
size_t g_text_end = 0;

uint64_t now_ms() {
    timespec ts = {};
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ull + (uint64_t)ts.tv_nsec / 1000000ull;
}

id ns_str_or_null(const char *s) {
    return (s != nullptr && s[0] != '\0') ? @(s) : [NSNull null];
}

void write_report_locked() {
    if (!g_request.valid || g_request.report_path[0] == '\0') return;
    @autoreleasepool {
        const char *phase = g_shutdown_entered
                                ? "shutdown"
                                : (g_init_succeeded ? "after_init" : "before_init");
        const char *exe_sha = g_identity.executable_sha256[0] ? g_identity.executable_sha256 : "";
        const char *lib_sha = g_identity.library_sha256[0] ? g_identity.library_sha256 : "";
        NSDictionary *payload = @{
            @"schema" : @"eu4-metal-live-report/v1",
            @"pid" : @(getpid()),
            @"request_sha256" : @(g_request.request_sha256),
            @"executable_sha256" : @(exe_sha),
            @"library_sha256" : @(lib_sha),
            @"executable_identity_verified" : @(g_exec_identity_verified),
            @"status" : @(g_status[0] != '\0' ? g_status : "initialized"),
            @"phase" : @(phase),
            @"init_attempted" : @(g_init_attempted),
            @"init_succeeded" : @(g_init_succeeded),
            @"handoff_verified" : @(g_handoff_verified),
            @"shutdown_entered" : @(g_shutdown_entered),
            @"shutdown_completed" : @(g_shutdown_completed),
            @"boundary_kind" : ns_str_or_null(g_boundary_kind),
            @"boundary" : ns_str_or_null(g_boundary),
            @"boundary_rva" : ns_str_or_null(g_boundary_rva),
            @"caller_rva" : ns_str_or_null(g_caller_rva),
            @"gl_trap_count" : @(g_gl_trap_count),
            @"pre_init_guard_count" : @(g_pre_init_guard_count),
            @"events" : g_events != nil ? g_events : [NSMutableArray array],
        };
        NSData *json = [NSJSONSerialization dataWithJSONObject:payload
                                                       options:NSJSONWritingSortedKeys
                                                         error:nil];
        if (json == nil) return;
        NSString *dest = @(g_request.report_path);
        NSString *tmp = [dest stringByAppendingString:@".tmp"];
        if ([json writeToFile:tmp atomically:NO]) {
            std::rename(tmp.UTF8String, g_request.report_path);
        }
    }
}

void record_event(const char *kind, uint64_t rva, const char *symbol, const char *reason,
                  const char *new_status = nullptr) {
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool {
        if (g_events == nil) g_events = [[NSMutableArray alloc] init];
        if (g_events.count < 64) {
            [g_events addObject:@{
                @"kind" : @(kind ? kind : ""),
                @"symbol" : @(symbol ? symbol : ""),
                @"rva" : @(rva),
                @"t_ms" : @(now_ms()),
                @"reason" : @(reason ? reason : ""),
            }];
        }
        if (new_status != nullptr) std::snprintf(g_status, sizeof g_status, "%s", new_status);
        write_report_locked();
    }
    pthread_mutex_unlock(&g_report_lock);
}

void format_caller(const void *ret_addr, char *out, size_t cap, uint64_t *rva_out, bool *in_text) {
    uint64_t rva = 0;
    if (g_identity.image_matched && eu4_caller_identity(ret_addr, g_identity.image_base, &rva) &&
        rva >= g_text_start && rva < g_text_end) {
        *rva_out = rva;
        *in_text = true;
        std::snprintf(out, cap, "caller_rva=0x%llx", (unsigned long long)rva);
    } else {
        *rva_out = 0;
        *in_text = false;
        std::snprintf(out, cap, "caller_outside_text=0x%llx",
                      (unsigned long long)reinterpret_cast<uintptr_t>(ret_addr));
    }
}

void stop_ex(const char *kind, uint64_t rva, const char *symbol, const char *reason,
             const void *ret_addr) {
    bool expected = false;
    if (!g_stopping.compare_exchange_strong(expected, true)) _exit(1);
    uint64_t caller_rva = 0;
    bool in_text = false;
    char caller_buf[96] = "";
    if (ret_addr != nullptr) format_caller(ret_addr, caller_buf, sizeof caller_buf, &caller_rva, &in_text);
    const char *classified =
        (std::strcmp(kind, "guard_stop") == 0)
            ? (g_init_succeeded ? "continuation_guard" : "pre_init_guard")
            : kind;
    pthread_mutex_lock(&g_report_lock);
    @autoreleasepool {
        if (std::strcmp(classified, "gl_trap") == 0) g_gl_trap_count++;
        else if (std::strcmp(classified, "pre_init_guard") == 0) g_pre_init_guard_count++;
        std::snprintf(g_status, sizeof g_status, "stopped");
        std::snprintf(g_boundary_kind, sizeof g_boundary_kind, "%s", classified);
        std::snprintf(g_boundary, sizeof g_boundary, "%s", symbol ? symbol : "");
        if (rva != 0) std::snprintf(g_boundary_rva, sizeof g_boundary_rva, "0x%llx", (unsigned long long)rva);
        else g_boundary_rva[0] = '\0';
        if (in_text) std::snprintf(g_caller_rva, sizeof g_caller_rva, "0x%llx", (unsigned long long)caller_rva);
        else g_caller_rva[0] = '\0';
        char full[384];
        std::snprintf(full, sizeof full, "%s%s%s", reason ? reason : "",
                      caller_buf[0] ? "; " : "", caller_buf);
        if (g_events == nil) g_events = [[NSMutableArray alloc] init];
        if (g_events.count < 64) {
            [g_events addObject:@{
                @"kind" : @(classified),
                @"symbol" : @(symbol ? symbol : ""),
                @"rva" : @(rva),
                @"t_ms" : @(now_ms()),
                @"reason" : @(full),
            }];
        }
        write_report_locked();
    }
    pthread_mutex_unlock(&g_report_lock);
    if (g_stop_terminate != nullptr) g_stop_terminate();
    _exit(0);
}

// ---------------------------------------------------------------------------
// Engine & window ownership
// ---------------------------------------------------------------------------

Eu4LiveMetalAdapter *g_adapter = nullptr;
__strong CAMetalLayer *g_live_layer = nil;
__strong NSView *g_live_child = nil;
void *g_primary_window = nullptr;
eu4::re::gfx::GfxInitMetalState g_init = {};

typedef void *(*SdlCreateWindowFn)(const char *, int, int, int, int, uint32_t);
typedef uint32_t (*SdlGetWindowFlagsFn)(void *);
typedef void *(*SdlGetWindowFromIdFn)(uint32_t);
typedef void (*SdlGetWindowSizeFn)(void *, int *, int *);
typedef void (*SdlGetVersionFn)(uint8_t version[3]);
typedef int (*SdlGetWmInfoFn)(void *, void *);

SdlGetWindowFlagsFn g_sdl_get_window_flags = nullptr;
SdlGetWindowFromIdFn g_sdl_get_window_from_id = nullptr;
SdlGetWindowSizeFn g_sdl_get_window_size = nullptr;
SdlGetVersionFn g_sdl_get_version = nullptr;
SdlGetWmInfoFn g_sdl_get_wm_info = nullptr;

struct SdlSysWm {
    uint8_t version[3];
    uint8_t pad0;
    int32_t subsystem;
    uint8_t info[64];
};
static_assert(sizeof(SdlSysWm) == 72, "SDL 2.0.14 SysWMinfo size");

void *master_slot() {
    return g_image != nullptr ? const_cast<uint8_t *>(g_image) + kRvaMasterSlot : nullptr;
}

bool adapter_create_depth(void *ctx, const Eu4State &state) {
    return eu4_live_metal_create_depth_state(static_cast<Eu4LiveMetalAdapter *>(ctx), &state);
}
int adapter_create_fallback(void *ctx, const void *header) {
    uint32_t ignored = EU4_NO_TEXTURE_INDEX;
    return eu4_live_metal_create_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), header, &ignored,
                                          nullptr, 0);
}
void adapter_retire_fallback(void *ctx, const void *header) {
    (void)eu4_live_metal_destroy_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), header, nullptr, 0);
}

void run_on_main(dispatch_block_t block) {
    if (pthread_main_np() != 0) block();
    else dispatch_sync(dispatch_get_main_queue(), block);
}

void detach_handoff() {
    if (g_live_child != nil) {
        NSView *child = g_live_child;
        run_on_main(^{ [child removeFromSuperview]; });
    }
    g_live_child = nil;
    g_live_layer = nil;
    g_handoff_verified = false;
}

bool attach_handoff(void *window) {
    if (window == nullptr || g_sdl_get_wm_info == nullptr || g_sdl_get_version == nullptr ||
        g_sdl_get_window_flags == nullptr) {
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
    __block CAMetalLayer *layer = nil;
    __block NSView *child = nil;
    __block BOOL ok = NO;
    run_on_main(^{
      NSView *content = ns_window.contentView;
      if (!content.wantsLayer) content.wantsLayer = YES;
      id<MTLDevice> device = MTLCreateSystemDefaultDevice();
      if (device == nil) return;
      child = [[NSView alloc] initWithFrame:content.bounds];
      layer = [CAMetalLayer layer];
      layer.device = device;
      layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
      layer.framebufferOnly = NO;
      child.layer = layer;
      child.wantsLayer = YES;
      child.autoresizingMask = NSViewWidthSizable | NSViewHeightSizable;
      [content addSubview:child];
      ok = (child.layer == layer && child.superview == content);
    });
    if (!ok) {
        if (child != nil) run_on_main(^{ [child removeFromSuperview]; });
        record_event("handoff_failed", 0x15e8ea0, "_GfxInit", "metal_layer_attach_failed");
        return false;
    }
    g_live_child = child;
    g_live_layer = layer;
    g_handoff_verified = true;
    record_event("handoff_ok", 0x15e8ea0, "_GfxInit", "layer_attached");
    return true;
}

// ---------------------------------------------------------------------------
// Replaced engine & SDL window entries
// ---------------------------------------------------------------------------

void *wrapper_sdl_create_window(const char *title, int x, int y, int w, int h, uint32_t flags) {
    if (g_primary_window != nullptr || g_init_succeeded) {
        stop_ex("guard_stop", 0x12cadf0, "_SDL_CreateWindow",
                "unexpected secondary SDL_CreateWindow call", __builtin_return_address(0));
    }
    if ((flags & kSdlWindowOpenGL) == 0) {
        stop_ex("guard_stop", 0x12cadf0, "_SDL_CreateWindow",
                "primary window missing expected OpenGL flag", __builtin_return_address(0));
    }
    auto original = reinterpret_cast<SdlCreateWindowFn>(
        const_cast<uint8_t *>(g_image) + kRvaSdlCreateWindowDefault);
    void *win = original(title, x, y, w, h, flags & ~kSdlWindowOpenGL);
    if (win == nullptr || g_sdl_get_window_flags == nullptr ||
        (g_sdl_get_window_flags(win) & kSdlWindowOpenGL) != 0) {
        stop_ex("guard_stop", 0x12cadf0, "_SDL_CreateWindow",
                "SDL window failed to clear OpenGL flag", __builtin_return_address(0));
    }
    g_primary_window = win;
    record_event("window_created", 0x12cadf0, "_SDL_CreateWindow", "opengl_flag_cleared");
    return win;
}

int wrapper_swap_interval(int) { return 0; }

int wrapper_settings(int, int, int count, void *settings) {
    (void)eu4_live_metal_settings_walk(count, settings);
    return 1;
}

void *wrapper_init(void *handle, uint8_t *success) {
    if (success != nullptr) *success = 0;
    if (g_init_succeeded) {
        stop_ex("guard_stop", 0x15e8ea0, "_GfxInit",
                "reentered _GfxInit after successful initialization",
                __builtin_return_address(0));
    }
    if (g_init.master != nullptr || g_adapter != nullptr) {
        eu4::re::gfx::gfx_init_teardown(master_slot(), &g_init);
        eu4_live_metal_shutdown(&g_adapter);
        detach_handoff();
    }
    g_init_attempted = true;
    eu4::re::gfx::GfxInitEnv env = {};
    void *master = eu4::re::gfx::gfx_init_begin(env);
    if (master == nullptr) {
        record_event("init_failed", 0x15e8ea0, "_GfxInit", "master allocation failed", "failed");
        return nullptr;
    }
    g_init.master = master;
    if (void *slot = master_slot()) std::memcpy(slot, &master, sizeof master);

    void *window = nullptr;
    if (handle != nullptr && g_sdl_get_window_from_id != nullptr && g_primary_window != nullptr) {
        uint32_t window_id = 0;
        std::memcpy(&window_id, handle, sizeof window_id);
        void *resolved = g_sdl_get_window_from_id(window_id);
        if (resolved == g_primary_window) window = resolved;
    }
    if (!attach_handoff(window)) {
        record_event("init_failed", 0x15e8ea0, "_GfxInit", "window handoff failed", "failed");
        return master;
    }
    char reason[256] = "";
    if (eu4_live_metal_adopt(g_live_layer, &g_adapter, reason, sizeof reason) != EU4_OK) {
        detach_handoff();
        record_event("init_failed", 0x15e8ea0, "_GfxInit", reason, "failed");
        return master;
    }
    env.ctx = g_adapter;
    env.window = window;
    if (g_sdl_get_window_size != nullptr) g_sdl_get_window_size(window, &env.width, &env.height);
    env.device = eu4_live_metal_device(g_adapter);
    env.max_texture_dimension = eu4_live_metal_max_texture(g_adapter);
    env.image = g_image;
    env.create_depth_state = adapter_create_depth;
    env.create_fallback = adapter_create_fallback;
    env.retire_fallback = adapter_retire_fallback;
    if (eu4::re::gfx::gfx_init_fill(master, handle, env, &g_init, reason, sizeof reason) != 0) {
        eu4_live_metal_shutdown(&g_adapter);
        detach_handoff();
        record_event("init_failed", 0x15e8ea0, "_GfxInit", reason, "failed");
        return master;
    }
    g_init_succeeded = true;
    if (success != nullptr) *success = 1;
    record_event("init_success", 0x15e8ea0, "_GfxInit", "", "initialized");
    return master;
}

void apply_state(void *handle, void *state, std::size_t slot_offset,
                 int (*apply)(void *, const void *, int), int force, uint64_t rva,
                 const char *symbol, const void *ret_addr) {
    void *master = nullptr;
    if (handle != nullptr) std::memcpy(&master, handle, sizeof master);
    if (!g_init_succeeded || master == nullptr || master != g_init.master) {
        stop_ex("guard_stop", rva, symbol, "invalid master or uninitialized context", ret_addr);
    }
    if (state == nullptr) std::memcpy(&state, reinterpret_cast<uint8_t *>(master) + slot_offset, sizeof state);
    if (apply(master, state, force) != 0) {
        stop_ex("guard_stop", rva, symbol, "unsupported engine state", ret_addr);
    }
}

int wrapper_set_blend(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitBlendSlotOffset,
                eu4::re::gfx::gfx_apply_blend, 0, 0x15ea0bf, "_GfxSetBlendState",
                __builtin_return_address(0));
    return 1;
}

int wrapper_set_depth(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitDepthSlotOffset,
                eu4::re::gfx::gfx_apply_depth, 0, 0x15ea261, "_GfxSetDepthStencilState",
                __builtin_return_address(0));
    return 1;
}

int wrapper_set_raster(void *handle, void *state) {
    apply_state(handle, state, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 0, 0x15ea35a, "_GfxSetRasterizerState",
                __builtin_return_address(0));
    return 1;
}

void wrapper_shutdown(void *master) {
    if (master != nullptr && master != g_init.master) {
        stop_ex("guard_stop", 0x15ea42c, "_GfxShutdown", "unexpected master at shutdown",
                __builtin_return_address(0));
    }
    g_shutdown_entered = true;
    g_init_succeeded = false;
    eu4::re::gfx::gfx_init_teardown(master_slot(), &g_init);
    eu4_live_metal_shutdown(&g_adapter);
    detach_handoff();
    g_primary_window = nullptr;
    g_shutdown_completed = true;
    record_event("shutdown_completed", 0x15ea42c, "_GfxShutdown", "", "shutdown");
}

int wrapper_reset(void *) { return 1; }

void wrapper_on_reset_master(void *master) {
    const void *ra = __builtin_return_address(0);
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitBlendSlotOffset,
                eu4::re::gfx::gfx_apply_blend, 1, 0x15ea49b, "_GfxOnResetMasterContext", ra);
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitDepthSlotOffset,
                eu4::re::gfx::gfx_apply_depth, 1, 0x15ea49b, "_GfxOnResetMasterContext", ra);
    apply_state(master, nullptr, eu4::re::gfx::kGfxInitRasterSlotOffset,
                eu4::re::gfx::gfx_apply_raster, 1, 0x15ea49b, "_GfxOnResetMasterContext", ra);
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
        stop_ex("gl_trap", 0, #name, "imported GL entry reached",                         \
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

// Single authoritative guard inventory generating both wrappers and site rows (S06).
#define EU4_GUARD_SITES(X)                                                                \
    X(guard_clear, 0x15ea552, "_GfxClear", 6, kPrologue6)                                 \
    X(guard_present, 0x15ea6cb, "_GfxPresent", 11, kPresent11)                            \
    X(guard_begin_scene, 0x15ea6df, "_GfxBeginScene", 6, kPrologue6)                      \
    X(guard_draw, 0x15ea789, "_GfxDraw", 6, kPrologue6)                                   \
    X(guard_draw_indexed, 0x15eaa77, "_GfxDrawIndexed", 6, kPrologue6)                    \
    X(guard_draw_indexed_instanced, 0x15eac9c, "_GfxDrawIndexedInstanced", 6, kPrologue6) \
    X(guard_draw_2d_lines, 0x15ead87, "_GfxDraw2dLines", 6, kPrologue6)                   \
    X(guard_create_shader, 0x15eae97, "_GfxCreateShader", 5, kPrologue5)                  \
    X(guard_add_vertex_shader, 0x15eafae, "_GfxAddVertexShader", 6, kPrologue6)           \
    X(guard_build_and_add_vertex, 0x15eb352, "_GfxBuildAndAddVertexShader", 6, kPrologue6) \
    X(guard_add_pixel_shader, 0x15eb425, "_GfxAddPixelShader", 6, kPrologue6)             \
    X(guard_build_and_add_pixel, 0x15eb7ae, "_GfxBuildAndAddPixelShader", 6, kPrologue6) \
    X(guard_link_shader, 0x15eb884, "_GfxLinkShader", 7, kLinkShader7)                    \
    X(guard_destroy_shader, 0x15ebb1c, "_GfxDestroyShader", 5, kDestroyShader5)           \
    X(guard_set_shader, 0x15ebbb0, "_GfxSetShader", 6, kPrologue6)                        \
    X(guard_create_vertex_buffer, 0x15ebcb3, "_GfxCreateVertexBuffer", 6, kPrologue6)     \
    X(guard_set_textures, 0x15ecbf2, "_GfxSetTextures", 6, kPrologue6)                    \
    X(guard_sdl_gl_load, 0x1359a60, "_SDL_GL_LoadLibrary_REAL", 6, kPrologue6Rbx)         \
    X(guard_sdl_gl_ctx, 0x135d970, "_SDL_GL_CreateContext_REAL", 6, kPrologue6R14)        \
    X(guard_sdl_gl_make_cur, 0x135cd80, "_SDL_GL_MakeCurrent_REAL", 6, kPrologue6)        \
    X(guard_sdl_gl_del_ctx, 0x135dc30, "_SDL_GL_DeleteContext_REAL", 6, kPrologue6Rbx)    \
    X(guard_sdl_gl_swap_iv, 0x135daf0, "_SDL_GL_SetSwapInterval_REAL", 6, kPrologue6Rbx)  \
    X(guard_sdl_gl_get_proc, 0x135cf70, "_SDL_GL_GetProcAddress_REAL", 7, kGetProcAddr7)  \
    X(guard_sdl_gl_swap_win, 0x135dba0, "_SDL_GL_SwapWindow_REAL", 6, kPrologue6Rbx)      \
    X(guard_nsgl_get_proc, 0x15d25a2, "_NSGLGetProcAddress", 6, kPrologue6Rbx)            \
    X(guard_glew_init, 0x15d2708, "_glewInit", 5, kPopRbp5)

const uint8_t kPrologue6[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x57};
const uint8_t kPrologue6Rbx[6] = {0x55, 0x48, 0x89, 0xe5, 0x53, 0x50};
const uint8_t kPrologue6R14[6] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56};
const uint8_t kPrologue5[5] = {0x55, 0x48, 0x89, 0xe5, 0x53};
const uint8_t kPopRbp5[5] = {0x55, 0x48, 0x89, 0xe5, 0x5d};
const uint8_t kLinkShader7[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xf7};
const uint8_t kGetProcAddr7[7] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x89, 0xfe};
const uint8_t kDestroyShader5[5] = {0x48, 0x85, 0xff, 0x74, 0x1c};
const uint8_t kPresent11[11] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0xbf, 0x78, 0x01, 0x00, 0x00};
const uint8_t kCreateWin11[11] = {0x55, 0x48, 0x89, 0xe5, 0x48, 0x8b, 0x05, 0x5d, 0x76, 0xaf, 0x00};
const uint8_t kSwapIntervalCall5[5] = {0xe8, 0x27, 0xef, 0xef, 0xff};

#define EU4_LIVE_GUARD(fn, rva, sym, len, pfx)                                            \
    __attribute__((noinline)) static void fn(void) {                                      \
        stop_ex("guard_stop", (rva), (sym), "unsupported engine/GL entry reached",        \
                __builtin_return_address(0));                                             \
    }
EU4_GUARD_SITES(EU4_LIVE_GUARD)
#undef EU4_LIVE_GUARD

#define FN_PTR(f) reinterpret_cast<void (*)(void)>(f)
#define EU4_GUARD_ROW(fn, rva, sym, len, pfx) {(rva), (sym), (len), (len), (pfx), 0, "guard", FN_PTR(fn)},
#define EU4_TRAP_ROW(name) {0, #name, 0, 0, nullptr, 0, "gl_trap", FN_PTR(trap_##name)},
const Eu4LiveSite g_sites[] = {
    {0x15ed388, "_GfxGetGraphicsSettings", 6, 6, kPrologue6, 0, "replacement", FN_PTR(wrapper_settings)},
    {0x15e8ea0, "_GfxInit", 6, 6, kPrologue6, 0, "replacement", FN_PTR(wrapper_init)},
    {0x15ea0bf, "_GfxSetBlendState", 6, 6, kPrologue6, 0, "replacement", FN_PTR(wrapper_set_blend)},
    {0x15ea261, "_GfxSetDepthStencilState", 6, 6, kPrologue6, 0, "replacement", FN_PTR(wrapper_set_depth)},
    {0x15ea35a, "_GfxSetRasterizerState", 6, 6, kPrologue6, 0, "replacement", FN_PTR(wrapper_set_raster)},
    {0x15ea42c, "_GfxShutdown", 5, 5, kPrologue5, 0, "replacement", FN_PTR(wrapper_shutdown)},
    {0x15ea46b, "_GfxReset", 5, 5, kPrologue5, 0, "replacement", FN_PTR(wrapper_reset)},
    {0x15ea49b, "_GfxOnResetMasterContext", 5, 5, kPrologue5, 0, "replacement", FN_PTR(wrapper_on_reset_master)},
    {0x12cadf0, "_SDL_CreateWindow", 11, 11, kCreateWin11, 0, "replacement", FN_PTR(wrapper_sdl_create_window)},
    {0x13cc1e4, "SDL_GL_SetSwapInterval callsite", 0, 5, kSwapIntervalCall5, 0x12cb110, "callsite", FN_PTR(wrapper_swap_interval)},
    EU4_GUARD_SITES(EU4_GUARD_ROW)
    EU4_GL_IMPORTS(EU4_TRAP_ROW)
};
#undef EU4_TRAP_ROW
#undef EU4_GUARD_ROW
#undef FN_PTR
constexpr int kSiteCount = (int)(sizeof g_sites / sizeof g_sites[0]);

// ---------------------------------------------------------------------------
// Patch transaction (preflight -> prepare -> commit -> restore)
// ---------------------------------------------------------------------------

size_t page_bytes() {
    long v = sysconf(_SC_PAGESIZE);
    return v > 0 ? (size_t)v : 4096u;
}

bool rel32_fits(const void *site, const void *dest) {
    int64_t rel = (int64_t)(intptr_t)dest - ((int64_t)(intptr_t)site + 5);
    return rel >= INT32_MIN && rel <= INT32_MAX;
}

void *allocate_near(const void *site) {
    static constexpr int64_t kOffsets[] = {0x01000000, -0x01000000, 0x04000000,
                                           -0x04000000, 0x10000000, -0x10000000,
                                           0x40000000, -0x40000000};
    size_t page = page_bytes();
    for (int64_t off : kOffsets) {
        int64_t cand = (int64_t)(intptr_t)site + off;
        if (cand <= 0) continue;
        void *hint = reinterpret_cast<void *>(cand & ~((int64_t)page - 1));
        void *map = mmap(hint, page, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
        if (map != MAP_FAILED && rel32_fits(site, map)) return map;
        if (map != MAP_FAILED) munmap(map, page);
    }
    return nullptr;
}

void encode_relay(void *relay, const void *target) {
    // jmpq *(%rip) — zero GPR, XMM, or RFLAGS clobber (safe for variadic + SysV ABI).
    uint8_t *b = reinterpret_cast<uint8_t *>(relay);
    b[0] = 0xff;
    b[1] = 0x25;
    std::memset(b + 2, 0, 4);
    std::memcpy(b + 6, &target, sizeof target);
}

bool encode_jump(const void *site, const void *dest, uint8_t opcode, int length, uint8_t *out) {
    if (!rel32_fits(site, dest) || length < 5 || length > 11) return false;
    int32_t rel = (int32_t)((int64_t)(intptr_t)dest - ((int64_t)(intptr_t)site + 5));
    out[0] = opcode;
    std::memcpy(out + 1, &rel, sizeof rel);
    for (int i = 5; i < length; i++) out[i] = 0x90;
    return true;
}

struct PatchSlot {
    const void *address;
    int length;
    uint8_t saved[11];
    uint8_t encoded[11];
    void *relay;
    vm_prot_t saved_prot;
    bool live;
};
PatchSlot g_slots[kSiteCountMax];
int g_slot_count = 0;

#if defined(__x86_64__)
constexpr vm_prot_t kPatchWriteProt =
    VM_PROT_READ | VM_PROT_WRITE | VM_PROT_EXECUTE | VM_PROT_COPY;
#else
constexpr vm_prot_t kPatchWriteProt = VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY;
#endif

bool protect_page(uintptr_t begin, vm_prot_t prot) {
    return mach_vm_protect(mach_task_self(), (mach_vm_address_t)begin,
                           (mach_vm_size_t)page_bytes(), false, prot) == KERN_SUCCESS;
}

bool query_page_prot(uintptr_t begin, vm_prot_t *out_prot) {
    mach_vm_address_t addr = (mach_vm_address_t)begin;
    mach_vm_size_t size = 0;
    vm_region_basic_info_data_64_t info = {};
    mach_msg_type_number_t count = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t obj = MACH_PORT_NULL;
    kern_return_t kr = mach_vm_region(mach_task_self(), &addr, &size, VM_REGION_BASIC_INFO_COUNT_64,
                                      reinterpret_cast<vm_region_info_t>(&info), &count, &obj);
    if (obj != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), obj);
    if (kr != KERN_SUCCESS || addr > (mach_vm_address_t)begin ||
        addr + size < (mach_vm_address_t)begin + page_bytes() ||
        (info.protection & VM_PROT_EXECUTE) == 0) {
        return false;
    }
    *out_prot = info.protection;
    return true;
}

void cleanup_relays() {
    for (int i = 0; i < g_slot_count; i++) {
        if (g_slots[i].relay != nullptr) {
            munmap(g_slots[i].relay, page_bytes());
            g_slots[i].relay = nullptr;
        }
    }
    g_slot_count = 0;
}

int tx_preflight(const uint8_t *base, size_t text_lo, size_t text_hi,
                 const Eu4LiveSite *sites, int count) {
    size_t page = page_bytes();
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        int len = s.length != 0 ? s.length : 5;
        if (s.length != 0 && (len < 5 || len > 11)) return i;
        if ((size_t)s.rva < text_lo || (size_t)s.rva + (size_t)len > text_hi) return i;
        const uint8_t *addr = base + s.rva;
        if (s.prefix == nullptr || std::memcmp(addr, s.prefix, s.prefix_len) != 0) return i;
        uintptr_t p_end = ((uintptr_t)addr & ~((uintptr_t)page - 1)) + page;
        if ((uintptr_t)addr + (uintptr_t)len > p_end) return i;
        for (int j = 0; j < i; j++) {
            if (sites[j].rva == 0) continue;
            uintptr_t o_beg = reinterpret_cast<uintptr_t>(base + sites[j].rva);
            uintptr_t o_end = o_beg + (sites[j].length != 0 ? sites[j].length : 5);
            if ((uintptr_t)addr < o_end && o_beg < (uintptr_t)addr + (uintptr_t)len) return i;
        }
        if (s.length == 0) {
            int32_t rel = 0;
            std::memcpy(&rel, addr + 1, sizeof rel);
            if (addr[0] != 0xe8 || (uint32_t)((int64_t)s.rva + 5 + rel) != s.callsite_target) return i;
        }
    }
    return -1;
}

void tx_restore() {
    size_t page = page_bytes();
    for (int i = g_slot_count - 1; i >= 0; i--) {
        if (!g_slots[i].live) continue;
        uintptr_t begin = reinterpret_cast<uintptr_t>(g_slots[i].address) & ~((uintptr_t)page - 1);
        if (!protect_page(begin, kPatchWriteProt)) _exit(2);
        std::memcpy(const_cast<void *>(g_slots[i].address), g_slots[i].saved, (size_t)g_slots[i].length);
        sys_icache_invalidate(const_cast<void *>(g_slots[i].address), (size_t)g_slots[i].length);
        g_slots[i].live = false;
        if (!protect_page(begin, g_slots[i].saved_prot)) _exit(2);
    }
    cleanup_relays();
}

bool tx_install(const uint8_t *base, const Eu4LiveSite *sites, int count, int fail_page) {
    if (g_slot_count != 0 || sites == nullptr || count < 1) return false;
    size_t page = page_bytes();
    for (int i = 0; i < count; i++) {
        const Eu4LiveSite &s = sites[i];
        if (s.rva == 0) continue;
        if (g_slot_count >= (int)kSiteCountMax) { cleanup_relays(); return false; }
        PatchSlot &slot = g_slots[g_slot_count++];
        slot = {};
        slot.address = base + s.rva;
        slot.length = s.length != 0 ? s.length : 5;
        uintptr_t p_beg = reinterpret_cast<uintptr_t>(slot.address) & ~((uintptr_t)page - 1);
        if (!query_page_prot(p_beg, &slot.saved_prot)) { cleanup_relays(); return false; }
        std::memcpy(slot.saved, slot.address, (size_t)slot.length);
        const void *dest = reinterpret_cast<const void *>(s.wrapper);
        if (!rel32_fits(slot.address, dest)) {
            slot.relay = allocate_near(slot.address);
            if (slot.relay == nullptr) { cleanup_relays(); return false; }
            encode_relay(slot.relay, dest);
            sys_icache_invalidate(slot.relay, 14);
            if (mprotect(slot.relay, page, PROT_READ | PROT_EXEC) != 0) { cleanup_relays(); return false; }
            dest = slot.relay;
        }
        if (!encode_jump(slot.address, dest, s.length != 0 ? 0xe9 : 0xe8, slot.length, slot.encoded)) {
            cleanup_relays();
            return false;
        }
    }
    uintptr_t pages[kSiteCountMax];
    vm_prot_t prots[kSiteCountMax];
    int page_of[kSiteCountMax];
    int page_count = 0;
    for (int i = 0; i < g_slot_count; i++) {
        uintptr_t beg = reinterpret_cast<uintptr_t>(g_slots[i].address) & ~((uintptr_t)page - 1);
        int found = -1;
        for (int p = 0; p < page_count; p++) if (pages[p] == beg) { found = p; break; }
        if (found < 0) { pages[page_count] = beg; prots[page_count] = g_slots[i].saved_prot; found = page_count++; }
        page_of[i] = found;
    }
    for (int p = 0; p < page_count; p++) {
        if (p == fail_page || !protect_page(pages[p], kPatchWriteProt)) { tx_restore(); return false; }
        for (int i = 0; i < g_slot_count; i++) {
            if (page_of[i] != p) continue;
            std::memcpy(const_cast<void *>(g_slots[i].address), g_slots[i].encoded, (size_t)g_slots[i].length);
            sys_icache_invalidate(const_cast<void *>(g_slots[i].address), (size_t)g_slots[i].length);
            g_slots[i].live = true;
        }
        if (!protect_page(pages[p], prots[p])) { tx_restore(); return false; }
    }
    return true;
}

// ---------------------------------------------------------------------------
// Configuration (NSJSONSerialization) & shared Mach-O / process identity
// ---------------------------------------------------------------------------

bool load_request(const char *path) {
    g_request = {};
    @autoreleasepool {
        NSData *data = [NSData dataWithContentsOfFile:@(path)];
        if (data == nil || !eu4_sha256_bytes(data.bytes, data.length, g_request.request_sha256)) {
            return false;
        }
        id obj = [NSJSONSerialization JSONObjectWithData:data options:0 error:nil];
        if (![obj isKindOfClass:NSDictionary.class]) return false;
        NSDictionary *dict = obj;
        if (dict.count != 4) return false;
        NSString *schema = eu4_io_string(dict, @"schema");
        NSString *report = eu4_io_string(dict, @"report_path");
        NSString *exe = eu4_io_string(dict, @"executable_sha256");
        NSString *lib = eu4_io_string(dict, @"library_sha256");
        if (![schema isEqualToString:@"eu4-metal-live/v1"] || report.length == 0 ||
            report.length >= sizeof g_request.report_path ||
            !eu4_is_sha256_string(exe) || !eu4_is_sha256_string(lib)) {
            return false;
        }
        std::snprintf(g_request.report_path, sizeof g_request.report_path, "%s", report.UTF8String);
        std::snprintf(g_request.executable_sha256, sizeof g_request.executable_sha256, "%s", exe.UTF8String);
        std::snprintf(g_request.library_sha256, sizeof g_request.library_sha256, "%s", lib.UTF8String);
        g_request.valid = true;
        return true;
    }
}

bool verify_pinned_macho() {
    if (!g_identity.image_matched || g_identity.image_base == 0) return false;
    const char *base = std::strrchr(g_identity.executable, '/');
    base = base != nullptr ? base + 1 : g_identity.executable;
    if (std::strcmp(base, "eu4") != 0) return false;
    const auto *header = reinterpret_cast<const struct mach_header_64 *>(g_identity.image_base);
    if (header->magic != MH_MAGIC_64 || header->filetype != MH_EXECUTE ||
        header->cputype != CPU_TYPE_X86_64) {
        return false;
    }
    bool uuid_ok = false, text_ok = false;
    const uint8_t *cursor = reinterpret_cast<const uint8_t *>(header + 1);
    const uint8_t *end = cursor + header->sizeofcmds;
    for (uint32_t i = 0; i < header->ncmds && cursor + sizeof(load_command) <= end; i++) {
        const auto *cmd = reinterpret_cast<const load_command *>(cursor);
        if (cmd->cmdsize < sizeof(load_command) || cursor + cmd->cmdsize > end) return false;
        if (cmd->cmd == LC_UUID && cmd->cmdsize >= sizeof(uuid_command)) {
            uuid_ok = std::memcmp(reinterpret_cast<const uuid_command *>(cursor)->uuid,
                                  kPinnedUuid, sizeof kPinnedUuid) == 0;
        } else if (cmd->cmd == LC_SEGMENT_64 && cmd->cmdsize >= sizeof(segment_command_64)) {
            const auto *seg = reinterpret_cast<const segment_command_64 *>(cursor);
            if (std::strncmp(seg->segname, "__TEXT", sizeof seg->segname) == 0 &&
                seg->vmaddr == 0x100000000ULL && seg->fileoff == 0 &&
                (seg->initprot & (VM_PROT_READ | VM_PROT_EXECUTE)) == (VM_PROT_READ | VM_PROT_EXECUTE) &&
                cmd->cmdsize >= sizeof(*seg) + seg->nsects * sizeof(section_64)) {
                const auto *sects = reinterpret_cast<const section_64 *>(seg + 1);
                for (uint32_t s = 0; s < seg->nsects; s++) {
                    if (std::strncmp(sects[s].sectname, "__text", sizeof sects[s].sectname) == 0 &&
                        sects[s].addr >= seg->vmaddr &&
                        sects[s].addr + sects[s].size <= seg->vmaddr + seg->vmsize) {
                        g_text_start = (size_t)(sects[s].addr - seg->vmaddr);
                        g_text_end = g_text_start + (size_t)sects[s].size;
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

__attribute__((noreturn)) void fail_request(const char *kind, uint32_t rva, const char *reason) {
    if (g_request.valid && g_request.report_path[0] != '\0') {
        pthread_mutex_lock(&g_report_lock);
        std::snprintf(g_boundary_kind, sizeof g_boundary_kind, "%s", kind);
        std::snprintf(g_boundary, sizeof g_boundary, "eu4_metal_live");
        pthread_mutex_unlock(&g_report_lock);
        record_event(kind, rva, "eu4_metal_live", reason, "failed");
    }
    std::fprintf(stderr, "eu4_metal_live: %s\n", reason);
    _exit(1);
}

}  // namespace

__attribute__((constructor)) static void eu4_live_constructor(void) {
    const char *config_path = std::getenv("EU4_METAL_LIVE_CONFIG");
    if (config_path == nullptr) return;
    if (!load_request(config_path)) {
        std::fprintf(stderr, "eu4_metal_live: invalid live request at %s\n", config_path);
        _exit(1);
    }
    const char *id_reason = nullptr;
    if (!eu4_collect_process_identity((const void *)&eu4_live_sites, &g_identity, &id_reason)) {
        fail_request("shim_failed", 0, id_reason ? id_reason : "process identity unavailable");
    }
    if (std::strcmp(g_identity.executable_sha256, g_request.executable_sha256) != 0) {
        fail_request("shim_failed", 0, "executable_identity_mismatch");
    }
    if (std::strcmp(g_identity.library_sha256, g_request.library_sha256) != 0) {
        fail_request("shim_failed", 0, "library_identity_mismatch");
    }
    if (!verify_pinned_macho()) {
        fail_request("shim_failed", 0, "loaded image failed pinned EU4 UUID or __text check");
    }
    g_image = reinterpret_cast<const uint8_t *>(g_identity.image_base);
    if (!resolve_sdl()) fail_request("shim_failed", 0, "SDL window-info symbols unavailable");
    int failed = tx_preflight(g_image, g_text_start, g_text_end, g_sites, kSiteCount);
    if (failed >= 0) {
        char msg[256];
        std::snprintf(msg, sizeof msg, "preflight failed: %s @ 0x%x",
                      g_sites[failed].symbol, g_sites[failed].rva);
        fail_request("patch_failed", g_sites[failed].rva, msg);
    }
    if (!tx_install(g_image, g_sites, kSiteCount, -1)) {
        fail_request("patch_failed", 0, "patch transaction install failed (restored)");
    }
    record_event("shim_installed", 0, "eu4_metal_live", "patches_active", "installed");
}

const Eu4LiveSite *eu4_live_sites(int *count) {
    if (count != nullptr) *count = kSiteCount;
    return g_sites;
}

void eu4_live_test_set_stop_terminate(void (*terminate)(void)) { g_stop_terminate = terminate; }

void eu4_live_test_set_report_path(const char *path) {
    pthread_mutex_lock(&g_report_lock);
    const char *id_reason = nullptr;
    if (g_identity.executable_sha256[0] == '\0') {
        (void)eu4_collect_process_identity((const void *)&eu4_live_sites, &g_identity, &id_reason);
    }
    std::snprintf(g_request.report_path, sizeof g_request.report_path, "%s", path ? path : "");
    std::snprintf(g_request.request_sha256, sizeof g_request.request_sha256, "%064d", 0);
    g_request.valid = (path != nullptr && path[0] != '\0');
    pthread_mutex_unlock(&g_report_lock);
}

void eu4_live_test_reset_stop_state(void) {
    pthread_mutex_lock(&g_report_lock);
    g_status[0] = g_boundary_kind[0] = g_boundary[0] = '\0';
    g_boundary_rva[0] = g_caller_rva[0] = '\0';
    g_init_attempted = g_init_succeeded = g_handoff_verified = false;
    g_shutdown_entered = g_shutdown_completed = false;
    g_gl_trap_count = g_pre_init_guard_count = 0;
    g_events = nil;
    pthread_mutex_unlock(&g_report_lock);
    g_stopping.store(false);
}

int eu4_live_test_patch_transaction(const uint8_t *image_base, size_t text_start,
                                    size_t text_end, const Eu4LiveSite *sites, int count,
                                    int fail_commit_page, int *restored_out) {
    if (restored_out != nullptr) *restored_out = 0;
    if (tx_preflight(image_base, text_start, text_end, sites, count) >= 0) return -1;
    if (!tx_install(image_base, sites, count, fail_commit_page)) {
        if (restored_out != nullptr) *restored_out = 1;
        return -2;
    }
    return 0;
}

void eu4_live_test_patch_restore(void) { tx_restore(); }
void eu4_live_encode_relay_bytes(uint8_t out[14], const void *target) { encode_relay(out, target); }

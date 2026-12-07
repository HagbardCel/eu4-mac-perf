// E.3a host controls for the bounded exclusive-Metal live integration
// (docs/plans/stage-e3-exclusive-live-metal-integration.md §2.1-§2.2).
//
// One process, self-verifying: each control prints PASS/FAIL and the process
// exits nonzero when any control fails. tests/test_live.py drives it. The
// controls exercise the same shim, live adapter and pure-C++ init seam that
// the x86-64 live dylib target compiles; they never launch EU4 and never
// touch protected evidence.
//
// Controls:
//   site_table        the complete installed site table, structurally valid
//   nil_layer         adopt refuses a nil child-view layer
//   adopt_shutdown    adopt succeeds over a real CAMetalLayer; report starts
//                     empty; shutdown releases the adapter
//   fallback_reserve  the registry reserves the fallback slot before any
//                     backend allocation and refuses a second live fallback
//   fill_postconds    a successful fill installs primitive, window, size,
//                     source, the three default-state headers with canonical
//                     snapshots, the fallback header and the capability span
//   cleanup_once      every partial-init failure path releases each installed
//                     header exactly once (balanced engine allocator)
//   depth_record_b1   the default depth-stencil writer reproduces the B1
//                     record documented in metal-init-interface.md
//   settings_walk     the _GfxGetGraphicsSettings probe doubles the threshold,
//                     writes support bits against the device and the scalars
//   guards            every guard and GL trap stops with a matching report

#include <csetjmp>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>

#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <unistd.h>

#include "engine/gfx_init_metal.hpp"
#include "live/eu4_metal_live.h"
#include "live/metal_live_adapter.h"

using eu4::re::gfx::GfxInitMetalServices;
using eu4::re::gfx::GfxInitMetalState;

namespace {

int g_checks = 0;
int g_failures = 0;

void check(bool condition, const char *control, const char *what) {
    ++g_checks;
    if (!condition) {
        ++g_failures;
        std::fprintf(stderr, "FAIL %s: %s\n", control, what);
    }
}

void pass(const char *control) {
    std::printf("PASS %s\n", control);
}

// The engine allocator stand-in: tracks live blocks so a control can prove
// every installed header is released exactly once.
struct TrackedAllocator {
    int allocated = 0;
    int deallocated = 0;
    int live() const { return allocated - deallocated; }
    static TrackedAllocator *g_tracker;
};
TrackedAllocator *TrackedAllocator::g_tracker = nullptr;

void *tracked_allocate(std::size_t bytes) {
    void *block = std::malloc(bytes);
    if (block != nullptr) {
        ++TrackedAllocator::g_tracker->allocated;
    }
    return block;
}

void tracked_deallocate(void *block) {
    if (block != nullptr) {
        ++TrackedAllocator::g_tracker->deallocated;
    }
    std::free(block);
}

// The adapter under test, referenced by captureless service stand-ins.
Eu4LiveMetalAdapter *g_adapter = nullptr;

void *stand_in_resolve_window(std::uint32_t) {
    return reinterpret_cast<void *>(0x1234);
}

void stand_in_query_window_size(void *, int *width, int *height) {
    *width = 1728;
    *height = 1117;
}

void *stand_in_depth_refused(void *, const std::uint8_t[0x28]) {
    return nullptr;
}

int stand_in_fallback_refused(const void *, std::uint32_t *) {
    return -1;
}

// The GetDefault* description writers: the host-control stand-ins the
// services contract admits (the in-image writers need the game image base).
void *stand_in_write_blend(void *description) {
    eu4::re::gfx::gfx_write_default_blend(static_cast<std::uint8_t *>(description));
    return description;
}

void *stand_in_write_depth(void *description) {
    eu4::re::gfx::gfx_write_default_depth_stencil(
        static_cast<std::uint8_t *>(description));
    return description;
}

void *stand_in_write_raster(void *description) {
    eu4::re::gfx::gfx_write_default_raster(static_cast<std::uint8_t *>(description));
    return description;
}

void *adapter_create_depth_state(void *device, const std::uint8_t description[0x28]) {
    (void)device;
    return eu4_live_metal_create_depth_state(g_adapter, description);
}

int adapter_create_fallback(const void *engine_header, std::uint32_t *texture_index) {
    char reason[128];
    return eu4_live_metal_create_fallback(g_adapter, engine_header, texture_index,
                                          reason, sizeof reason);
}

std::uint32_t adapter_max_texture(void *) {
    return eu4_live_metal_max_texture(g_adapter);
}

GfxInitMetalServices real_service_base(TrackedAllocator *tracker) {
    GfxInitMetalServices services{};
    services.write_blend = stand_in_write_blend;
    services.write_depth = stand_in_write_depth;
    services.write_raster = stand_in_write_raster;
    services.resolve_window = stand_in_resolve_window;
    services.query_window_size = stand_in_query_window_size;
    services.create_depth_state = adapter_create_depth_state;
    services.create_fallback = adapter_create_fallback;
    services.max_texture_dimension = adapter_max_texture;
    services.allocate = tracked_allocate;
    services.deallocate = tracked_deallocate;
    services.device = eu4_live_metal_device(g_adapter);
    (void)tracker;
    return services;
}

// The caller-owned handle struct: window id at +0, source word at +0x18.
void build_handle(std::uint8_t handle[0x20], std::uint32_t window_id,
                  std::uint32_t source) {
    std::memset(handle, 0, 0x20);
    std::memcpy(handle, &window_id, sizeof window_id);
    std::memcpy(handle + 0x18, &source, sizeof source);
}

std::uint32_t read_u32(const void *base, std::size_t offset) {
    std::uint32_t value = 0;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof value);
    return value;
}

std::int32_t read_i32(const void *base, std::size_t offset) {
    std::int32_t value = 0;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof value);
    return value;
}

void *read_ptr(const void *base, std::size_t offset) {
    void *value = nullptr;
    std::memcpy(&value, static_cast<const std::uint8_t *>(base) + offset, sizeof value);
    return value;
}

CAMetalLayer *make_layer() {
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.device = MTLCreateSystemDefaultDevice();
    return layer;
}

bool adopt(Eu4LiveMetalAdapter **out, const char *control) {
    char reason[256];
    Eu4Status status = eu4_live_metal_adopt(make_layer(), nullptr, out, reason,
                                            sizeof reason);
    bool ok = status == EU4_OK && out != nullptr && *out != nullptr;
    check(ok, control, ok ? "adopt" : reason);
    g_adapter = ok ? *out : nullptr;
    return ok;
}

// ---------------------------------------------------------------------------

void control_site_table() {
    const char *control = "site_table";
    const int baseline = g_failures;
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    check(sites != nullptr && count > 0, control, "site table is empty");
    int replacements = 0, callsites = 0, guards = 0, traps = 0;
    bool have_vertex_buffer_guard = false;
    bool have_swap_window_guard = false;
    bool have_create_window_callsite = false;
    for (int i = 0; i < count; ++i) {
        const Eu4LiveSite &site = sites[i];
        check(site.kind != nullptr && site.wrapper != nullptr, control,
              "site lacks a kind or wrapper");
        if (site.rva == 0x13cc1d7u) {
            have_create_window_callsite = true;
        }
        const std::string kind = site.kind != nullptr ? site.kind : "";
        if (kind == "replacement") {
            ++replacements;
            check(site.length >= 5 && site.length <= 11 &&
                      site.prefix_len == site.length && site.prefix != nullptr &&
                      site.callsite_target == 0,
                  control, "replacement window is not an audited 5-11 byte entry");
        } else if (kind == "callsite") {
            ++callsites;
            check(site.length == 0 && site.prefix_len == 5 &&
                      site.prefix != nullptr && site.callsite_target != 0,
                  control, "callsite is missing its rel32 destination");
        } else if (kind == "guard") {
            ++guards;
            check(site.length >= 5 && site.length <= 11 &&
                      site.prefix_len == site.length && site.prefix != nullptr,
                  control, "guard window is not an audited entry");
            if (std::strcmp(site.symbol, "_GfxCreateVertexBuffer") == 0) {
                have_vertex_buffer_guard = true;
            }
            if (std::strcmp(site.symbol, "SDL_GL_SwapWindow") == 0) {
                have_swap_window_guard = true;
            }
        } else if (kind == "gl_trap") {
            ++traps;
            check(site.rva == 0 && site.symbol != nullptr && site.symbol[0] != '\0',
                  control, "GL trap row is malformed");
        } else {
            check(false, control, "unknown site kind");
        }
    }
    check(replacements == 8, control, "expected the eight complete entry replacements");
    check(callsites == 1, control,
          "expected the audited swap-interval callsite; the SDL_CreateWindow "
          "callsite belongs to the operator placement procedure");
    check(!have_create_window_callsite, control,
          "the shim must not claim the placement-owned SDL_CreateWindow callsite");
    check(guards >= 18, control, "expected the consequential-entry guard set");
    check(traps == 44, control, "expected the 44 imported-GL traps");
    check(have_vertex_buffer_guard, control,
          "_GfxCreateVertexBuffer must carry a dispatch-classified guard");
    check(have_swap_window_guard, control,
          "the frontend window swap must carry a guard");
    if (g_failures == baseline) pass(control);
}

void control_nil_layer() {
    const char *control = "nil_layer";
    const int baseline = g_failures;
    Eu4LiveMetalAdapter *adapter = reinterpret_cast<Eu4LiveMetalAdapter *>(1);
    char reason[256];
    Eu4Status status = eu4_live_metal_adopt(nil, nullptr, &adapter, reason,
                                            sizeof reason);
    check(status == EU4_INVALID_INPUT, control, "nil layer must refuse init");
    check(adapter == nullptr, control, "refusal must not produce an adapter");
    check(reason[0] != '\0', control, "refusal must explain itself");
    if (g_failures == baseline) pass(control);
}

void control_adopt_shutdown() {
    const char *control = "adopt_shutdown";
    const int baseline = g_failures;
    if (!adopt(&g_adapter, control)) {
        return;
    }
    Eu4LiveMetalReport report;
    eu4_live_metal_get_report(g_adapter, &report);
    check(report.last_presented_time < 0, control,
          "nothing has been presented before any frame");
    check(report.ops_executed == 0 && report.frames_committed == 0 &&
              report.frames_gpu_completed == 0 && report.frames_presented == 0,
          control, "the report must start empty");
    check(!report.stopped_on_unsupported && !report.terminal_failure, control,
          "a clean adopt must not report a stop or failure");
    eu4_live_metal_shutdown(g_adapter);
    g_adapter = nullptr;
    if (g_failures == baseline) pass(control);
}

void control_fallback_reserve() {
    const char *control = "fallback_reserve";
    const int baseline = g_failures;
    if (!adopt(&g_adapter, control)) {
        return;
    }
    std::uint8_t first_header[0x44] = {};
    std::uint32_t index = 0xFFFFFFFFu;
    char reason[128];
    int status = eu4_live_metal_create_fallback(g_adapter, first_header, &index,
                                               reason, sizeof reason);
    check(status == 0, control, reason);
    check(index != 0xFFFFFFFFu, control, "the first fallback must reserve a slot");
    std::uint32_t second = 0xFFFFFFFFu;
    char second_reason[128];
    // The registry refuses a duplicate engine pointer: the same header may
    // not reserve a second live fallback slot.
    int second_status = eu4_live_metal_create_fallback(
        g_adapter, first_header, &second, second_reason, sizeof second_reason);
    check(second_status != 0, control,
          "a second live fallback must be refused while one is reserved");
    check(second == 0xFFFFFFFFu, control,
          "the refused fallback must not reserve a slot");
    eu4_live_metal_shutdown(g_adapter);
    g_adapter = nullptr;
    if (g_failures == baseline) pass(control);
}

void control_fill_postconditions() {
    const char *control = "fill_postconditions";
    const int baseline = g_failures;
    if (!adopt(&g_adapter, control)) {
        return;
    }
    TrackedAllocator tracker;
    TrackedAllocator::g_tracker = &tracker;
    GfxInitMetalServices services = real_service_base(&tracker);
    std::uint8_t handle[0x20];
    build_handle(handle, 1, 2);
    void *master = eu4::re::gfx::gfx_init_begin(services);
    check(master != nullptr, control, "the engine allocator refused the master");
    if (master == nullptr) {
        eu4_live_metal_shutdown(g_adapter);
        g_adapter = nullptr;
        return;
    }
    check(reinterpret_cast<std::uint64_t>(read_ptr(master, 0)) ==
              reinterpret_cast<std::uint64_t>(master),
          control, "the master must carry its own self-pointer");
    GfxInitMetalState state;
    char reason[256];
    int status = eu4::re::gfx::gfx_init_fill(master, handle, services, &state,
                                             reason, sizeof reason);
    check(status == 0, control, reason);
    if (status != 0) {
        eu4::re::gfx::gfx_init_rollback(&state);
        services.deallocate(master);
        eu4_live_metal_shutdown(g_adapter);
        g_adapter = nullptr;
        TrackedAllocator::g_tracker = nullptr;
        return;
    }
    // The caller owns the master-context link and the success flag (the
    // live shim does the same after a successful fill).
    state.master = master;
    state.succeeded = true;
    check(read_u32(master, eu4::re::gfx::kGfxInitPrimitiveOffset) == 4, control,
          "primitive kind must be installed");
    check(read_i32(master, eu4::re::gfx::kGfxInitWindowSizeOffset) == 1728 &&
              read_i32(master, eu4::re::gfx::kGfxInitWindowSizeOffset + 4) == 1117,
          control, "the window size must be installed");
    check(read_u32(master, eu4::re::gfx::kGfxInitSourceOffset) == 2, control,
          "the source word must be installed");
    check(read_ptr(master, eu4::re::gfx::kGfxInitWindowOffset) ==
              reinterpret_cast<void *>(0x1234),
          control, "the resolved window must be installed");
    check(read_ptr(master, eu4::re::gfx::kGfxInitBlendSlotOffset) ==
              state.blend_header &&
              state.blend_header != nullptr,
          control, "the blend header must be installed in its slot");
    check(read_ptr(master, eu4::re::gfx::kGfxInitDepthSlotOffset) ==
              state.depth_header &&
              state.depth_header != nullptr,
          control, "the depth-stencil header must be installed in its slot");
    check(read_ptr(master, eu4::re::gfx::kGfxInitRasterSlotOffset) ==
              state.raster_header &&
              state.raster_header != nullptr,
          control, "the rasterizer header must be installed in its slot");
    check(read_ptr(master, eu4::re::gfx::kGfxInitFallbackSlotOffset) ==
              state.fallback_header &&
              state.fallback_header != nullptr,
          control, "the fallback header must be installed in its slot");
    // The canonical default snapshots: re-applying the same installed state
    // without force must succeed (the applied snapshot equals the canonical
    // default) - no byte duplication of the snapshot contents here.
    check(eu4::re::gfx::gfx_apply_blend(master, state.blend_header, 0) == 0 &&
              eu4::re::gfx::gfx_apply_depth(master, state.depth_header, 0) == 0 &&
              eu4::re::gfx::gfx_apply_raster(master, state.raster_header, 0) == 0,
          control, "the default snapshots must be the canonical ones");
    check(read_u32(state.fallback_header,
                   eu4::re::gfx::kGfxInitFallbackHeaderImageOffset) == 4 &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 4) == 4 &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 8) == 0xb &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 0xc) == 4 &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 0x10) == 4 &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 0x14) == 4 &&
              read_u32(state.fallback_header,
                       eu4::re::gfx::kGfxInitFallbackHeaderImageOffset + 0x18) == 1,
          control, "the fallback image record must be the audited 4x4 all-ones");
    check(read_u32(master, eu4::re::gfx::kGfxInitCapsOffset) == 16384, control,
          "the capability span must record the maximum texture dimension");
    void *slot = master;
    eu4::re::gfx::gfx_init_teardown(&slot, &state);
    check(slot == nullptr, control, "teardown must clear the master-context slot");
    check(tracker.live() == 0 && tracker.allocated == tracker.deallocated,
          control, "teardown must release every block exactly once");
    eu4_live_metal_shutdown(g_adapter);
    g_adapter = nullptr;
    TrackedAllocator::g_tracker = nullptr;
    if (g_failures == baseline) pass(control);
}

void control_cleanup_once() {
    const char *control = "cleanup_once";
    const int baseline = g_failures;
    if (!adopt(&g_adapter, control)) {
        return;
    }
    struct FailureCase {
        const char *name;
        void *(*create_depth_state)(void *, const std::uint8_t[0x28]);
        int (*create_fallback)(const void *, std::uint32_t *);
    } cases[] = {
        {"depth refused", stand_in_depth_refused, adapter_create_fallback},
        {"fallback refused", adapter_create_depth_state, stand_in_fallback_refused},
    };
    for (const FailureCase &failure : cases) {
        TrackedAllocator tracker;
        TrackedAllocator::g_tracker = &tracker;
        GfxInitMetalServices services = real_service_base(&tracker);
        services.create_depth_state = failure.create_depth_state;
        services.create_fallback = failure.create_fallback;
        std::uint8_t handle[0x20];
        build_handle(handle, 1, 2);
        void *master = eu4::re::gfx::gfx_init_begin(services);
        check(master != nullptr, control, "the engine allocator refused the master");
        GfxInitMetalState state;
        char reason[256];
        int status = eu4::re::gfx::gfx_init_fill(master, handle, services, &state,
                                                 reason, sizeof reason);
        check(status != 0 && !state.succeeded, control,
              "the failure path must not succeed");
        check(state.blend_header == nullptr && state.depth_header == nullptr &&
                  state.raster_header == nullptr && state.fallback_header == nullptr,
              control, "rollback must own every installed header");
        services.deallocate(master);
        check(tracker.live() == 0 && tracker.allocated == tracker.deallocated,
              control, "each installed header must be released exactly once");
        TrackedAllocator::g_tracker = nullptr;
    }
    eu4_live_metal_shutdown(g_adapter);
    g_adapter = nullptr;
    if (g_failures == baseline) pass(control);
}

void control_depth_record_b1() {
    const char *control = "depth_record_b1";
    const int baseline = g_failures;
    std::uint8_t description[0x28];
    std::memset(description, 0xEE, sizeof description);
    eu4::re::gfx::gfx_write_default_depth_stencil(description);
    // B1 (metal-init-interface.md): test on, write on, less-equal, stencil
    // Always/Keep, all-ones masks; byte 0xc stays in the CPU record.
    check(description[0] == 1, control, "test must be on");
    check(read_u32(description, 4) == 1, control, "the write-enable word must be 1");
    check(read_u32(description, 8) == 3, control, "compare ordinal must be less-equal");
    check(description[0xc] == 0, control, "byte 0xc stays in the CPU record");
    check(read_u32(description, 0x10) == 0xffffffffu &&
              read_u32(description, 0x14) == 0xffffffffu,
          control, "masks must be all-ones");
    check(read_u32(description, 0x18) == 0 && read_u32(description, 0x1c) == 0,
          control, "stencil faces must be Always/Keep");
    check(read_u32(description, 0x20) == 0 && read_u32(description, 0x24) == 7,
          control, "the stencil operation word must be Always/Keep");
    // The live adapter accepts exactly this description.
    if (adopt(&g_adapter, control)) {
        check(eu4_live_metal_create_depth_state(g_adapter, description) != nullptr,
              control, "the adapter must accept the B1 description");
        eu4_live_metal_shutdown(g_adapter);
        g_adapter = nullptr;
    }
    if (g_failures == baseline) pass(control);
}

void control_settings_walk() {
    const char *control = "settings_walk";
    const int baseline = g_failures;
    const int count = 5;
    const std::uint32_t samples[5] = {1, 2, 4, 8, 100};
    std::uint8_t buffer[0x40 + 5 * 12] = {};
    std::uint8_t *array = buffer + 0x40;
    for (int i = 0; i < count; ++i) {
        std::memcpy(array + i * 12, &samples[i], sizeof samples[i]);
        array[i * 12 + 4] = 0xEE;  // the support byte the probe overwrites
    }
    std::memcpy(buffer + 8, &array, sizeof array);
    int status = eu4_live_metal_settings_walk(count, buffer);
    check(status == 0, control, "the probe must succeed");
    id<MTLDevice> device = MTLCreateSystemDefaultDevice();
    // Threshold doubling from 2: sample 1 stays unsupported; 2/4/8 reach the
    // matching threshold; 100 stops at 128 and is unsupported.
    const int expected_supported[5] = {
        0,
        device != nil ? [device supportsTextureSampleCount:2] ? 1 : 0 : 0,
        device != nil ? [device supportsTextureSampleCount:4] ? 1 : 0 : 0,
        device != nil ? [device supportsTextureSampleCount:8] ? 1 : 0 : 0,
        0,
    };
    for (int i = 0; i < count; ++i) {
        check(array[i * 12 + 4] == (std::uint8_t)expected_supported[i], control,
              "the support bit must follow the doubled threshold and device");
    }
    check(buffer[0x10] == 1, control, "the byte flag must be set");
    check(read_u32(buffer, 0x14) == 0, control, "anisotropy must stay zero");
    std::uint64_t span = 0;
    std::memcpy(&span, buffer + 0x18, sizeof span);
    check(span == 0x30000000300ULL, control, "the capability span must be installed");
    check(read_u32(buffer, 0x20) == 0x400, control, "the constant must be installed");
    if (g_failures == baseline) pass(control);
}

std::jmp_buf g_stop_jmp;
int g_stop_caught = 0;

void stop_terminate_hook() {
    g_stop_caught = 1;
    longjmp(g_stop_jmp, 1);
}

void control_guards() {
    const char *control = "guards";
    const int baseline = g_failures;
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    char report_path[] = "/tmp/eu4-live-host-report-XXXXXX";
    int fd = mkstemp(report_path);
    if (fd < 0) {
        check(false, control, "cannot create a report path");
        return;
    }
    close(fd);
    int exercised = 0;
    for (int i = 0; i < count; ++i) {
        const Eu4LiveSite &site = sites[i];
        const std::string kind = site.kind != nullptr ? site.kind : "";
        if (kind != "guard" && kind != "gl_trap") {
            continue;
        }
        ++exercised;
        eu4_live_test_reset_stop_state();
        eu4_live_test_set_report_path(report_path);
        eu4_live_test_set_stop_terminate(stop_terminate_hook);
        g_stop_caught = 0;
        if (setjmp(g_stop_jmp) == 0) {
            site.wrapper();
            check(false, control, "the guard did not stop");
            continue;
        }
        check(g_stop_caught == 1, control, "the stop hook was not reached");
        // The milestone report must name the fired guard and its row.
        std::FILE *file = std::fopen(report_path, "rb");
        check(file != nullptr, control, "no report was written");
        if (file == nullptr) {
            continue;
        }
        std::fseek(file, 0, SEEK_END);
        long size = std::ftell(file);
        std::fseek(file, 0, SEEK_SET);
        std::string report(size, '\0');
        std::fread(&report[0], 1, (size_t)size, file);
        std::fclose(file);
        check(report.find("\"status\":\"stopped\"") != std::string::npos, control,
              "the report must record the stop");
        char needle[128];
        std::snprintf(needle, sizeof needle, "\"kind\":\"%s\"",
                      kind == "guard" ? "guard_stop" : "gl_trap");
        check(report.find(needle) != std::string::npos, control,
              "the report event kind must match the site kind");
        std::snprintf(needle, sizeof needle, "\"symbol\":\"%s\"", site.symbol);
        check(report.find(needle) != std::string::npos, control,
              "the report event must name the fired entry");
        std::snprintf(needle, sizeof needle, "\"rva\":%llu",
                      (unsigned long long)site.rva);
        check(report.find(needle) != std::string::npos, control,
              "the report event must carry the row RVA");
        check(report.find("\"stopped_on_unsupported\":true") != std::string::npos,
              control, "the report must flag the unsupported stop");
        eu4_live_test_set_stop_terminate(nullptr);
    }
    std::remove(report_path);
    check(exercised >= 62, control, "expected the guard and trap set");
    if (g_failures == baseline) pass(control);
}

}  // namespace

int main() {
    @autoreleasepool {
        control_site_table();
        control_nil_layer();
        control_adopt_shutdown();
        control_fallback_reserve();
        control_fill_postconditions();
        control_cleanup_once();
        control_depth_record_b1();
        control_settings_walk();
        control_guards();
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}
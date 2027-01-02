// Native host controls for E.3a exclusive Metal initialization: adapter
// reservation/rollback, failed/active/none master ownership (R12/R13),
// +0xac viewport & positive dim checks (R14), R16 post-reserve fault,
// R3/R6/R7/R15 hardening, signed settings walk, and live_patch TX.

#include <algorithm>
#include <climits>
#include <cmath>
#include <csetjmp>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <string>
#include <vector>

#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <OpenGL/OpenGL.h>
#include <OpenGL/gl.h>
#include <OpenGL/glext.h>
#include <dlfcn.h>
#include <execinfo.h>

#include <mach/mach_vm.h>
#include <mach-o/dyld.h>
#include <spawn.h>
#include <objc/runtime.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#include "gl/context.h"
#include "gl/drawable.h"
#include "gl/readback.h"
#include "engine/gfx_clear.hpp"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_init_metal.hpp"
#include "live/eu4_metal_live.h"
#include "live/live_patch.h"
#include "live/metal_live_adapter.h"
#include "metal/internal.h"
#include "metal/shader_translate.h"
#include "sha256.h"

extern "C" {
void eu4_live_test_set_stop_terminate(void (*terminate)(void));
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path);
void eu4_live_test_set_witness(void *master, const void *slot, const void *window,
                               void *adapter, void *layer);
bool eu4_live_test_write_report(void);
bool eu4_live_test_complete_direct(void *adapter);
bool eu4_live_test_load_request(const char *path);
void eu4_live_test_get_config(Eu4LiveMetalConfig *out);
void eu4_live_test_set_report_adapter(void *adapter);
void *eu4_gl_live_create_depth_stencil_state(void *handle, const void *description);
bool eu4_gl_live_shadow_prefixes_supported(void);
int eu4_gl_live_shadow_site_count(void);
int eu4_gl_shadow_test_master_self_pointer(void *o_master);
int eu4_gl_shadow_test_reset_isolation(void *o_master);
int eu4_gl_shadow_test_default_state_setter(void);
int eu4_gl_shadow_test_constant_buffer_aliases(void);
int eu4_gl_shadow_test_index_lifecycle(void);
int eu4_gl_shadow_test_single_sample_present(void);
int eu4_gl_shadow_test_drawable_change(void);
int eu4_gl_shadow_test_record_scenario(const char *directory);
int eu4_gl_shadow_test_draw_target(void);
int eu4_gl_shadow_test_restoration_failure(void);
int eu4_gl_shadow_test_isolation_failure(void);
int eu4_gl_shadow_test_missing_boundary(void);
int eu4_gl_shadow_test_foreign_owner(void);
int eu4_gl_shadow_test_missing_2d_line_width(void);
int eu4_gl_shadow_test_texture_level_descriptors(void);
int eu4_gl_shadow_test_optional_body(void);
int eu4_gl_shadow_test_optional_adapters(void);
int eu4_gl_shadow_test_master_binding_transition(void);
int eu4_gl_shadow_test_missing_producer_attribution(void);
int eu4_gl_capture_shadow_test_deadline(const char *directory, int settle);
int eu4_gl_capture_shadow_test_compaction(const char *directory);
int eu4_gl_capture_shadow_test_unfoldable(const char *directory);
int eu4_gl_capture_shadow_test_instanced(const char *directory);
void eu4_gl_capture_shadow_test_cleanup(void);
int eu4_gl_live_shadow_describe(int index, const char **selector,
                                const uint8_t **prefix, size_t *length,
                                uint32_t *entry_rva, uint32_t *hook_rva);
}

using namespace eu4::re::gfx;

namespace {

int g_checks = 0, g_failures = 0, g_stop_caught = 0;
std::jmp_buf g_stop_jmp;

bool scratch_template(char *path, size_t size, const char *prefix) {
    const char *tmp = std::getenv("TMPDIR");
    const int written = std::snprintf(path, size, "%s/%sXXXXXX", tmp && *tmp ? tmp : "/tmp", prefix);
    return written >= 0 && static_cast<size_t>(written) < size;
}

void scratch_report(char (&path)[PATH_MAX], const char *prefix) {
    const int fd = scratch_template(path, sizeof path, prefix) ? mkstemp(path) : -1;
    if (fd < 0) {
        std::fprintf(stderr, "FAIL: cannot create native host report in temporary directory\n");
        std::exit(1);
    }
    close(fd);
}

[[noreturn]] void unexpected_stop() {
    std::fprintf(stderr, "FAIL: unexpected stop_ex during host test\n");
    _exit(1);
}
void stop_hook() { g_stop_caught = 1; std::longjmp(g_stop_jmp, 1); }

void check(bool ok, const char *ctrl, const char *what) {
    ++g_checks;
    if (!ok) { ++g_failures; std::fprintf(stderr, "FAIL %s: %s\n", ctrl, what); }
}
void pass(const char *ctrl) { std::printf("PASS %s\n", ctrl); std::fflush(stdout); }

uint32_t read_u32(const void *p, size_t off) {
    uint32_t v = 0; std::memcpy(&v, static_cast<const uint8_t *>(p) + off, sizeof v); return v;
}
void *read_ptr(const void *p, size_t off) {
    void *v = nullptr; std::memcpy(&v, static_cast<const uint8_t *>(p) + off, sizeof v); return v;
}
void store_u32(uint8_t *p, size_t off, uint32_t v) { std::memcpy(p + off, &v, sizeof v); }
bool all_bytes(const void *p, size_t off, size_t len, uint8_t val) {
    const auto *b = static_cast<const uint8_t *>(p) + off;
    for (size_t i = 0; i < len; ++i) if (b[i] != val) return false;
    return true;
}

struct HostAlloc {
    std::vector<void *> live;
    int attempts = 0, allocs = 0, frees = 0, fail_alloc = 0;
    bool shutdown_before_free = true;
    static HostAlloc *cur;
};
HostAlloc *HostAlloc::cur = nullptr;

void *poison_alloc(size_t bytes) {
    HostAlloc *s = HostAlloc::cur;
    if (++s->attempts == s->fail_alloc) return nullptr;
    void *p = std::malloc(bytes);
    if (p != nullptr) {
        ++s->allocs;
        std::memset(p, 0xa5, bytes);
        s->live.push_back(p);
    }
    return p;
}
void poison_free(void *p) {
    if (p == nullptr) return;
    HostAlloc *s = HostAlloc::cur;
    // Complete owning adapter must be destroyed before any header or master is freed (R2/R12).
    if (eu4_live_test_active_adapters() != 0) s->shutdown_before_free = false;
    ++s->frees;
    for (size_t i = 0; i < s->live.size(); ++i) {
        if (s->live[i] == p) { s->live.erase(s->live.begin() + i); break; }
    }
    std::memset(p, 0xde, 8);
    std::free(p);
}

GfxInitMetalState make_state(Eu4LiveMetalAdapter *adapter, int width = 1728, int height = 1117) {
    return GfxInitMetalState{nullptr, adapter, reinterpret_cast<void *>(0x1234),
                             width, height, nullptr, poison_alloc, poison_free};
}

__attribute__((noinline)) Eu4LiveMetalAdapter *adopt_from_frame(const char *ctrl,
                                                                CAMetalLayer **layer_out = nullptr) {
    volatile uint8_t pad[4096];
    for (size_t i = 0; i < sizeof pad; ++i) pad[i] = 0x33u;
    (void)pad[0];
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.device = MTLCreateSystemDefaultDevice();
    if (layer_out != nullptr) *layer_out = layer;
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    Eu4Status st = eu4_live_metal_adopt(layer, nullptr, &adapter, reason, sizeof reason);
    check(st == EU4_OK && adapter != nullptr, ctrl, st == EU4_OK ? "ok" : reason);
    return adapter;
}

__attribute__((noinline)) void perturb_stack() {
    volatile uint8_t spam[4096];
    for (size_t i = 0; i < sizeof spam; ++i) spam[i] = 0x5au;
    (void)spam[sizeof spam - 1];
}

const Eu4LiveSite *find_site(const Eu4LiveSite *sites, int count, const char *sym) {
    for (int i = 0; i < count; ++i) {
        if (sites[i].symbol && std::strcmp(sites[i].symbol, sym) == 0) return &sites[i];
    }
    return nullptr;
}

NSDictionary *read_report(const char *path) {
    NSData *data = [NSData dataWithContentsOfFile:@(path)];
    return data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
}

template <typename Fn>
NSDictionary *catch_stop_current(const char *report_path, Fn fn) {
    eu4_live_test_set_stop_terminate(stop_hook);
    g_stop_caught = 0;
    if (setjmp(g_stop_jmp) == 0) fn();
    eu4_live_test_set_stop_terminate(unexpected_stop);
    return g_stop_caught == 1 ? read_report(report_path) : nil;
}

template <typename Fn>
NSDictionary *catch_stop(bool init_ok, bool handoff_ok, bool active, const char *report_path, Fn fn) {
    eu4_live_test_set_state(init_ok, handoff_ok, active, report_path);
    return catch_stop_current(report_path, fn);
}

void control_adapter_and_fallback_lifecycle() {
    const char *c = "adapter_and_fallback_lifecycle";
    const int base = g_failures;
    CAMetalLayer *dummy = [CAMetalLayer layer];
    Eu4LiveMetalAdapter *bad = reinterpret_cast<Eu4LiveMetalAdapter *>(0x1);
    check(eu4_live_metal_adopt(nil, nullptr, &bad, nullptr, 0) != EU4_OK && bad == nullptr &&
              eu4_live_metal_adopt(dummy, nullptr, nullptr, nullptr, 0) != EU4_OK,
          c, "nil layer or null output must fail safely");

    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    perturb_stack();
    check(eu4_live_metal_queue(adapter) != nil, c, "adapter command queue must be live");

    uint8_t h1[4] = {}, h2[4] = {}, pixels[64] = {};
    uint32_t i1 = EU4_NO_TEXTURE_INDEX, i2 = EU4_NO_TEXTURE_INDEX;
    // Backend descriptor rejection after reservation must leave the same pointer admissible.
    eu4_live_test_set_fault(2);
    check(eu4_live_metal_create_fallback(adapter, h1, 4, 4, &i1, nullptr, 0) != 0 &&
              eu4_live_metal_lookup_texture(adapter, h1) == EU4_NO_TEXTURE_INDEX,
          c, "R16 post-reserve failure must discard fallback reservation");
    eu4_live_test_set_fault(0);

    // Override the allocation call only in this host to exercise backend rollback
    // after table insertion, then restore the real allocator before retry.
    SEL selector = @selector(newTextureWithDescriptor:);
    Method method = class_getInstanceMethod(object_getClass(eu4_live_metal_device(adapter)), selector);
    __block bool allocation_attempted = false;
    IMP refusal = imp_implementationWithBlock(^id(id, MTLTextureDescriptor *desc) {
        allocation_attempted = desc.width == 4 && desc.height == 4;
        return nil;
    });
    IMP allocator = method_setImplementation(method, refusal);
    const int allocation_rc = eu4_live_metal_create_fallback(adapter, h1, 4, 4, &i1, nullptr, 0);
    method_setImplementation(method, allocator);
    imp_removeBlock(refusal);
    check(allocation_attempted && allocation_rc != 0 && i1 == EU4_NO_TEXTURE_INDEX &&
              eu4_live_metal_lookup_texture(adapter, h1) == EU4_NO_TEXTURE_INDEX,
          c, "native allocation refusal must roll back without publishing a texture");

    check(eu4_live_metal_create_fallback(adapter, h1, 0, 4, &i1, nullptr, 0) != 0 &&
              eu4_live_metal_create_fallback(adapter, nullptr, 4, 4, &i1, nullptr, 0) != 0 &&
              eu4_live_metal_create_fallback(adapter, h1, 4, 4, &i1, nullptr, 0) == 0 &&
              i1 == 0 &&
              eu4_live_metal_create_fallback(adapter, h2, 4, 4, &i2, nullptr, 0) != 0,
          c, "fallback creation must validate inputs, retry the same header, and refuse a second identity");
    id<MTLTexture> tex = metal_texture(eu4_live_metal_resources(adapter), i1);
    if (tex != nil) [tex getBytes:pixels bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
    check(tex != nil && tex.width == 4 && tex.height == 4 &&
              tex.pixelFormat == MTLPixelFormatBGRA8Unorm && all_bytes(pixels, 0, sizeof pixels, 0xffu),
          c, "initial 4x4 white BGRA8 fallback pixels mismatch");
    eu4_live_metal_shutdown(&adapter);
    check(adapter == nullptr && eu4_live_test_active_adapters() == 0, c, "shutdown must clear caller pointer");
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_init_abi_witness_and_state_refusals() {
    const char *c = "init_abi_witness_and_state_refusals";
    const int base = g_failures;
    CAMetalLayer *layer = nil;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c, &layer);
    if (adapter == nullptr) return;
    HostAlloc st;
    HostAlloc::cur = &st;
    GfxInitMetalState state = make_state(adapter);
    void *master = gfx_init_begin(&state);
    check(master != nullptr && read_ptr(master, 0) == master &&
              all_bytes(master, 8, kGfxInitMasterSize - 8, 0),
          c, "master must be zeroed over dirty allocator");
    if (master != nullptr) {
        uint8_t handle[0x20] = {};
        store_u32(handle, 0, 1);
        store_u32(handle, 0x18, 0x2a);
        const uint32_t max_tex = eu4_live_metal_max_texture(adapter);
        int rc = gfx_init_fill(handle, &state, nullptr, 0);
        void *blend = read_ptr(master, kGfxInitBlendSlotOffset), *depth = read_ptr(master, kGfxInitDepthSlotOffset);
        void *raster = read_ptr(master, kGfxInitRasterSlotOffset), *fb = read_ptr(master, kGfxInitFallbackSlotOffset);
        const auto *caps = static_cast<const uint8_t *>(master) + kGfxInitCapsOffset;
        check(rc == 0 && blend && depth && raster && fb &&
                  read_u32(master, kGfxInitPrimitiveOffset) == 4 &&
                  read_u32(master, kGfxInitWindowSizeOffset) == 1728 &&
                  read_u32(master, kGfxInitWindowSizeOffset + 4) == 1117 &&
                  read_u32(master, kGfxInitSourceOffset) == 0x2a &&
                  all_bytes(master, kGfxInitViewportOffset, kGfxInitViewportSize, 0) &&
                  read_ptr(master, kGfxInitWindowOffset) == state.window &&
                  read_ptr(master, kGfxInitBackendContextOffset) == adapter &&
                  static_cast<const uint8_t *>(master)[kGfxInitWireframeOffset] == 0 &&
                  read_u32(master, kGfxInitCapsOffset) == max_tex && max_tex >= 4096 &&
                  caps[4] == 1 && caps[5] == 1 && caps[6] == 1 && all_bytes(caps, 7, 4, 0) &&
                  read_u32(fb, 0x1c) == 0x8058u && read_u32(fb, 0x20) == 0x80e1u &&
                  read_u32(fb, 0x24) == 0x1401u && read_u32(fb, kGfxInitFallbackHeaderImageOffset + 8) == 0xb &&
                  eu4_live_metal_lookup_texture(adapter, fb) != EU4_NO_TEXTURE_INDEX,
              c, "master ABI, zero viewport, caps, snapshots or fallback header mismatch");

        // Pinned GetDefault* disassembly and the retained default CPU state conversions.
        const uint32_t blend_desc[] = {0, 1, 0, 0, 1, 0, 0, 15, 6};
        const uint32_t depth_desc[] = {1, 1, 3, 0, UINT32_MAX, UINT32_MAX, 0, 0, 0, 7};
        const uint8_t raster_desc[0x1a] = {2, 0, 0, 0, 2};
        const uint32_t snapshots[] = {
            0, 1, 0, 0x8006, 1, 0, 0x8006, 0x206, 0x01010101,
            0x101, 0x203, 0, UINT32_MAX, UINT32_MAX, 0x207, 0x1e00, 0x1e00, 0x1e00,
            0x405, 0x1b02, 0x900, 0x100,
        };
        auto *master_snap = static_cast<uint8_t *>(master) + kGfxInitBlendSnapshotOffset;
        check(blend && depth && raster &&
                  std::memcmp(static_cast<uint8_t *>(blend) + 0x24, blend_desc, sizeof blend_desc) == 0 &&
                  std::memcmp(static_cast<uint8_t *>(depth) + 0x24, depth_desc, sizeof depth_desc) == 0 &&
                  std::memcmp(static_cast<uint8_t *>(raster) + 0x10, raster_desc, sizeof raster_desc) == 0,
              c, "pinned default descriptors differ");
        check(std::memcmp(master_snap, snapshots, sizeof snapshots) == 0,
              c, "default snapshots differ from retained CPU conversions");
        if (rc != 0) {
            gfx_init_teardown(nullptr, &state);
            HostAlloc::cur = nullptr;
            return;
        }

        uint8_t snap_before[0x70];
        std::memcpy(snap_before, static_cast<uint8_t *>(master) + kGfxInitBlendSnapshotOffset, sizeof snap_before);
        uint8_t bad_blend[kGfxBlendStateHeaderSize] = {}, bad_depth[kGfxDepthStateHeaderSize] = {};
        uint8_t bad_raster[kGfxRasterStateHeaderSize] = {};
        store_u32(bad_blend + 0x24, 0, 1);
        store_u32(bad_blend + 0x24, 4, 0x302u);
        check(gfx_apply_blend(master, bad_blend, 1) != 0 &&
                  gfx_apply_depth(master, bad_depth, 1) != 0 &&
                  gfx_apply_raster(master, bad_raster, 1) != 0,
              c, "unsupported or zeroed states must be refused");
        std::memcpy(bad_raster, raster, kGfxRasterStateHeaderSize);
        store_u32(bad_raster, 8, 0x901u);
        auto *mbytes = static_cast<uint8_t *>(master);
        mbytes[kGfxInitWireframeOffset] = 1;
        check(gfx_apply_raster(master, raster, 1) != 0 && gfx_apply_raster(master, bad_raster, 1) != 0 &&
                  std::memcmp(snap_before, mbytes + kGfxInitBlendSnapshotOffset, sizeof snap_before) == 0,
              c, "wireframe or tampered apply must refuse without touching snapshots");
        mbytes[kGfxInitWireframeOffset] = 0;
        check(gfx_apply_raster(master, raster, 1) == 0, c, "cleared wireframe must apply normally");
        uint8_t ccw_desc[0x1a] = {2, 0, 0, 0, 2};
        ccw_desc[8] = 1;
        void *ccw_raster = gfx_create_rasterizer_state(ccw_desc);
        check(ccw_raster != nullptr && read_u32(ccw_raster, 0x08) == 0x901u &&
                  gfx_apply_raster(master, ccw_raster, 0) == 0 &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 8) == 0x901u &&
                  gfx_apply_raster(master, raster, 1) == 0 &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 8) == 0x900u,
              c, "a valid non-default rasterizer state was not applied faithfully");
        gfx_destroy_state(ccw_raster);

        char rpath[PATH_MAX];
        scratch_report(rpath, "eu4-live-witness-");
        int sc = 0;
        const Eu4LiveSite *sites = eu4_live_sites(&sc);
        const Eu4LiveSite *vb = find_site(sites, sc, "_GfxCreateVertexBuffer");
        const auto reset = reinterpret_cast<int (*)(void *)>(find_site(sites, sc, "_GfxReset")->wrapper);
        const auto on_reset = reinterpret_cast<void (*)(void *)>(find_site(sites, sc, "_GfxOnResetMasterContext")->wrapper);
        void *slot = master;
        NSDictionary *wj = catch_stop(true, true, true, rpath, [&] {
            eu4_live_test_set_witness(master, &slot, state.window, adapter, (__bridge void *)layer);
            std::memset(master_snap, 0xA5, sizeof snapshots);
            check(reset(master) == 1 && all_bytes(master_snap, 0, sizeof snapshots, 0xA5),
                  c, "_GfxReset must leave all snapshots unchanged");
            on_reset(master);
            check(std::memcmp(master_snap, snapshots, sizeof snapshots) == 0,
                  c, "_GfxOnResetMasterContext must restore all default snapshots");
            vb->wrapper();
        });
        NSDictionary *iw = wj[@"init_witness"];
        check(iw != nil && [iw[@"master_ptr"] isEqual:iw[@"global_master_ptr"]] &&
                  [iw[@"owner_ptr"] isEqual:iw[@"adapter_ptr"]] &&
                  [iw[@"fallback_texture"] isEqual:@[@4, @4, @1, @(MTLPixelFormatBGRA8Unorm)]] &&
                  [iw[@"snapshots_hex"] length] == 2 * sizeof snapshots,
              c, "published initialization relationships differ");
        std::remove(rpath);
        eu4_live_test_set_state(false, false, false, nullptr);

        gfx_init_teardown(&slot, &state);
        check(slot == nullptr && state.master == nullptr && state.ctx == nullptr &&
                  st.shutdown_before_free && eu4_live_test_active_adapters() == 0 &&
                  st.live.empty() && st.allocs == 5 && st.frees == 5,
              c, "full teardown must destroy adapter before free and zero live blocks");
    }
    HostAlloc::cur = nullptr;
    if (g_failures == base) pass(c);
}

void control_partial_failure_and_retry() {
    const char *c = "partial_failure_and_retry";
    const int base = g_failures;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    HostAlloc st;
    HostAlloc::cur = &st;

    const struct { int fail_alloc, fault, width, height; } faults[] = {
        {1, 0, 1728, 1117}, {2, 0, 1728, 1117}, {3, 0, 1728, 1117}, {4, 0, 1728, 1117},
        {5, 0, 1728, 1117}, {0, 1, 1728, 1117}, {0, 2, 1728, 1117},
        {0, 0, 0, 1117},    {0, 0, 1728, 0},    {0, 0, -1, 10},
    };
    for (const auto &fc : faults) {
        Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
        if (adapter == nullptr) { HostAlloc::cur = nullptr; return; }
        st = HostAlloc{};
        st.fail_alloc = fc.fail_alloc;
        eu4_live_test_set_fault(fc.fault);
        GfxInitMetalState init_st = make_state(adapter, fc.width, fc.height);
        void *master = gfx_init_begin(&init_st);
        if (fc.fail_alloc == 1) {
            check(master == nullptr && st.live.empty(), c, "OOM leak on master");
            eu4_live_metal_shutdown(&init_st.ctx);
            continue;
        }
        int fill_rc = gfx_init_fill(handle, &init_st, nullptr, 0);
        eu4_live_test_set_fault(0);
        check(master != nullptr && fill_rc != 0 && st.shutdown_before_free &&
                  eu4_live_test_active_adapters() == 0 && init_st.ctx == nullptr &&
                  init_st.master == master && read_ptr(master, 0) == master &&
                  read_ptr(master, kGfxInitBackendContextOffset) == nullptr &&
                  read_ptr(master, kGfxInitBlendSlotOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "R2/R12/R13 failed init must destroy adapter before free and preserve failed master");
        void *slot = master;
        gfx_init_teardown(&slot, &init_st);
        check(slot == nullptr && st.live.empty() && st.allocs == st.frees, c, "failed-master teardown leaked");
    }

    // R13: exercise production Failed-master shutdown & fullscreen retry via wrapper_init/shutdown.
    int sc = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&sc);
    const Eu4LiveSite *fn_init = find_site(sites, sc, "_GfxInit");
    const Eu4LiveSite *fn_shut = find_site(sites, sc, "_GfxShutdown");
    const Eu4LiveSite *fn_reset = find_site(sites, sc, "_GfxReset");
    char rpath[PATH_MAX];
    scratch_report(rpath, "eu4-live-r13-");
    eu4_live_test_set_state(false, false, false, rpath);
    uint8_t ok_byte = 1;
    void *m1 = reinterpret_cast<void *(*)(void *, uint8_t *)>(fn_init->wrapper)(handle, &ok_byte);
    check(m1 != nullptr && ok_byte == 0, c, "R13 failed wrapper_init must return caller-safe master");
    reinterpret_cast<void (*)(void *)>(fn_shut->wrapper)(m1);  // Failed -> None cleanup (must not stop!)
    NSDictionary *j1 = read_report(rpath);
    check(j1 != nil && [j1[@"status"] isEqual:@"failed"] && [j1[@"shutdown_entered"] boolValue] &&
              [j1[@"shutdown_completed"] boolValue] && ![j1[@"context_active"] boolValue],
          c, "R13 failed-master shutdown must stay status=failed and complete cleanup");
    NSDictionary *j_double = catch_stop_current(rpath, [&] {
        reinterpret_cast<void (*)(void *)>(fn_shut->wrapper)(m1);
    });
    check(j_double != nil && [j_double[@"boundary_kind"] isEqual:@"engine_invariant_failure"],
          c, "R13 double shutdown after cleanup must fail as invariant");

    // Fullscreen retry 0x149ada9 -> 0x149ae0a overwrites prior Failed master cleanly without leak or UAF.
    eu4_live_test_set_state(false, false, false, rpath);
    void *r1 = reinterpret_cast<void *(*)(void *, uint8_t *)>(fn_init->wrapper)(handle, &ok_byte);
    void *r2 = reinterpret_cast<void *(*)(void *, uint8_t *)>(fn_init->wrapper)(handle, &ok_byte);
    check(r1 != nullptr && r2 != nullptr && read_ptr(r2, kGfxInitBackendContextOffset) == nullptr,
          c, "R13 fullscreen retry must issue fresh failed master with no surviving backend");
    NSDictionary *j_reset = catch_stop_current(rpath, [&] {
        reinterpret_cast<int (*)(void *)>(fn_reset->wrapper)(r2);
    });
    check(j_reset != nil && [j_reset[@"boundary_kind"] isEqual:@"engine_invariant_failure"],
          c, "R13 _GfxReset on Failed master must stop as invariant");
    reinterpret_cast<void (*)(void *)>(fn_shut->wrapper)(r2);  // clean free for ASan
    std::remove(rpath);

    if (Eu4LiveMetalAdapter *retry = adopt_from_frame(c)) {
        st = HostAlloc{};
        GfxInitMetalState s2 = make_state(retry);
        void *m2 = gfx_init_begin(&s2), *slot = m2;
        check(gfx_init_fill(handle, &s2, nullptr, 0) == 0, c, "retry fill failed");
        gfx_init_teardown(&slot, &s2);
        check(slot == nullptr && eu4_live_test_active_adapters() == 0 && st.live.empty(),
              c, "retry teardown leaked");
    }
    HostAlloc::cur = nullptr;
    if (g_failures == base) pass(c);
}

void control_settings_walk() {
    const char *c = "settings_walk";
    const int base = g_failures;
    uint8_t records[4 * 12] = {}, settings[0x30] = {};
    int32_t samples[4] = {2, -1, 6, 4};
    for (int i = 0; i < 4; ++i) std::memcpy(records + i * 12, &samples[i], sizeof samples[i]);
    std::memset(records + 12 + 5, 0x7au, 7);
    void *rec_ptr = records;
    std::memcpy(settings + 8, &rec_ptr, sizeof rec_ptr);
    check(eu4_live_metal_settings_walk(4, settings) == 0 &&
              records[4] == 1 && records[16] == 0 && records[28] == 0 && records[40] == 1 &&
              all_bytes(records + 12, 5, 7, 0x7au) && settings[0x10] == 1 &&
              read_u32(settings, 0x14) == 16u && read_u32(settings, 0x20) == 0x400u &&
              read_u32(settings, 0x18) == 0x300u && read_u32(settings, 0x1c) == 0x300u,
          c, "signed settings walk threshold or trailing bytes failed");
    if (g_failures == base) pass(c);
}

using SiteCall = void (*)(const Eu4LiveSite *, void *);

// Replacement wrappers keep their engine signatures; ordinary fail-stop
// guards take no arguments.
void call_noarg(const Eu4LiveSite *site, void *) { site->wrapper(); }
void call_pointer(const Eu4LiveSite *site, void *arg) {
    reinterpret_cast<void (*)(void *)>(site->wrapper)(arg);
}
void call_splash(const Eu4LiveSite *site, void *arg) {
    (void)reinterpret_cast<void *(*)(void *, int, uint32_t)>(site->wrapper)(arg, 0, 0);
}
void call_reset(const Eu4LiveSite *site, void *arg) {
    (void)reinterpret_cast<int (*)(void *)>(site->wrapper)(arg);
}

void control_site_table_guards_and_hardening() {
    const char *c = "site_table_guards_and_hardening";
    const int base = g_failures;
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    int repl = 0, dest = 0, call = 0, guard = 0, trap = 0;
    bool bad_cs = false;
    for (int i = 0; i < count; ++i) {
        std::string k = sites[i].kind ? sites[i].kind : "";
        if (sites[i].rva == 0x13cc1d7u) bad_cs = true;
        if (k == "replacement") ++repl;
        else if (k == "destroy_guard") ++dest;
        else if (k == "callsite") ++call;
        else if (k == "guard") ++guard;
        else if (k == "gl_trap") ++trap;
    }
    const char *must[] = {
        "_SDL_CreateWindow", "SDL_CreateRenderer splash callsite", "_SDL_CreateRenderer_REAL",
        "_GfxCreateVertexBuffer", "_GfxDestroyVertexBuffer", "_GfxUpdateVertexBuffer",
        "_GfxUpdateVertexBufferMultiple", "_GfxDestroyIndexBuffer", "_GfxUpdateIndexBuffer",
        "_GfxSetIndexBuffer", "_GfxUpdateTexture", "_GfxGenerateMipMaps",
        "_GfxUpdateTextureRectangle", "_GfxResolve", "_GfxResolveTexture",
        "_GfxWriteTextureAsTGA", "_GfxGetTextureBuffer", "_GfxDestroyDepthStencilState",
        "_GfxCreateBlendState", "_GfxCreateDepthStencilState", "_GfxCreateRasterizerState",
        "_GfxBeginScene", "_GfxClear", "_GfxPresent", "_GfxSetRenderTarget", "_GfxDestroyShader",
        "_SDL_GL_SwapWindow_REAL", "_glewInit", "_GfxAddVertexLayout callsite", "_GfxSetShader",
    };
    bool all_present = !bad_cs;
    for (const char *sym : must) all_present = all_present && find_site(sites, count, sym) != nullptr;
    const Eu4LiveSite *update_tex =
        find_site(sites, count, "_GfxUpdateTexture");
    check(count == 111 && repl == 39 && dest == 3 && call == 3 && guard == 22 && trap == 44 &&
              all_present && update_tex != nullptr && update_tex->kind != nullptr &&
              std::string(update_tex->kind) == "replacement" &&
              find_site(sites, count, "_GfxSetPrimitiveType") == nullptr,
          c, "111-row site table counts, required R1 entries or retained primitive setter mismatch");
    check(eu4_live_test_gl_vendor_admitted(0x15eff24u, 0x1f00u) &&
              !eu4_live_test_gl_vendor_admitted(0x15eff24u, 0x1f02u) &&
              !eu4_live_test_gl_vendor_admitted(0x1234u, 0x1f00u),
          c, "the GL vendor reader must admit only the verified BuildGLSL query");

    char rpath[PATH_MAX];
    scratch_report(rpath, "eu4-live-host-report-");

    const Eu4LiveSite *vb = find_site(sites, count, "_GfxCreateVertexBuffer");
    void *unmapped = reinterpret_cast<void *>(0x100);
    uint8_t foreign_hdr[16] = {};
    // All three default-state destroy wrappers share one implementation:
    // null returns safely and a foreign header stops at the unsupported boundary.
    for (int i = 0; i < count; ++i) {
        if (std::strcmp(sites[i].kind ? sites[i].kind : "", "destroy_guard") != 0) continue;
        eu4_live_test_set_state(true, true, true, rpath);
        eu4_live_test_set_stop_terminate(stop_hook);
        g_stop_caught = 0;
        if (setjmp(g_stop_jmp) == 0) call_pointer(&sites[i], nullptr);
        check(g_stop_caught == 0, c, sites[i].symbol);
        NSDictionary *j = catch_stop(true, true, true, rpath,
                                     [&] { call_pointer(&sites[i], foreign_hdr); });
        check(j != nil && [j[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
                  [j[@"phase"] isEqual:@"after_init"], c, sites[i].symbol);
    }

    const struct {
        const char *sym; bool init_ok; void *arg; SiteCall call; const char *kind, *phase;
    } stop_cases[] = {
        {"_GfxDestroyIndexBuffer", false, nullptr, call_noarg, "premature_stop", "before_init"},
        {"_GfxDestroyIndexBuffer", true, nullptr, call_noarg, "expected_unsupported_engine_boundary", "after_init"},
        {"_SDL_GL_SwapWindow_REAL", true, nullptr, call_noarg, "prohibited_gl_dependency", "after_init"},
        {"_SDL_CreateRenderer_REAL", true, nullptr, call_noarg, "prohibited_gl_dependency", "after_init"},
        {"SDL_CreateRenderer splash callsite", true, foreign_hdr, call_splash, "engine_invariant_failure", "after_init"},
        {"glGetString", true, nullptr, call_noarg, "gl_trap", "after_init"},
        {"_GfxShutdown", true, unmapped, call_pointer, "engine_invariant_failure", "after_init"},
        {"_GfxReset", true, unmapped, call_reset, "engine_invariant_failure", "after_init"},
    };
    for (const auto &sc : stop_cases) {
        const Eu4LiveSite *s = find_site(sites, count, sc.sym);
        NSDictionary *j = catch_stop(sc.init_ok, sc.init_ok, sc.init_ok, rpath,
                                     [&] { sc.call(s, sc.arg); });
        check(j != nil && [j[@"boundary_kind"] isEqual:@(sc.kind)] && [j[@"phase"] isEqual:@(sc.phase)],
              c, sc.sym);
    }

    eu4_live_test_set_state(true, true, true, "/nonexistent-eu4-r6-dir/report.json");
    check(!eu4_live_test_write_report(), c, "R6 write_report_locked must return false on write error");
    pid_t child = fork();
    if (child == 0) { eu4_live_test_set_stop_terminate(nullptr); vb->wrapper(); _exit(0); }
    int wstat = 0;
    check(child > 0 && waitpid(child, &wstat, 0) == child && WIFEXITED(wstat) && WEXITSTATUS(wstat) == 1,
          c, "R6 terminal report publication failure must exit with status 1");

    for (int i = 0; i < count; ++i) {
        const char *kind = sites[i].kind ? sites[i].kind : "";
        if (std::strcmp(kind, "guard") != 0 && std::strcmp(kind, "gl_trap") != 0) continue;
        const char *expected =
            std::strcmp(kind, "gl_trap") == 0 ? "gl_trap"
            : (sites[i].disposition != nullptr &&
               std::strcmp(sites[i].disposition, "prohibited_gl_dependency") == 0)
                  ? "prohibited_gl_dependency"
                  : "premature_stop";
        NSDictionary *j = catch_stop(false, false, false, rpath,
                                     [&] { sites[i].wrapper(); });
        check(j != nil && [j[@"schema"] isEqual:@"eu4-metal-live-report/v1"] &&
                  [j[@"status"] isEqual:@"stopped"] && [j[@"boundary"] isEqual:@(sites[i].symbol)] &&
                  [j[@"phase"] isEqual:@"before_init"] &&
                  [j[@"boundary_kind"] isEqual:@(expected)],
              c, sites[i].symbol);
    }
    std::remove(rpath);
    if (g_failures == base) pass(c);
}

// A dedicated file-backed Mach-O text section keeps the patcher's own code
// off the fixture pages. ARM64 inspects the same bytes without executing them.
asm(R"(
.section __TEXT,__patch_test,regular,pure_instructions
.p2align 12
_patch_base:
.byte 0x90
_patch_cold:
.byte 0xb8, 41, 0, 0, 0, 0xc3
_patch_caller:
.byte 0x48, 0x83, 0xec, 8, 0xe8
.long _patch_entry - . - 4
.byte 0x48, 0x83, 0xc4, 8, 0xc3
_patch_call_caller:
.byte 0x48, 0x83, 0xec, 8
_patch_call:
.byte 0xe8
.long _patch_entry - . - 4
.byte 0x48, 0x83, 0xc4, 8, 0xc3
_patch_entry:
.byte 0x55, 0x48, 0x89, 0xe5, 0x5d, 0xe9
.long _patch_body - . - 4
_patch_body:
.byte 0xb8, 42, 0, 0, 0, 0xc3
.space 0x4000, 0x90
_patch_other:
.byte 0xb8, 43, 0, 0, 0, 0xc3
_patch_shadow_branch:
.byte 0x74, 0x02, 0x90, 0x90, 0x90
_patch_end:
.text
)");

extern "C" const uint8_t patch_base[], patch_cold[], patch_entry[], patch_other[], patch_end[];
extern "C" const uint8_t patch_shadow_branch[];
extern "C" const uint8_t patch_caller[], patch_call_caller[], patch_call[];

int replaced_entry() { return 77; }
int replaced_call() { return 78; }

struct PatchFault {
    int writes;
    volatile uint8_t *cold;
};

bool patch_protect_control(uintptr_t page, vm_prot_t prot, void *ctx) {
    auto &fault = *static_cast<PatchFault *>(ctx);
    if ((prot & VM_PROT_WRITE) && fault.writes > 0 && --fault.writes == 0) return false;
    if (!(prot & VM_PROT_WRITE) && fault.writes < 0) {
        *fault.cold = 0xcc;
        fault.writes = 0;
    }
    return mach_vm_protect(mach_task_self(), static_cast<mach_vm_address_t>(page),
                           static_cast<mach_vm_size_t>(sysconf(_SC_PAGESIZE)), false, prot) == KERN_SUCCESS;
}

CAMetalLayer *make_layer() {
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.device = MTLCreateSystemDefaultDevice();
    return layer;
}

int mkdir_temp(char *path, size_t size, const char *prefix) {
    return scratch_template(path, size, prefix) && mkdtemp(path) != nullptr ? 0 : 1;
}

void control_default_target_and_resource_registries() {
    const char *c = "default_target_and_resource_registries";
    const int base = g_failures;
    CAMetalLayer *layer = make_layer();
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    check(eu4_live_metal_adopt(layer, nullptr, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr, c, "adoption failed");
    if (adapter == nullptr) return;
    eu4_live_metal_set_backbuffer_size(adapter, 8, 4);
    uint32_t first = EU4_NO_TARGET, second = EU4_NO_TARGET;
    check(eu4_live_metal_default_target(adapter, &first, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_default_target(adapter, &second, reason, sizeof reason) == EU4_OK &&
              first == second,
          c, "the default back buffer must materialize once");

    uint8_t buffer_header[12] = {}, buffer_reuse[12] = {};
    uint8_t payload[16] = {};
    uint32_t buffer_index = EU4_NO_BUFFER;
    check(eu4_live_metal_create_buffer(adapter, buffer_header,
                                       Eu4Bytes{payload, sizeof payload}, false,
                                       &buffer_index, reason, sizeof reason) == EU4_OK &&
              buffer_index != EU4_NO_BUFFER &&
              eu4_live_metal_lookup_buffer(adapter, buffer_header) == buffer_index,
          c, "buffer creation and lookup failed");
    const uint64_t owner = reinterpret_cast<uintptr_t>(adapter);
    check(eu4_live_metal_buffer_liveness(adapter, buffer_header, buffer_index) == (owner | 1) &&
              eu4_live_metal_buffer_liveness(adapter, buffer_reuse, buffer_index) == 0,
          c, "live buffer state must match the registered header");
    check(eu4_live_metal_destroy_buffer(adapter, buffer_header, reason,
                                        sizeof reason) == EU4_OK &&
              eu4_live_metal_lookup_buffer(adapter, buffer_header) == EU4_NO_BUFFER,
          c, "buffer retirement did not remove the identity");
    check(eu4_live_metal_buffer_liveness(adapter, buffer_header, buffer_index) == owner &&
              eu4_live_metal_buffer_liveness(adapter, buffer_header, EU4_NO_BUFFER) == 0,
          c, "retired slot must be observed separately from an unknown buffer");
    uint32_t buffer_again = EU4_NO_BUFFER;
    check(eu4_live_metal_create_buffer(adapter, buffer_reuse,
                                       Eu4Bytes{payload, sizeof payload}, false,
                                       &buffer_again, reason, sizeof reason) == EU4_OK &&
              buffer_again != buffer_index,
          c, "a reused buffer pointer must earn a fresh index");
    uint8_t buffer_failed_header[12] = {};
    eu4_live_test_set_fault(3);
    uint32_t buffer_failed = EU4_NO_BUFFER;
    check(eu4_live_metal_create_buffer(adapter, buffer_failed_header,
                                       Eu4Bytes{payload, sizeof payload}, false,
                                       &buffer_failed, reason, sizeof reason) != EU4_OK &&
              eu4_live_metal_lookup_buffer(adapter, buffer_failed_header) == EU4_NO_BUFFER,
          c, "backend buffer failure must roll back the reserved registry record");
    eu4_live_test_set_fault(0);
    check(eu4_live_metal_create_buffer(adapter, buffer_failed_header,
                                       Eu4Bytes{payload, sizeof payload}, false,
                                       &buffer_failed, reason, sizeof reason) == EU4_OK,
          c, "a failed buffer creation must leave the pointer retryable");

    uint8_t texture_header[0x44] = {};
    uint8_t rgba[16] = {};
    Eu4TextureLevel level = {};
    level.width = level.height = 2;
    level.internal_format = 0x8058u;
    level.layout = EU4_LAYOUT_BGRA8;
    level.row_stride = 8;
    level.data = {rgba, sizeof rgba};
    Eu4Texture texture = {};
    texture.target = 0x0de1u;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
    check(eu4_live_metal_create_texture(adapter, texture_header, &texture, false,
                                        &texture_index, reason, sizeof reason) == EU4_OK &&
              texture_index != EU4_NO_TEXTURE_INDEX &&
              eu4_live_metal_lookup_texture(adapter, texture_header) == texture_index,
          c, "texture creation and lookup failed");
    check(eu4_live_metal_create_texture(adapter, texture_header, &texture, false,
                                        &texture_index, reason, sizeof reason) != EU4_OK,
          c, "a duplicate engine texture header must be refused");
    eu4_live_metal_shutdown(&adapter);
    check(adapter == nullptr && eu4_live_test_active_adapters() == 0, c, "shutdown must clear the adapter");
    if (g_failures == base) pass(c);
}

void control_native_presentation_refusals() {
    const char *c = "native_presentation_refusals";
    const int base = g_failures;
    char reason[256] = "";
    check(eu4_live_metal_present(nullptr, 0x1234, reason, sizeof reason) == EU4_INVALID_INPUT &&
              reason[0] != '\0',
          c, "missing adapters must be refused");
    CAMetalLayer *layer = make_layer();
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    char out_dir[PATH_MAX];
    check(scratch_template(out_dir, sizeof out_dir, "eu4-live-present-") &&
              mkdtemp(out_dir) != nullptr,
          c, "cannot create presentation readback directory");
    const Eu4LiveMetalConfig cfg = {out_dir, {1, 3, 4}, 3};
    Eu4LiveMetalAdapter *adapter = nullptr;
    check(eu4_live_metal_adopt(layer, &cfg, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr,
          c, "adapter setup for presentation refusals failed");
    if (adapter == nullptr) return;
    eu4_live_metal_set_backbuffer_size(adapter, 8, 4);
    check(eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_UNSUPPORTED &&
              std::strstr(reason, "undefined") != nullptr,
          c, "lazy undefined default target must be refused");
    uint32_t target = EU4_NO_TARGET;
    check(eu4_live_metal_default_target(adapter, &target, reason, sizeof reason) == EU4_OK &&
              target != EU4_NO_TARGET,
          c, "a presentation refusal must materialize the default target once");
    layer.framebufferOnly = YES;
    check(eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_UNSUPPORTED,
          c, "framebuffer-only layers must be refused");
    layer.framebufferOnly = NO;
    layer.pixelFormat = MTLPixelFormatRGBA8Unorm;
    check(eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_UNSUPPORTED,
          c, "non-BGRA8Unorm layers must be refused");
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    eu4_live_metal_set_backbuffer_size(adapter, 0, 0);
    check(eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_INVALID_INPUT,
          c, "a missing backbuffer extent must be refused");
    eu4_live_metal_set_backbuffer_size(adapter, 8, 4);
    Eu4Operation clear_op = {};
    clear_op.kind = EU4_OP_CLEAR;
    clear_op.value.clear.target = target;
    clear_op.value.clear.mask = EU4_CLEAR_COLOR;
    clear_op.value.clear.color[0] = 0.0f;
    clear_op.value.clear.color[1] = 1.0f;
    clear_op.value.clear.color[2] = 0.0f;
    clear_op.value.clear.color[3] = 1.0f;
    clear_op.value.clear.state.gl_captured = true;
    for (int i = 0; i < 4; ++i) clear_op.value.clear.state.color_mask[i] = 1;
    clear_op.value.clear.state.viewport[2] = 8;
    clear_op.value.clear.state.viewport[3] = 4;
    const Eu4Status submit1 = eu4_live_metal_submit_op(adapter, &clear_op, reason, sizeof reason);
    const Eu4Status pres1 = submit1 == EU4_OK
        ? eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) : submit1;
    check(pres1 == EU4_OK, c, pres1 == EU4_OK ? "ok" : reason);
    Eu4LiveMetalReport rep = {};
    eu4_live_metal_get_report(adapter, &rep);
    const std::filesystem::path present_path =
        std::filesystem::path(out_dir) / "checkpoint-present.bgra";
    NSData *present_data = [NSData dataWithContentsOfFile:@(present_path.c_str())];
    bool green = present_data.length == 8u * 4u * 4u;
    if (green) {
        const uint8_t *px = static_cast<const uint8_t *>(present_data.bytes);
        for (size_t i = 0; i < 128; i += 4) {
            green = green && px[i] == 0 && px[i + 1] == 255 && px[i + 2] == 0 && px[i + 3] == 255;
        }
    }
    char first_sha[65] = "";
    std::memcpy(first_sha, rep.frames[0].sha256, sizeof first_sha);
    check(rep.frame_count == 1 &&
              std::strcmp(rep.frames[0].file, "checkpoint-present.bgra") == 0 &&
              green && present_data != nil &&
              eu4_sha256_bytes(present_data.bytes, present_data.length, reason) &&
              std::strcmp(first_sha, reason) == 0,
          c, "first presented readback image or digest mismatch");
    clear_op.value.clear.color[0] = 1.0f;
    clear_op.value.clear.color[1] = 0.0f;
    check(eu4_live_metal_submit_op(adapter, &clear_op, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_OK,
          c, "second native presentation failed");
    NSData *after_data = [NSData dataWithContentsOfFile:@(present_path.c_str())];
    check(after_data != nil && [after_data isEqualToData:present_data],
          c, "second presentation overwrote the retained first-present image");
    Eu4LiveMetalReport present_report = {};
    eu4_live_metal_get_report(adapter, &present_report);
    check(present_report.present_count == 2 && present_report.frame_count == 1 &&
              present_report.frames[0].width == 8 && present_report.frames[0].height == 4 &&
              present_report.frames[0].caller_rva == 0x1234,
          c, "later presentation readback occurred before its bounded index");
    clear_op.value.clear.color[0] = 0.0f;
    clear_op.value.clear.color[1] = 0.0f;
    clear_op.value.clear.color[2] = 1.0f;
    check(eu4_live_metal_submit_op(adapter, &clear_op, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_OK,
          c, "third native presentation failed");
    const std::filesystem::path later_path =
        std::filesystem::path(out_dir) / "frame-3-present.bgra";
    NSData *later_data = [NSData dataWithContentsOfFile:@(later_path.c_str())];
    bool blue = later_data.length == 8u * 4u * 4u;
    if (blue) {
        const uint8_t *px = static_cast<const uint8_t *>(later_data.bytes);
        for (size_t i = 0; i < 128; i += 4) {
            blue = blue && px[i] == 255 && px[i + 1] == 0 && px[i + 2] == 0 &&
                   px[i + 3] == 255;
        }
    }
    eu4_live_metal_get_report(adapter, &present_report);
    check(present_report.present_count == 3,
          c, "later presentation count mismatch");
    check(present_report.frame_count == 2 &&
              present_report.frames[1].index == 3 &&
              present_report.frames[1].width == 8 && present_report.frames[1].height == 4 &&
              present_report.frames[1].caller_rva == 0x1234 &&
              std::strcmp(present_report.frames[1].file,
                          "frame-3-present.bgra") == 0,
          c, "bounded later presentation identity mismatch");
    check(blue && later_data != nil,
          c, "bounded later presentation image missing or wrong colour");
    check(later_data != nil &&
              eu4_sha256_bytes(later_data.bytes, later_data.length, reason) &&
              std::strcmp(present_report.frames[1].sha256, reason) == 0,
          c, "bounded later presentation digest mismatch");
    check(std::strcmp(present_report.frames[0].file,
                      "checkpoint-present.bgra") == 0 &&
              std::strcmp(present_report.frames[0].sha256, first_sha) == 0,
          c, "later presentation changed the retained first-present record");
    clear_op.value.clear.color[0] = 1.0f;
    clear_op.value.clear.color[1] = 1.0f;
    clear_op.value.clear.color[2] = 1.0f;
    check(eu4_live_metal_submit_op(adapter, &clear_op, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_present(adapter, 0x1234, reason, sizeof reason) == EU4_OK,
          c, "fourth native presentation failed");
    NSData *later_after = [NSData dataWithContentsOfFile:@(later_path.c_str())];
    NSData *first_after = [NSData dataWithContentsOfFile:@(present_path.c_str())];
    eu4_live_metal_get_report(adapter, &present_report);
    check(present_report.present_count == 4 &&
              present_report.frame_count == 3 && present_report.frames[2].index == 4 &&
              later_data != nil && later_after != nil && first_after != nil &&
              [later_after isEqualToData:later_data] &&
              [first_after isEqualToData:present_data],
          c, "a later presentation overwrote a retained presented image");
    eu4_live_metal_shutdown(&adapter);
    check(adapter == nullptr, c, "the presentation refusal adapter did not shut down");
    const char *retained_workload = std::getenv("EU4_TEST_LIVE_WORKLOAD_DIR");
    const auto workload_dir = retained_workload ? std::filesystem::path(retained_workload) :
                                                std::filesystem::path(out_dir) / "workload";
    std::filesystem::create_directory(workload_dir);
    std::string workload_path = workload_dir.string();
    Eu4LiveMetalConfig workload_config = {};
    workload_config.checkpoint_out_dir = workload_path.c_str();
    workload_config.present_indices[0] = 1;
    workload_config.present_indices[1] = 2;
    workload_config.present_count = 2;
    workload_config.workload_operations = 16;
    Eu4LiveMetalAdapter *work_adapter = nullptr;
    check(eu4_live_metal_adopt(layer, &workload_config, &work_adapter, reason, sizeof reason) == EU4_OK,
          c, reason);
    if (work_adapter) {
        eu4_live_metal_set_backbuffer_size(work_adapter, 8, 4);
        auto work_state = [](uint32_t width, uint32_t height) {
            Eu4State state = {};
            for (int i = 0; i < 4; ++i) state.color_mask[i] = 1;
            state.depth_func = 0x201u;
            state.depth_range[1] = 1.0f;
            state.stencil_func = state.alpha_func = 0x207u;
            state.stencil_value_mask = state.stencil_write_mask = 0xffffffffu;
            state.stencil_fail = state.stencil_zfail = state.stencil_zpass = 0x1e00u;
            state.cull_mode = 0x405u;
            state.front_face = 0x901u;
            state.polygon_mode_front = state.polygon_mode_back = 0x1b02u;
            state.alpha_ref = 1.0f;
            state.multisample = true;
            state.viewport[2] = width;
            state.viewport[3] = height;
            state.gl_captured = true;
            return state;
        };
        auto submit_clear = [&](uint32_t target, uint32_t width, uint32_t height,
                                float red, float green, float blue, const char *what) {
            Eu4Operation operation = {};
            operation.kind = EU4_OP_CLEAR;
            operation.value.clear.target = target;
            operation.value.clear.mask = EU4_CLEAR_COLOR;
            operation.value.clear.color[0] = red;
            operation.value.clear.color[1] = green;
            operation.value.clear.color[2] = blue;
            operation.value.clear.color[3] = 1.0f;
            operation.value.clear.state = work_state(width, height);
            check(eu4_live_metal_submit_op(work_adapter, &operation, reason, sizeof reason) == EU4_OK,
                  c, what);
        };
        uint32_t work_target = EU4_NO_TARGET;
        check(eu4_live_metal_default_target(work_adapter, &work_target, reason, sizeof reason) == EU4_OK,
              c, "workload default target failed");

        const char *work_vertex =
            "#version 120\n"
            "attribute vec2 in_POSITION;\n"
            "varying vec2 v_uv;\n"
            "void main() { v_uv = in_POSITION * 0.5 + 0.5;\n"
            "  gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
        const char *work_fragment =
            "#version 120\n"
            "uniform vec4 UNIFORM0[1];\n"
            "uniform sampler2D tex0;\n"
            "varying vec2 v_uv;\n"
            "void main() { gl_FragColor = texture2D(tex0, v_uv) * UNIFORM0[0]; }\n";
        Eu4ShaderAttributeInput attribute_input = {};
        std::snprintf(attribute_input.name, sizeof attribute_input.name, "in_POSITION");
        attribute_input.index = 0;
        attribute_input.location = 0;
        attribute_input.components = 2;
        uint8_t shader_header[0x78] = {};
        uint32_t shader_slot = UINT32_MAX, shader_program = EU4_NO_PROGRAM;
        uint32_t oriented_program = EU4_NO_PROGRAM;
        const Eu4MetalProgram *oriented_metadata = nullptr;
        char digest[65] = "";
        check(eu4_live_metal_reserve_shader(work_adapter, &shader_slot, reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_publish_shader(work_adapter, shader_slot, shader_header,
                                                reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_add_stage(
                      work_adapter, shader_header, true,
                      reinterpret_cast<const uint8_t *>(work_vertex),
                      std::strlen(work_vertex), digest, sizeof digest,
                      reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_add_stage(
                      work_adapter, shader_header, false,
                      reinterpret_cast<const uint8_t *>(work_fragment),
                      std::strlen(work_fragment), digest, sizeof digest,
                      reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_translate_link(
                      work_adapter, shader_header, &attribute_input, 1,
                      &shader_program, reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_oriented_program(
                      work_adapter, shader_header, 1u, &oriented_program,
                      &oriented_metadata, reason, sizeof reason) == EU4_OK,
              c, "workload shader translation failed");

        uint32_t base_program = EU4_NO_PROGRAM;
        const Eu4MetalProgram *base_metadata = nullptr;
        check(eu4_live_metal_shader_program(work_adapter, shader_header, &base_program,
                                            &base_metadata, reason, sizeof reason) == EU4_OK &&
                  base_program == shader_program && base_metadata != nullptr,
              c, "workload base shader metadata lookup failed");
        const float vertices[12] = {-1.0f, -1.0f, 1.0f, -1.0f, -1.0f, 1.0f,
                                    -1.0f, 1.0f, 1.0f, -1.0f, 1.0f, 1.0f};
        const float changed_vertices[12] = {-1.0f, -1.0f, 0.0f, -1.0f, -1.0f, 0.0f,
                                           -1.0f, 0.0f, 0.0f, -1.0f, 0.0f, 0.0f};
        const float upper_vertices[12] = {-1.0f, 0.0f, 1.0f, 0.0f, -1.0f, 1.0f,
                                          -1.0f, 1.0f, 1.0f, 0.0f, 1.0f, 1.0f};
        uint8_t vertex_header[12] = {};
        uint8_t pattern_header[12] = {};
        uint8_t destination_buffer_header[12] = {};
        uint32_t vertex_buffer = EU4_NO_BUFFER;
        uint32_t pattern_buffer = EU4_NO_BUFFER;
        uint32_t destination_buffer = EU4_NO_BUFFER;
        check(eu4_live_metal_create_buffer(
                  work_adapter, vertex_header,
                  Eu4Bytes{reinterpret_cast<const uint8_t *>(vertices), sizeof vertices},
                  false, &vertex_buffer, reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_create_buffer(
                      work_adapter, pattern_header,
                      Eu4Bytes{reinterpret_cast<const uint8_t *>(vertices), sizeof vertices},
                      false, &pattern_buffer, reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_create_buffer(
                      work_adapter, destination_buffer_header,
                      Eu4Bytes{reinterpret_cast<const uint8_t *>(upper_vertices),
                               sizeof upper_vertices},
                      false, &destination_buffer, reason, sizeof reason) == EU4_OK,
              c, "workload vertex buffer creation failed");

        const uint8_t texels[16] = {255, 0, 0, 255, 0, 255, 0, 255,
                                    0, 0, 255, 255, 255, 255, 0, 255};
        uint8_t texture_header[0x44] = {};
        Eu4TextureLevel texture_level = {};
        texture_level.width = 2;
        texture_level.height = 2;
        texture_level.internal_format = 0x8058u;
        texture_level.layout = EU4_LAYOUT_RGBA8;
        texture_level.row_stride = 8;
        texture_level.data = {texels, sizeof texels};
        Eu4Texture work_texture = {};
        work_texture.target = 0x0de1u;
        work_texture.levels = &texture_level;
        work_texture.level_count = 1;
        uint32_t work_texture_index = EU4_NO_TEXTURE_INDEX;
        check(eu4_live_metal_create_texture(
                  work_adapter, texture_header, &work_texture, false,
                  &work_texture_index, reason, sizeof reason) == EU4_OK,
              c, "workload texture creation failed");
        Eu4SamplerState work_sampler = {};
        work_sampler.min_filter = work_sampler.mag_filter = 0x2600u;
        work_sampler.wrap_s = work_sampler.wrap_t = work_sampler.wrap_r = 0x812fu;
        work_sampler.min_lod = -1000.0f;
        work_sampler.max_lod = 1000.0f;
        work_sampler.anisotropy = 1.0f;
        work_sampler.compare_func = 0x203u;
        work_sampler.gl_sampler_captured = true;
        Eu4SamplerBinding sampler_binding = {};
        std::snprintf(sampler_binding.name, sizeof sampler_binding.name, "tex0");
        sampler_binding.unit = 0;
        auto submit_draw = [&](uint32_t target, uint32_t width, uint32_t height,
                               uint32_t buffer_index, uint32_t program,
                               uint32_t sampled_texture,
                               float red, float green, float blue, const char *what) {
            Eu4Attribute attribute = {};
            attribute.location = 0;
            std::snprintf(attribute.name, sizeof attribute.name, "in_POSITION");
            attribute.enabled = true;
            attribute.components = 2;
            attribute.gl_type = 0x1406u;
            attribute.stride = 8;
            attribute.buffer_index = buffer_index;
            const float color[4] = {red, green, blue, 1.0f};
            Eu4Uniform uniform = {};
            std::snprintf(uniform.name, sizeof uniform.name, "UNIFORM0");
            uniform.scalar = EU4_UNIFORM_FLOAT;
            uniform.rows = 4;
            uniform.columns = 1;
            uniform.elements = 1;
            uniform.data = {reinterpret_cast<const uint8_t *>(color), sizeof color};
            Eu4TextureBinding binding = {0u, sampled_texture, work_sampler};
            Eu4Operation operation = {};
            operation.kind = EU4_OP_DRAW;
            Eu4DrawOperation &draw = operation.value.draw;
            draw.target = target;
            draw.program = program;
            draw.draw.mode = 4u;
            draw.draw.count = 6u;
            draw.draw.instance_count = 1u;
            draw.draw.index_buffer = EU4_NO_BUFFER;
            draw.state = work_state(width, height);
            draw.attributes = &attribute;
            draw.attribute_count = 1;
            draw.uniforms = &uniform;
            draw.uniform_count = 1;
            draw.samplers = &sampler_binding;
            draw.sampler_count = 1;
            draw.texture_bindings = &binding;
            draw.texture_binding_count = 1;
            const Eu4MetalProgram *metadata =
                program == oriented_program ? oriented_metadata : base_metadata;
            check(eu4_live_metal_submit_op_at_program(
                      work_adapter, &operation, 0, metadata, reason, sizeof reason) == EU4_OK,
                  c, what);
        };

        submit_clear(work_target, 8, 4, 0.0f, 0.0f, 0.0f, "workload clear failed");
        submit_draw(work_target, 8, 4, vertex_buffer, shader_program,
                    work_texture_index, 1.0f, 1.0f, 1.0f, "workload first draw failed");
        check(eu4_live_metal_present(work_adapter, 0x1234, reason, sizeof reason) == EU4_OK,
              c, "workload first presentation failed");

        const uint8_t changed_texels[16] = {0, 0, 255, 255, 255, 0, 0, 255,
                                            0, 255, 0, 255, 255, 255, 255, 255};
        Eu4Operation texture_update = {};
        texture_update.kind = EU4_OP_TEXTURE_UPDATE;
        texture_update.value.texture_update.texture = work_texture_index;
        texture_update.value.texture_update.level = 0;
        texture_update.value.texture_update.data = {changed_texels, sizeof changed_texels};
        check(eu4_live_metal_submit_op(work_adapter, &texture_update, reason, sizeof reason) == EU4_OK,
              c, "workload texture update failed");
        Eu4Operation buffer_update = {};
        buffer_update.kind = EU4_OP_BUFFER_UPDATE;
        buffer_update.value.buffer_update.buffer = vertex_buffer;
        buffer_update.value.buffer_update.offset = 0;
        buffer_update.value.buffer_update.data =
            {reinterpret_cast<const uint8_t *>(changed_vertices), sizeof changed_vertices};
        check(eu4_live_metal_submit_op(work_adapter, &buffer_update, reason, sizeof reason) == EU4_OK,
              c, "workload buffer update failed");
        uint8_t offscreen_header[0x44] = {};
        uint32_t offscreen_texture = EU4_NO_TEXTURE_INDEX, offscreen_target = EU4_NO_TARGET;
        check(eu4_live_metal_create_render_target_texture(
                  work_adapter, offscreen_header, 8, 4, 0x8058u, 0,
                  &offscreen_texture, &offscreen_target, reason, sizeof reason) == EU4_OK,
              c, "workload offscreen target creation failed");
        uint8_t destination_header[0x44] = {};
        uint8_t destination_pixels[8 * 4 * 4] = {};
        Eu4TextureLevel destination_level = {};
        destination_level.width = 8;
        destination_level.height = 4;
        destination_level.internal_format = 0x8058u;
        destination_level.layout = EU4_LAYOUT_BGRA8;
        destination_level.row_stride = 32;
        destination_level.data = {destination_pixels, sizeof destination_pixels};
        Eu4Texture destination_texture = {};
        destination_texture.target = 0x0de1u;
        destination_texture.levels = &destination_level;
        destination_texture.level_count = 1;
        uint32_t destination_index = EU4_NO_TEXTURE_INDEX;
        check(eu4_live_metal_create_texture(
                  work_adapter, destination_header, &destination_texture, false,
                  &destination_index, reason, sizeof reason) == EU4_OK,
              c, "workload resolve destination creation failed");
        submit_clear(offscreen_target, 8, 4, 0.0f, 0.0f, 1.0f, "workload offscreen clear failed");
        submit_draw(offscreen_target, 8, 4, pattern_buffer, shader_program,
                    work_texture_index, 1.0f, 1.0f, 1.0f, "workload pattern draw failed");
        submit_clear(work_target, 8, 4, 0.0f, 0.0f, 0.0f, "workload second clear failed");
        submit_draw(work_target, 8, 4, vertex_buffer, oriented_program,
                    offscreen_texture, 1.0f, 1.0f, 1.0f, "workload oriented draw failed");
        bool resolved = false;
        // Partial-width, full-height resolve into a same-format standalone
        // destination: exercise the orientation conversion on both live and
        // replay paths, then consume the destination in the next draw.
        check(eu4_live_metal_resolve_texture(
                  work_adapter, offscreen_target, destination_header, 4, 4,
                  reason, sizeof reason, 0, &resolved) == EU4_OK,
              c, "workload resolve failed");
        submit_draw(work_target, 8, 4, destination_buffer, shader_program,
                    destination_index, 1.0f, 1.0f, 1.0f, "workload destination draw failed");
        check(eu4_live_metal_present(work_adapter, 0x1234, reason, sizeof reason) == EU4_OK,
              c, "workload second presentation failed");

        Eu4Workload acquired = {};
        eu4_live_metal_get_report(work_adapter, &present_report);
        const bool operations_ok = present_report.workload_operations == 12 &&
            present_report.workload_sha256[0] != 0 &&
            eu4_workload_load(workload_dir.c_str(), &acquired, reason, sizeof reason) == EU4_OK &&
            acquired.operation_count == 12;
        bool kinds_ok = operations_ok;
        if (kinds_ok) {
            kinds_ok = acquired.operations[0].kind == EU4_OP_CLEAR &&
                acquired.operations[1].kind == EU4_OP_DRAW &&
                acquired.operations[2].kind == EU4_OP_FRAME &&
                acquired.operations[3].kind == EU4_OP_TEXTURE_UPDATE &&
                acquired.operations[4].kind == EU4_OP_BUFFER_UPDATE &&
                acquired.operations[5].kind == EU4_OP_CLEAR &&
                acquired.operations[6].kind == EU4_OP_DRAW &&
                acquired.operations[7].kind == EU4_OP_CLEAR &&
                acquired.operations[8].kind == EU4_OP_DRAW &&
                acquired.operations[9].kind == EU4_OP_TRANSFER &&
                acquired.operations[10].kind == EU4_OP_DRAW &&
                acquired.operations[11].kind == EU4_OP_FRAME;
        }
        NSData *workload_json = [NSData dataWithContentsOfFile:
            [NSString stringWithFormat:@"%s/workload.json", workload_path.c_str()]];
        NSDictionary *workload_header = workload_json == nil ? nil :
            [NSJSONSerialization JSONObjectWithData:workload_json options:0 error:nil];
        NSArray *programs = [workload_header isKindOfClass:NSDictionary.class]
            ? workload_header[@"programs"] : nil;
        NSDictionary *program = [programs isKindOfClass:NSArray.class] && programs.count
            ? programs[0] : nil;
        bool translation_ok = false, variant_ok = false;
        if ([programs isKindOfClass:NSArray.class]) {
            for (NSDictionary *entry in programs) {
                if (![entry isKindOfClass:NSDictionary.class]) continue;
                NSDictionary *translation = entry[@"translation"];
                if (![translation isKindOfClass:NSDictionary.class]) continue;
                if (entry == program) translation_ok = true;
                NSArray *samplers = translation[@"samplers"];
                for (NSDictionary *sampler in samplers) {
                    if ([sampler isKindOfClass:NSDictionary.class] &&
                        [sampler[@"flip_v"] boolValue]) variant_ok = true;
                }
            }
        }
        NSData *observation_json = [NSData dataWithContentsOfFile:
            [NSString stringWithFormat:@"%s/observations.json", workload_path.c_str()]];
        const bool observations_ok = observation_json != nil;
        check(operations_ok && kinds_ok && translation_ok && variant_ok && observations_ok,
              c, present_report.workload_problem[0] ? present_report.workload_problem :
                 "workload operations, translation identity, orientation variant or live observation manifest mismatch");
        eu4_workload_release(&acquired);
        eu4_live_metal_shutdown(&work_adapter);
    }

    // A bounded later presentation window retains its predecessor operations
    // and the single selected presentation without requiring presentation 1.
    const auto later_dir = std::filesystem::path(out_dir) / "later-workload";
    std::filesystem::create_directory(later_dir);
    std::string later_window_path = later_dir.string();
    Eu4LiveMetalConfig later_config = {};
    later_config.checkpoint_out_dir = later_window_path.c_str();
    later_config.present_indices[0] = 2;
    later_config.present_count = 1;
    later_config.workload_operations = 8;
    Eu4LiveMetalAdapter *later_adapter = nullptr;
    check(eu4_live_metal_adopt(layer, &later_config, &later_adapter, reason, sizeof reason) == EU4_OK,
          c, "later workload adapter setup failed");
    if (later_adapter) {
        eu4_live_metal_set_backbuffer_size(later_adapter, 8, 4);
        uint32_t later_target = EU4_NO_TARGET;
        check(eu4_live_metal_default_target(later_adapter, &later_target, reason, sizeof reason) == EU4_OK,
              c, "later workload target setup failed");
        auto later_clear = [&](float red, float green, float blue) {
            Eu4Operation operation = {};
            operation.kind = EU4_OP_CLEAR;
            operation.value.clear.target = later_target;
            operation.value.clear.mask = EU4_CLEAR_COLOR;
            operation.value.clear.color[0] = red;
            operation.value.clear.color[1] = green;
            operation.value.clear.color[2] = blue;
            operation.value.clear.color[3] = 1.0f;
            for (int i = 0; i < 4; ++i) operation.value.clear.state.color_mask[i] = 1;
            operation.value.clear.state.depth_func = 0x201u;
            operation.value.clear.state.viewport[2] = 8;
            operation.value.clear.state.viewport[3] = 4;
            operation.value.clear.state.gl_captured = true;
            return eu4_live_metal_submit_op(later_adapter, &operation, reason, sizeof reason);
        };
        check(later_clear(1.0f, 0.0f, 0.0f) == EU4_OK &&
                  eu4_live_metal_present(later_adapter, 0x2222, reason, sizeof reason) == EU4_OK &&
                  later_clear(0.0f, 1.0f, 0.0f) == EU4_OK &&
                  eu4_live_metal_present(later_adapter, 0x2222, reason, sizeof reason) == EU4_OK,
              c, "later workload capture failed");
        Eu4Workload later_workload = {};
        Eu4LiveMetalReport later_report = {};
        eu4_live_metal_get_report(later_adapter, &later_report);
        const bool later_ok = later_report.workload_operations == 4 &&
            later_report.workload_sha256[0] != 0 &&
            later_report.frame_count == 1 && later_report.frames[0].index == 2 &&
            eu4_workload_load(later_dir.c_str(), &later_workload, reason, sizeof reason) == EU4_OK &&
            later_workload.operation_count == 4 &&
            later_workload.operations[3].kind == EU4_OP_FRAME &&
            eu4_workload_validate(&later_workload, reason, sizeof reason) == EU4_OK &&
            std::filesystem::is_regular_file(later_dir / "observations.json");
        check(later_ok, c, later_report.workload_problem[0] ? later_report.workload_problem :
              (reason[0] ? reason : "later workload predecessor or selection mismatch"));
        eu4_workload_release(&later_workload);
        eu4_live_metal_shutdown(&later_adapter);
    }

    // The shared capture window defaults to the same 30 s as GL and expires
    // before a selected frame can be published.
    const auto timeout_dir = std::filesystem::path(out_dir) / "timeout-workload";
    std::filesystem::create_directory(timeout_dir);
    std::string timeout_path = timeout_dir.string();
    Eu4LiveMetalConfig timeout_config = {};
    timeout_config.checkpoint_out_dir = timeout_path.c_str();
    timeout_config.present_indices[0] = 1;
    timeout_config.present_indices[1] = 2;
    timeout_config.present_count = 2;
    timeout_config.duration_ms = 100;
    Eu4LiveMetalAdapter *timeout_adapter = nullptr;
    check(eu4_live_metal_adopt(layer, &timeout_config, &timeout_adapter, reason, sizeof reason) == EU4_OK,
          c, "timeout workload adapter setup failed");
    if (timeout_adapter) {
        eu4_live_metal_set_backbuffer_size(timeout_adapter, 8, 4);
        uint32_t timeout_target = EU4_NO_TARGET;
        check(eu4_live_metal_default_target(timeout_adapter, &timeout_target, reason,
                                             sizeof reason) == EU4_OK,
              c, "timeout workload target setup failed");
        Eu4Operation timeout_clear = {};
        timeout_clear.kind = EU4_OP_CLEAR;
        timeout_clear.value.clear.target = timeout_target;
        timeout_clear.value.clear.mask = EU4_CLEAR_COLOR;
        timeout_clear.value.clear.color[3] = 1.0f;
        for (int i = 0; i < 4; ++i) timeout_clear.value.clear.state.color_mask[i] = 1;
        timeout_clear.value.clear.state.depth_func = 0x201u;
        timeout_clear.value.clear.state.viewport[2] = 8;
        timeout_clear.value.clear.state.viewport[3] = 4;
        timeout_clear.value.clear.state.gl_captured = true;
        check(eu4_live_metal_submit_op(timeout_adapter, &timeout_clear, reason,
                                       sizeof reason) == EU4_OK &&
                  eu4_live_metal_present(timeout_adapter, 0x3333, reason,
                                         sizeof reason) == EU4_OK,
              c, "timeout workload first frame failed");
        usleep(150000);
        timeout_clear.value.clear.color[1] = 1.0f;
        check(eu4_live_metal_submit_op(timeout_adapter, &timeout_clear, reason,
                                       sizeof reason) == EU4_OK &&
                  eu4_live_metal_present(timeout_adapter, 0x3333, reason,
                                         sizeof reason) == EU4_OK,
              c, "timeout workload second frame failed");
        Eu4LiveMetalReport timeout_report = {};
        eu4_live_metal_get_report(timeout_adapter, &timeout_report);
        check(timeout_report.deadline_exceeded && timeout_report.frame_count == 1,
              c, "Metal capture window expiry did not prevent the second selected frame");
        eu4_live_metal_shutdown(&timeout_adapter);
    }
    std::filesystem::remove_all(out_dir);
    if (g_failures == base) pass(c);
}

std::string digest_text(const void *bytes, size_t size) {
    char digest[65] = "";
    if (!eu4_sha256_bytes(bytes, size, digest)) return "";
    return digest;
}

std::string digest_file(const std::filesystem::path &path) {
    std::ifstream input(path, std::ios::binary);
    std::string body((std::istreambuf_iterator<char>(input)),
                     std::istreambuf_iterator<char>());
    return digest_text(body.data(), body.size());
}

void write_text_file(const std::filesystem::path &path, const std::string &body) {
    std::filesystem::create_directories(path.parent_path());
    std::ofstream(path, std::ios::binary) << body;
}

struct PreparedFixture {
    std::filesystem::path root;
    std::string association_sha;
};

PreparedFixture build_prepared_fixture(const std::string &engine_sha,
                                       const std::string &document_override = "",
                                       const std::string &vertex_override = "",
                                       bool synthetic = false,
                                       bool duplicate = false) {
    const std::string vertex = "vertex-source";
    const std::string fragment = "fragment-source";
    // Structural-admission fixture: the parser retains this MSL; the backend
    // copies it without compiling a pipeline. Compilation is not claimed here.
    const std::string msl = "// structural msl; not compiled by this control\n";
    const std::string vertex_sha = digest_text(vertex.data(), vertex.size());
    const std::string fragment_sha = digest_text(fragment.data(), fragment.size());
    const std::string msl_sha = digest_text(msl.data(), msl.size());
    const std::string vdigest = vertex_override.empty() ? vertex_sha : vertex_override;
    PreparedFixture fixture;
    fixture.root = std::filesystem::temp_directory_path() /
                   ("eu4-prepared-" + std::to_string(getpid()));
    std::filesystem::remove_all(fixture.root);
    std::filesystem::create_directories(fixture.root / "program-0");
    write_text_file(fixture.root / "program-0" / "vertex.metal", msl);
    write_text_file(fixture.root / "program-0" / "fragment.metal", msl);
    const std::string document = std::string("{\n") +
        "  \"format_version\": 2,\n" +
        "  \"stages\": {\n" +
        "    \"vertex\": {\"source\": \"vertex.metal\", \"entry_point\": \"vertex_main\", " +
        "\"original_sha256\": \"" + vertex_sha + "\", \"msl_sha256\": \"" + msl_sha + "\"},\n" +
        "    \"fragment\": {\"source\": \"fragment.metal\", \"entry_point\": \"fragment_main\", " +
        "\"original_sha256\": \"" + fragment_sha + "\", \"msl_sha256\": \"" + msl_sha + "\"}\n" +
        "  },\n" +
        "  \"attributes\": {\"in_POSITION\": {\"location\": 0, \"components\": 3}, " +
        "\"in_TEXCOORD0\": {\"location\": 1, \"components\": 2}},\n" +
        "  \"samplers\": []\n" +
        "}\n";
    write_text_file(fixture.root / "program-0" / "program.json", document);
    const std::string document_sha = document_override.empty()
        ? digest_file(fixture.root / "program-0" / "program.json")
        : document_override;
    const std::string entry = std::string("{\n") +
        "  \"program\": 0,\n" +
        "  \"artifact\": \"program-0/program.json\",\n" +
        "  \"document_sha256\": \"" + document_sha + "\",\n" +
        "  \"vertex_sha256\": \"" + vdigest + "\",\n" +
        "  \"fragment_sha256\": \"" + fragment_sha + "\",\n" +
        "  \"engine_attributes_sha256\": \"" + engine_sha + "\",\n" +
        "  \"storage_uniform_bound\": 0\n" +
        "}\n";
    const std::string association = std::string("{\n") +
        "  \"format_version\": 1,\n" +
        "  \"synthetic\": " + (synthetic ? "true" : "false") + ",\n" +
        "  \"programs\": [" + entry +
        (duplicate ? "," + entry : "") + "]\n}\n";
    write_text_file(fixture.root / "association.json", association);
    fixture.association_sha = digest_file(fixture.root / "association.json");
    return fixture;
}

void control_engine_resource_creation() {
    const char *c = "engine_resource_creation";
    const int base = g_failures;
    CAMetalLayer *layer = make_layer();
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    check(eu4_live_metal_adopt(layer, nullptr, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr, c, "adoption failed");
    if (adapter == nullptr) return;
    HostAlloc st;
    HostAlloc::cur = &st;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    GfxInitMetalState init = make_state(adapter, 8, 4);
    void *master = gfx_init_begin(&init);
    if (master == nullptr || gfx_init_fill(handle, &init, reason, sizeof reason) != 0) {
        check(false, c, "engine initialization failed");
        HostAlloc::cur = nullptr;
        return;
    }
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    const Eu4LiveSite *init_tex = find_site(sites, count, "_GfxInitializeTexture");
    const Eu4LiveSite *create_vb = find_site(sites, count, "_GfxCreateVertexBuffer");
    const Eu4LiveSite *destroy_vb = find_site(sites, count, "_GfxDestroyVertexBuffer");
    const Eu4LiveSite *create_ib = find_site(sites, count, "_GfxCreateIndexBuffer");
    const Eu4LiveSite *update_ib = find_site(sites, count, "_GfxUpdateIndexBuffer");
    const Eu4LiveSite *set_ib = find_site(sites, count, "_GfxSetIndexBuffer");
    const Eu4LiveSite *create_sampler = find_site(sites, count, "_GfxCreateSampler");
    const Eu4LiveSite *set_textures = find_site(sites, count, "_GfxSetTextures");
    const Eu4LiveSite *create_depth = find_site(sites, count, "_GfxCreateDepthStencilState");
    const Eu4LiveSite *destroy_depth = find_site(sites, count, "_GfxDestroyDepthStencilState");
    char report_path[PATH_MAX];
    scratch_report(report_path, "eu4-live-resource-report-");
    void *slot = master;
    uint8_t payload[12] = {1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12};
    uint32_t good_description[5] = {2, 2, 1, 9, 0};
    uint32_t bad_description[5] = {2, 2, 1, 10, 0};
    uint8_t image[0x20] = {};
    store_u32(image, 0, 0);
    store_u32(image, 4, 0);
    store_u32(image, 8, 2);
    store_u32(image, 0xc, 2);
    store_u32(image, 0x10, sizeof payload);
    void *image_data = payload;
    std::memcpy(image + 0x18, &image_data, sizeof image_data);
    uint8_t bad_texture_header[0x44] = {};
    NSDictionary *format_stop = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter, (__bridge void *)layer);
        reinterpret_cast<void (*)(void *, void *, const void *, const void *,
                                  uint32_t)>(init_tex->wrapper)(
            master, bad_texture_header, bad_description, image, 1);
    });
    static const uint8_t zero_header[0x44] = {};
    check(format_stop != nil &&
              [format_stop[@"boundary"] isEqual:@"_GfxInitializeTexture"] &&
              [format_stop[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
              std::memcmp(bad_texture_header, zero_header, sizeof zero_header) == 0 &&
              eu4_live_metal_lookup_texture(adapter, bad_texture_header) ==
                  EU4_NO_TEXTURE_INDEX,
          c, "an unsupported texture format must stop before mutation or registration");
    uint32_t mip_description[5] = {2, 2, 1, 11, 0};
    uint8_t mip_images[2 * 0x20] = {};
    uint8_t mip_payload0[16] = {};
    uint8_t mip_payload1[4] = {};
    void *mip_ptr0 = mip_payload0;
    void *mip_ptr1 = mip_payload1;
    store_u32(mip_images, 0, 0);
    store_u32(mip_images, 4, 0);
    store_u32(mip_images, 8, 2);
    store_u32(mip_images, 0xc, 2);
    store_u32(mip_images, 0x10, sizeof mip_payload0);
    std::memcpy(mip_images + 0x18, &mip_ptr0, sizeof mip_ptr0);
    store_u32(mip_images, 0x20, 1);
    store_u32(mip_images, 0x24, 0);
    store_u32(mip_images, 0x28, 1);
    store_u32(mip_images, 0x2c, 1);
    store_u32(mip_images, 0x30, sizeof mip_payload1);
    std::memcpy(mip_images + 0x38, &mip_ptr1, sizeof mip_ptr1);
    const uint8_t zero_texture[0x44] = {};
    auto reject_texture = [&](uint8_t *header_bytes, uint32_t *description,
                              uint8_t *images, uint32_t levels, const char *what) {
        NSDictionary *stop = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            reinterpret_cast<void (*)(void *, void *, const void *, const void *,
                                      uint32_t)>(init_tex->wrapper)(
                master, header_bytes, description, images, levels);
        });
        check(stop != nil && [stop[@"boundary"] isEqual:@"_GfxInitializeTexture"] &&
                  std::memcmp(header_bytes, zero_texture, sizeof zero_texture) == 0 &&
                  eu4_live_metal_lookup_texture(adapter, header_bytes) ==
                      EU4_NO_TEXTURE_INDEX,
              c, what);
    };
    uint8_t bad_base[0x44] = {};
    uint32_t bad_base_description[5] = {4, 2, 1, 11, 0};
    reject_texture(bad_base, bad_base_description, mip_images, 2,
                   "a base level that disagrees with the descriptor must be refused");
    uint8_t bad_face[0x44] = {};
    uint8_t face_images[2 * 0x20] = {};
    std::memcpy(face_images, mip_images, sizeof face_images);
    store_u32(face_images, 4, 1);
    reject_texture(bad_face, mip_description, face_images, 2,
                   "a non-zero second image-record field must be refused");
    uint8_t bad_chain[0x44] = {};
    uint8_t chain_images[2 * 0x20] = {};
    std::memcpy(chain_images, mip_images, sizeof chain_images);
    store_u32(chain_images, 0x28, 2);
    reject_texture(bad_chain, mip_description, chain_images, 2,
                   "a non-halving mip sequence must be refused");
    uint8_t repeated_images[3 * 0x20] = {};
    std::memcpy(repeated_images, mip_images, 2 * 0x20);
    store_u32(repeated_images, 0x40, 2);
    store_u32(repeated_images, 0x44, 0);
    store_u32(repeated_images, 0x48, 1);
    store_u32(repeated_images, 0x4c, 1);
    store_u32(repeated_images, 0x50, sizeof mip_payload1);
    std::memcpy(repeated_images + 0x58, &mip_ptr1, sizeof mip_ptr1);
    uint8_t repeated_header[0x44] = {};
    reject_texture(repeated_header, mip_description, repeated_images, 3,
                   "a repeated terminal 1x1 mip level must be refused");
    const long page = sysconf(_SC_PAGESIZE);
    void *mapped = mmap(nullptr, static_cast<size_t>(page) * 3,
                        PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0);
    check(mapped != MAP_FAILED, c, "cannot allocate the unmapped-gap control");
    if (mapped != MAP_FAILED) {
        auto *bytes = static_cast<uint8_t *>(mapped);
        const bool gap_ready = munmap(bytes + page, static_cast<size_t>(page)) == 0;
        check(gap_ready, c, "cannot create the unmapped-gap control");
        if (gap_ready) {
            NSDictionary *gap_stop = catch_stop(true, true, true, report_path, [&] {
                eu4_live_test_set_witness(master, &slot, init.window, adapter, (__bridge void *)layer);
                reinterpret_cast<void *(*)(void *, const void *, uint32_t, uint32_t,
                                           uint32_t, const char *)>(create_vb->wrapper)(
                    master, bytes + page - 8, 4, 4, 1, "gap");
            });
            check(gap_stop != nil &&
                      [gap_stop[@"boundary"] isEqual:@"_GfxCreateVertexBuffer"] &&
                      [gap_stop[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"],
                  c, "a payload range crossing an unmapped gap must be refused");
        }
        munmap(mapped, static_cast<size_t>(page) * 3);
    }
    catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter, (__bridge void *)layer);
        const uint16_t init_indices[4] = {0, 1, 2, 3};
        const uint16_t updated_indices[4] = {3, 2, 1, 0};
        void *ib = reinterpret_cast<void *(*)(void *, const void *, uint32_t)>(
            create_ib->wrapper)(master, init_indices, 4);
        Eu4LiveMetalReport before_ib = {}, after_ib = {}, after_noop = {};
        eu4_live_metal_get_report(adapter, &before_ib);
        reinterpret_cast<void (*)(void *, const void *, const void *, int32_t)>(
            update_ib->wrapper)(master, ib, updated_indices, -1);
        eu4_live_metal_get_report(adapter, &after_ib);
        uint32_t unallocated_ib[2] = {4, 0};
        reinterpret_cast<void (*)(void *, const void *, const void *, int32_t)>(
            update_ib->wrapper)(master, unallocated_ib, updated_indices, -1);
        eu4_live_metal_get_report(adapter, &after_noop);
        check(ib != nullptr && read_u32(ib, 4) == 0u &&
                  after_ib.ops_executed == before_ib.ops_executed + 1u &&
                  after_noop.ops_executed == after_ib.ops_executed,
              c, "index-buffer index 0 update dropped or unallocated handle failed to no-op");
        check(set_ib != nullptr && set_ib->kind != nullptr &&
                  std::string(set_ib->kind) == "replacement",
              c, "_GfxSetIndexBuffer must be installed as a Metal replacement");
        if (ib != nullptr && set_ib != nullptr) {
            const uint32_t saved_index_count = read_u32(master, 0x68);
            const uint32_t unrelated_master = read_u32(master, 0x30);
            uint8_t ib_bytes[8] = {};
            std::memcpy(ib_bytes, ib, sizeof ib_bytes);
            store_u32(static_cast<uint8_t *>(master), 0x68, 0u);
            reinterpret_cast<void (*)(void *, void *)>(set_ib->wrapper)(
                master, ib);
            check(read_u32(master, 0x68) == 4u &&
                      std::memcmp(ib, ib_bytes, sizeof ib_bytes) == 0 &&
                      read_u32(master, 0x30) == unrelated_master &&
                      eu4_live_metal_bound_index_buffer(adapter) == 0u,
                  c, "SetIndexBuffer did not bind canonical index 0 or store the master count");
            store_u32(static_cast<uint8_t *>(master), 0x68, 0x13579bdfu);
            reinterpret_cast<void (*)(void *, void *)>(set_ib->wrapper)(
                master, nullptr);
            check(read_u32(master, 0x68) == 0x13579bdfu &&
                      eu4_live_metal_bound_index_buffer(adapter) == 0u,
                  c, "null SetIndexBuffer must be a no-op");
            store_u32(static_cast<uint8_t *>(master), 0x68, saved_index_count);
        }
        if (ib != nullptr) {
            check(eu4_live_metal_destroy_buffer(adapter, ib, reason,
                                                sizeof reason) == EU4_OK,
                  c, "index-buffer teardown failed");
            check(eu4_live_metal_bound_index_buffer(adapter) == EU4_NO_BUFFER,
                  c, "destroying the bound index buffer must clear the adapter binding");
            ::operator delete(ib);
        }
        auto create_buffer = reinterpret_cast<void *(*)(void *, const void *,
                                                        uint32_t, uint32_t,
                                                        uint32_t, const char *)>(
            create_vb->wrapper);
        void *vertex_buffer = create_buffer(master, payload, 3, 4, 1, "test");
        check(vertex_buffer != nullptr, c,
              "initialized vertex-buffer creation failed");
        if (vertex_buffer != nullptr) {
            reinterpret_cast<void (*)(void *)>(destroy_vb->wrapper)(vertex_buffer);
        }
        auto *texture = static_cast<uint8_t *>(::operator new(0x44));
        std::memset(texture, 0, 0x44);
        auto initialize_texture = reinterpret_cast<void (*)(void *, void *,
                                                            const void *,
                                                            const void *, uint32_t)>(
            init_tex->wrapper);
        initialize_texture(master, texture, good_description, image, 1);
        uint32_t texture_index = read_u32(texture, 4);
        check(texture_index != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, texture) == texture_index &&
                  read_u32(texture, 0x28) == 2 && read_u32(texture, 0x2c) == 2 &&
                  read_u32(texture, 0x30) == 9 && read_u32(texture, 0x34) == 3,
              c, "BGR24 texture header or registration mismatch");

        auto *mip_texture = static_cast<uint8_t *>(::operator new(0x44));
        std::memset(mip_texture, 0, 0x44);
        initialize_texture(master, mip_texture, mip_description, mip_images, 2);
        check(read_u32(mip_texture, 4) != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, mip_texture) ==
                      read_u32(mip_texture, 4) &&
                  read_u32(mip_texture, 0x1c) == 0x8058u &&
                  read_u32(mip_texture, 0x34) == 4 &&
                  eu4_live_metal_texture_is_projected(adapter, mip_texture) &&
                  eu4_live_metal_lookup_texture(adapter, mip_texture) ==
                      read_u32(mip_texture, 4) &&
                  eu4_live_metal_lookup_sampleable_texture(adapter, mip_texture) ==
                      read_u32(mip_texture, 4),
              c, "mipmapped texture projection or base-level sampleability mismatch");
        ::operator delete(mip_texture);
        uint32_t luminance_description[5] = {2, 2, 1, 16, 0};
        uint8_t luminance_pixels[4] = {12, 85, 170, 255};
        uint8_t luminance_image[0x20] = {};
        store_u32(luminance_image, 0, 0);
        store_u32(luminance_image, 4, 0);
        store_u32(luminance_image, 8, 2);
        store_u32(luminance_image, 0xc, 2);
        store_u32(luminance_image, 0x10, sizeof luminance_pixels);
        void *luminance_ptr = luminance_pixels;
        std::memcpy(luminance_image + 0x18, &luminance_ptr, sizeof luminance_ptr);
        uint8_t luminance_texture[0x44] = {};
        initialize_texture(master, luminance_texture, luminance_description,
                           luminance_image, 1);
        check(read_u32(luminance_texture, 4) != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, luminance_texture) ==
                      read_u32(luminance_texture, 4) &&
                  read_u32(luminance_texture, 0x1c) == 0x1909u &&
                  read_u32(luminance_texture, 0x20) == 0x1909u &&
                  read_u32(luminance_texture, 0x24) == 0x1401u &&
                  read_u32(luminance_texture, 0x28) == 2 &&
                  read_u32(luminance_texture, 0x2c) == 2 &&
                  read_u32(luminance_texture, 0x30) == 16 &&
                  read_u32(luminance_texture, 0x34) == 1 &&
                  read_u32(luminance_texture, 0x38) == 2 &&
                  read_u32(luminance_texture, 0x3c) == 2 &&
                  read_u32(luminance_texture, 0x40) == 1,
              c, "luminance texture format mapping or registration mismatch");
        uint32_t bc1_description[5] = {4, 4, 1, 1, 0};
        uint8_t bc1_payload0[8] = {};
        uint8_t bc1_payload1[8] = {};
        uint8_t bc1_payload2[8] = {};
        uint8_t bc1_images[3 * 0x20] = {};
        const uint32_t bc1_sizes[3] = {8, 8, 8};
        const uint32_t bc1_shapes[3][2] = {{4, 4}, {2, 2}, {1, 1}};
        uint8_t *const bc1_payloads[3] = {
            bc1_payload0, bc1_payload1, bc1_payload2};
        for (uint32_t level = 0; level < 3; level++) {
            uint8_t *record = bc1_images + level * 0x20;
            store_u32(record, 0, level);
            store_u32(record, 4, 0);
            store_u32(record, 8, bc1_shapes[level][0]);
            store_u32(record, 0xc, bc1_shapes[level][1]);
            store_u32(record, 0x10, bc1_sizes[level]);
            void *bc1_ptr = bc1_payloads[level];
            std::memcpy(record + 0x18, &bc1_ptr, sizeof bc1_ptr);
        }
        uint8_t bc1_texture[0x44] = {};
        initialize_texture(master, bc1_texture, bc1_description, bc1_images, 3);
        const uint32_t bc1_index = read_u32(bc1_texture, 4);
        check(bc1_index != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, bc1_texture) ==
                      bc1_index &&
                  read_u32(bc1_texture, 0x1c) == 0x83f1u &&
                  read_u32(bc1_texture, 0x20) == 0 &&
                  read_u32(bc1_texture, 0x24) == 0 &&
                  read_u32(bc1_texture, 0x28) == 4 &&
                  read_u32(bc1_texture, 0x2c) == 4 &&
                  read_u32(bc1_texture, 0x30) == 1 &&
                  read_u32(bc1_texture, 0x34) == 0 &&
                  read_u32(bc1_texture, 0x38) == 4 &&
                  read_u32(bc1_texture, 0x3c) == 4 &&
                  eu4_live_metal_texture_is_projected(adapter, bc1_texture) &&
                  eu4_live_metal_lookup_sampleable_texture(
                      adapter, bc1_texture) == bc1_index,
              c, "BC1 mip-chain mapping or projection mismatch");
        uint8_t compressed_headers[5][0x44] = {};
        const uint32_t compressed_internal[6] = {
            0x83f1u, 0x8c4du, 0x83f2u, 0x8c4eu, 0x83f3u, 0x8c4fu};
        for (uint32_t fmt = 2; fmt <= 6; fmt++) {
            uint32_t compressed_description[5] = {2, 2, 1, fmt, 0};
            const uint32_t compressed_size = fmt <= 2 ? 8u : 16u;
            uint8_t compressed_payload[16] = {};
            uint8_t compressed_image[0x20] = {};
            store_u32(compressed_image, 0, 0);
            store_u32(compressed_image, 4, 0);
            store_u32(compressed_image, 8, 2);
            store_u32(compressed_image, 0xc, 2);
            store_u32(compressed_image, 0x10, compressed_size);
            void *compressed_ptr = compressed_payload;
            std::memcpy(compressed_image + 0x18, &compressed_ptr,
                        sizeof compressed_ptr);
            uint8_t *compressed_header = compressed_headers[fmt - 2];
            initialize_texture(master, compressed_header,
                               compressed_description, compressed_image, 1);
            const uint32_t compressed_index = read_u32(compressed_header, 4);
            check(compressed_index != EU4_NO_TEXTURE_INDEX &&
                      eu4_live_metal_lookup_texture(adapter, compressed_header) ==
                          compressed_index &&
                      read_u32(compressed_header, 0x1c) ==
                          compressed_internal[fmt - 1] &&
                      read_u32(compressed_header, 0x30) == fmt &&
                      read_u32(compressed_header, 0x34) ==
                          (fmt <= 2 ? 0u : 1u) &&
                      eu4_live_metal_lookup_sampleable_texture(
                          adapter, compressed_header) == compressed_index,
                  c, "compressed S3TC texture format mapping mismatch");
        }
        uint32_t cube_description[5] = {4, 4, 2, 1, 1};
        uint8_t cube_payload0[6][8] = {};
        uint8_t cube_payload1[6][8] = {};
        uint8_t cube_images[12 * 0x20] = {};
        for (uint32_t face = 0; face < 6; face++) {
            for (uint32_t level = 0; level < 2; level++) {
                uint8_t *record =
                    cube_images + (face * 2 + level) * 0x20;
                store_u32(record, 0, level);
                store_u32(record, 4, face);
                const uint32_t side = level == 0 ? 4u : 2u;
                store_u32(record, 8, side);
                store_u32(record, 0xc, side);
                store_u32(record, 0x10, 8);
                void *cube_ptr = level == 0 ? cube_payload0[face]
                                            : cube_payload1[face];
                std::memcpy(record + 0x18, &cube_ptr, sizeof cube_ptr);
            }
        }
        uint8_t cube_texture[0x44] = {};
        initialize_texture(master, cube_texture, cube_description, cube_images,
                           12);
        const uint32_t cube_index = read_u32(cube_texture, 4);
        check(cube_index != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, cube_texture) ==
                      cube_index &&
                  read_u32(cube_texture, 0x18) == 1 &&
                  read_u32(cube_texture, 0x1c) == 0x83f1u &&
                  read_u32(cube_texture, 0x28) == 4 &&
                  read_u32(cube_texture, 0x2c) == 4 &&
                  read_u32(cube_texture, 0x30) == 1 &&
                  read_u32(cube_texture, 0x34) == 0 &&
                  read_u32(cube_texture, 0x38) == 4 &&
                  read_u32(cube_texture, 0x3c) == 4 &&
                  read_u32(cube_texture, 0x40) == 2 &&
                  eu4_live_metal_texture_is_projected(adapter, cube_texture) &&
                  eu4_live_metal_lookup_sampleable_texture(
                      adapter, cube_texture) == cube_index,
              c, "projected BC1 cube texture mapping mismatch");
        uint32_t cube_rgba_description[5] = {2, 2, 1, 11, 1};
        uint8_t cube_rgba_payload[6][16] = {};
        uint8_t cube_rgba_images[6 * 0x20] = {};
        for (uint32_t face = 0; face < 6; face++) {
            uint8_t *record = cube_rgba_images + face * 0x20;
            store_u32(record, 0, 0);
            store_u32(record, 4, face);
            store_u32(record, 8, 2);
            store_u32(record, 0xc, 2);
            store_u32(record, 0x10, 16);
            void *cube_rgba_ptr = cube_rgba_payload[face];
            std::memcpy(record + 0x18, &cube_rgba_ptr, sizeof cube_rgba_ptr);
        }
        uint8_t cube_rgba_texture[0x44] = {};
        initialize_texture(master, cube_rgba_texture, cube_rgba_description,
                           cube_rgba_images, 6);
        const uint32_t cube_rgba_index = read_u32(cube_rgba_texture, 4);
        check(cube_rgba_index != EU4_NO_TEXTURE_INDEX &&
                  eu4_live_metal_lookup_texture(adapter, cube_rgba_texture) ==
                      cube_rgba_index &&
                  read_u32(cube_rgba_texture, 0x18) == 1 &&
                  read_u32(cube_rgba_texture, 0x1c) == 0x8058u &&
                  read_u32(cube_rgba_texture, 0x20) == 0x80e1u &&
                  read_u32(cube_rgba_texture, 0x24) == 0x1401u &&
                  read_u32(cube_rgba_texture, 0x30) == 11 &&
                  read_u32(cube_rgba_texture, 0x34) == 4 &&
                  read_u32(cube_rgba_texture, 0x40) == 1 &&
                  !eu4_live_metal_texture_is_projected(adapter,
                                                       cube_rgba_texture) &&
                  eu4_live_metal_lookup_sampleable_texture(
                      adapter, cube_rgba_texture) == cube_rgba_index,
              c, "single-level BGRA cube texture mapping mismatch");

        check(create_depth != nullptr && destroy_depth != nullptr,
              c, "depth-state creation and destruction sites must be present");
        if (create_depth != nullptr && destroy_depth != nullptr) {
            uint32_t depth_description[10] = {1, 1, 3, 0, UINT32_MAX,
                                              UINT32_MAX, 0, 0, 0, 7};
            auto call_create_depth = reinterpret_cast<void *(*)(void *, const void *)>(
                create_depth->wrapper);
            auto call_destroy_depth = reinterpret_cast<void (*)(void *)>(
                destroy_depth->wrapper);
            void *states[80] = {};
            bool unique = true;
            for (size_t i = 0; i < 80; i++) {
                states[i] = call_create_depth(master, depth_description);
                if (states[i] == nullptr) unique = false;
                for (size_t j = 0; j < i && unique; j++) {
                    if (states[j] == states[i]) unique = false;
                }
            }
            check(unique, c,
                  "created-state ownership must grow beyond sixty-four records");
            for (size_t i = 0; i < 80; i++) {
                if (states[i] != nullptr) call_destroy_depth(states[i]);
            }
        }
        uint8_t sampler_info[0x28] = {};
        store_u32(sampler_info, 0x10, 1);
        store_u32(sampler_info, 0x14, 1);
        store_u32(sampler_info, 0x18, 1);
        store_u32(sampler_info, 0x1c, 1);
        store_u32(sampler_info, 0x20, 1);
        store_u32(sampler_info, 0x24, 1);
        auto call_create_sampler = reinterpret_cast<void *(*)(void *, const void *)>(
            create_sampler->wrapper);
        void *sampler = call_create_sampler(master, sampler_info);
        float anisotropy = 0.0f;
        if (sampler != nullptr) {
            std::memcpy(&anisotropy, static_cast<uint8_t *>(sampler) + 0x14, 4);
        }
        check(sampler != nullptr && anisotropy == 1.0f &&
                  read_u32(sampler, 0x18) == 0x8370u &&
                  read_u32(sampler, 0x1c) == 0x8370u &&
                  read_u32(sampler, 0x20) == 0x2600u &&
                  read_u32(sampler, 0x24) == 0x2600u &&
                  read_u32(sampler, 0x28) == 0x2700u,
              c, "sampler header translation mismatch");
        if (set_textures != nullptr && sampler != nullptr) {
            void *master_slot = master;
            void *texture_list[1] = {texture};
            void *sampler_list[1] = {sampler};
            auto bind_texture = reinterpret_cast<void (*)(
                void *, uint32_t, void *const *, uint32_t, uint32_t,
                void *const *)>(set_textures->wrapper);
            bind_texture(&master_slot, 1, texture_list, 1, 0, sampler_list);
            Eu4LiveMetalTextureBinding binding = {};
            check(read_u32(texture, 0) == read_u32(sampler, 0) &&
                      eu4_live_metal_get_texture_binding(adapter, 0, &binding) &&
                      binding.bound && binding.texture_index == texture_index &&
                      binding.sampler_header == sampler,
                  c, "SetTextures did not record the Metal texture binding");
            bind_texture(&master_slot, 1, texture_list, 1, 0, nullptr);
            Eu4LiveMetalTextureBinding unbound = {};
            check(read_u32(texture, 0) == read_u32(sampler, 0) &&
                      eu4_live_metal_get_texture_binding(adapter, 0, &unbound) &&
                      unbound.bound && unbound.texture_index == texture_index &&
                      unbound.sampler_header == nullptr,
                  c, "null-sampler SetTextures did not preserve the texture cache signature");
        }
        ::operator delete(texture);
        if (sampler != nullptr) ::operator delete(sampler);
    });
    check(g_stop_caught == 0, c,
          "positive resource creation stopped unexpectedly");
    if (set_ib != nullptr) {
        const uint32_t saved_index_count = read_u32(master, 0x68);
        store_u32(static_cast<uint8_t *>(master), 0x68, 0x2468ace0u);
        uint8_t foreign_ib[8] = {};
        store_u32(foreign_ib, 0, 4);
        store_u32(foreign_ib, 4, 0x55);
        NSDictionary *set_ib_stop = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            reinterpret_cast<void (*)(void *, void *)>(set_ib->wrapper)(
                master, foreign_ib);
        });
        check(set_ib_stop != nil &&
                  [set_ib_stop[@"boundary"] isEqual:@"_GfxSetIndexBuffer"] &&
                  [set_ib_stop[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
                  read_u32(master, 0x68) == 0x2468ace0u &&
                  eu4_live_metal_bound_index_buffer(adapter) == EU4_NO_BUFFER,
              c, "an unregistered index buffer must be refused without master or binding mutation");
        store_u32(static_cast<uint8_t *>(master), 0x68, saved_index_count);
    }
    const Eu4LiveSite *create_shader = find_site(sites, count, "_GfxCreateShader");
    const Eu4LiveSite *layout_site = find_site(
        sites, count, "_GfxAddVertexLayout callsite");
    void *layout_shader = nullptr;
    NSDictionary *layout_stop = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                  (__bridge void *)layer);
        layout_shader = reinterpret_cast<void *(*)(void *)>(
            create_shader->wrapper)(master);
        auto *header = static_cast<uint8_t *>(layout_shader);
        const void *occupied = reinterpret_cast<const void *>(1);
        std::memcpy(header + 0x10, &occupied, sizeof occupied);
        store_u32(header, 0x18, 1);
        uint8_t elements[0x40] = {};
        store_u32(elements, 8, 7);
        reinterpret_cast<void (*)(void *, void *, const void *)>(
            layout_site->wrapper)(master, layout_shader, elements);
    });
    check(layout_stop != nil &&
              [layout_stop[@"boundary"] isEqual:@"_GfxAddVertexLayout"] &&
              [layout_stop[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
              [[[layout_stop[@"events"] lastObject][@"reason"] description]
                  containsString:@"already populated"],
          c, "a populated engine layout must be refused before the original writer");
    /* The adapter registry retains the header identity; the host does not
     * destroy it in this bounded control. */
    const Eu4LiveSite *link_site = find_site(sites, count, "_GfxLinkShader");
    uint8_t unregistered[0x78] = {};
    const void *invalid_layout = reinterpret_cast<const void *>(1);
    std::memcpy(unregistered + 0x10, &invalid_layout, sizeof invalid_layout);
    store_u32(unregistered, 0x18, 1);
    uint8_t unregistered_elements[0x40] = {};
    store_u32(unregistered_elements, 8, 7);
    NSDictionary *unregistered_link = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                  (__bridge void *)layer);
        reinterpret_cast<int (*)(void *, void *)>(link_site->wrapper)(
            master, unregistered);
    });
    check(unregistered_link != nil &&
              [unregistered_link[@"boundary"] isEqual:@"_GfxLinkShader"] &&
              [[[unregistered_link[@"events"] lastObject][@"reason"] description]
                  containsString:@"link reached"],
          c, "an unregistered link header must be refused before layout decoding");
    NSDictionary *unregistered_layout = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                  (__bridge void *)layer);
        reinterpret_cast<void (*)(void *, void *, const void *)>(
            layout_site->wrapper)(master, unregistered, unregistered_elements);
    });
    check(unregistered_layout != nil &&
              [unregistered_layout[@"boundary"] isEqual:@"_GfxAddVertexLayout"] &&
              [[[unregistered_layout[@"events"] lastObject][@"reason"] description]
                  containsString:@"unregistered"],
          c, "an unregistered layout header must be refused before header decoding");

    const std::string vertex_text = "vertex-source";
    const std::string fragment_text = "fragment-source";
    const std::string engine_line =
        "in_POSITION|0|0|3|5126|0|0|0|0\n"
        "in_TEXCOORD%d|0|1|2|5126|12|0|0|0\n";
    const std::string engine_sha = digest_text(engine_line.data(), engine_line.size());
    uint8_t positive_record[2 * 0x28] = {};
    const char *position_name = "in_POSITION";
    const char *texcoord_name = "in_TEXCOORD%d";
    std::memcpy(positive_record, &position_name, sizeof position_name);
    store_u32(positive_record, 8, 0);
    store_u32(positive_record, 0xc, 0);
    store_u32(positive_record, 0x10, 3);
    store_u32(positive_record, 0x14, 5126);
    store_u32(positive_record, 0x18, 0);
    store_u32(positive_record, 0x1c, 0);
    std::memcpy(positive_record + 0x28, &texcoord_name, sizeof texcoord_name);
    store_u32(positive_record + 0x28, 8, 0);
    store_u32(positive_record + 0x28, 0xc, 1);
    store_u32(positive_record + 0x28, 0x10, 2);
    store_u32(positive_record + 0x28, 0x14, 5126);
    store_u32(positive_record + 0x28, 0x18, 12);
    store_u32(positive_record + 0x28, 0x1c, 0);
    auto make_shader = [&](uint8_t *record) -> uint8_t * {
        auto *header = static_cast<uint8_t *>(
            reinterpret_cast<void *(*)(void *)>(create_shader->wrapper)(master));
        char digest[65] = "";
        char reason[192] = "";
        if (eu4_live_metal_shader_add_stage(
                adapter, header, true,
                reinterpret_cast<const uint8_t *>(vertex_text.data()),
                vertex_text.size(), digest, sizeof digest, reason, sizeof reason) !=
                EU4_OK ||
            eu4_live_metal_shader_add_stage(
                adapter, header, false,
                reinterpret_cast<const uint8_t *>(fragment_text.data()),
                fragment_text.size(), digest, sizeof digest, reason, sizeof reason) !=
                EU4_OK) {
            return nullptr;
        }
        std::memcpy(header + 0x10, &record, sizeof record);
        store_u32(header, 0x18, 2);
        return header;
    };
    PreparedFixture positive = build_prepared_fixture(engine_sha);
    std::string positive_dir = positive.root.string();
    void *positive_header = nullptr;
    NSDictionary *positive_stop = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                  (__bridge void *)layer);
        eu4_live_test_set_prepared(positive_dir.c_str(),
                                   positive.association_sha.c_str());
        positive_header = make_shader(positive_record);
        int linked = reinterpret_cast<int (*)(void *, void *)>(
            link_site->wrapper)(master, positive_header);
        check(linked == 1 && read_u32(positive_header, 4) == 1 &&
                  read_u32(positive_header, 8) == 1 &&
                  read_u32(positive_header, 0x1c) == 0xffffffffu &&
                  read_u32(positive_header, 0x34) == 0xffffffffu &&
                  !eu4_live_metal_shader_ready(adapter, positive_header),
              c, "the positive prepared association did not admit a shader");
    });
    check(positive_stop == nil, c,
          "the positive prepared admission stopped unexpectedly");

    if (positive_header != nullptr) {
        NSDictionary *repeat = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            eu4_live_test_set_prepared(positive_dir.c_str(),
                                       positive.association_sha.c_str());
            reinterpret_cast<int (*)(void *, void *)>(link_site->wrapper)(
                master, positive_header);
        });
        check(repeat != nil && [repeat[@"boundary"] isEqual:@"_GfxLinkShader"] &&
                  [[[repeat[@"events"] lastObject][@"reason"] description]
                      containsString:@"after link"],
              c, "a repeated prepared link must be refused because it is already linked");
    }
    if (positive_header != nullptr) {
        uint8_t *execution_header = make_shader(positive_record);
        eu4_live_test_set_fault(5);
        NSDictionary *execution_stop = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            eu4_live_test_set_prepared(positive_dir.c_str(),
                                       positive.association_sha.c_str());
            reinterpret_cast<int (*)(void *, void *)>(link_site->wrapper)(
                master, execution_header);
        });
        eu4_live_test_set_fault(0);
        check(execution_stop != nil &&
                  [execution_stop[@"boundary_kind"] isEqual:@"execution_failed"],
              c, "a backend execution failure must be classified as execution_failed");
    }
    std::filesystem::remove_all(positive.root);

    uint8_t negative_record[2 * 0x28] = {};
    std::memcpy(negative_record, positive_record, sizeof negative_record);
    uint8_t *negative_header = nullptr;
    NSDictionary *negative_setup = catch_stop(true, true, true, report_path, [&] {
        eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                  (__bridge void *)layer);
        negative_header = make_shader(negative_record);
    });
    check(negative_setup == nil && negative_header != nullptr, c,
          "the negative prepared shader setup failed");

    const std::string zeros(64, '0');
    auto reject_fixture = [&](const PreparedFixture &fixture,
                              uint8_t *layout_record, const char *what,
                              const char *reason_text) {
        std::string directory = fixture.root.string();
        NSDictionary *stop = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            eu4_live_test_set_prepared(directory.c_str(),
                                       fixture.association_sha.c_str());
            std::memcpy(negative_header + 0x10, &layout_record,
                        sizeof layout_record);
            reinterpret_cast<int (*)(void *, void *)>(link_site->wrapper)(
                master, negative_header);
        });
        check(stop != nil && [stop[@"boundary"] isEqual:@"_GfxLinkShader"] &&
                  [[[stop[@"events"] lastObject][@"reason"] description]
                      containsString:@(reason_text)] &&
                  read_u32(negative_header, 4) == 0 &&
                  read_u32(negative_header, 8) == 0 &&
                  eu4_live_metal_shader_ready(adapter, negative_header),
              c, what);
    };
    PreparedFixture bad_document = build_prepared_fixture(engine_sha, zeros);
    reject_fixture(bad_document, negative_record,
                   "a wrong prepared document digest must be refused", "sha256");
    std::filesystem::remove_all(bad_document.root);
    PreparedFixture bad_stage = build_prepared_fixture(engine_sha, "", zeros);
    reject_fixture(bad_stage, negative_record,
                   "a wrong prepared stage digest must be refused", "disagrees");
    std::filesystem::remove_all(bad_stage.root);
    PreparedFixture bad_interface = build_prepared_fixture(zeros);
    reject_fixture(bad_interface, negative_record,
                   "a wrong prepared interface digest must be refused",
                   "no prepared program matches");
    std::filesystem::remove_all(bad_interface.root);
    std::memcpy(negative_record, positive_record, sizeof negative_record);
    PreparedFixture synthetic = build_prepared_fixture(
        engine_sha, "", "", true, false);
    reject_fixture(synthetic, negative_record,
                   "a synthetic association must be refused live", "synthetic");
    std::filesystem::remove_all(synthetic.root);
    PreparedFixture duplicate = build_prepared_fixture(
        engine_sha, "", "", false, true);
    reject_fixture(duplicate, negative_record,
                   "a duplicate association must be refused", "duplicates");
    std::filesystem::remove_all(duplicate.root);
    eu4_live_test_set_state(false, false, false, nullptr);
    gfx_init_teardown(&slot, &init);
    HostAlloc::cur = nullptr;
    std::remove(report_path);
    if (g_failures == base) pass(c);
}

void control_shader_registry_and_projection() {
    const char *c = "shader_registry_and_projection";
    const int base = g_failures;
    CAMetalLayer *layer = make_layer();
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    check(eu4_live_metal_adopt(layer, nullptr, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr, c, "adoption failed");
    if (adapter == nullptr) return;
    uint8_t headers[35][0x78] = {};
    uint32_t slots[35] = {};
    uint32_t pending = UINT32_MAX;
    check(eu4_live_metal_reserve_shader(adapter, &pending, reason, sizeof reason) ==
              EU4_OK && pending == 0,
          c, "an unpublished reservation must be cancellable");
    eu4_live_metal_cancel_shader(adapter, pending);
    pending = UINT32_MAX;
    check(eu4_live_metal_reserve_shader(adapter, &pending, reason, sizeof reason) ==
              EU4_OK && pending == 0,
          c, "a cancelled reservation must be reusable");
    eu4_live_metal_cancel_shader(adapter, pending);
    uint32_t slot = 0;
    check(eu4_live_metal_reserve_shader(adapter, &slot, reason, sizeof reason) == EU4_OK &&
              slot == 0 && eu4_live_metal_publish_shader(adapter, slot, headers[0],
                                                          reason, sizeof reason) == EU4_OK,
          c, "reserve-before-allocate publication failed");
    uint8_t vertex[] = "vertex-source";
    uint8_t fragment[] = "fragment-source";
    char digest[65] = "";
    check(eu4_live_metal_shader_add_stage(adapter, headers[0], true, vertex,
                                           sizeof vertex, digest, sizeof digest,
                                           reason, sizeof reason) == EU4_OK &&
              digest[0] != 0,
          c, "vertex stage admission failed");
    check(eu4_live_metal_shader_add_stage(adapter, headers[0], true, vertex,
                                           sizeof vertex, digest, sizeof digest,
                                           reason, sizeof reason) != EU4_OK,
          c, "a duplicate stage addition must be refused");
    check(eu4_live_metal_shader_add_stage(adapter, headers[0], false, fragment,
                                           sizeof fragment, digest, sizeof digest,
                                           reason, sizeof reason) == EU4_OK,
          c, "fragment stage admission failed");
    uint8_t second[0x78] = {};
    uint32_t second_slot = 0;
    check(eu4_live_metal_reserve_shader(adapter, &second_slot, reason,
                                         sizeof reason) == EU4_OK &&
              eu4_live_metal_publish_shader(adapter, second_slot, second, reason,
                                             sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_add_stage(adapter, second, true, vertex,
                                               sizeof vertex, digest,
                                               sizeof digest, reason,
                                               sizeof reason) == EU4_OK,
          c, "second shader reservation failed");
    check(!eu4_live_metal_shader_ready(adapter, second),
          c, "link readiness must require both stages");
    check(eu4_live_metal_shader_add_stage(adapter, second, false, fragment,
                                           sizeof fragment, digest, sizeof digest,
                                           reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_ready(adapter, second),
          c, "second fragment stage admission failed");
    Eu4MetalProgram invalid = {};
    uint32_t program = EU4_NO_PROGRAM;
    eu4_live_test_set_fault(5);
    check(eu4_live_metal_shader_link(adapter, second, &invalid, &program, reason,
                                      sizeof reason) != EU4_OK &&
              eu4_live_metal_shader_ready(adapter, second),
          c, "failed backend admission must not publish a linked shader");
    eu4_live_test_set_fault(0);
    check(eu4_live_metal_shader_link(adapter, second, &invalid, &program, reason,
                                      sizeof reason) != EU4_OK &&
              eu4_live_metal_shader_ready(adapter, second),
          c, "an invalid prepared program must not publish a linked shader");

    for (int i = 2; i < 34; i++) {
        check(eu4_live_metal_reserve_shader(adapter, &slots[i], reason,
                                             sizeof reason) == EU4_OK &&
                  slots[i] == static_cast<uint32_t>(i) &&
                  eu4_live_metal_publish_shader(adapter, slots[i], headers[i],
                                                 reason, sizeof reason) == EU4_OK,
              c, "shader registry growth beyond eight records failed");
    }
    eu4_live_metal_cancel_shader(adapter, slots[33]);
    uint32_t overflow = 0;
    check(eu4_live_metal_reserve_shader(adapter, &overflow, reason,
                                         sizeof reason) == EU4_OK &&
              overflow == 34 &&
              eu4_live_metal_publish_shader(adapter, overflow, headers[34],
                                             reason, sizeof reason) == EU4_OK,
          c, "a published record cannot be cancelled into a new slot");
    check(eu4_live_metal_destroy_shader(adapter, second, reason,
                                        sizeof reason) == EU4_OK &&
              !eu4_live_metal_shader_ready(adapter, second) &&
              eu4_live_metal_destroy_shader(adapter, second, reason,
                                            sizeof reason) != EU4_OK,
          c, "destroyed shader stages must be retired and unregistered");

    const char *dyn_vert =
        "#version 120\n"
        "attribute vec2 in_POSITION;\n"
        "varying vec2 v_uv;\n"
        "void main() {\n"
        "  v_uv = in_POSITION;\n"
        "  gl_Position = vec4(in_POSITION, 0.0, 1.0);\n"
        "}\n";
    const char *dyn_frag =
        "#version 120\n"
        "uniform vec4 UNIFORM0[1];\n"
        "uniform sampler2D tex0;\n"
        "varying vec2 v_uv;\n"
        "void main()\n"
        "{\n"
        "  gl_FragColor = texture2D(tex0, v_uv) * UNIFORM0[0];\n"
        "}\n";
    const char *bad_frag =
        "#version 120\n"
        "void main() { gl_FragDepth = 0.5; gl_FragColor = vec4(1.0); }\n";
    Eu4ShaderAttributeInput attr = {};
    std::snprintf(attr.name, sizeof attr.name, "in_POSITION");
    attr.index = 0;
    attr.location = 0;
    attr.components = 2;
    uint8_t dyn_header[0x78] = {};
    uint32_t dyn_slot = UINT32_MAX;
    uint32_t dyn_prog = EU4_NO_PROGRAM;
    const Eu4MetalProgram *dyn_meta = nullptr;
    check(eu4_live_metal_reserve_shader(adapter, &dyn_slot, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_publish_shader(adapter, dyn_slot, dyn_header, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_add_stage(adapter, dyn_header, true,
                                              reinterpret_cast<const uint8_t *>(dyn_vert),
                                              std::strlen(dyn_vert), digest, sizeof digest,
                                              reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_add_stage(adapter, dyn_header, false,
                                              reinterpret_cast<const uint8_t *>(dyn_frag),
                                              std::strlen(dyn_frag), digest, sizeof digest,
                                              reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_translate_link(adapter, dyn_header, &attr, 1,
                                                   &dyn_prog, reason, sizeof reason) == EU4_OK &&
              dyn_prog != EU4_NO_PROGRAM &&
              eu4_live_metal_shader_program(adapter, dyn_header, &dyn_prog, &dyn_meta,
                                            reason, sizeof reason) == EU4_OK &&
              dyn_meta != nullptr && dyn_meta->uniform_count == 1 &&
              std::strcmp(dyn_meta->uniforms[0].name, "UNIFORM0") == 0 &&
              std::strcmp(dyn_meta->samplers[0].name, "tex0") == 0,
          c, "live dynamic translation must link without a prepared association");
    check(eu4_live_metal_shader_translate_link(adapter, dyn_header, &attr, 1,
                                               &dyn_prog, reason, sizeof reason) != EU4_OK,
          c, "duplicate dynamic translation link must be refused");
    {
        uint32_t linked_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *linked_meta = nullptr;
        uint32_t canonical_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *canonical_meta = nullptr;
        check(eu4_live_metal_shader_program(
                  adapter, dyn_header, &linked_prog, &linked_meta, reason,
                  sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_oriented_program(
                      adapter, dyn_header, 0u, &canonical_prog, &canonical_meta,
                      reason, sizeof reason) == EU4_OK &&
                  canonical_prog == linked_prog &&
                  canonical_meta == linked_meta && canonical_meta != nullptr &&
                  !canonical_meta->samplers[0].flip_v,
              c, "zero orientation mask must return the canonical program");
        uint32_t flipped_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *flipped_meta = nullptr;
        auto bytes_contain = [](const Eu4Bytes &bytes, const char *needle) {
            const size_t length = std::strlen(needle);
            if (length == 0 || bytes.size < length) return false;
            return std::search(bytes.data, bytes.data + bytes.size,
                               needle, needle + length) !=
                   bytes.data + bytes.size;
        };
        check(eu4_live_metal_shader_oriented_program(
                  adapter, dyn_header, 1u, &flipped_prog, &flipped_meta, reason,
                  sizeof reason) == EU4_OK &&
                  flipped_prog != EU4_NO_PROGRAM && flipped_prog != linked_prog &&
                  flipped_meta != nullptr && flipped_meta->samplers[0].flip_v &&
                  !linked_meta->samplers[0].flip_v &&
                  bytes_contain(flipped_meta->fragment, "eu4_target_uv") &&
                  !bytes_contain(linked_meta->fragment, "eu4_target_uv"),
              c, "target-backed orientation variant must set sampler flip_v and rewrite the derived MSL");
        uint32_t repeat_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *repeat_meta = nullptr;
        check(eu4_live_metal_shader_oriented_program(
                  adapter, dyn_header, 1u, &repeat_prog, &repeat_meta, reason,
                  sizeof reason) == EU4_OK &&
                  repeat_prog == flipped_prog && repeat_meta == flipped_meta,
              c, "repeated oriented program lookup must reuse the variant");
        uint32_t invalid_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *invalid_meta = nullptr;
        check(eu4_live_metal_shader_oriented_program(
                  adapter, dyn_header, 0x10000u, &invalid_prog, &invalid_meta,
                  reason, sizeof reason) == EU4_INVALID_INPUT &&
                  invalid_prog == EU4_NO_PROGRAM && invalid_meta == nullptr,
              c, "an orientation mask outside units 0..15 must be refused");
        auto *ret_a = eu4_live_metal_retained_uniforms_for_program(
            adapter, dyn_header, linked_prog);
        check(ret_a != nullptr && ret_a->shader == dyn_header &&
                  ret_a->program_index == linked_prog,
              c, "canonical shader program must expose retained uniform storage");
        if (ret_a != nullptr) {
            ret_a->initialized = true;
            ret_a->slot_count = 1;
            ret_a->slots[0].present = true;
            ret_a->slots[0].slot = 1;
            ret_a->slots[0].byte_count = 16;
            ret_a->slots[0].bytes[0] = 0xAB;
        }
        auto *ret_b = eu4_live_metal_retained_uniforms_for_program(
            adapter, dyn_header, flipped_prog);
        check(ret_b != nullptr && ret_b == ret_a && ret_b->initialized &&
                  ret_b->program_index == flipped_prog &&
                  ret_b->slots[0].bytes[0] == 0xAB &&
                  eu4_live_metal_retained_uniforms_for_program(
                      adapter, dyn_header, EU4_NO_PROGRAM) == nullptr &&
                  eu4_live_metal_retained_uniforms_for_program(
                      adapter, dyn_header, flipped_prog + 99u) == nullptr,
              c, "flip-V program variants must share per-shader retained uniforms and refuse foreign indices");
    }
    {
        const char *param_frag =
            "#version 120\n"
            "uniform sampler2D tex0;\n"
            "varying vec2 v_uv;\n"
            "vec4 fetch(sampler2D map, vec2 uv) { return texture2D(map, uv); }\n"
            "void main() { gl_FragColor = fetch(tex0, v_uv); }\n";
        uint8_t param_header[0x78] = {};
        uint32_t param_slot = UINT32_MAX;
        uint32_t param_prog = EU4_NO_PROGRAM;
        const Eu4MetalProgram *param_meta = nullptr;
        check(eu4_live_metal_reserve_shader(adapter, &param_slot, reason,
                                             sizeof reason) == EU4_OK &&
                  eu4_live_metal_publish_shader(adapter, param_slot, param_header,
                                                 reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_add_stage(
                      adapter, param_header, true,
                      reinterpret_cast<const uint8_t *>(dyn_vert),
                      std::strlen(dyn_vert), digest, sizeof digest, reason,
                      sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_add_stage(
                      adapter, param_header, false,
                      reinterpret_cast<const uint8_t *>(param_frag),
                      std::strlen(param_frag), digest, sizeof digest, reason,
                      sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_translate_link(
                      adapter, param_header, &attr, 1, &param_prog, reason,
                      sizeof reason) == EU4_OK &&
                  eu4_live_metal_shader_oriented_program(
                      adapter, param_header, 1u, &param_prog, &param_meta,
                      reason, sizeof reason) == EU4_OK &&
                  param_meta != nullptr && param_meta->samplers[0].flip_v,
              c, "sampler-parameter orientation must rewrite and translate");
        const char *cube_overload_frag =
            "#version 120\n"
            "uniform sampler2D tex0;\n"
            "uniform samplerCube cube0;\n"
            "varying vec2 v_uv;\n"
            "vec4 fetch(sampler2D map, vec2 uv) { return texture2D(map, uv); }\n"
            "vec4 fetch(samplerCube map, vec2 uv) { return textureCube(map, vec3(uv, 0.0)); }\n"
            "vec4 wrap(samplerCube map, vec2 uv) { return fetch(map, uv); }\n"
            "void main() { gl_FragColor = fetch(tex0, v_uv) + wrap(cube0, v_uv); }\n";
        const uint8_t flip0[16] = {1u};
        Eu4TranslatedProgram *cube_bad = nullptr;
        check(eu4_shader_translate_program(
                  reinterpret_cast<const uint8_t *>(dyn_vert), std::strlen(dyn_vert),
                  reinterpret_cast<const uint8_t *>(cube_overload_frag),
                  std::strlen(cube_overload_frag), &attr, 1, flip0, &cube_bad,
                  reason, sizeof reason) == EU4_UNSUPPORTED &&
                  cube_bad == nullptr,
              c, "ambiguous sampler2D/samplerCube helper overload must be refused");
        // C++ arity-aware overload pruning: dead 2-arg overload using refused
        // gl_FragCoord is pruned; same-arity overload stays conservatively refused.
        const char *dead_arity_frag =
            "#version 120\n"
            "uniform sampler2D tex0;\n"
            "varying vec2 v_uv;\n"
            "vec4 sample_it(vec2 uv) { return texture2D(tex0, uv); }\n"
            "vec4 sample_it(vec2 uv, float s) { return vec4(gl_FragCoord.xy * s, uv); }\n"
            "void main() { gl_FragColor = sample_it(v_uv); }\n";
        Eu4TranslatedProgram *arity_ok = nullptr;
        check(eu4_shader_translate_program(
                  reinterpret_cast<const uint8_t *>(dyn_vert), std::strlen(dyn_vert),
                  reinterpret_cast<const uint8_t *>(dead_arity_frag),
                  std::strlen(dead_arity_frag), &attr, 1, flip0, &arity_ok,
                  reason, sizeof reason) == EU4_OK &&
                  arity_ok != nullptr,
              c, "dead arity overload must be pruned in C++ translator");
        if (arity_ok != nullptr) eu4_translated_program_free(arity_ok);
        const char *same_arity_frag =
            "#version 120\n"
            "uniform sampler2D tex0;\n"
            "varying vec2 v_uv;\n"
            "vec4 sample_it(vec2 uv) { return texture2D(tex0, uv); }\n"
            "vec4 sample_it(vec3 uv) { return vec4(gl_FragCoord.xy, uv.xy); }\n"
            "void main() { gl_FragColor = sample_it(v_uv); }\n";
        Eu4TranslatedProgram *arity_bad = nullptr;
        check(eu4_shader_translate_program(
                  reinterpret_cast<const uint8_t *>(dyn_vert), std::strlen(dyn_vert),
                  reinterpret_cast<const uint8_t *>(same_arity_frag),
                  std::strlen(same_arity_frag), &attr, 1, nullptr, &arity_bad,
                  reason, sizeof reason) == EU4_UNSUPPORTED &&
                  arity_bad == nullptr,
              c, "same-arity overload must remain conservatively retained in C++ translator");
    }
    {
        const char *unused_vertex =
            "#version 120\n"
            "attribute vec2 in_POSITION;\n"
            "attribute vec2 in_UNUSED;\n"
            "varying vec2 v_uv;\n"
            "void main() { v_uv = in_POSITION;\n"
            "  gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
        const char *unused_fragment =
            "#version 120\nvarying vec2 v_uv;\n"
            "void main() { gl_FragColor = vec4(v_uv, 0.0, 1.0); }\n";
        Eu4TranslatedProgram *unused = nullptr;
        check(eu4_shader_translate_program(
                  reinterpret_cast<const uint8_t *>(unused_vertex),
                  std::strlen(unused_vertex),
                  reinterpret_cast<const uint8_t *>(unused_fragment),
                  std::strlen(unused_fragment), &attr, 1, nullptr, &unused,
                  reason, sizeof reason) == EU4_OK &&
                  unused != nullptr,
              c, "unused declared attribute without an engine mapping must translate");
        if (unused != nullptr) {
            const Eu4MetalProgram *translated = eu4_translated_program(unused);
            check(translated != nullptr &&
                      translated->attributes[0].components == 2 &&
                      translated->attributes[1].components == 0,
                  c, "unused attribute must not enter the linked interface");
            eu4_translated_program_free(unused);
        }
        const char *unbound_vertex =
            "#version 120\n"
            "attribute vec2 in_POSITION;\n"
            "attribute vec2 in_UNBOUND;\n"
            "varying vec2 v_uv;\n"
            "void main() { v_uv = in_POSITION + in_UNBOUND;\n"
            "  gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
        Eu4TranslatedProgram *unbound = nullptr;
        check(eu4_shader_translate_program(
                  reinterpret_cast<const uint8_t *>(unbound_vertex),
                  std::strlen(unbound_vertex),
                  reinterpret_cast<const uint8_t *>(unused_fragment),
                  std::strlen(unused_fragment), &attr, 1, nullptr, &unbound,
                  reason, sizeof reason) == EU4_OK &&
                  unbound != nullptr,
              c, "used declared attribute without an engine record must translate as unbound");
        if (unbound != nullptr) {
            const Eu4MetalProgram *translated = eu4_translated_program(unbound);
            check(translated != nullptr &&
                      translated->attributes[1].components == 2 &&
                      eu4_translated_program_attribute_unbound(unbound, 1),
                  c, "translation must mark the intentionally unbound attribute");
            eu4_translated_program_free(unbound);
        }
    }
    Eu4TranslatedProgram *bad_translated = nullptr;
    check(eu4_shader_translate_program(
              reinterpret_cast<const uint8_t *>(dyn_vert), std::strlen(dyn_vert),
              reinterpret_cast<const uint8_t *>(bad_frag), std::strlen(bad_frag),
              &attr, 1, nullptr, &bad_translated, reason, sizeof reason) == EU4_UNSUPPORTED &&
              bad_translated == nullptr,
          c, "unsupported GLSL builtins must be refused by dynamic translation");

    uint8_t texture_header[0x44] = {};
    uint8_t rgba[16] = {};
    Eu4TextureLevel level = {};
    level.width = level.height = 2;
    level.internal_format = 0x8058u;
    level.layout = EU4_LAYOUT_BGRA8;
    level.row_stride = 8;
    level.data = {rgba, sizeof rgba};
    Eu4Texture texture = {};
    texture.target = 0x0de1u;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t texture_index = EU4_NO_TEXTURE_INDEX;
    check(eu4_live_metal_create_texture(adapter, texture_header, &texture, false,
                                         &texture_index, reason, sizeof reason) == EU4_OK &&
              !eu4_live_metal_texture_is_projected(adapter, texture_header),
          c, "a single-level texture must not be reported as projected");
    check(!eu4_live_metal_texture_is_projected(adapter, texture_header),
          c, "an ordinary texture must remain sampleable storage");
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_first_engine_clear_checkpoint() {
    const char *c = "first_engine_clear_checkpoint";
    const int base = g_failures;
    char out_dir[PATH_MAX] = "";
    if (mkdir_temp(out_dir, sizeof out_dir, "eu4-live-checkpoint-") != 0) {
        check(false, c, "cannot create the checkpoint directory");
        return;
    }
    Eu4LiveMetalConfig config = {};
    config.checkpoint_out_dir = out_dir;
    config.resolve_caller = 0x1234;
    config.resolve_occurrence = 1;
    CAMetalLayer *layer = make_layer();
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    check(eu4_live_metal_adopt(layer, &config, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr, c, "adoption with the diagnostic clear directory failed");
    if (adapter == nullptr) return;
    HostAlloc st;
    HostAlloc::cur = &st;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    GfxInitMetalState init = make_state(adapter, 8, 4);
    void *master = gfx_init_begin(&init);
    if (master == nullptr || gfx_init_fill(handle, &init, reason, sizeof reason) != 0) {
        check(false, c, "engine initialization failed");
        HostAlloc::cur = nullptr;
        return;
    }
    eu4_live_metal_set_backbuffer_size(adapter, 8, 4);
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset, 4);
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 4, 8);
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x10, 0);
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x14, 0);
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    const Eu4LiveSite *begin = find_site(sites, count, "_GfxBeginScene");
    const Eu4LiveSite *clear = find_site(sites, count, "_GfxClear");
    const Eu4LiveSite *setter = find_site(sites, count, "_GfxSetVertexBuffers");
    const Eu4LiveSite *set_target = find_site(sites, count, "_GfxSetRenderTarget");
    const Eu4LiveSite *resolve = find_site(sites, count, "_GfxResolve");
    const Eu4LiveSite *next_guard = find_site(sites, count, "_GfxDrawIndexedInstanced");
    const Eu4LiveSite *create_vb = find_site(sites, count, "_GfxCreateVertexBuffer");
    const Eu4LiveSite *destroy_vb = find_site(sites, count, "_GfxDestroyVertexBuffer");
    check(begin != nullptr && clear != nullptr && setter != nullptr &&
              set_target != nullptr && resolve != nullptr &&
              std::strcmp(resolve->kind, "replacement") == 0 &&
              next_guard != nullptr &&
              create_vb != nullptr && destroy_vb != nullptr &&
              std::strcmp(setter->kind, "replacement") == 0, c,
          "clear sites are missing");
    if (begin == nullptr || clear == nullptr || setter == nullptr ||
        set_target == nullptr || resolve == nullptr || next_guard == nullptr ||
        create_vb == nullptr || destroy_vb == nullptr) {
        HostAlloc::cur = nullptr;
        return;
    }
    char report_path[PATH_MAX];
    scratch_report(report_path, "eu4-live-clear-report-");
    void *slot = master;
    eu4_live_test_set_state(true, true, true, report_path);
    eu4_live_test_set_witness(master, &slot, init.window, adapter,
                              (__bridge void *)layer);
    const float supplied[4] = {0.25f, 0.5f, 0.75f, 1.0f};
    Eu4Clear translated = {};
    check(eu4::re::gfx::gfx_clear_translate(master, 7u, supplied, &translated) &&
              translated.color[0] == 0.25f && translated.color[1] == 0.5f &&
              translated.color[2] == 0.75f && translated.color[3] == 1.0f &&
              eu4::re::gfx::gfx_clear_translate(master, 7u, nullptr, &translated) &&
              translated.color[0] == 0.0f && translated.color[1] == 0.0f &&
              translated.color[2] == 0.0f && translated.color[3] == 1.0f &&
              !eu4::re::gfx::gfx_clear_translate(master, 0u, nullptr, &translated),
          c, "clear translation does not preserve supplied/default colours or reject zero mask");
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x10, 0xffffffffu);
    check(!eu4::re::gfx::gfx_clear_translate(master, 7u, nullptr, &translated),
          c, "clear translation did not refuse negative scissor origin");
    store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x10, 0);
    uint8_t vertex_data[8] = {1, 2, 3, 4, 5, 6, 7, 8};
    auto create_buffer = reinterpret_cast<void *(*)(void *, const void *,
                                                    uint32_t, uint32_t,
                                                    uint32_t, const char *)>(
        create_vb->wrapper);
    void *buffer = create_buffer(master, vertex_data, 2, 4, 1, "pre-clear");
    check(buffer != nullptr && read_u32(buffer, kGfxVertexBufferIdentityOffset) == 0u,
          c, "the first registered vertex buffer must carry canonical index 0");
    auto bind_vertex_buffer = [&](void **list) {
        reinterpret_cast<void (*)(void *, int32_t, void *const *, uint32_t,
                                  const uint32_t *, const uint32_t *)>(
            setter->wrapper)(master, 1, list, 0, nullptr, nullptr);
    };
    auto refusal = [&](auto call, const char *message) {
        NSDictionary *result = catch_stop(true, true, true, report_path, [&] {
            eu4_live_test_set_witness(master, &slot, init.window, adapter,
                                      (__bridge void *)layer);
            call();
        });
        check(result != nil &&
                  [result[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
                  [result[@"boundary"] isEqual:@"_GfxSetVertexBuffers"], c, message);
    };
    uint8_t foreign[eu4::re::gfx::kGfxVertexBufferHeaderSize] = {};
    void *foreign_list[1] = {foreign};
    refusal([&] { bind_vertex_buffer(foreign_list); },
            "an unregistered Metal vertex buffer was not refused");
    refusal([&] {
        reinterpret_cast<void (*)(void *, int32_t, void *const *, uint32_t,
                                  const uint32_t *, const uint32_t *)>(
            setter->wrapper)(reinterpret_cast<void *>(0x100), 1, nullptr, 0,
                             nullptr, nullptr);
    }, "an unreadable engine handle was not refused");
    eu4_live_test_set_state(true, true, true, report_path);
    eu4_live_test_set_witness(master, &slot, init.window, adapter,
                              (__bridge void *)layer);
    NSDictionary *report = catch_stop_current(report_path, [&] {
        check(reinterpret_cast<int (*)(void *)>(begin->wrapper)(master) == 1,
              c, "default blend apply failed");
        reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
            master, 7u, nullptr);
        if (buffer != nullptr) {
            void *list[1] = {buffer};
            bind_vertex_buffer(list);
            check(read_ptr(master, kGfxDrawVertexBuffer0Offset) == buffer &&
                      read_u32(master, kGfxDrawVertexOffset0Offset) == 0u &&
                      read_u32(master, kGfxDrawVertexStride0Offset) == 4u &&
                      read_u32(master, kGfxDrawCountOffset) == 2u &&
                      read_u32(master, kGfxVertexSelectedStrideOffset) == 4u &&
                      static_cast<const uint8_t *>(master)[kGfxDrawVertexDirtyOffset] == 1u,
                  c, "the setter did not store the slot-0 master binding");
            check(eu4_live_metal_lookup_buffer(adapter, buffer) == 0u,
                  c, "canonical Metal buffer index 0 was not admitted");
        }
        NSString *first_path = [@(out_dir) stringByAppendingPathComponent:@"checkpoint-clear.bgra"];
        NSData *saved = [NSData dataWithContentsOfFile:first_path];
        NSData *sentinel = [@"sentinel" dataUsingEncoding:NSUTF8StringEncoding];
        check(saved != nil && [sentinel writeToFile:first_path atomically:NO],
              c, "cannot stage the first-clear image control");
        uint32_t target_index = EU4_NO_TARGET;
        char target_reason[160] = "";
        check(eu4_live_metal_default_target(adapter, &target_index, target_reason,
                                            sizeof target_reason) == EU4_OK,
              c, "the clear target was not observable");
        id<MTLTexture> target_texture = metal_target_texture(eu4_live_metal_resources(adapter), target_index);
        check(target_texture != nil, c, "the clear target texture was not observable");
        const uint8_t white[4] = {255, 255, 255, 255};
        [target_texture replaceRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0
                            withBytes:white bytesPerRow:4];
        reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
            master, 7u, nullptr);
        uint8_t pixel[4] = {};
        [target_texture getBytes:pixel bytesPerRow:4
                     fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0];
        check(pixel[0] == 0 && pixel[1] == 0 && pixel[2] == 0 && pixel[3] == 255,
              c, "the second clear did not complete on the render target");
        NSData *after = [NSData dataWithContentsOfFile:first_path];
        check(after != nil && [after isEqualToData:sentinel], c,
              "a second clear overwrote the retained first-clear image");
        check([saved writeToFile:first_path atomically:NO], c,
              "cannot restore the first-clear image after the control");
        uint8_t offscreen_header[0x44] = {};
        uint32_t offscreen_texture = EU4_NO_TEXTURE_INDEX;
        uint32_t offscreen_target = EU4_NO_TARGET;
        check(eu4_live_metal_create_render_target_texture(
                  adapter, offscreen_header, 4, 2, 0x8058u, 0,
                  &offscreen_texture, &offscreen_target, reason,
                  sizeof reason) == EU4_OK &&
                  eu4_live_metal_texture_is_target_backed(adapter, offscreen_texture) &&
                  !eu4_live_metal_texture_is_target_backed(adapter,
                                                           EU4_NO_TEXTURE_INDEX),
              c, "the offscreen clear control target could not be created");
        store_u32(offscreen_header, 0x0C, offscreen_target + 1u);
        store_u32(offscreen_header, 0x28, 4);
        store_u32(offscreen_header, 0x2C, 2);
        reinterpret_cast<void (*)(void *, void *)>(set_target->wrapper)(
            master, offscreen_header);
        const float offscreen_color[4] = {0.25f, 0.5f, 0.75f, 1.0f};
        reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
            master, 1u, offscreen_color);
        id<MTLTexture> offscreen_mtl =
            metal_target_texture(eu4_live_metal_resources(adapter),
                                 offscreen_target);
        uint8_t offscreen_pixel[4] = {};
        if (offscreen_mtl != nil) {
            [offscreen_mtl getBytes:offscreen_pixel bytesPerRow:4
                         fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0];
        }
        const int offscreen_b = offscreen_pixel[0];
        const int offscreen_g = offscreen_pixel[1];
        const int offscreen_r = offscreen_pixel[2];
        check(offscreen_mtl != nil && offscreen_pixel[3] == 255 &&
                  std::abs(offscreen_b - 191) <= 1 &&
                  std::abs(offscreen_g - 128) <= 1 &&
                  std::abs(offscreen_r - 64) <= 1,
              c, "the offscreen colour clear did not use the supplied colour");
        uint8_t resolve_dest_header[0x44] = {};
        uint32_t resolve_dest_tex = EU4_NO_TEXTURE_INDEX;
        uint32_t resolve_dest_target = EU4_NO_TARGET;
        check(eu4_live_metal_create_render_target_texture(
                  adapter, resolve_dest_header, 4, 2, 0x8058u, 0,
                  &resolve_dest_tex, &resolve_dest_target, reason,
                  sizeof reason) == EU4_OK,
              c, "the resolve destination target could not be created");
        store_u32(resolve_dest_header, 0x0C, resolve_dest_target + 1u);
        store_u32(resolve_dest_header, 0x28, 4);
        store_u32(resolve_dest_header, 0x2C, 2);
        auto call_resolve = reinterpret_cast<void (*)(void *, void *)>(resolve->wrapper);
        call_resolve(master, nullptr);
        call_resolve(master, resolve_dest_header);
        check(eu4_live_metal_commit_pending(adapter, reason, sizeof reason) == EU4_OK,
              c, "committing resolved target copy failed");
        id<MTLTexture> resolve_dest_mtl =
            metal_target_texture(eu4_live_metal_resources(adapter), resolve_dest_target);
        uint8_t resolved_pixel[4] = {};
        if (resolve_dest_mtl != nil) {
            [resolve_dest_mtl getBytes:resolved_pixel bytesPerRow:4
                            fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0];
        }
        check(resolve_dest_mtl != nil && resolved_pixel[3] == 255 &&
                  std::abs(static_cast<int>(resolved_pixel[0]) - 191) <= 1 &&
                  std::abs(static_cast<int>(resolved_pixel[1]) - 128) <= 1 &&
                  std::abs(static_cast<int>(resolved_pixel[2]) - 64) <= 1,
              c, "positive _GfxResolve did not copy the bound offscreen target colour");
        uint8_t plain_header[0x44] = {};
        uint8_t plain_rgba[4 * 2 * 4] = {};
        Eu4TextureLevel plain_level = {};
        plain_level.width = 4;
        plain_level.height = 2;
        plain_level.internal_format = 0x8058u;
        plain_level.layout = EU4_LAYOUT_BGRA8;
        plain_level.row_stride = 16;
        plain_level.data = {plain_rgba, sizeof plain_rgba};
        Eu4Texture plain_tex = {};
        plain_tex.target = 0x0de1u;
        plain_tex.levels = &plain_level;
        plain_tex.level_count = 1;
        uint32_t plain_tex_idx = EU4_NO_TEXTURE_INDEX;
        uint8_t r32f_header[0x44] = {};
        uint32_t r32f_tex = EU4_NO_TEXTURE_INDEX;
        uint32_t r32f_target = EU4_NO_TARGET;
        check(eu4_live_metal_create_texture(
                  adapter, plain_header, &plain_tex, false, &plain_tex_idx,
                  reason, sizeof reason) == EU4_OK &&
                  eu4_live_metal_create_render_target_texture(
                      adapter, r32f_header, 4, 2, 0x822Eu, 0, &r32f_tex,
                      &r32f_target, reason, sizeof reason) == EU4_OK,
              c, "negative resolve control textures could not be created");
        check(eu4_live_metal_resolve_texture(
                  adapter, offscreen_target, plain_header, 4, 2, reason,
                  sizeof reason, 0x1234) == EU4_OK, c, reason);
        Eu4LiveMetalReport destination_report = {};
        eu4_live_metal_get_report(adapter, &destination_report);
        const auto &destination = destination_report.destination;
        const auto path = std::filesystem::path(out_dir) / "destination-post.bgra";
        NSData *retained = [NSData dataWithContentsOfFile:@(path.c_str())];
        check(destination.occurrence == 1 && destination.caller == 0x1234 &&
                  destination.width == 4 && destination.height == 2 && !destination.target_backed &&
                  retained.length == 32 && !std::memcmp(retained.bytes, resolved_pixel, 4) &&
                  destination.source_width == 4 && destination.source_height == 2 &&
                  destination.source_format == 0x8058u && destination.source_samples == 1 &&
                  destination.source_before_valid && !destination.destination_before_valid &&
                  destination.destination_before_sha256[0] == 0 &&
                  destination.resolve_width == 4 && destination.resolve_height == 2,
              c, "the selected resolve did not retain the actual destination or its transfer witness");
        id<MTLTexture> actual = metal_texture(eu4_live_metal_resources(adapter), plain_tex_idx);
        [actual replaceRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0
                            withBytes:white bytesPerRow:4];
        check([retained isEqualToData:[NSData dataWithContentsOfFile:@(path.c_str())]],
              c, "a later texture mutation contaminated the retained destination");
        check(eu4_live_metal_resolve_texture(
                  adapter, offscreen_target, offscreen_header, 4, 2, reason,
                  sizeof reason) == EU4_UNSUPPORTED &&
                  eu4_live_metal_resolve_texture(
                      adapter, offscreen_target, plain_header, 4, 1, reason,
                      sizeof reason) == EU4_UNSUPPORTED &&
                  eu4_live_metal_resolve_texture(
                      adapter, offscreen_target, resolve_dest_header, 4, 1,
                      reason, sizeof reason) == EU4_UNSUPPORTED &&
                  eu4_live_metal_resolve_texture(
                      adapter, offscreen_target, r32f_header, 4, 2, reason,
                      sizeof reason) == EU4_UNSUPPORTED &&
                  eu4_live_metal_resolve_texture(
                      adapter, r32f_target, resolve_dest_header, 4, 2, reason,
                      sizeof reason) == EU4_UNSUPPORTED &&
                  eu4_live_metal_resolve_texture(
                      adapter, offscreen_target, plain_rgba, 4, 2, reason,
                      sizeof reason) == EU4_UNSUPPORTED,
              c, "negative resolve controls (alias, partial standalone and target height, format mismatch, undefined source, unregistered) must fail closed");
        reinterpret_cast<void (*)(void)>(next_guard->wrapper)();
    });
    check(report != nil && [report[@"status"] isEqual:@"stopped"] &&
              [report[@"checkpoint_reached"] boolValue] &&
              [report[@"ops_executed"] longLongValue] == 5 &&
              [report[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
              [report[@"boundary"] isEqual:@"_GfxDrawIndexedInstanced"],
          c, "the clear did not continue to the next guarded boundary with ordered ops");
    NSString *image_name = report[@"checkpoint_image"];
    check([image_name isKindOfClass:NSString.class], c,
          "checkpoint image was not retained");
    if ([image_name isKindOfClass:NSString.class]) {
        NSString *image_path = [@(out_dir) stringByAppendingPathComponent:image_name];
        NSData *image = [NSData dataWithContentsOfFile:image_path];
        check(image.length == 8u * 4u * 4u &&
                  [report[@"checkpoint_image_sha256"] isKindOfClass:NSString.class],
              c, "checkpoint payload is missing");
        std::string digest = digest_file(std::filesystem::path([image_path UTF8String]));
        check([report[@"checkpoint_image_sha256"] isEqual:
                  [NSString stringWithUTF8String:digest.c_str()]],
              c, "checkpoint image digest does not match the retained payload");
        if (image.length == 128) {
            const uint8_t *pixels = static_cast<const uint8_t *>(image.bytes);
            bool uniform = true;
            for (size_t i = 0; i < 128; i += 4) {
                uniform = uniform && pixels[i] == 0 && pixels[i + 1] == 0 &&
                          pixels[i + 2] == 0 && pixels[i + 3] == 255;
            }
            check(uniform, c,
                  "clear image does not carry the corrected (0,0,0,1) clear colour");
        }
        bool committed = false, guard_seen = false, ordered = true;
        for (NSDictionary *event in report[@"events"]) {
            if ([event[@"kind"] isEqual:@"checkpoint_committed"]) committed = true;
            if ([event[@"kind"] isEqual:@"expected_unsupported_engine_boundary"]) {
                guard_seen = true;
                ordered = committed;
            }
        }
        check(committed && guard_seen && ordered, c,
              "clear diagnostic milestone order is not witnessed");
    }
    if (buffer != nullptr) {
        reinterpret_cast<void (*)(void *)>(destroy_vb->wrapper)(buffer);
    }
    // A directly selected default-target clear must reuse its observation
    // readback for the first-clear checkpoint instead of consuming the
    // command buffer and failing the wrapper's checkpoint submission.
    {
        char direct_dir[PATH_MAX];
        const bool directory = mkdir_temp(direct_dir, sizeof direct_dir,
                                          "eu4-live-direct-clear-") == 0;
        CAMetalLayer *direct_layer = make_layer();
        direct_layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
        direct_layer.framebufferOnly = NO;
        Eu4LiveMetalConfig direct_config = {};
        direct_config.checkpoint_out_dir = direct_dir;
        direct_config.workload_operations = 16;
        direct_config.direct_clear = 1;
        direct_config.direct_has_submissions = true;
        direct_config.direct_submissions = 2;
        Eu4LiveMetalAdapter *direct_adapter = nullptr;
        char direct_reason[256] = "";
        check(directory &&
                  eu4_live_metal_adopt(direct_layer, &direct_config, &direct_adapter,
                                       direct_reason, sizeof direct_reason) == EU4_OK &&
                  direct_adapter != nullptr,
              c, "direct clear wrapper adapter setup failed");
        if (direct_adapter != nullptr) {
            eu4_live_metal_set_backbuffer_size(direct_adapter, 8, 4);
            void *no_target = nullptr;
            std::memcpy(static_cast<uint8_t *>(master) + kGfxDrawTargetOffset,
                        &no_target, sizeof no_target);
            store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset, 4);
            store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 4, 8);
            store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x10, 0);
            store_u32(static_cast<uint8_t *>(master), kGfxInitViewportOffset + 0x14, 0);
            eu4_live_test_set_state(true, true, true, report_path);
            eu4_live_test_set_witness(master, &slot, init.window, direct_adapter,
                                      (__bridge void *)direct_layer);
            check(reinterpret_cast<int (*)(void *)>(begin->wrapper)(master) == 1,
                  c, "direct clear begin scene failed");
            reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
                master, 7u, nullptr);
            reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
                master, 7u, nullptr);
            Eu4LiveMetalReport direct_report = {};
            eu4_live_metal_get_report(direct_adapter, &direct_report);
            NSDictionary *published = read_report(report_path);
            const auto path = std::filesystem::path(direct_dir) /
                              direct_report.checkpoint_image;
            const auto duplicate = std::filesystem::path(direct_dir) /
                                   "checkpoint-clear.bgra";
            check(direct_report.direct_observed && direct_report.checkpoint_reached &&
                      !direct_report.terminal_failure &&
                      direct_report.direct_window_submissions == 2 &&
                      std::strcmp(direct_report.checkpoint_image,
                                  "observed-1-post.bgra") == 0 &&
                      std::filesystem::exists(path) &&
                      std::filesystem::file_size(path) == 8u * 4u * 4u &&
                      !std::filesystem::exists(duplicate) &&
                      std::strcmp(direct_report.direct.sha256,
                                  direct_report.checkpoint_image_sha256) == 0 &&
                      published[@"direct_observation"] != nil &&
                      [published[@"direct_window"][@"submissions"] intValue] == 2 &&
                      [published[@"direct_failed"] boolValue] == NO,
                  c, "direct clear wrapper did not reuse and publish terminal completion");
            eu4_live_metal_shutdown(&direct_adapter);
            if (directory) std::filesystem::remove_all(direct_dir);
        }
    }
    eu4_live_test_set_state(false, false, false, nullptr);
    gfx_init_teardown(&slot, &init);
    HostAlloc::cur = nullptr;
    std::remove(report_path);
    if (g_failures == base) pass(c);
}

// Non-separate blend states (blend[2] == 0) apply RGB blend factors/equation
// to alpha as well, ignoring unused placeholder alpha slots (+0x10..+0x18),
// while separate blend states (blend[2] != 0) preserve distinct alpha slots.
void control_blend_alpha_normalization() {
    const char *c = "blend_alpha_normalization";
    const int base = g_failures;
    CAMetalLayer *layer = nil;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c, &layer);
    if (adapter == nullptr) return;
    HostAlloc st;
    HostAlloc::cur = &st;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    char reason[256] = "";
    GfxInitMetalState init = make_state(adapter, 8, 4);
    void *master = gfx_init_begin(&init);
    if (master == nullptr || gfx_init_fill(handle, &init, reason, sizeof reason) != 0) {
        check(false, c, "engine initialization failed");
        HostAlloc::cur = nullptr;
        return;
    }
    eu4_live_metal_set_backbuffer_size(adapter, 8, 4);
    auto *mbytes = static_cast<uint8_t *>(master);
    store_u32(mbytes, kGfxInitViewportOffset + 0x00, 2);
    store_u32(mbytes, kGfxInitViewportOffset + 0x04, 4);
    store_u32(mbytes, kGfxInitViewportOffset + 0x10, 0);
    store_u32(mbytes, kGfxInitViewportOffset + 0x14, 0);
    store_u32(mbytes, kGfxDrawModeOffset, 4u);
    mbytes[kGfxInitDepthSnapshotOffset] = 0;
    mbytes[kGfxInitDepthSnapshotOffset + 1] = 0;
    mbytes[kGfxInitRasterSnapshotOffset + 0x0d] = 0;

    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    const Eu4LiveSite *set_target = find_site(sites, count, "_GfxSetRenderTarget");
    const Eu4LiveSite *clear = find_site(sites, count, "_GfxClear");
    const Eu4LiveSite *create_vb = find_site(sites, count, "_GfxCreateVertexBuffer");
    const Eu4LiveSite *destroy_vb = find_site(sites, count, "_GfxDestroyVertexBuffer");
    const Eu4LiveSite *set_vbs = find_site(sites, count, "_GfxSetVertexBuffers");
    const Eu4LiveSite *set_blend = find_site(sites, count, "_GfxSetBlendState");
    const Eu4LiveSite *draw = find_site(sites, count, "_GfxDraw");
    check(set_target && clear && create_vb && destroy_vb && set_vbs && set_blend && draw,
          c, "required draw or blend sites are missing");
    if (!set_target || !clear || !create_vb || !destroy_vb || !set_vbs || !set_blend || !draw) {
        void *slot = master;
        gfx_init_teardown(&slot, &init);
        HostAlloc::cur = nullptr;
        return;
    }

    uint8_t rt_header[0x44] = {};
    uint32_t rt_tex = EU4_NO_TEXTURE_INDEX, rt_idx = EU4_NO_TARGET;
    check(eu4_live_metal_create_render_target_texture(
              adapter, rt_header, 4, 2, 0x8058u, 0, &rt_tex, &rt_idx,
              reason, sizeof reason) == EU4_OK,
          c, "blend control target could not be created");
    store_u32(rt_header, 0x0c, rt_idx + 1u);
    store_u32(rt_header, 0x28, 4);
    store_u32(rt_header, 0x2c, 2);

    const char *vert_src =
        "#version 120\n"
        "attribute vec2 in_POSITION;\n"
        "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    const char *frag_src =
        "#version 120\n"
        "uniform vec4 UNIFORM0[1];\n"
        "void main() { gl_FragColor = UNIFORM0[0]; }\n";
    Eu4ShaderAttributeInput attr_in = {};
    std::snprintf(attr_in.name, sizeof attr_in.name, "in_POSITION");
    attr_in.components = 2;
    uint8_t shader_header[0x78] = {};
    uint32_t sh_slot = UINT32_MAX, sh_prog = EU4_NO_PROGRAM;
    char digest[65] = "";
    check(eu4_live_metal_reserve_shader(adapter, &sh_slot, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_publish_shader(adapter, sh_slot, shader_header, reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_add_stage(adapter, shader_header, true,
                                              reinterpret_cast<const uint8_t *>(vert_src),
                                              std::strlen(vert_src), digest, sizeof digest,
                                              reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_add_stage(adapter, shader_header, false,
                                              reinterpret_cast<const uint8_t *>(frag_src),
                                              std::strlen(frag_src), digest, sizeof digest,
                                              reason, sizeof reason) == EU4_OK &&
              eu4_live_metal_shader_translate_link(adapter, shader_header, &attr_in, 1,
                                                   &sh_prog, reason, sizeof reason) == EU4_OK,
          c, "blend control shader link failed");

    uint8_t attr_rec[kGfxShaderAttributeStride] = {};
    const char *attr_name = "in_POSITION";
    std::memcpy(attr_rec, &attr_name, sizeof attr_name);
    store_u32(attr_rec, 0x10, 2u);
    store_u32(attr_rec, 0x14, 0x1406u);
    const void *attr_ptr = attr_rec;
    store_u32(shader_header, kGfxDrawShaderMagic1Offset, 1u);
    store_u32(shader_header, kGfxDrawShaderMagic2Offset, 1u);
    std::memcpy(shader_header + kGfxShaderAttributeBaseOffset, &attr_ptr, sizeof attr_ptr);
    store_u32(shader_header, kGfxShaderAttributeCountOffset, 1u);
    store_u32(shader_header, kGfxDrawShaderSlotLocationsOffset, 0u);
    for (size_t s = 1; s < kSlotCount; ++s) {
        store_u32(shader_header, kGfxDrawShaderSlotLocationsOffset + s * 4u, 0xffffffffu);
    }
    const void *sh_ptr = shader_header;
    std::memcpy(mbytes + kGfxDrawShaderOffset, &sh_ptr, sizeof sh_ptr);

    const float transparent_red[4] = {1.0f, 0.0f, 0.0f, 0.0f};
    uint8_t cb_header[0x10] = {};
    store_u32(cb_header, 0, 4u);
    const void *cb_data = transparent_red;
    std::memcpy(cb_header + 8, &cb_data, sizeof cb_data);
    const void *cb_ptr = cb_header;
    store_u32(mbytes, kWordCountBase, 1u);
    std::memcpy(mbytes + kBufferBase, &cb_ptr, sizeof cb_ptr);
    mbytes[kDirtyOffset] = 1u;

    void *slot = master;
    eu4_live_test_set_state(true, true, true, nullptr);
    eu4_live_test_set_witness(master, &slot, init.window, adapter, (__bridge void *)layer);
    const float verts[6] = {-1.0f, -1.0f, 3.0f, -1.0f, -1.0f, 3.0f};
    void *vb = reinterpret_cast<void *(*)(void *, const void *, uint32_t, uint32_t,
                                          uint32_t, const char *)>(create_vb->wrapper)(
        master, verts, 3, 8, 1, "blend-tri");
    check(vb != nullptr, c, "blend control vertex buffer creation failed");
    // Descriptor: blend=1, RGB=SRC_ALPHA(4)/ONE_MINUS_SRC_ALPHA(5)/ADD(0),
    // placeholder alpha=ONE(1)/ZERO(0)/ADD(0) -> gfx_create_blend_state sets blend[2]=0.
    const uint32_t non_sep_desc[9] = {1u, 4u, 5u, 0u, 1u, 0u, 0u, 0x0fu, 6u};
    // Separate alpha=ZERO(0)/ZERO(0)/ADD(0) -> gfx_create_blend_state sets blend[2]=1.
    const uint32_t sep_desc[9] = {1u, 4u, 5u, 0u, 0u, 0u, 0u, 0x0fu, 6u};
    void *non_sep_blend = gfx_create_blend_state(non_sep_desc);
    void *sep_blend = gfx_create_blend_state(sep_desc);
    check(non_sep_blend != nullptr && static_cast<const uint8_t *>(non_sep_blend)[2] == 0 &&
              sep_blend != nullptr && static_cast<const uint8_t *>(sep_blend)[2] == 1,
          c, "blend state descriptors did not produce expected non-separate/separate flags");

    if (vb != nullptr && non_sep_blend != nullptr && sep_blend != nullptr) {
        void *vb_list[1] = {vb};
        reinterpret_cast<void (*)(void *, int32_t, void *const *, uint32_t,
                                  const uint32_t *, const uint32_t *)>(set_vbs->wrapper)(
            master, 1, vb_list, 0, nullptr, nullptr);
        reinterpret_cast<void (*)(void *, void *)>(set_target->wrapper)(master, rt_header);
        const float bg[4] = {0.25f, 0.5f, 0.75f, 1.0f};
        auto run_case = [&](void *blend_state, uint8_t out_px[4]) {
            reinterpret_cast<void (*)(void *, uint32_t, const float *)>(clear->wrapper)(
                master, 1u, bg);
            reinterpret_cast<void (*)(void *, void *)>(set_blend->wrapper)(master, blend_state);
            reinterpret_cast<void (*)(void *, int32_t, int32_t)>(draw->wrapper)(master, 3, 0);
            check(eu4_live_metal_commit_pending(adapter, reason, sizeof reason) == EU4_OK,
                  c, "committing blend control draw failed");
            id<MTLTexture> rt_mtl =
                metal_target_texture(eu4_live_metal_resources(adapter), rt_idx);
            check(rt_mtl != nil, c, "blend control target texture was not materialized");
            if (rt_mtl != nil) {
                [rt_mtl getBytes:out_px bytesPerRow:4
                      fromRegion:MTLRegionMake2D(0, 0, 1, 1) mipmapLevel:0];
            }
        };
        uint8_t px_non_sep[4] = {}, px_sep[4] = {};
        run_case(non_sep_blend, px_non_sep);
        char msg[160];
        std::snprintf(msg, sizeof msg,
                      "non-separate blend[2]==0 wrong BGRA=(%u,%u,%u,%u)",
                      px_non_sep[0], px_non_sep[1], px_non_sep[2], px_non_sep[3]);
        check(px_non_sep[3] == 255 &&
                  std::abs(static_cast<int>(px_non_sep[0]) - 191) <= 1 &&
                  std::abs(static_cast<int>(px_non_sep[1]) - 128) <= 1 &&
                  std::abs(static_cast<int>(px_non_sep[2]) - 64) <= 1,
              c, msg);
        run_case(sep_blend, px_sep);
        std::snprintf(msg, sizeof msg,
                      "separate blend[2]==1 wrong BGRA=(%u,%u,%u,%u)",
                      px_sep[0], px_sep[1], px_sep[2], px_sep[3]);
        check(px_sep[3] == 0 &&
                  std::abs(static_cast<int>(px_sep[0]) - 191) <= 1 &&
                  std::abs(static_cast<int>(px_sep[1]) - 128) <= 1 &&
                  std::abs(static_cast<int>(px_sep[2]) - 64) <= 1,
              c, msg);
    }
    gfx_destroy_state(non_sep_blend);
    gfx_destroy_state(sep_blend);
    if (vb != nullptr) {
        reinterpret_cast<void (*)(void *)>(destroy_vb->wrapper)(vb);
    }
    eu4_live_test_set_state(false, false, false, nullptr);
    gfx_init_teardown(&slot, &init);
    HostAlloc::cur = nullptr;
    if (g_failures == base) pass(c);
}

void control_incremental_msaa_lifetime_controls() {
    const char *c = "incremental_msaa_lifetime_controls";
    const int base = g_failures;
    CAMetalLayer *layer = make_layer();
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    check(eu4_live_metal_adopt(layer, nullptr, &adapter, reason, sizeof reason) == EU4_OK &&
              adapter != nullptr, c, "adapter adoption failed");
    if (adapter == nullptr) return;
    Eu4MetalResources *res = eu4_live_metal_resources(adapter);
    check(res != nullptr, c, "incremental resources are missing");
    if (res == nullptr) {
        eu4_live_metal_shutdown(&adapter);
        return;
    }
    auto target_desc = [](uint32_t samples, uint32_t fmt) {
        Eu4Target t = {};
        t.color_texture = -1;
        t.width = 4;
        t.height = 2;
        t.internal_format = fmt;
        t.samples = samples;
        for (int i = 0; i < 4; ++i) t.color_bits[i] = (fmt == 0x8051u && i == 3) ? 0u : 8u;
        t.initialization = EU4_ATTACHMENT_UNDEFINED;
        return t;
    };
    const Eu4Target msaa_desc = target_desc(4u, 0x8058u);
    uint32_t bad_target = EU4_NO_TARGET;
    int32_t bad_tex = -1;
    check(metal_incremental_create_target(res, &msaa_desc, true, &bad_target,
                                          &bad_tex, reason, sizeof reason) ==
                  EU4_UNSUPPORTED &&
              bad_target == EU4_NO_TARGET && bad_tex == -1,
          c, "sampleable 4x MSAA incremental target must be refused");
    const Eu4Target msaa8_desc = target_desc(8u, 0x8058u);
    check(metal_incremental_create_target(res, &msaa8_desc, false, &bad_target,
                                          &bad_tex, reason, sizeof reason) ==
              EU4_UNSUPPORTED,
          c, "unsupported 8x MSAA incremental target must be refused");
    uint32_t msaa_target = EU4_NO_TARGET, resolve_target = EU4_NO_TARGET,
             rgb8_target = EU4_NO_TARGET;
    int32_t msaa_tex = 99, resolve_tex = -1, rgb8_tex = -1;
    const Eu4Target single_desc = target_desc(1u, 0x8058u);
    const Eu4Target rgb8_desc = target_desc(1u, 0x8051u);
    check(metal_incremental_create_target(res, &msaa_desc, false, &msaa_target,
                                          &msaa_tex, reason, sizeof reason) == EU4_OK &&
              msaa_tex == -1 &&
              metal_incremental_create_target(res, &single_desc, true, &resolve_target,
                                              &resolve_tex, reason, sizeof reason) == EU4_OK &&
              resolve_tex >= 0 &&
              metal_incremental_create_target(res, &rgb8_desc, true, &rgb8_target,
                                              &rgb8_tex, reason, sizeof reason) == EU4_OK &&
              rgb8_tex >= 0,
          c, "incremental 4x MSAA and single-sample resolve target creation failed");
    uint8_t zero_rgba[4 * 2 * 4] = {};
    Eu4TextureLevel st_level = {};
    st_level.width = 4;
    st_level.height = 2;
    st_level.internal_format = 0x8058u;
    st_level.layout = EU4_LAYOUT_BGRA8;
    st_level.row_stride = 16;
    st_level.data = {zero_rgba, sizeof zero_rgba};
    Eu4Texture st_tex_desc = {};
    st_tex_desc.target = 0x0de1u;
    st_tex_desc.levels = &st_level;
    st_tex_desc.level_count = 1;
    uint32_t standalone_tex = EU4_NO_TEXTURE_INDEX;
    check(metal_incremental_create_texture(res, &st_tex_desc, &standalone_tex,
                                           reason, sizeof reason) == EU4_OK &&
              standalone_tex != EU4_NO_TEXTURE_INDEX,
          c, "incremental standalone texture creation failed");
    auto make_state = [](bool scissor, int32_t sy) {
        Eu4State st = {};
        for (int i = 0; i < 4; ++i) st.color_mask[i] = 1;
        st.depth_func = 0x201u;
        st.depth_range[1] = 1.0f;
        st.stencil_func = st.alpha_func = 0x207u;
        st.stencil_value_mask = st.stencil_write_mask = 0xffffffffu;
        st.stencil_fail = st.stencil_zfail = st.stencil_zpass = 0x1e00u;
        st.cull_mode = 0x405u;
        st.front_face = 0x901u;
        st.polygon_mode_front = st.polygon_mode_back = 0x1b02u;
        st.alpha_ref = 1.0f;
        st.multisample = true;
        st.scissor = scissor;
        st.scissor_box[0] = 0;
        st.scissor_box[1] = sy;
        st.scissor_box[2] = 4;
        st.scissor_box[3] = 1;
        st.viewport[2] = 4;
        st.viewport[3] = 2;
        st.gl_captured = true;
        return st;
    };
    auto make_clear = [&](uint32_t target, float r, float g, float b, bool scissor,
                          int32_t sy) {
        Eu4Operation op = {};
        op.kind = EU4_OP_CLEAR;
        op.value.clear.target = target;
        op.value.clear.mask = EU4_CLEAR_COLOR;
        op.value.clear.color[0] = r;
        op.value.clear.color[1] = g;
        op.value.clear.color[2] = b;
        op.value.clear.color[3] = 1.0f;
        op.value.clear.state = make_state(scissor, sy);
        return op;
    };
    auto rows_are = [&](id<MTLTexture> tex, const uint8_t top[4],
                        const uint8_t bottom[4], const char *what) {
        uint8_t px[4 * 2 * 4] = {};
        if (tex != nil)
            [tex getBytes:px bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 2)
              mipmapLevel:0];
        bool ok = tex != nil;
        for (int x = 0; x < 4 && ok; ++x)
            ok = std::memcmp(px + x * 4, top, 4) == 0 &&
                 std::memcmp(px + 16 + x * 4, bottom, 4) == 0;
        check(ok, c, what);
    };
    const uint8_t kRed[4] = {0, 0, 255, 255};
    const uint8_t kGreen[4] = {0, 255, 0, 255};
    const uint8_t kBlue[4] = {255, 0, 0, 255};
    id<MTLCommandQueue> queue = [layer.device newCommandQueue];
    check(queue != nil, c, "Metal command queue creation failed");
    if (g_failures == base && queue != nil) {
        auto done = [&](id<MTLCommandBuffer> cmd, const char *what) {
            [cmd commit];
            [cmd waitUntilCompleted];
            check(metal_incremental_complete(res, cmd, reason, sizeof reason) == EU4_OK,
                  c, what);
        };
        Eu4Operation blue = make_clear(msaa_target, 0.0f, 0.0f, 1.0f, false, 0);
        Eu4Operation red_bottom = make_clear(msaa_target, 1.0f, 0.0f, 0.0f, true, 0);
        Eu4Operation green_top = make_clear(msaa_target, 0.0f, 1.0f, 0.0f, true, 1);
        id<MTLCommandBuffer> cmd1 = [queue commandBuffer];
        check(cmd1 != nil, c, "first command-buffer creation failed");
        id<MTLTexture> msaa_texture = nil;
        if (cmd1 != nil) {
            check(metal_incremental_execute(res, &blue, cmd1, reason, sizeof reason) == EU4_OK &&
                      metal_incremental_execute(res, &red_bottom, cmd1, reason,
                                                sizeof reason) == EU4_OK,
                  c, "first command-buffer MSAA clears failed");
            check(metal_incremental_resolve_texture(res, msaa_target,
                                                    static_cast<uint32_t>(rgb8_tex),
                                                    4, 2, cmd1, reason, sizeof reason) ==
                          EU4_UNSUPPORTED &&
                      std::strstr(reason, "format") != nullptr,
                  c, "RGBA8 4x MSAA resolve into incompatible RGB8 target must be refused");
            check(metal_incremental_resolve_texture(res, msaa_target,
                                                    static_cast<uint32_t>(resolve_tex),
                                                    4, 2, cmd1, reason, sizeof reason) == EU4_OK &&
                      metal_prepare_readback(res, msaa_target, cmd1, &msaa_texture,
                                             reason, sizeof reason) == EU4_OK,
                  c, "first incremental MSAA resolve or readback failed");
            done(cmd1, "first command-buffer completion failed");
            rows_are(msaa_texture, kBlue, kRed, "direct MSAA readback pixels mismatch");
            rows_are(metal_target_texture(res, resolve_target), kBlue, kRed,
                     "first resolved single-sample target pixels mismatch");
        }
        id<MTLCommandBuffer> cmd2 = [queue commandBuffer];
        check(cmd2 != nil, c, "second command-buffer creation failed");
        if (cmd2 != nil) {
            check(metal_incremental_execute(res, &green_top, cmd2, reason,
                                            sizeof reason) == EU4_OK,
                  c, "second command-buffer MSAA source update failed");
            done(cmd2, "second command-buffer completion failed");
            rows_are(metal_target_texture(res, resolve_target), kBlue, kRed,
                     "modifying the MSAA source must not alter the previous resolve before another resolve");
        }
        id<MTLCommandBuffer> cmd3 = [queue commandBuffer];
        check(cmd3 != nil, c, "third command-buffer creation failed");
        if (cmd3 != nil) {
            check(metal_incremental_resolve_texture(res, msaa_target,
                                                    static_cast<uint32_t>(resolve_tex),
                                                    4, 2, cmd3, reason, sizeof reason) == EU4_OK,
                  c, "repeated incremental resolve failed");
            done(cmd3, "third command-buffer completion failed");
            rows_are(metal_target_texture(res, resolve_target), kGreen, kRed,
                     "repeated resolve did not preserve the bottom row or update the top row");
        }
        id<MTLCommandBuffer> cmd4 = [queue commandBuffer];
        check(cmd4 != nil, c, "fourth command-buffer creation failed");
        if (cmd4 != nil) {
            Eu4Operation partial = {};
            partial.kind = EU4_OP_TRANSFER;
            partial.value.transfer.source_target = msaa_target;
            partial.value.transfer.dst_is_texture = true;
            partial.value.transfer.destination_target = EU4_NO_TARGET;
            partial.value.transfer.destination_texture = standalone_tex;
            partial.value.transfer.src_rect[2] = partial.value.transfer.dst_rect[2] = 2;
            partial.value.transfer.src_rect[3] = partial.value.transfer.dst_rect[3] = 1;
            partial.value.transfer.mask = EU4_CLEAR_COLOR;
            partial.value.transfer.filter = 0x2600u;
            check(metal_incremental_execute(res, &partial, cmd4, reason, sizeof reason) ==
                      EU4_UNSUPPORTED,
                  c, "partial-height standalone incremental transfer must be refused");
            Eu4Operation full = partial;
            full.value.transfer.src_rect[2] = full.value.transfer.dst_rect[2] = 4;
            full.value.transfer.src_rect[3] = full.value.transfer.dst_rect[3] = 2;
            check(metal_incremental_execute(res, &full, cmd4, reason, sizeof reason) == EU4_OK,
                  c, "full standalone incremental transfer failed");
            done(cmd4, "standalone transfer completion failed");
            /* GL copy semantics write the source's bottom row to standalone
               row 0: red then green for the final resolved target. */
            rows_are(metal_texture(res, standalone_tex), kRed, kGreen,
                     "incremental standalone transfer pixels or orientation mismatch");
        }
    }
    eu4_live_metal_shutdown(&adapter);
    check(adapter == nullptr, c, "incremental lifetime adapter did not shut down");
    if (g_failures == base) pass(c);
}

void control_reconstructed_gl_entry() {
    const char *c = "reconstructed_gl_entry";
    const int base = g_failures;
    uint8_t descriptor[0x28] = {};
    descriptor[0x00] = 1;                 // depth test enable
    store_u32(descriptor, 0x04, 1);       // depth write enable
    store_u32(descriptor, 0x08, 3);       // compare 3 -> GL_NEVER + 3
    descriptor[0x0c] = 1;                 // stencil test enable
    store_u32(descriptor, 0x10, 0xffu);   // stencil read mask, verbatim
    store_u32(descriptor, 0x14, 0x0fu);   // stencil write mask, verbatim
    store_u32(descriptor, 0x18, 1);       // stencil op -> GL_ZERO
    store_u32(descriptor, 0x1c, 7);       // stencil op -> GL_DECR_WRAP
    store_u32(descriptor, 0x20, 3);       // stencil op -> GL_INCR_WRAP
    store_u32(descriptor, 0x24, 5);       // compare 5 -> GL_NEVER + 5
    auto *header = static_cast<uint8_t *>(
        eu4_gl_live_create_depth_stencil_state(reinterpret_cast<void *>(0x1234), descriptor));
    check(header != nullptr, c, "the reconstructed entry did not return a header");
    if (header != nullptr) {
        check(header[0x00] == 1 && header[0x01] == 1 && read_u32(header, 0x04) == 0x203 &&
                  header[0x08] == 1 && read_u32(header, 0x0c) == 0xff &&
                  read_u32(header, 0x10) == 0x0f && read_u32(header, 0x14) == 0x205 &&
                  read_u32(header, 0x18) == 0 && read_u32(header, 0x1c) == 0x1e03 &&
                  read_u32(header, 0x20) == 0x8507,
              c, "the reconstructed field conversions differ from the original Init");
        check(std::memcmp(header + 0x24, descriptor, sizeof descriptor) == 0,
              c, "the descriptor copy at +0x24 differs");
        check(all_bytes(header, 0x02, 2, 0) && all_bytes(header, 0x09, 3, 0),
              c, "unwritten struct padding must be the reconstruction's zero fill");
        // The original destroy tail-jumps to the same libc++ operator delete.
        ::operator delete(header);
    }
    check(eu4_gl_live_create_depth_stencil_state(nullptr, nullptr) == nullptr,
          c, "a null descriptor must not be dereferenced");
    check(eu4_gl_live_shadow_prefixes_supported(),
          c, "the real shadow registration set contains an unsupported prefix");
    // The refusal runs in a spawned process: the parent stays in its own
    // translated, multi-threaded image instead of forking one.
    char self[PATH_MAX] = "";
    uint32_t size = sizeof self;
    const char *arguments[] = {"eu4-live-host", nullptr};
    const char *environment[] = {
        "EU4_GL_LIVE_EXECUTABLE_SHA256="
        "0000000000000000000000000000000000000000000000000000000000000000", nullptr};
    pid_t child = -1;
    int status = 0;
    bool spawned = _NSGetExecutablePath(self, &size) == 0 &&
                   posix_spawn(&child, self, nullptr, nullptr,
                               const_cast<char *const *>(arguments),
                               const_cast<char *const *>(environment)) == 0;
    check(spawned && waitpid(child, &status, 0) == child && WIFEXITED(status) &&
              WEXITSTATUS(status) == 3,
          c, "an unadmitted executable identity must terminate, not run the original entry");
    if (g_failures == base) pass(c);
}


void control_shadow_execution_controls() {
    const char *c = "shadow_execution_controls";
    const int base = g_failures;
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    check(eu4_gl_shadow_test_default_state_setter(),
          c, "shadow setter did not produce and map default states from O initialization");
    check(eu4_gl_shadow_test_constant_buffer_aliases(),
          c, "shadow constant-buffer aliases did not preserve the largest shared extent");
    check(eu4_gl_shadow_test_index_lifecycle(),
          c, "shadow index-buffer lifecycle did not replace a recycled mapping");
    check(eu4_gl_shadow_test_single_sample_present(),
          c, "shadow single-sample clear/present did not retain the reconstructed frame");
    check(eu4_gl_shadow_test_drawable_change(),
          c, "shadow drawable update destroyed live G resources or failed lifecycle handling");
    check(eu4_gl_shadow_test_missing_boundary(),
          c, "callable missing boundary did not report missing implementation without a dispatch");
    check(eu4_gl_shadow_test_foreign_owner(),
          c, "a foreign shadow entry touched runtime state or entered reconstructed G");
    check(eu4_gl_shadow_test_missing_2d_line_width(),
          c, "draw2d-lines width argument did not retain its IEEE bits and type");
    check(eu4_gl_shadow_test_optional_adapters(),
          c, "an optional adapter refused a faithful body or accepted a wrong one");
    check(eu4_gl_shadow_test_draw_target(),
          "shadow_execution_controls",
          "the draw check read a target that does not receive the draw");
    check(eu4_gl_shadow_test_optional_body(),
          c, "a supplied optional body did not run as an ordinary shadowed entry");
    check(eu4_gl_shadow_test_texture_level_descriptors(),
          c, "texture level descriptor mismatch was not a resource divergence");
    check(eu4_gl_shadow_test_master_binding_transition(),
          c, "missed G binding transition was concealed by master synchronization");
    check(eu4_gl_shadow_test_missing_producer_attribution(),
          c, "missing producer was not attributed as a preparation failure without a dispatch");
    for (const auto &test : {&eu4_gl_shadow_test_restoration_failure,
                             &eu4_gl_shadow_test_isolation_failure}) {
        pid_t child = fork();
        if (child == 0) {
            (void)test();
            _exit(0);
        }
        int status = 0;
        check(child > 0 && waitpid(child, &status, 0) == child &&
                  WIFEXITED(status) && WEXITSTATUS(status) == 3,
              c, "shadow isolation or restoration failure did not terminate the process");
    }
    if (g_failures == base) pass(c);
}

void control_patch_transaction() {
    const char *c = "patch_transaction";
    const int base = g_failures;
    auto rva = [](const uint8_t *site) {
        return static_cast<uint32_t>(reinterpret_cast<uintptr_t>(site) - reinterpret_cast<uintptr_t>(patch_base));
    };
    constexpr uint8_t kCold[] = {0xb8, 41, 0, 0, 0};
    constexpr uint8_t kEntry[] = {0x55, 0x48, 0x89, 0xe5, 0x5d};
    constexpr uint8_t kOther[] = {0xb8, 43, 0, 0, 0};
    auto entry = reinterpret_cast<void (*)(void)>(replaced_entry);
    const Eu4LiveSite sites[] = {
        {rva(patch_cold), "cold", 5, kCold, 0, "guard", nullptr, entry},
        {rva(patch_entry), "warm", 5, kEntry, 0, "guard", nullptr, entry},
        {rva(patch_call), "call", 5, nullptr, rva(patch_entry), "callsite", nullptr,
         reinterpret_cast<void (*)(void)>(replaced_call)},
        {rva(patch_other), "other page", 5, kOther, 0, "guard", nullptr, entry},
    };
    const size_t page = static_cast<size_t>(sysconf(_SC_PAGESIZE));
    const auto *img = patch_base;
    const auto extent = rva(patch_end);
#if !defined(__x86_64__)
    // Native ARM64 verifies transaction data in a disposable mapping. Only
    // the Rosetta path modifies and executes the file-backed x86-64 text.
    const size_t mapped = (extent + page - 1) & ~(page - 1);
    auto *copy = static_cast<uint8_t *>(mmap(nullptr, mapped, PROT_READ | PROT_WRITE,
                                             MAP_PRIVATE | MAP_ANON, -1, 0));
    if (copy == MAP_FAILED) { check(false, c, "mmap failed"); return; }
    std::memcpy(copy, patch_base, extent);
    if (mprotect(copy, mapped, PROT_READ | PROT_EXEC) != 0) {
        munmap(copy, mapped);
        check(false, c, "fixture RX protection failed");
        return;
    }
    img = copy;
#endif
    auto page_for = [page](const void *ptr) { return reinterpret_cast<uintptr_t>(ptr) & ~(page - 1); };
    check(page_for(img + sites[0].rva) == page_for(img + sites[1].rva) &&
              page_for(img + sites[1].rva) == page_for(img + sites[2].rva) &&
              page_for(img + sites[3].rva) != page_for(img + sites[1].rva), c, "fixture page layout differs");
    uint8_t saved[4][5];
    vm_prot_t protections[4];
    for (size_t i = 0; i < 4; ++i) {
        const auto *addr = img + sites[i].rva;
        std::memcpy(saved[i], addr, sizeof saved[i]);
        check(eu4_patch_query_rx(page_for(addr), &protections[i]), c, "file-backed text is not RX");
    }
    Eu4PatchTx tx{};
    auto restored = [&] {
        for (size_t i = 0; i < 4; ++i) {
            const auto *addr = img + sites[i].rva;
            vm_prot_t actual = VM_PROT_NONE;
            if (!eu4_patch_query_rx(page_for(addr), &actual) || actual != protections[i] ||
                std::memcmp(addr, saved[i], sizeof saved[i]) != 0) return false;
        }
        return tx.count == 0;
    };
    int failed = -1;
    const Eu4LiveSite empty{};
    check(!eu4_patch_install(&tx, img, 0, extent, &empty, 1, nullptr, nullptr, &failed) &&
              restored(), c, "empty inventory reported a successful publication");
    Eu4LiveSite bad = sites[0];
    bad.prefix = kEntry;
    check(!eu4_patch_install(&tx, img, 0, extent, &bad, 1, nullptr, nullptr, &failed) &&
              failed == 0 && restored(), c, "wrong original bytes passed preflight");
    check(!eu4_patch_install(&tx, img, 0, sites[0].rva + 2, sites, 1, nullptr, nullptr, &failed) &&
              failed == 0 && restored(), c, "a partial instruction window passed section bounds");
#if defined(__x86_64__)
    auto invoke = [](const uint8_t *addr) { return reinterpret_cast<int (*)(void)>(reinterpret_cast<uintptr_t>(addr))(); };
    check(invoke(patch_caller) == 42 && invoke(patch_call_caller) == 42,
          c, "unpatched callers did not traverse the entry and tail jump");
#endif
    for (int writes : {2, -1}) {
        PatchFault fault{writes, const_cast<uint8_t *>(img + sites[0].rva)};
        check(!eu4_patch_install(&tx, img, 0, extent, sites, 4,
                                 patch_protect_control, &fault, &failed) &&
                  (writes > 0 || failed == 0) && restored(),
              c, "write failure or corrupt publication did not roll back every window");
    }
    if (eu4_patch_install(&tx, img, 0, extent, sites, 4, nullptr, nullptr, &failed)) {
#if defined(__x86_64__)
        check(invoke(patch_cold) == 77 && invoke(patch_caller) == 77 && invoke(patch_call_caller) == 78,
              c, "cold entry, warmed direct caller or patched callsite missed the replacement");
#endif
        eu4_patch_restore(&tx);
        check(restored(), c, "rollback did not restore executable text and protections");
#if defined(__x86_64__)
        check(invoke(patch_cold) == 41 && invoke(patch_caller) == 42 && invoke(patch_call_caller) == 42,
              c, "restored callers missed the original entry");
#endif
    } else {
        check(false, c, "file-backed patch installation failed");
    }
    {
        Eu4LiveSite shadow = {rva(patch_entry), "shadow", 5, kEntry, 0, "shadow",
                              "missing", entry, rva(patch_entry), 0};
        Eu4PatchTx shadow_tx{};
        int shadow_failed = -1;
        check(eu4_patch_install(&shadow_tx, img, 0, extent, &shadow, 1, nullptr,
                                nullptr, &shadow_failed) && shadow_failed == -1,
              c, "shadow entry transaction did not install");
#if defined(__x86_64__)
        auto *original = static_cast<const uint8_t *>(eu4_patch_original(
            &shadow_tx, reinterpret_cast<uintptr_t>(img + shadow.rva)));
        check(original != nullptr && invoke(original) == 42,
              c, "shadow trampoline did not execute the relocated original body");
        check(invoke(img + shadow.rva) == 77,
              c, "shadow entry did not reach the installed wrapper");
#endif
        eu4_patch_restore(&shadow_tx);
#if defined(__x86_64__)
        check(invoke(img + shadow.rva) == 42,
              c, "shadow restore did not recover the original entry");
#endif
        Eu4LiveSite truncation = {rva(patch_entry), "truncation", 2, kEntry, 0,
                                  "shadow", "missing", entry, rva(patch_entry), 0};
        shadow_failed = -1;
        check(!eu4_patch_install(&shadow_tx, img, 0, extent, &truncation, 1, nullptr,
                                 nullptr, &shadow_failed) && shadow_failed == 0,
              c, "shadow preflight accepted a truncated instruction window");
        constexpr uint8_t kBranch[] = {0x74, 0x02, 0x90, 0x90, 0x90};
        Eu4LiveSite branch = {rva(patch_shadow_branch), "branch", 5, kBranch, 0,
                              "shadow", "missing", entry, rva(patch_shadow_branch), 0};
        shadow_failed = -1;
        check(!eu4_patch_install(&shadow_tx, img, 0, extent, &branch, 1, nullptr,
                                 nullptr, &shadow_failed) && shadow_failed == 0,
              c, "shadow preflight accepted a relative branch in the relocated window");
        {
            uint8_t fake_master[0x198] = {};
            void *context = nullptr, *format = nullptr;
            char reason[128] = {};
            if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) == EU4_OK &&
                context != nullptr) {
                CGLSetCurrentContext(static_cast<CGLContextObj>(context));
                check(eu4_gl_shadow_test_master_self_pointer(fake_master),
                      c, "shadow master self-pointer was not rebased without mutating O");
                std::vector<uint8_t> original_master(0x198, 0);
                void *o_blend = gfx_create_default_blend_state();
                void *o_depth = gfx_create_default_depth_state();
                void *o_raster = gfx_create_default_raster_state();
                if (o_blend != nullptr && o_depth != nullptr && o_raster != nullptr) {
                    gfx_master_initialize(original_master.data(), o_blend, o_depth,
                                          o_raster, nullptr);
                    uint8_t *o = original_master.data();
                    check(eu4_gl_shadow_test_reset_isolation(o),
                          c, "shadow reset execution mutated the original master");
                }
                CGLSetCurrentContext(nullptr);
                eu4_gl_context_close_impl(context, format);
            }
        }
        {
            constexpr size_t kTextExtent = 0x1600000u;
            auto *text = static_cast<uint8_t *>(mmap(nullptr, kTextExtent,
                PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0));
            if (text == MAP_FAILED) {
                check(false, c, "real prefix fixture mmap failed");
            } else {
                const int shadow_count = eu4_gl_live_shadow_site_count();
                std::vector<Eu4LiveSite> real(static_cast<size_t>(shadow_count));
                bool fits = shadow_count > 0 && shadow_count <= 60;
                for (int i = 0; fits && i < shadow_count; ++i) {
                    const char *selector = nullptr;
                    const uint8_t *prefix = nullptr;
                    size_t length = 0;
                    uint32_t entry_rva = 0, hook_rva = 0;
                    if (!eu4_gl_live_shadow_describe(i, &selector, &prefix, &length,
                                                     &entry_rva, &hook_rva) ||
                        prefix == nullptr || length == 0 || length > 11 ||
                        hook_rva + length > kTextExtent || entry_rva >= kTextExtent) {
                        fits = false;
                        break;
                    }
                    for (int j = 0; j < i; ++j)
                        if (hook_rva < real[j].rva + real[j].length &&
                            real[j].rva < hook_rva + length) fits = false;
                    if (!fits) break;
                    std::memcpy(text + hook_rva, prefix, length);
                    real[i] = {hook_rva, selector, static_cast<uint8_t>(length), prefix, 0, "shadow", "missing",
                               reinterpret_cast<void (*)()>(replaced_entry), entry_rva, 0,
                               selector};
                }
                if (mprotect(text, kTextExtent, PROT_READ | PROT_EXEC) != 0) fits = false;
                Eu4PatchTx real_tx{};
                int real_failed = -1;
                check(fits && eu4_patch_install(&real_tx, text, 0, kTextExtent, real.data(),
                                                shadow_count, nullptr, nullptr,
                                                &real_failed) &&
                      real_failed == -1,
                      c, "all real shadow prefixes did not install together");
                eu4_patch_restore(&real_tx);
                munmap(text, kTextExtent);
            }
        }
    }
    uint8_t relay[14]{};
    const auto *target = reinterpret_cast<const void *>(replaced_entry);
    eu4_patch_encode_relay(relay, target);
    check(relay[0] == 0xff && relay[1] == 0x25 && all_bytes(relay, 2, 4, 0) &&
              std::memcmp(relay + 6, &target, sizeof target) == 0, c, "zero-clobber relay encoding differs");
#if defined(__x86_64__)
    auto *relay_page = static_cast<uint8_t *>(mmap(nullptr, page, PROT_READ | PROT_WRITE,
                                                   MAP_PRIVATE | MAP_ANON, -1, 0));
    if (relay_page != MAP_FAILED) {
        std::memcpy(relay_page, relay, sizeof relay);
        check(mprotect(relay_page, page, PROT_READ | PROT_EXEC) == 0 && invoke(relay_page) == 77,
              c, "relay did not execute its target");
        munmap(relay_page, page);
    } else {
        check(false, c, "relay allocation failed");
    }
#else
    munmap(copy, mapped);
#endif
    if (g_failures == base) pass(c);
}

static uint64_t fixture_env_hex(const char *name, uint64_t fallback) {
    const char *text = std::getenv(name);
    if (!text || !text[0]) return fallback;
    char *end = nullptr;
    const unsigned long long value = std::strtoull(text, &end, 0);
    return end && *end == '\0' ? (uint64_t)value : fallback;
}

static void write_fixture_json(NSString *path, id object) {
    NSData *data = [NSJSONSerialization dataWithJSONObject:object
                                                   options:NSJSONWritingSortedKeys
                                                     error:NULL];
    if (data != nil) [data writeToFile:path atomically:NO];
}

static bool fixture_make_gl(int width, int height, bool msaa, NSWindow **out_window,
                            NSOpenGLContext **out_context) {
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    NSWindow *window = [[NSWindow alloc] initWithContentRect:NSMakeRect(-10000, -10000, width, height)
        styleMask:NSWindowStyleMaskBorderless backing:NSBackingStoreBuffered defer:NO];
    const NSOpenGLPixelFormatAttribute attrs[] = {
        NSOpenGLPFADoubleBuffer, NSOpenGLPFAColorSize, 24, NSOpenGLPFAAlphaSize, 8, 0,
    };
    const NSOpenGLPixelFormatAttribute msaa_attrs[] = {
        NSOpenGLPFADoubleBuffer, NSOpenGLPFAColorSize, 24, NSOpenGLPFAAlphaSize, 8,
        NSOpenGLPFAMultisample, NSOpenGLPFASampleBuffers, 1, NSOpenGLPFASamples, 4, 0,
    };
    NSOpenGLPixelFormat *format = [[NSOpenGLPixelFormat alloc]
        initWithAttributes:(msaa ? msaa_attrs : attrs)];
    NSOpenGLContext *context = [[NSOpenGLContext alloc] initWithFormat:format shareContext:nil];
    if (!window || !context) return false;
    [window orderBack:nil];
    [context setView:window.contentView];
    [context makeCurrentContext];
    [context update];
    GLint extent[] = {width, height};
    if (CGLSetParameter(context.CGLContextObj, kCGLCPSurfaceBackingSize, extent) ||
        CGLEnable(context.CGLContextObj, kCGLCESurfaceBackingSize)) return false;
    *out_window = window;
    *out_context = context;
    return true;
}


static bool render_native_drawable_frame(bool g_side, NSOpenGLContext *o_context,
                                         Eu4GlNativeDrawable *g_drawable,
                                         int width, int height, int frame,
                                         bool changed, std::vector<uint8_t> *pixels) {
    if (g_side) {
        if (!eu4_gl_native_drawable_make_current(g_drawable)) return false;
    } else {
        [o_context makeCurrentContext];
    }
    glBindFramebuffer(GL_FRAMEBUFFER, 0);
    glViewport(0, 0, width, height);
    glDisable(GL_SCISSOR_TEST);
    glDisable(GL_FRAMEBUFFER_SRGB);
    glColorMask(GL_TRUE, GL_TRUE, GL_TRUE, GL_TRUE);
    const float r = changed ? 0.35f : (frame == 0 ? 0.10f : 0.20f);
    const float g = changed ? 0.10f : (frame == 0 ? 0.25f : 0.40f);
    const float b = changed ? 0.55f : (frame == 0 ? 0.75f : 0.30f);
    glClearColor(r, g, b, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    glMatrixMode(GL_PROJECTION);
    glLoadIdentity();
    glOrtho(-1.0, 1.0, -1.0, 1.0, -1.0, 1.0);
    glMatrixMode(GL_MODELVIEW);
    glLoadIdentity();
    glBegin(GL_TRIANGLES);
    glColor4f(0.9f, 0.2f + 0.1f * frame, 0.1f, 1.0f);
    glVertex2f(changed ? -0.2f : -0.8f, -0.8f);
    glColor4f(0.1f, 0.7f, 0.9f, 1.0f);
    glVertex2f(0.8f, -0.3f);
    glColor4f(0.8f, 0.8f, 0.1f, 1.0f);
    glVertex2f(0.1f, 0.9f);
    glEnd();
    glFinish();
    pixels->assign(static_cast<size_t>(width) * height * 4u, 0);
    const GLenum error = eu4_gl_read_framebuffer_color(0, GL_BACK, width, height, 1,
                                                       GL_RGBA8, pixels->data());
    if (g_side) eu4_gl_native_drawable_flush(g_drawable);
    else [o_context flushBuffer];
    return error == GL_NO_ERROR;
}

void control_shadow_timing_controls() {
    const char *c = "shadow_timing_controls";
    const int base = g_failures;
    NSWindow *window = nil;
    NSOpenGLContext *context = nil;
    check(fixture_make_gl(4, 4, false, &window, &context),
          c, "native timing test drawable could not be created");
    if (window == nil || context == nil) return;
    [context makeCurrentContext];
    for (int settle = 1; settle >= 0; --settle) {
        char directory[PATH_MAX];
        check(mkdir_temp(directory, sizeof directory, "eu4-shadow-timing-") == 0,
              c, "cannot create a scratch directory");
        check(eu4_gl_capture_shadow_test_deadline(directory, settle) == 1,
              c, settle ? "cutoff did not settle the admitted invocation before publishing"
                        : "an unsettled invocation was published before the hard deadline");
        [[NSFileManager defaultManager] removeItemAtPath:@(directory) error:nil];
    }
    {
        char directory[PATH_MAX];
        check(mkdir_temp(directory, sizeof directory, "eu4-shadow-compaction-") == 0,
              c, "cannot create a scratch directory");
        check(eu4_gl_capture_shadow_test_compaction(directory) == 1,
              c, "clean matched frames were not folded into counters");
        check(eu4_gl_capture_shadow_test_unfoldable(directory) == 1,
              c, "a frame the reader would reject was folded away");
        [[NSFileManager defaultManager] removeItemAtPath:@(directory) error:nil];
    }
    {
        char directory[PATH_MAX];
        check(mkdir_temp(directory, sizeof directory, "eu4-shadow-instanced-") == 0,
              c, "cannot create a scratch directory");
        check(eu4_gl_capture_shadow_test_instanced(directory) == 1,
              c, "an instanced draw was not recorded by ownership like any draw");
        [[NSFileManager defaultManager] removeItemAtPath:@(directory) error:nil];
    }
    eu4_gl_capture_shadow_test_cleanup();
    [NSOpenGLContext clearCurrentContext];
    [window orderOut:nil];
    if (g_failures == base) pass(c);
}

void control_texture_readback_helpers() {
    const char *c = "texture_readback_helpers";
    const int base = g_failures;
    char reason[256] = {};
    Eu4GlTextureLevel level = {};
    Eu4Status status = eu4_gl_bound_texture_level(
        0x83F1u, 8, 8, 64, true, &level, reason, sizeof reason);
    check(status == EU4_UNSUPPORTED &&
              std::strstr(reason, "compressed_texture_extent_mismatch") != nullptr,
          c, "compressed format extent mismatch was not rejected");
    status = eu4_gl_bound_texture_level(0x83F1u, 8, 8, 32, true, &level,
                                        reason, sizeof reason);
    check(status == EU4_OK && level.payload == 32 && level.compressed,
          c, "matching compressed level bounds were rejected");
    NSWindow *window = nil;
    NSOpenGLContext *context = nil;
    check(fixture_make_gl(4, 4, false, &window, &context),
          c, "native readback test drawable could not be created");
    if (window == nil || context == nil) return;
    [context makeCurrentContext];
    {
        static const GLfloat clear_color[4] = {0.0f, 0.0f, 0.0f, 1.0f};
        glClearColor(clear_color[0], clear_color[1], clear_color[2], clear_color[3]);
        glClear(GL_COLOR_BUFFER_BIT);
        GLuint restore_texture = 0, restore_fbo = 0;
        glGenTextures(1, &restore_texture);
        glBindTexture(GL_TEXTURE_2D, restore_texture);
        uint8_t attachment[4 * 4 * 4] = {};
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, attachment);
        glGenFramebuffers(1, &restore_fbo);
        glBindFramebuffer(GL_FRAMEBUFFER, restore_fbo);
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                               GL_TEXTURE_2D, restore_texture, 0);
        const bool complete = glCheckFramebufferStatus(GL_FRAMEBUFFER) ==
                              GL_FRAMEBUFFER_COMPLETE;
        glReadBuffer(GL_COLOR_ATTACHMENT0);
        GLint saved_distinct_read = 0;
        glGetIntegerv(GL_READ_BUFFER, &saved_distinct_read);
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glReadBuffer(GL_FRONT);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, restore_fbo);
        while (glGetError() != GL_NO_ERROR) {}
        std::vector<uint8_t> default_pixels(4 * 4 * 4, 0);
        const GLenum read_error = eu4_gl_read_framebuffer_color(
            0, GL_BACK, 4, 4, 1, GL_RGBA8, default_pixels.data());
        GLint bound_read_fbo = 0, distinct_read = 0, default_read = 0;
        glGetIntegerv(GL_READ_FRAMEBUFFER_BINDING, &bound_read_fbo);
        glGetIntegerv(GL_READ_BUFFER, &distinct_read);
        glBindFramebuffer(GL_READ_FRAMEBUFFER, 0);
        glGetIntegerv(GL_READ_BUFFER, &default_read);
        check(complete && read_error == GL_NO_ERROR &&
                  bound_read_fbo == (GLint)restore_fbo &&
                  distinct_read == saved_distinct_read &&
                  default_read == GL_FRONT,
              c, "framebuffer readback did not restore the default read buffer");
        glBindFramebuffer(GL_FRAMEBUFFER, 0);
        glReadBuffer(GL_BACK);
        glDeleteFramebuffers(1, &restore_fbo);
        glDeleteTextures(1, &restore_texture);
    }
    GLuint texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    uint8_t rgba[4 * 4 * 4];
    for (std::size_t i = 0; i < sizeof rgba; i += 4) {
        rgba[i] = (uint8_t)(i / 4);
        rgba[i + 1] = 0x44;
        rgba[i + 2] = 0x88;
        rgba[i + 3] = 0xff;
    }
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, rgba);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    status = eu4_gl_query_texture_level(GL_TEXTURE_2D, 0, &level, reason,
                                        sizeof reason);
    check(status == EU4_OK && level.width == 4 && level.height == 4 &&
              level.payload == sizeof rgba,
          c, "2D texture level bounds were not observed");
    std::vector<uint8_t> read_pixels(level.payload);
    GLuint pbo = 0;
    glGenBuffers(1, &pbo);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, pbo);
    glBufferData(GL_PIXEL_PACK_BUFFER, 4096, nullptr, GL_STREAM_READ);
    glPixelStorei(GL_PACK_ALIGNMENT, 8);
    glPixelStorei(GL_PACK_ROW_LENGTH, 7);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 3);
    glPixelStorei(GL_PACK_SKIP_ROWS, 2);
    glPixelStorei(GL_PACK_SWAP_BYTES, 1);
    status = eu4_gl_read_texture_level(GL_TEXTURE_2D, 0, &level,
                                       read_pixels.data(), nullptr, reason,
                                       sizeof reason);
    bool pack_restored = false;
    if (status == EU4_OK) {
        GLint binding = 0, alignment = 0, row_length = 0, skip_pixels = 0,
              skip_rows = 0, swap = 0;
        glGetIntegerv(GL_PIXEL_PACK_BUFFER_BINDING, &binding);
        glGetIntegerv(GL_PACK_ALIGNMENT, &alignment);
        glGetIntegerv(GL_PACK_ROW_LENGTH, &row_length);
        glGetIntegerv(GL_PACK_SKIP_PIXELS, &skip_pixels);
        glGetIntegerv(GL_PACK_SKIP_ROWS, &skip_rows);
        glGetIntegerv(GL_PACK_SWAP_BYTES, &swap);
        pack_restored = binding == (GLint)pbo && alignment == 8 &&
                        row_length == 7 && skip_pixels == 3 && skip_rows == 2 &&
                        swap == 1 && glGetError() == GL_NO_ERROR &&
                        read_pixels.size() == sizeof rgba &&
                        std::memcmp(read_pixels.data(), rgba, sizeof rgba) == 0;
    }
    check(pack_restored, c, "bound pixel-pack state was not preserved by readback");
    glPixelStorei(GL_PACK_ALIGNMENT, 4);
    glPixelStorei(GL_PACK_ROW_LENGTH, 0);
    glPixelStorei(GL_PACK_SKIP_PIXELS, 0);
    glPixelStorei(GL_PACK_SKIP_ROWS, 0);
    glPixelStorei(GL_PACK_SWAP_BYTES, 0);
    glBindBuffer(GL_PIXEL_PACK_BUFFER, 0);
    glDeleteBuffers(1, &pbo);
    glDeleteTextures(1, &texture);
    GLuint cube = 0;
    glGenTextures(1, &cube);
    glBindTexture(GL_TEXTURE_CUBE_MAP, cube);
    uint8_t faces[6][4 * 4 * 4];
    for (int face = 0; face < 6; ++face) {
        for (std::size_t i = 0; i < sizeof faces[face]; i += 4) {
            faces[face][i] = (uint8_t)(face * 37);
            faces[face][i + 1] = (uint8_t)(i / 4);
            faces[face][i + 2] = 0x5a;
            faces[face][i + 3] = 0xff;
        }
        glTexImage2D(GL_TEXTURE_CUBE_MAP_POSITIVE_X + face, 0, GL_RGBA8,
                     4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, faces[face]);
    }
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_CUBE_MAP, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    const GLenum face_target = GL_TEXTURE_CUBE_MAP_POSITIVE_X + 3;
    status = eu4_gl_query_texture_level(face_target, 0, &level, reason,
                                        sizeof reason);
    if (status == EU4_OK) {
        std::vector<uint8_t> face_pixels(level.payload);
        status = eu4_gl_read_texture_level(face_target, 0, &level,
                                           face_pixels.data(), nullptr, reason,
                                           sizeof reason);
        check(status == EU4_OK && face_pixels.size() == sizeof faces[3] &&
                  std::memcmp(face_pixels.data(), faces[3], sizeof faces[3]) == 0,
              c, "cubemap face readback did not preserve its face identity");
    } else {
        check(false, c, reason[0] ? reason : "cubemap face bounds were not observed");
    }
    glDeleteTextures(1, &cube);
    GLuint compressed = 0;
    glGenTextures(1, &compressed);
    glBindTexture(GL_TEXTURE_2D, compressed);
    uint8_t blocks[8] = {0x11, 0x22, 0x33, 0x44, 0x55, 0x66, 0x77, 0x88};
    glCompressedTexImage2D(GL_TEXTURE_2D, 0, 0x83F1u, 4, 4, 0,
                           sizeof blocks, blocks);
    status = eu4_gl_query_texture_level(GL_TEXTURE_2D, 0, &level, reason,
                                        sizeof reason);
    if (status == EU4_OK && level.compressed) {
        std::vector<uint8_t> compressed_pixels(level.payload);
        status = eu4_gl_read_texture_level(GL_TEXTURE_2D, 0, &level,
                                           compressed_pixels.data(),
                                           glGetCompressedTexImage, reason,
                                           sizeof reason);
        check(status == EU4_OK && compressed_pixels.size() == sizeof blocks &&
                  std::memcmp(compressed_pixels.data(), blocks, sizeof blocks) == 0,
              c, "compressed texture readback did not preserve its payload");
    } else {
        check(false, c, reason[0] ? reason : "compressed texture bounds were not observed");
    }
    glDeleteTextures(1, &compressed);
    [NSOpenGLContext clearCurrentContext];
    [window orderOut:nil];
    if (g_failures == base) pass(c);
}

void control_shared_drawable_equivalence() {
    const char *c = "shared_drawable_equivalence";
    const int base = g_failures;
    [NSApplication sharedApplication];
    [NSApp setActivationPolicy:NSApplicationActivationPolicyProhibited];
    const int width = 64, height = 64;
    for (bool msaa : {false, true}) {
        @autoreleasepool {
            NSWindow *window = nil;
            NSOpenGLContext *context = nil;
            check(fixture_make_gl(width, height, msaa, &window, &context),
                  c, "native O drawable could not be created");
            if (window == nil || context == nil) continue;
            [context makeCurrentContext];
            Eu4GlDrawableSpec desired = {};
            desired.width = width;
            desired.height = height;
            desired.samples = msaa ? 4 : 1;
            GLint value = 0;
            glGetIntegerv(GL_RED_BITS, &value); desired.color_bits[0] = value;
            glGetIntegerv(GL_GREEN_BITS, &value); desired.color_bits[1] = value;
            glGetIntegerv(GL_BLUE_BITS, &value); desired.color_bits[2] = value;
            glGetIntegerv(GL_ALPHA_BITS, &value); desired.color_bits[3] = value;
            glGetIntegerv(GL_DEPTH_BITS, &value); desired.depth_bits = value;
            glGetIntegerv(GL_STENCIL_BITS, &value); desired.stencil_bits = value;
            glGetIntegerv(GL_SAMPLES, &value);
            desired.samples = value > 1 ? value : 1;
            GLint encoding = GL_LINEAR;
            glGetFramebufferAttachmentParameteriv(
                GL_DRAW_FRAMEBUFFER, GL_BACK_LEFT,
                GL_FRAMEBUFFER_ATTACHMENT_COLOR_ENCODING, &encoding);
            desired.encoding_observed = glGetError() == GL_NO_ERROR ? 1 : 0;
            desired.color_encoding = encoding;
            desired.internal_format =
                (desired.color_bits[0] == 8 && desired.color_bits[1] == 8 &&
                 desired.color_bits[2] == 8 && desired.color_bits[3] == 8)
                    ? GL_RGBA8 : 0;
            desired.srgb = (desired.color_encoding == GL_SRGB ||
                            desired.internal_format == GL_SRGB8_ALPHA8) ? 1 : 0;
            desired.framebuffer_srgb = glIsEnabled(GL_FRAMEBUFFER_SRGB) ? 1 : 0;
            desired.verify_attributes = 1;
            Eu4GlNativeDrawable *drawable = nullptr;
            char reason[512] = {};
            const Eu4Status opened = eu4_gl_native_drawable_open(
                &desired, &drawable, reason, sizeof reason);
            check(opened == EU4_OK && drawable != nullptr, c,
                  reason[0] ? reason : "shared private drawable could not be created");
            if (drawable == nullptr) {
                [NSOpenGLContext clearCurrentContext];
                [window orderOut:nil];
                continue;
            }
            const auto frame_pair = [&](int frame, bool g_changed,
                                        std::vector<uint8_t> *o_pixels,
                                        std::vector<uint8_t> *g_pixels) {
                const bool o_ok = render_native_drawable_frame(
                    false, context, drawable, width, height, frame, false, o_pixels);
                const bool g_ok = render_native_drawable_frame(
                    true, context, drawable, width, height, frame, g_changed, g_pixels);
                check(o_ok && g_ok, c, "native or shared drawable frame readback failed");
                return o_ok && g_ok;
            };
            std::vector<uint8_t> o1, g1, o2, g2, o3, g3;
            const bool first = frame_pair(0, false, &o1, &g1);
            check(first && o1 == g1, c,
                  msaa ? "MSAA first presentation differs between native drawables"
                       : "single-sample first presentation differs between native drawables");
            const bool second = frame_pair(1, false, &o2, &g2);
            check(second && o2 == g2, c,
                  msaa ? "MSAA second presentation differs between native drawables"
                       : "single-sample second presentation differs between native drawables");
            const bool third = frame_pair(2, true, &o3, &g3);
            check(third && o3 != g3, c,
                  "deliberate G-only output change was not detected");
            eu4_gl_native_drawable_close(&drawable);
            [NSOpenGLContext clearCurrentContext];
            [window orderOut:nil];
        }
    }
    if (g_failures == base) pass(c);
}

static uint64_t g_fixture_probe_rva;

static int fixture_probe_callback() {
    Dl_info info = {};
    void *return_address = __builtin_return_address(0);
    g_fixture_probe_rva = dladdr(return_address, &info) && info.dli_fbase
        ? (uint64_t)((uintptr_t)return_address - (uintptr_t)info.dli_fbase) : 0;
    return 0;
}

__attribute__((noinline)) static int fixture_call_resolve(int (*callback)(void)) {
    const int status = callback();
    asm volatile("" ::: "memory");
    return status;
}

extern "C" __attribute__((noinline, visibility("default"))) void GfxClear(void) {
    glViewport(0, 0, 4, 2);
    glClearColor(1.0f, 0.0f, 0.0f, 1.0f);
    glClear(GL_COLOR_BUFFER_BIT);
    glFinish();
}

__attribute__((noinline)) static void fixture_clear_boundary(void (*invoke)(void)) {
    invoke();
    asm volatile("" ::: "memory");
}

__attribute__((noinline)) static int run_gl_fixture(bool resolve, bool probe,
                                                 bool msaa = false, bool clear = false) {
    if (probe) {
        fixture_call_resolve(fixture_probe_callback);
        std::printf("0x%llx\n", (unsigned long long)g_fixture_probe_rva);
        return 0;
    }
    const int width = 4, height = resolve ? 2 : 4;
    NSWindow *window = nil;
    NSOpenGLContext *context = nil;
    if (!fixture_make_gl(width, height, msaa, &window, &context)) return 4;
    int result = 0;
    if (clear) {
        GLuint texture = 0, framebuffer = 0;
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 2, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, nullptr);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        glGenFramebuffersEXT(1, &framebuffer);
        glBindFramebufferEXT(GL_FRAMEBUFFER, framebuffer);
        glFramebufferTexture2DEXT(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0,
                                  GL_TEXTURE_2D, texture, 0);
        glDrawBuffer(GL_COLOR_ATTACHMENT0);
        glViewport(0, 0, 4, 2);
        void (*invoke)(void) = GfxClear;
        if (std::getenv("EU4_TEST_GL_CLEAR_CANDIDATE") != nullptr) {
            /* The test candidate's clear entry ignores its arguments; the
             * direct call site keeps the same observed engine caller as the
             * original boundary. */
            if (void *live = dlsym(RTLD_DEFAULT, "eu4_gl_live_clear"))
                invoke = reinterpret_cast<void (*)(void)>(live);
        }
        fixture_clear_boundary(invoke);
        glFinish();
        glBindFramebufferEXT(GL_FRAMEBUFFER, 0);
        glDeleteFramebuffersEXT(1, &framebuffer);
        glDeleteTextures(1, &texture);
    } else if (resolve) {
        using Resolve = int (*)(void);
        Resolve resolve_copy = (Resolve)dlsym(RTLD_DEFAULT, "eu4_gl_live_resolve");
        if (!resolve_copy) {
            result = 4;
        } else {
            uint8_t blue[4 * 2 * 4];
            for (uint32_t y = 0; y < 2; ++y)
                for (uint32_t x = 0; x < 4; ++x) {
                    uint8_t *pixel = blue + (y * 4 + x) * 4;
                    // GL uploads RGBA; match the Metal fixture's BGRA texels.
                    pixel[0] = (uint8_t)(20 + x * 60);
                    pixel[1] = (uint8_t)(y ? 220 : 30);
                    pixel[2] = (uint8_t)(200 - x * 30);
                    pixel[3] = 255;
                }
            GLuint texture = 0;
            glGenTextures(1, &texture);
            glBindTexture(GL_TEXTURE_2D, texture);
            glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 2, 0, GL_RGBA, GL_UNSIGNED_BYTE, blue);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
            glViewport(0, 0, 4, 2);
            glClearColor(1, 0, 0, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            glBindTexture(GL_TEXTURE_2D, texture);
            fixture_call_resolve(resolve_copy);
            glFinish();
            glDeleteTextures(1, &texture);
        }
    } else {
        using Present = void (*)(void *);
        Present present = (Present)dlsym(RTLD_DEFAULT, "eu4_gl_live_present");
        if (!present) {
            result = 4;
        } else {
            glViewport(0, 0, 4, 4);
            glClearColor(1, 0, 0, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            present((__bridge void *)context);
            glClearColor(0, 1, 0, 1);
            glClear(GL_COLOR_BUFFER_BIT);
            present((__bridge void *)context);
        }
    }
    [context clearDrawable];
    [window orderOut:nil];
    return result;
}

static int run_gl_sequence_fixture(const char *sequence, bool candidate_mode) {
    NSWindow *window = nil;
    NSOpenGLContext *context = nil;
    if (!fixture_make_gl(4, 4, false, &window, &context)) return 4;
    static const char *vertex_source =
        "#version 120\nattribute vec2 in_POSITION;\n"
        "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    static const char *fragment_source =
        "#version 120\nvoid main() { gl_FragColor = vec4(1.0, 1.0, 1.0, 1.0); }\n";
    GLuint vertex = glCreateShader(GL_VERTEX_SHADER);
    GLuint fragment = glCreateShader(GL_FRAGMENT_SHADER);
    glShaderSource(vertex, 1, &vertex_source, nullptr);
    glShaderSource(fragment, 1, &fragment_source, nullptr);
    glCompileShader(vertex);
    glCompileShader(fragment);
    GLuint program = glCreateProgram();
    glAttachShader(program, vertex);
    glAttachShader(program, fragment);
    glBindAttribLocation(program, 0, "in_POSITION");
    glLinkProgram(program);
    glDeleteShader(vertex);
    glDeleteShader(fragment);
    if (!program) return 4;
    glUseProgram(program);
    const float vertices[6] = {-1.0f, -1.0f, 3.0f, -1.0f, -1.0f, 3.0f};
    GLuint buffer = 0;
    glGenBuffers(1, &buffer);
    glBindBuffer(GL_ARRAY_BUFFER, buffer);
    glBufferData(GL_ARRAY_BUFFER, sizeof vertices, vertices, GL_STATIC_DRAW);
    glEnableVertexAttribArray(0);
    glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, nullptr);
    glViewport(0, 0, 4, 4);
    GLuint texture = 0;
    glGenTextures(1, &texture);
    glBindTexture(GL_TEXTURE_2D, texture);
    uint8_t texture_pixels[8 * 4 * 4] = {};
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 8, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, texture_pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    using ClearFn = void (*)(void *, uint32_t, const float *);
    using DrawFn = void (*)(void *, int32_t, int32_t);
    using ResolveFn = int (*)(void);
    ClearFn clear_fn = candidate_mode
        ? reinterpret_cast<ClearFn>(dlsym(RTLD_DEFAULT, "eu4_gl_live_clear")) : nullptr;
    DrawFn draw_fn = candidate_mode
        ? reinterpret_cast<DrawFn>(dlsym(RTLD_DEFAULT, "eu4_gl_live_draw")) : nullptr;
    ResolveFn resolve_fn = candidate_mode
        ? reinterpret_cast<ResolveFn>(dlsym(RTLD_DEFAULT, "eu4_gl_live_resolve")) : nullptr;
    for (const char *cursor = sequence ? sequence : ""; *cursor; ++cursor) {
        const char op = *cursor;
        if (op == 'C') {
            if (clear_fn) clear_fn(nullptr, 1u, nullptr);
            else {
                glClearColor(1.0f, 0.0f, 0.0f, 1.0f);
                glClear(GL_COLOR_BUFFER_BIT);
            }
        } else if (op == 'D') {
            if (draw_fn) draw_fn(nullptr, 0, 0);
            else glDrawArrays(GL_TRIANGLES, 0, 3);
        } else if (op == 'R') {
            glBindTexture(GL_TEXTURE_2D, texture);
            if (resolve_fn) (void)resolve_fn();
            else glCopyTexSubImage2D(GL_TEXTURE_2D, 0, 0, 0, 0, 0, 2, 4);
        } else if (op == 'P') {
            [context flushBuffer];
        } else if (op != ',') {
            [context clearDrawable];
            [window orderOut:nil];
            return 4;
        }
    }
    glFinish();
    glDeleteTextures(1, &texture);
    glDeleteBuffers(1, &buffer);
    glDeleteProgram(program);
    [context clearDrawable];
    [window orderOut:nil];
    return 0;
}

static bool fixture_state(Eu4State *state, uint32_t width, uint32_t height) {
    *state = {};
    for (int i = 0; i < 4; ++i) state->color_mask[i] = 1;
    state->depth_func = 0x201u;
    state->depth_range[1] = 1.0f;
    state->stencil_func = state->alpha_func = 0x207u;
    state->stencil_value_mask = state->stencil_write_mask = 0xffffffffu;
    state->stencil_fail = state->stencil_zfail = state->stencil_zpass = 0x1e00u;
    state->cull_mode = 0x405u;
    state->front_face = 0x901u;
    state->polygon_mode_front = state->polygon_mode_back = 0x1b02u;
    state->alpha_ref = 1.0f;
    state->dither = true;
    state->gl_captured = true;
    state->viewport[2] = width;
    state->viewport[3] = height;
    return true;
}

static int run_metal_config_fixture(const char *config_path, const char *sequence,
                                   uint64_t caller) {
    if (config_path == nullptr || !eu4_live_test_load_request(config_path)) return 2;
    Eu4LiveMetalConfig config = {};
    eu4_live_test_get_config(&config);
    CAMetalLayer *layer = make_layer();
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = {};
    if (eu4_live_metal_adopt(layer, &config, &adapter, reason, sizeof reason) != EU4_OK ||
        adapter == nullptr) return 3;
    auto fail = [&](int code) {
        eu4_live_metal_shutdown(&adapter);
        return code;
    };
    uint32_t backbuffer_width = 4, backbuffer_height = 2;
    if (const char *extent = std::getenv("EU4_TEST_METAL_BACKBUFFER");
        extent != nullptr &&
        (std::sscanf(extent, "%ux%u", &backbuffer_width, &backbuffer_height) != 2 ||
         backbuffer_width == 0 || backbuffer_height == 0 ||
         backbuffer_width > 64 || backbuffer_height > 64))
        return fail(4);
    eu4_live_metal_set_backbuffer_size(adapter, backbuffer_width, backbuffer_height);
    uint32_t target = EU4_NO_TARGET;
    if (std::getenv("EU4_TEST_METAL_CLEAR_TARGET") != nullptr &&
        std::getenv("EU4_TEST_METAL_CLEAR_TARGET_AFTER_OVERFLOW") == nullptr) {
        uint8_t target_header[0x44] = {};
        uint32_t target_texture = EU4_NO_TEXTURE_INDEX;
        if (eu4_live_metal_create_render_target_texture(
                adapter, target_header, backbuffer_width, backbuffer_height,
                0x8058u, 0, &target_texture, &target, reason,
                sizeof reason) != EU4_OK)
            return fail(4);
    } else if (eu4_live_metal_default_target(adapter, &target, reason,
                                              sizeof reason) != EU4_OK) {
        return fail(4);
    }
    static const char *vertex_source =
        "#version 120\nattribute vec2 in_POSITION;\n"
        "void main() { gl_Position = vec4(in_POSITION, 0.0, 1.0); }\n";
    const bool scalar_uniform = std::getenv("EU4_TEST_METAL_SCALAR_UNIFORM") != nullptr;
    const char *fragment_source = scalar_uniform
        ? "#version 120\nuniform vec4 UNIFORM0;\n"
          "void main() { gl_FragColor = UNIFORM0; }\n"
        : "#version 120\nuniform vec4 UNIFORM0[6];\n"
          "void main() { gl_FragColor = UNIFORM0[0] + UNIFORM0[5]; }\n";
    const uint64_t program_bytes = fixture_env_hex("EU4_TEST_METAL_PROGRAM_BYTES", 0);
    if (program_bytes > (1u << 20)) return fail(12);
    std::string vertex_text = vertex_source;
    std::string fragment_text = fragment_source;
    if (program_bytes > vertex_text.size())
        vertex_text.append(program_bytes - vertex_text.size(), ' ');
    if (program_bytes > fragment_text.size())
        fragment_text.append(program_bytes - fragment_text.size(), ' ');
    Eu4ShaderAttributeInput attr_in = {};
    std::snprintf(attr_in.name, sizeof attr_in.name, "in_POSITION");
    attr_in.components = 2;
    uint8_t shader_header[0x78] = {};
    uint32_t sh_slot = UINT32_MAX, program = EU4_NO_PROGRAM;
    char digest[65] = {};
    if (eu4_live_metal_reserve_shader(adapter, &sh_slot, reason, sizeof reason) != EU4_OK ||
        eu4_live_metal_publish_shader(adapter, sh_slot, shader_header, reason, sizeof reason) != EU4_OK ||
        eu4_live_metal_shader_add_stage(adapter, shader_header, true,
            reinterpret_cast<const uint8_t *>(vertex_text.data()), vertex_text.size(),
            digest, sizeof digest, reason, sizeof reason) != EU4_OK ||
        eu4_live_metal_shader_add_stage(adapter, shader_header, false,
            reinterpret_cast<const uint8_t *>(fragment_text.data()), fragment_text.size(),
            digest, sizeof digest, reason, sizeof reason) != EU4_OK ||
        eu4_live_metal_shader_translate_link(adapter, shader_header, &attr_in, 1,
            &program, reason, sizeof reason) != EU4_OK)
        return fail(5);
    const Eu4MetalProgram *program_meta = nullptr;
    if (eu4_live_metal_shader_program(adapter, shader_header, &program, &program_meta,
                                      reason, sizeof reason) != EU4_OK ||
        program_meta == nullptr)
        return fail(5);
    const float vertices[6] = {-1.0f, -1.0f, 3.0f, -1.0f, -1.0f, 3.0f};
    const uint16_t indices[3] = {0, 1, 2};
    const uint64_t history_bytes = fixture_env_hex("EU4_TEST_METAL_HISTORY_BYTES", 0);
    const uint64_t texture_bytes = fixture_env_hex("EU4_TEST_METAL_TEXTURE_BYTES", 0);
    const uint64_t history_frames = fixture_env_hex("EU4_TEST_METAL_HISTORY_FRAMES", 0);
    const bool target_after_overflow = std::getenv("EU4_TEST_METAL_CLEAR_TARGET_AFTER_OVERFLOW") != nullptr;
    if (history_bytes > (1u << 20) || texture_bytes > (1u << 20) || history_frames > 100005)
        return fail(12);
    if (target_after_overflow) {
        if (eu4_live_metal_default_target(adapter, &target, reason, sizeof reason) != EU4_OK)
            return fail(4);
    }
    std::vector<uint8_t> vertex_payload(sizeof vertices + history_bytes, 0);
    std::memcpy(vertex_payload.data(), vertices, sizeof vertices);
    uint8_t vertex_header[12] = {}, index_header[12] = {};
    uint32_t vertex_index = EU4_NO_BUFFER, index_index = EU4_NO_BUFFER;
    if (eu4_live_metal_create_buffer(adapter, vertex_header,
            Eu4Bytes{vertex_payload.data(), vertex_payload.size()}, false,
            &vertex_index, reason, sizeof reason) != EU4_OK ||
        eu4_live_metal_create_buffer(adapter, index_header,
            Eu4Bytes{reinterpret_cast<const uint8_t *>(indices), sizeof indices}, true,
            &index_index, reason, sizeof reason) != EU4_OK)
        return fail(6);
    if (texture_bytes > 0) {
        const uint32_t tex_w = static_cast<uint32_t>((texture_bytes + 3u) / 4u);
        std::vector<uint8_t> tex_pixels(static_cast<size_t>(tex_w) * 4u, 0x5au);
        Eu4TextureLevel tex_level = {};
        tex_level.width = tex_w;
        tex_level.height = 1;
        tex_level.internal_format = 0x8058u;
        tex_level.layout = EU4_LAYOUT_BGRA8;
        tex_level.row_stride = tex_w * 4u;
        tex_level.data = {tex_pixels.data(), tex_pixels.size()};
        Eu4Texture big_tex = {};
        big_tex.target = 0x0de1u;
        big_tex.levels = &tex_level;
        big_tex.level_count = 1;
        uint8_t big_tex_header[0x44] = {};
        uint32_t big_tex_index = EU4_NO_TEXTURE_INDEX;
        if (eu4_live_metal_create_texture(adapter, big_tex_header, &big_tex, false,
                                          &big_tex_index, reason, sizeof reason) != EU4_OK)
            return fail(6);
    }
    if (target_after_overflow) {
        uint8_t target_header[0x44] = {};
        uint32_t target_texture = EU4_NO_TEXTURE_INDEX;
        if (eu4_live_metal_create_render_target_texture(
                adapter, target_header, backbuffer_width, backbuffer_height,
                0x8058u, 0, &target_texture, &target, reason, sizeof reason) != EU4_OK)
            return fail(4);
    }
    Eu4Attribute attribute = {};
    attribute.location = 0;
    std::snprintf(attribute.name, sizeof attribute.name, "in_POSITION");
    attribute.enabled = true;
    attribute.components = 2;
    attribute.gl_type = 0x1406u;
    attribute.stride = 8;
    attribute.buffer_index = vertex_index;
    Eu4State state = {};
    fixture_state(&state, backbuffer_width, backbuffer_height);
    Eu4Operation clear = {};
    clear.kind = EU4_OP_CLEAR;
    clear.value.clear.target = target;
    clear.value.clear.mask = EU4_CLEAR_COLOR;
    clear.value.clear.color[0] = 1.0f;
    clear.value.clear.color[3] = 1.0f;
    clear.value.clear.state = state;
    const float fixture_uniform_values[7 * 4] = {
        1.0f, 1.0f, 1.0f, 1.0f, 0.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f,
        0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f, 0.0f,
        0.25f, 0.5f, 0.75f, 1.0f};
    Eu4Uniform fixture_uniform = {};
    std::snprintf(fixture_uniform.name, sizeof fixture_uniform.name, "%s",
                  scalar_uniform ? "UNIFORM0" : "UNIFORM0[0]");
    fixture_uniform.scalar = EU4_UNIFORM_FLOAT;
    fixture_uniform.rows = 4;
    fixture_uniform.columns = 1;
    fixture_uniform.elements = 7;
    fixture_uniform.data = {reinterpret_cast<const uint8_t *>(fixture_uniform_values),
                            sizeof fixture_uniform_values};
    Eu4Operation draw = {};
    draw.kind = EU4_OP_DRAW;
    draw.value.draw.target = target;
    draw.value.draw.program = program;
    draw.value.draw.draw.mode = 4u;
    draw.value.draw.draw.count = 3u;
    draw.value.draw.draw.instance_count = 1u;
    draw.value.draw.state = state;
    draw.value.draw.attributes = &attribute;
    draw.value.draw.attribute_count = 1;
    draw.value.draw.uniforms = &fixture_uniform;
    draw.value.draw.uniform_count = 1;
    uint8_t destination_header[0x44] = {};
    uint32_t destination_width = 4, destination_height = 2;
    if (const char *extent = std::getenv("EU4_TEST_METAL_DEST_EXTENT");
        extent != nullptr && std::sscanf(extent, "%ux%u", &destination_width, &destination_height) != 2) {
        destination_width = 4;
        destination_height = 2;
    }
    if (destination_width == 0 || destination_height == 0 ||
        destination_width > 64 || destination_height > 64)
        return fail(11);
    std::vector<uint8_t> destination_pixels((size_t)destination_width *
                                            destination_height * 4u, 0);
    Eu4TextureLevel destination_level = {};
    destination_level.width = destination_width;
    destination_level.height = destination_height;
    destination_level.internal_format = 0x8058u;
    destination_level.layout = EU4_LAYOUT_BGRA8;
    destination_level.row_stride = destination_width * 4u;
    destination_level.data = {destination_pixels.data(), destination_pixels.size()};
    Eu4Texture destination_texture = {};
    destination_texture.target = 0x0de1u;
    destination_texture.levels = &destination_level;
    destination_texture.level_count = 1;
    uint32_t destination_index = EU4_NO_TEXTURE_INDEX;
    if (sequence != nullptr && sequence[0] == 'P' && config.direct_has_caller) {
        Eu4Operation seed = {};
        seed.kind = EU4_OP_CLEAR;
        seed.value.clear.target = target;
        seed.value.clear.mask = EU4_CLEAR_COLOR;
        seed.value.clear.color[3] = 1.0f;
        seed.value.clear.state = state;
        const uint64_t seed_caller = config.direct_caller == 1 ? 2 : 1;
        if (eu4_live_metal_submit_op_at_program(
                adapter, &seed, seed_caller, nullptr, reason, sizeof reason) != EU4_OK)
            return fail(10);
    }
    if (history_frames > 0) {
        Eu4Operation frame_op = {};
        frame_op.kind = EU4_OP_FRAME;
        for (uint64_t i = 0; i < history_frames; ++i) {
            if (eu4_live_metal_submit_op_at_program(
                    adapter, &frame_op, caller, nullptr, reason, sizeof reason) != EU4_OK)
                return fail(10);
        }
    }
    for (const char *cursor = sequence ? sequence : ""; *cursor; ++cursor) {
        const char op = *cursor;
        Eu4Status status = EU4_OK;
        if (op == 'C' || op == 'L' || op == 'S' || op == 'M') {
            Eu4Operation selected_clear = clear;
            if (op == 'S') {
                selected_clear.value.clear.state.scissor = true;
                selected_clear.value.clear.state.scissor_box[0] = 0;
                selected_clear.value.clear.state.scissor_box[1] = 0;
                selected_clear.value.clear.state.scissor_box[2] = 1;
                selected_clear.value.clear.state.scissor_box[3] = 1;
            } else if (op == 'M') {
                selected_clear.value.clear.state.color_mask[1] = 0;
            }
            status = eu4_live_metal_submit_op_at_program(
                adapter, &selected_clear, op == 'L' && caller != 1 ? 1 : caller, nullptr,
                reason, sizeof reason);
        } else if (op == 'D' || op == 'I') {
            draw.value.draw.draw.indexed = op == 'I';
            draw.value.draw.draw.index_buffer = op == 'I' ? index_index : EU4_NO_BUFFER;
            draw.value.draw.draw.index_type = op == 'I' ? 0x1403u : 0u;
            status = eu4_live_metal_submit_op_at_program(
                adapter, &draw, caller, program_meta, reason, sizeof reason);
        } else if (op == 'P') {
            status = eu4_live_metal_present(adapter, caller, reason, sizeof reason);
        } else if (op == 'R') {
            if (destination_index == EU4_NO_TEXTURE_INDEX &&
                eu4_live_metal_create_texture(adapter, destination_header, &destination_texture,
                    false, &destination_index, reason, sizeof reason) != EU4_OK)
                status = EU4_EXECUTION_ERROR;
            if (status == EU4_OK) {
                bool observed = false;
                status = eu4_live_metal_resolve_texture(adapter, target, destination_header,
                    2, backbuffer_height, reason, sizeof reason, caller, &observed);
            }
        } else if (op == ',') {
            continue;
        } else {
            return fail(7);
        }
        if (status != EU4_OK) {
            std::fprintf(stderr, "metal config fixture failed at %c: %s\n", op, reason);
            return fail(8);
        }
    }
    eu4_live_test_set_report_adapter(adapter);
    const bool wrote = eu4_live_test_complete_direct(adapter);
    eu4_live_metal_shutdown(&adapter);
    return wrote ? 0 : 9;
}

static int run_simple_presentation_fixture(const char *out_dir) {
    CAMetalLayer *layer = make_layer();
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    Eu4LiveMetalConfig config = {};
    config.checkpoint_out_dir = out_dir;
    config.present_indices[0] = 1;
    config.present_indices[1] = 2;
    config.present_count = 2;
    config.workload_operations = 16;
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = {};
    if (eu4_live_metal_adopt(layer, &config, &adapter, reason, sizeof reason) != EU4_OK ||
        adapter == nullptr) return 1;
    const uint64_t caller = fixture_env_hex("EU4_TEST_SIMPLE_FRAME_CALLER", 0x1234u);
    eu4_live_metal_set_backbuffer_size(adapter, 4, 4);
    uint32_t target = EU4_NO_TARGET;
    if (eu4_live_metal_default_target(adapter, &target, reason, sizeof reason) != EU4_OK) {
        eu4_live_metal_shutdown(&adapter);
        return 1;
    }
    for (int frame = 0; frame < 2; ++frame) {
        Eu4Operation clear = {};
        clear.kind = EU4_OP_CLEAR;
        clear.value.clear.target = target;
        clear.value.clear.mask = EU4_CLEAR_COLOR;
        clear.value.clear.color[0] = frame ? 0.0f : 1.0f;
        clear.value.clear.color[1] = frame ? 1.0f : 0.0f;
        clear.value.clear.color[2] = 0.0f;
        clear.value.clear.color[3] = 1.0f;
        fixture_state(&clear.value.clear.state, 4, 4);
        if (eu4_live_metal_submit_op(adapter, &clear, reason, sizeof reason) != EU4_OK ||
            eu4_live_metal_present(adapter, caller, reason, sizeof reason) != EU4_OK) {
            eu4_live_metal_shutdown(&adapter);
            return 1;
        }
    }
    eu4_live_metal_shutdown(&adapter);
    return 0;
}

static int run_simple_resolve_fixture(const char *out_dir) {
    CAMetalLayer *layer = make_layer();
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    const uint32_t caller = (uint32_t)fixture_env_hex("EU4_TEST_SIMPLE_RESOLVE_CALLER", 0x4321u);
    const uint32_t occurrence = (uint32_t)fixture_env_hex("EU4_TEST_SIMPLE_RESOLVE_OCCURRENCE", 1u);
    Eu4LiveMetalConfig config = {};
    config.checkpoint_out_dir = out_dir;
    config.resolve_caller = caller;
    config.resolve_occurrence = occurrence;
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = {};
    if (eu4_live_metal_adopt(layer, &config, &adapter, reason, sizeof reason) != EU4_OK ||
        adapter == nullptr) return 1;
    eu4_live_metal_set_backbuffer_size(adapter, 4, 2);
    uint32_t target = EU4_NO_TARGET;
    if (fixture_env_hex("EU4_TEST_SIMPLE_RESOLVE_MSAA", 0)) {
        Eu4Target source = {};
        source.color_texture = -1;
        source.width = 4;
        source.height = 2;
        source.internal_format = 0x8058u;
        source.samples = 4;
        source.drawable = true;
        for (int i = 0; i < 4; ++i) source.color_bits[i] = 8;
        source.initialization = EU4_ATTACHMENT_UNDEFINED;
        int32_t source_texture = -1;
        if (metal_incremental_create_target(
                eu4_live_metal_resources(adapter), &source, false, &target,
                &source_texture, reason, sizeof reason) != EU4_OK) {
            eu4_live_metal_shutdown(&adapter);
            return 1;
        }
    } else if (eu4_live_metal_default_target(adapter, &target, reason, sizeof reason) != EU4_OK) {
        eu4_live_metal_shutdown(&adapter);
        return 1;
    }
    Eu4Operation clear = {};
    clear.kind = EU4_OP_CLEAR;
    clear.value.clear.target = target;
    clear.value.clear.mask = EU4_CLEAR_COLOR;
    clear.value.clear.color[0] = 1.0f;
    clear.value.clear.color[3] = 1.0f;
    fixture_state(&clear.value.clear.state, 4, 2);
    if (eu4_live_metal_submit_op(adapter, &clear, reason, sizeof reason) != EU4_OK) {
        eu4_live_metal_shutdown(&adapter);
        return 1;
    }
    uint8_t blue[4 * 2 * 4];
    for (uint32_t y = 0; y < 2; ++y)
        for (uint32_t x = 0; x < 4; ++x) {
            uint8_t *pixel = blue + (y * 4 + x) * 4;
            pixel[0] = (uint8_t)(200 - x * 30);
            pixel[1] = (uint8_t)(y ? 220 : 30);
            pixel[2] = (uint8_t)(20 + x * 60);
            pixel[3] = 255;
        }
    uint8_t destination_header[0x44] = {};
    Eu4TextureLevel level = {};
    level.width = 4;
    level.height = 2;
    level.internal_format = 0x8058u;
    level.layout = EU4_LAYOUT_BGRA8;
    level.row_stride = 16;
    level.data = {blue, sizeof blue};
    Eu4Texture texture = {};
    texture.target = 0x0de1u;
    texture.levels = &level;
    texture.level_count = 1;
    uint32_t destination_index = EU4_NO_TEXTURE_INDEX;
    if (eu4_live_metal_create_texture(adapter, destination_header, &texture, false,
                                      &destination_index, reason, sizeof reason) != EU4_OK) {
        eu4_live_metal_shutdown(&adapter);
        return 1;
    }
    bool observed = false;
    if (eu4_live_metal_resolve_texture(adapter, target, destination_header, 2, 2,
                                       reason, sizeof reason, caller, &observed) != EU4_OK ||
        !observed) {
        eu4_live_metal_shutdown(&adapter);
        return 1;
    }
    Eu4LiveMetalReport report = {};
    eu4_live_metal_get_report(adapter, &report);
    const auto &destination = report.destination;
    NSDictionary *document = @{
        @"caller_rva": @(destination.caller), @"occurrence": @(destination.occurrence),
        @"function": @"_GfxResolve", @"resource": @"destination", @"phase": @"after",
        @"texture": @(destination.texture), @"level": @0,
        @"native": @"metal_incremental_resolve_texture",
        @"width": @(destination.width), @"height": @(destination.height),
        @"samples": @(destination.samples), @"format": @(destination.format),
        @"layout": destination.bgra ? @"BGRA8" : @"RGBA8",
        @"target_backed": @(destination.target_backed ? YES : NO),
        @"origin": destination.target_backed ? @"top_left" : @"lower_left",
        @"file": @"destination-post.bgra", @"sha256": @(destination.sha256),
        @"source_width": @(destination.source_width),
        @"source_height": @(destination.source_height),
        @"source_format": @(destination.source_format),
        @"source_samples": @(destination.source_samples),
        @"resolve_width": @(destination.resolve_width),
        @"resolve_height": @(destination.resolve_height),
        @"source_drawable": @(destination.source_drawable ? YES : NO),
        @"source_before_sha256": destination.source_before_valid
            ? @(destination.source_before_sha256) : [NSNull null],
        @"destination_before_sha256": destination.destination_before_valid
            ? @(destination.destination_before_sha256) : [NSNull null],
        @"deadline_exceeded": @(report.deadline_exceeded ? YES : NO),
    };
    write_fixture_json([@(out_dir) stringByAppendingPathComponent:@"native-destination.json"],
                       document);
    eu4_live_metal_shutdown(&adapter);
    return 0;
}


}  // namespace

int main() {
    eu4_live_test_set_stop_terminate(unexpected_stop);
    if (const char *fixture = std::getenv("EU4_TEST_GL_FIXTURE");
        fixture && fixture[0]) {
        const bool msaa = std::strcmp(fixture, "resolve-msaa") == 0;
        const bool probe = std::strcmp(fixture, "resolve-probe") == 0;
        const bool clear = std::strcmp(fixture, "clear") == 0;
        const bool resolve = !clear &&
            (msaa || probe || std::strcmp(fixture, "resolve") == 0);
        return run_gl_fixture(resolve, probe, msaa, clear);
    }
    if (const char *sequence = std::getenv("EU4_TEST_GL_SEQUENCE");
        sequence && sequence[0]) {
        return run_gl_sequence_fixture(sequence,
            std::getenv("EU4_TEST_GL_CANDIDATE_SEQUENCE") != nullptr);
    }
    if (const char *config_path = std::getenv("EU4_TEST_METAL_CONFIG");
        config_path && config_path[0]) {
        const char *sequence = std::getenv("EU4_TEST_METAL_SEQUENCE");
        const uint64_t caller = fixture_env_hex("EU4_TEST_METAL_CALLER", 0x1234u);
        return run_metal_config_fixture(config_path, sequence, caller);
    }
    if (const char *out_dir = std::getenv("EU4_TEST_SIMPLE_PRESENTATION_DIR");
        out_dir && out_dir[0])
        return run_simple_presentation_fixture(out_dir);
    if (const char *out_dir = std::getenv("EU4_TEST_SIMPLE_RESOLVE_DIR");
        out_dir && out_dir[0])
        return run_simple_resolve_fixture(out_dir);
    if (const char *out_dir = std::getenv("EU4_TEST_SCENARIO_DIR"); out_dir && out_dir[0])
        return eu4_gl_shadow_test_record_scenario(out_dir) ? 0 : 1;
    @autoreleasepool {
        control_adapter_and_fallback_lifecycle();
        control_init_abi_witness_and_state_refusals();
        control_partial_failure_and_retry();
        control_settings_walk();
        control_default_target_and_resource_registries();
        control_native_presentation_refusals();
        control_engine_resource_creation();
        control_shader_registry_and_projection();
        control_first_engine_clear_checkpoint();
        control_blend_alpha_normalization();
        control_incremental_msaa_lifetime_controls();
        control_site_table_guards_and_hardening();
        control_patch_transaction();
        control_reconstructed_gl_entry();
        control_shadow_execution_controls();
        control_shadow_timing_controls();
        control_shared_drawable_equivalence();
        control_texture_readback_helpers();
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}

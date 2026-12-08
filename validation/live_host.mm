// Native host controls for E.3a exclusive Metal initialization: adapter
// reservation/rollback, failed/active/none master ownership (R12/R13),
// +0xac viewport & positive dim checks (R14), R16 post-reserve fault,
// R3/R6/R7/R15 hardening, signed settings walk, and live_patch TX.

#include <csetjmp>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <mach/mach_vm.h>
#include <objc/runtime.h>
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#include "engine/gfx_init_metal.hpp"
#include "live/eu4_metal_live.h"
#include "live/live_patch.h"
#include "live/metal_live_adapter.h"
#include "metal/internal.h"

extern "C" {
void eu4_live_test_set_stop_terminate(void (*terminate)(void));
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path);
void eu4_live_test_set_witness(void *master, const void *slot, const void *window,
                               void *adapter, void *layer);
bool eu4_live_test_write_report(void);
}

using namespace eu4::re::gfx;

namespace {

int g_checks = 0, g_failures = 0, g_stop_caught = 0;
std::jmp_buf g_stop_jmp;
[[noreturn]] void unexpected_stop() {
    std::fprintf(stderr, "FAIL: unexpected stop_ex during host test\n");
    _exit(1);
}
void stop_hook() { g_stop_caught = 1; std::longjmp(g_stop_jmp, 1); }

void check(bool ok, const char *ctrl, const char *what) {
    ++g_checks;
    if (!ok) { ++g_failures; std::fprintf(stderr, "FAIL %s: %s\n", ctrl, what); }
}
void pass(const char *ctrl) { std::printf("PASS %s\n", ctrl); }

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
    Eu4Status st = eu4_live_metal_adopt(layer, &adapter, reason, sizeof reason);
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
    check(eu4_live_metal_adopt(nil, &bad, nullptr, 0) != EU4_OK && bad == nullptr &&
              eu4_live_metal_adopt(dummy, nullptr, nullptr, 0) != EU4_OK,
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
          c, "single fixed slot must validate inputs, retry same header, and refuse second entry");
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
        uint8_t bad_blend[kGfxInitBlendHeaderSize] = {}, bad_depth[kGfxInitDepthHeaderSize] = {};
        uint8_t bad_raster[kGfxInitRasterHeaderSize] = {};
        store_u32(bad_blend + 0x24, 0, 1);
        store_u32(bad_blend + 0x24, 4, 0x302u);
        check(gfx_apply_blend(master, bad_blend, 1) != 0 &&
                  gfx_apply_depth(master, bad_depth, 1) != 0 &&
                  gfx_apply_raster(master, bad_raster, 1) != 0,
              c, "unsupported or zeroed states must be refused");
        std::memcpy(bad_raster, raster, kGfxInitRasterHeaderSize);
        store_u32(bad_raster, 8, 0x901u);
        auto *mbytes = static_cast<uint8_t *>(master);
        mbytes[kGfxInitWireframeOffset] = 1;
        check(gfx_apply_raster(master, raster, 1) != 0 && gfx_apply_raster(master, bad_raster, 1) != 0 &&
                  std::memcmp(snap_before, mbytes + kGfxInitBlendSnapshotOffset, sizeof snap_before) == 0,
              c, "wireframe or tampered apply must refuse without touching snapshots");
        mbytes[kGfxInitWireframeOffset] = 0;
        check(gfx_apply_raster(master, raster, 1) == 0, c, "cleared wireframe must apply normally");

        char rpath[] = "/tmp/eu4-live-witness-XXXXXX";
        int fd = mkstemp(rpath);
        if (fd >= 0) close(fd);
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
    char rpath[] = "/tmp/eu4-live-r13-XXXXXX";
    int fd = mkstemp(rpath);
    if (fd >= 0) close(fd);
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
              read_u32(settings, 0x14) == 0 && read_u32(settings, 0x20) == 0x400u &&
              read_u32(settings, 0x18) == 0x300u && read_u32(settings, 0x1c) == 0x300u,
          c, "signed settings walk threshold or trailing bytes failed");
    if (g_failures == base) pass(c);
}

enum class Invoke : uint8_t { NoArg, Pointer, Splash, Reset };

// Replacement wrappers keep their engine signatures; only the ordinary
// fail-stop guards are entered through the no-argument form.
void invoke_site(const Eu4LiveSite *site, void *arg, Invoke how) {
    switch (how) {
        case Invoke::NoArg: site->wrapper(); break;
        case Invoke::Pointer: reinterpret_cast<void (*)(void *)>(site->wrapper)(arg); break;
        case Invoke::Splash:
            (void)reinterpret_cast<void *(*)(void *, int, uint32_t)>(site->wrapper)(arg, 0, 0);
            break;
        case Invoke::Reset: (void)reinterpret_cast<int (*)(void *)>(site->wrapper)(arg); break;
    }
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
        "_SDL_GL_SwapWindow_REAL", "_glewInit",
    };
    bool all_present = !bad_cs;
    for (const char *sym : must) all_present = all_present && find_site(sites, count, sym) != nullptr;
    check(count == 114 && repl == 9 && dest == 3 && call == 2 && guard == 56 && trap == 44 && all_present,
          c, "114-row site table counts or required R1 entries mismatch");

    char rpath[] = "/tmp/eu4-live-host-report-XXXXXX";
    int fd = mkstemp(rpath);
    if (fd >= 0) close(fd);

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
        if (setjmp(g_stop_jmp) == 0) invoke_site(&sites[i], nullptr, Invoke::Pointer);
        check(g_stop_caught == 0, c, sites[i].symbol);
        NSDictionary *j = catch_stop(true, true, true, rpath,
                                     [&] { invoke_site(&sites[i], foreign_hdr, Invoke::Pointer); });
        check(j != nil && [j[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
                  [j[@"phase"] isEqual:@"after_init"], c, sites[i].symbol);
    }

    const struct {
        const char *sym; bool init_ok; void *arg; Invoke how; const char *kind, *phase;
    } stop_cases[] = {
        {"_GfxCreateVertexBuffer", false, nullptr, Invoke::NoArg, "premature_stop", "before_init"},
        {"_GfxCreateVertexBuffer", true, nullptr, Invoke::NoArg, "expected_unsupported_engine_boundary", "after_init"},
        {"_SDL_GL_SwapWindow_REAL", true, nullptr, Invoke::NoArg, "prohibited_gl_dependency", "after_init"},
        {"_SDL_CreateRenderer_REAL", true, nullptr, Invoke::NoArg, "prohibited_gl_dependency", "after_init"},
        {"SDL_CreateRenderer splash callsite", true, foreign_hdr, Invoke::Splash, "engine_invariant_failure", "after_init"},
        {"glGetString", true, nullptr, Invoke::NoArg, "gl_trap", "after_init"},
        {"_GfxShutdown", true, unmapped, Invoke::Pointer, "engine_invariant_failure", "after_init"},
        {"_GfxReset", true, unmapped, Invoke::Reset, "engine_invariant_failure", "after_init"},
    };
    for (const auto &sc : stop_cases) {
        const Eu4LiveSite *s = find_site(sites, count, sc.sym);
        NSDictionary *j = catch_stop(sc.init_ok, sc.init_ok, sc.init_ok, rpath,
                                     [&] { invoke_site(s, sc.arg, sc.how); });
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
                                     [&] { invoke_site(&sites[i], nullptr, Invoke::NoArg); });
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
_patch_end:
.text
)");

extern "C" const uint8_t patch_base[], patch_cold[], patch_entry[], patch_other[], patch_end[];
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

}  // namespace

int main() {
    eu4_live_test_set_stop_terminate(unexpected_stop);
    @autoreleasepool {
        control_adapter_and_fallback_lifecycle();
        control_init_abi_witness_and_state_refusals();
        control_partial_failure_and_retry();
        control_settings_walk();
        control_site_table_guards_and_hardening();
        control_patch_transaction();
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}

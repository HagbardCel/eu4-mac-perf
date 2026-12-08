// Native host controls for E.3a exclusive Metal initialization: adapter/fallback
// lifecycle, poisoned/OOM/R2 rollback, +0x180/+0x194 ABI & R7 witness contracts,
// signed settings walk, 114-row site/R1/R3/R6 dispositions, and live_patch TX.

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
#include <sys/mman.h>
#include <sys/wait.h>
#include <unistd.h>

#include "engine/gfx_init_metal.hpp"
#include "live/eu4_metal_live.h"
#include "live/live_patch.h"
#include "live/metal_live_adapter.h"

extern "C" {
void eu4_live_test_set_stop_terminate(void (*terminate)(void));
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path);
void eu4_live_test_set_witness(const void *master, const void *slot, const void *window,
                               void *adapter, void *layer);
bool eu4_live_test_write_report(void);
}

using namespace eu4::re::gfx;

namespace {

int g_checks = 0, g_failures = 0;
std::jmp_buf g_stop_jmp;
int g_stop_caught = 0;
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

struct HostState {
    std::vector<void *> live;
    int allocs = 0, frees = 0, fail_alloc = 0, fail_depth = 0, fail_fb = 0;
    bool shutdown_before_free = false;
    Eu4LiveMetalAdapter **slot = nullptr;
    static HostState *cur;
};
HostState *HostState::cur = nullptr;

void *poison_alloc(size_t bytes) {
    HostState *s = HostState::cur;
    if (++s->allocs == s->fail_alloc) return nullptr;
    void *p = std::malloc(bytes);
    if (p != nullptr) { std::memset(p, 0xa5, bytes); s->live.push_back(p); }
    return p;
}
void poison_free(void *p) {
    if (p == nullptr) return;
    HostState *s = HostState::cur;
    ++s->frees;
    for (size_t i = 0; i < s->live.size(); ++i) {
        if (s->live[i] == p) { s->live.erase(s->live.begin() + i); break; }
    }
    std::memset(p, 0xde, 8);
    std::free(p);
}

bool host_depth(void *ctx, const Eu4State &st) {
    return !(HostState::cur && HostState::cur->fail_depth) &&
           eu4_live_metal_create_depth_state(static_cast<Eu4LiveMetalAdapter *>(ctx), &st);
}
int host_fallback(void *ctx, const void *h, uint32_t w, uint32_t ht) {
    if (HostState::cur && HostState::cur->fail_fb) return -1;
    uint32_t ignored = EU4_NO_TEXTURE_INDEX;
    return eu4_live_metal_create_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), h, w, ht,
                                          &ignored, nullptr, 0);
}
void host_shutdown(void **ctx_slot) {
    if (HostState::cur) {
        HostState *s = HostState::cur;
        s->shutdown_before_free = (s->frees == 0 && !s->live.empty());
        if (s->slot) *s->slot = nullptr;
    }
    eu4_live_metal_shutdown(reinterpret_cast<Eu4LiveMetalAdapter **>(ctx_slot));
}

GfxInitEnv make_env(Eu4LiveMetalAdapter *adapter) {
    return GfxInitEnv{adapter, reinterpret_cast<void *>(0x1234), 1728, 1117,
                      eu4_live_metal_max_texture(adapter), nullptr,
                      host_depth, host_fallback, host_shutdown, poison_alloc, poison_free};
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

void check_fallback_pixels(id<MTLTexture> tex, const char *c, const char *msg) {
    uint8_t pixels[64] = {};
    if (tex != nil) [tex getBytes:pixels bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
    check(tex != nil && tex.width == 4 && tex.height == 4 &&
              tex.pixelFormat == MTLPixelFormatBGRA8Unorm && all_bytes(pixels, 0, sizeof pixels, 0xffu),
          c, msg);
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
    check(eu4_live_metal_has_queue(adapter), c, "adapter command queue must be live");

    uint8_t h1[4] = {}, h2[4] = {};
    uint32_t i1 = EU4_NO_TEXTURE_INDEX, i2 = EU4_NO_TEXTURE_INDEX;
    check(eu4_live_metal_create_fallback(adapter, h1, 0, 4, &i1, nullptr, 0) != 0 &&
              eu4_live_metal_create_fallback(adapter, nullptr, 4, 4, &i1, nullptr, 0) != 0 &&
              eu4_live_metal_create_fallback(adapter, h1, 4, 4, &i1, nullptr, 0) == 0 &&
              i1 != EU4_NO_TEXTURE_INDEX &&
              eu4_live_metal_create_fallback(adapter, h2, 4, 4, &i2, nullptr, 0) != 0,
          c, "single fixed slot must validate inputs, publish fallback and refuse second entry");
    check_fallback_pixels(metal_texture(eu4_live_metal_resources(adapter), i1), c, "initial fallback pixels");
    check(eu4_live_metal_destroy_fallback(adapter, h1, nullptr, 0) == 0 &&
              eu4_live_metal_lookup_texture(adapter, h1) == EU4_NO_TEXTURE_INDEX &&
              metal_texture(eu4_live_metal_resources(adapter), i1) == nil,
          c, "retired fallback remained live");
    check(eu4_live_metal_create_fallback(adapter, h1, 4, 4, &i2, nullptr, 0) == 0 &&
              i2 != i1 && eu4_live_metal_lookup_texture(adapter, h1) == i2,
          c, "recreated fallback must allocate new slot");
    check_fallback_pixels(metal_texture(eu4_live_metal_resources(adapter), i2), c, "recreated fallback pixels");
    eu4_live_metal_shutdown(&adapter);
    check(adapter == nullptr, c, "slot shutdown must clear caller pointer");
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

const Eu4LiveSite *find_site(const Eu4LiveSite *sites, int count, const char *sym) {
    for (int i = 0; i < count; ++i) {
        if (sites[i].symbol && std::strcmp(sites[i].symbol, sym) == 0) return &sites[i];
    }
    return nullptr;
}

template <typename Fn>
NSDictionary *catch_stop(bool init_ok, bool handoff_ok, bool active, const char *report_path, Fn fn) {
    eu4_live_test_set_state(init_ok, handoff_ok, active, report_path);
    eu4_live_test_set_stop_terminate(stop_hook);
    g_stop_caught = 0;
    if (setjmp(g_stop_jmp) == 0) fn();
    eu4_live_test_set_stop_terminate(nullptr);
    if (g_stop_caught != 1) return nil;
    NSData *data = [NSData dataWithContentsOfFile:@(report_path)];
    return data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
}

void control_init_abi_witness_and_state_refusals() {
    const char *c = "init_abi_witness_and_state_refusals";
    const int base = g_failures;
    CAMetalLayer *layer = nil;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c, &layer);
    if (adapter == nullptr) return;
    HostState st;
    st.slot = &adapter;
    HostState::cur = &st;
    GfxInitEnv env = make_env(adapter);
    void *master = gfx_init_begin(env);
    check(master != nullptr && read_ptr(master, 0) == master &&
              all_bytes(master, 8, kGfxInitMasterSize - 8, 0),
          c, "master must be zeroed over dirty allocator");
    if (master != nullptr) {
        uint8_t handle[0x20] = {};
        store_u32(handle, 0, 1);
        store_u32(handle, 0x18, 0x2a);
        GfxInitMetalState state{};
        int rc = gfx_init_fill(master, handle, env, &state, nullptr, 0);
        void *blend = read_ptr(master, kGfxInitBlendSlotOffset), *depth = read_ptr(master, kGfxInitDepthSlotOffset);
        void *raster = read_ptr(master, kGfxInitRasterSlotOffset), *fb = read_ptr(master, kGfxInitFallbackSlotOffset);
        const auto *caps = static_cast<const uint8_t *>(master) + kGfxInitCapsOffset;
        check(rc == 0 && blend && depth && raster && fb &&
                  read_u32(master, kGfxInitPrimitiveOffset) == 4 &&
                  read_u32(master, kGfxInitWindowSizeOffset) == 1728 &&
                  read_u32(master, kGfxInitWindowSizeOffset + 4) == 1117 &&
                  read_u32(master, kGfxInitSourceOffset) == 0x2a &&
                  read_ptr(master, kGfxInitWindowOffset) == env.window &&
                  read_ptr(master, kGfxInitBackendContextOffset) == adapter &&
                  static_cast<const uint8_t *>(master)[kGfxInitWireframeOffset] == 0 &&
                  read_u32(master, kGfxInitRasterSnapshotOffset) == 0x405u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 4) == 0x1b02u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 8) == 0x900u &&
                  read_u32(master, kGfxInitCapsOffset) == env.max_texture_dimension &&
                  env.max_texture_dimension >= 4096 && caps[4] == 1 && caps[5] == 1 &&
                  caps[6] == 1 && all_bytes(caps, 7, 4, 0) &&
                  read_u32(fb, 0x1c) == 0x8058u && read_u32(fb, 0x20) == 0x80e1u &&
                  read_u32(fb, 0x24) == 0x1401u && read_u32(fb, kGfxInitFallbackHeaderImageOffset + 8) == 0xb &&
                  eu4_live_metal_lookup_texture(adapter, fb) != EU4_NO_TEXTURE_INDEX &&
                  read_u32(blend, 0x1c) == 0x206u && read_u32(depth, 0x14) == 0x207u,
              c, "master ABI, caps, snapshots or fallback header mismatch");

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

        // R7: init_witness records live device/queue/layer/fallback/snapshot state into JSON.
        char rpath[] = "/tmp/eu4-live-witness-XXXXXX";
        int fd = mkstemp(rpath);
        if (fd >= 0) close(fd);
        int sc = 0;
        const Eu4LiveSite *vb = find_site(eu4_live_sites(&sc), sc, "_GfxCreateVertexBuffer");
        void *slot = master;
        NSDictionary *wj = catch_stop(true, true, true, rpath, [&] {
            eu4_live_test_set_witness(master, &slot, env.window, adapter, (__bridge void *)layer);
            vb->wrapper();
        });
        NSDictionary *iw = wj[@"init_witness"];
        check(iw != nil && [iw[@"queue_present"] boolValue] && [iw[@"device_name"] length] > 0 &&
                  [iw[@"fallback_pixel_format"] unsignedIntValue] == MTLPixelFormatBGRA8Unorm &&
                  [iw[@"caps_hex"] length] == 22 && [iw[@"blend_snapshot_hex"] length] == 72 &&
                  [iw[@"depth_snapshot_hex"] length] == 72 && [iw[@"raster_snapshot_hex"] length] == 32 &&
                  [iw[@"fallback_index"] unsignedIntValue] != EU4_NO_TEXTURE_INDEX,
              c, "R7 init_witness JSON fields missing or malformed");
        std::remove(rpath);

        gfx_init_teardown(&slot, &state);
        check(slot == nullptr && state.master == nullptr && st.shutdown_before_free &&
                  adapter == nullptr && st.live.empty() && st.allocs == 5 && st.frees == 5,
              c, "full teardown must invoke shutdown_ctx before free and zero live blocks");
    }
    HostState::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_partial_failure_and_retry() {
    const char *c = "partial_failure_and_retry";
    const int base = g_failures;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    HostState st;
    HostState::cur = &st;

    const struct {
        int fail_alloc; bool drop_depth; int fail_depth; int fail_fb; bool drop_max_tex;
    } faults[] = {
        {1, false, 0, 0, false}, {2, false, 0, 0, false}, {3, false, 0, 0, false},
        {4, false, 0, 0, false}, {5, false, 0, 0, false}, {0, true, 0, 0, false},
        {0, false, 1, 0, false}, {0, false, 0, 1, false}, {0, false, 0, 0, true},
    };
    for (const auto &fc : faults) {
        Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
        if (adapter == nullptr) { HostState::cur = nullptr; return; }
        st = HostState{};
        st.slot = &adapter;
        st.fail_alloc = fc.fail_alloc;
        st.fail_depth = fc.fail_depth;
        st.fail_fb = fc.fail_fb;
        GfxInitEnv env = make_env(adapter);
        if (fc.drop_depth) env.create_depth_state = nullptr;
        if (fc.drop_max_tex) env.max_texture_dimension = 0;
        void *master = gfx_init_begin(env);
        if (fc.fail_alloc == 1) {
            check(master == nullptr && st.live.empty(), c, "OOM leak on master");
            eu4_live_metal_shutdown(&adapter);
            continue;
        }
        GfxInitMetalState init_st{};
        check(master != nullptr && gfx_init_fill(master, handle, env, &init_st, nullptr, 0) != 0 &&
                  st.shutdown_before_free && adapter == nullptr && init_st.env.ctx == nullptr &&
                  read_ptr(master, kGfxInitBackendContextOffset) == nullptr &&
                  read_ptr(master, kGfxInitBlendSlotOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "R2 rollback must destroy init backend ctx before freeing headers and clear slots");
        void *slot = master;
        gfx_init_teardown(&slot, &init_st);
        check(slot == nullptr && st.live.empty(), c, "post-fault teardown leaked");
    }

    if (Eu4LiveMetalAdapter *retry = adopt_from_frame(c)) {
        st = HostState{};
        st.slot = &retry;
        GfxInitEnv env = make_env(retry);
        void *m2 = gfx_init_begin(env), *slot = m2;
        GfxInitMetalState s2{};
        check(gfx_init_fill(m2, handle, env, &s2, nullptr, 0) == 0, c, "retry fill failed");
        gfx_init_teardown(&slot, &s2);
        check(slot == nullptr && retry == nullptr && st.live.empty(), c, "retry teardown leaked");
    }
    HostState::cur = nullptr;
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
    uint64_t expected_span = 0x30000000300ULL, span = 0;
    std::memcpy(&span, settings + 0x18, sizeof span);
    bool walked = eu4_live_metal_settings_walk(4, settings) == 0;
    std::memcpy(&span, settings + 0x18, sizeof span);
    check(walked && records[4] == 1 && records[16] == 0 && records[28] == 0 && records[40] == 1 &&
              all_bytes(records + 12, 5, 7, 0x7au) && settings[0x10] == 1 &&
              read_u32(settings, 0x14) == 0 && read_u32(settings, 0x20) == 0x400u && span == expected_span,
          c, "signed settings walk threshold or trailing bytes failed");
    if (g_failures == base) pass(c);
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
    const struct {
        const char *sym; bool init_ok; void *arg; const char *want_kind; const char *want_phase;
    } stop_cases[] = {
        {"_GfxDestroyDepthStencilState", true, foreign_hdr, "expected_unsupported_engine_boundary", "after_init"},
        {"_GfxCreateVertexBuffer", false, nullptr, "premature_stop", "before_init"},
        {"_GfxCreateVertexBuffer", true, nullptr, "expected_unsupported_engine_boundary", "after_init"},
        {"_SDL_GL_SwapWindow_REAL", true, nullptr, "prohibited_gl_dependency", "after_init"},
        {"_SDL_CreateRenderer_REAL", true, nullptr, "prohibited_gl_dependency", "after_init"},
        {"SDL_CreateRenderer splash callsite", true, foreign_hdr, "engine_invariant_failure", "after_init"},
        {"glGetString", true, nullptr, "gl_trap", "after_init"},
        {"_GfxShutdown", true, unmapped, "engine_invariant_failure", "after_init"},  // R3
        {"_GfxReset", true, unmapped, "engine_invariant_failure", "after_init"},     // R3
    };
    const Eu4LiveSite *d_depth = find_site(sites, count, "_GfxDestroyDepthStencilState");
    eu4_live_test_set_state(true, true, true, rpath);
    eu4_live_test_set_stop_terminate(stop_hook);
    g_stop_caught = 0;
    if (setjmp(g_stop_jmp) == 0) reinterpret_cast<void (*)(void *)>(d_depth->wrapper)(nullptr);
    check(g_stop_caught == 0, c, "_GfxDestroyDepthStencilState(nullptr) must be null-safe");
    for (const auto &sc : stop_cases) {
        const Eu4LiveSite *s = find_site(sites, count, sc.sym);
        NSDictionary *j = catch_stop(sc.init_ok, sc.init_ok, sc.init_ok, rpath, [&] {
            if (sc.arg) reinterpret_cast<void (*)(void *)>(s->wrapper)(sc.arg);
            else s->wrapper();
        });
        check(j != nil && [j[@"boundary_kind"] isEqual:@(sc.want_kind)] &&
                  [j[@"phase"] isEqual:@(sc.want_phase)],
              c, sc.sym);
    }

    // R6: terminal report write failure must return false and fail-stop with exit status 1.
    eu4_live_test_set_state(true, true, true, "/nonexistent-eu4-r6-dir/report.json");
    check(!eu4_live_test_write_report(), c, "R6 write_report_locked must return false on write error");
    pid_t child = fork();
    if (child == 0) {
        eu4_live_test_set_stop_terminate(nullptr);
        vb->wrapper();
        _exit(0);
    }
    int wstat = 0;
    check(child > 0 && waitpid(child, &wstat, 0) == child &&
              WIFEXITED(wstat) && WEXITSTATUS(wstat) == 1,
          c, "R6 terminal report publication failure must exit with status 1");

    for (int i = 0; i < count; ++i) {
        std::string k = sites[i].kind ? sites[i].kind : "";
        if (k != "guard" && k != "gl_trap") continue;
        NSDictionary *j = catch_stop(false, false, false, rpath, [&] { sites[i].wrapper(); });
        check(j != nil && [j[@"schema"] isEqual:@"eu4-metal-live-report/v1"] &&
                  [j[@"status"] isEqual:@"stopped"] && [j[@"boundary"] isEqual:@(sites[i].symbol)] &&
                  [j[@"executable_sha256"] length] == 64 && [j[@"library_sha256"] length] == 64,
              c, "guard/trap JSON report mismatch");
    }
    std::remove(rpath);
    if (g_failures == base) pass(c);
}

int g_patch_hits = 0;
void test_patch_wrapper() { ++g_patch_hits; }
#if defined(__x86_64__)
extern "C" int relay_target_fn() { return 77; }
#endif

bool fail_second_rw(uintptr_t page_begin, vm_prot_t prot, void *ctx) {
    int *rw_calls = static_cast<int *>(ctx);
    if ((prot & VM_PROT_WRITE) && ++(*rw_calls) == 2) return false;
    return mach_vm_protect(mach_task_self(), static_cast<mach_vm_address_t>(page_begin),
                           static_cast<mach_vm_size_t>(sysconf(_SC_PAGESIZE)), false, prot) == KERN_SUCCESS;
}

void control_patch_transaction() {
    const char *c = "patch_transaction";
    const int base = g_failures;
    const size_t ps = static_cast<size_t>(sysconf(_SC_PAGESIZE));
    uint8_t *img = static_cast<uint8_t *>(
        mmap(nullptr, 2 * ps, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0));
    if (img == MAP_FAILED) { check(false, c, "mmap failed"); return; }
    std::memset(img, 0x90, 2 * ps);
    static constexpr uint8_t kFn0[] = {0x55, 0x48, 0x89, 0xe5, 0x41, 0x56,
                                       0xb8, 0x2a, 0x00, 0x00, 0x00, 0x41, 0x5e, 0x5d, 0xc3};
    static constexpr uint8_t kFn1[] = {0x55, 0x48, 0x89, 0xe5, 0x53, 0x48, 0x5b, 0x5d, 0xc3};
    std::memcpy(img + 0x10, kFn0, sizeof kFn0);
    std::memcpy(img + ps + 0x20, kFn1, sizeof kFn1);
    check(mprotect(img, 2 * ps, PROT_READ | PROT_EXEC) == 0, c, "mprotect RX failed");

    Eu4LiveSite sites[2] = {
        {0x10u, "_fn0", 6, kFn0, 0, "guard", "expected_unsupported_engine_boundary", test_patch_wrapper},
        {static_cast<uint32_t>(ps + 0x20u), "_fn1", 6, kFn1, 0, "guard", "expected_unsupported_engine_boundary", test_patch_wrapper},
    };
    Eu4PatchTx tx{};
    Eu4LiveSite bad = sites[0];
    uint8_t wrong[6] = {0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc};
    bad.prefix = wrong;
    int failed = -1, prot_calls = 0;
    vm_prot_t p0 = VM_PROT_NONE, p1 = VM_PROT_NONE;
    check(!eu4_patch_install(&tx, img, 0, 2 * ps, &bad, 1, nullptr, nullptr, &failed) && failed == 0 &&
              !eu4_patch_install(&tx, img, 0, 0x12, sites, 1, nullptr, nullptr, &failed) && failed == 0 &&
              !eu4_patch_install(&tx, img, 0, 2 * ps, sites, 2, fail_second_rw, &prot_calls, &failed) &&
              tx.count == 0 && std::memcmp(img + 0x10, kFn0, 6) == 0 &&
              eu4_patch_query_rx(reinterpret_cast<uintptr_t>(img), &p0) && p0 == (VM_PROT_READ | VM_PROT_EXECUTE) &&
              eu4_patch_query_rx(reinterpret_cast<uintptr_t>(img + ps), &p1) && p1 == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "combined install preflight or mid-commit rollback failed");

    check(eu4_patch_install(&tx, img, 0, 2 * ps, sites, 2, nullptr, nullptr, &failed) &&
              failed == -1 && tx.count == 2 &&
              eu4_patch_query_rx(reinterpret_cast<uintptr_t>(img), &p0) && p0 == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "commit failed");

    uint8_t relay[14] = {};
#if defined(__x86_64__)
    void *target_ptr = reinterpret_cast<void *>(&relay_target_fn);
#else
    void *target_ptr = reinterpret_cast<void *>(&test_patch_wrapper);
#endif
    eu4_patch_encode_relay(relay, target_ptr);
    uint64_t encoded_addr = 0;
    std::memcpy(&encoded_addr, relay + 6, 8);
    check(relay[0] == 0xff && relay[1] == 0x25 && all_bytes(relay, 2, 4, 0) &&
              encoded_addr == reinterpret_cast<uintptr_t>(target_ptr),
          c, "relay encoding must use zero-clobber jmpq *(%rip)");

#if defined(__x86_64__)
    g_patch_hits = 0;
    reinterpret_cast<void (*)(void)>(img + 0x10)();
    check(g_patch_hits == 1, c, "patched x86_64 stub did not trap");
    uint8_t *rp = static_cast<uint8_t *>(
        mmap(nullptr, ps, PROT_READ | PROT_WRITE, MAP_PRIVATE | MAP_ANON, -1, 0));
    if (rp != MAP_FAILED) {
        std::memcpy(rp, relay, sizeof relay);
        check(mprotect(rp, ps, PROT_READ | PROT_EXEC) == 0 &&
                  reinterpret_cast<int (*)(void)>(rp)() == 77,
              c, "x86_64 relay execution failed");
        munmap(rp, ps);
    }
#endif
    eu4_patch_restore(&tx);
    check(std::memcmp(img + 0x10, kFn0, 6) == 0 &&
              eu4_patch_query_rx(reinterpret_cast<uintptr_t>(img), &p0) && p0 == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "tx_restore failed");
#if defined(__x86_64__)
    check(reinterpret_cast<int (*)(void)>(img + 0x10)() == 42, c, "restored stub failed");
#endif
    munmap(img, 2 * ps);
    if (g_failures == base) pass(c);
}

}  // namespace

int main() {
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

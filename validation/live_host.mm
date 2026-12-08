// Native host controls for E.3a exclusive Metal initialization: seed lifetime,
// GPU fallback payload, poisoned/OOM rollback, +0x180/+0x194 ABI contracts,
// signed settings walk, 99-row site/guard dispositions, and live_patch TX.

#include <csetjmp>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <string>
#include <vector>

#import <Foundation/Foundation.h>
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include <mach/mach.h>
#include <mach/mach_vm.h>
#include <sys/mman.h>
#include <unistd.h>

#include "engine/gfx_init_metal.hpp"
#include "live/eu4_metal_live.h"
#include "live/metal_live_adapter.h"

extern "C" {
void eu4_live_test_set_stop_terminate(void (*terminate)(void));
void eu4_live_test_set_state(bool init_ok, bool handoff_ok, bool active, const char *report_path);
}

using namespace eu4::re::gfx;

namespace {

int g_checks = 0, g_failures = 0;
std::jmp_buf g_stop_jmp;
int g_stop_caught = 0;
void stop_hook() { g_stop_caught = 1; std::longjmp(g_stop_jmp, 1); }

void check(bool ok, const char *ctrl, const char *what) {
    ++g_checks;
    if (!ok) {
        ++g_failures;
        std::fprintf(stderr, "FAIL %s: %s\n", ctrl, what);
    }
}
void pass(const char *ctrl) { std::printf("PASS %s\n", ctrl); }

uint32_t read_u32(const void *p, size_t off) {
    uint32_t v = 0;
    std::memcpy(&v, static_cast<const uint8_t *>(p) + off, sizeof v);
    return v;
}
void *read_ptr(const void *p, size_t off) {
    void *v = nullptr;
    std::memcpy(&v, static_cast<const uint8_t *>(p) + off, sizeof v);
    return v;
}
void store_u32(uint8_t *p, size_t off, uint32_t v) { std::memcpy(p + off, &v, sizeof v); }

bool all_bytes(const void *p, size_t off, size_t len, uint8_t val) {
    const auto *b = static_cast<const uint8_t *>(p) + off;
    for (size_t i = 0; i < len; ++i) if (b[i] != val) return false;
    return true;
}

struct HostState {
    std::vector<void *> live_blocks;
    int total_allocs = 0, total_frees = 0, fail_on_alloc = 0;
    int fail_depth = 0, fail_fallback = 0, fail_retire = 0;
    void *tracked_fallback = nullptr;
    bool retired_before_free = false, shutdown_before_free = false;
    Eu4LiveMetalAdapter **adapter_slot = nullptr;
    static HostState *cur;
    bool is_live(const void *p) const {
        for (void *q : live_blocks) if (q == p) return true;
        return false;
    }
};
HostState *HostState::cur = nullptr;

void *poison_alloc(size_t bytes) {
    HostState *s = HostState::cur;
    if (++s->total_allocs == s->fail_on_alloc) return nullptr;
    void *p = std::malloc(bytes);
    if (p != nullptr) { std::memset(p, 0xa5, bytes); s->live_blocks.push_back(p); }
    return p;
}
void poison_free(void *p) {
    if (p == nullptr) return;
    HostState *s = HostState::cur;
    ++s->total_frees;
    for (size_t i = 0; i < s->live_blocks.size(); ++i) {
        if (s->live_blocks[i] == p) { s->live_blocks.erase(s->live_blocks.begin() + i); break; }
    }
    std::memset(p, 0xde, 8);
    std::free(p);
}

bool host_depth(void *ctx, const Eu4State &st) {
    if (HostState::cur && HostState::cur->fail_depth) return false;
    return eu4_live_metal_create_depth_state(static_cast<Eu4LiveMetalAdapter *>(ctx), &st);
}
int host_fallback(void *ctx, const void *h) {
    if (HostState::cur) {
        if (HostState::cur->fail_fallback) return -1;
        HostState::cur->tracked_fallback = const_cast<void *>(h);
    }
    uint32_t ignored = EU4_NO_TEXTURE_INDEX;
    return eu4_live_metal_create_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), h, &ignored, nullptr, 0);
}
bool host_retire(void *ctx, const void *h) {
    if (HostState::cur && h == HostState::cur->tracked_fallback) {
        HostState::cur->retired_before_free = HostState::cur->is_live(h);
    }
    if (HostState::cur && HostState::cur->fail_retire) return false;
    return eu4_live_metal_destroy_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), h, nullptr, 0) == 0;
}
void host_shutdown(void **ctx_slot) {
    if (HostState::cur) {
        HostState::cur->shutdown_before_free = (HostState::cur->live_blocks.size() == 5);
        if (HostState::cur->adapter_slot) *HostState::cur->adapter_slot = nullptr;
    }
    eu4_live_metal_shutdown(reinterpret_cast<Eu4LiveMetalAdapter **>(ctx_slot));
}

GfxInitEnv make_env(Eu4LiveMetalAdapter *adapter) {
    GfxInitEnv env{};
    env.ctx = adapter;
    env.window = reinterpret_cast<void *>(0x1234);
    env.width = 1728;
    env.height = 1117;
    env.max_texture_dimension = eu4_live_metal_max_texture(adapter);
    env.create_depth_state = host_depth;
    env.create_fallback = host_fallback;
    env.retire_fallback = host_retire;
    env.shutdown_ctx = host_shutdown;
    env.allocate = poison_alloc;
    env.deallocate = poison_free;
    return env;
}

void build_fallback_hdr(uint8_t h[kGfxInitFallbackHeaderSize]) {
    std::memset(h, 0, kGfxInitFallbackHeaderSize);
    store_u32(h, 0x1c, 0x8058u);
    store_u32(h, 0x20, 0x80e1u);
    store_u32(h, 0x24, 0x1401u);
    store_u32(h, kGfxInitFallbackHeaderImageOffset, 4);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 4, 4);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 8, 0xb);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 0xc, 4);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 0x10, 4);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 0x14, 4);
    store_u32(h, kGfxInitFallbackHeaderImageOffset + 0x18, 1);
}

CAMetalLayer *make_layer() {
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.device = MTLCreateSystemDefaultDevice();
    return layer;
}

__attribute__((noinline)) Eu4LiveMetalAdapter *adopt_from_frame(const char *ctrl) {
    volatile uint8_t pad[4096];
    for (size_t i = 0; i < sizeof pad; ++i) pad[i] = 0x33u;
    (void)pad[0];
    Eu4LiveMetalAdapter *adapter = nullptr;
    char reason[256] = "";
    Eu4Status st = eu4_live_metal_adopt(make_layer(), &adapter, reason, sizeof reason);
    check(st == EU4_OK && adapter != nullptr, ctrl, st == EU4_OK ? "ok" : reason);
    return adapter;
}

__attribute__((noinline)) void perturb_stack() {
    volatile uint8_t spam[4096];
    for (size_t i = 0; i < sizeof spam; ++i) spam[i] = 0x5au;
    (void)spam[sizeof spam - 1];
}

// ---------------------------------------------------------------------------

void control_seed_lifetime() {
    const char *c = "seed_lifetime";
    const int base = g_failures;
    if (Eu4LiveMetalAdapter *adapter = adopt_from_frame(c)) {
        perturb_stack();
        uint8_t hdr[kGfxInitFallbackHeaderSize];
        build_fallback_hdr(hdr);
        uint32_t idx = EU4_NO_TEXTURE_INDEX;
        check(eu4_live_metal_create_fallback(adapter, hdr, &idx, nullptr, 0) == 0 &&
                  eu4_live_metal_destroy_fallback(adapter, hdr, nullptr, 0) == 0,
              c, "persistent seed dereference across frame return failed");
        eu4_live_metal_shutdown(&adapter);
        check(adapter == nullptr, c, "slot shutdown must clear caller pointer");
        eu4_live_metal_shutdown(&adapter);
    }
    if (g_failures == base) pass(c);
}

void control_nil_layer() {
    const char *c = "nil_layer";
    const int base = g_failures;
    Eu4LiveMetalAdapter *a = reinterpret_cast<Eu4LiveMetalAdapter *>(0x1);
    check(eu4_live_metal_adopt(nil, &a, nullptr, 0) != EU4_OK && a == nullptr &&
              eu4_live_metal_adopt(make_layer(), nullptr, nullptr, 0) != EU4_OK,
          c, "nil layer or null output must fail safely");
    if (g_failures == base) pass(c);
}

void check_fallback_pixels(id<MTLTexture> tex, const char *c, const char *msg) {
    check(tex != nil && tex.width == 4 && tex.height == 4 &&
              tex.pixelFormat == MTLPixelFormatBGRA8Unorm, c, msg);
    if (tex != nil) {
        uint8_t pixels[64] = {};
        [tex getBytes:pixels bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
        check(all_bytes(pixels, 0, sizeof pixels, 0xffu), c, msg);
    }
}

void control_fallback_gpu_payload_and_reuse() {
    const char *c = "fallback_gpu_payload_and_reuse";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    uint8_t hdr[kGfxInitFallbackHeaderSize], second[kGfxInitFallbackHeaderSize];
    build_fallback_hdr(hdr);
    build_fallback_hdr(second);
    uint32_t idx1 = EU4_NO_TEXTURE_INDEX, idx2 = EU4_NO_TEXTURE_INDEX;
    check(eu4_live_metal_create_fallback(adapter, hdr, &idx1, nullptr, 0) == 0 &&
              idx1 != EU4_NO_TEXTURE_INDEX &&
              eu4_live_metal_create_fallback(adapter, second, &idx2, nullptr, 0) != 0,
          c, "single fixed slot must publish initial fallback and refuse occupied slot");
    check_fallback_pixels(metal_texture(eu4_live_metal_resources(adapter), idx1),
                          c, "initial fallback texture metadata or 0xff payload mismatch");
    check(eu4_live_metal_destroy_fallback(adapter, hdr, nullptr, 0) == 0 &&
              eu4_live_metal_lookup_texture(adapter, hdr) == EU4_NO_TEXTURE_INDEX &&
              metal_texture(eu4_live_metal_resources(adapter), idx1) == nil,
          c, "retired fallback texture remained live");
    check(eu4_live_metal_create_fallback(adapter, hdr, &idx2, nullptr, 0) == 0 &&
              idx2 != idx1 && eu4_live_metal_lookup_texture(adapter, hdr) == idx2,
          c, "recreated fallback with same engine pointer must allocate new slot");
    check_fallback_pixels(metal_texture(eu4_live_metal_resources(adapter), idx2),
                          c, "recreated GPU fallback payload must equal 0xff");
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_initialization_and_poisoned_headers() {
    const char *c = "initialization_and_poisoned_headers";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    HostState st;
    st.adapter_slot = &adapter;
    HostState::cur = &st;
    GfxInitEnv env = make_env(adapter);
    void *master = gfx_init_begin(env);
    check(master != nullptr && read_ptr(master, 0) == master &&
              all_bytes(master, 8, kGfxInitMasterSize - 8, 0),
          c, "master must be completely zeroed over dirty allocator");
    if (master != nullptr) {
        uint8_t handle[0x20] = {};
        store_u32(handle, 0, 1);
        store_u32(handle, 0x18, 0x2a);
        GfxInitMetalState state{};
        int rc = gfx_init_fill(master, handle, env, &state, nullptr, 0);
        void *blend = read_ptr(master, kGfxInitBlendSlotOffset);
        void *depth = read_ptr(master, kGfxInitDepthSlotOffset);
        void *raster = read_ptr(master, kGfxInitRasterSlotOffset);
        void *fallback = read_ptr(master, kGfxInitFallbackSlotOffset);
        check(rc == 0 && state.succeeded && blend != nullptr && depth != nullptr &&
                  raster != nullptr && fallback != nullptr &&
                  read_u32(master, kGfxInitPrimitiveOffset) == 4 &&
                  read_u32(master, kGfxInitWindowSizeOffset) == 1728 &&
                  read_u32(master, kGfxInitWindowSizeOffset + 4) == 1117 &&
                  read_u32(master, kGfxInitSourceOffset) == 0x2a &&
                  read_ptr(master, kGfxInitWindowOffset) == env.window &&
                  read_ptr(master, kGfxInitBackendContextOffset) == adapter &&
                  static_cast<const uint8_t *>(master)[kGfxInitWireframeOffset] == 0,
              c, "master initialization fields or +0x180/+0x194 mismatch");
        check(read_u32(master, kGfxInitRasterSnapshotOffset) == 0x405u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 4) == 0x1b02u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 8) == 0x900u,
              c, "raster snapshot frontFace must equal 0x900 GL_CW");
        const auto *caps = static_cast<const uint8_t *>(master) + kGfxInitCapsOffset;
        check(read_u32(master, kGfxInitCapsOffset) == env.max_texture_dimension &&
                  env.max_texture_dimension >= 4096 && caps[4] == 1 && caps[5] == 1 &&
                  caps[6] == 1 && all_bytes(caps, 7, 4, 0),
              c, "reconciled capability span (+0x18c/+0x18d/+0x18e=1, +0x18f..+0x192=0) mismatch");
        check(read_u32(fallback, 0x1c) == 0x8058u && read_u32(fallback, 0x20) == 0x80e1u &&
                  read_u32(fallback, 0x24) == 0x1401u &&
                  read_u32(fallback, kGfxInitFallbackHeaderImageOffset + 8) == 0xb &&
                  eu4_live_metal_lookup_texture(adapter, fallback) != EU4_NO_TEXTURE_INDEX &&
                  read_u32(blend, 0x1c) == 0x206u && read_u32(depth, 0x14) == 0x207u,
              c, "header snapshots or fallback format mismatch over poisoned allocator");

        void *slot = master;
        check(gfx_init_teardown(&slot, &state) && slot == nullptr && state.master == nullptr &&
                  st.shutdown_before_free && adapter == nullptr && st.live_blocks.empty() &&
                  st.total_allocs == 5 && st.total_frees == 5,
              c, "full teardown must invoke shutdown_ctx before free and zero live blocks");
    }
    HostState::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_partial_failure_and_retry() {
    const char *c = "partial_failure_and_retry";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    HostState st;
    HostState::cur = &st;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);

    for (int fail_ord = 1; fail_ord <= 5; ++fail_ord) {
        st = HostState{};
        st.fail_on_alloc = fail_ord;
        GfxInitEnv env = make_env(adapter);
        void *master = gfx_init_begin(env);
        if (fail_ord == 1) { check(master == nullptr && st.live_blocks.empty(), c, "OOM leak"); continue; }
        GfxInitMetalState init_st{};
        check(master != nullptr && gfx_init_fill(master, handle, env, &init_st, nullptr, 0) != 0 &&
                  read_ptr(master, kGfxInitBlendSlotOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "header OOM rollback left dirty slots");
        void *slot = master;
        check(gfx_init_teardown(&slot, &init_st) && st.live_blocks.empty(), c, "OOM teardown leaked");
    }

    struct FaultCase { bool drop_depth; int fail_depth; int fail_fb; bool drop_max_tex; } cases[] = {
        {true, 0, 0, false}, {false, 1, 0, false}, {false, 0, 1, false}, {false, 0, 0, true},
    };
    for (const auto &fc : cases) {
        st = HostState{};
        st.fail_depth = fc.fail_depth;
        st.fail_fallback = fc.fail_fb;
        GfxInitEnv env = make_env(adapter);
        if (fc.drop_depth) env.create_depth_state = nullptr;
        if (fc.drop_max_tex) env.max_texture_dimension = 0;
        void *master = gfx_init_begin(env);
        GfxInitMetalState init_st{};
        check(gfx_init_fill(master, handle, env, &init_st, nullptr, 0) != 0 &&
                  (!fc.drop_max_tex || (st.retired_before_free &&
                                        eu4_live_metal_lookup_texture(adapter, st.tracked_fallback) == EU4_NO_TEXTURE_INDEX)) &&
                  read_ptr(master, kGfxInitBackendContextOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "fault rollback ordering or +0x180 clearing violated");
        void *slot = master;
        check(gfx_init_teardown(&slot, &init_st) && st.live_blocks.empty(), c, "fault teardown leaked");
    }

    // E3-27: partial retire_fallback failure must propagate false from gfx_init_teardown while freeing headers,
    // and clean retry after rollback must succeed.
    st = HostState{};
    st.fail_retire = 1;
    GfxInitEnv env = make_env(adapter);
    env.max_texture_dimension = 0;  // forces abort_fill with fb_live=true
    void *m1 = gfx_init_begin(env);
    GfxInitMetalState s1{};
    check(gfx_init_fill(m1, handle, env, &s1, nullptr, 0) != 0 && st.live_blocks.size() == 1,
          c, "retire fault setup mismatch");
    void *slot = m1;
    check(gfx_init_teardown(&slot, &s1) && st.live_blocks.empty(), c, "post-abort teardown leaked");
    // Now retire actual fallback before retry so the single slot is free, and verify gfx_init_teardown
    // returns false when retire_fallback fails during an explicit rollback teardown.
    check(eu4_live_metal_destroy_fallback(adapter, st.tracked_fallback, nullptr, 0) == 0,
          c, "explicit retire before retry failed");
    st = HostState{};
    st.fail_retire = 1;
    env = make_env(adapter);
    void *m_rb = gfx_init_begin(env);
    GfxInitMetalState s_rb{};
    check(gfx_init_fill(m_rb, handle, env, &s_rb, nullptr, 0) == 0, c, "retry-rollback setup failed");
    s_rb.succeeded = false;  // simulate rollback path with fallback_live=true
    slot = m_rb;
    check(!gfx_init_teardown(&slot, &s_rb) && st.live_blocks.empty(),
          c, "teardown must return false on retire failure without leaking blocks");
    st.fail_retire = 0;
    check(eu4_live_metal_destroy_fallback(adapter, st.tracked_fallback, nullptr, 0) == 0,
          c, "cleanup fallback failed");

    st = HostState{};
    st.adapter_slot = &adapter;
    void *m2 = gfx_init_begin(env);
    slot = m2;
    GfxInitMetalState s2{};
    check(gfx_init_fill(m2, handle, env, &s2, nullptr, 0) == 0 && s2.succeeded &&
              gfx_init_teardown(&slot, &s2) && slot == nullptr && adapter == nullptr &&
              st.live_blocks.empty(),
          c, "retry attempt after rollback failed");
    HostState::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_unsupported_state_refusal() {
    const char *c = "unsupported_state_refusal";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    HostState st;
    st.adapter_slot = &adapter;
    HostState::cur = &st;
    GfxInitEnv env = make_env(adapter);
    void *master = gfx_init_begin(env);
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    GfxInitMetalState init_st{};
    check(gfx_init_fill(master, handle, env, &init_st, nullptr, 0) == 0, c, "init failed");
    uint8_t snap_before[0x70];
    std::memcpy(snap_before, static_cast<uint8_t *>(master) + kGfxInitBlendSnapshotOffset, sizeof snap_before);

    uint8_t bad_blend[kGfxInitBlendHeaderSize] = {};
    store_u32(bad_blend + 0x24, 0, 1);
    store_u32(bad_blend + 0x24, 4, 0x302u);
    uint8_t bad_depth[kGfxInitDepthHeaderSize] = {};
    uint8_t bad_raster[kGfxInitRasterHeaderSize] = {};
    void *ok_raster = read_ptr(master, kGfxInitRasterSlotOffset);
    check(gfx_apply_blend(master, bad_blend, 1) != 0 &&
              gfx_apply_depth(master, bad_depth, 1) != 0 &&
              gfx_apply_raster(master, bad_raster, 1) != 0,
          c, "unsupported or zeroed states must be refused");
    std::memcpy(bad_raster, ok_raster, kGfxInitRasterHeaderSize);
    store_u32(bad_raster, 8, 0x901u);
    auto *mbytes = static_cast<uint8_t *>(master);
    mbytes[kGfxInitWireframeOffset] = 1;  // E3-28: wireframe active must refuse valid raster apply
    check(gfx_apply_raster(master, ok_raster, 1) != 0 &&
              gfx_apply_raster(master, bad_raster, 1) != 0 &&
              std::memcmp(snap_before, mbytes + kGfxInitBlendSnapshotOffset, sizeof snap_before) == 0,
          c, "wireframe or tampered apply must refuse without touching snapshots");
    mbytes[kGfxInitWireframeOffset] = 0;
    check(gfx_apply_raster(master, ok_raster, 1) == 0, c, "cleared wireframe must apply normally");

    void *slot = master;
    check(gfx_init_teardown(&slot, &init_st) && adapter == nullptr && st.live_blocks.empty(), c, "teardown failed");
    HostState::cur = nullptr;
    if (g_failures == base) pass(c);
}

void control_settings_walk() {
    const char *c = "settings_walk";
    const int base = g_failures;
    uint8_t records[4 * 12] = {};
    int32_t samples[4] = {2, -1, 6, 4};
    for (int i = 0; i < 4; ++i) std::memcpy(records + i * 12, &samples[i], sizeof samples[i]);
    std::memset(records + 12 + 5, 0x7au, 7);
    uint8_t settings[0x30] = {};
    void *rec_ptr = records;
    std::memcpy(settings + 8, &rec_ptr, sizeof rec_ptr);
    uint64_t expected_span = 0x30000000300ULL, span = 0;
    bool ok = eu4_live_metal_settings_walk(4, settings) == 0 &&
              records[4] == 1 && records[16] == 0 && records[28] == 0 && records[40] == 1 &&
              all_bytes(records + 12, 5, 7, 0x7au) &&
              settings[0x10] == 1 && read_u32(settings, 0x14) == 0 &&
              read_u32(settings, 0x20) == 0x400u;
    std::memcpy(&span, settings + 0x18, sizeof span);
    check(ok && span == expected_span, c, "signed settings walk threshold or trailing bytes failed");
    if (g_failures == base) pass(c);
}

const Eu4LiveSite *find_site(const Eu4LiveSite *sites, int count, const char *sym) {
    for (int i = 0; i < count; ++i) {
        if (sites[i].symbol && std::strcmp(sites[i].symbol, sym) == 0) return &sites[i];
    }
    return nullptr;
}

NSDictionary *invoke_stop(const Eu4LiveSite *site, bool init_ok, bool handoff_ok, bool active,
                          const char *report_path, void *arg = nullptr) {
    eu4_live_test_set_state(init_ok, handoff_ok, active, report_path);
    eu4_live_test_set_stop_terminate(stop_hook);
    g_stop_caught = 0;
    if (setjmp(g_stop_jmp) == 0) {
        if (arg) reinterpret_cast<void (*)(void *)>(site->wrapper)(arg);
        else site->wrapper();
    }
    eu4_live_test_set_stop_terminate(nullptr);
    if (g_stop_caught != 1) return nil;
    NSData *data = [NSData dataWithContentsOfFile:@(report_path)];
    return data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
}

void control_site_table_and_guards() {
    const char *c = "site_table_and_guards";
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
    const char *must[] = {"_SDL_CreateWindow", "SDL_CreateRenderer splash callsite",
                          "_SDL_CreateRenderer_REAL", "_GfxCreateVertexBuffer",
                          "_GfxCreateIndexBuffer", "_GfxSetVertexBuffers",
                          "_GfxInitializeTexture", "_GfxSetViewPort",
                          "_GfxDestroyDepthStencilState", "_SDL_GL_SwapWindow_REAL", "_glewInit"};
    bool all_present = !bad_cs;
    for (const char *sym : must) all_present = all_present && find_site(sites, count, sym) != nullptr;
    check(count == 101 && repl == 9 && dest == 3 && call == 2 && guard == 43 && trap == 44 && all_present,
          c, "101-row E3-14/E3-36 site table counts or required entries mismatch");

    char report_path[] = "/tmp/eu4-live-host-report-XXXXXX";
    int fd = mkstemp(report_path);
    if (fd >= 0) close(fd);

    // Null destroy state returns cleanly; non-null stops with expected boundary disposition.
    const Eu4LiveSite *d_depth = find_site(sites, count, "_GfxDestroyDepthStencilState");
    eu4_live_test_set_state(true, true, true, report_path);
    eu4_live_test_set_stop_terminate(stop_hook);
    g_stop_caught = 0;
    uint8_t foreign_hdr[16] = {};
    if (setjmp(g_stop_jmp) == 0) reinterpret_cast<void (*)(void *)>(d_depth->wrapper)(nullptr);
    check(g_stop_caught == 0, c, "_GfxDestroyDepthStencilState(nullptr) must be null-safe");
    NSDictionary *jd = invoke_stop(d_depth, true, true, true, report_path, foreign_hdr);
    check([jd[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"],
          c, "non-null destroy_guard must classify expected_unsupported_engine_boundary");

    const Eu4LiveSite *vb = find_site(sites, count, "_GfxCreateVertexBuffer");
    const Eu4LiveSite *gl_win = find_site(sites, count, "_SDL_GL_SwapWindow_REAL");
    const Eu4LiveSite *gl_rend = find_site(sites, count, "_SDL_CreateRenderer_REAL");
    const Eu4LiveSite *splash = find_site(sites, count, "SDL_CreateRenderer splash callsite");
    const Eu4LiveSite *gl_str = find_site(sites, count, "glGetString");
    NSDictionary *pre = invoke_stop(vb, false, false, false, report_path);
    NSDictionary *post = invoke_stop(vb, true, true, true, report_path);
    NSDictionary *pgl = invoke_stop(gl_win, true, true, true, report_path);
    NSDictionary *prnd = invoke_stop(gl_rend, true, true, true, report_path);
    NSDictionary *pspl = invoke_stop(splash, true, true, true, report_path, foreign_hdr);
    NSDictionary *gtr = invoke_stop(gl_str, true, true, true, report_path);
    check([pre[@"boundary_kind"] isEqual:@"premature_stop"] &&
              [pre[@"boundary_disposition"] isEqual:@"expected_unsupported_engine_boundary"] &&
              [pre[@"premature_stop_count"] intValue] == 1 && ![pre[@"context_active"] boolValue],
          c, "before-init guard must classify premature_stop");
    check([post[@"boundary_kind"] isEqual:@"expected_unsupported_engine_boundary"] &&
              [post[@"phase"] isEqual:@"after_init"] && [post[@"context_active"] boolValue] &&
              [post[@"premature_stop_count"] intValue] == 0,
          c, "after-init guard must classify expected_unsupported_engine_boundary");
    check([pgl[@"boundary_kind"] isEqual:@"prohibited_gl_dependency"] &&
              [pgl[@"prohibited_gl_count"] intValue] == 1 &&
              [prnd[@"boundary_kind"] isEqual:@"prohibited_gl_dependency"] &&
              [prnd[@"prohibited_gl_count"] intValue] == 1,
          c, "GL boundary / SDL_CreateRenderer_REAL guard must classify prohibited_gl_dependency");
    check([pspl[@"boundary_kind"] isEqual:@"engine_invariant_failure"] &&
              [pspl[@"invariant_failure_count"] intValue] == 1,
          c, "splash callsite on unexpected window/state must fail invariant");
    check([gtr[@"boundary_kind"] isEqual:@"gl_trap"] &&
              [gtr[@"gl_trap_count"] intValue] == 1,
          c, "GL interpose trap must classify gl_trap");

    for (int i = 0; i < count; ++i) {
        std::string k = sites[i].kind ? sites[i].kind : "";
        if (k != "guard" && k != "gl_trap") continue;
        NSDictionary *j = invoke_stop(&sites[i], false, false, false, report_path);
        check(j != nil && [j[@"schema"] isEqual:@"eu4-metal-live-report/v1"] &&
                  [j[@"status"] isEqual:@"stopped"] &&
                  [j[@"boundary"] isEqual:@(sites[i].symbol)] &&
                  [j[@"executable_sha256"] length] == 64 &&
                  [j[@"library_sha256"] length] == 64,
              c, "guard/trap JSON report mismatch");
    }
    std::remove(report_path);
    if (g_failures == base) pass(c);
}

int g_patch_hits = 0;
void test_patch_wrapper() { ++g_patch_hits; }
#if defined(__x86_64__)
extern "C" int relay_target_fn() { return 77; }
#endif

vm_prot_t query_prot(uintptr_t addr) {
    mach_vm_address_t a = addr;
    mach_vm_size_t sz = 0;
    vm_region_basic_info_data_64_t info{};
    mach_msg_type_number_t cnt = VM_REGION_BASIC_INFO_COUNT_64;
    mach_port_t obj = MACH_PORT_NULL;
    kern_return_t kr = mach_vm_region(mach_task_self(), &a, &sz, VM_REGION_BASIC_INFO_64,
                                      reinterpret_cast<vm_region_info_t>(&info), &cnt, &obj);
    if (obj != MACH_PORT_NULL) mach_port_deallocate(mach_task_self(), obj);
    return kr == KERN_SUCCESS ? info.protection : VM_PROT_NONE;
}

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
        {0x10u, "_fn0", 6, 6, kFn0, 0, "guard", "expected_unsupported_engine_boundary", test_patch_wrapper},
        {static_cast<uint32_t>(ps + 0x20u), "_fn1", 6, 6, kFn1, 0, "guard", "expected_unsupported_engine_boundary", test_patch_wrapper},
    };
    Eu4LiveSite bad = sites[0];
    uint8_t wrong[6] = {0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc};
    bad.prefix = wrong;
    check(eu4_patch_preflight(img, 0, 2 * ps, &bad, 1) == 0 &&
              eu4_patch_preflight(img, 0, 0x12, sites, 1) == 0,
          c, "preflight failed to reject bad prefix or out-of-text site");

    Eu4PatchTx tx{};
    int prot_calls = 0;
    check(!eu4_patch_install(&tx, img, sites, 2, fail_second_rw, &prot_calls) &&
              tx.count == 0 && std::memcmp(img + 0x10, kFn0, 6) == 0 &&
              query_prot(reinterpret_cast<uintptr_t>(img)) == (VM_PROT_READ | VM_PROT_EXECUTE) &&
              query_prot(reinterpret_cast<uintptr_t>(img + ps)) == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "mid-commit rollback failed");

    check(eu4_patch_install(&tx, img, sites, 2, nullptr, nullptr) && tx.count == 2 &&
              query_prot(reinterpret_cast<uintptr_t>(img)) == (VM_PROT_READ | VM_PROT_EXECUTE),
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
              query_prot(reinterpret_cast<uintptr_t>(img)) == (VM_PROT_READ | VM_PROT_EXECUTE),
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
        control_seed_lifetime();
        control_nil_layer();
        control_fallback_gpu_payload_and_reuse();
        control_initialization_and_poisoned_headers();
        control_partial_failure_and_retry();
        control_unsupported_state_refusal();
        control_settings_walk();
        control_site_table_and_guards();
        control_patch_transaction();
    }
    std::printf("%d checks, %d failures\n", g_checks, g_failures);
    return g_failures == 0 ? 0 : 1;
}

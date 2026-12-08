// E.3a host controls verifying adapter seed lifetime, GPU fallback payload &
// single-slot reuse, poisoned/OOM init rollback, reconciled caps (+0x18c/+0x18e),
// non-coerced state refusal, signed settings walk, 80-row site/guard enforcement,
// and live RW->RX patch rollback + Rosetta x86-64 relay execution.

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

void eu4_live_metal_test_set_fault(int mode);

using namespace eu4::re::gfx;

namespace {

int g_checks = 0;
int g_failures = 0;
std::jmp_buf g_stop_jmp;
int g_stop_caught = 0;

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

struct AllocTracker {
    std::vector<void *> live_blocks;
    int total_allocs = 0, total_frees = 0, fail_on_alloc = 0;
    void *tracked_fallback = nullptr;
    bool retired_before_free = false;
    static AllocTracker *cur;
    bool is_live(const void *p) const {
        for (void *q : live_blocks) if (q == p) return true;
        return false;
    }
};
AllocTracker *AllocTracker::cur = nullptr;

void *poison_alloc(size_t bytes) {
    AllocTracker *t = AllocTracker::cur;
    int ord = ++t->total_allocs;
    if (t->fail_on_alloc == ord) return nullptr;
    void *p = std::malloc(bytes);
    if (p != nullptr) { std::memset(p, 0xa5, bytes); t->live_blocks.push_back(p); }
    return p;
}

void poison_free(void *p) {
    if (p == nullptr) return;
    AllocTracker *t = AllocTracker::cur;
    ++t->total_frees;
    for (size_t i = 0; i < t->live_blocks.size(); ++i) {
        if (t->live_blocks[i] == p) { t->live_blocks.erase(t->live_blocks.begin() + i); break; }
    }
    std::memset(p, 0xde, 8);
    std::free(p);
}

bool host_depth(void *ctx, const Eu4State &st) {
    return eu4_live_metal_create_depth_state(static_cast<Eu4LiveMetalAdapter *>(ctx), &st);
}
int host_fallback(void *ctx, const void *h) {
    if (AllocTracker::cur) AllocTracker::cur->tracked_fallback = const_cast<void *>(h);
    uint32_t ignored = EU4_NO_TEXTURE_INDEX;
    return eu4_live_metal_create_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), h, &ignored, nullptr, 0);
}
void host_retire(void *ctx, const void *h) {
    if (AllocTracker::cur && h == AllocTracker::cur->tracked_fallback) {
        AllocTracker::cur->retired_before_free = AllocTracker::cur->is_live(h);
    }
    (void)eu4_live_metal_destroy_fallback(static_cast<Eu4LiveMetalAdapter *>(ctx), h, nullptr, 0);
}

GfxInitEnv make_env(Eu4LiveMetalAdapter *adapter) {
    GfxInitEnv env{};
    env.ctx = adapter;
    env.window = reinterpret_cast<void *>(0x1234);
    env.width = 1728;
    env.height = 1117;
    env.device = eu4_live_metal_device(adapter);
    env.max_texture_dimension = eu4_live_metal_max_texture(adapter);
    env.create_depth_state = host_depth;
    env.create_fallback = host_fallback;
    env.retire_fallback = host_retire;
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
    volatile uint8_t frame_pad[4096];
    for (size_t i = 0; i < sizeof frame_pad; ++i) frame_pad[i] = 0x33u;
    (void)frame_pad[0];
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

void stop_hook() { g_stop_caught = 1; std::longjmp(g_stop_jmp, 1); }

// ---------------------------------------------------------------------------

void control_seed_lifetime() {
    const char *c = "seed_lifetime";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter != nullptr) {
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

    id<MTLTexture> tex1 = metal_texture(eu4_live_metal_resources(adapter), idx1);
    check(tex1 != nil && tex1.width == 4 && tex1.height == 4 &&
              tex1.pixelFormat == MTLPixelFormatBGRA8Unorm,
          c, "Metal fallback texture metadata mismatch");
    if (tex1 != nil) {
        uint8_t pixels[64] = {};
        [tex1 getBytes:pixels bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
        check(all_bytes(pixels, 0, sizeof pixels, 0xffu),
              c, "GPU fallback payload bytes must all equal 0xff");
    }

    check(eu4_live_metal_destroy_fallback(adapter, hdr, nullptr, 0) == 0 &&
              eu4_live_metal_lookup_texture(adapter, hdr) == EU4_NO_TEXTURE_INDEX &&
              metal_texture(eu4_live_metal_resources(adapter), idx1) == nil,
          c, "retired fallback texture remained live");
    check(eu4_live_metal_create_fallback(adapter, hdr, &idx2, nullptr, 0) == 0 &&
              idx2 != idx1 && eu4_live_metal_lookup_texture(adapter, hdr) == idx2,
          c, "recreated fallback with same engine pointer must allocate new slot");
    id<MTLTexture> tex2 = metal_texture(eu4_live_metal_resources(adapter), idx2);
    if (tex2 != nil) {
        uint8_t pixels2[64] = {};
        [tex2 getBytes:pixels2 bytesPerRow:16 fromRegion:MTLRegionMake2D(0, 0, 4, 4) mipmapLevel:0];
        check(all_bytes(pixels2, 0, sizeof pixels2, 0xffu),
              c, "recreated GPU fallback payload must equal 0xff");
    }
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_initialization_and_poisoned_headers() {
    const char *c = "initialization_and_poisoned_headers";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    AllocTracker tracker;
    AllocTracker::cur = &tracker;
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
                  read_ptr(master, kGfxInitBackendContextOffset) == env.device,
              c, "master initialization fields mismatch");
        check(read_u32(master, kGfxInitRasterSnapshotOffset) == 0x405u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 4) == 0x1b02u &&
                  read_u32(master, kGfxInitRasterSnapshotOffset + 8) == 0x900u,
              c, "raster snapshot frontFace must equal 0x900 GL_CW");

        // E3-19 reconciled capability span (+0x188..+0x192).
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
        gfx_init_teardown(&slot, &state);
        check(slot == nullptr && state.master == nullptr && tracker.retired_before_free &&
                  tracker.live_blocks.empty() && tracker.total_allocs == 5 &&
                  tracker.total_frees == 5,
              c, "teardown must retire fallback before free and zero live blocks");
    }
    AllocTracker::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_partial_failure_and_retry() {
    const char *c = "partial_failure_and_retry";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    AllocTracker tracker;
    AllocTracker::cur = &tracker;
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);

    for (int fail_ord = 1; fail_ord <= 5; ++fail_ord) {
        tracker = AllocTracker{};
        tracker.fail_on_alloc = fail_ord;
        GfxInitEnv env = make_env(adapter);
        void *master = gfx_init_begin(env);
        if (fail_ord == 1) { check(master == nullptr && tracker.live_blocks.empty(), c, "OOM leak"); continue; }
        GfxInitMetalState st{};
        check(master != nullptr && gfx_init_fill(master, handle, env, &st, nullptr, 0) != 0 &&
                  read_ptr(master, kGfxInitBlendSlotOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "header OOM rollback left dirty slots");
        void *slot = master;
        gfx_init_teardown(&slot, &st);
        check(tracker.live_blocks.empty(), c, "OOM teardown leaked");
    }

    struct FaultCase { int fault; bool drop_depth; bool drop_max_tex; } cases[] = {
        {0, true, false}, {1, false, false}, {2, false, false}, {0, false, true},
    };
    for (const auto &fc : cases) {
        tracker = AllocTracker{};
        GfxInitEnv env = make_env(adapter);
        if (fc.drop_depth) env.create_depth_state = nullptr;
        if (fc.drop_max_tex) env.max_texture_dimension = 0;
        eu4_live_metal_test_set_fault(fc.fault);
        void *master = gfx_init_begin(env);
        GfxInitMetalState st{};
        check(gfx_init_fill(master, handle, env, &st, nullptr, 0) != 0, c, "fault succeeded");
        eu4_live_metal_test_set_fault(0);
        check((!fc.drop_max_tex || tracker.retired_before_free) &&
                  read_ptr(master, kGfxInitBackendContextOffset) == nullptr &&
                  read_ptr(master, kGfxInitFallbackSlotOffset) == nullptr,
              c, "fault rollback ordering violated");
        void *slot = master;
        gfx_init_teardown(&slot, &st);
        check(tracker.live_blocks.empty(), c, "fault teardown leaked");
    }

    // Retry cleanup-before-retry sequence.
    tracker = AllocTracker{};
    GfxInitEnv env = make_env(adapter);
    void *m1 = gfx_init_begin(env);
    GfxInitMetalState s1{};
    eu4_live_metal_test_set_fault(2);
    check(gfx_init_fill(m1, handle, env, &s1, nullptr, 0) != 0, c, "attempt 1 fail");
    eu4_live_metal_test_set_fault(0);
    void *slot = m1;
    gfx_init_teardown(&slot, &s1);
    void *m2 = gfx_init_begin(env);
    slot = m2;
    GfxInitMetalState s2{};
    check(gfx_init_fill(m2, handle, env, &s2, nullptr, 0) == 0 && s2.succeeded,
          c, "retry attempt 2 after teardown must succeed");
    gfx_init_teardown(&slot, &s2);
    check(slot == nullptr && tracker.live_blocks.empty(), c, "retry leaked");

    AllocTracker::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_unsupported_state_refusal() {
    const char *c = "unsupported_state_refusal";
    const int base = g_failures;
    Eu4LiveMetalAdapter *adapter = adopt_from_frame(c);
    if (adapter == nullptr) return;
    AllocTracker tracker;
    AllocTracker::cur = &tracker;
    GfxInitEnv env = make_env(adapter);
    void *master = gfx_init_begin(env);
    uint8_t handle[0x20] = {};
    store_u32(handle, 0, 1);
    GfxInitMetalState st{};
    check(gfx_init_fill(master, handle, env, &st, nullptr, 0) == 0, c, "init failed");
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
    store_u32(bad_raster, 8, 0x901u);  // tamper +0x00 snapshot while +0x10 unchanged
    check(gfx_apply_raster(master, bad_raster, 1) != 0 &&
              std::memcmp(snap_before, static_cast<uint8_t *>(master) + kGfxInitBlendSnapshotOffset,
                          sizeof snap_before) == 0,
          c, "refused applies must leave snapshots untouched");

    void *slot = master;
    gfx_init_teardown(&slot, &st);
    AllocTracker::cur = nullptr;
    eu4_live_metal_shutdown(&adapter);
    if (g_failures == base) pass(c);
}

void control_settings_walk() {
    const char *c = "settings_walk";
    const int base = g_failures;
    // Signed negative sample (-1) must NOT double threshold (2 -> 4) before 6 and 4,
    // and trailing bytes (+5..+11) must be preserved unchanged (E3-23).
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
    check(ok && span == expected_span, c,
          "signed settings walk threshold or trailing record bytes failed");
    if (g_failures == base) pass(c);
}

void control_site_table_and_guards() {
    const char *c = "site_table_and_guards";
    const int base = g_failures;
    int count = 0;
    const Eu4LiveSite *sites = eu4_live_sites(&count);
    int repl = 0, call = 0, guard = 0, trap = 0;
    bool has_win = false, has_vb = false, has_swap = false, has_glew = false, bad_cs = false;
    for (int i = 0; i < count; ++i) {
        const Eu4LiveSite &s = sites[i];
        std::string k = s.kind ? s.kind : "";
        if (s.rva == 0x13cc1d7u) bad_cs = true;
        if (k == "replacement") { ++repl; if (std::strcmp(s.symbol, "_SDL_CreateWindow") == 0) has_win = true; }
        else if (k == "callsite") ++call;
        else if (k == "guard") {
            ++guard;
            if (std::strcmp(s.symbol, "_GfxCreateVertexBuffer") == 0) has_vb = true;
            if (std::strcmp(s.symbol, "_SDL_GL_SwapWindow_REAL") == 0) has_swap = true;
            if (std::strcmp(s.symbol, "_glewInit") == 0) has_glew = true;
        } else if (k == "gl_trap") ++trap;
    }
    check(count == 80 && repl == 9 && call == 1 && guard == 26 && trap == 44 && !bad_cs &&
              has_win && has_vb && has_swap && has_glew,
          c, "site table counts or required entries mismatch");

    char report_path[] = "/tmp/eu4-live-host-report-XXXXXX";
    int fd = mkstemp(report_path);
    if (fd >= 0) close(fd);
    for (int i = 0; i < count; ++i) {
        std::string k = sites[i].kind ? sites[i].kind : "";
        if (k != "guard" && k != "gl_trap") continue;
        eu4_live_test_reset_stop_state();
        eu4_live_test_set_report_path(report_path);
        eu4_live_test_set_stop_terminate(stop_hook);
        g_stop_caught = 0;
        if (setjmp(g_stop_jmp) == 0) sites[i].wrapper();
        check(g_stop_caught == 1, c, "guard/trap did not stop");
        if (i == 10 || k == "gl_trap") {
            NSData *data = [NSData dataWithContentsOfFile:@(report_path)];
            NSDictionary *json = data ? [NSJSONSerialization JSONObjectWithData:data options:0 error:nil] : nil;
            NSString *want_kind = (k == "guard") ? @"pre_init_guard" : @"gl_trap";
            check([json[@"schema"] isEqual:@"eu4-metal-live-report/v1"] &&
                      [json[@"status"] isEqual:@"stopped"] &&
                      [json[@"boundary_kind"] isEqual:want_kind] &&
                      [json[@"boundary"] isEqual:@(sites[i].symbol)] &&
                      [json[@"executable_sha256"] length] == 64 &&
                      [json[@"library_sha256"] length] == 64,
                  c, "JSON stop report mismatch");
        }
        eu4_live_test_set_stop_terminate(nullptr);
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
        {0x10u, "_fn0", 6, 6, kFn0, 0, "guard", test_patch_wrapper},
        {static_cast<uint32_t>(ps + 0x20u), "_fn1", 6, 6, kFn1, 0, "guard", test_patch_wrapper},
    };
    int restored = 0;
    Eu4LiveSite bad = sites[0];
    uint8_t wrong[6] = {0xcc, 0xcc, 0xcc, 0xcc, 0xcc, 0xcc};
    bad.prefix = wrong;
    check(eu4_live_test_patch_transaction(img, 0, 2 * ps, &bad, 1, -1, &restored) == -1 &&
              eu4_live_test_patch_transaction(img, 0, 0x12, sites, 1, -1, &restored) == -1,
          c, "preflight failed to reject bad prefix or out-of-text site");

    check(eu4_live_test_patch_transaction(img, 0, 2 * ps, sites, 2, 1, &restored) == -2 &&
              restored == 1 && std::memcmp(img + 0x10, kFn0, 6) == 0 &&
              query_prot(reinterpret_cast<uintptr_t>(img)) == (VM_PROT_READ | VM_PROT_EXECUTE) &&
              query_prot(reinterpret_cast<uintptr_t>(img + ps)) == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "mid-commit rollback failed");

    check(eu4_live_test_patch_transaction(img, 0, 2 * ps, sites, 2, -1, &restored) == 0 &&
              query_prot(reinterpret_cast<uintptr_t>(img)) == (VM_PROT_READ | VM_PROT_EXECUTE),
          c, "commit failed");

    uint8_t relay[14] = {};
#if defined(__x86_64__)
    void *target_ptr = reinterpret_cast<void *>(&relay_target_fn);
#else
    void *target_ptr = reinterpret_cast<void *>(&test_patch_wrapper);
#endif
    eu4_live_encode_relay_bytes(relay, target_ptr);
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
    eu4_live_test_patch_restore();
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

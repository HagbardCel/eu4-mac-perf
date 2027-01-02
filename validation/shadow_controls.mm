// Native controls for the reconstructed-GL shadow runtime and observer.

#import <Foundation/Foundation.h>

#include "live/eu4_gl_shadow_internal.h"

#include <fcntl.h>
#include <unistd.h>

#include "capture/scenario_writer.h"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <new>
#include <pthread.h>
#include <string>
#include <vector>

#include "engine/gfx_clear.hpp"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_force_wireframe.hpp"
#include "engine/gfx_set_constant_buffer.hpp"
#include "engine/gfx_set_depth_state.hpp"
#include "engine/gfx_set_shader.hpp"
#include "engine/gfx_set_textures.hpp"
#include "engine/gfx_set_vertex_buffers.hpp"
#include "engine/gfx_state.hpp"
#include "live/gl_live_sites.h"
#include "live/gl_shadow_sites.h"
#include "live/readable_range.h"
#include "sha256.h"

using namespace eu4::re::gfx;
using namespace eu4::shadow;
using namespace eu4::gl_shadow;

namespace {

void test_reset_shadow();

bool test_initialize_o_master(std::vector<uint8_t> &master, std::uint32_t width = 4,
                              std::uint32_t height = 4) {
    master.assign(kMasterExtent, 0);
    void *blend = gfx_create_default_blend_state();
    void *depth = gfx_create_default_depth_state();
    void *raster = gfx_create_default_raster_state();
    if (blend == nullptr || depth == nullptr || raster == nullptr) {
        if (blend != nullptr) gfx_destroy_state(blend);
        if (depth != nullptr) gfx_destroy_state(depth);
        if (raster != nullptr) gfx_destroy_state(raster);
        return false;
    }
    gfx_master_initialize(master.data(), blend, depth, raster, nullptr);
    if (!query_shadow_capabilities(master.data() + kGfxMasterCapsOffset)) return false;
    std::memcpy(master.data() + kGfxMasterWindowSizeOffset, &width, sizeof width);
    std::memcpy(master.data() + kGfxMasterWindowSizeOffset + sizeof width,
                &height, sizeof height);
    return true;
}

void test_destroy_o_master(std::vector<uint8_t> &master) {
    for (std::size_t offset : {kGfxMasterBlendSlotOffset, kGfxMasterDepthSlotOffset,
                               kGfxMasterRasterSlotOffset}) {
        void *state = nullptr;
        std::memcpy(&state, master.data() + offset, sizeof state);
        if (state != nullptr) gfx_destroy_state(state);
        state = nullptr;
        std::memcpy(master.data() + offset, &state, sizeof state);
    }
}

}  // namespace

extern "C" int eu4_gl_shadow_test_master_self_pointer(void *o_master) {
    test_reset_shadow();
    if (o_master == nullptr) return 0;
    uint8_t original[0x198] = {};
    std::memcpy(original, o_master, sizeof original);
    Call call;
    if (!sync_master(call, o_master)) return 0;
    void *self = nullptr;
    std::memcpy(&self, g_master.data(), sizeof self);
    return self == g_master.data() && call.original_master == o_master &&
           std::memcmp(original, o_master, sizeof original) == 0;
}

extern "C" int eu4_gl_shadow_test_reset_isolation(void *o_master) {
    if (o_master == nullptr) return 0;
    test_reset_shadow();
    uint8_t before[0x198] = {};
    std::memcpy(before, o_master, sizeof before);
    const std::size_t offsets[] = {0x80, 0x88, 0x90};
    const std::size_t sizes[] = {kBlendExtent, kDepthExtent, kRasterExtent};
    for (std::size_t i = 0; i < 3; ++i) {
        void *o_state = nullptr;
        std::memcpy(&o_state, static_cast<uint8_t *>(o_master) + offsets[i],
                    sizeof o_state);
        if (o_state != nullptr && eu4_live_range_readable(o_state, sizes[i]) &&
            find_mapping(o_state) == nullptr) {
            void *copy = shadow_allocate(sizes[i]);
            if (copy == nullptr) return 0;
            std::memcpy(copy, o_state, sizes[i]);
            add_mapping(o_state, ObjectKind::State, copy);
        }
    }
    Call call;
    if (!sync_master(call, o_master)) return 0;
    eu4_gl_live_on_reset_master_context(g_master.data());
    return std::memcmp(before, o_master, sizeof before) == 0;
}

namespace {

struct ShadowTestCapture {
    int issues = 0;
    char kind[64] = {};
    char selector[64] = {};
    char reason[256] = {};
    char detail[4096] = {};
    int entered = 0;
    uint64_t sequence = 0;
    int incomplete = 0;
    char incomplete_reason[256] = {};
    int dispatched = 0;
    int dispatch_failures = 0;
    int preparation = 0;
    int missing_producers = 0;
    int unimplemented = 0;
    int presented = 0;
    char g_digest[65] = {};
    char o_digest[65] = {};
    uint32_t width = 0;
    uint32_t height = 0;
    uint8_t pixel[4] = {};
    Eu4GlDrawableSpec drawable = {};
    bool drawable_ready = false;
};

ShadowTestCapture g_test_capture;
uint8_t *g_test_index_o_header = nullptr;
int g_test_original_calls = 0;

Eu4ScenarioWriter g_test_scenario;

void test_record(int tag, const uint64_t *words, size_t count, const void *payload,
                 size_t size) {
    (void)g_test_scenario.append(tag, words, count, payload, size, UINT64_MAX / 2);
}

int test_started(const char *, const char *) { return 0; }

int test_entered(int, uint64_t *invocation, uint64_t, uint64_t, int, uint64_t) {
    ++g_test_capture.entered;
    if (invocation == nullptr) return 0;
    *invocation = ++g_test_capture.sequence;
    return 1;
}

void test_left(const char *, uint64_t) {}

void test_outcome(uint64_t, int outcome) {
    switch (outcome) {
        case EU4_SHADOW_OUTCOME_DISPATCHED:
            ++g_test_capture.dispatched;
            break;
        case EU4_SHADOW_OUTCOME_DISPATCH_FAILED:
            ++g_test_capture.dispatched;
            ++g_test_capture.dispatch_failures;
            break;
        case EU4_SHADOW_OUTCOME_NESTED:
            break;
        case EU4_SHADOW_OUTCOME_UNIMPLEMENTED:
            ++g_test_capture.unimplemented;
            break;
        case EU4_SHADOW_OUTCOME_PREPARATION_FAILED:
            ++g_test_capture.preparation;
            break;
        case EU4_SHADOW_OUTCOME_MISSING_PRODUCER:
            ++g_test_capture.preparation;
            ++g_test_capture.missing_producers;
            break;
        default:
            break;
    }
}

void test_issue(const char *kind, const char *selector, uint32_t, uint64_t,
                uint64_t, uint64_t, uint64_t, const char *reason,
                const char *detail) {
    if (g_test_capture.issues++ == 0) {
        std::snprintf(g_test_capture.kind, sizeof g_test_capture.kind, "%s",
                      kind != nullptr ? kind : "");
        std::snprintf(g_test_capture.selector, sizeof g_test_capture.selector, "%s",
                      selector != nullptr ? selector : "");
        std::snprintf(g_test_capture.reason, sizeof g_test_capture.reason, "%s",
                      reason != nullptr ? reason : "");
        std::snprintf(g_test_capture.detail, sizeof g_test_capture.detail, "%s",
                      detail != nullptr ? detail : "");
    }
}

int test_presented(const void *g_pixels, size_t g_size, uint32_t width,
                   uint32_t height, const char *digest, uint64_t,
                   char *o_digest, size_t o_digest_size, uint32_t *o_width,
                   uint32_t *o_height) {
    ++g_test_capture.presented;
    g_test_capture.width = width;
    g_test_capture.height = height;
    if (digest != nullptr)
        std::snprintf(g_test_capture.g_digest, sizeof g_test_capture.g_digest, "%s",
                      digest);
    // A recorded fake original presented exactly what the candidate did.
    if (g_test_scenario.active() && digest != nullptr)
        std::snprintf(g_test_capture.o_digest, sizeof g_test_capture.o_digest, "%s",
                      digest);
    if (o_digest != nullptr && o_digest_size > 0)
        std::snprintf(o_digest, o_digest_size, "%s", g_test_capture.o_digest);
    if (o_width != nullptr) *o_width = width;
    if (o_height != nullptr) *o_height = height;
    if (g_pixels != nullptr && g_size >= sizeof g_test_capture.pixel)
        std::memcpy(g_test_capture.pixel, g_pixels, sizeof g_test_capture.pixel);
    return 0;
}

void test_context(void *) {}

void test_incomplete(const char *reason) {
    ++g_test_capture.incomplete;
    std::snprintf(g_test_capture.incomplete_reason,
                  sizeof g_test_capture.incomplete_reason, "%s",
                  reason != nullptr ? reason : "");
}

void *foreign_owner_entry(void *arg) {
    eu4_gl_shadow_destroy_index_buffer(static_cast<uint8_t *>(arg));
    return nullptr;
}

int test_drawable(Eu4GlDrawableSpec *out) {
    if (out == nullptr || !g_test_capture.drawable_ready) return 1;
    *out = g_test_capture.drawable;
    return out->valid ? 0 : 1;
}

void test_reset_shadow(void) {
    for (auto &entry : g_objects) {
        if (entry.shadow != nullptr && backend_owns_object(entry.kind))
            ::operator delete(entry.shadow);
        if (entry.aux != nullptr && entry.destroy_aux != nullptr)
            entry.destroy_aux(entry.aux);
    }
    g_objects.clear();
    g_released.clear();
    g_stale_bindings.clear();
    g_master.clear();
    g_shadow_master = nullptr;
    g_stopped = false;
    g_sequence = 0;
    g_owner_thread_id.store(0, std::memory_order_release);
    g_vertex_count = 0;
    g_current_caller_rva = 0;
    g_active_call = nullptr;
    g_issue_expected.clear();
    g_issue_actual.clear();
    g_issue_missing_producer = false;
    g_index_state = {&g_index_count, &g_index_top, g_index_cache,
                     sizeof g_index_cache / sizeof g_index_cache[0]};
    std::memset(g_index_cache, 0, sizeof g_index_cache);
    g_sites.clear();
#define EU4_GL_TEST_SITE(sel, id, entry, hook, sym, ...)                          \
    {                                                                           \
        Site site;                                                              \
        site.selector = #sel;                                                   \
        site.symbol = sym;                                                      \
        site.entry_rva = entry;                                                 \
        site.hook_rva = hook;                                                   \
        g_sites.push_back(site);                                                \
    }
    EU4_GL_LIVE_SITES(EU4_GL_TEST_SITE)
    EU4_GL_OPTIONAL_SITES(EU4_GL_TEST_SITE)
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_TEST_SITE)
#undef EU4_GL_TEST_SITE
    // Controls must not depend on which optional bodies the candidate exports.
    g_optional_body = [](const char *) -> void * { return nullptr; };
    g_observer = {};
    g_observer.started = test_started;
    g_observer.entered = test_entered;
    g_observer.left = test_left;
    g_observer.outcome = test_outcome;
    g_observer.issue = test_issue;
    g_observer.presented = test_presented;
    g_observer.context = test_context;
    g_shadow_drawable_observer = test_drawable;
    g_observer.incomplete = test_incomplete;
    g_test_capture = {};
    g_test_original_calls = 0;
    g_test_capture.drawable.valid = 1;
    g_test_capture.drawable.width = 4;
    g_test_capture.drawable.height = 4;
    g_test_capture.drawable.samples = 1;
    for (int i = 0; i < 4; ++i) g_test_capture.drawable.color_bits[i] = 8;
    g_test_capture.drawable.internal_format = GL_RGBA8;
    g_test_capture.drawable.encoding_observed = 1;
    g_test_capture.drawable.color_encoding = GL_LINEAR;
    g_test_capture.drawable_ready = true;
}

void test_set_original(int site, void *original) {
    if (site >= 0 && site < static_cast<int>(g_sites.size()))
        g_sites[static_cast<std::size_t>(site)].original = original;
}

std::size_t test_mapping_count(ObjectKind kind) {
    std::size_t count = 0;
    for (const auto &entry : g_objects)
        if (entry.kind == kind) ++count;
    return count;
}

void fake_o_set_blend_state(void **handle, void *state) {
    if (handle == nullptr || state == nullptr) return;
    void *master = *handle;
    if (master == nullptr || !eu4_live_range_readable(master, kMasterExtent) ||
        !eu4_live_range_readable(state, 0x24))
        return;
    std::memcpy(static_cast<uint8_t *>(master) + 0x0c, state, 0x24);
}

void fake_o_clear(void **handle, std::uint32_t flags, const float *color) {
    (void)flags;
    (void)color;
    if (handle != nullptr) (void)*handle;
}

void fake_o_set_viewport(void *master, const void *viewport) {
    if (master == nullptr || viewport == nullptr ||
        !eu4_live_range_readable(master, 0xc4) ||
        !eu4_live_range_readable(viewport, 0x18))
        return;
    std::memcpy(static_cast<uint8_t *>(master) + 0xac, viewport, 0x18);
}

void fake_o_draw_2d_lines(void **handle, std::int32_t count,
                          const float *vertices, const float *color, float width) {
    (void)handle; (void)count; (void)vertices; (void)color; (void)width;
}

int fake_o_present(void *master) {
    return master != nullptr ? 1 : 0;
}

void fake_o_destroy_index_buffer(void *header) {
    (void)header;
    ++g_test_original_calls;
}

void *fake_o_create_index_buffer(void *handle, const void *data, std::uint32_t count) {
    (void)handle;
    if (g_test_index_o_header == nullptr) {
        g_test_index_o_header = static_cast<uint8_t *>(::operator new(kIndexExtent));
        std::memset(g_test_index_o_header, 0, kIndexExtent);
        GLuint name = 0;
        glGenBuffers(1, &name);
        std::memcpy(g_test_index_o_header + 4, &name, sizeof name);
    }
    std::memcpy(g_test_index_o_header, &count, sizeof count);
    GLuint name = 0;
    std::memcpy(&name, g_test_index_o_header + 4, sizeof name);
    glBindBuffer(0x8893u, name);
    glBufferData(0x8893u, static_cast<GLsizeiptr>(count * 2u), data, 0x88e4u);
    return g_test_index_o_header;
}

// Original and substitute bodies for the optional adapters. `wrong` makes the
// substitute omit or alter the one effect its adapter has to notice.
bool g_test_wrong_body = false;

const std::uint8_t kTestVertexBytes[3][8] = {
    {1, 2, 3, 4, 5, 6, 7, 8}, {0}, {9, 10, 11, 12}};
const std::int32_t kTestVertexCounts[3] = {2, 0, 1};
const std::int16_t kTestScissor[4] = {1, 1, 3, 3};

void test_upload_ranges(GLuint name, std::int32_t stride, void *const *data,
                        const std::int32_t *counts, std::int32_t ranges) {
    glBindBuffer(GL_ARRAY_BUFFER, name);
    GLintptr offset = 0;
    for (std::int32_t i = 0; i < ranges; ++i) {
        glBufferSubData(GL_ARRAY_BUFFER, offset, stride * counts[i], data[i]);
        offset += static_cast<GLintptr>(stride) * counts[i];
    }
    glBindBuffer(GL_ARRAY_BUFFER, 0);
}

void test_scissor(const std::uint8_t *master, const void *rectangle) {
    std::int16_t r[4] = {};
    std::memcpy(r, rectangle, sizeof r);
    std::int32_t height = 0;
    std::memcpy(&height, master + 0xac, sizeof height);
    glScissor(r[0], height - r[3], std::max(r[2] - r[0], 0), std::max(r[3] - r[1], 0));
}

void test_mipmaps(GLuint name) {
    glBindTexture(GL_TEXTURE_2D, name);
    glGenerateMipmap(GL_TEXTURE_2D);
    glBindTexture(GL_TEXTURE_2D, 0);
}

void fake_o_destroy_named_buffer(void *header) {
    const GLuint name = load_u32(header, 4);
    glDeleteBuffers(1, &name);
}
void fake_g_destroy_named_buffer(void *header) {
    if (!g_test_wrong_body) fake_o_destroy_named_buffer(header);
}
void fake_o_generate_mipmaps(void **, void *header) { test_mipmaps(load_u32(header, 4)); }
void fake_g_generate_mipmaps(void **, void *header) {
    test_mipmaps(load_u32(header, 4));
    if (!g_test_wrong_body) return;
    const std::uint8_t zero[16] = {};
    glBindTexture(GL_TEXTURE_2D, load_u32(header, 4));
    glTexSubImage2D(GL_TEXTURE_2D, 1, 0, 0, 2, 2, GL_RGBA, GL_UNSIGNED_BYTE, zero);
    glBindTexture(GL_TEXTURE_2D, 0);
}
void fake_o_set_scissor(void **handle, const void *rectangle) {
    test_scissor(static_cast<const std::uint8_t *>(*handle), rectangle);
}
void fake_g_set_scissor(void **handle, const void *rectangle) {
    if (g_test_wrong_body) glScissor(0, 0, 1, 1);
    else test_scissor(static_cast<const std::uint8_t *>(*handle), rectangle);
}
// The original consumes the constant-buffer dirty byte on a draw.
void fake_o_draw_instanced(void **handle, std::int32_t, std::int32_t) {
    static_cast<std::uint8_t *>(*handle)[kDirtyOffset] = 0;
}
void fake_g_draw_instanced(void **handle, std::int32_t count, std::int32_t instances) {
    if (!g_test_wrong_body && count == 6 && instances == 2)
        static_cast<std::uint8_t *>(*handle)[kDirtyOffset] = 0;
}
void fake_o_update_multiple(void **, void *buffer, void *const *data,
                            const std::int32_t *counts, std::int32_t ranges) {
    test_upload_ranges(load_u32(buffer, 8), load_u32(buffer, 0), data, counts, ranges);
}
void fake_g_update_multiple(void **handle, void *buffer, void *const *data,
                            const std::int32_t *counts, std::int32_t ranges) {
    fake_o_update_multiple(handle, buffer, data, counts, g_test_wrong_body ? 1 : ranges);
}

// A GL name and header in each context, mapped as a produced object.
void test_mapped_object(ObjectKind kind, std::uint8_t *o_header, std::size_t extent,
                        std::size_t name_offset, void (*create)(GLuint)) {
    CGLContextObj original = CGLGetCurrentContext();
    GLuint name = 0;
    (kind == ObjectKind::Texture ? glGenTextures : glGenBuffers)(1, &name);
    create(name);
    std::memcpy(o_header + name_offset, &name, sizeof name);
    set_current_context(g_shadow_context);
    (kind == ObjectKind::Texture ? glGenTextures : glGenBuffers)(1, &name);
    create(name);
    auto *shadow = static_cast<std::uint8_t *>(::operator new(extent));
    std::memcpy(shadow, o_header, extent);
    std::memcpy(shadow + name_offset, &name, sizeof name);
    set_current_context(original);
    add_mapping(o_header, kind, shadow);
}

void test_create_texture(GLuint name) {
    std::uint8_t pixels[64];
    std::memset(pixels, 0x80, sizeof pixels);
    glBindTexture(GL_TEXTURE_2D, name);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA, GL_UNSIGNED_BYTE, pixels);
    glBindTexture(GL_TEXTURE_2D, 0);
}
void test_create_buffer(GLuint name) {
    const std::uint8_t zero[32] = {};
    glBindBuffer(GL_ARRAY_BUFFER, name);
    glBufferData(GL_ARRAY_BUFFER, sizeof zero, zero, GL_DYNAMIC_DRAW);
    glBindBuffer(GL_ARRAY_BUFFER, 0);
}

// The draw adapters read the original's render target, so it needs one.
Eu4GlNativeDrawable *test_open_original() {
    Eu4GlNativeDrawable *original = nullptr;
    char reason[256] = {};
    return eu4_gl_native_drawable_open(&g_test_capture.drawable, &original, reason,
                                       sizeof reason) == EU4_OK &&
        eu4_gl_native_drawable_make_current(original) ? original : nullptr;
}

// One adapter, one substitute body: the expected issue kind, or none.
bool test_optional_adapter(int site, bool wrong) {
    test_reset_shadow();
    Eu4GlNativeDrawable *original = test_open_original();
    if (original == nullptr) return false;
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master) || !ensure_shadow_drawable()) return false;
    g_test_wrong_body = wrong;
    g_optional_body = [](const char *name) -> void * {
        const std::string body = name;
        if (body == "eu4_gl_live_destroy_index_buffer")
            return reinterpret_cast<void *>(fake_g_destroy_named_buffer);
        if (body == "eu4_gl_live_generate_mipmaps")
            return reinterpret_cast<void *>(fake_g_generate_mipmaps);
        if (body == "eu4_gl_live_set_scissor")
            return reinterpret_cast<void *>(fake_g_set_scissor);
        if (body == "eu4_gl_live_draw_indexed_instanced")
            return reinterpret_cast<void *>(fake_g_draw_instanced);
        if (body == "eu4_gl_live_update_vertex_buffer_multiple")
            return reinterpret_cast<void *>(fake_g_update_multiple);
        return nullptr;
    };
    void *handle = master.data();
    std::uint8_t header[kTextureExtent] = {};
    if (site == SITE_DESTROY_INDEX_BUFFER) {
        test_set_original(site, reinterpret_cast<void *>(fake_o_destroy_named_buffer));
        test_mapped_object(ObjectKind::IndexBuffer, header, kIndexExtent, 4,
                           test_create_buffer);
        eu4_gl_shadow_destroy_index_buffer(header);
    } else if (site == SITE_GENERATE_MIPMAPS) {
        test_set_original(site, reinterpret_cast<void *>(fake_o_generate_mipmaps));
        test_mapped_object(ObjectKind::Texture, header, kTextureExtent, 4,
                           test_create_texture);
        eu4_gl_shadow_generate_mipmaps(&handle, header);
    } else if (site == SITE_SET_SCISSOR) {
        test_set_original(site, reinterpret_cast<void *>(fake_o_set_scissor));
        eu4_gl_shadow_set_scissor(&handle, kTestScissor);
    } else if (site == SITE_DRAW_INDEXED_INSTANCED) {
        test_set_original(site, reinterpret_cast<void *>(fake_o_draw_instanced));
        master[kDirtyOffset] = 1;
        eu4_gl_shadow_draw_indexed_instanced(&handle, 6, 2);
    } else {
        test_set_original(site, reinterpret_cast<void *>(fake_o_update_multiple));
        const std::int32_t stride = 4, fallback = 4;
        std::memcpy(header, &stride, sizeof stride);
        std::memcpy(header + 4, &fallback, sizeof fallback);
        test_mapped_object(ObjectKind::VertexBuffer, header, kGfxVertexBufferHeaderSize,
                           8, test_create_buffer);
        void *data[3];
        for (int i = 0; i < 3; ++i) data[i] = const_cast<std::uint8_t *>(kTestVertexBytes[i]);
        eu4_gl_shadow_update_vertex_buffer_multiple(&handle, header, data,
                                                    kTestVertexCounts, 3);
    }
    const char *expected = !wrong ? ""
        : site == SITE_DRAW_INDEXED_INSTANCED ? "cpu_divergence" : "resource_divergence";
    const bool ok = std::strcmp(g_test_capture.kind, expected) == 0 &&
        g_test_capture.unimplemented == 0 && g_test_capture.dispatched == 1 &&
        std::strstr(g_test_capture.detail, "inputs=none") == nullptr;
    if (!ok)
        std::fprintf(stderr, "optional adapter %d wrong=%d: issue %s %s %s\n", site,
                     wrong, g_test_capture.kind, g_test_capture.reason,
                     g_test_capture.detail);
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_native_drawable_close(&original);
    test_destroy_o_master(master);
    return ok;
}

// Fake originals with a real effect on the original's render target.
void fake_o_paint(const float *color, GLsizei side) {
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, 0, side, side);
    glClearColor(color[0], color[1], color[2], color[3]);
    glClear(GL_COLOR_BUFFER_BIT);
    glDisable(GL_SCISSOR_TEST);
}
void fake_o_clear_paint(void **, std::uint32_t, const float *color) {
    fake_o_paint(color, 4);
}
void fake_o_lines_paint(void **, std::int32_t, const float *, const float *color, float) {
    fake_o_paint(color, 2);
}

}  // namespace

// The draw check reads one colour buffer and refuses any other target of a write.
extern "C" int eu4_gl_shadow_test_draw_target(void) {
    test_reset_shadow();
    Eu4GlNativeDrawable *original = test_open_original();
    if (original == nullptr) return 0;
    GLuint framebuffer = 0, colors[2] = {};
    glGenFramebuffers(1, &framebuffer);
    glGenRenderbuffers(2, colors);
    glBindFramebuffer(GL_FRAMEBUFFER, framebuffer);
    for (int i = 0; i < 2; ++i) {
        glBindRenderbuffer(GL_RENDERBUFFER, colors[i]);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, 4, 4);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0 + i,
                                  GL_RENDERBUFFER, colors[i]);
    }
    std::vector<uint8_t> pixels;
    const CGLContextObj context = CGLGetCurrentContext();
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    bool ok = read_draw_target(context, false, pixels) && pixels.size() == 72;
    glDrawBuffer(GL_COLOR_ATTACHMENT1);
    ok = ok && !read_draw_target(context, false, pixels);
    const GLenum both[2] = {GL_COLOR_ATTACHMENT0, GL_COLOR_ATTACHMENT1};
    glDrawBuffers(2, both);
    ok = ok && !read_draw_target(context, false, pixels);
    // Equal pixel bytes at another extent are another target.
    glDrawBuffer(GL_COLOR_ATTACHMENT0);
    glClearColor(1, 0, 0, 1);
    std::vector<uint8_t> extents[2];
    for (int i = 0; i < 2; ++i) {
        glBindRenderbuffer(GL_RENDERBUFFER, colors[0]);
        glRenderbufferStorage(GL_RENDERBUFFER, GL_RGBA8, i == 0 ? 4 : 2, i == 0 ? 2 : 4);
        glFramebufferRenderbuffer(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT1,
                                  GL_RENDERBUFFER, 0);
        glClear(GL_COLOR_BUFFER_BIT);
        ok = ok && read_draw_target(context, false, extents[i]) && extents[i].size() == 40;
    }
    ok = ok && extents[0] != extents[1] &&
        std::equal(extents[0].begin(), extents[0].begin() + 32, extents[1].begin());
    CGLSetCurrentContext(nullptr);
    eu4_gl_native_drawable_close(&original);
    return ok ? 1 : 0;
}

// Records a short scenario that ends at a missing function, for the replay
// control. The recorded issue is written beside it.
extern "C" int eu4_gl_shadow_test_record_scenario(const char *directory) {
    test_reset_shadow();
    static float viewport[6] = {4.0f, 4.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    static float clear_color[4] = {1.0f, 0.0f, 0.0f, 1.0f};
    static float line_color[4] = {0.0f, 1.0f, 0.0f, 1.0f};
    static float vertices[4] = {0.0f, 0.0f, 1.0f, 1.0f};
    static std::uint16_t indices[3000];  // spans more than one payload chunk
    for (std::size_t i = 0; i < 3000; ++i) indices[i] = static_cast<std::uint16_t>(i);
    const int fd = open(directory, O_RDONLY | O_DIRECTORY);
    Eu4GlNativeDrawable *original = test_open_original();
    if (fd < 0 || !g_test_scenario.open(fd) || original == nullptr) return 0;
    g_observer.record = test_record;
    test_set_original(SITE_SET_VIEWPORT, reinterpret_cast<void *>(fake_o_set_viewport));
    test_set_original(SITE_CLEAR, reinterpret_cast<void *>(fake_o_clear_paint));
    test_set_original(SITE_PRESENT, reinterpret_cast<void *>(fake_o_present));
    test_set_original(SITE_DRAW_2D_LINES, reinterpret_cast<void *>(fake_o_lines_paint));
    test_set_original(SITE_CREATE_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_create_index_buffer));
    static std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    static void *handle;
    handle = master.data();
    eu4_gl_shadow_set_viewport(master.data(), viewport);
    (void)eu4_gl_shadow_create_index_buffer(nullptr, indices, 3000);
    eu4_gl_shadow_clear(&handle, 1u, clear_color);
    eu4_gl_shadow_present(master.data());
    // The back buffer is undefined after a presentation.
    eu4_gl_shadow_clear(&handle, 1u, clear_color);
    eu4_gl_shadow_draw_2d_lines(&handle, 2, vertices, line_color, 1.0f);
    char digest[65];
    const bool recorded = g_test_scenario.finish(digest);
    close(fd);
    const std::string report_path = std::string(directory) + "/recorded.json";
    FILE *report = std::fopen(report_path.c_str(), "w");
    if (report == nullptr) return 0;
    std::fprintf(report,
                 "{\"kind\": \"%s\", \"selector\": \"%s\", \"invocation\": %llu, "
                 "\"detail\": \"%s\", \"site_presentation\": %d}\n",
                 g_test_capture.kind, g_test_capture.selector,
                 static_cast<unsigned long long>(g_test_capture.sequence),
                 g_test_capture.detail, g_test_capture.presented);
    std::fclose(report);
    return recorded ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_default_state_setter(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_SET_BLEND_STATE,
                      reinterpret_cast<void *>(fake_o_set_blend_state));
    std::vector<uint8_t> o_master(kMasterExtent, 0);
    void *o_blend = gfx_create_default_blend_state();
    void *o_depth = gfx_create_default_depth_state();
    void *o_raster = gfx_create_default_raster_state();
    if (o_blend == nullptr || o_depth == nullptr || o_raster == nullptr) return 0;
    // Original operator-new state objects leave these padding bytes unwritten;
    // the shared default-state recognizer must ignore them.
    static_cast<uint8_t *>(o_blend)[0x03] = 0xaa;
    static_cast<uint8_t *>(o_blend)[kGfxBlendDescriptorOffset + 0x02] = 0xbb;
    static_cast<uint8_t *>(o_blend)[kGfxBlendDescriptorOffset + 0x03] = 0xcc;
    static_cast<uint8_t *>(o_depth)[0x02] = 0xaa;
    static_cast<uint8_t *>(o_depth)[0x09] = 0xbb;
    static_cast<uint8_t *>(o_depth)[kGfxDepthDescriptorOffset + 0x01] = 0xcc;
    static_cast<uint8_t *>(o_depth)[kGfxDepthDescriptorOffset + 0x0e] = 0xdd;
    static_cast<uint8_t *>(o_raster)[0x0e] = 0xaa;
    static_cast<uint8_t *>(o_raster)[0x0f] = 0xbb;
    static_cast<uint8_t *>(o_raster)[kGfxRasterDescriptorOffset + 0x09] = 0xcc;
    gfx_master_initialize(o_master.data(), o_blend, o_depth, o_raster, nullptr);
    if (!query_shadow_capabilities(o_master.data() + kGfxMasterCapsOffset)) return 0;
    void *handle = o_master.data();
    eu4_gl_shadow_set_blend_state(&handle, o_blend);
    bool ok = g_test_capture.issues == 0 && !g_stopped &&
              g_test_capture.dispatched == 1 && g_test_capture.dispatch_failures == 0;
    MappedObject *blend_mapping = find_mapping(o_blend);
    MappedObject *depth_mapping = find_mapping(o_depth);
    MappedObject *raster_mapping = find_mapping(o_raster);
    ok = ok && blend_mapping != nullptr && blend_mapping->kind == ObjectKind::State &&
         blend_mapping->shadow != nullptr && depth_mapping != nullptr &&
         depth_mapping->kind == ObjectKind::State && raster_mapping != nullptr &&
         raster_mapping->kind == ObjectKind::State && g_master.size() == kMasterExtent;
    if (ok) {
        void *mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x80, sizeof mapped);
        ok = mapped == blend_mapping->shadow;
        mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x88, sizeof mapped);
        ok = ok && mapped == depth_mapping->shadow;
        mapped = nullptr;
        std::memcpy(&mapped, g_master.data() + 0x90, sizeof mapped);
        ok = ok && mapped == raster_mapping->shadow;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    gfx_destroy_state(o_blend);
    gfx_destroy_state(o_depth);
    gfx_destroy_state(o_raster);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_constant_buffer_aliases(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    uint8_t *o_master = master.data();
    std::vector<uint8_t> payload(48);
    for (std::size_t i = 0; i < payload.size(); ++i)
        payload[i] = static_cast<uint8_t>(i * 3u + 1u);
    std::vector<uint8_t> o_buffer(kGfxDrawCbHeaderMinSize + payload.size(), 0);
    void *payload_pointer = payload.data();
    std::memcpy(o_buffer.data() + 8, &payload_pointer, sizeof payload_pointer);
    std::memcpy(o_buffer.data() + kGfxDrawCbHeaderMinSize, payload.data(), payload.size());
    void *o_cb = o_buffer.data();
    const std::uint32_t larger = 3, smaller = 1;
    std::memcpy(o_master + kWordCountBase + 0 * kSlotStride, &larger, sizeof larger);
    std::memcpy(o_master + kBufferBase + 0 * kSlotStride, &o_cb, sizeof o_cb);
    std::memcpy(o_master + kWordCountBase + 1 * kSlotStride, &smaller, sizeof smaller);
    std::memcpy(o_master + kBufferBase + 1 * kSlotStride, &o_cb, sizeof o_cb);
    Call call;
    bool synced = sync_master(call, o_master);
    bool ok = synced && !g_stopped;
    MappedObject *mapping = find_mapping(o_cb);
    ok = ok && mapping != nullptr && mapping->kind == ObjectKind::ConstantBuffer &&
         mapping->shadow != nullptr && mapping->auxiliary.size() ==
         kGfxDrawCbHeaderMinSize + 48;
    if (ok) {
        void *slot0 = nullptr, *slot1 = nullptr;
        std::memcpy(&slot0, g_master.data() + kBufferBase, sizeof slot0);
        std::memcpy(&slot1, g_master.data() + kBufferBase + kSlotStride, sizeof slot1);
        ok = slot0 == mapping->shadow && slot1 == mapping->shadow;
        void *shadow_payload = nullptr;
        std::memcpy(&shadow_payload, mapping->shadow, sizeof shadow_payload);
        (void)shadow_payload;
        const auto *shadow_bytes = static_cast<const uint8_t *>(mapping->shadow);
        void *mapped_payload = nullptr;
        std::memcpy(&mapped_payload, shadow_bytes + 8, sizeof mapped_payload);
        ok = ok && mapped_payload == shadow_bytes + kGfxDrawCbHeaderMinSize &&
             std::memcmp(shadow_bytes + kGfxDrawCbHeaderMinSize, payload.data(), 48) == 0;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_index_lifecycle(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_CREATE_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_create_index_buffer));
    const std::uint16_t first[3] = {1, 2, 3};
    const std::uint16_t second[2] = {9, 8};
    void *first_header = eu4_gl_shadow_create_index_buffer(nullptr, first, 3);
    void *second_header = eu4_gl_shadow_create_index_buffer(nullptr, second, 2);
    bool ok = first_header != nullptr && second_header == first_header &&
              g_test_capture.issues == 0 && !g_stopped &&
              test_mapping_count(ObjectKind::IndexBuffer) == 1 &&
              g_test_capture.dispatched == 2 && g_test_capture.dispatch_failures == 0;
    if (ok) {
        MappedObject *mapping = find_mapping(second_header);
        ok = mapping != nullptr && mapping->kind == ObjectKind::IndexBuffer &&
             load_u32(mapping->shadow, 0) == 2 && load_u32(mapping->shadow, 4) != 0;
    }
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    if (g_test_index_o_header != nullptr) {
        ::operator delete(g_test_index_o_header);
        g_test_index_o_header = nullptr;
    }
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_single_sample_present(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    g_test_capture.drawable.valid = 1;
    g_test_capture.drawable.width = 4;
    g_test_capture.drawable.height = 4;
    g_test_capture.drawable.samples = 1;
    g_test_capture.drawable.internal_format = GL_RGBA8;
    g_test_capture.drawable.color_bits[0] = 8;
    g_test_capture.drawable.color_bits[1] = 8;
    g_test_capture.drawable.color_bits[2] = 8;
    g_test_capture.drawable.color_bits[3] = 8;
    g_test_capture.drawable.encoding_observed = 1;
    g_test_capture.drawable.color_encoding = GL_LINEAR;
    g_test_capture.drawable_ready = true;
    test_set_original(SITE_CLEAR, reinterpret_cast<void *>(fake_o_clear));
    test_set_original(SITE_PRESENT, reinterpret_cast<void *>(fake_o_present));
    test_set_original(SITE_SET_VIEWPORT,
                      reinterpret_cast<void *>(fake_o_set_viewport));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    void *handle = master.data();
    const float viewport[6] = {4.0f, 4.0f, 0.0f, 0.0f, 0.0f, 0.0f};
    eu4_gl_shadow_set_viewport(master.data(), viewport);
    if (g_stopped) {
        test_reset_shadow();
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        test_destroy_o_master(master);
        return 0;
    }
    float color[4] = {1.0f, 0.0f, 0.0f, 1.0f};
    eu4_gl_shadow_clear(&handle, 1u, color);
    eu4_gl_shadow_present(master.data());
    bool ok = g_test_capture.issues == 0 && !g_stopped &&
              g_test_capture.presented == 1 && g_test_capture.width == 4 &&
              g_test_capture.height == 4 && g_test_capture.g_digest[0] != 0 &&
              g_test_capture.pixel[0] == 0 && g_test_capture.pixel[1] == 0 &&
              g_test_capture.pixel[2] == 255 && g_test_capture.pixel[3] == 255;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_drawable_change(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLContextObj original = static_cast<CGLContextObj>(context);
    CGLSetCurrentContext(original);
    Call call;
    call.site = SITE_CLEAR;
    g_active_call = &call;
    if (!ensure_shadow_drawable()) {
        g_active_call = nullptr;
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        return 0;
    }
    CGLContextObj g_context = g_shadow_context;
    bool ok = true;
    GLuint texture = 0, program = 0;
    if (!set_current_context(g_context)) {
        ok = false;
    } else {
        glGenTextures(1, &texture);
        glBindTexture(GL_TEXTURE_2D, texture);
        std::uint8_t pixels[4 * 4 * 4];
        for (std::size_t i = 0; i < sizeof pixels; ++i)
            pixels[i] = static_cast<std::uint8_t>(i * 7u + 3u);
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                     GL_UNSIGNED_BYTE, pixels);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
        program = glCreateProgram();
        ok = texture != 0 && program != 0;
    }
    if (!set_current_context(original)) {
        g_active_call = nullptr;
        CGLSetCurrentContext(nullptr);
        eu4_gl_context_close_impl(context, format);
        return 0;
    }
    g_test_capture.drawable.framebuffer_srgb = 1;
    ok = ok && require_shadow_drawable(call, true) &&
         g_shadow_context == g_context;
    if (ok) {
        CGLContextObj restore = CGLGetCurrentContext();
        if (!set_current_context(g_context)) {
            ok = false;
        } else {
            ok = glIsEnabled(GL_FRAMEBUFFER_SRGB) == GL_TRUE &&
                 glIsTexture(texture) == GL_TRUE && glIsProgram(program) == GL_TRUE;
            if (!set_current_context(restore)) ok = false;
        }
    }
    g_test_capture.drawable.width = 8;
    const bool refused = !require_shadow_drawable(call, true);
    ok = ok && refused && g_shadow_context == g_context && g_stopped &&
         g_test_capture.issues == 1 &&
         std::strcmp(g_test_capture.kind, "unsupported_observation") == 0 &&
         std::strstr(g_test_capture.reason, "drawable") != nullptr;
    if (texture != 0 || program != 0) {
        CGLContextObj restore = CGLGetCurrentContext();
        if (!set_current_context(g_context)) {
            ok = false;
        } else {
            if (texture != 0 && glIsTexture(texture) != GL_TRUE) ok = false;
            if (program != 0 && glIsProgram(program) != GL_TRUE) ok = false;
            if (texture != 0) glDeleteTextures(1, &texture);
            if (program != 0) glDeleteProgram(program);
            glDisable(GL_FRAMEBUFFER_SRGB);
            if (!set_current_context(restore)) ok = false;
        }
    }
    g_shadow_drawable_spec.framebuffer_srgb = 0;
    g_test_capture.drawable.framebuffer_srgb = 0;
    g_test_capture.drawable.width = 4;
    g_active_call = nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_boundary(void) {
    test_reset_shadow();
    test_set_original(SITE_DESTROY_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_destroy_index_buffer));
    uint8_t header[kIndexExtent] = {};
    eu4_gl_shadow_destroy_index_buffer(header);
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_implementation") == 0 &&
              g_test_capture.unimplemented == 1 && g_test_capture.dispatched == 0 &&
              g_test_capture.dispatch_failures == 0 && g_test_capture.preparation == 0 &&
              g_stopped && std::strstr(g_test_capture.detail, "inputs=") != nullptr &&
              std::strstr(g_test_capture.detail, "expected=") != nullptr &&
              std::strstr(g_test_capture.detail, "actual=") != nullptr;
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_foreign_owner(void) {
    test_reset_shadow();
    test_set_original(SITE_DESTROY_INDEX_BUFFER,
                      reinterpret_cast<void *>(fake_o_destroy_index_buffer));
    g_owner_thread_id.store(current_thread_id(), std::memory_order_release);
    g_sequence = 7;
    g_stopped = false;
    uint8_t header[kIndexExtent] = {};
    pthread_t thread;
    if (pthread_create(&thread, nullptr, foreign_owner_entry, header) != 0) return 0;
    pthread_join(thread, nullptr);
    const bool ok = g_test_capture.incomplete == 1 &&
        std::strstr(g_test_capture.incomplete_reason, "non-owner thread") != nullptr &&
        g_test_capture.entered == 0 && g_test_capture.issues == 0 &&
        g_test_capture.unimplemented == 0 && g_test_original_calls == 1 &&
        g_sequence == 7 && !g_stopped;
    test_reset_shadow();
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_2d_line_width(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_DRAW_2D_LINES,
                      reinterpret_cast<void *>(fake_o_draw_2d_lines));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    const float color[4] = {1.0f, 0.5f, 0.25f, 1.0f};
    const float vertices[8] = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f};
    void *handle = master.data();
    eu4_gl_shadow_draw_2d_lines(&handle, 4, vertices, color, 1.5f);
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_implementation") == 0 &&
              std::strcmp(g_test_capture.selector, "draw_2d_lines") == 0 &&
              std::strstr(g_test_capture.detail, "arg_types=ptr,signed,ptr,ptr,float,none") != nullptr &&
              std::strstr(g_test_capture.detail, "0x3fc00000") != nullptr &&
              std::strstr(g_test_capture.detail, "inputs=none") == nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

int g_test_line_points = 0;

void fake_g_draw_2d_lines(void **, std::int32_t count, const float *vertices,
                          const float *, float) {
    if (CGLGetCurrentContext() == g_shadow_context)
        g_test_line_points = count + static_cast<int>(vertices[6]);
}

extern "C" int eu4_gl_shadow_test_optional_body(void) {
    test_reset_shadow();
    Eu4GlNativeDrawable *original = test_open_original();
    if (original == nullptr) return 0;
    test_set_original(SITE_DRAW_2D_LINES,
                      reinterpret_cast<void *>(fake_o_draw_2d_lines));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    g_optional_body = [](const char *name) -> void * {
        return std::strcmp(name, "eu4_gl_live_draw_2d_lines") == 0
            ? reinterpret_cast<void *>(fake_g_draw_2d_lines) : nullptr;
    };
    const float color[4] = {1.0f, 0.5f, 0.25f, 1.0f};
    const float vertices[8] = {0.0f, 0.0f, 1.0f, 0.0f, 0.0f, 1.0f, 1.0f, 1.0f};
    void *handle = master.data();
    g_test_line_points = 0;
    eu4_gl_shadow_draw_2d_lines(&handle, 4, vertices, color, 1.5f);
    const bool ok = g_test_line_points == 5 && g_test_capture.unimplemented == 0 &&
                    g_test_capture.issues == 0 && g_test_capture.dispatched == 1;
    if (!ok)
        std::fprintf(stderr, "optional body: points %d issue %s %s\n", g_test_line_points,
                     g_test_capture.kind, g_test_capture.detail);
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_native_drawable_close(&original);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_optional_adapters(void) {
    bool ok = true;
    for (int site : {SITE_DESTROY_INDEX_BUFFER, SITE_GENERATE_MIPMAPS, SITE_SET_SCISSOR,
                     SITE_DRAW_INDEXED_INSTANCED, SITE_UPDATE_VERTEX_BUFFER_MULTIPLE})
        for (bool wrong : {false, true}) ok = test_optional_adapter(site, wrong) && ok;
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_texture_level_descriptors(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    GLuint o_texture = 0, g_texture = 0;
    glGenTextures(1, &o_texture);
    glGenTextures(1, &g_texture);
    uint8_t pixels[4 * 4 * 4];
    for (std::size_t i = 0; i < sizeof pixels; i += 4) {
        pixels[i] = (uint8_t)(i / 4);
        pixels[i + 1] = 0x44;
        pixels[i + 2] = 0x88;
        pixels[i + 3] = 0xff;
    }
    glBindTexture(GL_TEXTURE_2D, o_texture);
    glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    glBindTexture(GL_TEXTURE_2D, g_texture);
    glTexImage2D(GL_TEXTURE_2D, 0, 0x8C43u, 4, 4, 0, GL_RGBA,
                 GL_UNSIGNED_BYTE, pixels);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST);
    glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST);
    uint8_t o_header[kTextureExtent] = {}, g_header[kTextureExtent] = {};
    std::memcpy(o_header + 4, &o_texture, sizeof o_texture);
    std::memcpy(g_header + 4, &g_texture, sizeof g_texture);
    g_original_context = static_cast<CGLContextObj>(context);
    g_shadow_context = static_cast<CGLContextObj>(context);
    Call call;
    call.site = SITE_INITIALIZE_TEXTURE;
    const bool same = compare_texture_level(
        call, o_header, o_header, GL_TEXTURE_2D, 0, 4, 4, "texture level");
    const bool rejected = !compare_texture_level(
        call, o_header, g_header, GL_TEXTURE_2D, 0, 4, 4, "texture level");
    const bool ok = same && rejected && g_test_capture.issues == 1 &&
        std::strcmp(g_test_capture.kind, "resource_divergence") == 0 &&
        std::strstr(g_test_capture.detail, "0x8058") != nullptr &&
        std::strstr(g_test_capture.detail, "0x8c43") != nullptr;
    glDeleteTextures(1, &o_texture);
    glDeleteTextures(1, &g_texture);
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_master_binding_transition(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    Call initial;
    if (!sync_master(initial, master.data())) return 0;
    std::vector<uint8_t> o_shader(2 * kShaderExtent, 0);
    std::vector<uint8_t> o_target(2 * 0x48, 0);
    std::vector<uint8_t> o_vertex(2 * kVertexExtent, 0);
    void *g_shader[2] = {shadow_allocate(kShaderExtent), shadow_allocate(kShaderExtent)};
    void *g_target[2] = {shadow_allocate(0x48), shadow_allocate(0x48)};
    void *g_vertex[2] = {shadow_allocate(kVertexExtent), shadow_allocate(kVertexExtent)};
    if (!g_shader[0] || !g_shader[1] || !g_target[0] || !g_target[1] ||
        !g_vertex[0] || !g_vertex[1]) return 0;
    std::memset(g_shader[0], 0, kShaderExtent);
    std::memset(g_shader[1], 0, kShaderExtent);
    add_mapping(o_shader.data(), ObjectKind::Shader, g_shader[0]);
    add_mapping(o_shader.data() + kShaderExtent, ObjectKind::Shader, g_shader[1]);
    add_mapping(o_target.data(), ObjectKind::Target, g_target[0]);
    add_mapping(o_target.data() + 0x48, ObjectKind::Target, g_target[1]);
    add_mapping(o_vertex.data(), ObjectKind::VertexBuffer, g_vertex[0]);
    add_mapping(o_vertex.data() + kVertexExtent, ObjectKind::VertexBuffer, g_vertex[1]);
    std::memcpy(g_master.data() + kGfxDrawShaderOffset, &g_shader[0], sizeof(void *));
    std::memcpy(g_master.data() + kGfxDrawTargetOffset, &g_target[0], sizeof(void *));
    std::memcpy(g_master.data() + kGfxDrawVertexBuffer0Offset, &g_vertex[0], sizeof(void *));
    std::memcpy(master.data() + kGfxDrawShaderOffset,
                o_shader.data() + kShaderExtent, sizeof(void *));
    std::memcpy(master.data() + kGfxDrawTargetOffset,
                o_target.data() + 0x48, sizeof(void *));
    std::memcpy(master.data() + kGfxDrawVertexBuffer0Offset,
                o_vertex.data() + kVertexExtent, sizeof(void *));
    Call call;
    call.site = SITE_DRAW;
    call.original_master = master.data();
    g_active_call = &call;
    if (!sync_master(call, master.data())) return 0;
    void *shader = nullptr, *target = nullptr, *vertex = nullptr;
    std::memcpy(&shader, g_master.data() + kGfxDrawShaderOffset, sizeof shader);
    std::memcpy(&target, g_master.data() + kGfxDrawTargetOffset, sizeof target);
    std::memcpy(&vertex, g_master.data() + kGfxDrawVertexBuffer0Offset, sizeof vertex);
    bool ok = shader == g_shader[0] && target == g_target[0] && vertex == g_vertex[0];
    ok = ok && !compare_master(master.data(), "missed G binding transition") &&
         g_test_capture.issues == 1 &&
         std::strcmp(g_test_capture.kind, "cpu_divergence") == 0 &&
         std::strstr(g_test_capture.reason, "missed G binding transition") != nullptr;
    g_active_call = nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_missing_producer_attribution(void) {
    test_reset_shadow();
    void *context = nullptr, *format = nullptr;
    char reason[128] = {};
    if (eu4_gl_context_open_impl(&context, &format, reason, sizeof reason) != EU4_OK ||
        context == nullptr)
        return 0;
    CGLSetCurrentContext(static_cast<CGLContextObj>(context));
    test_set_original(SITE_SET_BLEND_STATE,
                      reinterpret_cast<void *>(fake_o_set_blend_state));
    std::vector<uint8_t> master;
    if (!test_initialize_o_master(master)) return 0;
    void *o_master = master.data();
    std::vector<uint8_t> o_state(kBlendExtent, 0);
    void *handle = o_master;
    eu4_gl_shadow_set_blend_state(&handle, o_state.data());
    bool ok = g_test_capture.issues == 1 &&
              std::strcmp(g_test_capture.kind, "missing_producer") == 0 &&
              g_test_capture.preparation == 1 && g_test_capture.missing_producers == 1 &&
              g_test_capture.dispatched == 0 && g_test_capture.dispatch_failures == 0 &&
              g_stopped && std::strstr(g_test_capture.detail, "inputs=") != nullptr &&
              std::strstr(g_test_capture.detail, "expected=") != nullptr &&
              std::strstr(g_test_capture.detail, "actual=") != nullptr;
    test_reset_shadow();
    CGLSetCurrentContext(nullptr);
    eu4_gl_context_close_impl(context, format);
    test_destroy_o_master(master);
    return ok ? 1 : 0;
}

extern "C" int eu4_gl_shadow_test_restoration_failure(void) {
    test_reset_shadow();
    stop_restoration_failure(-1, "forced restoration failure");
}

extern "C" int eu4_gl_shadow_test_isolation_failure(void) {
    test_reset_shadow();
    uint8_t o_master[kMasterExtent] = {};
    void *self = o_master;
    std::memcpy(o_master, &self, sizeof self);
    Call call;
    call.site = SITE_CLEAR;
    call.original_master = o_master;
    g_active_call = &call;
    run_reconstructed(call, "candidate_refusal", [&](Call &) {
        o_master[0] ^= 0x40;
    }, false);
    g_active_call = nullptr;
    return 0;
}

extern "C" {
int eu4_gl_capture_shadow_probe_setup(const char *directory);
void eu4_gl_capture_shadow_probe_cleanup(void);
int eu4_gl_capture_shadow_probe_enter(int site, uint64_t *invocation);
void eu4_gl_capture_shadow_probe_deadline(void);
int eu4_gl_capture_shadow_probe_pending(void);
int eu4_gl_capture_shadow_probe_open(void);
void eu4_gl_capture_shadow_probe_rows(uint64_t invocation, int defect);
void eu4_gl_capture_shadow_probe_settle(int site, uint64_t invocation);
void eu4_gl_capture_shadow_probe_instanced(void);
}

extern "C" int eu4_gl_capture_shadow_test_deadline(const char *directory, int settle) {
    if (directory == nullptr || !eu4_gl_capture_shadow_probe_setup(directory))
        return 0;
    @autoreleasepool {
        NSString *observation = [[NSString stringWithUTF8String:directory]
            stringByAppendingPathComponent:@"observation.json"];
        uint64_t invocation = 0;
        const int admitted = eu4_gl_capture_shadow_probe_enter(0, &invocation);
        if (!admitted || invocation != 1 || !eu4_gl_capture_shadow_probe_open())
            return 0;
        eu4_gl_capture_shadow_probe_deadline();
        const bool pending = eu4_gl_capture_shadow_probe_pending();
        uint64_t refused = 0;
        const int stopped = eu4_gl_capture_shadow_probe_enter(0, &refused);
        if (!pending || stopped != 0) return 0;
        if (!settle) {
            const bool missing = ![[NSFileManager defaultManager]
                fileExistsAtPath:observation];
            eu4_gl_capture_shadow_probe_cleanup();
            return missing ? 1 : 0;
        }
        eu4_gl_capture_shadow_probe_settle(0, invocation);
        if (eu4_gl_capture_shadow_probe_open()) return 0;
        NSData *data = [NSData dataWithContentsOfFile:observation];
        NSDictionary *report = data == nil ? nil :
            [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
        NSDictionary *shadow = [report isKindOfClass:NSDictionary.class]
            ? report[@"gl_shadow"] : nil;
        NSArray *invocations = [shadow isKindOfClass:NSDictionary.class]
            ? shadow[@"invocations"] : nil;
        NSDictionary *record = invocations.count == 1 &&
            [invocations[0] isKindOfClass:NSDictionary.class]
            ? invocations[0] : nil;
        const int ok = [report[@"status"] isEqual:@"complete"] &&
            [shadow[@"outcome"] isEqual:@"clean_coverage"] &&
            record != nil && [record[@"outcome"] isEqual:@"dispatched"] &&
            [record[@"comparison"] isEqual:@"matched"];
        return ok ? 1 : 0;
    }
}

// Two clean frames fold into presentation records and counters.
extern "C" int eu4_gl_capture_shadow_test_compaction(const char *directory) {
    if (directory == nullptr || !eu4_gl_capture_shadow_probe_setup(directory))
        return 0;
    @autoreleasepool {
        uint64_t invocation = 0;
        const int sites[] = {1, 1, 0, 1, 0};
        for (const int site : sites) {
            if (!eu4_gl_capture_shadow_probe_enter(site, &invocation)) return 0;
            eu4_gl_capture_shadow_probe_rows(invocation, 0);
            eu4_gl_capture_shadow_probe_settle(site, invocation);
        }
        if (!eu4_gl_capture_shadow_probe_enter(0, &invocation)) return 0;
        eu4_gl_capture_shadow_probe_deadline();
        eu4_gl_capture_shadow_probe_settle(0, invocation);
        NSData *data = [NSData dataWithContentsOfFile:
            [[NSString stringWithUTF8String:directory]
                stringByAppendingPathComponent:@"observation.json"]];
        NSDictionary *report = data == nil ? nil :
            [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
        NSDictionary *shadow = report[@"gl_shadow"];
        NSArray *ids = [shadow[@"invocations"] valueForKey:@"id"];
        NSDictionary *site = [shadow[@"compacted"][@"sites"] firstObject];
        // Only the two presentations' rows survive, renumbered in order.
        NSDictionary *effects = @{@"rows": shadow[@"effects"] ?: @[]};
        const bool rows =
            [[report[@"submissions"] valueForKey:@"invocation"] isEqual:@[@3, @5]] &&
            [[report[@"submissions"] valueForKey:@"sequence"] isEqual:@[@0, @1]] &&
            [[report[@"lifecycle"] valueForKey:@"order"] isEqual:@[@0, @1]] &&
            [[report[@"lifecycle"] valueForKey:@"before_submission"] isEqual:@[@0, @1]] &&
            [[effects[@"rows"] valueForKey:@"order"] isEqual:@[@0, @1, @2, @3]];
        return rows && invocation == 6 && [ids isEqual:@[@3, @5, @6]] &&
               [shadow[@"outcome"] isEqual:@"clean_coverage"] &&
               [shadow[@"compacted"][@"count"] isEqual:@3] &&
               [site[@"site"] isEqual:@1] && [site[@"reached"] isEqual:@3] &&
               [site[@"first_invocation"] isEqual:@1];
    }
}

// A frame the reader would reject is never folded away.
extern "C" int eu4_gl_capture_shadow_test_unfoldable(const char *directory) {
    if (directory == nullptr) return 0;
    NSString *observation = [[NSString stringWithUTF8String:directory]
        stringByAppendingPathComponent:@"observation.json"];
    for (int defect = 1; defect <= 4; ++defect) {
        @autoreleasepool {
            [[NSFileManager defaultManager] removeItemAtPath:observation error:NULL];
            if (!eu4_gl_capture_shadow_probe_setup(directory)) return 0;
            uint64_t invocation = 0;
            for (const int site : {1, 0}) {
                if (!eu4_gl_capture_shadow_probe_enter(site, &invocation)) return 0;
                if (site == 1) eu4_gl_capture_shadow_probe_rows(invocation, defect);
                eu4_gl_capture_shadow_probe_settle(site, invocation);
            }
            if (!eu4_gl_capture_shadow_probe_enter(0, &invocation)) return 0;
            eu4_gl_capture_shadow_probe_deadline();
            eu4_gl_capture_shadow_probe_settle(0, invocation);
            NSData *data = [NSData dataWithContentsOfFile:observation];
            NSDictionary *report = data == nil ? nil :
                [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
            NSDictionary *shadow = report[@"gl_shadow"];
            if (![shadow[@"outcome"] isEqual:@"incomplete"] ||
                shadow[@"compacted"] != nil ||
                [shadow[@"invocations"] count] != 3) {
                fprintf(stderr, "defect %d was folded\n", defect);
                return 0;
            }
        }
    }
    return 1;
}

// A hooked call's instanced draw is recorded like any draw; one outside every
// hooked call still ends the run.
extern "C" int eu4_gl_capture_shadow_test_instanced(const char *directory) {
    if (directory == nullptr || !eu4_gl_capture_shadow_probe_setup(directory))
        return 0;
    @autoreleasepool {
        uint64_t invocation = 0;
        if (!eu4_gl_capture_shadow_probe_enter(1, &invocation)) return 0;
        eu4_gl_capture_shadow_probe_instanced();
        eu4_gl_capture_shadow_probe_settle(1, invocation);
        if (!eu4_gl_capture_shadow_probe_open()) return 0;
        eu4_gl_capture_shadow_probe_instanced();
        if (eu4_gl_capture_shadow_probe_open()) return 0;
        NSData *data = [NSData dataWithContentsOfFile:
            [[NSString stringWithUTF8String:directory]
                stringByAppendingPathComponent:@"observation.json"]];
        NSDictionary *report = data == nil ? nil :
            [NSJSONSerialization JSONObjectWithData:data options:0 error:NULL];
        NSArray *submissions = report[@"submissions"];
        return submissions.count == 2 &&
            [submissions[0][@"invocation"] isEqual:@(invocation)] &&
            submissions[0][@"unsupported"] == nil &&
            [submissions[1][@"unowned"] isEqual:@"glDrawElementsInstancedARB"] &&
            [report[@"reason"] isEqual:@"unowned_shadow_work"];
    }
}

extern "C" void eu4_gl_capture_shadow_test_cleanup(void) {
    eu4_gl_capture_shadow_probe_cleanup();
}

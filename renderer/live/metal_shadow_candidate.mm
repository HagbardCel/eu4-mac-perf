// The Metal candidate of the shadow: the adapter that stands in for the game's window,
// the Metal bodies behind the shared site contract, and how Metal objects are read back
// in the layout of the matching GL read.

#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>

#include "live/eu4_gl_shadow_internal.h"

#include <cstring>
#include <dlfcn.h>
#include <string>

#include "adapter_metal_common.h"
#include "engine/gfx_draw.hpp"
#include "engine/gfx_init_metal.hpp"
#include "live/metal_live_adapter.h"
#include "metal/backend.h"
#include "metal/internal.h"

extern "C" void eu4_metal_live_shadow_attach(const eu4::re::gfx::GfxInitMetalState *init);

namespace eu4::gl_shadow {

using namespace eu4::re::gfx;

static Eu4LiveMetalAdapter *g_adapter = nullptr;

// The site contract names bodies `eu4_gl_live_*`; Metal's are `eu4_metal_live_*`.
static void *metal_body(const char *name) {
    const std::string metal = "eu4_metal_live_" + std::string(name + sizeof "eu4_gl_live_" - 1);
    return dlsym(RTLD_SELF, metal.c_str());
}
void *(*g_optional_body)(const char *name) = metal_body;

static bool succeeded(Eu4Status status, const char *reason) {
    if (status != EU4_OK) eu4_gl_live_record_shadow_failure(reason);
    return status == EU4_OK;
}

static bool complete_pending() {
    char reason[256] = {};
    return succeeded(eu4_live_metal_commit_pending(g_adapter, reason, sizeof reason), reason);
}

static void attach(void *master) {
    GfxInitMetalState init;
    init.master = master;
    init.ctx = g_adapter;
    init.window = const_cast<void *>(gfx_load_pointer(master, kGfxInitWindowOffset));
    init.width = static_cast<int>(g_shadow_width);
    init.height = static_cast<int>(g_shadow_height);
    init.deallocate = [](void *) {};  // the shadow owns the master and its headers
    eu4_metal_live_shadow_attach(&init);
}

bool candidate_opened() { return g_adapter != nullptr; }

bool candidate_activate() { return CGLSetCurrentContext(nullptr) == kCGLNoError; }

bool candidate_open(Eu4GlDrawableSpec &drawable, char *reason, std::size_t reason_size) {
    if (drawable.framebuffer_srgb != 0) {
        std::snprintf(reason, reason_size, "sRGB framebuffer encoding is unsupported");
        return false;
    }
    CAMetalLayer *layer = [CAMetalLayer layer];
    layer.pixelFormat = MTLPixelFormatBGRA8Unorm;
    layer.framebufferOnly = NO;
    layer.drawableSize = CGSizeMake(drawable.width, drawable.height);
    if (eu4_live_metal_adopt(layer, nullptr, &g_adapter, reason, reason_size) != EU4_OK)
        return false;
    eu4_live_metal_set_backbuffer(g_adapter, static_cast<uint32_t>(drawable.width),
                                  static_cast<uint32_t>(drawable.height),
                                  static_cast<uint32_t>(drawable.samples));
    attach(nullptr);  // the engine creates its fallback texture before its master is known
    return true;
}

bool candidate_initialize(uint8_t *master) {
    if (!gfx_init_capabilities(master, g_adapter)) return false;
    // The engine takes the original's route here, which has instancing, base vertices,
    // instanced arrays and multisample blits. Exclusive Metal advertises them once it
    // supports them; until then it refuses the first call that needs one.
    std::memset(master + kGfxMasterCapsOffset + 7, 1, 4);
    // What the engine's queries report in a GL context's initial state.
    const uint32_t initial[] = {
        0, 1, 0, 0x8006, 1, 0, 0x8006, 0x207, 0x01010101,                          // blend
        0x100, 0x201, 0, ~0u, ~0u, 0x207, 0x1e00, 0x1e00, 0x1e00,                   // depth
        0x405, 0x1b02, 0x901, 0};                                                   // raster
    std::memcpy(master + kGfxMasterBlendSnapshotOffset, initial, sizeof initial);
    std::memcpy(master + kGfxMasterBackendContextOffset, &g_adapter, sizeof g_adapter);
    attach(master);
    return true;
}

bool candidate_set_srgb(bool enabled) { return !enabled; }

void candidate_complete() {
    if (!complete_pending()) throw Eu4GlLiveFailure{};
}

// A color target's single-sample contents, with its deferred clear and resolve done.
static id<MTLTexture> target_contents(uint32_t target) {
    Eu4MetalResources *resources = eu4_live_metal_resources(g_adapter);
    id<MTLCommandBuffer> command = [eu4_live_metal_queue(g_adapter) commandBuffer];
    id<MTLTexture> texture = nil;
    char reason[256] = {};
    const bool ok = complete_pending() &&
        succeeded(metal_prepare_readback(resources, target, command, &texture, reason,
                                         sizeof reason), reason) &&
        succeeded(eu4_metal_submit_command(command, reason, sizeof reason), reason) &&
        succeeded(metal_incremental_complete(resources, command, reason, sizeof reason), reason);
    return ok ? texture : nil;
}

static void flip_rows(uint8_t *pixels, std::size_t row, std::size_t rows) {
    for (std::size_t y = 0; y < rows / 2; ++y)
        std::swap_ranges(pixels + y * row, pixels + (y + 1) * row, pixels + (rows - 1 - y) * row);
}

// GL reads a color buffer as BGRA from its lowest row. Only the window is stored otherwise.
static bool read_target(uint32_t target, std::vector<uint8_t> &out, uint32_t (&extent)[2]) {
    id<MTLTexture> texture = target_contents(target);
    if (texture == nil || texture.pixelFormat != MTLPixelFormatBGRA8Unorm) return false;
    extent[0] = static_cast<uint32_t>(texture.width);
    extent[1] = static_cast<uint32_t>(texture.height);
    const std::size_t row = texture.width * 4u;
    out.resize(row * texture.height);
    [texture getBytes:out.data() bytesPerRow:row
           fromRegion:MTLRegionMake2D(0, 0, texture.width, texture.height) mipmapLevel:0];
    if (metal_target_drawable(eu4_live_metal_resources(g_adapter), target))
        flip_rows(out.data(), row, texture.height);
    return true;
}

static bool bound_target(uint32_t &target) {
    char reason[256] = {};
    const void *header = gfx_load_pointer(g_master.data(), kGfxDrawTargetOffset);
    return succeeded(header != nullptr
                         ? eu4_live_metal_render_target_index(g_adapter, header, &target, reason,
                                                              sizeof reason)
                         : eu4_live_metal_default_target(g_adapter, &target, reason,
                                                         sizeof reason), reason);
}

bool candidate_target(std::vector<uint8_t> &out) {
    uint32_t target = 0, extent[2] = {};
    if (!bound_target(target) || !read_target(target, out, extent)) return false;
    const auto *bytes = reinterpret_cast<const uint8_t *>(extent);
    out.insert(out.end(), bytes, bytes + sizeof extent);
    return true;
}

bool candidate_present(std::vector<uint8_t> &frame) {
    uint32_t target = 0, extent[2] = {};
    char reason[256] = {};
    if (!succeeded(eu4_live_metal_default_target(g_adapter, &target, reason, sizeof reason),
                   reason) || !read_target(target, frame, extent))
        throw Eu4GlLiveFailure{};
    eu4_gl_live_present(g_master.data());
    return extent[0] == g_shadow_width && extent[1] == g_shadow_height;
}

bool candidate_shutdown() {
    eu4_gl_live_shutdown(g_master.data());
    g_adapter = nullptr;
    return true;
}

bool candidate_buffer(const void *header, std::size_t, GLenum, std::size_t extent,
                      std::vector<uint8_t> &out) {
    const uint32_t index = eu4_live_metal_lookup_buffer(g_adapter, header);
    if (index == EU4_NO_BUFFER || !complete_pending()) return false;
    id<MTLBuffer> buffer = metal_buffer(eu4_live_metal_resources(g_adapter), index);
    const auto *bytes = static_cast<const uint8_t *>(buffer.contents);
    out.assign(bytes, bytes + std::min<std::size_t>(buffer.length, extent));
    return true;
}

// The GL internal format a texture holds; RGB and luminance are stored as RGBA.
static uint32_t stored_format(MTLPixelFormat format, uint32_t declared) {
    switch (format) {
        case MTLPixelFormatBC1_RGBA: return 0x83f1;
        case MTLPixelFormatBC1_RGBA_sRGB: return 0x8c4d;
        case MTLPixelFormatBC2_RGBA: return 0x83f2;
        case MTLPixelFormatBC2_RGBA_sRGB: return 0x8c4e;
        case MTLPixelFormatBC3_RGBA: return 0x83f3;
        case MTLPixelFormatBC3_RGBA_sRGB: return 0x8c4f;
        case MTLPixelFormatRGBA16Float: return 0x881a;
        case MTLPixelFormatBGRA8Unorm:
        case MTLPixelFormatRGBA8Unorm:
            return declared == GL_LUMINANCE ? GL_LUMINANCE8
                                            : declared == GL_RGB8 ? GL_RGB8 : GL_RGBA8;
        default: return 0;
    }
}

bool candidate_texture(const uint8_t *header, GLenum target, uint32_t level,
                       Eu4GlTextureLevel &descriptor, std::vector<uint8_t> &out, char *why,
                       std::size_t why_size) {
    descriptor = {};
    const uint32_t index = eu4_live_metal_lookup_texture(g_adapter, header);
    const bool drawn = eu4_live_metal_texture_is_target_backed(g_adapter, index);
    uint32_t owner = 0;
    id<MTLTexture> texture = nil;
    if (drawn && eu4_live_metal_render_target_index(g_adapter, header, &owner, why, why_size) ==
                     EU4_OK)
        texture = target_contents(owner);
    else if (!drawn && complete_pending())
        texture = metal_texture(eu4_live_metal_resources(g_adapter), index);
    if (texture == nil) {
        std::snprintf(why, why_size, "the texture has no readable Metal storage");
        return false;
    }
    if (level >= texture.mipmapLevelCount) return true;
    const auto width = static_cast<uint32_t>(std::max<NSUInteger>(texture.width >> level, 1));
    const auto height = static_cast<uint32_t>(std::max<NSUInteger>(texture.height >> level, 1));
    const uint32_t format = stored_format(texture.pixelFormat, load_u32(header, 0x1c));
    const bool compressed = eu4_gfx_compressed_format(format);
    uint32_t row_bytes = 0;
    uint64_t payload = 0;
    if (!eu4_gfx_texture_extent(format, width, height, &row_bytes, &payload)) {
        std::snprintf(why, why_size, "Metal pixel format %lu has no GL layout",
                      static_cast<unsigned long>(texture.pixelFormat));
        return false;
    }
    descriptor = {static_cast<GLint>(width), static_cast<GLint>(height),
                  static_cast<GLint>(format), row_bytes, payload, compressed};
    const bool luminance = format == GL_LUMINANCE8;
    const std::size_t row = luminance ? width * 4u : row_bytes;
    const std::size_t rows = compressed ? (height + 3u) / 4u : height;
    out.resize(row * rows);
    [texture getBytes:out.data() bytesPerRow:row bytesPerImage:0
           fromRegion:MTLRegionMake2D(0, 0, width, height) mipmapLevel:level
                slice:target == GL_TEXTURE_2D ? 0 : target - GL_TEXTURE_CUBE_MAP_POSITIVE_X];
    if (texture.pixelFormat == MTLPixelFormatBGRA8Unorm)
        for (std::size_t i = 0; i < out.size(); i += 4) std::swap(out[i], out[i + 2]);
    if (format == GL_RGB8)
        for (std::size_t i = 3; i < out.size(); i += 4) out[i] = 0xff;
    if (luminance) {
        for (std::size_t i = 0; i < out.size(); i += 4) out[i / 4] = out[i];
        out.resize(out.size() / 4);
    }
    return true;
}

bool candidate_scissor(GLint (&)[4]) { return false; }

bool candidate_buffer_exists(uint32_t name) {
    return metal_buffer_liveness(eu4_live_metal_resources(g_adapter), name) == 1;
}

void candidate_delete_index_buffer(void *header) {
    char reason[256] = {};
    if (!succeeded(eu4_live_metal_destroy_buffer(g_adapter, header, reason, sizeof reason),
                   reason))
        throw Eu4GlLiveFailure{};
}

}  // namespace eu4::gl_shadow

using namespace eu4::gl_shadow;

// The contract of the GL candidate; `visit` reads GL state, which M has not.
extern "C" __attribute__((visibility("default")))
int eu4_gl_shadow_target(uint64_t *identity, const uint8_t **pixels, std::size_t *size,
                         void (*)(void)) {
    static std::vector<uint8_t> contents;
    uint32_t target = 0;
    if (!candidate_opened() || !bound_target(target)) return 0;
    *identity = target;
    if (pixels != nullptr && candidate_target(contents)) {
        *pixels = contents.data();
        *size = contents.size();
    }
    return 1;
}

#define EU4_METAL_SHADOW_BODY(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
extern "C" __attribute__((visibility("default"))) ret fn params { \
    static const auto body = reinterpret_cast<ret (*) params>(metal_body(#fn)); \
    return body args; \
}
EU4_GL_LIVE_SITES(EU4_METAL_SHADOW_BODY)

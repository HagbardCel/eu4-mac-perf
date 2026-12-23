#ifndef EU4_DRAW_SEMANTICS_H
#define EU4_DRAW_SEMANTICS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

#include "workload.h"

/* Small, header-only contracts shared by the native backends and the workload
   validator. They encode original OpenGL behaviour established from the Ghidra
   decompilation and the differential reference; they never select behaviour by
   caller, scene or case identity.

   The indexed-range helpers were recovered from the historical
   eu4_gfx_draw_semantics.h and generalized to a bounded byte view with an
   explicit index width. The capture-capacity and replay-index rules are not
   restored: they described the historical recorder, not the rendering
   contract. */

/* MTLPrimitiveType numeric values (Metal/Metal.h). -1 means unsupported. */
static inline int eu4_gfx_metal_topology(uint32_t gl_mode) {
    switch (gl_mode) {
        case 0: return 0; /* MTLPrimitiveTypePoint */
        case 1: return 1; /* MTLPrimitiveTypeLine */
        case 3: return 2; /* MTLPrimitiveTypeLineStrip */
        case 4: return 3; /* MTLPrimitiveTypeTriangle */
        case 5: return 4; /* MTLPrimitiveTypeTriangleStrip */
        /* GL_LINE_LOOP has no Metal equivalent. Refuse it rather than
           silently drawing a line strip. */
        default: return -1;
    }
}

/* Size in bytes of one component of a captured GL attribute type. */
static inline int eu4_gfx_gl_type_size(uint32_t gl_type) {
    switch (gl_type) {
        case 0x1400: /* GL_BYTE */
        case 0x1401: /* GL_UNSIGNED_BYTE */
            return 1;
        case 0x1402: /* GL_SHORT */
        case 0x1403: /* GL_UNSIGNED_SHORT */
        case 0x140b: /* GL_HALF_FLOAT */
            return 2;
        case 0x1404: /* GL_INT */
        case 0x1405: /* GL_UNSIGNED_INT */
        case 0x1406: /* GL_FLOAT */
            return 4;
        case 0x140a: /* GL_DOUBLE */
            return 8;
        default:
            return 0;
    }
}

/* Width in bytes of one represented GL index value, or 0 when the type is not
   part of the common representation. */
static inline uint32_t eu4_gfx_index_width(uint32_t gl_index_type) {
    switch (gl_index_type) {
        case 0x1401: return 1; /* GL_UNSIGNED_BYTE */
        case 0x1403: return 2; /* GL_UNSIGNED_SHORT */
        case 0x1405: return 4; /* GL_UNSIGNED_INT */
        default: return 0;
    }
}

/* Decode one index from a bounded byte view without assuming natural
   alignment. The caller has already verified that offset + width <= size. */
static inline uint64_t eu4_gfx_index_value(const uint8_t *bytes, size_t offset,
                                           uint32_t width) {
    switch (width) {
        case 1: return bytes[offset];
        case 2: {
            uint16_t value = 0;
            memcpy(&value, bytes + offset, sizeof(value));
            return value;
        }
        default: {
            uint32_t value = 0;
            memcpy(&value, bytes + offset, sizeof(value));
            return value;
        }
    }
}

typedef enum {
    EU4_INDEX_RANGE_OK = 0,
    EU4_INDEX_RANGE_INVALID_VIEW,
    EU4_INDEX_RANGE_INVALID_VERTEX
} Eu4IndexRangeStatus;

/* The effective vertex range accessed by an indexed draw. This is the one
 * authority for index-view bounds and signed base-vertex addition.
 *
 * bytes/offset/width/count describe the bounded index view and base_vertex is
 * added to every decoded index. `vmax` receives the inclusive highest effective
 * vertex. The view must contain every index, and each effective index must lie
 * in the documented [0, INT32_MAX] domain. */
static inline Eu4IndexRangeStatus eu4_gfx_indexed_range(
    const uint8_t *bytes, size_t size, size_t offset, uint32_t width,
    uint32_t count, int32_t base_vertex, int64_t *vmax) {
    if (bytes == NULL || count == 0 || (width != 1 && width != 2 && width != 4)) {
        return EU4_INDEX_RANGE_INVALID_VIEW;
    }
    if (offset > size || width > size - offset ||
        (size_t)count > (size - offset) / width) {
        return EU4_INDEX_RANGE_INVALID_VIEW;
    }
    int64_t highest = 0;
    for (uint32_t i = 0; i < count; i++) {
        uint64_t index = eu4_gfx_index_value(bytes, offset + (size_t)i * width, width);
        int64_t effective = (int64_t)index + (int64_t)base_vertex;
        if (effective < 0 || effective > INT32_MAX) {
            return EU4_INDEX_RANGE_INVALID_VERTEX;
        }
        if (i == 0 || effective > highest) highest = effective;
    }
    *vmax = highest;
    return EU4_INDEX_RANGE_OK;
}

/* Whether an internal format is one of the represented S3TC/BC formats. */
static inline bool eu4_gfx_compressed_format(uint32_t internal_format) {
    switch (internal_format) {
        case 0x83F1u: /* GL_COMPRESSED_RGBA_S3TC_DXT1_EXT */
        case 0x8C4Du: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT */
        case 0x83F2u: /* GL_COMPRESSED_RGBA_S3TC_DXT3_EXT */
        case 0x8C4Eu: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT */
        case 0x83F3u: /* GL_COMPRESSED_RGBA_S3TC_DXT5_EXT */
        case 0x8C4Fu: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT */
            return true;
        default:
            return false;
    }
}

/* Tight row bytes and payload of one represented texture level. The internal
 * format alone determines the encoding: LUMINANCE8 is one byte per pixel,
 * RGBA8/sRGB8/RGB8 are four bytes per pixel, RGBA16F eight, BC1 eight bytes per
 * 4x4 block and BC2/BC3 sixteen bytes per 4x4 block. Compression is a property
 * of the format, so callers do not pass it independently. Returns false for an
 * unrepresented format or an extent that overflows the byte domain. */
static inline bool eu4_gfx_texture_extent(uint32_t internal_format, uint32_t width,
                                          uint32_t height, uint32_t *row_bytes,
                                          uint64_t *payload) {
    uint64_t columns = width;
    uint64_t rows = height;
    uint64_t unit = 0;
    switch (internal_format) {
        case 0x8040u: /* GL_LUMINANCE8 */
            unit = 1u;
            break;
        case 0x8058u: /* GL_RGBA8 */
        case 0x8C43u: /* GL_SRGB8_ALPHA8 */
        case 0x8051u: /* GL_RGB8; the captured payload is stored as RGBA8 rows */
            unit = 4u;
            break;
        case 0x881Au: /* GL_RGBA16F */
            unit = 8u;
            break;
        case 0x83F1u: /* GL_COMPRESSED_RGBA_S3TC_DXT1_EXT */
        case 0x8C4Du: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT1_EXT */
            columns = (columns + 3u) / 4u;
            rows = (rows + 3u) / 4u;
            unit = 8u;
            break;
        case 0x83F2u: /* GL_COMPRESSED_RGBA_S3TC_DXT3_EXT */
        case 0x8C4Eu: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT3_EXT */
        case 0x83F3u: /* GL_COMPRESSED_RGBA_S3TC_DXT5_EXT */
        case 0x8C4Fu: /* GL_COMPRESSED_SRGB_ALPHA_S3TC_DXT5_EXT */
            columns = (columns + 3u) / 4u;
            rows = (rows + 3u) / 4u;
            unit = 16u;
            break;
        default:
            return false;
    }
    if (columns > UINT32_MAX / unit) return false;
    uint64_t row = columns * unit;
    if (rows != 0 && row > UINT64_MAX / rows) return false;
    *row_bytes = (uint32_t)row;
    *payload = row * rows;
    return true;
}

/* Shared texture-completeness semantics. The result distinguishes the
 * backend-independent reasons a declared chain cannot serve a sampler; each
 * backend maps the result to its own precise diagnostic. */
typedef enum {
    EU4_MIP_CHAIN_OK = 0,
    EU4_MIP_CHAIN_INVALID_RANGE,
    EU4_MIP_CHAIN_TARGET_RANGE,
    EU4_MIP_CHAIN_TARGET_MIP,
    EU4_MIP_CHAIN_BASE_MISSING,
    EU4_MIP_CHAIN_LEVEL_MISSING,
    EU4_MIP_CHAIN_FORMAT,
    EU4_MIP_CHAIN_EXTENT
} Eu4MipChainStatus;

static inline bool eu4_gfx_mipmapped_filter(uint32_t filter) {
    return filter >= 0x2700u && filter <= 0x2703u;
}

static inline const Eu4TextureLevel *eu4_gfx_texture_level(
    const Eu4Texture *texture, int32_t level) {
    for (size_t i = 0; i < texture->level_count; i++) {
        if (texture->levels[i].level == level) {
            return &texture->levels[i];
        }
    }
    return NULL;
}

static inline Eu4MipChainStatus eu4_gfx_mip_chain(
    const Eu4Texture *texture, uint32_t min_filter,
    const Eu4TextureLevel **base_out, int32_t *required_out,
    int32_t *failed_level) {
    const int32_t base = texture->base_level;
    if (base < 0 || texture->max_level < base) {
        return EU4_MIP_CHAIN_INVALID_RANGE;
    }
    if (texture->level_count == 0) {
        if (base != 0 || texture->max_level != 0) {
            return EU4_MIP_CHAIN_TARGET_RANGE;
        }
        if (eu4_gfx_mipmapped_filter(min_filter)) {
            return EU4_MIP_CHAIN_TARGET_MIP;
        }
        if (base_out != NULL) *base_out = NULL;
        if (required_out != NULL) *required_out = 0;
        return EU4_MIP_CHAIN_OK;
    }
    const Eu4TextureLevel *base_level = eu4_gfx_texture_level(texture, base);
    if (base_level == NULL) {
        if (failed_level != NULL) *failed_level = base;
        return EU4_MIP_CHAIN_BASE_MISSING;
    }
    uint32_t maximum = base_level->width > base_level->height
                           ? base_level->width : base_level->height;
    int32_t deepest = 0;
    while ((maximum >> (deepest + 1)) != 0) deepest++;
    int32_t required = 0;
    if (eu4_gfx_mipmapped_filter(min_filter)) {
        const int32_t available = texture->max_level - base;
        required = deepest < available ? deepest : available;
    }
    for (int32_t offset = 0; offset <= required; offset++) {
        const int32_t level = base + offset;
        const Eu4TextureLevel *declared =
            eu4_gfx_texture_level(texture, level);
        if (declared == NULL) {
            if (failed_level != NULL) *failed_level = level;
            return EU4_MIP_CHAIN_LEVEL_MISSING;
        }
        if (declared->internal_format != base_level->internal_format) {
            if (failed_level != NULL) *failed_level = level;
            return EU4_MIP_CHAIN_FORMAT;
        }
        uint32_t width = base_level->width >> offset;
        uint32_t height = base_level->height >> offset;
        if (width == 0) width = 1;
        if (height == 0) height = 1;
        if (declared->width != width || declared->height != height) {
            if (failed_level != NULL) *failed_level = level;
            return EU4_MIP_CHAIN_EXTENT;
        }
    }
    if (base_out != NULL) *base_out = base_level;
    if (required_out != NULL) *required_out = required;
    return EU4_MIP_CHAIN_OK;
}

/* Exclusive end of the bytes an attribute accesses:
 * offset + amax * stride + element_width. Checked multiplication and addition;
 * no complete trailing stride is required after the final element. */
static inline bool eu4_gfx_attribute_end(int64_t amax, int32_t stride, int32_t offset,
                                         uint64_t element_width, uint64_t *end) {
    if (amax < 0 || stride <= 0 || offset < 0 || element_width == 0) return false;
    uint64_t span = (uint64_t)stride;
    uint64_t count = (uint64_t)amax;
    if (count > (UINT64_MAX - (uint64_t)offset - element_width) / span) return false;
    *end = (uint64_t)offset + count * span + element_width;
    return true;
}

/* The four engine colour-mask bytes (GL order R,G,B,A) to MTLColorWriteMask
   bits: alpha=1, blue=2, green=4, red=8. Any nonzero value enables a channel. */
static inline uint32_t eu4_gfx_color_write_mask(const uint8_t bytes[4]) {
    return (bytes[0] ? 8u : 0u) | (bytes[1] ? 4u : 0u) |
           (bytes[2] ? 2u : 0u) | (bytes[3] ? 1u : 0u);
}

/* Shared conservative attachment-aspect definedness semantics. Used by
 * workload validation, capture admission, OpenGL and Metal so every layer
 * agrees on when colour, depth and stencil contents are established. */
enum {
    EU4_ASPECT_COLOR   = 1u,
    EU4_ASPECT_DEPTH   = 2u,
    EU4_ASPECT_STENCIL = 4u
};

static inline uint32_t eu4_gfx_target_aspects(const Eu4Target *target) {
    uint32_t aspects = EU4_ASPECT_COLOR;
    if (target->depth_bits > 0) aspects |= EU4_ASPECT_DEPTH;
    if (target->stencil_bits > 0) aspects |= EU4_ASPECT_STENCIL;
    return aspects;
}

static inline uint32_t eu4_gfx_target_initial_aspects(const Eu4Target *target) {
    if (target->initialization == EU4_ATTACHMENT_UNDEFINED) return 0u;
    if (target->initialization == EU4_ATTACHMENT_EXISTING) {
        return eu4_gfx_target_aspects(target);
    }
    uint32_t aspects = EU4_ASPECT_COLOR;
    if (target->depth_bits > 0 && target->initial_depth_present) {
        aspects |= EU4_ASPECT_DEPTH;
    }
    if (target->stencil_bits > 0 && target->initial_stencil_present) {
        aspects |= EU4_ASPECT_STENCIL;
    }
    return aspects;
}

static inline uint32_t eu4_gfx_clear_mask_to_aspects(uint32_t mask) {
    uint32_t aspects = 0u;
    if (mask & EU4_CLEAR_COLOR) aspects |= EU4_ASPECT_COLOR;
    if (mask & EU4_CLEAR_DEPTH) aspects |= EU4_ASPECT_DEPTH;
    if (mask & EU4_CLEAR_STENCIL) aspects |= EU4_ASPECT_STENCIL;
    return aspects;
}

static inline bool eu4_gfx_scissor_covers_target(const int32_t box[4],
                                                 uint32_t width,
                                                 uint32_t height) {
    return box[0] <= 0 && box[1] <= 0 &&
           (int64_t)box[0] + (int64_t)box[2] >= (int64_t)width &&
           (int64_t)box[1] + (int64_t)box[3] >= (int64_t)height;
}

/* Which target aspects a clear fully overwrites across every pixel/sample. */
static inline uint32_t eu4_gfx_effective_clear_aspects(const Eu4Target *target,
                                                       const Eu4Clear *clear) {
    if (clear->state.scissor &&
        !eu4_gfx_scissor_covers_target(clear->state.scissor_box,
                                       target->width, target->height)) {
        return 0u;
    }
    uint32_t established = 0u;
    if ((clear->mask & EU4_CLEAR_COLOR) != 0) {
        bool full_color = true;
        for (size_t i = 0; i < 4; i++) {
            if (target->color_bits[i] > 0 && !clear->state.color_mask[i]) {
                full_color = false;
            }
        }
        if (full_color) established |= EU4_ASPECT_COLOR;
    }
    if ((clear->mask & EU4_CLEAR_DEPTH) != 0 &&
        target->depth_bits > 0 && clear->state.depth_write) {
        established |= EU4_ASPECT_DEPTH;
    }
    if ((clear->mask & EU4_CLEAR_STENCIL) != 0 &&
        target->stencil_bits > 0 &&
        (clear->state.stencil_write_mask & 0xFFu) == 0xFFu) {
        established |= EU4_ASPECT_STENCIL;
    }
    return established;
}

/* Aspects partially written by a clear while still undefined (0 when valid).
 * Also returns the aspects fully established by the clear when requested. */
static inline uint32_t eu4_gfx_clear_undefined_write(const Eu4Target *target,
                                                     const Eu4Clear *clear,
                                                     uint32_t defined,
                                                     uint32_t *established_out) {
    const uint32_t established = eu4_gfx_effective_clear_aspects(target, clear);
    if (established_out != NULL) *established_out = established;
    if (clear->state.scissor &&
        (clear->state.scissor_box[2] <= 0 || clear->state.scissor_box[3] <= 0)) {
        return 0u;
    }
    uint32_t written = 0u;
    if ((clear->mask & EU4_CLEAR_COLOR) != 0 &&
        ((target->color_bits[0] && clear->state.color_mask[0]) ||
         (target->color_bits[1] && clear->state.color_mask[1]) ||
         (target->color_bits[2] && clear->state.color_mask[2]) ||
         (target->color_bits[3] && clear->state.color_mask[3]))) {
        written |= EU4_ASPECT_COLOR;
    }
    if ((clear->mask & EU4_CLEAR_DEPTH) != 0 && target->depth_bits > 0 &&
        clear->state.depth_write) written |= EU4_ASPECT_DEPTH;
    if ((clear->mask & EU4_CLEAR_STENCIL) != 0 && target->stencil_bits > 0 &&
        (clear->state.stencil_write_mask & 0xFFu) != 0u) written |= EU4_ASPECT_STENCIL;
    return written & ~established & ~defined;
}

/* Undefined target aspects read by a draw's blend/depth/stencil state. */
static inline uint32_t eu4_gfx_draw_undefined_reads(const Eu4Target *target,
                                                    const Eu4State *state,
                                                    uint32_t defined) {
    uint32_t bad = 0u;
    if (state->blend && !(defined & EU4_ASPECT_COLOR)) bad |= EU4_ASPECT_COLOR;
    if (state->depth_test && target->depth_bits > 0 &&
        !(defined & EU4_ASPECT_DEPTH)) {
        bad |= EU4_ASPECT_DEPTH;
    }
    if (state->stencil_test && target->stencil_bits > 0 &&
        !(defined & EU4_ASPECT_STENCIL)) {
        bad |= EU4_ASPECT_STENCIL;
    }
    return bad;
}

static inline bool eu4_gfx_transfer_covers_extent(const int32_t rect[4],
                                                  bool scissor,
                                                  const int32_t scissor_box[4],
                                                  uint32_t width,
                                                  uint32_t height) {
    if (scissor &&
        !eu4_gfx_scissor_covers_target(scissor_box, width, height)) {
        return false;
    }
    int32_t lo_x = rect[0] < rect[2] ? rect[0] : rect[2];
    int32_t hi_x = rect[0] < rect[2] ? rect[2] : rect[0];
    int32_t lo_y = rect[1] < rect[3] ? rect[1] : rect[3];
    int32_t hi_y = rect[1] < rect[3] ? rect[3] : rect[1];
    return lo_x <= 0 && lo_y <= 0 &&
           (int64_t)hi_x >= (int64_t)width &&
           (int64_t)hi_y >= (int64_t)height;
}

/* Update destination definedness for a transfer; returns false if a partial
 * transfer writes into an aspect whose prior contents are undefined. */
static inline bool eu4_gfx_transfer_apply_defined(const int32_t rect[4],
                                                  bool scissor,
                                                  const int32_t scissor_box[4],
                                                  uint32_t width,
                                                  uint32_t height,
                                                  uint32_t required,
                                                  uint32_t *defined) {
    if (eu4_gfx_transfer_covers_extent(rect, scissor, scissor_box, width, height)) {
        *defined |= required;
        return true;
    }
    return (*defined & required) == required;
}

#endif

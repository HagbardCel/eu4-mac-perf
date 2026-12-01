#ifndef EU4_DRAW_SEMANTICS_H
#define EU4_DRAW_SEMANTICS_H

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <string.h>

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

/* Signed base-vertex addition. The effective index is kept wide enough that no
   index value plus any int32 base vertex can wrap. */
static inline int64_t eu4_gfx_effective_index(uint64_t index, int32_t base_vertex) {
    return (int64_t)index + (int64_t)base_vertex;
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

/* The effective vertex range accessed by an indexed draw.
 *
 * bytes/offset/width/count describe the bounded index view, base_vertex is
 * added to every decoded index, and vmin/vmax receive the inclusive vertex
 * range. Returns false for a truncated view, a negative effective index, or an
 * effective index outside the documented [0, INT32_MAX] domain. */
static inline bool eu4_gfx_indexed_range(const uint8_t *bytes, size_t size,
                                         size_t offset, uint32_t width,
                                         uint32_t count, int32_t base_vertex,
                                         int64_t *vmin, int64_t *vmax) {
    if (bytes == NULL || count == 0 || (width != 1 && width != 2 && width != 4)) {
        return false;
    }
    if (offset > size || width > size - offset ||
        (size_t)count > (size - offset) / width) {
        return false;
    }
    int64_t lowest = 0;
    int64_t highest = 0;
    for (uint32_t i = 0; i < count; i++) {
        uint64_t index = eu4_gfx_index_value(bytes, offset + (size_t)i * width, width);
        int64_t effective = eu4_gfx_effective_index(index, base_vertex);
        if (effective < 0 || effective > INT32_MAX) return false;
        if (i == 0 || effective < lowest) lowest = effective;
        if (i == 0 || effective > highest) highest = effective;
    }
    *vmin = lowest;
    *vmax = highest;
    return true;
}

/* Highest element index an attribute reads for a vertex- or instance-rate
   attribute. `instance_count` is ignored for ordinary attributes. */
static inline bool eu4_gfx_attribute_max(int64_t vmax, uint32_t divisor,
                                         uint32_t instance_count, int64_t *amax) {
    if (vmax < 0 || instance_count == 0) return false;
    if (divisor == 0) {
        *amax = vmax;
        return true;
    }
    *amax = (int64_t)((instance_count - 1u) / divisor);
    return true;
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

#endif

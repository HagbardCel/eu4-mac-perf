#ifndef EU4_DRAW_SEMANTICS_H
#define EU4_DRAW_SEMANTICS_H

#include <stdint.h>

/* Small, header-only contracts shared by the native backends and the workload
   validator. They encode original OpenGL behaviour established from the Ghidra
   decompilation and the differential reference; they never select behaviour by
   caller, scene or case identity.

   The indexed-range, capture-range and replay-index helpers that the
   historical capture and replay modules also used were removed with those
   modules: indexed and instanced operations are not implemented here, and
   preserving unused transferred code is not a reason to keep it. Their
   findings remain in docs/knowledge/. */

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

/* The four engine colour-mask bytes (GL order R,G,B,A) to MTLColorWriteMask
   bits: alpha=1, blue=2, green=4, red=8. Any nonzero value enables a channel. */
static inline uint32_t eu4_gfx_color_write_mask(const uint8_t bytes[4]) {
    return (bytes[0] ? 8u : 0u) | (bytes[1] ? 4u : 0u) |
           (bytes[2] ? 2u : 0u) | (bytes[3] ? 1u : 0u);
}

#endif

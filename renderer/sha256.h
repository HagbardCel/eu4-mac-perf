#ifndef EU4_SHA256_H
#define EU4_SHA256_H

#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

static inline void eu4_sha256_hex(const unsigned char digest[CC_SHA256_DIGEST_LENGTH],
                                  char out[65]) {
    const char hex[] = "0123456789abcdef";
    for (size_t i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        out[2 * i] = hex[digest[i] >> 4];
        out[2 * i + 1] = hex[digest[i] & 15];
    }
    out[64] = 0;
}

static inline bool eu4_sha256_bytes(const void *data, size_t size, char out[65]) {
    if (size > UINT32_MAX) return false;
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    if (CC_SHA256(data, (CC_LONG)size, digest) == NULL) return false;
    eu4_sha256_hex(digest, out);
    return true;
}

/* Digest one 8-bit colour image after normalizing its rows to top-left BGRA
 * bytes. Raw backend readbacks differ in row origin and channel order. */
static inline bool eu4_sha256_image(const void *pixels, size_t size,
                                    uint32_t width, uint32_t height,
                                    bool bgra, bool flip_rows, char out[65]) {
    if (pixels == NULL || width == 0 || height == 0) return false;
    const uint64_t extent64 = (uint64_t)width * (uint64_t)height * 4u;
    if (extent64 > (uint64_t)SIZE_MAX) return false;
    const size_t extent = (size_t)extent64;
    if (size != extent) return false;
    uint8_t *canonical = (uint8_t *)malloc(extent);
    if (canonical == NULL) return false;
    const uint8_t *source = (const uint8_t *)pixels;
    for (uint32_t y = 0; y < height; y++) {
        const uint32_t source_y = flip_rows ? height - 1u - y : y;
        const uint8_t *row = source + (size_t)source_y * width * 4u;
        uint8_t *target = canonical + (size_t)y * width * 4u;
        if (bgra) {
            memcpy(target, row, (size_t)width * 4u);
        } else {
            for (uint32_t x = 0; x < width; x++) {
                target[x * 4u + 0u] = row[x * 4u + 2u];
                target[x * 4u + 1u] = row[x * 4u + 1u];
                target[x * 4u + 2u] = row[x * 4u + 0u];
                target[x * 4u + 3u] = row[x * 4u + 3u];
            }
        }
    }
    const bool ok = eu4_sha256_bytes(canonical, extent, out);
    free(canonical);
    return ok;
}
#endif

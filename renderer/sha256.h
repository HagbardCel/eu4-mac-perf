#ifndef EU4_SHA256_H
#define EU4_SHA256_H

#include <CommonCrypto/CommonDigest.h>
#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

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
#endif

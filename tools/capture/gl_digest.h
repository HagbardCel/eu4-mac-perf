#ifndef EU4_GL_DIGEST_H
#define EU4_GL_DIGEST_H

/* The one native SHA-256 and hexadecimal digest conversion. */

#include <CommonCrypto/CommonDigest.h>
#include <stddef.h>
#include <stdio.h>

static inline void eu4_capture_sha256(const void *bytes, size_t size,
                                      unsigned char digest[CC_SHA256_DIGEST_LENGTH]) {
    CC_SHA256(bytes, (CC_LONG)size, digest);
}

static inline void eu4_capture_hex(const unsigned char digest[CC_SHA256_DIGEST_LENGTH],
                                   char hex[65]) {
    for (size_t i = 0; i < CC_SHA256_DIGEST_LENGTH; i++) {
        snprintf(hex + i * 2, 3, "%02x", digest[i]);
    }
    hex[64] = 0;
}

static inline void eu4_capture_hash(const void *bytes, size_t size, char hex[65]) {
    unsigned char digest[CC_SHA256_DIGEST_LENGTH];
    eu4_capture_sha256(bytes, size, digest);
    eu4_capture_hex(digest, hex);
}

#endif

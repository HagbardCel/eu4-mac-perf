#ifndef EU4_GL_SERIALIZE_H
#define EU4_GL_SERIALIZE_H

/* One canonical serialisation of an observed phase.
 *
 * The record mirrors the typed workload and retained acquisition witnesses; it
 * is not another workload format. Rendering resources are enumerated once into
 * a resource table with a deterministic id, digest and extent. An optional
 * resource list carries the borrowed payload bytes so the capture writer and
 * the metadata use the same enumeration and digest.
 */

#import <Foundation/Foundation.h>

#include <CommonCrypto/CommonDigest.h>
#include <stdint.h>
#include <stdio.h>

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


#include "capture/gl_observation.h"

#ifdef __cplusplus
extern "C" {
#endif

NSDictionary *eu4_gl_phase_record(const Eu4GlObservation *observation, int phase,
                                  NSString *label, unsigned transition,
                                  uint32_t index_type, int submitted,
                                  NSMutableArray *resources);

NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation);
NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase);

#ifdef __cplusplus
}
#endif
#endif

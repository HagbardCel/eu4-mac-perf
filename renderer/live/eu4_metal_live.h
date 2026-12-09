#ifndef EU4_METAL_LIVE_H
#define EU4_METAL_LIVE_H

/* Public surface of the E.3a live Metal initialization shim
 * (renderer/live/eu4_metal_live.mm). Zero test globals or E.3b/E.3c state. */

#include "live_patch.h"

#ifdef __cplusplus
extern "C" {
#endif

const Eu4LiveSite *eu4_live_sites(int *count);

#ifdef __cplusplus
}
#endif

#ifdef EU4_LIVE_TESTING
#ifdef __cplusplus
extern "C" {
#endif
bool eu4_live_test_gl_vendor_admitted(uint64_t caller_rva, uint32_t name);
bool eu4_live_test_set_prepared(const char *directory, const char *association_sha256);
#ifdef __cplusplus
}
#endif
#endif

#endif  // EU4_METAL_LIVE_H

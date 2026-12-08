#ifndef EU4_METAL_LIVE_H
#define EU4_METAL_LIVE_H

/* Public surface of the E.3a live Metal initialization shim
 * (renderer/live/eu4_metal_live.mm). Zero E.3b/E.3c execution/present state. */

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    uint32_t rva;
    const char *symbol;
    uint8_t length;
    uint8_t prefix_len;
    const uint8_t *prefix;
    uint32_t callsite_target;
    const char *kind;
    void (*wrapper)(void);
} Eu4LiveSite;

const Eu4LiveSite *eu4_live_sites(int *count);

/* Host-control test seams. */
void eu4_live_test_set_stop_terminate(void (*terminate)(void));
void eu4_live_test_set_report_path(const char *path);
void eu4_live_test_reset_stop_state(void);
int eu4_live_test_patch_transaction(const uint8_t *image_base, size_t text_start,
                                    size_t text_end, const Eu4LiveSite *sites,
                                    int count, int fail_commit_page,
                                    int *restored_out);
void eu4_live_test_patch_restore(void);
void eu4_live_encode_relay_bytes(uint8_t out[14], const void *target);

#ifdef __cplusplus
}
#endif

#endif  // EU4_METAL_LIVE_H
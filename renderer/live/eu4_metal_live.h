#ifndef EU4_METAL_LIVE_H
#define EU4_METAL_LIVE_H

/* Public surface of the bounded live shim (renderer/live/eu4_metal_live.mm):
 * the patched-entry installation over the pinned x86-64 executable, the
 * dispatch-classified GL fail-stop guards and the milestone report protocol
 * (docs/plans/stage-e3-exclusive-live-metal-integration.md §2.1-§2.2). The
 * shim activates only when EU4_METAL_LIVE_CONFIG names a request and the
 * loaded image is the pinned executable; any other process is untouched. */

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* One audited patch or trap site. `length` is the entry window in bytes (5-11,
 * E.0d verified) or 0 for a callsite; `prefix` holds the `prefix_len` expected
 * original bytes; `callsite_target` is the original rel32 destination RVA of a
 * callsite (0 otherwise). `kind` is "replacement", "guard", "callsite" or
 * "gl_trap". `wrapper` is the installed entry point; guard and trap wrappers
 * take no arguments and are callable by host controls, replacement wrappers
 * keep the engine ABI and are not. */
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

/* The complete installed site table, ordered as the patch transaction sees
 * it. Stable for the process lifetime; host controls iterate it. */
const Eu4LiveSite *eu4_live_sites(int *count);

/* Host-control seam: replaces the shim's `_exit` when a guard or trap fires.
 * The replacement must not return (the shim falls back to `_exit(0)`); pass
 * NULL to restore the default. */
void eu4_live_test_set_stop_terminate(void (*terminate)(void));

/* Host-control seam: names the milestone report path before the shim's
 * report state is first needed (the config handoff normally supplies it). */
void eu4_live_test_set_report_path(const char *path);

/* Host-control seam: clears the one-shot stop latch and report state so a
 * control can deliberately exercise each required guard in one process. */
void eu4_live_test_reset_stop_state(void);

#ifdef __cplusplus
}
#endif

#endif  // EU4_METAL_LIVE_H
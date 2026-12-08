#ifndef EU4_METAL_LIVE_ADAPTER_H
#define EU4_METAL_LIVE_ADAPTER_H

/* Exclusive live Metal adapter for E.3a initialization. Pure-C++-compatible for
 * engine reconstruction callers while Objective-C++ owns Metal/CAMetalLayer. */

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __OBJC__
#import <Metal/Metal.h>
#import <QuartzCore/CAMetalLayer.h>
#include "metal/backend.h"
#endif

#include "workload.h"

#ifdef __cplusplus
extern "C" {
#endif

typedef struct Eu4LiveMetalAdapter Eu4LiveMetalAdapter;
typedef struct Eu4MetalResources Eu4MetalResources;

#ifdef __OBJC__
Eu4Status eu4_live_metal_adopt(CAMetalLayer *layer, Eu4LiveMetalAdapter **out,
                               char *reason, size_t reason_size);
#endif

void eu4_live_metal_shutdown(Eu4LiveMetalAdapter **adapter_slot);
Eu4MetalResources *eu4_live_metal_resources(Eu4LiveMetalAdapter *adapter);
bool eu4_live_metal_has_queue(const Eu4LiveMetalAdapter *adapter);
bool eu4_live_metal_create_depth_state(Eu4LiveMetalAdapter *adapter,
                                       const Eu4State *state);
int eu4_live_metal_create_fallback(Eu4LiveMetalAdapter *adapter,
                                   const void *engine_ptr, uint32_t width,
                                   uint32_t height, uint32_t *texture_index,
                                   char *reason, size_t reason_size);
int eu4_live_metal_destroy_fallback(Eu4LiveMetalAdapter *adapter,
                                    const void *engine_ptr, char *reason,
                                    size_t reason_size);
uint32_t eu4_live_metal_lookup_texture(const Eu4LiveMetalAdapter *adapter,
                                       const void *engine_ptr);
uint32_t eu4_live_metal_max_texture(Eu4LiveMetalAdapter *adapter);
int eu4_live_metal_settings_walk(int count, void *settings);

#ifdef EU4_LIVE_TESTING
size_t eu4_live_test_active_adapters(void);
void eu4_live_test_set_fault(int stage);
#endif

#ifdef __cplusplus
}
#endif
#endif

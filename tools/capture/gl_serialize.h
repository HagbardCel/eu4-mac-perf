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

#include <stdint.h>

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

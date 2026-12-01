#ifndef EU4_GL_SERIALIZE_H
#define EU4_GL_SERIALIZE_H

/* Structured serialisation of one observed phase.
 *
 * The observation stores the canonical typed workload once; this file projects
 * it into the retained JSON record. Qualification consumes the established
 * row fields; capture additionally consumes the canonical state, target,
 * texture and descriptor views. Property order is irrelevant.
 */

#import <Foundation/Foundation.h>

#include <stdint.h>

#include "capture/gl_observation.h"

#ifdef __cplusplus
extern "C" {
#endif

NSDictionary *eu4_gl_phase_record(const Eu4GlObservation *observation, int phase,
                                  NSString *label, unsigned transition,
                                  uint32_t index_type, int submitted);
NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation);
NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase);


#ifdef __cplusplus
}
#endif

#endif

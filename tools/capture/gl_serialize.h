#ifndef EU4_GL_SERIALIZE_H
#define EU4_GL_SERIALIZE_H

/* Project observed descriptors. Capture supplies a payload sink and obtains
 * a complete seeded workload. Qualification observes existing attachments
 * and leaves their initialization unspecified. */
#import <Foundation/Foundation.h>

#include "capture/gl_observation.h"

#ifdef __cplusplus
extern "C" {
#endif

NSDictionary *eu4_gl_rendering_record(const Eu4GlObservation *observation, int phase,
                                       NSMutableDictionary *payloads);

NSDictionary *eu4_gl_native_record(const Eu4GlObservation *observation,
                                    int phase);
NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation);
NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase);

#ifdef __cplusplus
}
#endif
#endif

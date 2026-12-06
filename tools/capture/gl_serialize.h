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

NSDictionary *eu4_gl_rendering_record(const Eu4GlObservation *observation, int phase);
NSDictionary *eu4_gl_interface_record(const Eu4GlObservation *observation, bool diagnostic);

NSDictionary *eu4_gl_native_record(const Eu4GlObservation *observation,
                                    int phase);
NSDictionary *eu4_gl_context_record(const Eu4GlObservation *observation);
NSDictionary *eu4_gl_continuity_record(const Eu4GlObservation *observation,
                                       int phase);

#ifdef __cplusplus
}
#endif

#ifdef __cplusplus
struct Eu4GlAcquisition {
    NSMutableArray *resources = [NSMutableArray array];
    NSMutableArray *targets = [NSMutableArray array];
    NSMutableArray *programs = [NSMutableArray array];
    NSMutableArray *textures = [NSMutableArray array];
    NSMutableArray *operations = [NSMutableArray array];
    NSMutableDictionary *payloads = [NSMutableDictionary dictionary];
    NSMutableDictionary *buffers = [NSMutableDictionary dictionary];
    NSMutableDictionary *program_ids = [NSMutableDictionary dictionary];
    NSMutableDictionary *texture_ids = [NSMutableDictionary dictionary];
    NSMutableDictionary *target_ids = [NSMutableDictionary dictionary];
    NSMutableDictionary *generations = [NSMutableDictionary dictionary];
    NSMutableSet *cpu_texture_writes = [NSMutableSet set];
    NSUInteger bytes = 0, byte_limit = 0;
    NSString *projection_error;
    NSMutableDictionary *effective = [NSMutableDictionary dictionary];
    NSString *output;
};

bool eu4_gl_target_texture(void *owner, uint32_t name);
bool eu4_gl_known_attachment(void *owner, const Eu4GlContinuity *witness);
NSString *eu4_gl_append(Eu4GlAcquisition &acquisition, const Eu4GlObservation *observation,
                        NSMutableDictionary *mapping);
NSDictionary *eu4_gl_workload(const Eu4GlAcquisition &acquisition);
#endif
#endif

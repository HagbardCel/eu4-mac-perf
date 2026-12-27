#ifndef EU4_METAL_SHADER_TRANSLATE_H
#define EU4_METAL_SHADER_TRANSLATE_H

/* Native live GLSL 1.20 -> Metal Shading Language translation for the admitted
 * subset. The original stage sources are retained verbatim; glslang preprocesses,
 * validates and compiles the rewritten GLSL 450 to SPIR-V, and SPIRV-Cross emits
 * MSL. Translation refuses constructs outside the established subset. */

#ifdef __cplusplus
extern "C" {
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#include "metal/backend.h"

typedef struct Eu4ShaderAttributeInput {
    char name[EU4_NAME_CAP];
    uint32_t index;
    uint32_t location;
    uint32_t components;
} Eu4ShaderAttributeInput;

typedef struct Eu4TranslatedProgram Eu4TranslatedProgram;

/* Translate one stage pair and derive its executable interface. `flip_v_units`
 * is an optional 16-entry orientation mask indexed by Metal sampler unit. */
Eu4Status eu4_shader_translate_program(
    const uint8_t *vertex, size_t vertex_size,
    const uint8_t *fragment, size_t fragment_size,
    const Eu4ShaderAttributeInput *attributes, size_t attribute_count,
    const uint8_t *flip_v_units,
    Eu4TranslatedProgram **out, char *reason, size_t reason_size);

const Eu4MetalProgram *eu4_translated_program(const Eu4TranslatedProgram *program);
/* True when the translator assigned a free location because the engine binds
 * no record for this declared active attribute. */
bool eu4_translated_program_attribute_unbound(
    const Eu4TranslatedProgram *program, uint32_t location);
void eu4_translated_program_set_identity(Eu4TranslatedProgram *program,
                                         const char *vertex_identity,
                                         const char *fragment_identity);
void eu4_translated_program_free(Eu4TranslatedProgram *program);

#ifdef __cplusplus
}
#endif
#endif

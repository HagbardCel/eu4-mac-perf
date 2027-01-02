#ifndef EU4_SHADOW_CONTRACT_H
#define EU4_SHADOW_CONTRACT_H

/* Backend-neutral shadow outcome shared by the shadow runtime and the
 * capture observer. */
typedef enum {
    EU4_SHADOW_OUTCOME_DISPATCHED = 0,
    EU4_SHADOW_OUTCOME_DISPATCH_FAILED = 1,
    EU4_SHADOW_OUTCOME_NESTED = 2,
    EU4_SHADOW_OUTCOME_UNIMPLEMENTED = 3,
    EU4_SHADOW_OUTCOME_PREPARATION_FAILED = 4,
    EU4_SHADOW_OUTCOME_MISSING_PRODUCER = 5,
} Eu4ShadowOutcome;

/* Replay scenario records. A record is u8 tag, u8 word count, u32 blob index
 * (0xffffffff for none) and the little-endian u64 words. Payloads are stored as
 * chunks, each kept once: 'K' defines the next chunk as u32 size, sha256[32]
 * and the bytes, and 'B' the next blob as u32 size, u32 count and the u32
 * indices of its chunks. */
/* Raise the digit with any change to a record or value layout. */
#define EU4_SCENARIO_MAGIC "EU4SCN2\n"
#define EU4_SCENARIO_FILE "scenario.bin"
#define EU4_SCENARIO_CHUNK_BYTES 4096u
typedef enum {
    EU4_SCENARIO_CHUNK = 'K',
    EU4_SCENARIO_BLOB = 'B',
    EU4_SCENARIO_CALL = 'C',   /* invocation, site, thread, caller, args[6] */
    EU4_SCENARIO_PRE = 'm',    /* address; bytes before the original ran */
    EU4_SCENARIO_POST = 'n',   /* address; bytes after the original ran */
    EU4_SCENARIO_RETURN = 'r', /* value */
    EU4_SCENARIO_VALUE = 'v',  /* kind; bytes observed from the original */
    EU4_SCENARIO_END = 'E',    /* invocation */
} Eu4ScenarioTag;

typedef enum {
    EU4_VALUE_DRAWABLE = 1,    /* Eu4GlDrawableSpec */
    EU4_VALUE_SRGB,            /* u8 GL_FRAMEBUFFER_SRGB */
    EU4_VALUE_ENGINE_STATE,    /* state snapshots filled by engine queries */
    EU4_VALUE_BUFFER,          /* u8 readable, bytes */
    EU4_VALUE_TEXTURE,         /* u8 readable, level description, pixels */
    EU4_VALUE_SCISSOR,         /* int32[4] */
    EU4_VALUE_TARGET,          /* u8 readable, RGBA8 pixels, u32 width, height */
    EU4_VALUE_PRESENT,         /* Eu4ScenarioPresent */
} Eu4ScenarioValue;

typedef struct {
    uint32_t width, height;
    char sha256[64]; /* hex digest of the presented frame */
} Eu4ScenarioPresent;

#endif

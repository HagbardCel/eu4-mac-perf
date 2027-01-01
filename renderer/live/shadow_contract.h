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

#endif

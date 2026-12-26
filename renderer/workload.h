#ifndef EU4_WORKLOAD_H
#define EU4_WORKLOAD_H

/* Typed rendering inputs shared by the OpenGL and Metal backends.
 *
 * The three layers (serialized workload, this typed state, backend-owned
 * resources) and the rule that only this state is authoritative are described
 * in docs/architecture.md. The workload is one ordered composition of drawing
 * operations over persistent resource tables; a workload that draws once is a
 * one-operation workload, not a second representation.
 *
 * The historical single-draw serialized record is normalized by the loader
 * before these descriptors exist. Backends never see the serialized form.
 *
 * Representation, common validity and backend capability are separate:
 *   - this header and eu4_workload_validate() define what can be represented
 *     and what is structurally and semantically valid;
 *   - each backend decides which valid operations it can faithfully execute.
 * A valid operation that a backend cannot execute is EU4_UNSUPPORTED; a
 * malformed or contradictory one is EU4_INVALID_INPUT.
 */

#ifdef __cplusplus
extern "C" {
#endif

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

typedef struct {
    const uint8_t *data;
    size_t size;
} Eu4Bytes;

/* A workload-local buffer resource. Indices into the workload's buffer table
 * are local identities: they are not GL names, Metal handles, engine pointers
 * or persistent global identifiers. */
typedef struct {
    Eu4Bytes bytes;
} Eu4Buffer;

/* The incremental and ordered paths view a buffer table as its current byte
 * extents; a one-member descriptor has the same layout as its payload view. */

#define EU4_NO_BUFFER UINT32_MAX

typedef enum {
    EU4_OK = 0,
    EU4_UNSUPPORTED,
    EU4_INVALID_INPUT,
    EU4_EXECUTION_ERROR
} Eu4Status;

/* Byte order of an uploaded image, independent of the internal GPU format. */
typedef enum {
    EU4_LAYOUT_RGBA8 = 0,
    EU4_LAYOUT_BGRA8,
    EU4_LAYOUT_RGBA16F,
    EU4_LAYOUT_L8
} Eu4Layout;

/* Row origin of an uploaded image. GL images are lower-left. */
typedef enum {
    EU4_ORIGIN_LOWER_LEFT = 0,
    EU4_ORIGIN_TOP_LEFT
} Eu4Origin;

/* How an attachment obtains its contents before the draw. Configuration
 * (dimensions, format, sample count, precision) stays in Eu4Target; this enum
 * distinguishes the initialization and ownership of its contents. */
typedef enum {
    EU4_ATTACHMENT_SEED = 0,   /* explicitly supplied pre-draw image */
    EU4_ATTACHMENT_CLEAR,      /* explicit clear values */
    EU4_ATTACHMENT_EXISTING,   /* contents retained in a backend resource */
    EU4_ATTACHMENT_UNDEFINED   /* uninitialized storage; established before consumption */
} Eu4AttachmentInit;

#define EU4_NAME_CAP 64
#define EU4_HASH_CAP 65

typedef struct {
    uint32_t width;
    uint32_t height;
    uint32_t internal_format;   /* GL internal format of the colour attachment */
    uint32_t samples;           /* normalized: 1 means a single-sample target */
    uint32_t depth_bits;
    uint32_t stencil_bits;
    uint32_t color_bits[4];
    bool srgb;
    /* Texture resource index backing the colour attachment, or negative when
     * the target owns private colour storage. A render-target texture and a
     * sampled texture are then the same native object. */
    int32_t color_texture;
    Eu4AttachmentInit initialization;
    Eu4Layout initial_layout;
    Eu4Origin initial_origin;
    Eu4Bytes initial_color;     /* SEED: required target-sized image */
    bool initial_color_clear_present; /* CLEAR: explicit colour clear values */
    float initial_color_clear[4];
    bool initial_depth_present; /* required for a depth seed or clear */
    float initial_depth;
    bool initial_stencil_present;
    uint8_t initial_stencil;
    /* True when this target represents a presented window drawable whose
     * attachment contents become undefined across an interior frame swap. */
    bool drawable;
} Eu4Target;

typedef struct {
    uint32_t location;
    char name[EU4_NAME_CAP];    /* GL attribute name; empty when unnamed */
    bool enabled;
    bool normalized;
    bool integer;
    uint32_t components;
    uint32_t gl_type;
    int32_t stride;
    int32_t offset;
    uint32_t divisor;
    uint32_t buffer_index;      /* EU4_NO_BUFFER when a disabled attribute reads nothing */
    /* A disabled attribute whose current value the shader consumes. The
       captured generic value is supplied with glVertexAttrib4f; it is not a
       vertex array and carries no stride or offset. */
    bool constant;
    float constant_value[4];
} Eu4Attribute;

/* Scalar family of a uniform payload. The serialized "type": "float" form and
 * the vector representation are the single-column case; matrices carry their
 * explicit row and column dimensions. */
typedef enum {
    EU4_UNIFORM_FLOAT = 0,
    EU4_UNIFORM_INT,
    EU4_UNIFORM_UINT,
    EU4_UNIFORM_BOOL
} Eu4UniformScalar;

typedef struct {
    char name[EU4_NAME_CAP];
    Eu4UniformScalar scalar;
    uint32_t rows;              /* 1..4; vector width, or matrix rows */
    uint32_t columns;           /* 1 for scalars and vectors */
    uint32_t elements;
    Eu4Bytes data;
} Eu4Uniform;

#define EU4_MAX_CUBE_FACES 6

typedef struct {
    int32_t level;              /* signed GL mip-level domain */
    uint32_t width;
    uint32_t height;
    uint32_t internal_format;
    Eu4Layout layout;           /* byte order of uncompressed uploaded rows */
    bool compressed;
    uint32_t row_stride;
    Eu4Bytes data;              /* 2D payload; the texture target selects it */
    Eu4Bytes faces[EU4_MAX_CUBE_FACES]; /* cube payload, one entry per face */
} Eu4TextureLevel;

typedef struct {
    uint32_t min_filter;
    uint32_t mag_filter;
    uint32_t wrap_s;
    uint32_t wrap_t;
    uint32_t wrap_r;
    float min_lod;
    float max_lod;
    float lod_bias;
    uint32_t compare_mode;
    uint32_t compare_func;
    float anisotropy;
    bool gl_sampler_captured;   /* the GL-only sampler extras were captured */
} Eu4SamplerState;

/* The image resource. Base/max level are texture-object state. */
typedef struct {
    uint32_t target;            /* GL texture target; GL_TEXTURE_2D */
    int32_t base_level;
    int32_t max_level;
    Eu4TextureLevel *levels;
    size_t level_count;
} Eu4Texture;

/* One resource and its effective sampling state bound to a unit. Distinct
 * records in the frozen serialized format allocate distinct resources. */
typedef struct {
    uint32_t unit;
    uint32_t texture_index;
    Eu4SamplerState sampler;
} Eu4TextureBinding;

/* Associates a shader-visible sampler name with a bound texture unit. */
typedef struct {
    char name[EU4_NAME_CAP];
    uint32_t unit;
} Eu4SamplerBinding;

enum {
    EU4_STAGE_VERTEX = 1u,
    EU4_STAGE_FRAGMENT = 2u
};

/* One captured constant-block binding. `stages == 0` records imported evidence
 * that did not observe the stage scope; a generic backend must not interpret it
 * as an arbitrary stage selection. Complete captures identify their stages. */
typedef struct {
    Eu4Bytes data;
    uint32_t binding;
    uint32_t consumed_bytes;
    uint32_t stages;
} Eu4ConstantBinding;

typedef struct {
    Eu4Bytes vertex;                    /* original GLSL sources */
    Eu4Bytes fragment;
    char vertex_identity[EU4_HASH_CAP]; /* sha256 of `vertex` */
    char fragment_identity[EU4_HASH_CAP];
    Eu4ConstantBinding *constants;
    size_t constant_count;
} Eu4Program;

typedef struct {
    bool blend;
    uint32_t blend_src_rgb;
    uint32_t blend_dst_rgb;
    uint32_t blend_src_alpha;
    uint32_t blend_dst_alpha;
    uint32_t blend_eq_rgb;
    uint32_t blend_eq_alpha;
    uint8_t color_mask[4];
    bool depth_test;
    uint32_t depth_func;
    bool depth_write;
    float depth_range[2];
    bool stencil_test;
    uint32_t stencil_func;
    int32_t stencil_ref;
    uint32_t stencil_value_mask;
    uint32_t stencil_fail;
    uint32_t stencil_zfail;
    uint32_t stencil_zpass;
    uint32_t stencil_write_mask;
    bool cull;
    /* Set only for a pinned workload whose capture recorded culling as enabled
       but never recorded its mode, and for which a qualified reference
       established that rendering with culling disabled reproduces the captured
       image exactly. The original mode stays unknown: this is a scoped
       observation about one workload, not recovered state, and it establishes
       nothing about changed geometry or state. A backend that implements no
       culling must refuse an enabled cull state unless this is set. */
    bool cull_effect_unobserved;
    uint32_t cull_mode;
    uint32_t front_face;
    uint32_t polygon_mode_front;
    uint32_t polygon_mode_back;
    bool polygon_offset_fill;
    float polygon_offset_factor;
    float polygon_offset_units;
    bool alpha_test;
    uint32_t alpha_func;
    float alpha_ref;
    bool scissor;
    int32_t scissor_box[4];
    int32_t viewport[4];
    bool dither;
    bool multisample;
    bool framebuffer_srgb;
    bool logic_op;
    uint32_t logic_mode;
    bool gl_captured;           /* the GL-only render-state extras were captured */
} Eu4State;

typedef struct {
    uint32_t mode;
    int32_t first;
    uint32_t count;
    bool indexed;
    uint32_t index_type;        /* GL index enum; 0 for a non-indexed draw */
    uint32_t index_buffer;      /* EU4_NO_BUFFER for a non-indexed draw */
    uint32_t index_offset;      /* first index byte within the index resource */
    int32_t base_vertex;        /* added to each decoded index */
    uint32_t instance_count;
} Eu4Draw;

/* Ordered execution: the minimal composition of the single-draw descriptors.
 * Resource identities stay workload-local table indices; operations reference
 * them by index and never by native name. */

#define EU4_NO_TARGET UINT32_MAX
#define EU4_NO_PROGRAM UINT32_MAX
#define EU4_NO_TEXTURE_INDEX UINT32_MAX

enum {
    EU4_CLEAR_COLOR = 0x4000u,   /* GL_COLOR_BUFFER_BIT */
    EU4_CLEAR_DEPTH = 0x0100u,   /* GL_DEPTH_BUFFER_BIT */
    EU4_CLEAR_STENCIL = 0x0400u  /* GL_STENCIL_BUFFER_BIT */
};

typedef enum {
    EU4_OP_DRAW = 0,
    EU4_OP_CLEAR,
    EU4_OP_BUFFER_UPDATE,
    EU4_OP_BUFFER_DESTROY,
    EU4_OP_BUFFER_RECREATE,
    EU4_OP_TEXTURE_UPDATE,
    EU4_OP_TEXTURE_DESTROY,
    EU4_OP_TEXTURE_RECREATE,
    EU4_OP_FRAME,
    EU4_OP_TRANSFER
} Eu4OperationKind;

/* One draw with its complete applicable per-draw state. The program, target
 * and texture resources it references are shared table entries; the arrays
 * are borrowed views owned by the loader or by a live producer. */
typedef struct {
    uint32_t target;            /* target table index */
    uint32_t program;           /* program table index */
    Eu4Draw draw;
    Eu4State state;
    Eu4Attribute *attributes;
    size_t attribute_count;
    Eu4Uniform *uniforms;
    size_t uniform_count;
    Eu4SamplerBinding *samplers;
    size_t sampler_count;
    Eu4TextureBinding *texture_bindings;
    size_t texture_binding_count;
} Eu4DrawOperation;

/* A recorded clear with the raster state it executed under. Its own state is
 * the clear's applicable mask, scissor and sRGB conversion state. */
typedef struct {
    uint32_t target;
    uint32_t mask;
    float color[4];
    double depth;
    int32_t stencil;
    Eu4State state;
} Eu4Clear;

typedef struct {
    uint32_t buffer;
    size_t offset;
    Eu4Bytes data;
} Eu4BufferUpdate;

/* A whole-level update of an uncompressed 2D texture resource. The payload is
 * the declared level's tight rows; identity is the texture table index. */
typedef struct {
    uint32_t texture;
    int32_t level;
    Eu4Bytes data;
} Eu4TextureUpdate;

typedef struct {
    uint32_t buffer;
} Eu4BufferDestroy;

typedef struct {
    uint32_t texture;
} Eu4TextureDestroy;

typedef struct {
    uint32_t texture;
    Eu4Bytes data;
} Eu4TextureRecreate;

typedef struct {
    uint32_t buffer;
    Eu4Bytes data;
} Eu4BufferRecreate;

/* Canonical framebuffer transfer or multisample resolve. Copies from
 * `source_target` to either `destination_target` (glBlitFramebuffer) or a 2D
 * `destination_texture` mip level (glCopyTexSubImage2D). Source contents must
 * come from preceding operations, never from captured texture uploads. */
typedef struct {
    uint32_t source_target;
    bool dst_is_texture;
    uint32_t destination_target;
    uint32_t destination_texture;
    int32_t destination_level;
    int32_t src_rect[4];        /* x0, y0, x1, y1 in lower-left coordinates */
    int32_t dst_rect[4];        /* x0, y0, x1, y1 in lower-left coordinates */
    uint32_t mask;              /* EU4_CLEAR_COLOR/DEPTH/STENCIL bitmask */
    uint32_t filter;            /* GL_NEAREST (0x2600) or GL_LINEAR (0x2601) */
    bool scissor;
    int32_t scissor_box[4];
    bool framebuffer_srgb;
} Eu4Transfer;

typedef struct {
    Eu4OperationKind kind;
    union {
        Eu4DrawOperation draw;
        Eu4Clear clear;
        Eu4BufferUpdate buffer_update;
        Eu4BufferDestroy buffer_destroy;
        Eu4BufferRecreate buffer_recreate;
        Eu4TextureUpdate texture_update;
        Eu4TextureDestroy texture_destroy;
        Eu4TextureRecreate texture_recreate;
        Eu4Transfer transfer;
    } value;
} Eu4Operation;

typedef struct {
    Eu4Buffer *buffers;
    size_t buffer_count;
    Eu4Texture *textures;
    size_t texture_count;
    Eu4Target *targets;
    size_t target_count;
    Eu4Program *programs;
    size_t program_count;
    Eu4Operation *operations;
    size_t operation_count;
    uint32_t output_target;     /* target read back by the adapter */
    void *owner;                /* loader-owned backing store; see eu4_workload_release */
} Eu4Workload;

/* The attachment the adapter reads back, or NULL when the output identity is
 * outside the target table. */
static inline const Eu4Target *eu4_workload_output(const Eu4Workload *workload) {
    if (workload == NULL || workload->output_target >= workload->target_count) {
        return NULL;
    }
    return &workload->targets[workload->output_target];
}

/* Fill the program's shader identity fields from its source bytes, using the
 * one SHA-256 implementation. The loader uses it, and a native producer must
 * call it before a workload is admitted so that backend shader selection never
 * hashes sources per draw. */
void eu4_workload_set_shader_identities(Eu4Program *program);

/* The canonical GLSL name of one captured uniform. The admitted captured forms
 * are one identifier and, for a one-dimensional array, its terminal "[0]"
 * alias; `base` receives the identifier without that alias. Nonzero indices,
 * members, malformed brackets and other names are not complete-array bindings.
 * Both backends resolve a workload binding through this one primitive. */
bool eu4_canonical_uniform_name(const char *name, char base[EU4_NAME_CAP]);

/* Exact canonical name, or a complete array's terminal "[0]" alias; malformed
 * names and scalar aliases never match. */
bool eu4_uniform_name_matches(const char *captured, const char *canonical,
                              bool array);

/* Load and validate one serialized workload from `input_dir`.
 *
 * The loader owns every byte it returns: `workload->owner` retains the
 * backing blobs and `eu4_workload_release` frees all of it. Blobs are read
 * once, verified against their declared size and sha256, and borrowed by the
 * descriptor arrays. A failed load returns a released, zeroed workload.
 *
 * A workload constructed directly from engine state belongs to its producer:
 * `eu4_workload_release` only frees loader-owned storage, so the producer keeps
 * the descriptor arrays, programs and targets it supplied alive for the whole
 * execution and frees them itself. Payloads supplied only to a dynamic
 * incremental upload (a later create/update) are consumed by that call; the
 * backend owns the descriptor metadata and effective index bytes it needs.
 */
Eu4Status eu4_workload_load(const char *input_dir, Eu4Workload *workload,
                            char *reason, size_t reason_size);

/* Cross-field invariants of the represented typed workload, independent of how
 * it was obtained: resource references, buffer extents, draw ranges, bindings,
 * attachment initialization and payload extents. This is the authority for
 * what the contract represents and for what is valid. It does not decide what a
 * particular backend can execute.
 *
 * Returns EU4_UNSUPPORTED only where a resource representation's byte layout
 * cannot be established well enough to validate it safely. */
Eu4Status eu4_workload_validate(const Eu4Workload *workload, char *reason,
                                size_t reason_size);

/* Read `target` after `operation`, or at presentation before drawable reuse
 * when `operation` is a frame boundary. */
typedef enum {
    EU4_OBSERVE_TARGET = 0, EU4_OBSERVE_TEXTURE, EU4_OBSERVE_DESTINATION
} Eu4ObservationKind;

typedef struct {
    uint32_t operation;
    uint32_t target; /* resource index in the selected table */
    Eu4ObservationKind kind;
    int32_t level;
} Eu4Observation;

typedef struct {
    uint32_t width, height;
    int32_t target_backing; /* target index, or -1 for standalone storage */
} Eu4ObservationExtent;

/* Canonicalize a logical transfer destination to its resource identity. */
bool eu4_observation_resource(const Eu4Workload *workload, Eu4Observation *request,
                              Eu4ObservationExtent *extent);

typedef struct {
    const Eu4Observation *items;
    size_t count;
    bool bounded;               /* prefix evidence has no implicit final output */
} Eu4ObservationSchedule;

/* Validate the ordered resource observations and their contents at each
 * boundary. A bounded replay can end before the declared output is defined. */
Eu4Status eu4_workload_check_observations(
    const Eu4Workload *workload, const Eu4ObservationSchedule *schedule,
    char *reason, size_t reason_size);

/* Admit an incremental seed: valid admitted programs, targets and target-owned
 * storage only, with no future operations and no borrowed initial buffer or
 * sampled-texture payloads. An empty seed has no targets or programs and
 * uses UINT32_MAX as its output target. */
Eu4Status eu4_workload_admit_seed(const Eu4Workload *workload, char *reason,
                                  size_t reason_size);

/* Dynamic target creation alone admits undefined initial contents. */
Eu4Status eu4_workload_admit_target(const Eu4Target *target, bool incremental,
                                    char *reason, size_t reason_size);
Eu4Status eu4_workload_admit_program(const Eu4Program *program, char *reason,
                                     size_t reason_size);

/* Admit one draw against the supplied effective buffer views and resource
 * tables. The offline validator uses the complete workload; an incremental
 * execution supplies its current runtime descriptors, so the same checks apply
 * without revalidating accumulated history. */
/* The current admission state for one operation sequence. The ordered path
 * supplies its temporal views; an incremental path supplies its live runtime
 * descriptors. Both use the same per-operation admission. */
/* The one liveness element type shared by the admission state and the backend
 * tables; the values are exactly 0 (retired) and 1 (alive). */
typedef uint8_t Eu4Liveness;

typedef struct {
    const Eu4Buffer *buffers;     /* current buffer descriptors */
    const Eu4Liveness *buffer_alive;
    const Eu4Texture *textures;   /* current texture descriptors */
    const Eu4Liveness *texture_alive;
    size_t buffer_count;
    size_t texture_count;
    bool allow_recreation;        /* ordered temporal slots only */
    bool require_cpu_storage;     /* ordered declared payloads only */
    const Eu4Liveness *program_alive; /* NULL when programs cannot retire */
    const Eu4Liveness *target_alive;  /* NULL when targets cannot retire */
} Eu4AdmissionState;

/* Admit one operation against the applicable current resources. The draw is
 * fully admitted (descriptor, references, liveness, feedback); the remaining
 * kinds are checked for references, liveness, extents, payloads, texture
 * storage and supported destruction. */
/* Admit a created sampled texture for the supported incremental domain:
 * single-level uncompressed 2-D storage with a valid, fully backed level
 * descriptor. Native allocation must not begin otherwise. */
Eu4Status eu4_workload_admit_texture(const Eu4Texture *texture, char *reason,
                                     size_t reason_size);

Eu4Status eu4_workload_admit_operation(const Eu4Workload *workload,
                                       const Eu4AdmissionState *state,
                                       const Eu4Operation *operation,
                                       size_t ordinal,
                                       const uint8_t *index_bytes,
                                       size_t index_size, char *reason,
                                       size_t reason_size);

/* Release loader-owned storage. A workload built directly by a producer has no
 * loader owner, so this returns immediately and the producer remains
 * responsible for its descriptor arrays and byte views. */
void eu4_workload_release(Eu4Workload *workload);

#ifdef __cplusplus
}
#endif
#endif

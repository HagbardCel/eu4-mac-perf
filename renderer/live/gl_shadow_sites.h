#ifndef EU4_GL_SHADOW_SITES_H
#define EU4_GL_SHADOW_SITES_H

#include "live/gl_live_sites.h"

enum ShadowSite : int {
#define EU4_GL_SITE_ENUM(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    SITE_##id,
    EU4_GL_LIVE_SITES(EU4_GL_SITE_ENUM)
#undef EU4_GL_SITE_ENUM
#define EU4_GL_BOUNDARY_ENUM(sel, id, entry, hook, sym, pre, sfn, params, args, spans, witness) \
    SITE_##id,
    EU4_GL_SHADOW_BOUNDARY_SITES(EU4_GL_BOUNDARY_ENUM)
#undef EU4_GL_BOUNDARY_ENUM
    SITE_COUNT
};

#endif

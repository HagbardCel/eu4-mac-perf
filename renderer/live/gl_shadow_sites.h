#ifndef EU4_GL_SHADOW_SITES_H
#define EU4_GL_SHADOW_SITES_H

#include "live/gl_live_sites.h"

enum ShadowSite : int {
#define EU4_GL_SITE_ENUM(sel, id, ...) SITE_##id,
    EU4_GL_LIVE_SITES(EU4_GL_SITE_ENUM)
    EU4_GL_OPTIONAL_SITES(EU4_GL_SITE_ENUM)
    EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_SITE_ENUM)
#undef EU4_GL_SITE_ENUM
    SITE_COUNT
};

// Replacement and shadow entry declarations generated from the site rows.
#define EU4_GL_DECLARE_SITE(sel, id, entry, hook, sym, pro, spro, ret, fn, sfn, params, args) \
    extern "C" ret fn params; \
    extern "C" ret sfn params;
EU4_GL_LIVE_SITES(EU4_GL_DECLARE_SITE)
#undef EU4_GL_DECLARE_SITE
#define EU4_GL_DECLARE_OPTIONAL(sel, id, entry, hook, sym, pro, spro, fn, sfn, params, ...) \
    extern "C" void sfn params;
EU4_GL_OPTIONAL_SITES(EU4_GL_DECLARE_OPTIONAL)
#undef EU4_GL_DECLARE_OPTIONAL
#define EU4_GL_DECLARE_UNCERTAIN(sel, id, entry, hook, sym, pro, sfn) \
    extern "C" void sfn(void);
EU4_GL_SHADOW_UNCERTAIN_SITES(EU4_GL_DECLARE_UNCERTAIN)
#undef EU4_GL_DECLARE_UNCERTAIN

#endif

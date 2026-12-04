/* Operator-side window placement and foreground observation.
 *
 * Read-only. The probe lists on-screen windows owned by one process and the
 * frontmost application. It changes no setting and issues no input event. */
#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>

#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static void append_escaped(FILE *out, NSString *value) {
    const char *text = (value ?: @"").UTF8String;
    fputc('"', out);
    for (const char *cursor = text; cursor && *cursor; cursor++) {
        unsigned char c = (unsigned char)*cursor;
        if (c == '"' || c == '\\') { fputc('\\', out); fputc(c, out); }
        else if (c < 0x20) { fprintf(out, "\\u%04x", c); }
        else fputc(c, out);
    }
    fputc('"', out);
}

static BOOL parse_rect(const char *text, double *a, double *b) {
    return text != NULL && sscanf(text, "%lf,%lf", a, b) == 2;
}

static BOOL parse_size(const char *text, double *a, double *b) {
    return text != NULL && sscanf(text, "%lfx%lf", a, b) == 2;
}

int main(int argc, char **argv) {
    @autoreleasepool {
        int pid = -1;
        double wx = 0, wy = 0, ww = 0, wh = 0;
        double dx = 0, dy = 0, dw = 0, dh = 0;
        BOOL have_window = NO, have_display = NO;
        for (int index = 1; index < argc; index++) {
            if (strcmp(argv[index], "--pid") == 0 && index + 1 < argc) {
                pid = atoi(argv[++index]);
            } else if (strcmp(argv[index], "--window-pos") == 0 && index + 1 < argc) {
                have_window = parse_rect(argv[++index], &wx, &wy);
            } else if (strcmp(argv[index], "--window-size") == 0 && index + 1 < argc) {
                have_window = have_window && parse_size(argv[++index], &ww, &wh);
            } else if (strcmp(argv[index], "--display-origin") == 0 && index + 1 < argc) {
                have_display = parse_rect(argv[++index], &dx, &dy);
            } else if (strcmp(argv[index], "--display-size") == 0 && index + 1 < argc) {
                have_display = have_display && parse_size(argv[++index], &dw, &dh);
            } else {
                fprintf(stderr, "usage: %s --pid <pid> --window-pos x,y "
                        "--window-size wxh --display-origin x,y --display-size wxh\n",
                        argv[0]);
                return 2;
            }
        }
        if (pid <= 0 || !have_window || !have_display) {
            fprintf(stderr, "window probe: incomplete arguments\n");
            return 2;
        }
        CFArrayRef list = CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
            kCGNullWindowID);
        NSArray *windows = CFBridgingRelease(list);
        NSWorkspace *workspace = NSWorkspace.sharedWorkspace;
        NSRunningApplication *frontmost = workspace.frontmostApplication;
        printf("{\"pid\":%d,\"frontmost_pid\":%ld,\"frontmost_name\":",
               pid, (long)(frontmost ? frontmost.processIdentifier : -1));
        append_escaped(stdout, frontmost.localizedName);
        printf(",\"windows\":[");
        BOOL first = YES;
        int matched = 0;
        BOOL on_display = NO;
        for (NSDictionary *window in windows) {
            NSNumber *owner = window[(id)kCGWindowOwnerPID];
            if (owner == nil || owner.intValue != pid) continue;
            NSDictionary *bounds = window[(id)kCGWindowBounds];
            double x = 0, y = 0, width = 0, height = 0;
            if (bounds != nil) {
                x = [bounds[@"X"] doubleValue];
                y = [bounds[@"Y"] doubleValue];
                width = [bounds[@"Width"] doubleValue];
                height = [bounds[@"Height"] doubleValue];
            }
            BOOL onscreen = [window[(id)kCGWindowIsOnscreen] boolValue];
            BOOL inside = onscreen && x >= dx && y >= dy &&
                          x < dx + dw && y < dy + dh;
            if (inside) on_display = YES;
            if (!first) fputc(',', stdout);
            first = NO;
            matched++;
            printf("{\"name\":");
            append_escaped(stdout, window[(id)kCGWindowName]);
            printf(",\"owner_pid\":%d,\"onscreen\":%s,\"on_display\":%s,"
                   "\"bounds\":[%.0f,%.0f,%.0f,%.0f],\"layer\":%ld}",
                   pid, onscreen ? "true" : "false",
                   inside ? "true" : "false", x, y, width, height,
                   (long)[window[(id)kCGWindowLayer] integerValue]);
        }
        printf("],\"window_count\":%d,\"on_display\":%s,\"frontmost_is_target\":%s,"
               "\"expected\":[%.0f,%.0f,%.0f,%.0f],\"display\":[%.0f,%.0f,%.0f,%.0f]}\n",
               matched, on_display ? "true" : "false",
               (frontmost && frontmost.processIdentifier == pid) ? "true" : "false",
               wx, wy, ww, wh, dx, dy, dw, dh);
    }
    return 0;
}

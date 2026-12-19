/* Read-only window and display observation for original-process sessions.
 *
 * Reports the actual qualified display, the game's visible application windows
 * and the frontmost application. It changes no setting and injects no input.
 * The admission checks are reported, not enforced by moving anything; the
 * original-process owner refuses an observation whose checks do not hold. */

#import <AppKit/AppKit.h>
#import <Foundation/Foundation.h>
#import <CoreGraphics/CoreGraphics.h>

#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

static BOOL parse_rect(const char *text, double *a, double *b) {
    return text != NULL && sscanf(text, "%lf,%lf", a, b) == 2;
}

static BOOL parse_size(const char *text, double *a, double *b) {
    return text != NULL && sscanf(text, "%lfx%lf", a, b) == 2;
}

static NSDictionary *window_record(NSDictionary *window) {
    NSDictionary *bounds = window[(id)kCGWindowBounds];
    NSMutableDictionary *record = [NSMutableDictionary dictionary];
    record[@"window_id"] = window[(id)kCGWindowNumber] ?: [NSNull null];
    record[@"owner_pid"] = window[(id)kCGWindowOwnerPID] ?: [NSNull null];
    record[@"name"] = window[(id)kCGWindowName] ?: [NSNull null];
    record[@"onscreen"] = window[(id)kCGWindowIsOnscreen] ?: @NO;
    record[@"layer"] = window[(id)kCGWindowLayer] ?: @0;
    record[@"alpha"] = window[(id)kCGWindowAlpha] ?: @1.0;
    if ([bounds isKindOfClass:[NSDictionary class]]) {
        record[@"bounds"] = @[bounds[@"X"] ?: @0, bounds[@"Y"] ?: @0,
                              bounds[@"Width"] ?: @0, bounds[@"Height"] ?: @0];
    } else {
        record[@"bounds"] = @[@0, @0, @0, @0];
    }
    return record;
}

static BOOL display_valid(CGDirectDisplayID display_id) {
    return CGDisplayIsActive(display_id) &&
           CGDisplayIsOnline(display_id) &&
           !CGDisplayIsAsleep(display_id) &&
           !CGDisplayIsMain(display_id);
}

static NSDictionary *display_record(CGDirectDisplayID display_id) {
    CGRect bounds = CGDisplayBounds(display_id);
    CGDisplayModeRef mode = CGDisplayCopyDisplayMode(display_id);
    size_t pixel_width = 0, pixel_height = 0, point_width = 0, point_height = 0;
    if (mode != NULL) {
        pixel_width = CGDisplayModeGetPixelWidth(mode);
        pixel_height = CGDisplayModeGetPixelHeight(mode);
        point_width = CGDisplayModeGetWidth(mode);
        point_height = CGDisplayModeGetHeight(mode);
        CGDisplayModeRelease(mode);
    }
    return @{
        @"display_id": @(display_id),
        @"main_display_id": @(CGMainDisplayID()),
        @"main": @(CGDisplayIsMain(display_id) != 0),
        @"origin_x": @(bounds.origin.x), @"origin_y": @(bounds.origin.y),
        @"width": @(bounds.size.width), @"height": @(bounds.size.height),
        @"pixel_width": @(pixel_width), @"pixel_height": @(pixel_height),
        @"mode_width": @(point_width), @"mode_height": @(point_height),
        @"hidpi": @(pixel_width != 0 && point_width != 0 && pixel_width != point_width),
        @"valid": @(display_valid(display_id)),
    };
}

static int emit_display(CGDirectDisplayID display_id) {
    @autoreleasepool {
        NSDictionary *record = display_record(display_id);
        NSData *data = [NSJSONSerialization dataWithJSONObject:record
                                                       options:0 error:nil];
        if (data == nil || fwrite(data.bytes, 1, data.length, stdout) != data.length ||
            fputc('\n', stdout) == EOF) return 3;
        return 0;
    }
}

int main(int argc, char **argv) {
    if (argc == 3 && strcmp(argv[1], "display") == 0) {
        char *end = NULL;
        unsigned long parsed = strtoul(argv[2], &end, 10);
        if (end == argv[2] || *end != '\0' || parsed == 0 || parsed > UINT32_MAX) return 2;
        return emit_display((CGDirectDisplayID)parsed);
    }
    @autoreleasepool {
        int pid = -1;
        double wx = 0, wy = 0, ww = 0, wh = 0;
        double dx = 0, dy = 0, dw = 0, dh = 0;
        CGDirectDisplayID display_id = kCGNullDirectDisplay, main_display_id = kCGNullDirectDisplay;
        long expected_pixel_width = -1, expected_pixel_height = -1;
        BOOL have_window = NO, have_display = NO, have_origin = NO, have_size = NO,
             have_main = NO, have_pixel = NO;
        for (int index = 1; index < argc; index++) {
            if (strcmp(argv[index], "--pid") == 0 && index + 1 < argc) {
                pid = atoi(argv[++index]);
            } else if (strcmp(argv[index], "--window-pos") == 0 && index + 1 < argc) {
                have_origin = parse_rect(argv[++index], &wx, &wy);
            } else if (strcmp(argv[index], "--window-size") == 0 && index + 1 < argc) {
                have_size = parse_size(argv[++index], &ww, &wh);
            } else if (strcmp(argv[index], "--display-id") == 0 && index + 1 < argc) {
                display_id = (CGDirectDisplayID)strtoul(argv[++index], NULL, 0);
            } else if (strcmp(argv[index], "--display-origin") == 0 && index + 1 < argc) {
                have_display = parse_rect(argv[++index], &dx, &dy);
            } else if (strcmp(argv[index], "--display-size") == 0 && index + 1 < argc) {
                have_display = have_display && parse_size(argv[++index], &dw, &dh);
            } else if (strcmp(argv[index], "--main-display-id") == 0 && index + 1 < argc) {
                main_display_id = (CGDirectDisplayID)strtoul(argv[++index], NULL, 0);
                have_main = main_display_id != kCGNullDirectDisplay;
            } else if (strcmp(argv[index], "--display-pixel-width") == 0 && index + 1 < argc) {
                expected_pixel_width = strtol(argv[++index], NULL, 0);
            } else if (strcmp(argv[index], "--display-pixel-height") == 0 && index + 1 < argc) {
                expected_pixel_height = strtol(argv[++index], NULL, 0);
                have_pixel = expected_pixel_width > 0 && expected_pixel_height > 0;
            } else {
                fprintf(stderr, "usage: %s --pid <pid> --window-pos x,y "
                        "--window-size wxh --display-id <id> --display-origin x,y "
                        "--display-size wxh\n", argv[0]);
                return 2;
            }
        }
        have_window = have_origin && have_size;
        if (pid <= 0 || !have_window || !have_display ||
            display_id == kCGNullDirectDisplay) {
            fprintf(stderr, "window probe: incomplete arguments\n");
            return 2;
        }
        CGRect actual = CGDisplayBounds(display_id);
        BOOL valid_display = display_valid(display_id);
        BOOL display_matches = fabs(actual.origin.x - dx) < 0.5 &&
                               fabs(actual.origin.y - dy) < 0.5 &&
                               fabs(actual.size.width - dw) < 0.5 &&
                               fabs(actual.size.height - dh) < 0.5;
        NSMutableDictionary *observed_display =
            [display_record(display_id) mutableCopy];
        BOOL primary_ok = !have_main ||
            (CGMainDisplayID() == main_display_id &&
             CGDisplayIsMain(main_display_id) != 0);
        BOOL mode_ok = have_pixel
            ? (![observed_display[@"hidpi"] boolValue] &&
               [observed_display[@"pixel_width"] longValue] == expected_pixel_width &&
               [observed_display[@"pixel_height"] longValue] == expected_pixel_height &&
               fabs([observed_display[@"mode_width"] doubleValue] - dw) < 0.5 &&
               fabs([observed_display[@"mode_height"] doubleValue] - dh) < 0.5)
            : expected_pixel_width < 0 && expected_pixel_height < 0;
        BOOL continuity = primary_ok && mode_ok && valid_display && display_matches;
        [observed_display addEntriesFromDictionary:@{
            @"origin": @[@(actual.origin.x), @(actual.origin.y)],
            @"size": @[@(actual.size.width), @(actual.size.height)],
            @"declared_origin": @[@(dx), @(dy)],
            @"declared_size": @[@(dw), @(dh)],
            @"valid": @(valid_display),
            @"matches": @(display_matches),
        }];
        NSArray *windows = CFBridgingRelease(CGWindowListCopyWindowInfo(
            kCGWindowListOptionOnScreenOnly | kCGWindowListExcludeDesktopElements,
            kCGNullWindowID));
        NSRunningApplication *frontmost = NSWorkspace.sharedWorkspace.frontmostApplication;
        NSMutableArray *game_windows = [NSMutableArray array];
        NSMutableArray *conflicting = [NSMutableArray array];
        NSMutableArray *app_windows = [NSMutableArray array];
        NSUInteger all_layer_count = 0;
        for (NSDictionary *window in windows) {
            NSNumber *owner = window[(id)kCGWindowOwnerPID];
            NSNumber *layer = window[(id)kCGWindowLayer];
            BOOL is_target = owner != nil && owner.intValue == pid;
            BOOL is_layer0 = layer != nil && layer.intValue == 0;
            if (!is_layer0 && !is_target) continue;
            NSDictionary *record = window_record(window);
            if (![record[@"onscreen"] boolValue]) continue;
            if (is_layer0) [app_windows addObject:record];
            if (!is_target) continue;
            all_layer_count++;
            [is_layer0 ? game_windows : conflicting addObject:record];
        }
        for (NSUInteger index = 1; index < game_windows.count; index++) {
            [conflicting addObject:game_windows[index]];
        }
        NSDictionary *primary = game_windows.count == 1 ? game_windows[0] : nil;
        BOOL on_display = NO, contained = NO, geometry = NO;
        if (primary != nil) {
            NSArray *bounds = primary[@"bounds"];
            double x = [bounds[0] doubleValue], y = [bounds[1] doubleValue];
            double width = [bounds[2] doubleValue], height = [bounds[3] doubleValue];
            on_display = x >= actual.origin.x && y >= actual.origin.y &&
                         x + width <= actual.origin.x + actual.size.width &&
                         y + height <= actual.origin.y + actual.size.height;
            contained = x >= dx && y >= dy && x + width <= dx + dw &&
                        y + height <= dy + dh;
            /* The frame includes the title bar; the caller declares the content
               geometry. The documented allowance is a calibration knob. */
            geometry = fabs(x - wx) <= 2.0 && fabs(y - wy) <= 2.0 &&
                       fabs(width - ww) <= 2.0 && height >= wh - 2.0 &&
                       height <= wh + 64.0 &&
                       x <= wx + 2.0 && y <= wy + 2.0 &&
                       x + width >= wx + ww - 2.0 && y + height >= wy + wh - 2.0;
        }
        /* Unavailable foreground information is not verified isolation. */
        BOOL foreground = frontmost != nil &&
                          frontmost.processIdentifier != pid;
        BOOL one_window = game_windows.count == 1;
        BOOL ok = valid_display && display_matches && continuity && one_window &&
                  on_display && contained && geometry && foreground;
        NSDictionary *result = @{
            @"pid": @(pid),
            @"display_id": @(display_id),
            @"display": observed_display,
            @"expected": @{@"origin": @[@(wx), @(wy)],
                           @"size": @[@(ww), @(wh)],
                           @"title_bar_allowance": @64},
            @"windows": game_windows,
            @"window_count": @(game_windows.count),
            @"all_layer_window_count": @(all_layer_count),
            @"game_window": primary ?: [NSNull null],
            @"conflicting_windows": conflicting,
            @"app_windows": app_windows,
            @"on_display": @(on_display),
            @"contained": @(contained),
            @"geometry": @(geometry),
            @"frontmost_pid": frontmost ? @(frontmost.processIdentifier) : @(-1),
            @"frontmost_name": frontmost.localizedName ?: [NSNull null],
            @"frontmost_is_target": @(frontmost != nil &&
                                      frontmost.processIdentifier == pid),
            @"checks": @{@"display": @(valid_display && display_matches && continuity),
                         @"one_window": @(one_window),
                         @"containment": @(on_display && contained),
                         @"geometry": @(geometry),
                         @"foreground": @(foreground)},
            @"ok": @(ok),
        };
        NSError *error = nil;
        NSData *data = [NSJSONSerialization dataWithJSONObject:result
                                                       options:0
                                                         error:&error];
        if (data == nil) {
            fprintf(stderr, "window probe: %s\n",
                    error.localizedDescription.UTF8String);
            return 3;
        }
        fwrite(data.bytes, 1, data.length, stdout);
        fputc('\n', stdout);
    }
    return 0;
}

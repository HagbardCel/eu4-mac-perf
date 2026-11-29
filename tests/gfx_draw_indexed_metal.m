// Offscreen Metal render used by the maintained _GfxDrawIndexed adapter host.
// Extracted from the retired isolated-draw prototype; only the
// eu4_metal_draw_render entry point exercised by gfx_draw_indexed_host.c is kept.
#define GL_SILENCE_DEPRECATION 1
#import <Metal/Metal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

enum { kMaxDim = 512 };

static MTLWinding winding_for_front(int front_ccw) {
    return front_ccw ? MTLWindingCounterClockwise : MTLWindingClockwise;
}

static NSString *read_source(const char *path) {
    return [NSString stringWithContentsOfFile:@(path) encoding:NSUTF8StringEncoding error:nil];
}

int eu4_metal_draw_render(const void *vertices, int vertex_bytes, int stride, int color_offset,
                          int color_is_byte, const float *uniform, int vertex_count, int width,
                          int height, int as_strip, int cull_mode, int front_ccw, uint8_t *pixels_out) {
    const char *vert_path = getenv("EU4_METAL_DRAW_VERT");
    const char *frag_path = getenv("EU4_METAL_DRAW_FRAG");
    if (vert_path == NULL || frag_path == NULL ||
        vert_path[0] != '/' || frag_path[0] != '/') {
        return -1;
    }
    @autoreleasepool {
        if (vertices == NULL || uniform == NULL || stride < 12 || vertex_count < 3 ||
            vertex_bytes < stride * vertex_count) {
            return -1;
        }
        if (width < 2) width = 2;
        if (height < 2) height = 2;
        if (width > kMaxDim) width = kMaxDim;
        if (height > kMaxDim) height = kMaxDim;
        id<MTLDevice> device = MTLCreateSystemDefaultDevice();
        NSError *error = nil;
        id<MTLLibrary> vert_lib = [device newLibraryWithSource:read_source(vert_path) options:nil error:&error];
        id<MTLLibrary> frag_lib = [device newLibraryWithSource:read_source(frag_path) options:nil error:&error];
        if (device == nil || vert_lib == nil || frag_lib == nil) {
            return -1;
        }
        MTLVertexDescriptor *layout = [MTLVertexDescriptor vertexDescriptor];
        layout.attributes[0].format = MTLVertexFormatFloat2;
        layout.attributes[0].offset = 0;
        layout.attributes[0].bufferIndex = 1;
        layout.attributes[1].format = color_is_byte ? MTLVertexFormatUChar4Normalized : MTLVertexFormatFloat4;
        layout.attributes[1].offset = (NSUInteger)color_offset;
        layout.attributes[1].bufferIndex = 1;
        layout.layouts[1].stride = (NSUInteger)stride;
        MTLTextureDescriptor *desc =
            [MTLTextureDescriptor texture2DDescriptorWithPixelFormat:MTLPixelFormatBGRA8Unorm
                                                               width:(NSUInteger)width
                                                              height:(NSUInteger)height
                                                           mipmapped:NO];
        desc.usage = MTLTextureUsageRenderTarget;
        desc.storageMode = MTLStorageModePrivate;
        id<MTLTexture> texture = [device newTextureWithDescriptor:desc];
        MTLRenderPipelineDescriptor *pipeline = [MTLRenderPipelineDescriptor new];
        pipeline.vertexFunction = [vert_lib newFunctionWithName:@"main0"];
        pipeline.fragmentFunction = [frag_lib newFunctionWithName:@"main0"];
        pipeline.vertexDescriptor = layout;
        pipeline.colorAttachments[0].pixelFormat = MTLPixelFormatBGRA8Unorm;
        id<MTLRenderPipelineState> state = [device newRenderPipelineStateWithDescriptor:pipeline error:&error];
        id<MTLBuffer> vertex_buffer =
            [device newBufferWithBytes:vertices length:(NSUInteger)vertex_bytes options:MTLResourceStorageModeShared];
        id<MTLBuffer> uniform_buffer =
            [device newBufferWithBytes:uniform length:sizeof(float) * 16 options:MTLResourceStorageModeShared];
        id<MTLBuffer> readback =
            [device newBufferWithLength:(NSUInteger)(width * height * 4) options:MTLResourceStorageModeShared];
        if (state == nil || texture == nil || vertex_buffer == nil || uniform_buffer == nil || readback == nil) {
            return -1;
        }
        id<MTLCommandBuffer> buffer = [[device newCommandQueue] commandBuffer];
        MTLRenderPassDescriptor *pass = [MTLRenderPassDescriptor renderPassDescriptor];
        pass.colorAttachments[0].texture = texture;
        pass.colorAttachments[0].loadAction = MTLLoadActionClear;
        pass.colorAttachments[0].storeAction = MTLStoreActionStore;
        pass.colorAttachments[0].clearColor = MTLClearColorMake(0, 0, 0, 1);
        id<MTLRenderCommandEncoder> encoder = [buffer renderCommandEncoderWithDescriptor:pass];
        [encoder setRenderPipelineState:state];
        [encoder setViewport:(MTLViewport){0, 0, width, height, 0, 1}];
        [encoder setCullMode:cull_mode == 0 ? MTLCullModeNone : (cull_mode == 1 ? MTLCullModeBack : MTLCullModeFront)];
        [encoder setFrontFacingWinding:winding_for_front(front_ccw)];
        [encoder setVertexBuffer:uniform_buffer offset:0 atIndex:0];
        [encoder setVertexBuffer:vertex_buffer offset:0 atIndex:1];
        [encoder drawPrimitives:as_strip ? MTLPrimitiveTypeTriangleStrip : MTLPrimitiveTypeTriangle
                       vertexStart:0 vertexCount:(NSUInteger)vertex_count];
        [encoder endEncoding];
        id<MTLBlitCommandEncoder> blit = [buffer blitCommandEncoder];
        [blit copyFromTexture:texture sourceSlice:0 sourceLevel:0 sourceOrigin:MTLOriginMake(0, 0, 0)
                   sourceSize:MTLSizeMake(width, height, 1) toBuffer:readback destinationOffset:0
          destinationBytesPerRow:width * 4 destinationBytesPerImage:width * height * 4];
        [blit endEncoding];
        [buffer commit];
        [buffer waitUntilCompleted];
        if (buffer.status != MTLCommandBufferStatusCompleted) {
            return -1;
        }
        if (pixels_out != NULL) {
            memcpy(pixels_out, readback.contents, (size_t)(width * height * 4));
        }
        const uint8_t *bytes = readback.contents;
        int colored = 0;
        for (int i = 0; i < width * height * 4; i += 4) {
            if (bytes[i] | bytes[i + 1] | bytes[i + 2]) {
                colored++;
            }
        }
        return colored;
    }
}

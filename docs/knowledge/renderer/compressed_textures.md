# BC3/DXT5 decode in the reconstructed OpenGL context

Scope: candidate execution on Apple M5 Max, macOS build `26A434`, the legacy
CGL profile (`GL_EXT_texture_compression_s3tc` advertised). The conclusion is
bounded to this context and to the exact blocks recorded below.

## Corrected experiment

BC3 stores the eight-byte alpha block **first**, followed by the eight-byte
colour block. An earlier diagnostic in this repository had those halves
reversed; interpreting its colour endpoints from alpha bytes produced a
plausible-looking but invalid "driver defect" result. That conclusion is
withdrawn.

Corrected input, opaque red in every texel:

```
ff 00 00 00 00 00 00 00   # alpha0 = 255, alpha1 = 0, all indices 0
00 f8 e0 07 00 00 00 00   # colour0 = red (0xF800), colour1 = green, all indices 0
```

`glGetTexImage(GL_RGBA, GL_UNSIGNED_BYTE)` after
`glCompressedTexImage2D(GL_COMPRESSED_RGBA_S3TC_DXT5_EXT, 4×4, 16 bytes)`
returns `(255, 0, 0, 255)` in all sixteen texels, with `GL_NEAREST` filtering,
no sRGB conversion, blending, masking or dithering, and no GL error.

A second block exercises the alpha indices with only endpoint values:

```
ff 00 08 82 20 08 82 20   # alpha indices 0,1,0,1,... → 255,0,255,0,...
00 f8 e0 07 00 00 00 00
```

The decoded alpha alternates `255, 0, 255, 0, ...` as the S3TC endpoint
semantics require; colour remains opaque red. Both blocks render exactly
through the native sampled-texture path (`tests/test_rendering.py`,
`BC3 opaque` and `BC3 alpha indices`).

## Consequence for the implementation

No decode-conformance probe is retained. The backend uploads the original
compressed payload through `glCompressedTexImage2D` and renders it; there is no
software decompression. The scientific claim is limited to the blocks and
context above, not to general BC3 equivalence on every Apple GPU or driver.

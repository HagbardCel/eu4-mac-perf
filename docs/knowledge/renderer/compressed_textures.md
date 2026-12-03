# BC3/DXT5 decode conformance

Negative finding, candidate execution on Apple M5 Max with the macOS legacy CGL
profile (`GL_EXT_texture_compression_s3tc` advertised). Scope is that driver
build; another context must establish its own decode.

- The driver accepts `glCompressedTexImage2D` with
  `GL_COMPRESSED_RGBA_S3TC_DXT5_EXT` and returns no GL error.
- The raw bytes round-trip: `glGetCompressedTexImage` returns exactly the
  uploaded block.
- The decoded image does not match the S3TC definition. A block whose colour
  endpoints are red (`0xF800`) and green (`0x07E0`) with all colour indices at
  the red endpoint decodes to `(0, 28, 255, …)` instead of red, and the alpha
  indices decode to varying values instead of the declared constant. DXT1 with
  the same kind of block decodes conformantly, and uncompressed RGBA8 upload is
  exact.

Consequence: native BC3 execution is admitted only after a decode-conformance
probe. On this environment the probe fails, so a workload that declares BC3 is
refused with an explicit unsupported result instead of being decompressed to
RGBA8 or trusted to the driver. Silent substitution would replace the original
compressed semantics with a different numerical path — the same class of risk as
the unresolved four-pixel residual recorded for the historical compressed
texture comparison in the [renderer index](README.md).

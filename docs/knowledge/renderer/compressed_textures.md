# BC3/DXT5 decode conformance

Negative finding from candidate execution in one tested environment: Apple M5
Max, macOS 26A434, the legacy CGL profile (`GL_EXT_texture_compression_s3tc`
advertised). It is not a claim about every Apple GPU, driver version or BC3
texture; each context must establish its own decode.

- The driver accepts `glCompressedTexImage2D` with
  `GL_COMPRESSED_RGBA_S3TC_DXT5_EXT` and returns no GL error.
- The raw bytes round-trip: `glGetCompressedTexImage` returns exactly the
  uploaded block.
- The decoded image does not match the S3TC definition under the recorded
  conditions (no filtering beyond `GL_NEAREST`, no sRGB conversion, blending,
  masking or dithering, all state set explicitly). Input block (hex):
  `00 f8 e0 07 00 00 00 00 ff 00 00 00 00 00 00 00` — colour endpoints red
  (`0xF800`) and green (`0x07E0`), all colour indices at the red endpoint, alpha
  `255` with index 0. Expected decode: opaque red in every texel. Observed:
  `(0, 28, 255, 255)`. DXT1 with the equivalent colour block decodes
  conformantly, and uncompressed RGBA8 upload/readback is exact, so the
  discrepancy is confined to this DXT5 path in this environment.

Consequence: native BC3 execution is admitted only after a decode-conformance
probe. On this environment the probe fails, so a workload that declares BC3 is
refused with an explicit unsupported result instead of being decompressed to
RGBA8 or trusted to the driver. Silent substitution would replace the original
compressed semantics with a different numerical path — the same class of risk as
the unresolved four-pixel residual recorded for the historical compressed
texture comparison in the [renderer index](README.md).

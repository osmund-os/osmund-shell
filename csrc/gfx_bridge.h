#ifndef OSMUND_SHELL_GFX_BRIDGE_H
#define OSMUND_SHELL_GFX_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Bloodlang FFI passes slices `[T]` / `mut [T]` as `(T *ptr, size_t len)`.

int32_t oss_gfx_font_open(const uint8_t *family, size_t family_len, int32_t weight, int32_t italic);

int32_t oss_gfx_shape(int32_t font, int32_t px, int32_t weight, const uint8_t *utf8, size_t len,
                      int32_t *out, size_t out_cap, int32_t *metrics, size_t metrics_len);

int32_t oss_gfx_glyph(int32_t font, int32_t px, uint32_t glyph, int32_t sub,
                      uint32_t *out, size_t out_cap, int32_t *metrics, size_t metrics_len);

uint32_t oss_gfx_load_svg(const uint8_t *path, size_t path_len, int32_t w, int32_t h, uint32_t *out, size_t out_cap);

uint32_t oss_gfx_load_png(
    const uint8_t *path, size_t path_len,
    uint32_t *out_argb, size_t out_cap_pixels,
    int32_t *out_dims, size_t dims_len);

#ifdef __cplusplus
}
#endif

#endif

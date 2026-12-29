#ifndef OSMUND_SHELL_GFX_BRIDGE_H
#define OSMUND_SHELL_GFX_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

// Bloodlang FFI passes slices `[T]` / `mut [T]` as `(T *ptr, size_t len)`.

uint32_t oss_gfx_font_resolve(
    const uint8_t *family, size_t family_len,
    int32_t weight, int32_t italic,
    uint8_t *out_path, size_t out_cap);

int32_t oss_gfx_glyph_render(
    const uint8_t *font_path, size_t path_len,
    int32_t px_size, uint32_t codepoint,
    uint8_t *out_alpha, size_t out_cap,
    int32_t *out_metrics, size_t metrics_len);

int32_t oss_gfx_text_measure(
    const uint8_t *font_path, size_t path_len,
    int32_t px_size,
    const uint8_t *utf8, size_t utf8_len,
    int32_t *out_metrics, size_t metrics_len);

uint32_t oss_gfx_load_png(
    const uint8_t *path, size_t path_len,
    uint32_t *out_argb, size_t out_cap_pixels,
    int32_t *out_dims, size_t dims_len);

#ifdef __cplusplus
}
#endif

#endif

/*
 * OSmund Shell — Native Windows GDI/ClearType Font & Image Bridge (`csrc/gfx_bridge_win.c`)
 * Implements the exact same `oss_gfx_*` C ABI as `csrc/gfx_bridge.c` on Windows 10/11.
 */

#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <stdlib.h>
#include <string.h>
#include <stdio.h>
#include "gfx_bridge.h"

uint32_t oss_gfx_font_resolve(const uint8_t *family, size_t family_len,
                              int32_t weight, int32_t italic,
                              uint8_t *out_path, size_t out_cap) {
    (void)weight; (void)italic;
    if (!out_path || out_cap < 8) return 0;
    const char *fallback = "Segoe UI";
    size_t len = (family && family_len > 0) ? family_len : strlen(fallback);
    if (len >= out_cap) len = out_cap - 1;
    memcpy(out_path, (family && family_len > 0) ? (const char *)family : fallback, len);
    out_path[len] = '\0';
    return (uint32_t)len;
}

int32_t oss_gfx_glyph_render(const uint8_t *font_path, size_t path_len,
                             int32_t px_size, uint32_t codepoint,
                             uint8_t *out_alpha, size_t out_cap,
                             int32_t *out_metrics, size_t metrics_len) {
    if (!font_path || path_len == 0 || !out_metrics || metrics_len < 6) return 0;
    HDC hdc = CreateCompatibleDC(NULL);
    if (!hdc) return 0;
    char fam[64];
    size_t fl = path_len < sizeof(fam) - 1 ? path_len : sizeof(fam) - 1;
    memcpy(fam, font_path, fl);
    fam[fl] = '\0';
    HFONT hf = CreateFontA(-px_size, 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
                           DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
                           ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_DONTCARE, fam);
    HGDIOBJ old = SelectObject(hdc, hf);

    GLYPHMETRICS gm;
    MAT2 mat = { {0, 1}, {0, 0}, {0, 0}, {0, 1} };
    DWORD sz = GetGlyphOutlineW(hdc, (UINT)codepoint, GGO_GRAY8_BITMAP, &gm, 0, NULL, &mat);
    int32_t ok = 0;
    if (sz != GDI_ERROR) {
        int32_t bw = (int32_t)gm.gmBlackBoxX;
        int32_t bh = (int32_t)gm.gmBlackBoxY;
        out_metrics[0] = bw;
        out_metrics[1] = bh;
        out_metrics[2] = gm.gmptGlyphOrigin.x;
        out_metrics[3] = gm.gmptGlyphOrigin.y;
        out_metrics[4] = gm.gmCellIncX;
        out_metrics[5] = px_size + 4;
        if (sz > 0 && out_alpha && (size_t)(bw * bh) <= out_cap) {
            uint8_t *tmp = (uint8_t *)malloc(sz);
            if (tmp && GetGlyphOutlineW(hdc, (UINT)codepoint, GGO_GRAY8_BITMAP, &gm, sz, tmp, &mat) != GDI_ERROR) {
                int32_t stride = (bw + 3) & ~3;
                for (int32_t y = 0; y < bh; y++) {
                    for (int32_t x = 0; x < bw; x++) {
                        uint32_t g = tmp[y * stride + x];
                        out_alpha[y * bw + x] = (uint8_t)(g >= 64 ? 255 : (g * 255) / 64);
                    }
                }
            }
            free(tmp);
        }
        ok = 1;
    }
    SelectObject(hdc, old);
    DeleteObject(hf);
    DeleteDC(hdc);
    return ok;
}

int32_t oss_gfx_text_measure(const uint8_t *font_path, size_t path_len,
                             int32_t px_size, const uint8_t *utf8, size_t utf8_len,
                             int32_t *out_metrics, size_t metrics_len) {
    if (!font_path || path_len == 0 || !out_metrics || metrics_len < 4) return 0;
    HDC hdc = CreateCompatibleDC(NULL);
    if (!hdc) return 0;
    char fam[64];
    size_t fl = path_len < sizeof(fam) - 1 ? path_len : sizeof(fam) - 1;
    memcpy(fam, font_path, fl);
    fam[fl] = '\0';
    HFONT hf = CreateFontA(-px_size, 0, 0, 0, FW_NORMAL, FALSE, FALSE, FALSE,
                           DEFAULT_CHARSET, OUT_TT_PRECIS, CLIP_DEFAULT_PRECIS,
                           ANTIALIASED_QUALITY, DEFAULT_PITCH | FF_DONTCARE, fam);
    HGDIOBJ old = SelectObject(hdc, hf);
    TEXTMETRICW tm;
    memset(&tm, 0, sizeof(tm));
    GetTextMetricsW(hdc, &tm);
    int32_t w = 0;
    if (utf8 && utf8_len > 0) {
        int wlen = MultiByteToWideChar(CP_UTF8, 0, (const char *)utf8, (int)utf8_len, NULL, 0);
        if (wlen > 0) {
            WCHAR *wbuf = (WCHAR *)malloc((size_t)wlen * sizeof(WCHAR));
            if (wbuf) {
                MultiByteToWideChar(CP_UTF8, 0, (const char *)utf8, (int)utf8_len, wbuf, wlen);
                SIZE sz;
                if (GetTextExtentPoint32W(hdc, wbuf, wlen, &sz)) {
                    w = (int32_t)sz.cx;
                }
                free(wbuf);
            }
        }
    }
    out_metrics[0] = w;
    out_metrics[1] = tm.tmHeight > 0 ? (int32_t)tm.tmHeight : (px_size + 4);
    out_metrics[2] = tm.tmAscent > 0 ? (int32_t)tm.tmAscent : px_size;
    out_metrics[3] = tm.tmDescent > 0 ? (int32_t)tm.tmDescent : 4;
    SelectObject(hdc, old);
    DeleteObject(hf);
    DeleteDC(hdc);
    return 1;
}

uint32_t oss_gfx_load_png(const uint8_t *path, size_t path_len,
                          uint32_t *out_argb, size_t out_cap_pixels,
                          int32_t *out_dims, size_t dims_len) {
    (void)path; (void)path_len; (void)out_argb; (void)out_cap_pixels; (void)out_dims; (void)dims_len;
    return 0;
}

#endif /* _WIN32 */

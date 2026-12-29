#include "gfx_bridge.h"

#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include <fontconfig/fontconfig.h>
#include <png.h>

#define MAX_CACHED_FACES 16

typedef struct {
    char path[256];
    FT_Face face;
    int32_t cur_px;
} CachedFace;

static FT_Library g_ft = NULL;
static int g_fc_inited = 0;
static CachedFace g_faces[MAX_CACHED_FACES];
static int g_face_count = 0;

static int ensure_ft(void) {
    if (g_ft) return 1;
    if (FT_Init_FreeType(&g_ft) != 0) {
        g_ft = NULL;
        return 0;
    }
    return 1;
}

static FT_Face get_face(const char *path, int32_t px_size) {
    if (!path || !path[0] || !ensure_ft()) return NULL;
    if (px_size < 6) px_size = 6;
    if (px_size > 160) px_size = 160;

    for (int i = 0; i < g_face_count; i++) {
        if (strcmp(g_faces[i].path, path) == 0) {
            if (g_faces[i].cur_px != px_size) {
                FT_Set_Pixel_Sizes(g_faces[i].face, 0, (FT_UInt)px_size);
                g_faces[i].cur_px = px_size;
            }
            return g_faces[i].face;
        }
    }

    FT_Face face = NULL;
    if (FT_New_Face(g_ft, path, 0, &face) != 0) {
        return NULL;
    }
    FT_Set_Pixel_Sizes(face, 0, (FT_UInt)px_size);

    int slot = g_face_count;
    if (slot >= MAX_CACHED_FACES) {
        slot = MAX_CACHED_FACES - 1;
        if (g_faces[slot].face) FT_Done_Face(g_faces[slot].face);
    } else {
        g_face_count++;
    }
    snprintf(g_faces[slot].path, sizeof(g_faces[slot].path), "%s", path);
    g_faces[slot].face = face;
    g_faces[slot].cur_px = px_size;
    return face;
}

uint32_t oss_gfx_font_resolve(
    const uint8_t *family, size_t family_len,
    int32_t weight, int32_t italic,
    uint8_t *out_path, size_t out_cap
) {
    if (!out_path || out_cap < 2) return 0;

    /* Fast path: probe common system TrueType fonts via access() before invoking
     * Fontconfig's ~3 MB / ~5 ms global font-cache scan on every default boot. */
    if (!italic) {
        int is_default_sans = (family == NULL || family_len == 0);
        int is_mono = 0;
        if (family && family_len > 0) {
            if ((family_len == 10 && memcmp(family, "sans-serif", 10) == 0) ||
                (family_len == 5 && memcmp(family, "Inter", 5) == 0) ||
                (family_len == 11 && memcmp(family, "DejaVu Sans", 11) == 0)) {
                is_default_sans = 1;
            } else if ((family_len == 9 && memcmp(family, "monospace", 9) == 0) ||
                       (family_len == 14 && memcmp(family, "JetBrains Mono", 14) == 0) ||
                       (family_len == 16 && memcmp(family, "DejaVu Sans Mono", 16) == 0)) {
                is_mono = 1;
            }
        }
        if (is_default_sans || is_mono) {
            static const char *const k_sans_reg[] = {
                "/usr/share/fonts/truetype/inter/Inter-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
                NULL
            };
            static const char *const k_sans_bold[] = {
                "/usr/share/fonts/truetype/inter/Inter-Bold.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
                "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
                NULL
            };
            static const char *const k_mono_reg[] = {
                "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-Regular.ttf",
                "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
                "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
                NULL
            };
            const char *const *list = is_mono ? k_mono_reg : (weight >= 600 ? k_sans_bold : k_sans_reg);
            for (int i = 0; list[i] != NULL; i++) {
                if (access(list[i], R_OK) == 0) {
                    size_t len = strlen(list[i]);
                    if (len >= out_cap) len = out_cap - 1;
                    memcpy(out_path, list[i], len);
                    out_path[len] = '\0';
                    return (uint32_t)len;
                }
            }
        }
    }

    if (!g_fc_inited) {
        FcInit();
        g_fc_inited = 1;
    }

    char fam_buf[128];
    if (family && family_len > 0) {
        uint32_t n = family_len < sizeof(fam_buf) - 1 ? family_len : (uint32_t)(sizeof(fam_buf) - 1);
        memcpy(fam_buf, family, n);
        fam_buf[n] = '\0';
    } else {
        snprintf(fam_buf, sizeof(fam_buf), "sans-serif");
    }

    FcPattern *pat = FcNameParse((const FcChar8 *)fam_buf);
    if (!pat) return 0;

    int fc_weight = FC_WEIGHT_REGULAR;
    if (weight >= 700) fc_weight = FC_WEIGHT_BOLD;
    else if (weight >= 600) fc_weight = FC_WEIGHT_SEMIBOLD;
    else if (weight >= 500) fc_weight = FC_WEIGHT_MEDIUM;
    else if (weight > 0 && weight <= 300) fc_weight = FC_WEIGHT_LIGHT;
    FcPatternAddInteger(pat, FC_WEIGHT, fc_weight);
    FcPatternAddInteger(pat, FC_SLANT, italic ? FC_SLANT_ITALIC : FC_SLANT_ROMAN);

    FcConfigSubstitute(NULL, pat, FcMatchPattern);
    FcDefaultSubstitute(pat);

    FcResult res = FcResultNoMatch;
    FcPattern *match = FcFontMatch(NULL, pat, &res);
    uint32_t len = 0;
    if (match) {
        FcChar8 *file = NULL;
        if (FcPatternGetString(match, FC_FILE, 0, &file) == FcResultMatch && file) {
            size_t flen = strlen((const char *)file);
            if (flen > 0 && flen < out_cap) {
                memcpy(out_path, file, flen);
                out_path[flen] = '\0';
                len = (uint32_t)flen;
            }
        }
        FcPatternDestroy(match);
    }
    FcPatternDestroy(pat);
    return len;
}

int32_t oss_gfx_glyph_render(
    const uint8_t *font_path, size_t path_len,
    int32_t px_size, uint32_t codepoint,
    uint8_t *out_alpha, size_t out_cap,
    int32_t *out_metrics, size_t metrics_len
) {
    if (!font_path || path_len == 0 || !out_metrics || metrics_len < 6) return 0;
    char pbuf[256];
    uint32_t n = path_len < sizeof(pbuf) - 1 ? path_len : (uint32_t)(sizeof(pbuf) - 1);
    memcpy(pbuf, font_path, n);
    pbuf[n] = '\0';

    FT_Face face = get_face(pbuf, px_size);
    if (!face) return 0;

    FT_UInt gidx = FT_Get_Char_Index(face, codepoint);
    if (gidx == 0 && codepoint != 32) {
        return 0;
    }
    if (FT_Load_Glyph(face, gidx, FT_LOAD_RENDER | FT_LOAD_TARGET_NORMAL) != 0) {
        return 0;
    }
    FT_GlyphSlot slot = face->glyph;
    FT_Bitmap *bmp = &slot->bitmap;
    int32_t bw = (int32_t)bmp->width;
    int32_t bh = (int32_t)bmp->rows;
    int32_t bx = slot->bitmap_left;
    int32_t by = slot->bitmap_top;
    int32_t adv = (int32_t)((slot->advance.x + 32) >> 6);
    int32_t lh = (int32_t)((face->size->metrics.height + 32) >> 6);
    if (lh < px_size) lh = px_size;

    out_metrics[0] = bw;
    out_metrics[1] = bh;
    out_metrics[2] = bx;
    out_metrics[3] = by;
    out_metrics[4] = adv;
    out_metrics[5] = lh;

    uint32_t needed = (uint32_t)(bw * bh);
    if (needed > 0 && out_alpha && needed <= out_cap && bmp->buffer) {
        int pitch = bmp->pitch;
        for (int32_t y = 0; y < bh; y++) {
            const uint8_t *src = (pitch >= 0)
                ? (bmp->buffer + y * pitch)
                : (bmp->buffer + (bh - 1 - y) * (-pitch));
            memcpy(out_alpha + (uint32_t)(y * bw), src, (size_t)bw);
        }
    }
    return 1;
}

static uint32_t decode_utf8_next(const uint8_t *s, uint32_t len, uint32_t *pos) {
    uint32_t i = *pos;
    if (i >= len) return 0;
    uint8_t b0 = s[i];
    if (b0 < 0x80) { *pos = i + 1; return b0; }
    if ((b0 & 0xE0) == 0xC0 && i + 1 < len) {
        *pos = i + 2;
        return ((uint32_t)(b0 & 0x1F) << 6) | (uint32_t)(s[i + 1] & 0x3F);
    }
    if ((b0 & 0xF0) == 0xE0 && i + 2 < len) {
        *pos = i + 3;
        return ((uint32_t)(b0 & 0x0F) << 12) | ((uint32_t)(s[i + 1] & 0x3F) << 6) | (uint32_t)(s[i + 2] & 0x3F);
    }
    if ((b0 & 0xF8) == 0xF0 && i + 3 < len) {
        *pos = i + 4;
        return ((uint32_t)(b0 & 0x07) << 18) | ((uint32_t)(s[i + 1] & 0x3F) << 12)
             | ((uint32_t)(s[i + 2] & 0x3F) << 6) | (uint32_t)(s[i + 3] & 0x3F);
    }
    *pos = i + 1;
    return 0xFFFD;
}

int32_t oss_gfx_text_measure(
    const uint8_t *font_path, size_t path_len,
    int32_t px_size,
    const uint8_t *utf8, size_t utf8_len,
    int32_t *out_metrics, size_t metrics_len
) {
    if (!font_path || path_len == 0 || !out_metrics || metrics_len < 4) return 0;
    char pbuf[256];
    uint32_t n = path_len < sizeof(pbuf) - 1 ? path_len : (uint32_t)(sizeof(pbuf) - 1);
    memcpy(pbuf, font_path, n);
    pbuf[n] = '\0';

    FT_Face face = get_face(pbuf, px_size);
    if (!face) return 0;

    int32_t pen_x = 0;
    uint32_t pos = 0;
    while (pos < utf8_len) {
        uint32_t cp = decode_utf8_next(utf8, utf8_len, &pos);
        if (cp == '\n' || cp == '\r') continue;
        FT_UInt gidx = FT_Get_Char_Index(face, cp);
        if (FT_Load_Glyph(face, gidx, FT_LOAD_DEFAULT) == 0) {
            pen_x += (int32_t)((face->glyph->advance.x + 32) >> 6);
        }
    }
    int32_t asc = (int32_t)((face->size->metrics.ascender + 32) >> 6);
    int32_t desc = (int32_t)((-face->size->metrics.descender + 32) >> 6);
    int32_t lh = (int32_t)((face->size->metrics.height + 32) >> 6);
    if (lh < px_size) lh = px_size;

    out_metrics[0] = pen_x;
    out_metrics[1] = lh;
    out_metrics[2] = asc;
    out_metrics[3] = desc;
    return 1;
}

uint32_t oss_gfx_load_png(
    const uint8_t *path, size_t path_len,
    uint32_t *out_argb, size_t out_cap_pixels,
    int32_t *out_dims, size_t dims_len
) {
    if (!path || path_len == 0 || !out_argb || !out_dims || dims_len < 2) return 0;
    char pbuf[512];
    uint32_t n = path_len < sizeof(pbuf) - 1 ? path_len : (uint32_t)(sizeof(pbuf) - 1);
    memcpy(pbuf, path, n);
    pbuf[n] = '\0';

    FILE *fp = fopen(pbuf, "rb");
    if (!fp) return 0;

    png_byte sig[8];
    if (fread(sig, 1, 8, fp) != 8 || png_sig_cmp(sig, 0, 8) != 0) {
        fclose(fp);
        return 0;
    }

    png_structp png_ptr = png_create_read_struct(PNG_LIBPNG_VER_STRING, NULL, NULL, NULL);
    if (!png_ptr) { fclose(fp); return 0; }
    png_infop info_ptr = png_create_info_struct(png_ptr);
    if (!info_ptr) { png_destroy_read_struct(&png_ptr, NULL, NULL); fclose(fp); return 0; }

    if (setjmp(png_jmpbuf(png_ptr))) {
        png_destroy_read_struct(&png_ptr, &info_ptr, NULL);
        fclose(fp);
        return 0;
    }

    png_init_io(png_ptr, fp);
    png_set_sig_bytes(png_ptr, 8);
    png_read_info(png_ptr, info_ptr);

    png_uint_32 w = png_get_image_width(png_ptr, info_ptr);
    png_uint_32 h = png_get_image_height(png_ptr, info_ptr);
    int color_type = png_get_color_type(png_ptr, info_ptr);
    int bit_depth = png_get_bit_depth(png_ptr, info_ptr);

    if (w == 0 || h == 0 || (uint64_t)w * (uint64_t)h > (uint64_t)out_cap_pixels) {
        png_destroy_read_struct(&png_ptr, &info_ptr, NULL);
        fclose(fp);
        return 0;
    }

    if (bit_depth == 16) png_set_strip_16(png_ptr);
    if (color_type == PNG_COLOR_TYPE_PALETTE) png_set_palette_to_rgb(png_ptr);
    if (color_type == PNG_COLOR_TYPE_GRAY && bit_depth < 8) png_set_expand_gray_1_2_4_to_8(png_ptr);
    if (png_get_valid(png_ptr, info_ptr, PNG_INFO_tRNS)) png_set_tRNS_to_alpha(png_ptr);
    if (color_type == PNG_COLOR_TYPE_RGB || color_type == PNG_COLOR_TYPE_GRAY || color_type == PNG_COLOR_TYPE_PALETTE) {
        png_set_filler(png_ptr, 0xFF, PNG_FILLER_AFTER);
    }
    if (color_type == PNG_COLOR_TYPE_GRAY || color_type == PNG_COLOR_TYPE_GRAY_ALPHA) {
        png_set_gray_to_rgb(png_ptr);
    }
    png_read_update_info(png_ptr, info_ptr);

    uint8_t *row_buf = (uint8_t *)malloc((size_t)w * 4);
    if (!row_buf) {
        png_destroy_read_struct(&png_ptr, &info_ptr, NULL);
        fclose(fp);
        return 0;
    }

    for (png_uint_32 y = 0; y < h; y++) {
        png_read_row(png_ptr, row_buf, NULL);
        uint32_t *dst = out_argb + (size_t)y * (size_t)w;
        for (png_uint_32 x = 0; x < w; x++) {
            uint32_t r = row_buf[x * 4 + 0];
            uint32_t g = row_buf[x * 4 + 1];
            uint32_t b = row_buf[x * 4 + 2];
            uint32_t a = row_buf[x * 4 + 3];
            dst[x] = (a << 24) | (r << 16) | (g << 8) | b;
        }
    }

    free(row_buf);
    png_destroy_read_struct(&png_ptr, &info_ptr, NULL);
    fclose(fp);
    out_dims[0] = (int32_t)w;
    out_dims[1] = (int32_t)h;
    return (uint32_t)(w * h);
}

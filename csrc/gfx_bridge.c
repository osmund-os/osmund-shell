#include "gfx_bridge.h"

#include <dlfcn.h>
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>
#include <ft2build.h>
#include FT_FREETYPE_H
#include FT_OUTLINE_H
#include <fontconfig/fontconfig.h>
#include <png.h>

static FT_Library g_ft = NULL;
static int g_fc_inited = 0;

static int ensure_ft(void) {
    if (g_ft) return 1;
    if (FT_Init_FreeType(&g_ft) != 0) {
        g_ft = NULL;
        return 0;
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

/* ---------------------------------------------------------------------------
 * Text: a face is opened once and known by number after that. HarfBuzz places
 * the letters (kerning, joined scripts); without it each letter follows the last.
 * ------------------------------------------------------------------------- */

typedef struct { uint32_t codepoint, mask, cluster, v1, v2; } HbInfo;
typedef struct { int32_t x_adv, y_adv, x_off, y_off; uint32_t v; } HbPos;

static struct {
    int tried, ok;
    void *(*blob_from_file)(const char *);
    void *(*face_create)(void *, unsigned);
    void *(*font_create)(void *);
    void (*font_set_scale)(void *, int, int);
    void *(*buffer_create)(void);
    void (*buffer_reset)(void *);
    void (*buffer_add_utf8)(void *, const char *, int, unsigned, int);
    void (*buffer_guess)(void *);
    void (*shape)(void *, void *, const void *, unsigned);
    HbInfo *(*infos)(void *, unsigned *);
    HbPos *(*positions)(void *, unsigned *);
    void *buf;
} g_hb;

static int hb_ready(void) {
    if (g_hb.tried) return g_hb.ok;
    g_hb.tried = 1;
    void *h = dlopen("libharfbuzz.so.0", RTLD_NOW | RTLD_LOCAL);
    if (!h) return 0;
#define HB(field, name) do { *(void **)(&g_hb.field) = dlsym(h, name); if (!g_hb.field) return 0; } while (0)
    HB(blob_from_file, "hb_blob_create_from_file");
    HB(face_create, "hb_face_create");
    HB(font_create, "hb_font_create");
    HB(font_set_scale, "hb_font_set_scale");
    HB(buffer_create, "hb_buffer_create");
    HB(buffer_reset, "hb_buffer_reset");
    HB(buffer_add_utf8, "hb_buffer_add_utf8");
    HB(buffer_guess, "hb_buffer_guess_segment_properties");
    HB(shape, "hb_shape");
    HB(infos, "hb_buffer_get_glyph_infos");
    HB(positions, "hb_buffer_get_glyph_positions");
#undef HB
    g_hb.buf = g_hb.buffer_create();
    g_hb.ok = g_hb.buf != NULL;
    return g_hb.ok;
}

#define MAX_FONTS 48
typedef struct { char path[256]; int index; FT_Face face; void *hb; int32_t px; } Font;
typedef struct { char family[64]; int32_t weight, italic, font; } FontAsk;
typedef struct { uint32_t cp; int32_t weight, font; } CharAsk;
static Font g_fonts[MAX_FONTS];
static int g_font_n = 0;
static FontAsk g_asks[64];
static int g_ask_n = 0;
static CharAsk g_chars[512];

static int font_from_file(const char *path, int index) {
    for (int i = 0; i < g_font_n; i++)
        if (g_fonts[i].index == index && strcmp(g_fonts[i].path, path) == 0) return i;
    if (g_font_n >= MAX_FONTS || strlen(path) >= sizeof(g_fonts[0].path) || !ensure_ft()) return -1;
    FT_Face face;
    if (FT_New_Face(g_ft, path, index, &face) != 0) return -1;
    Font *f = &g_fonts[g_font_n];
    memset(f, 0, sizeof(*f));
    strcpy(f->path, path);
    f->index = index;
    f->face = face;
    return g_font_n++;
}

static int fc_weight_of(int32_t w) {
    return w >= 800 ? FC_WEIGHT_EXTRABOLD : w >= 700 ? FC_WEIGHT_BOLD : w >= 600 ? FC_WEIGHT_SEMIBOLD
         : w >= 500 ? FC_WEIGHT_MEDIUM : w >= 400 ? FC_WEIGHT_REGULAR : w >= 300 ? FC_WEIGHT_LIGHT : FC_WEIGHT_THIN;
}

/* cp != 0: a font that has this letter, whatever the family */
static int font_from_fc(const char *family, int32_t weight, int32_t italic, uint32_t cp) {
    if (!g_fc_inited) { FcInit(); g_fc_inited = 1; }
    FcPattern *pat = FcPatternCreate();
    if (!pat) return -1;
    if (family && family[0]) FcPatternAddString(pat, FC_FAMILY, (const FcChar8 *)family);
    FcPatternAddInteger(pat, FC_WEIGHT, fc_weight_of(weight));
    FcPatternAddInteger(pat, FC_SLANT, italic ? FC_SLANT_ITALIC : FC_SLANT_ROMAN);
    FcPatternAddBool(pat, FC_SCALABLE, FcTrue);
    if (cp) {
        FcCharSet *cs = FcCharSetCreate();
        FcCharSetAddChar(cs, cp);
        FcPatternAddCharSet(pat, FC_CHARSET, cs);
        FcCharSetDestroy(cs);
    }
    FcConfigSubstitute(NULL, pat, FcMatchPattern);
    FcDefaultSubstitute(pat);
    FcResult res;
    FcPattern *m = FcFontMatch(NULL, pat, &res);
    int id = -1;
    if (m) {
        FcChar8 *file = NULL;
        int index = 0;
        FcPatternGetInteger(m, FC_INDEX, 0, &index);
        if (FcPatternGetString(m, FC_FILE, 0, &file) == FcResultMatch) id = font_from_file((const char *)file, index);
        FcPatternDestroy(m);
    }
    FcPatternDestroy(pat);
    return id;
}

int32_t oss_gfx_font_open(const uint8_t *family, size_t family_len, int32_t weight, int32_t italic) {
    char fam[64] = "sans-serif";
    if (family_len >= sizeof(fam)) family_len = sizeof(fam) - 1;
    if (family_len > 0) { memcpy(fam, family, family_len); fam[family_len] = '\0'; }
    for (int i = 0; i < g_ask_n; i++)
        if (g_asks[i].weight == weight && g_asks[i].italic == italic && strcmp(g_asks[i].family, fam) == 0) return g_asks[i].font;

    int id = -1;
    /* OSmund's own two fonts are opened where Ubuntu puts them, which saves the
     * font list (about 3 MB and 5 ms) when nothing else is needed. */
    int inter = strcmp(fam, "Inter") == 0, mono = strcmp(fam, "JetBrains Mono") == 0;
    if (!italic && (inter || mono)) {
        const char *w = weight >= 800 ? "ExtraBold" : weight >= 700 ? "Bold" : weight >= 600 ? "SemiBold"
                      : weight >= 500 ? "Medium" : weight >= 400 ? "Regular" : "Light";
        char p[160];
        snprintf(p, sizeof(p), inter ? "/usr/share/fonts/opentype/inter/Inter-%s.otf"
                                     : "/usr/share/fonts/truetype/jetbrains-mono/JetBrainsMono-%s.ttf", w);
        if (access(p, R_OK) == 0) id = font_from_file(p, 0);
    }
    if (id < 0) id = font_from_fc(fam, weight, italic, 0);
    if (g_ask_n < 64) {
        FontAsk *a = &g_asks[g_ask_n++];
        strcpy(a->family, fam);
        a->weight = weight; a->italic = italic; a->font = id;
    }
    return id;
}

static int font_for_char(int font, int32_t weight, uint32_t cp) {
    if (FT_Get_Char_Index(g_fonts[font].face, cp) != 0) return font;
    CharAsk *c = &g_chars[(cp * 2654435761u + (uint32_t)weight) >> 23];
    if (c->cp != cp || c->weight != weight) {
        c->cp = cp; c->weight = weight;
        c->font = font_from_fc(g_fonts[font].face->family_name, weight, 0, cp);
        if (c->font >= 0 && FT_Get_Char_Index(g_fonts[c->font].face, cp) == 0) c->font = -1;
    }
    return c->font >= 0 ? c->font : font;
}

static void font_size(Font *f, int32_t px) {
    if (f->px == px) return;
    f->px = px;
    if (FT_IS_SCALABLE(f->face)) { FT_Set_Pixel_Sizes(f->face, 0, (FT_UInt)px); return; }
    /* Picture fonts (emoji) come in fixed sizes: take the biggest and scale it when drawn */
    int best = 0;
    for (int i = 1; i < f->face->num_fixed_sizes; i++)
        if (f->face->available_sizes[i].y_ppem > f->face->available_sizes[best].y_ppem) best = i;
    if (f->face->num_fixed_sizes > 0) FT_Select_Size(f->face, best);
}

static int joins_last(uint32_t cp) {   /* stays in the font of the letter before it */
    return cp == 0x200D || (cp >= 0xFE00 && cp <= 0xFE0F) || (cp >= 0x300 && cp <= 0x36F) || (cp >= 0x1F3FB && cp <= 0x1F3FF);
}

/* out: 4 numbers a glyph (font, glyph, x, y), positions in 1/64 px.
 * metrics: width (1/64 px), height, ascent, descent. Returns the number of glyphs. */
int32_t oss_gfx_shape(int32_t font, int32_t px, int32_t weight, const uint8_t *utf8, size_t len,
                      int32_t *out, size_t out_cap, int32_t *metrics, size_t metrics_len) {
    if (font < 0 || font >= g_font_n || px <= 0 || metrics_len < 4) return -1;
    FT_Face base = g_fonts[font].face;
    double up = FT_IS_SCALABLE(base) && base->units_per_EM ? (double)px / base->units_per_EM : 0;
    metrics[2] = up > 0 ? (int32_t)(base->ascender * up + 0.5) : px;
    metrics[1] = up > 0 ? (int32_t)ceil((base->ascender - base->descender) * up - 1e-6) : px * 5 / 4;
    metrics[3] = metrics[1] - metrics[2];

    int32_t n = 0, pen = 0;
    uint32_t pos = 0, total = (uint32_t)len;
    while (pos < total) {
        uint32_t start = pos, at = pos;
        int run = -1;
        while (at < total) {
            uint32_t next = at, cp = decode_utf8_next(utf8, total, &next);
            int f = (run >= 0 && joins_last(cp)) ? run : font_for_char(font, weight, cp);
            if (run >= 0 && f != run) break;
            run = f;
            at = next;
        }
        pos = at;
        Font *f = &g_fonts[run];
        double fixed = 0;                         /* scale for picture fonts */
        if (!FT_IS_SCALABLE(f->face)) { font_size(f, px); fixed = f->face->size->metrics.y_ppem ? (double)px / f->face->size->metrics.y_ppem : 1; }
        if (hb_ready() && fixed == 0) {
            if (!f->hb) f->hb = g_hb.font_create(g_hb.face_create(g_hb.blob_from_file(f->path), (unsigned)f->index));
            g_hb.font_set_scale(f->hb, px * 64, px * 64);
            g_hb.buffer_reset(g_hb.buf);
            g_hb.buffer_add_utf8(g_hb.buf, (const char *)utf8, (int)total, start, (int)(at - start));
            g_hb.buffer_guess(g_hb.buf);
            g_hb.shape(f->hb, g_hb.buf, NULL, 0);
            unsigned cnt = 0;
            HbInfo *gi = g_hb.infos(g_hb.buf, &cnt);
            HbPos *gp = g_hb.positions(g_hb.buf, &cnt);
            for (unsigned i = 0; i < cnt; i++) {
                if ((size_t)(n + 1) * 4 <= out_cap) {
                    out[n * 4] = run; out[n * 4 + 1] = (int32_t)gi[i].codepoint;
                    out[n * 4 + 2] = pen + gp[i].x_off; out[n * 4 + 3] = gp[i].y_off;
                    n++;
                }
                pen += gp[i].x_adv;
            }
            continue;
        }
        for (uint32_t p = start; p < at;) {
            uint32_t cp = decode_utf8_next(utf8, total, &p);
            if (cp == 0x200D || (cp >= 0xFE00 && cp <= 0xFE0F)) continue;
            FT_UInt g = FT_Get_Char_Index(f->face, cp);
            if ((size_t)(n + 1) * 4 <= out_cap) { out[n * 4] = run; out[n * 4 + 1] = (int32_t)g; out[n * 4 + 2] = pen; out[n * 4 + 3] = 0; n++; }
            if (fixed > 0) {
                if (FT_Load_Glyph(f->face, g, FT_LOAD_DEFAULT) == 0) pen += (int32_t)(f->face->glyph->advance.x * fixed);
            } else if (FT_Load_Glyph(f->face, g, FT_LOAD_NO_SCALE) == 0) {
                pen += (int32_t)((double)f->face->glyph->advance.x * px * 64 / f->face->units_per_EM);
            }
        }
    }
    metrics[0] = pen;
    return n;
}

/* sub: quarter pixels to the right. metrics: w, h, left, top, colour (1 = out holds ARGB). */
int32_t oss_gfx_glyph(int32_t font, int32_t px, uint32_t glyph, int32_t sub,
                      uint32_t *out, size_t out_cap, int32_t *metrics, size_t metrics_len) {
    if (font < 0 || font >= g_font_n || metrics_len < 5) return 0;
    Font *f = &g_fonts[font];
    font_size(f, px);
    int colour = FT_HAS_COLOR(f->face) && !FT_IS_SCALABLE(f->face);
    if (FT_Load_Glyph(f->face, glyph, colour ? FT_LOAD_COLOR : FT_LOAD_NO_HINTING | FT_LOAD_NO_BITMAP) != 0) return 0;
    FT_GlyphSlot s = f->face->glyph;
    if (s->format == FT_GLYPH_FORMAT_OUTLINE && sub) FT_Outline_Translate(&s->outline, sub * 16, 0);
    if (s->format != FT_GLYPH_FORMAT_BITMAP && FT_Render_Glyph(s, FT_RENDER_MODE_NORMAL) != 0) return 0;
    FT_Bitmap *b = &s->bitmap;
    int32_t w = (int32_t)b->width, h = (int32_t)b->rows;
    if (b->pixel_mode == FT_PIXEL_MODE_BGRA) {
        double k = f->face->size->metrics.y_ppem ? (double)px / f->face->size->metrics.y_ppem : 1;
        int32_t ow = (int32_t)(w * k + 0.5), oh = (int32_t)(h * k + 0.5);
        if (ow < 1 || oh < 1 || (size_t)ow * (size_t)oh > out_cap) return 0;
        for (int32_t y = 0; y < oh; y++) for (int32_t x = 0; x < ow; x++) {
            int32_t x0 = x * w / ow, x1 = (x + 1) * w / ow, y0 = y * h / oh, y1 = (y + 1) * h / oh;
            if (x1 <= x0) x1 = x0 + 1;
            if (y1 <= y0) y1 = y0 + 1;
            uint32_t c[4] = {0, 0, 0, 0}, cnt = (uint32_t)((x1 - x0) * (y1 - y0));
            for (int32_t yy = y0; yy < y1; yy++) for (int32_t xx = x0; xx < x1; xx++) {
                const uint8_t *p = b->buffer + yy * b->pitch + xx * 4;
                for (int i = 0; i < 4; i++) c[i] += p[i];
            }
            uint32_t a = c[3] / cnt;                  /* FreeType gives colours already times alpha */
            for (int i = 0; i < 3; i++) { c[i] = c[3] ? c[i] * 255 / c[3] : 0; if (c[i] > 255) c[i] = 255; }
            out[y * ow + x] = a << 24 | c[2] << 16 | c[1] << 8 | c[0];
        }
        metrics[0] = ow; metrics[1] = oh; metrics[2] = (int32_t)(s->bitmap_left * k); metrics[3] = (int32_t)(s->bitmap_top * k + 0.5); metrics[4] = 1;
        return 1;
    }
    if ((size_t)w * (size_t)h > out_cap) return 0;
    for (int32_t y = 0; y < h; y++) for (int32_t x = 0; x < w; x++) {
        const uint8_t *row = b->buffer + y * b->pitch;
        out[y * w + x] = b->pixel_mode == FT_PIXEL_MODE_MONO ? ((row[x >> 3] >> (7 - (x & 7))) & 1 ? 255u : 0u) : row[x];
    }
    metrics[0] = w; metrics[1] = h; metrics[2] = s->bitmap_left; metrics[3] = s->bitmap_top; metrics[4] = 0;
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

/* Drawings (SVG) other programs ship use every corner of the format, so librsvg draws
 * them when it is there. It is only loaded when the first one is shown. */
typedef struct { double x, y, w, h; } SvgBox;

uint32_t oss_gfx_load_svg(const uint8_t *path, size_t path_len, int32_t w, int32_t h, uint32_t *out, size_t out_cap) {
    static struct {
        int tried;
        void *(*open)(const char *, void **);
        int (*draw)(void *, void *, const SvgBox *, void **);
        void (*unref)(void *);
        void *(*surface)(unsigned char *, int, int, int, int);
        void (*flush)(void *);
        void (*free_surface)(void *);
        void *(*context)(void *);
        void (*free_context)(void *);
    } r;
    if (!path || path_len == 0 || path_len > 1023 || w < 1 || h < 1 || (size_t)w * (size_t)h > out_cap) return 0;
    if (!r.tried) {
        r.tried = 1;
        void *a = dlopen("librsvg-2.so.2", RTLD_NOW | RTLD_LOCAL), *b = dlopen("libcairo.so.2", RTLD_NOW | RTLD_LOCAL);
        void *g = dlopen("libgobject-2.0.so.0", RTLD_NOW | RTLD_LOCAL);
        if (a && b && g) {
            *(void **)&r.draw = dlsym(a, "rsvg_handle_render_document");
            *(void **)&r.unref = dlsym(g, "g_object_unref");
            *(void **)&r.surface = dlsym(b, "cairo_image_surface_create_for_data");
            *(void **)&r.flush = dlsym(b, "cairo_surface_flush");
            *(void **)&r.free_surface = dlsym(b, "cairo_surface_destroy");
            *(void **)&r.context = dlsym(b, "cairo_create");
            *(void **)&r.free_context = dlsym(b, "cairo_destroy");
            if (r.draw && r.unref && r.surface && r.flush && r.free_surface && r.context && r.free_context)
                *(void **)&r.open = dlsym(a, "rsvg_handle_new_from_file");
        }
    }
    if (!r.open) return 0;
    char p[1024];
    memcpy(p, path, path_len);
    p[path_len] = '\0';
    void *err = NULL, *svg = r.open(p, &err);
    if (!svg) return 0;                       /* the small error record is not worth freeing */
    memset(out, 0, (size_t)w * (size_t)h * 4);
    void *surf = r.surface((unsigned char *)out, 0 /* ARGB32 */, w, h, w * 4), *cr = r.context(surf);
    SvgBox box = { 0, 0, w, h };
    int ok = r.draw(svg, cr, &box, &err);
    r.free_context(cr);
    r.flush(surf);
    r.free_surface(surf);
    r.unref(svg);
    if (!ok) return 0;
    for (size_t i = 0; i < (size_t)w * (size_t)h; i++) {      /* cairo's colours are times alpha */
        uint32_t v = out[i], a = v >> 24;
        if (a == 0 || a == 255) continue;
        uint32_t R = ((v >> 16 & 255) * 255 + a / 2) / a, G = ((v >> 8 & 255) * 255 + a / 2) / a, B = ((v & 255) * 255 + a / 2) / a;
        out[i] = a << 24 | (R > 255 ? 255 : R) << 16 | (G > 255 ? 255 : G) << 8 | (B > 255 ? 255 : B);
    }
    return (uint32_t)(w * h);
}

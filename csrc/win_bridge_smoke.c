/*
 * Native Windows Win32/DWM + GDI ClearType bridge verification harness.
 * Built and executed in CI on `windows-latest` with `cl /W3 /WX /O2`.
 */

#include <assert.h>
#include <stdio.h>
#include <stdint.h>
#include "wl_client_bridge.h"
#include "gfx_bridge.h"

int main(void) {
    OssContext *ctx = oss_create(1u, 1920, 1080);
    assert(ctx != NULL);
    assert(oss_output_count(ctx) >= 1u);

    OssOutputInfo oi;
    uint8_t oname[64];
    assert(oss_output_info(ctx, 0u, &oi, oname, sizeof(oname)) == 0);
    assert(oi.width == 1920 && oi.height == 1080);

    uint32_t sid = oss_create_layer_surface(
        ctx, oi.id, OSS_LAYER_TOP,
        OSS_ANCHOR_TOP | OSS_ANCHOR_LEFT | OSS_ANCHOR_RIGHT,
        1920, 24, 24, 0, 0, 0, 0, OSS_KB_NONE,
        (const uint8_t *)"osmund-bar", 10u
    );
    assert(sid != 0u);

    uint32_t px[16] = { 0xFF040B1Cu };
    assert(oss_commit_frame(ctx, sid, px, 16u, 4, 4, 0, 0, 4, 4) == 0);

    uint8_t fbuf[64];
    uint32_t flen = oss_gfx_font_resolve((const uint8_t *)"Segoe UI", 8u, 400, 0, fbuf, sizeof(fbuf));
    assert(flen > 0u);

    int32_t tm[4] = { 0, 0, 0, 0 };
    assert(oss_gfx_text_measure(fbuf, flen, 14, (const uint8_t *)"OSmund Shell", 12u, tm, 4u) == 1);
    assert(tm[0] > 0 && tm[1] > 0);

    uint8_t alpha[256 * 256];
    int32_t gm[6] = { 0, 0, 0, 0, 0, 0 };
    assert(oss_gfx_glyph_render(fbuf, flen, 16, (uint32_t)'A', alpha, sizeof(alpha), gm, 6u) == 1);
    assert(gm[4] > 0);

    oss_destroy_surface(ctx, sid);
    oss_destroy(ctx);
    printf("win32-bridge-smoke: OK (text_w=%d, text_h=%d, glyph_adv=%d)\n", tm[0], tm[1], gm[4]);
    return 0;
}

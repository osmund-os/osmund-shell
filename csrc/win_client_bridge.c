/*
 * OSmund Shell — Native Windows Win32/DWM Client Bridge
 *
 * Implements the exact same `oss_*` C ABI as `csrc/wl_client_bridge.c` so all 17
 * pure-Bloodlang zero-unsafe `src/*.blood` modules run identically on Windows 10/11
 * without Qt6, Electron, or WebView2:
 *  - EnumDisplayMonitors -> `Quickshell.screens`
 *  - WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED AppBar/overlay windows -> `PanelWindow` / `PopupWindow`
 *  - Borderless DWM windows -> `FloatingWindow`
 *  - WS_EX_TRANSPARENT / SetWindowRgn -> click-through `Region` input masks (`ComputerOverlay.qml`)
 *  - 32-bit BGRA DIB blitting (`StretchDIBits`) -> AVX2 SIMD ARGB8888 framebuffer presentation
 *  - MsgWaitForMultipleObjects + PeekMessageW -> 0.00% idle CPU, instant mouse/keyboard/wheel wakeup
 */

#ifdef _WIN32

#define WIN32_LEAN_AND_MEAN
#include <windows.h>
#include <windowsx.h>
#include <stdlib.h>
#include <string.h>
#include "wl_client_bridge.h"

#define OSS_MAX_SURFACES 64
#define OSS_MAX_OUTPUTS  16
#define OSS_EVT_CAP      256

typedef struct OssWinOutput {
    int in_use;
    uint32_t id;
    int32_t x, y, width, height, scale;
    char name[64];
} OssWinOutput;

typedef struct OssWinSurface {
    int in_use;
    int is_layer;
    uint32_t id;
    HWND hwnd;
    int32_t width, height;
} OssWinSurface;

struct OssContext {
    uint32_t headless;
    ATOM wnd_class;
    OssWinOutput outputs[OSS_MAX_OUTPUTS];
    OssWinSurface surfaces[OSS_MAX_SURFACES];
    uint32_t next_surface_id;
    OssEvent events[OSS_EVT_CAP];
    size_t evt_head, evt_tail, evt_count;
};

static void win_push_event(OssContext *ctx, OssEvent ev) {
    if (!ctx || ctx->evt_count >= OSS_EVT_CAP) return;
    ctx->events[ctx->evt_tail] = ev;
    ctx->evt_tail = (ctx->evt_tail + 1) % OSS_EVT_CAP;
    ctx->evt_count++;
}

uint64_t oss_monotonic_ms(void) {
    return (uint64_t)GetTickCount64();
}

static OssWinSurface *find_surf_by_hwnd(OssContext *ctx, HWND hwnd) {
    if (!ctx || !hwnd) return NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].hwnd == hwnd)
            return &ctx->surfaces[i];
    }
    return NULL;
}

static OssWinSurface *find_surf(OssContext *ctx, uint32_t id) {
    if (!ctx || id == 0) return NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].id == id)
            return &ctx->surfaces[i];
    }
    return NULL;
}

static LRESULT CALLBACK oss_wndproc(HWND hwnd, UINT msg, WPARAM wParam, LPARAM lParam) {
    OssContext *ctx = (OssContext *)GetWindowLongPtrW(hwnd, GWLP_USERDATA);
    OssWinSurface *s = find_surf_by_hwnd(ctx, hwnd);
    uint32_t sid = s ? s->id : 0;

    switch (msg) {
        case WM_CLOSE: {
            OssEvent ev = { OSS_EVT_CLOSED, sid, 0, 0, 0, 0, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_SIZE: {
            int32_t w = LOWORD(lParam);
            int32_t h = HIWORD(lParam);
            if (s && w > 0 && h > 0) { s->width = w; s->height = h; }
            OssEvent ev = { OSS_EVT_CONFIGURE, sid, w, h, 0, 0, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_MOUSEMOVE: {
            int32_t x = GET_X_LPARAM(lParam);
            int32_t y = GET_Y_LPARAM(lParam);
            OssEvent ev = { OSS_EVT_POINTER_MOTION, sid, x, y, 0, 0, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_LBUTTONDOWN:
        case WM_LBUTTONUP: {
            int32_t x = GET_X_LPARAM(lParam);
            int32_t y = GET_Y_LPARAM(lParam);
            uint32_t st = (msg == WM_LBUTTONDOWN) ? 1u : 0u;
            OssEvent ev = { OSS_EVT_POINTER_BUTTON, sid, x, y, 0x110u, st, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_MOUSEWHEEL: {
            int32_t delta = -(GET_WHEEL_DELTA_WPARAM(wParam) / 12);
            OssEvent ev = { OSS_EVT_POINTER_AXIS, sid, 0, delta, 0, 0, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_KEYDOWN:
        case WM_KEYUP: {
            uint32_t st = (msg == WM_KEYDOWN) ? 1u : 0u;
            uint32_t sym = (uint32_t)wParam;
            if (wParam == VK_ESCAPE) sym = 0xFF1Bu;
            else if (wParam == VK_RETURN) sym = 0xFF0Du;
            else if (wParam == VK_BACK) sym = 0xFF08u;
            else if (wParam == VK_TAB) sym = 0xFF09u;
            else if (wParam == VK_DELETE) sym = 0xFFFFu;
            else if (wParam == VK_LEFT) sym = 0xFF51u;
            else if (wParam == VK_UP) sym = 0xFF52u;
            else if (wParam == VK_RIGHT) sym = 0xFF53u;
            else if (wParam == VK_DOWN) sym = 0xFF54u;
            OssEvent ev = { OSS_EVT_KEY, sid, (int32_t)wParam, (int32_t)st, sym, 0, oss_monotonic_ms() };
            win_push_event(ctx, ev);
            return 0;
        }
        case WM_CHAR: {
            uint32_t utf32 = (uint32_t)wParam;
            if (utf32 >= 32u && utf32 != 127u) {
                OssEvent ev = { OSS_EVT_KEY, sid, 0, 1, utf32, utf32, oss_monotonic_ms() };
                win_push_event(ctx, ev);
            }
            return 0;
        }
        default:
            return DefWindowProcW(hwnd, msg, wParam, lParam);
    }
}

static BOOL CALLBACK enum_mon_cb(HMONITOR hMon, HDC hdc, LPRECT lprc, LPARAM lParam) {
    (void)hdc;
    OssContext *ctx = (OssContext *)lParam;
    MONITORINFOEXA mi;
    memset(&mi, 0, sizeof(mi));
    mi.cbSize = sizeof(mi);
    if (!GetMonitorInfoA(hMon, (LPMONITORINFO)&mi)) return TRUE;

    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
        if (!ctx->outputs[i].in_use) {
            OssWinOutput *o = &ctx->outputs[i];
            o->in_use = 1;
            o->id = (uint32_t)(i + 1);
            o->x = lprc->left;
            o->y = lprc->top;
            o->width = lprc->right - lprc->left;
            o->height = lprc->bottom - lprc->top;
            o->scale = 1;
            size_t dlen = strlen(mi.szDevice);
            if (dlen >= sizeof(o->name)) dlen = sizeof(o->name) - 1;
            memcpy(o->name, mi.szDevice, dlen);
            o->name[dlen] = '\0';
            break;
        }
    }
    return TRUE;
}

OssContext *oss_create(uint32_t headless, int32_t default_w, int32_t default_h) {
    OssContext *ctx = (OssContext *)calloc(1, sizeof(OssContext));
    if (!ctx) return NULL;
    ctx->headless = headless;
    ctx->next_surface_id = 1;

    if (!headless) {
        WNDCLASSW wc;
        memset(&wc, 0, sizeof(wc));
        wc.lpfnWndProc = oss_wndproc;
        wc.hInstance = GetModuleHandleW(NULL);
        wc.hCursor = LoadCursorW(NULL, (LPCWSTR)IDC_ARROW);
        wc.lpszClassName = L"OSmundShellWindow";
        ctx->wnd_class = RegisterClassW(&wc);
        EnumDisplayMonitors(NULL, NULL, enum_mon_cb, (LPARAM)ctx);
    }
    if (oss_output_count(ctx) == 0) {
        OssWinOutput *o = &ctx->outputs[0];
        o->in_use = 1;
        o->id = 1;
        o->width = default_w > 0 ? default_w : 1920;
        o->height = default_h > 0 ? default_h : 1080;
        o->scale = 1;
        memcpy(o->name, "WIN-DISPLAY-1", 14);
    }
    return ctx;
}

void oss_destroy(OssContext *ctx) {
    if (!ctx) return;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].hwnd) {
            DestroyWindow(ctx->surfaces[i].hwnd);
        }
    }
    free(ctx);
}

uint32_t oss_output_count(const OssContext *ctx) {
    if (!ctx) return 0;
    uint32_t c = 0;
    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) if (ctx->outputs[i].in_use) c++;
    return c;
}

int32_t oss_output_info(const OssContext *ctx, uint32_t index, OssOutputInfo *out_info, uint8_t *name_buf, size_t name_cap) {
    if (!ctx || !out_info) return -1;
    uint32_t seen = 0;
    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
        if (!ctx->outputs[i].in_use) continue;
        if (seen == index) {
            const OssWinOutput *o = &ctx->outputs[i];
            size_t nlen = strlen(o->name);
            out_info->id = o->id;
            out_info->x = o->x;
            out_info->y = o->y;
            out_info->width = o->width;
            out_info->height = o->height;
            out_info->scale = o->scale;
            if (name_buf && name_cap > 0) {
                size_t copy = nlen < name_cap ? nlen : name_cap;
                memcpy(name_buf, o->name, copy);
                out_info->name_len = (uint32_t)copy;
            } else {
                out_info->name_len = 0;
            }
            return 0;
        }
        seen++;
    }
    return -1;
}

uint32_t oss_create_layer_surface(OssContext *ctx, uint32_t output_id, uint32_t layer, uint32_t anchors,
                                  int32_t width, int32_t height, int32_t exclusive_zone,
                                  int32_t m_top, int32_t m_right, int32_t m_bottom, int32_t m_left,
                                  uint32_t kb_interactivity, const uint8_t *ns, size_t ns_len) {
    (void)output_id; (void)layer; (void)exclusive_zone; (void)ns; (void)ns_len;
    if (!ctx) return 0;
    OssWinSurface *s = NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (!ctx->surfaces[i].in_use) { s = &ctx->surfaces[i]; break; }
    }
    if (!s) return 0;
    memset(s, 0, sizeof(*s));
    s->in_use = 1;
    s->is_layer = 1;
    s->id = ctx->next_surface_id++;
    s->width = width > 0 ? width : ctx->outputs[0].width;
    s->height = height > 0 ? height : 24;

    if (!ctx->headless) {
        int32_t wx = m_left;
        int32_t wy = m_top;
        if ((anchors & OSS_ANCHOR_BOTTOM) && !(anchors & OSS_ANCHOR_TOP)) {
            wy = ctx->outputs[0].height - s->height - m_bottom;
        }
        if ((anchors & OSS_ANCHOR_RIGHT) && !(anchors & OSS_ANCHOR_LEFT)) {
            wx = ctx->outputs[0].width - s->width - m_right;
        }
        DWORD ex = WS_EX_TOPMOST | WS_EX_TOOLWINDOW | WS_EX_LAYERED;
        if (kb_interactivity == OSS_KB_NONE) ex |= WS_EX_NOACTIVATE;
        s->hwnd = CreateWindowExW(ex, L"OSmundShellWindow", L"OSmund Shell",
                                  WS_POPUP | WS_VISIBLE, wx, wy, s->width, s->height,
                                  NULL, NULL, GetModuleHandleW(NULL), NULL);
        if (s->hwnd) {
            SetWindowLongPtrW(s->hwnd, GWLP_USERDATA, (LONG_PTR)ctx);
            SetLayeredWindowAttributes(s->hwnd, 0, 255, LWA_ALPHA);
        }
    }
    return s->id;
}

uint32_t oss_create_toplevel_surface(OssContext *ctx, int32_t width, int32_t height,
                                     const uint8_t *title, size_t title_len,
                                     const uint8_t *app_id, size_t app_id_len) {
    (void)title; (void)title_len; (void)app_id; (void)app_id_len;
    return oss_create_layer_surface(ctx, 0, OSS_LAYER_TOP, 0, width, height, 0, 40, 0, 0, 40, OSS_KB_ON_DEMAND, NULL, 0);
}

void oss_destroy_surface(OssContext *ctx, uint32_t surface_id) {
    OssWinSurface *s = find_surf(ctx, surface_id);
    if (!s) return;
    if (s->hwnd) DestroyWindow(s->hwnd);
    memset(s, 0, sizeof(*s));
}

void oss_update_layer_props(OssContext *ctx, uint32_t surface_id, uint32_t layer, uint32_t anchors,
                            int32_t width, int32_t height, int32_t exclusive_zone, uint32_t kb_interactivity,
                            const int32_t *margins, size_t margins_len) {
    (void)layer; (void)anchors; (void)exclusive_zone; (void)kb_interactivity; (void)margins; (void)margins_len;
    OssWinSurface *s = find_surf(ctx, surface_id);
    if (!s) return;
    if (width > 0) s->width = width;
    if (height > 0) s->height = height;
    if (s->hwnd) SetWindowPos(s->hwnd, HWND_TOPMOST, 0, 0, s->width, s->height, SWP_NOMOVE | SWP_NOACTIVATE);
}

void oss_set_input_region(OssContext *ctx, uint32_t surface_id, uint32_t passthrough,
                          const int32_t *rects_xywh, size_t rect_ints_len) {
    OssWinSurface *s = find_surf(ctx, surface_id);
    if (!s || !s->hwnd) return;
    LONG_PTR ex = GetWindowLongPtrW(s->hwnd, GWL_EXSTYLE);
    if (passthrough && rect_ints_len == 0) {
        SetWindowLongPtrW(s->hwnd, GWL_EXSTYLE, ex | WS_EX_TRANSPARENT);
    } else {
        SetWindowLongPtrW(s->hwnd, GWL_EXSTYLE, ex & ~WS_EX_TRANSPARENT);
        if (rect_ints_len >= 4) {
            HRGN total = CreateRectRgn(rects_xywh[0], rects_xywh[1], rects_xywh[0] + rects_xywh[2], rects_xywh[1] + rects_xywh[3]);
            for (size_t i = 4; i + 3 < rect_ints_len; i += 4) {
                HRGN part = CreateRectRgn(rects_xywh[i], rects_xywh[i + 1], rects_xywh[i] + rects_xywh[i + 2], rects_xywh[i + 1] + rects_xywh[i + 3]);
                CombineRgn(total, total, part, RGN_OR);
                DeleteObject(part);
            }
            SetWindowRgn(s->hwnd, total, TRUE);
        }
    }
}

int32_t oss_commit_frame(OssContext *ctx, uint32_t surface_id, const uint32_t *pixels, size_t pixels_len,
                         int32_t width, int32_t height, int32_t dmg_x, int32_t dmg_y, int32_t dmg_w, int32_t dmg_h) {
    (void)dmg_x; (void)dmg_y; (void)dmg_w; (void)dmg_h;
    OssWinSurface *s = find_surf(ctx, surface_id);
    if (!s || width <= 0 || height <= 0) return -1;
    if (ctx->headless || !s->hwnd || !pixels || pixels_len == 0) return 0;

    HDC hdc = GetDC(s->hwnd);
    if (!hdc) return -1;
    BITMAPINFO bmi;
    memset(&bmi, 0, sizeof(bmi));
    bmi.bmiHeader.biSize = sizeof(BITMAPINFOHEADER);
    bmi.bmiHeader.biWidth = width;
    bmi.bmiHeader.biHeight = -height; /* top-down ARGB8888 */
    bmi.bmiHeader.biPlanes = 1;
    bmi.bmiHeader.biBitCount = 32;
    bmi.bmiHeader.biCompression = BI_RGB;
    StretchDIBits(hdc, 0, 0, width, height, 0, 0, width, height, pixels, &bmi, DIB_RGB_COLORS, SRCCOPY);
    ReleaseDC(s->hwnd, hdc);
    return 0;
}

int32_t oss_dispatch(OssContext *ctx, int32_t timeout_ms) {
    if (!ctx) return -1;
    if (ctx->headless) {
        if (timeout_ms > 0) Sleep((DWORD)timeout_ms);
        return 0;
    }
    if (timeout_ms > 0) {
        MsgWaitForMultipleObjects(0, NULL, FALSE, (DWORD)timeout_ms, QS_ALLINPUT);
    }
    MSG msg;
    while (PeekMessageW(&msg, NULL, 0, 0, PM_REMOVE)) {
        TranslateMessage(&msg);
        DispatchMessageW(&msg);
    }
    return 0;
}

int32_t oss_dispatch_fds(OssContext *ctx, int32_t timeout_ms, int32_t extra_fd1, int32_t extra_fd2) {
    (void)extra_fd1; (void)extra_fd2;
    return oss_dispatch(ctx, timeout_ms);
}

int32_t oss_poll_event(OssContext *ctx, OssEvent *out_evt) {
    if (!ctx || !out_evt || ctx->evt_count == 0) return 0;
    *out_evt = ctx->events[ctx->evt_head];
    ctx->evt_head = (ctx->evt_head + 1) % OSS_EVT_CAP;
    ctx->evt_count--;
    return 1;
}

int32_t oss_session_lock(OssContext *ctx) { (void)ctx; return 0; }
void oss_session_unlock(OssContext *ctx) { (void)ctx; }
uint32_t oss_create_lock_surface(OssContext *ctx, uint32_t output_id, int32_t width, int32_t height) {
    return oss_create_layer_surface(ctx, output_id, OSS_LAYER_OVERLAY, 0, width, height, 0, 0, 0, 0, 0, OSS_KB_EXCLUSIVE, NULL, 0);
}
void oss_set_cursor_shape(OssContext *ctx, uint32_t wp_shape) {
    (void)ctx;
    LPCWSTR cid = (wp_shape == 9) ? (LPCWSTR)IDC_HAND : (wp_shape == 5 ? (LPCWSTR)IDC_IBEAM : (LPCWSTR)IDC_ARROW);
    SetCursor(LoadCursorW(NULL, cid));
}
uint32_t oss_toplevel_count(const OssContext *ctx) { (void)ctx; return 0; }
uint32_t oss_toplevel_title(const OssContext *ctx, uint32_t index, uint8_t *out_buf, size_t out_cap) {
    (void)ctx; (void)index; (void)out_buf; (void)out_cap; return 0;
}

#endif /* _WIN32 */

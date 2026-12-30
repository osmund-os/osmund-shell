#include "wl_client_bridge.h"

#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/syscall.h>
#include <time.h>
#include <unistd.h>
#include <wayland-client.h>
#include <xkbcommon/xkbcommon.h>

#include "xdg-shell-client-protocol.h"
#include "wlr-layer-shell-unstable-v1-client-protocol.h"
#include "ext-session-lock-v1-client-protocol.h"
#include "cursor-shape-v1-client-protocol.h"
#include "ext-foreign-toplevel-list-v1-client-protocol.h"

#define OSS_MAX_SURFACES  64
#define OSS_MAX_OUTPUTS   16
#define OSS_MAX_TOPLEVELS 64
#define OSS_EVT_CAP       256

typedef struct OssToplevel {
    int in_use;
    struct ext_foreign_toplevel_handle_v1 *handle;
    char title[128];
    char app_id[128];
} OssToplevel;

typedef struct OssOutput {
    int in_use;
    uint32_t id;
    uint32_t global_name;
    struct wl_output *wl_out;
    int32_t x, y, width, height, scale;
    char name[64];
} OssOutput;

typedef struct OssShmSlot {
    int fd;
    size_t size;
    uint32_t *data;
    struct wl_shm_pool *pool;
    struct wl_buffer *buffer;
    int32_t w, h;
    int busy;
} OssShmSlot;

typedef struct OssSurface {
    int in_use;
    int is_layer;
    uint32_t id;
    struct wl_surface *wl_surf;
    struct zwlr_layer_surface_v1 *layer_surf;
    struct xdg_surface *xdg_surf;
    struct xdg_toplevel *xdg_top;
    struct ext_session_lock_surface_v1 *lock_surf;
    int32_t width, height;
    int configured;
    OssShmSlot slots[2];
    int next_slot;
} OssSurface;

struct OssContext {
    uint32_t headless;
    struct wl_display *display;
    struct wl_registry *registry;
    struct wl_compositor *compositor;
    struct wl_shm *shm;
    struct wl_seat *seat;
    struct wl_pointer *pointer;
    struct wl_keyboard *keyboard;
    struct zwlr_layer_shell_v1 *layer_shell;
    struct xdg_wm_base *xdg_wm_base;
    struct ext_session_lock_manager_v1 *lock_mgr;
    struct ext_session_lock_v1 *session_lock;
    struct wp_cursor_shape_manager_v1 *cursor_shape_mgr;
    struct wp_cursor_shape_device_v1 *cursor_shape_dev;
    struct ext_foreign_toplevel_list_v1 *toplevel_list;
    struct xkb_context *xkb_ctx;
    struct xkb_keymap *xkb_keymap;
    struct xkb_state *xkb_state;

    OssOutput outputs[OSS_MAX_OUTPUTS];
    OssSurface surfaces[OSS_MAX_SURFACES];
    OssToplevel toplevels[OSS_MAX_TOPLEVELS];
    uint32_t next_surface_id;
    uint32_t pointer_surface_id;
    uint32_t pointer_enter_serial;
    uint32_t keyboard_surface_id;
    int32_t pointer_x, pointer_y;

    OssEvent events[OSS_EVT_CAP];
    size_t evt_head, evt_tail, evt_count;
};

static void push_event(OssContext *ctx, OssEvent ev) {
    if (!ctx || ctx->evt_count >= OSS_EVT_CAP) return;
    ctx->events[ctx->evt_tail] = ev;
    ctx->evt_tail = (ctx->evt_tail + 1) % OSS_EVT_CAP;
    ctx->evt_count++;
}

uint64_t oss_monotonic_ms(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000ull + (uint64_t)(ts.tv_nsec / 1000000ull);
}

/* Wall clock minus the monotonic clock: add it to monotonic time to get Unix time */
int64_t oss_wall_offset_ms(void) {
    struct timespec w, m;
    clock_gettime(CLOCK_MONOTONIC, &m);
    clock_gettime(CLOCK_REALTIME, &w);
    return ((int64_t)w.tv_sec - (int64_t)m.tv_sec) * 1000 + ((int64_t)w.tv_nsec - (int64_t)m.tv_nsec) / 1000000;
}

/* Local time minus UTC, now (follows summer time and a changed /etc/localtime) */
int64_t oss_tz_offset_ms(void) {
    time_t t = time(NULL);
    struct tm tmv;
    tzset();
    if (!localtime_r(&t, &tmv)) return 0;
    return (int64_t)tmv.tm_gmtoff * 1000;
}

static OssSurface *find_surface_by_wl(OssContext *ctx, struct wl_surface *wl) {
    if (!ctx || !wl) return NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].wl_surf == wl)
            return &ctx->surfaces[i];
    }
    return NULL;
}

static OssSurface *find_surface(OssContext *ctx, uint32_t id) {
    if (!ctx || id == 0) return NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].id == id)
            return &ctx->surfaces[i];
    }
    return NULL;
}

static void shm_slot_free(OssShmSlot *s) {
    if (!s) return;
    if (s->buffer) { wl_buffer_destroy(s->buffer); s->buffer = NULL; }
    if (s->pool) { wl_shm_pool_destroy(s->pool); s->pool = NULL; }
    if (s->data && s->size > 0) { munmap(s->data, s->size); s->data = NULL; }
    if (s->fd >= 0) { close(s->fd); s->fd = -1; }
    s->size = 0;
    s->w = 0;
    s->h = 0;
    s->busy = 0;
}

static void buf_release(void *data, struct wl_buffer *buf) {
    (void)buf;
    OssShmSlot *slot = (OssShmSlot *)data;
    if (slot) slot->busy = 0;
}

static const struct wl_buffer_listener g_buf_listener = {
    .release = buf_release,
};

static int create_memfd_file(size_t size) {
    int fd = -1;
#ifdef __NR_memfd_create
    fd = (int)syscall(__NR_memfd_create, "osmund-shell-shm", (unsigned int)1u /* MFD_CLOEXEC */);
#endif
    if (fd < 0) {
        char tmpl[] = "/tmp/osmund-shell-shm-XXXXXX";
        fd = mkstemp(tmpl);
        if (fd >= 0) unlink(tmpl);
    }
    if (fd < 0) return -1;
    if (ftruncate(fd, (off_t)size) < 0) {
        close(fd);
        return -1;
    }
    return fd;
}

static int shm_slot_ensure(OssContext *ctx, OssShmSlot *s, int32_t w, int32_t h) {
    if (w <= 0 || h <= 0) return -1;
    size_t needed = (size_t)w * (size_t)h * 4u;
    if (s->buffer && s->w == w && s->h == h && s->size >= needed) {
        return 0;
    }
    shm_slot_free(s);
    int fd = create_memfd_file(needed);
    if (fd < 0) return -1;
    void *ptr = mmap(NULL, needed, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (ptr == MAP_FAILED) {
        close(fd);
        return -1;
    }
    s->fd = fd;
    s->size = needed;
    s->data = (uint32_t *)ptr;
    s->w = w;
    s->h = h;
    s->busy = 0;
    if (ctx->shm) {
        s->pool = wl_shm_create_pool(ctx->shm, fd, (int32_t)needed);
        if (!s->pool) { shm_slot_free(s); return -1; }
        s->buffer = wl_shm_pool_create_buffer(s->pool, 0, w, h, w * 4, WL_SHM_FORMAT_ARGB8888);
        if (!s->buffer) { shm_slot_free(s); return -1; }
        wl_buffer_add_listener(s->buffer, &g_buf_listener, s);
    }
    return 0;
}

/* Output listener */
static void out_geometry(void *data, struct wl_output *o, int32_t x, int32_t y,
                         int32_t pw, int32_t ph, int32_t sub, const char *make,
                         const char *model, int32_t tr) {
    (void)o; (void)pw; (void)ph; (void)sub; (void)make; (void)model; (void)tr;
    OssOutput *out = (OssOutput *)data;
    out->x = x;
    out->y = y;
}
static void out_mode(void *data, struct wl_output *o, uint32_t flags, int32_t w, int32_t h, int32_t r) {
    (void)o; (void)r;
    OssOutput *out = (OssOutput *)data;
    if (flags & WL_OUTPUT_MODE_CURRENT) {
        out->width = w;
        out->height = h;
    }
}
static void out_done(void *data, struct wl_output *o) { (void)data; (void)o; }
static void out_scale(void *data, struct wl_output *o, int32_t factor) {
    (void)o;
    OssOutput *out = (OssOutput *)data;
    out->scale = factor > 0 ? factor : 1;
}
static void out_name(void *data, struct wl_output *o, const char *name) {
    (void)o;
    OssOutput *out = (OssOutput *)data;
    if (name) {
        strncpy(out->name, name, sizeof(out->name) - 1);
        out->name[sizeof(out->name) - 1] = '\0';
    }
}
static void out_desc(void *data, struct wl_output *o, const char *d) { (void)data; (void)o; (void)d; }

static const struct wl_output_listener g_out_listener = {
    .geometry = out_geometry,
    .mode = out_mode,
    .done = out_done,
    .scale = out_scale,
    .name = out_name,
    .description = out_desc,
};

/* Pointer listener */
static void ptr_enter(void *data, struct wl_pointer *p, uint32_t serial,
                      struct wl_surface *surface, wl_fixed_t sx, wl_fixed_t sy) {
    (void)p;
    OssContext *ctx = (OssContext *)data;
    ctx->pointer_enter_serial = serial;
    OssSurface *s = find_surface_by_wl(ctx, surface);
    if (!s) return;
    ctx->pointer_surface_id = s->id;
    ctx->pointer_x = wl_fixed_to_int(sx);
    ctx->pointer_y = wl_fixed_to_int(sy);
    OssEvent ev = { OSS_EVT_POINTER_ENTER, s->id, ctx->pointer_x, ctx->pointer_y, 0, 0, oss_monotonic_ms() };
    push_event(ctx, ev);
}
static void ptr_leave(void *data, struct wl_pointer *p, uint32_t serial, struct wl_surface *surface) {
    (void)p; (void)serial;
    OssContext *ctx = (OssContext *)data;
    OssSurface *s = find_surface_by_wl(ctx, surface);
    uint32_t sid = s ? s->id : ctx->pointer_surface_id;
    ctx->pointer_surface_id = 0;
    OssEvent ev = { OSS_EVT_POINTER_LEAVE, sid, 0, 0, 0, 0, oss_monotonic_ms() };
    push_event(ctx, ev);
}
static void ptr_motion(void *data, struct wl_pointer *p, uint32_t time, wl_fixed_t sx, wl_fixed_t sy) {
    (void)p;
    OssContext *ctx = (OssContext *)data;
    ctx->pointer_x = wl_fixed_to_int(sx);
    ctx->pointer_y = wl_fixed_to_int(sy);
    OssEvent ev = { OSS_EVT_POINTER_MOTION, ctx->pointer_surface_id, ctx->pointer_x, ctx->pointer_y, 0, 0, time };
    push_event(ctx, ev);
}
static void ptr_button(void *data, struct wl_pointer *p, uint32_t serial, uint32_t time,
                       uint32_t button, uint32_t state) {
    (void)p; (void)serial;
    OssContext *ctx = (OssContext *)data;
    OssEvent ev = { OSS_EVT_POINTER_BUTTON, ctx->pointer_surface_id, ctx->pointer_x, ctx->pointer_y, button, state, time };
    push_event(ctx, ev);
}
static void ptr_axis(void *data, struct wl_pointer *p, uint32_t time, uint32_t axis, wl_fixed_t val) {
    (void)p;
    OssContext *ctx = (OssContext *)data;
    OssEvent ev = { OSS_EVT_POINTER_AXIS, ctx->pointer_surface_id, (int32_t)axis, wl_fixed_to_int(val), 0, 0, time };
    push_event(ctx, ev);
}
static void ptr_frame(void *d, struct wl_pointer *p) { (void)d;(void)p; }
static void ptr_axis_src(void *d, struct wl_pointer *p, uint32_t s) { (void)d;(void)p;(void)s; }
static void ptr_axis_stop(void *d, struct wl_pointer *p, uint32_t t, uint32_t a) { (void)d;(void)p;(void)t;(void)a; }
static void ptr_axis_disc(void *d, struct wl_pointer *p, uint32_t a, int32_t v) { (void)d;(void)p;(void)a;(void)v; }

static const struct wl_pointer_listener g_ptr_listener = {
    .enter = ptr_enter, .leave = ptr_leave, .motion = ptr_motion, .button = ptr_button,
    .axis = ptr_axis, .frame = ptr_frame, .axis_source = ptr_axis_src,
    .axis_stop = ptr_axis_stop, .axis_discrete = ptr_axis_disc,
};

/* Keyboard listener */
static void kb_keymap(void *data, struct wl_keyboard *kb, uint32_t format, int32_t fd, uint32_t size) {
    (void)kb;
    OssContext *ctx = (OssContext *)data;
    if (format != WL_KEYBOARD_KEYMAP_FORMAT_XKB_V1) { close(fd); return; }
    char *map = mmap(NULL, size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (map == MAP_FAILED) return;
    if (ctx->xkb_state) { xkb_state_unref(ctx->xkb_state); ctx->xkb_state = NULL; }
    if (ctx->xkb_keymap) { xkb_keymap_unref(ctx->xkb_keymap); ctx->xkb_keymap = NULL; }
    ctx->xkb_keymap = xkb_keymap_new_from_string(ctx->xkb_ctx, map, XKB_KEYMAP_FORMAT_TEXT_V1, XKB_KEYMAP_COMPILE_NO_FLAGS);
    munmap(map, size);
    if (ctx->xkb_keymap) ctx->xkb_state = xkb_state_new(ctx->xkb_keymap);
}
static void kb_enter(void *data, struct wl_keyboard *kb, uint32_t serial, struct wl_surface *surface, struct wl_array *keys) {
    (void)kb; (void)serial; (void)keys;
    OssContext *ctx = (OssContext *)data;
    OssSurface *s = find_surface_by_wl(ctx, surface);
    ctx->keyboard_surface_id = s ? s->id : 0;
}
static void kb_leave(void *data, struct wl_keyboard *kb, uint32_t serial, struct wl_surface *surface) {
    (void)kb; (void)serial; (void)surface;
    OssContext *ctx = (OssContext *)data;
    ctx->keyboard_surface_id = 0;
}
static void kb_key(void *data, struct wl_keyboard *kb, uint32_t serial, uint32_t time, uint32_t key, uint32_t state) {
    (void)kb; (void)serial;
    OssContext *ctx = (OssContext *)data;
    uint32_t sym = 0;
    uint32_t utf32 = 0;
    if (ctx->xkb_state) {
        sym = (uint32_t)xkb_state_key_get_one_sym(ctx->xkb_state, key + 8u);
        utf32 = xkb_state_key_get_utf32(ctx->xkb_state, key + 8u);
    }
    OssEvent ev = { OSS_EVT_KEY, ctx->keyboard_surface_id, (int32_t)key, (int32_t)state, sym, utf32, time };
    push_event(ctx, ev);
}
static void kb_modifiers(void *data, struct wl_keyboard *kb, uint32_t serial,
                         uint32_t dep, uint32_t lat, uint32_t lock, uint32_t grp) {
    (void)kb; (void)serial;
    OssContext *ctx = (OssContext *)data;
    if (ctx->xkb_state) xkb_state_update_mask(ctx->xkb_state, dep, lat, lock, 0, 0, grp);
}
static void kb_repeat(void *d, struct wl_keyboard *k, int32_t r, int32_t dl) { (void)d;(void)k;(void)r;(void)dl; }

static const struct wl_keyboard_listener g_kb_listener = {
    .keymap = kb_keymap, .enter = kb_enter, .leave = kb_leave,
    .key = kb_key, .modifiers = kb_modifiers, .repeat_info = kb_repeat,
};

static void seat_caps(void *data, struct wl_seat *seat, uint32_t caps) {
    OssContext *ctx = (OssContext *)data;
    if ((caps & WL_SEAT_CAPABILITY_POINTER) && !ctx->pointer) {
        ctx->pointer = wl_seat_get_pointer(seat);
        wl_pointer_add_listener(ctx->pointer, &g_ptr_listener, ctx);
    }
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !ctx->keyboard) {
        ctx->keyboard = wl_seat_get_keyboard(seat);
        wl_keyboard_add_listener(ctx->keyboard, &g_kb_listener, ctx);
    }
}
static void seat_name(void *d, struct wl_seat *s, const char *n) { (void)d;(void)s;(void)n; }
static const struct wl_seat_listener g_seat_listener = { .capabilities = seat_caps, .name = seat_name };

static void xdg_ping(void *data, struct xdg_wm_base *wm, uint32_t serial) {
    (void)data;
    xdg_wm_base_pong(wm, serial);
}
static const struct xdg_wm_base_listener g_xdg_wm_listener = { .ping = xdg_ping };

static void tl_handle_closed(void *data, struct ext_foreign_toplevel_handle_v1 *h) {
    OssToplevel *t = (OssToplevel *)data;
    if (t) { t->in_use = 0; t->handle = NULL; }
    ext_foreign_toplevel_handle_v1_destroy(h);
}
static void tl_handle_done(void *d, struct ext_foreign_toplevel_handle_v1 *h) { (void)d; (void)h; }
static void tl_handle_title(void *data, struct ext_foreign_toplevel_handle_v1 *h, const char *title) {
    (void)h;
    OssToplevel *t = (OssToplevel *)data;
    if (t && title) snprintf(t->title, sizeof(t->title), "%s", title);
}
static void tl_handle_app_id(void *data, struct ext_foreign_toplevel_handle_v1 *h, const char *app_id) {
    (void)h;
    OssToplevel *t = (OssToplevel *)data;
    if (t && app_id) snprintf(t->app_id, sizeof(t->app_id), "%s", app_id);
}
static void tl_handle_ident(void *d, struct ext_foreign_toplevel_handle_v1 *h, const char *id) { (void)d; (void)h; (void)id; }
static const struct ext_foreign_toplevel_handle_v1_listener g_tl_handle_listener = {
    .closed = tl_handle_closed, .done = tl_handle_done, .title = tl_handle_title,
    .app_id = tl_handle_app_id, .identifier = tl_handle_ident,
};
static void tl_list_toplevel(void *data, struct ext_foreign_toplevel_list_v1 *l, struct ext_foreign_toplevel_handle_v1 *h) {
    (void)l;
    OssContext *ctx = (OssContext *)data;
    for (int i = 0; i < OSS_MAX_TOPLEVELS; i++) {
        if (!ctx->toplevels[i].in_use) {
            memset(&ctx->toplevels[i], 0, sizeof(OssToplevel));
            ctx->toplevels[i].in_use = 1;
            ctx->toplevels[i].handle = h;
            ext_foreign_toplevel_handle_v1_add_listener(h, &g_tl_handle_listener, &ctx->toplevels[i]);
            return;
        }
    }
    ext_foreign_toplevel_handle_v1_destroy(h);
}
static void tl_list_finished(void *d, struct ext_foreign_toplevel_list_v1 *l) { (void)d; (void)l; }
static const struct ext_foreign_toplevel_list_v1_listener g_tl_list_listener = {
    .toplevel = tl_list_toplevel, .finished = tl_list_finished,
};

static void reg_global(void *data, struct wl_registry *reg, uint32_t name, const char *iface, uint32_t ver) {
    OssContext *ctx = (OssContext *)data;
    if (strcmp(iface, wl_compositor_interface.name) == 0) {
        ctx->compositor = wl_registry_bind(reg, name, &wl_compositor_interface, ver < 4 ? ver : 4);
    } else if (strcmp(iface, wl_shm_interface.name) == 0) {
        ctx->shm = wl_registry_bind(reg, name, &wl_shm_interface, 1);
    } else if (strcmp(iface, wl_seat_interface.name) == 0 && !ctx->seat) {
        ctx->seat = wl_registry_bind(reg, name, &wl_seat_interface, ver < 5 ? ver : 5);
        wl_seat_add_listener(ctx->seat, &g_seat_listener, ctx);
    } else if (strcmp(iface, zwlr_layer_shell_v1_interface.name) == 0) {
        ctx->layer_shell = wl_registry_bind(reg, name, &zwlr_layer_shell_v1_interface, ver < 4 ? ver : 4);
    } else if (strcmp(iface, xdg_wm_base_interface.name) == 0) {
        ctx->xdg_wm_base = wl_registry_bind(reg, name, &xdg_wm_base_interface, ver < 2 ? ver : 2);
        xdg_wm_base_add_listener(ctx->xdg_wm_base, &g_xdg_wm_listener, ctx);
    } else if (strcmp(iface, ext_session_lock_manager_v1_interface.name) == 0) {
        ctx->lock_mgr = wl_registry_bind(reg, name, &ext_session_lock_manager_v1_interface, 1);
    } else if (strcmp(iface, wp_cursor_shape_manager_v1_interface.name) == 0) {
        ctx->cursor_shape_mgr = wl_registry_bind(reg, name, &wp_cursor_shape_manager_v1_interface, 1);
    } else if (strcmp(iface, ext_foreign_toplevel_list_v1_interface.name) == 0 && !ctx->toplevel_list) {
        ctx->toplevel_list = wl_registry_bind(reg, name, &ext_foreign_toplevel_list_v1_interface, 1);
        ext_foreign_toplevel_list_v1_add_listener(ctx->toplevel_list, &g_tl_list_listener, ctx);
    } else if (strcmp(iface, wl_output_interface.name) == 0) {
        for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
            if (!ctx->outputs[i].in_use) {
                OssOutput *o = &ctx->outputs[i];
                memset(o, 0, sizeof(*o));
                o->in_use = 1;
                o->id = (uint32_t)(i + 1);
                o->global_name = name;
                o->width = 1920;
                o->height = 1080;
                o->scale = 1;
                snprintf(o->name, sizeof(o->name), "WL-%d", i + 1);
                o->wl_out = wl_registry_bind(reg, name, &wl_output_interface, ver < 4 ? ver : 4);
                wl_output_add_listener(o->wl_out, &g_out_listener, o);
                break;
            }
        }
    }
}
static void reg_remove(void *data, struct wl_registry *reg, uint32_t name) {
    (void)data; (void)reg; (void)name;
}
static const struct wl_registry_listener g_reg_listener = { .global = reg_global, .global_remove = reg_remove };

/* Layer surface listener */
typedef struct LayerCbCtx { OssContext *ctx; uint32_t sid; } LayerCbCtx;

static void layer_configure(void *data, struct zwlr_layer_surface_v1 *ls, uint32_t serial, uint32_t w, uint32_t h) {
    OssContext *ctx = (OssContext *)data;
    zwlr_layer_surface_v1_ack_configure(ls, serial);
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].layer_surf == ls) {
            if (w > 0) ctx->surfaces[i].width = (int32_t)w;
            if (h > 0) ctx->surfaces[i].height = (int32_t)h;
            ctx->surfaces[i].configured = 1;
            OssEvent ev = { OSS_EVT_CONFIGURE, ctx->surfaces[i].id, ctx->surfaces[i].width, ctx->surfaces[i].height, serial, 0, oss_monotonic_ms() };
            push_event(ctx, ev);
            break;
        }
    }
}
static void layer_closed(void *data, struct zwlr_layer_surface_v1 *ls) {
    OssContext *ctx = (OssContext *)data;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].layer_surf == ls) {
            OssEvent ev = { OSS_EVT_CLOSED, ctx->surfaces[i].id, 0, 0, 0, 0, oss_monotonic_ms() };
            push_event(ctx, ev);
            break;
        }
    }
}
static const struct zwlr_layer_surface_v1_listener g_layer_listener = {
    .configure = layer_configure,
    .closed = layer_closed,
};

static void xdg_surf_configure(void *data, struct xdg_surface *xs, uint32_t serial) {
    OssContext *ctx = (OssContext *)data;
    xdg_surface_ack_configure(xs, serial);
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].xdg_surf == xs) {
            ctx->surfaces[i].configured = 1;
            OssEvent ev = { OSS_EVT_CONFIGURE, ctx->surfaces[i].id, ctx->surfaces[i].width, ctx->surfaces[i].height, serial, 0, oss_monotonic_ms() };
            push_event(ctx, ev);
            break;
        }
    }
}
static const struct xdg_surface_listener g_xdg_surf_listener = { .configure = xdg_surf_configure };

static void xdg_top_configure(void *data, struct xdg_toplevel *xt, int32_t w, int32_t h, struct wl_array *states) {
    (void)states;
    OssContext *ctx = (OssContext *)data;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].xdg_top == xt) {
            if (w > 0) ctx->surfaces[i].width = w;
            if (h > 0) ctx->surfaces[i].height = h;
            break;
        }
    }
}
static void xdg_top_close(void *data, struct xdg_toplevel *xt) {
    OssContext *ctx = (OssContext *)data;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].xdg_top == xt) {
            OssEvent ev = { OSS_EVT_CLOSED, ctx->surfaces[i].id, 0, 0, 0, 0, oss_monotonic_ms() };
            push_event(ctx, ev);
            break;
        }
    }
}
static const struct xdg_toplevel_listener g_xdg_top_listener = {
    .configure = xdg_top_configure,
    .close = xdg_top_close,
};

OssContext *oss_create(uint32_t headless, int32_t default_w, int32_t default_h) {
    OssContext *ctx = (OssContext *)calloc(1, sizeof(OssContext));
    if (!ctx) return NULL;
    ctx->headless = headless;
    ctx->next_surface_id = 1;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        ctx->surfaces[i].slots[0].fd = -1;
        ctx->surfaces[i].slots[1].fd = -1;
    }

    if (headless) {
        OssOutput *o = &ctx->outputs[0];
        o->in_use = 1;
        o->id = 1;
        o->width = default_w > 0 ? default_w : 1920;
        o->height = default_h > 0 ? default_h : 1080;
        o->scale = 1;
        strncpy(o->name, "HEADLESS-1", sizeof(o->name) - 1);
        return ctx;
    }

    ctx->xkb_ctx = xkb_context_new(XKB_CONTEXT_NO_FLAGS);
    ctx->display = wl_display_connect(NULL);
    if (!ctx->display) {
        /* Graceful fallback to headless virtual output if no WAYLAND_DISPLAY */
        ctx->headless = 1;
        OssOutput *o = &ctx->outputs[0];
        o->in_use = 1;
        o->id = 1;
        o->width = default_w > 0 ? default_w : 1920;
        o->height = default_h > 0 ? default_h : 1080;
        o->scale = 1;
        strncpy(o->name, "HEADLESS-1", sizeof(o->name) - 1);
        return ctx;
    }

    ctx->registry = wl_display_get_registry(ctx->display);
    wl_registry_add_listener(ctx->registry, &g_reg_listener, ctx);
    wl_display_roundtrip(ctx->display);
    wl_display_roundtrip(ctx->display);

    /* Ensure at least one fallback output entry exists */
    int any = 0;
    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) if (ctx->outputs[i].in_use) any = 1;
    if (!any) {
        OssOutput *o = &ctx->outputs[0];
        o->in_use = 1;
        o->id = 1;
        o->width = default_w > 0 ? default_w : 1920;
        o->height = default_h > 0 ? default_h : 1080;
        o->scale = 1;
        strncpy(o->name, "DEFAULT-1", sizeof(o->name) - 1);
    }
    return ctx;
}

void oss_destroy(OssContext *ctx) {
    if (!ctx) return;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use) {
            oss_destroy_surface(ctx, ctx->surfaces[i].id);
        }
    }
    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
        if (ctx->outputs[i].wl_out) wl_output_destroy(ctx->outputs[i].wl_out);
    }
    if (ctx->cursor_shape_dev) wp_cursor_shape_device_v1_destroy(ctx->cursor_shape_dev);
    if (ctx->cursor_shape_mgr) wp_cursor_shape_manager_v1_destroy(ctx->cursor_shape_mgr);
    if (ctx->session_lock) ext_session_lock_v1_destroy(ctx->session_lock);
    if (ctx->lock_mgr) ext_session_lock_manager_v1_destroy(ctx->lock_mgr);
    if (ctx->toplevel_list) ext_foreign_toplevel_list_v1_destroy(ctx->toplevel_list);
    if (ctx->pointer) wl_pointer_destroy(ctx->pointer);
    if (ctx->keyboard) wl_keyboard_destroy(ctx->keyboard);
    if (ctx->seat) wl_seat_destroy(ctx->seat);
    if (ctx->layer_shell) zwlr_layer_shell_v1_destroy(ctx->layer_shell);
    if (ctx->xdg_wm_base) xdg_wm_base_destroy(ctx->xdg_wm_base);
    if (ctx->shm) wl_shm_destroy(ctx->shm);
    if (ctx->compositor) wl_compositor_destroy(ctx->compositor);
    if (ctx->registry) wl_registry_destroy(ctx->registry);
    if (ctx->display) wl_display_disconnect(ctx->display);
    if (ctx->xkb_state) xkb_state_unref(ctx->xkb_state);
    if (ctx->xkb_keymap) xkb_keymap_unref(ctx->xkb_keymap);
    if (ctx->xkb_ctx) xkb_context_unref(ctx->xkb_ctx);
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
            const OssOutput *o = &ctx->outputs[i];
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
    if (!ctx) return 0;
    if (!ctx->headless && ctx->compositor && !ctx->layer_shell && ctx->xdg_wm_base) {
        return oss_create_toplevel_surface(ctx, width, height, ns, ns_len, (const uint8_t *)"osmund-shell", 12u);
    }
    OssSurface *s = NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (!ctx->surfaces[i].in_use) { s = &ctx->surfaces[i]; break; }
    }
    if (!s) return 0;
    memset(s, 0, sizeof(*s));
    s->slots[0].fd = -1;
    s->slots[1].fd = -1;
    s->in_use = 1;
    s->is_layer = 1;
    s->id = ctx->next_surface_id++;
    s->width = width > 0 ? width : 1920;
    s->height = height > 0 ? height : 24;

    if (ctx->headless || !ctx->compositor || !ctx->layer_shell) {
        s->configured = 1;
        return s->id;
    }

    char ns_str[128];
    size_t cpy = ns_len < sizeof(ns_str) - 1 ? ns_len : sizeof(ns_str) - 1;
    if (ns && cpy > 0) memcpy(ns_str, ns, cpy);
    else { memcpy(ns_str, "osmund-shell", 12); cpy = 12; }
    ns_str[cpy] = '\0';

    struct wl_output *target_out = NULL;
    if (output_id > 0) {
        for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
            if (ctx->outputs[i].in_use && ctx->outputs[i].id == output_id) {
                target_out = ctx->outputs[i].wl_out;
                break;
            }
        }
    }

    s->wl_surf = wl_compositor_create_surface(ctx->compositor);
    if (!s->wl_surf) { s->in_use = 0; return 0; }
    s->layer_surf = zwlr_layer_shell_v1_get_layer_surface(ctx->layer_shell, s->wl_surf, target_out, layer, ns_str);
    if (!s->layer_surf) { wl_surface_destroy(s->wl_surf); s->in_use = 0; return 0; }
    zwlr_layer_surface_v1_add_listener(s->layer_surf, &g_layer_listener, ctx);
    zwlr_layer_surface_v1_set_anchor(s->layer_surf, anchors);
    zwlr_layer_surface_v1_set_size(s->layer_surf, (uint32_t)(width > 0 ? width : 0), (uint32_t)(height > 0 ? height : 0));
    zwlr_layer_surface_v1_set_exclusive_zone(s->layer_surf, exclusive_zone);
    zwlr_layer_surface_v1_set_margin(s->layer_surf, m_top, m_right, m_bottom, m_left);
    zwlr_layer_surface_v1_set_keyboard_interactivity(s->layer_surf, kb_interactivity);
    wl_surface_commit(s->wl_surf);
    wl_display_roundtrip(ctx->display);
    return s->id;
}

uint32_t oss_create_toplevel_surface(OssContext *ctx, int32_t width, int32_t height,
                                     const uint8_t *title, size_t title_len,
                                     const uint8_t *app_id, size_t app_id_len) {
    if (!ctx) return 0;
    OssSurface *s = NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (!ctx->surfaces[i].in_use) { s = &ctx->surfaces[i]; break; }
    }
    if (!s) return 0;
    memset(s, 0, sizeof(*s));
    s->slots[0].fd = -1;
    s->slots[1].fd = -1;
    s->in_use = 1;
    s->is_layer = 0;
    s->id = ctx->next_surface_id++;
    s->width = width > 0 ? width : 640;
    s->height = height > 0 ? height : 400;

    if (ctx->headless || !ctx->compositor || !ctx->xdg_wm_base) {
        s->configured = 1;
        return s->id;
    }

    s->wl_surf = wl_compositor_create_surface(ctx->compositor);
    s->xdg_surf = xdg_wm_base_get_xdg_surface(ctx->xdg_wm_base, s->wl_surf);
    xdg_surface_add_listener(s->xdg_surf, &g_xdg_surf_listener, ctx);
    s->xdg_top = xdg_surface_get_toplevel(s->xdg_surf);
    xdg_toplevel_add_listener(s->xdg_top, &g_xdg_top_listener, ctx);

    char tbuf[128], abuf[128];
    size_t tc = title_len < 127 ? title_len : 127;
    size_t ac = app_id_len < 127 ? app_id_len : 127;
    if (title && tc > 0) { memcpy(tbuf, title, tc); tbuf[tc] = '\0'; xdg_toplevel_set_title(s->xdg_top, tbuf); }
    if (app_id && ac > 0) { memcpy(abuf, app_id, ac); abuf[ac] = '\0'; xdg_toplevel_set_app_id(s->xdg_top, abuf); }

    wl_surface_commit(s->wl_surf);
    wl_display_roundtrip(ctx->display);
    return s->id;
}

void oss_destroy_surface(OssContext *ctx, uint32_t surface_id) {
    OssSurface *s = find_surface(ctx, surface_id);
    if (!s) return;
    shm_slot_free(&s->slots[0]);
    shm_slot_free(&s->slots[1]);
    if (s->layer_surf) zwlr_layer_surface_v1_destroy(s->layer_surf);
    if (s->xdg_top) xdg_toplevel_destroy(s->xdg_top);
    if (s->xdg_surf) xdg_surface_destroy(s->xdg_surf);
    if (s->wl_surf) wl_surface_destroy(s->wl_surf);
    memset(s, 0, sizeof(*s));
    s->slots[0].fd = -1;
    s->slots[1].fd = -1;
}

void oss_update_layer_props(OssContext *ctx, uint32_t surface_id, uint32_t layer, uint32_t anchors,
                            int32_t width, int32_t height, int32_t exclusive_zone, uint32_t kb_interactivity,
                            const int32_t *margins, size_t margins_len) {
    OssSurface *s = find_surface(ctx, surface_id);
    if (!s || !s->is_layer) return;
    if (width > 0) s->width = width;
    if (height > 0) s->height = height;
    if (ctx->headless || !s->layer_surf) return;
    zwlr_layer_surface_v1_set_layer(s->layer_surf, layer);
    zwlr_layer_surface_v1_set_anchor(s->layer_surf, anchors);
    zwlr_layer_surface_v1_set_size(s->layer_surf, (uint32_t)(width > 0 ? width : 0), (uint32_t)(height > 0 ? height : 0));
    zwlr_layer_surface_v1_set_exclusive_zone(s->layer_surf, exclusive_zone);
    if (margins && margins_len >= 4) zwlr_layer_surface_v1_set_margin(s->layer_surf, margins[0], margins[1], margins[2], margins[3]);
    zwlr_layer_surface_v1_set_keyboard_interactivity(s->layer_surf, kb_interactivity);
    wl_surface_commit(s->wl_surf);
}

void oss_set_input_region(OssContext *ctx, uint32_t surface_id, uint32_t passthrough,
                          const int32_t *rects_xywh, size_t rect_ints_len) {
    OssSurface *s = find_surface(ctx, surface_id);
    if (!s || ctx->headless || !ctx->compositor || !s->wl_surf) return;
    if (!passthrough && rect_ints_len == 0) {
        wl_surface_set_input_region(s->wl_surf, NULL);
        return;
    }
    struct wl_region *reg = wl_compositor_create_region(ctx->compositor);
    if (!reg) return;
    size_t nrects = rect_ints_len / 4u;
    for (size_t i = 0; i < nrects; i++) {
        wl_region_add(reg, rects_xywh[i * 4 + 0], rects_xywh[i * 4 + 1],
                           rects_xywh[i * 4 + 2], rects_xywh[i * 4 + 3]);
    }
    wl_surface_set_input_region(s->wl_surf, reg);
    wl_region_destroy(reg);
}

int32_t oss_commit_frame(OssContext *ctx, uint32_t surface_id,
                         const uint32_t *pixels, size_t pixels_len,
                         int32_t width, int32_t height,
                         int32_t dmg_x, int32_t dmg_y, int32_t dmg_w, int32_t dmg_h) {
    OssSurface *s = find_surface(ctx, surface_id);
    if (!s || width <= 0 || height <= 0) return -1;
    if (ctx->headless || !s->wl_surf || !ctx->shm) return 0;

    int idx = s->slots[s->next_slot].busy ? (1 - s->next_slot) : s->next_slot;
    OssShmSlot *slot = &s->slots[idx];
    if (shm_slot_ensure(ctx, slot, width, height) < 0) return -1;

    size_t expected = (size_t)width * (size_t)height;
    size_t copy_px = pixels_len < expected ? pixels_len : expected;
    if (pixels && copy_px > 0) {
        memcpy(slot->data, pixels, copy_px * 4u);
    }

    slot->busy = 1;
    s->next_slot = 1 - idx;
    wl_surface_attach(s->wl_surf, slot->buffer, 0, 0);
    if (dmg_w > 0 && dmg_h > 0) {
        wl_surface_damage_buffer(s->wl_surf, dmg_x, dmg_y, dmg_w, dmg_h);
    } else {
        wl_surface_damage_buffer(s->wl_surf, 0, 0, width, height);
    }
    wl_surface_commit(s->wl_surf);
    wl_display_flush(ctx->display);
    return 0;
}

int32_t oss_dispatch_fds(OssContext *ctx, int32_t timeout_ms, int32_t extra_fd1, int32_t extra_fd2) {
    if (!ctx) return -1;
    if (ctx->headless || !ctx->display) {
        struct pollfd pfds[2];
        nfds_t nfds = 0;
        if (extra_fd1 >= 0) { pfds[nfds].fd = extra_fd1; pfds[nfds].events = POLLIN; pfds[nfds].revents = 0; nfds++; }
        if (extra_fd2 >= 0) { pfds[nfds].fd = extra_fd2; pfds[nfds].events = POLLIN; pfds[nfds].revents = 0; nfds++; }
        if (nfds > 0) {
            int pr = poll(pfds, nfds, timeout_ms);
            return pr < 0 && errno != EINTR ? -1 : 0;
        }
        if (timeout_ms > 0) {
            struct timespec ts;
            ts.tv_sec = timeout_ms / 1000;
            ts.tv_nsec = (timeout_ms % 1000) * 1000000L;
            nanosleep(&ts, NULL);
        }
        return 0;
    }
    wl_display_flush(ctx->display);
    if (wl_display_prepare_read(ctx->display) != 0) {
        return wl_display_dispatch_pending(ctx->display);
    }
    struct pollfd pfds[3];
    nfds_t nfds = 1;
    pfds[0].fd = wl_display_get_fd(ctx->display);
    pfds[0].events = POLLIN;
    pfds[0].revents = 0;
    if (extra_fd1 >= 0) { pfds[nfds].fd = extra_fd1; pfds[nfds].events = POLLIN; pfds[nfds].revents = 0; nfds++; }
    if (extra_fd2 >= 0) { pfds[nfds].fd = extra_fd2; pfds[nfds].events = POLLIN; pfds[nfds].revents = 0; nfds++; }
    int pr = poll(pfds, nfds, timeout_ms);
    if (pr > 0 && (pfds[0].revents & POLLIN)) {
        wl_display_read_events(ctx->display);
        return wl_display_dispatch_pending(ctx->display);
    }
    wl_display_cancel_read(ctx->display);
    return pr < 0 && errno != EINTR ? -1 : 0;
}

int32_t oss_dispatch(OssContext *ctx, int32_t timeout_ms) {
    return oss_dispatch_fds(ctx, timeout_ms, -1, -1);
}

int32_t oss_poll_event(OssContext *ctx, OssEvent *out_evt) {
    if (!ctx || !out_evt || ctx->evt_count == 0) return 0;
    *out_evt = ctx->events[ctx->evt_head];
    ctx->evt_head = (ctx->evt_head + 1) % OSS_EVT_CAP;
    ctx->evt_count--;
    return 1;
}

/* ext-session-lock-v1 */
static void lock_locked(void *data, struct ext_session_lock_v1 *l) {
    (void)l;
    OssContext *ctx = (OssContext *)data;
    OssEvent ev = { OSS_EVT_SESSION_LOCKED, 0, 1, 0, 0, 0, oss_monotonic_ms() };
    push_event(ctx, ev);
}
static void lock_finished(void *data, struct ext_session_lock_v1 *l) {
    (void)l;
    OssContext *ctx = (OssContext *)data;
    OssEvent ev = { OSS_EVT_SESSION_FINISHED, 0, 0, 0, 0, 0, oss_monotonic_ms() };
    push_event(ctx, ev);
}
static const struct ext_session_lock_v1_listener g_lock_listener = {
    .locked = lock_locked, .finished = lock_finished,
};
static void lock_surf_configure(void *data, struct ext_session_lock_surface_v1 *ls, uint32_t serial, uint32_t w, uint32_t h) {
    OssContext *ctx = (OssContext *)data;
    ext_session_lock_surface_v1_ack_configure(ls, serial);
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (ctx->surfaces[i].in_use && ctx->surfaces[i].lock_surf == ls) {
            if (w > 0) ctx->surfaces[i].width = (int32_t)w;
            if (h > 0) ctx->surfaces[i].height = (int32_t)h;
            ctx->surfaces[i].configured = 1;
            OssEvent ev = { OSS_EVT_CONFIGURE, ctx->surfaces[i].id, ctx->surfaces[i].width, ctx->surfaces[i].height, serial, 0, oss_monotonic_ms() };
            push_event(ctx, ev);
            break;
        }
    }
}
static const struct ext_session_lock_surface_v1_listener g_lock_surf_listener = {
    .configure = lock_surf_configure,
};

int32_t oss_session_lock(OssContext *ctx) {
    if (!ctx) return 0;
    if (ctx->headless) {
        OssEvent ev = { OSS_EVT_SESSION_LOCKED, 0, 1, 0, 0, 0, oss_monotonic_ms() };
        push_event(ctx, ev);
        return 1;
    }
    if (!ctx->lock_mgr || ctx->session_lock) return 0;
    ctx->session_lock = ext_session_lock_manager_v1_lock(ctx->lock_mgr);
    if (!ctx->session_lock) return 0;
    ext_session_lock_v1_add_listener(ctx->session_lock, &g_lock_listener, ctx);
    wl_display_flush(ctx->display);
    return 1;
}

void oss_session_unlock(OssContext *ctx) {
    if (!ctx) return;
    if (ctx->session_lock) {
        ext_session_lock_v1_unlock_and_destroy(ctx->session_lock);
        ctx->session_lock = NULL;
        if (ctx->display) wl_display_flush(ctx->display);
    }
}

uint32_t oss_create_lock_surface(OssContext *ctx, uint32_t output_id, int32_t width, int32_t height) {
    if (!ctx) return 0;
    OssSurface *s = NULL;
    for (int i = 0; i < OSS_MAX_SURFACES; i++) {
        if (!ctx->surfaces[i].in_use) { s = &ctx->surfaces[i]; break; }
    }
    if (!s) return 0;
    memset(s, 0, sizeof(*s));
    s->in_use = 1;
    s->id = ++ctx->next_surface_id;
    s->width = width > 0 ? width : 1920;
    s->height = height > 0 ? height : 1080;
    s->slots[0].fd = -1;
    s->slots[1].fd = -1;
    if (ctx->headless || !ctx->compositor || !ctx->session_lock) {
        s->configured = 1;
        return s->id;
    }
    struct wl_output *target_out = NULL;
    for (int i = 0; i < OSS_MAX_OUTPUTS; i++) {
        if (ctx->outputs[i].in_use && (output_id == 0 || ctx->outputs[i].id == output_id)) {
            target_out = ctx->outputs[i].wl_out;
            break;
        }
    }
    if (!target_out) return s->id;
    s->wl_surf = wl_compositor_create_surface(ctx->compositor);
    s->lock_surf = ext_session_lock_v1_get_lock_surface(ctx->session_lock, s->wl_surf, target_out);
    ext_session_lock_surface_v1_add_listener(s->lock_surf, &g_lock_surf_listener, ctx);
    wl_surface_commit(s->wl_surf);
    wl_display_flush(ctx->display);
    return s->id;
}

void oss_set_cursor_shape(OssContext *ctx, uint32_t wp_shape) {
    if (!ctx || ctx->headless || !ctx->cursor_shape_mgr || !ctx->pointer) return;
    if (!ctx->cursor_shape_dev) {
        ctx->cursor_shape_dev = wp_cursor_shape_manager_v1_get_pointer(ctx->cursor_shape_mgr, ctx->pointer);
    }
    if (ctx->cursor_shape_dev && wp_shape > 0) {
        wp_cursor_shape_device_v1_set_shape(ctx->cursor_shape_dev, ctx->pointer_enter_serial, wp_shape);
    }
}

uint32_t oss_toplevel_count(const OssContext *ctx) {
    if (!ctx) return 0;
    uint32_t c = 0;
    for (int i = 0; i < OSS_MAX_TOPLEVELS; i++) {
        if (ctx->toplevels[i].in_use) c++;
    }
    return c;
}

uint32_t oss_toplevel_title(const OssContext *ctx, uint32_t index, uint8_t *out_buf, size_t out_cap) {
    if (!ctx || !out_buf || out_cap == 0) return 0;
    uint32_t seen = 0;
    for (int i = 0; i < OSS_MAX_TOPLEVELS; i++) {
        if (!ctx->toplevels[i].in_use) continue;
        if (seen == index) {
            size_t len = strlen(ctx->toplevels[i].title);
            if (len >= out_cap) len = out_cap - 1;
            memcpy(out_buf, ctx->toplevels[i].title, len);
            out_buf[len] = '\0';
            return (uint32_t)len;
        }
        seen++;
    }
    return 0;
}

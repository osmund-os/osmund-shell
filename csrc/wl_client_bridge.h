#ifndef OSMUND_SHELL_WL_CLIENT_BRIDGE_H
#define OSMUND_SHELL_WL_CLIENT_BRIDGE_H

#include <stddef.h>
#include <stdint.h>

typedef struct OssContext OssContext;

/* Event kinds pushed from Wayland client into Bloodlang */
enum {
    OSS_EVT_NONE            = 0,
    OSS_EVT_CONFIGURE       = 1,
    OSS_EVT_CLOSED          = 2,
    OSS_EVT_POINTER_ENTER   = 3,
    OSS_EVT_POINTER_LEAVE   = 4,
    OSS_EVT_POINTER_MOTION  = 5,
    OSS_EVT_POINTER_BUTTON  = 6,
    OSS_EVT_KEY             = 7,
    OSS_EVT_OUTPUT_ADDED    = 8,
    OSS_EVT_OUTPUT_REMOVED  = 9,
    OSS_EVT_POINTER_AXIS    = 10,
    OSS_EVT_SESSION_LOCKED  = 11,
    OSS_EVT_SESSION_FINISHED = 12
};

/* Layer shell layers */
enum {
    OSS_LAYER_BACKGROUND = 0,
    OSS_LAYER_BOTTOM     = 1,
    OSS_LAYER_TOP        = 2,
    OSS_LAYER_OVERLAY    = 3
};

/* Anchor bitfield */
enum {
    OSS_ANCHOR_TOP    = 1u,
    OSS_ANCHOR_BOTTOM = 2u,
    OSS_ANCHOR_LEFT   = 4u,
    OSS_ANCHOR_RIGHT  = 8u
};

/* Keyboard interactivity */
enum {
    OSS_KB_NONE      = 0,
    OSS_KB_EXCLUSIVE = 1,
    OSS_KB_ON_DEMAND = 2
};

typedef struct OssEvent {
    uint32_t kind;
    uint32_t surface_id;
    int32_t  a;
    int32_t  b;
    uint32_t u0;
    uint32_t u1;
    uint64_t time_ms;
} OssEvent;

typedef struct OssOutputInfo {
    uint32_t id;
    int32_t  x;
    int32_t  y;
    int32_t  width;
    int32_t  height;
    int32_t  scale;
    uint32_t name_len;
} OssOutputInfo;

/* Lifecycle */
OssContext *oss_create(uint32_t headless, int32_t default_w, int32_t default_h);
void        oss_destroy(OssContext *ctx);

/* Output enumeration */
uint32_t oss_output_count(const OssContext *ctx);
int32_t  oss_output_info(const OssContext *ctx, uint32_t index, OssOutputInfo *out_info, uint8_t *name_buf, size_t name_cap);

/* Surface creation & configuration */
uint32_t oss_create_layer_surface(OssContext *ctx,
                                  uint32_t output_id,
                                  uint32_t layer,
                                  uint32_t anchors,
                                  int32_t  width,
                                  int32_t  height,
                                  int32_t  exclusive_zone,
                                  int32_t  m_top,
                                  int32_t  m_right,
                                  int32_t  m_bottom,
                                  int32_t  m_left,
                                  uint32_t kb_interactivity,
                                  const uint8_t *ns,
                                  size_t ns_len);

uint32_t oss_create_toplevel_surface(OssContext *ctx,
                                     int32_t width,
                                     int32_t height,
                                     const uint8_t *title,
                                     size_t title_len,
                                     const uint8_t *app_id,
                                     size_t app_id_len);

void oss_destroy_surface(OssContext *ctx, uint32_t surface_id);

void oss_update_layer_props(OssContext *ctx,
                            uint32_t surface_id,
                            uint32_t layer,
                            uint32_t anchors,
                            int32_t  width,
                            int32_t  height,
                            int32_t  exclusive_zone,
                            uint32_t kb_interactivity,
                            const int32_t *margins, size_t margins_len);

/* Input mask region (empty rect list = full surface; pass count=0, passthrough=1 for full click-through) */
void oss_set_input_region(OssContext *ctx,
                          uint32_t surface_id,
                          uint32_t passthrough,
                          const int32_t *rects_xywh,
                          size_t rect_ints_len);

/* Commit ARGB8888 pixels with damage rect (reuses persistent double-buffered memfd wl_shm pool) */
int32_t oss_commit_frame(OssContext *ctx,
                         uint32_t surface_id,
                         const uint32_t *pixels,
                         size_t pixels_len,
                         int32_t width,
                         int32_t height,
                         int32_t dmg_x,
                         int32_t dmg_y,
                         int32_t dmg_w,
                         int32_t dmg_h);

/* Event loop & polling */
int32_t  oss_dispatch(OssContext *ctx, int32_t timeout_ms);
int32_t  oss_dispatch_fds(OssContext *ctx, int32_t timeout_ms, int32_t extra_fd1, int32_t extra_fd2);
int32_t  oss_poll_event(OssContext *ctx, OssEvent *out_evt);
uint64_t oss_monotonic_ms(void);

/* Extended Wayland protocols: ext-session-lock-v1, cursor-shape-v1, ext-foreign-toplevel-list-v1 */
int32_t  oss_session_lock(OssContext *ctx);
void     oss_session_unlock(OssContext *ctx);
uint32_t oss_create_lock_surface(OssContext *ctx, uint32_t output_id, int32_t width, int32_t height);
void     oss_set_cursor_shape(OssContext *ctx, uint32_t wp_shape);
uint32_t oss_toplevel_count(const OssContext *ctx);
uint32_t oss_toplevel_title(const OssContext *ctx, uint32_t index, uint8_t *out_buf, size_t out_cap);

#endif

// frame-probe — Wayland frame-pacing probe for niri on Asahi (no root needed).
//
// Opens one xdg-shell window, redraws it on every wl_surface.frame callback and asks
// wp_presentation for feedback on every commit. At exit it writes one CSV row per frame:
// when the frame was started and committed, when the compositor says it reached the
// screen (presented) or that it was dropped (discarded), the refresh interval, the
// sequence number and the feedback flags. analyze.py turns the CSV into pacing stats.
//
// Rendering paths (pick with --mode):
//   egl  EGL + GLES2 on wayland-egl: dmabuf buffers, like Firefox/GTK4/mpv (default)
//   shm  CPU-filled wl_shm buffers, like foot/GTK3/fuzzel (niri uploads them to a texture)
//
// Scaling (pick with --scale):
//   fractional  wp_fractional_scale_v1 + wp_viewporter, buffer in native pixels (default)
//   int:N       wl_surface.set_buffer_scale(N), e.g. int:2 = a GTK3-style 2x buffer that
//               niri downsamples to 1.75
//   one         buffer at logical size, niri upsamples it
//
// The window opens floating by default (fixed height => niri floats it), so the tiled
// layout is not disturbed. Close it with the window's close action, Ctrl+C, or wait for
// --duration. Only your own window is touched.
//
// Build: ./build.sh     Usage: build/frame-probe --help

#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <getopt.h>
#include <math.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <time.h>
#include <unistd.h>

#include <EGL/egl.h>
#include <EGL/eglext.h>
#include <GLES2/gl2.h>
#include <wayland-client.h>
#include <wayland-egl.h>

#include "ext-background-effect-v1-client-protocol.h"
#include "fractional-scale-v1-client-protocol.h"
#include "presentation-time-client-protocol.h"
#include "viewporter-client-protocol.h"
#include "xdg-shell-client-protocol.h"

enum mode { MODE_EGL, MODE_SHM };
enum scale_mode { SCALE_FRACTIONAL, SCALE_INT, SCALE_ONE };
enum damage_mode { DAMAGE_FULL, DAMAGE_BAND };

enum rec_status { ST_PENDING = 0, ST_PRESENTED = 1, ST_DISCARDED = 2, ST_NOFEEDBACK = 3 };

struct rec {
    uint32_t frame;
    uint8_t status;
    uint8_t warmup;
    uint16_t buf_w, buf_h;
    int64_t t_cb;        // when the frame callback that triggered this frame arrived (ns)
    uint32_t cb_ms;      // compositor timestamp passed in that frame callback (ms)
    int64_t t_start;     // start of client work for this frame (ns)
    int64_t t_draw;      // CPU fill / GL calls (+ glFinish with --finish) done (ns)
    int64_t t_commit;    // wl_surface.commit / eglSwapBuffers returned (ns)
    int64_t t_presented; // feedback: presentation time (ns, presentation clock)
    int64_t t_fb_recv;   // when the feedback event was received (ns)
    uint32_t refresh_ns;
    uint64_t seq;
    uint32_t flags;
};

struct shm_buf {
    struct wl_buffer *wl;
    void *data;
    size_t size;
    int w, h, stride;
    bool busy;
    int last_band_y; // band position currently drawn in this buffer (-1: none)
};

#define NSHM 3

struct app {
    // options
    enum mode mode;
    enum scale_mode scale_mode;
    enum damage_mode damage_mode;
    int int_scale;
    int req_w, req_h;
    double duration_s, warmup_s;
    int gpu_passes;
    int cpu_us;
    double alpha;
    bool blur, finish, tile, egl_info, quiet;
    const char *out_path;
    const char *title;
    const char *app_id;

    // wayland
    struct wl_display *display;
    struct wl_registry *registry;
    struct wl_compositor *compositor;
    struct wl_shm *shm;
    struct xdg_wm_base *wm_base;
    struct wp_presentation *presentation;
    struct wp_viewporter *viewporter;
    struct wp_fractional_scale_manager_v1 *frac_mgr;
    struct ext_background_effect_manager_v1 *bg_mgr;
    uint32_t bg_caps;
    clockid_t clock_id;
    bool clock_known;

    struct wl_surface *surface;
    struct xdg_surface *xdg_surface;
    struct xdg_toplevel *toplevel;
    struct wp_viewport *viewport;
    struct wp_fractional_scale_v1 *frac;
    struct ext_background_effect_surface_v1 *bg_effect;

    bool configured, running, need_frame, size_dirty;
    int log_w, log_h;     // logical size
    uint32_t scale120;    // preferred fractional scale (120 = 1.0)
    int buf_w, buf_h;     // buffer size in pixels

    // egl
    EGLDisplay egl_dpy;
    EGLConfig egl_cfg;
    EGLContext egl_ctx;
    EGLSurface egl_surf;
    struct wl_egl_window *egl_win;
    GLuint prog;
    GLint u_time, u_res;
    PFNEGLSWAPBUFFERSWITHDAMAGEKHRPROC swap_with_damage;

    // shm
    struct shm_buf shm_bufs[NSHM];
    int shm_no_free;
    int prev_band_y;

    // records
    struct rec *recs;
    size_t nrec, caprec;
    uint32_t frame_no;
    int64_t t_begin, t_end_target;
    int64_t pending_cb_t;
    uint32_t pending_cb_ms;
    size_t feedback_outstanding;
};

static volatile sig_atomic_t g_stop;

static void on_signal(int sig) {
    (void)sig;
    g_stop = 1;
}

static int64_t now_ns(struct app *a) {
    struct timespec ts;
    clock_gettime(a->clock_known ? a->clock_id : CLOCK_MONOTONIC, &ts);
    return (int64_t)ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void die(const char *msg) {
    fprintf(stderr, "frame-probe: %s\n", msg);
    exit(1);
}

// ---------------------------------------------------------------- presentation feedback

static void fb_sync_output(void *data, struct wp_presentation_feedback *fb, struct wl_output *o) {
    (void)data, (void)fb, (void)o;
}

static struct app *g_app;

static void fb_presented(void *data, struct wp_presentation_feedback *fb, uint32_t tv_sec_hi,
                         uint32_t tv_sec_lo, uint32_t tv_nsec, uint32_t refresh, uint32_t seq_hi,
                         uint32_t seq_lo, uint32_t flags) {
    struct app *a = g_app;
    size_t idx = (size_t)(uintptr_t)data;
    struct rec *r = &a->recs[idx];
    uint64_t sec = ((uint64_t)tv_sec_hi << 32) | tv_sec_lo;
    r->t_presented = (int64_t)sec * 1000000000LL + tv_nsec;
    r->t_fb_recv = now_ns(a);
    r->refresh_ns = refresh;
    r->seq = ((uint64_t)seq_hi << 32) | seq_lo;
    r->flags = flags;
    r->status = ST_PRESENTED;
    a->feedback_outstanding--;
    wp_presentation_feedback_destroy(fb);
}

static void fb_discarded(void *data, struct wp_presentation_feedback *fb) {
    struct app *a = g_app;
    size_t idx = (size_t)(uintptr_t)data;
    a->recs[idx].status = ST_DISCARDED;
    a->recs[idx].t_fb_recv = now_ns(a);
    a->feedback_outstanding--;
    wp_presentation_feedback_destroy(fb);
}

static const struct wp_presentation_feedback_listener fb_listener = {
    .sync_output = fb_sync_output,
    .presented = fb_presented,
    .discarded = fb_discarded,
};

static void pres_clock_id(void *data, struct wp_presentation *p, uint32_t clk) {
    struct app *a = data;
    (void)p;
    a->clock_id = (clockid_t)clk;
    a->clock_known = true;
}

static const struct wp_presentation_listener pres_listener = {.clock_id = pres_clock_id};

// ---------------------------------------------------------------- frame callback

static void frame_done(void *data, struct wl_callback *cb, uint32_t time_ms) {
    struct app *a = data;
    a->pending_cb_t = now_ns(a);
    a->pending_cb_ms = time_ms;
    a->need_frame = true;
    wl_callback_destroy(cb);
}

static const struct wl_callback_listener frame_listener = {.done = frame_done};

// ---------------------------------------------------------------- xdg-shell

static void wm_ping(void *data, struct xdg_wm_base *wm, uint32_t serial) {
    (void)data;
    xdg_wm_base_pong(wm, serial);
}
static const struct xdg_wm_base_listener wm_listener = {.ping = wm_ping};

static void xs_configure(void *data, struct xdg_surface *xs, uint32_t serial) {
    struct app *a = data;
    xdg_surface_ack_configure(xs, serial);
    if (!a->configured) {
        a->configured = true;
        a->need_frame = true;
    }
}
static const struct xdg_surface_listener xs_listener = {.configure = xs_configure};

static void tl_configure(void *data, struct xdg_toplevel *t, int32_t w, int32_t h,
                         struct wl_array *states) {
    struct app *a = data;
    (void)t, (void)states;
    if (w > 0 && h > 0 && (w != a->log_w || h != a->log_h)) {
        a->log_w = w;
        a->log_h = h;
        a->size_dirty = true;
    }
}
static void tl_close(void *data, struct xdg_toplevel *t) {
    struct app *a = data;
    (void)t;
    a->running = false;
}
static void tl_bounds(void *data, struct xdg_toplevel *t, int32_t w, int32_t h) {
    (void)data, (void)t, (void)w, (void)h;
}
static void tl_caps(void *data, struct xdg_toplevel *t, struct wl_array *c) {
    (void)data, (void)t, (void)c;
}
static const struct xdg_toplevel_listener tl_listener = {
    .configure = tl_configure,
    .close = tl_close,
    .configure_bounds = tl_bounds,
    .wm_capabilities = tl_caps,
};

static void frac_preferred(void *data, struct wp_fractional_scale_v1 *f, uint32_t scale) {
    struct app *a = data;
    (void)f;
    if (scale != a->scale120) {
        a->scale120 = scale;
        a->size_dirty = true;
    }
}
static const struct wp_fractional_scale_v1_listener frac_listener = {
    .preferred_scale = frac_preferred,
};

static void bg_caps(void *data, struct ext_background_effect_manager_v1 *m, uint32_t flags) {
    struct app *a = data;
    (void)m;
    a->bg_caps = flags;
}
static const struct ext_background_effect_manager_v1_listener bg_listener = {
    .capabilities = bg_caps,
};

// ---------------------------------------------------------------- registry

static void reg_global(void *data, struct wl_registry *reg, uint32_t name, const char *iface,
                       uint32_t version) {
    struct app *a = data;
    if (!strcmp(iface, wl_compositor_interface.name)) {
        a->compositor = wl_registry_bind(reg, name, &wl_compositor_interface, version < 4 ? version : 4);
    } else if (!strcmp(iface, wl_shm_interface.name)) {
        a->shm = wl_registry_bind(reg, name, &wl_shm_interface, 1);
    } else if (!strcmp(iface, xdg_wm_base_interface.name)) {
        a->wm_base = wl_registry_bind(reg, name, &xdg_wm_base_interface, version < 5 ? version : 5);
        xdg_wm_base_add_listener(a->wm_base, &wm_listener, a);
    } else if (!strcmp(iface, wp_presentation_interface.name)) {
        a->presentation = wl_registry_bind(reg, name, &wp_presentation_interface, 1);
        wp_presentation_add_listener(a->presentation, &pres_listener, a);
    } else if (!strcmp(iface, wp_viewporter_interface.name)) {
        a->viewporter = wl_registry_bind(reg, name, &wp_viewporter_interface, 1);
    } else if (!strcmp(iface, wp_fractional_scale_manager_v1_interface.name)) {
        a->frac_mgr = wl_registry_bind(reg, name, &wp_fractional_scale_manager_v1_interface, 1);
    } else if (!strcmp(iface, ext_background_effect_manager_v1_interface.name)) {
        a->bg_mgr = wl_registry_bind(reg, name, &ext_background_effect_manager_v1_interface, 1);
        ext_background_effect_manager_v1_add_listener(a->bg_mgr, &bg_listener, a);
    }
}
static void reg_remove(void *data, struct wl_registry *reg, uint32_t name) {
    (void)data, (void)reg, (void)name;
}
static const struct wl_registry_listener reg_listener = {
    .global = reg_global,
    .global_remove = reg_remove,
};

// ---------------------------------------------------------------- sizing

static void compute_buffer_size(struct app *a) {
    switch (a->scale_mode) {
    case SCALE_FRACTIONAL: {
        double s = a->scale120 / 120.0;
        // fractional-scale-v1: round half away from zero.
        a->buf_w = (int)floor(a->log_w * s + 0.5);
        a->buf_h = (int)floor(a->log_h * s + 0.5);
        break;
    }
    case SCALE_INT:
        a->buf_w = a->log_w * a->int_scale;
        a->buf_h = a->log_h * a->int_scale;
        break;
    case SCALE_ONE:
        a->buf_w = a->log_w;
        a->buf_h = a->log_h;
        break;
    }
    if (a->buf_w < 1) a->buf_w = 1;
    if (a->buf_h < 1) a->buf_h = 1;
}

static void set_opaque_region(struct app *a) {
    if (a->alpha < 1.0) {
        wl_surface_set_opaque_region(a->surface, NULL);
        return;
    }
    struct wl_region *r = wl_compositor_create_region(a->compositor);
    wl_region_add(r, 0, 0, a->log_w, a->log_h);
    wl_surface_set_opaque_region(a->surface, r);
    wl_region_destroy(r);
}

static void apply_surface_scale(struct app *a) {
    if (a->scale_mode == SCALE_FRACTIONAL && a->viewport)
        wp_viewport_set_destination(a->viewport, a->log_w, a->log_h);
    if (a->scale_mode == SCALE_INT)
        wl_surface_set_buffer_scale(a->surface, a->int_scale);
    set_opaque_region(a);
}

// ---------------------------------------------------------------- shm path

static void shm_release(void *data, struct wl_buffer *b) {
    (void)b;
    ((struct shm_buf *)data)->busy = false;
}
static const struct wl_buffer_listener shm_buf_listener = {.release = shm_release};

static void shm_destroy_buffers(struct app *a) {
    for (int i = 0; i < NSHM; i++) {
        struct shm_buf *b = &a->shm_bufs[i];
        if (b->wl) wl_buffer_destroy(b->wl);
        if (b->data) munmap(b->data, b->size);
        memset(b, 0, sizeof(*b));
    }
}

static void shm_create_buffers(struct app *a) {
    shm_destroy_buffers(a);
    int stride = a->buf_w * 4;
    size_t one = (size_t)stride * a->buf_h;
    for (int i = 0; i < NSHM; i++) {
        struct shm_buf *b = &a->shm_bufs[i];
        int fd = memfd_create("frame-probe-shm", MFD_CLOEXEC);
        if (fd < 0) die("memfd_create failed");
        if (ftruncate(fd, (off_t)one) < 0) die("ftruncate failed");
        b->data = mmap(NULL, one, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
        if (b->data == MAP_FAILED) die("mmap failed");
        struct wl_shm_pool *pool = wl_shm_create_pool(a->shm, fd, (int32_t)one);
        uint32_t fmt = a->alpha < 1.0 ? WL_SHM_FORMAT_ARGB8888 : WL_SHM_FORMAT_XRGB8888;
        b->wl = wl_shm_pool_create_buffer(pool, 0, a->buf_w, a->buf_h, stride, fmt);
        wl_buffer_add_listener(b->wl, &shm_buf_listener, b);
        wl_shm_pool_destroy(pool);
        close(fd);
        b->size = one;
        b->w = a->buf_w;
        b->h = a->buf_h;
        b->stride = stride;
        b->busy = false;
        b->last_band_y = -2; // never drawn: needs a full fill first
    }
    a->prev_band_y = -1;
}

static uint32_t premul(double r, double g, double b, double al) {
    uint32_t A = (uint32_t)lround(al * 255.0);
    uint32_t R = (uint32_t)lround(r * al * 255.0);
    uint32_t G = (uint32_t)lround(g * al * 255.0);
    uint32_t B = (uint32_t)lround(b * al * 255.0);
    return (A << 24) | (R << 16) | (G << 8) | B;
}

static void fill_rows(struct shm_buf *b, int y0, int y1, uint32_t px) {
    if (y0 < 0) y0 = 0;
    if (y1 > b->h) y1 = b->h;
    for (int y = y0; y < y1; y++) {
        uint32_t *row = (uint32_t *)((char *)b->data + (size_t)y * b->stride);
        for (int x = 0; x < b->w; x++) row[x] = px;
    }
}

static int band_height(struct app *a) {
    int h = a->buf_h / 12;
    return h < 4 ? 4 : h;
}

static int band_y_for_frame(struct app *a, uint32_t f) {
    int bh = band_height(a);
    int span = a->buf_h - bh;
    if (span <= 0) return 0;
    int period = 2 * span;
    int p = (int)((f * 7u) % (uint32_t)period);
    return p < span ? p : period - p;
}

static void burn_cpu(int us) {
    if (us <= 0) return;
    struct timespec t0, t;
    clock_gettime(CLOCK_MONOTONIC, &t0);
    volatile uint64_t x = 1;
    do {
        for (int i = 0; i < 1000; i++) x = x * 6364136223846793005ULL + 1442695040888963407ULL;
        clock_gettime(CLOCK_MONOTONIC, &t);
    } while ((t.tv_sec - t0.tv_sec) * 1000000L + (t.tv_nsec - t0.tv_nsec) / 1000 < us);
}

// returns false if no free buffer
static bool shm_draw(struct app *a, uint32_t f) {
    struct shm_buf *b = NULL;
    for (int i = 0; i < NSHM; i++)
        if (!a->shm_bufs[i].busy) {
            b = &a->shm_bufs[i];
            break;
        }
    if (!b) {
        a->shm_no_free++;
        return false;
    }
    double al = a->alpha;
    double phase = (f % 120) / 120.0;
    uint32_t bg = premul(0.10 + 0.05 * phase, 0.09, 0.14, al);
    uint32_t bar = premul(0.73, 0.64, 1.0, al < 1.0 ? (al + 1.0) / 2.0 : 1.0);
    int bh = band_height(a);
    int y = band_y_for_frame(a, f);

    if (a->damage_mode == DAMAGE_FULL || b->last_band_y == -2) {
        // Full redraw: every pixel written, like a scrolling terminal or a resized GTK window.
        fill_rows(b, 0, b->h, bg);
        fill_rows(b, y, y + bh, bar);
    } else {
        // Band: erase this buffer's stale band, draw the new one; background stays constant.
        uint32_t bg0 = premul(0.10, 0.09, 0.14, al);
        if (b->last_band_y >= 0) fill_rows(b, b->last_band_y, b->last_band_y + bh, bg0);
        fill_rows(b, y, y + bh, bar);
    }
    b->last_band_y = y;

    wl_surface_attach(a->surface, b->wl, 0, 0);
    if (a->damage_mode == DAMAGE_FULL || a->prev_band_y < 0) {
        wl_surface_damage_buffer(a->surface, 0, 0, INT32_MAX, INT32_MAX);
    } else {
        wl_surface_damage_buffer(a->surface, 0, a->prev_band_y, b->w, bh);
        wl_surface_damage_buffer(a->surface, 0, y, b->w, bh);
    }
    a->prev_band_y = y;
    b->busy = true;
    return true;
}

// ---------------------------------------------------------------- egl path

static const char *vs_src = "attribute vec2 pos;\n"
                            "varying vec2 uv;\n"
                            "void main() { uv = pos * 0.5 + 0.5; gl_Position = vec4(pos, 0.0, 1.0); }\n";

// A deliberately ALU-heavy fragment shader for --gpu-passes (each pass = one full-window quad).
static const char *fs_src =
    "precision highp float;\n"
    "varying vec2 uv;\n"
    "uniform float t;\n"
    "uniform vec2 res;\n"
    "void main() {\n"
    "  vec2 p = uv * res / 64.0;\n"
    "  float v = 0.0;\n"
    "  for (int i = 0; i < 12; i++) { v += sin(p.x * 1.3 + t + float(i)) * cos(p.y * 0.7 - t * 0.5); p *= 1.07; }\n"
    "  gl_FragColor = vec4(0.5 + 0.5 * sin(v), 0.4, 0.8, 0.02);\n"
    "}\n";

static GLuint compile(GLenum type, const char *src) {
    GLuint s = glCreateShader(type);
    glShaderSource(s, 1, &src, NULL);
    glCompileShader(s);
    GLint ok = 0;
    glGetShaderiv(s, GL_COMPILE_STATUS, &ok);
    if (!ok) {
        char log[1024];
        glGetShaderInfoLog(s, sizeof log, NULL, log);
        fprintf(stderr, "shader: %s\n", log);
        die("shader compile failed");
    }
    return s;
}

static void egl_print_info(struct app *a) {
    printf("EGL_VENDOR=%s\nEGL_VERSION=%s\n", eglQueryString(a->egl_dpy, EGL_VENDOR),
           eglQueryString(a->egl_dpy, EGL_VERSION));
    printf("GL_VENDOR=%s\nGL_RENDERER=%s\nGL_VERSION=%s\n", glGetString(GL_VENDOR),
           glGetString(GL_RENDERER), glGetString(GL_VERSION));
    const char *ext = eglQueryString(a->egl_dpy, EGL_EXTENSIONS);
    printf("EGL_EXT_image_dma_buf_import_modifiers=%s\n",
           ext && strstr(ext, "EGL_EXT_image_dma_buf_import_modifiers") ? "yes" : "no");
    printf("EGL_KHR_swap_buffers_with_damage=%s\n",
           ext && strstr(ext, "EGL_KHR_swap_buffers_with_damage") ? "yes" : "no");
    PFNEGLQUERYDMABUFMODIFIERSEXTPROC qm =
        (PFNEGLQUERYDMABUFMODIFIERSEXTPROC)eglGetProcAddress("eglQueryDmaBufModifiersEXT");
    if (!qm) return;
    const struct {
        EGLint fourcc;
        const char *name;
    } fmts[] = {{0x34325258, "XRGB8888"}, {0x34325241, "ARGB8888"}, {0x34324241, "ABGR8888"}};
    for (size_t i = 0; i < sizeof fmts / sizeof fmts[0]; i++) {
        EGLuint64KHR mods[64];
        EGLBoolean ext_only[64];
        EGLint n = 0;
        if (!qm(a->egl_dpy, fmts[i].fourcc, 64, mods, ext_only, &n)) continue;
        printf("dmabuf %s modifiers (%d):", fmts[i].name, n);
        for (EGLint k = 0; k < n; k++)
            printf(" 0x%016llx%s", (unsigned long long)mods[k], ext_only[k] ? "(ext-only)" : "");
        printf("\n");
    }
}

static void egl_init(struct app *a) {
    a->egl_dpy = eglGetDisplay((EGLNativeDisplayType)a->display);
    if (a->egl_dpy == EGL_NO_DISPLAY) die("eglGetDisplay failed");
    if (!eglInitialize(a->egl_dpy, NULL, NULL)) die("eglInitialize failed");
    if (!eglBindAPI(EGL_OPENGL_ES_API)) die("eglBindAPI failed");
    EGLint attrs[] = {EGL_SURFACE_TYPE, EGL_WINDOW_BIT, EGL_RENDERABLE_TYPE, EGL_OPENGL_ES2_BIT,
                      EGL_RED_SIZE, 8, EGL_GREEN_SIZE, 8, EGL_BLUE_SIZE, 8,
                      EGL_ALPHA_SIZE, a->alpha < 1.0 ? 8 : 0, EGL_NONE};
    EGLint n = 0;
    if (!eglChooseConfig(a->egl_dpy, attrs, &a->egl_cfg, 1, &n) || n < 1)
        die("eglChooseConfig failed");
    EGLint ctx_attrs[] = {EGL_CONTEXT_CLIENT_VERSION, 2, EGL_NONE};
    a->egl_ctx = eglCreateContext(a->egl_dpy, a->egl_cfg, EGL_NO_CONTEXT, ctx_attrs);
    if (a->egl_ctx == EGL_NO_CONTEXT) die("eglCreateContext failed");
    const char *ext = eglQueryString(a->egl_dpy, EGL_EXTENSIONS);
    if (ext && strstr(ext, "EGL_KHR_swap_buffers_with_damage"))
        a->swap_with_damage =
            (PFNEGLSWAPBUFFERSWITHDAMAGEKHRPROC)eglGetProcAddress("eglSwapBuffersWithDamageKHR");
}

static void egl_create_surface(struct app *a) {
    if (a->egl_win) {
        wl_egl_window_resize(a->egl_win, a->buf_w, a->buf_h, 0, 0);
        return;
    }
    a->egl_win = wl_egl_window_create(a->surface, a->buf_w, a->buf_h);
    if (!a->egl_win) die("wl_egl_window_create failed");
    a->egl_surf = eglCreateWindowSurface(a->egl_dpy, a->egl_cfg, (EGLNativeWindowType)a->egl_win, NULL);
    if (a->egl_surf == EGL_NO_SURFACE) die("eglCreateWindowSurface failed");
    if (!eglMakeCurrent(a->egl_dpy, a->egl_surf, a->egl_surf, a->egl_ctx)) die("eglMakeCurrent failed");
    // We pace ourselves with wl_surface.frame; don't let Mesa block inside eglSwapBuffers.
    eglSwapInterval(a->egl_dpy, 0);

    GLuint vs = compile(GL_VERTEX_SHADER, vs_src), fs = compile(GL_FRAGMENT_SHADER, fs_src);
    a->prog = glCreateProgram();
    glAttachShader(a->prog, vs);
    glAttachShader(a->prog, fs);
    glBindAttribLocation(a->prog, 0, "pos");
    glLinkProgram(a->prog);
    GLint ok = 0;
    glGetProgramiv(a->prog, GL_LINK_STATUS, &ok);
    if (!ok) die("program link failed");
    a->u_time = glGetUniformLocation(a->prog, "t");
    a->u_res = glGetUniformLocation(a->prog, "res");
    if (a->egl_info) egl_print_info(a);
}

static void egl_draw(struct app *a, uint32_t f) {
    double al = a->alpha;
    double phase = (f % 120) / 120.0;
    glViewport(0, 0, a->buf_w, a->buf_h);
    glDisable(GL_SCISSOR_TEST);
    glClearColor((0.10 + 0.05 * phase) * al, 0.09 * al, 0.14 * al, al);
    glClear(GL_COLOR_BUFFER_BIT);

    // Moving band (bottom-left origin in GL; same motion as the shm path).
    int bh = band_height(a);
    int y = band_y_for_frame(a, f);
    glEnable(GL_SCISSOR_TEST);
    glScissor(0, a->buf_h - y - bh, a->buf_w, bh);
    double ba = al < 1.0 ? (al + 1.0) / 2.0 : 1.0;
    glClearColor(0.73 * ba, 0.64 * ba, 1.0 * ba, ba);
    glClear(GL_COLOR_BUFFER_BIT);
    glDisable(GL_SCISSOR_TEST);

    if (a->gpu_passes > 0) {
        static const GLfloat quad[] = {-1, -1, 1, -1, -1, 1, 1, 1};
        glUseProgram(a->prog);
        glUniform1f(a->u_time, (float)f / 60.0f);
        glUniform2f(a->u_res, (float)a->buf_w, (float)a->buf_h);
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 0, quad);
        glEnableVertexAttribArray(0);
        glEnable(GL_BLEND);
        glBlendFunc(GL_ONE, GL_ONE_MINUS_SRC_ALPHA);
        for (int i = 0; i < a->gpu_passes; i++) glDrawArrays(GL_TRIANGLE_STRIP, 0, 4);
        glDisable(GL_BLEND);
    }
    if (a->finish) glFinish();
}

// ---------------------------------------------------------------- frame

static void ensure_size(struct app *a) {
    if (!a->size_dirty) return;
    a->size_dirty = false;
    compute_buffer_size(a);
    apply_surface_scale(a);
    if (a->mode == MODE_EGL)
        egl_create_surface(a);
    else
        shm_create_buffers(a);
    if (!a->quiet)
        fprintf(stderr, "frame-probe: logical %dx%d, scale %.4f, buffer %dx%d\n", a->log_w, a->log_h,
                a->scale120 / 120.0, a->buf_w, a->buf_h);
}

static struct rec *new_rec(struct app *a) {
    if (a->nrec == a->caprec) {
        a->caprec = a->caprec ? a->caprec * 2 : 4096;
        a->recs = realloc(a->recs, a->caprec * sizeof(struct rec));
        if (!a->recs) die("out of memory");
    }
    struct rec *r = &a->recs[a->nrec];
    memset(r, 0, sizeof(*r));
    return r;
}

static void draw_frame(struct app *a) {
    a->need_frame = false;
    ensure_size(a);

    struct rec *r = new_rec(a);
    size_t idx = a->nrec;
    r->frame = a->frame_no;
    r->t_cb = a->pending_cb_t;
    r->cb_ms = a->pending_cb_ms;
    r->t_start = now_ns(a);
    r->warmup = (r->t_start - a->t_begin) < (int64_t)(a->warmup_s * 1e9);
    r->buf_w = (uint16_t)a->buf_w;
    r->buf_h = (uint16_t)a->buf_h;

    burn_cpu(a->cpu_us);

    struct wl_callback *cb = wl_surface_frame(a->surface);
    wl_callback_add_listener(cb, &frame_listener, a);
    if (a->presentation) {
        struct wp_presentation_feedback *fb = wp_presentation_feedback(a->presentation, a->surface);
        wp_presentation_feedback_add_listener(fb, &fb_listener, (void *)(uintptr_t)idx);
        a->feedback_outstanding++;
    } else {
        r->status = ST_NOFEEDBACK;
    }

    if (a->mode == MODE_SHM) {
        if (!shm_draw(a, a->frame_no)) {
            // No free buffer: commit nothing new, retry on the next callback.
            wl_surface_commit(a->surface);
            r->t_draw = r->t_commit = now_ns(a);
            a->nrec++;
            a->frame_no++;
            return;
        }
        r->t_draw = now_ns(a);
        wl_surface_commit(a->surface);
    } else {
        egl_draw(a, a->frame_no);
        r->t_draw = now_ns(a);
        if (a->damage_mode == DAMAGE_BAND && a->swap_with_damage && a->prev_band_y >= 0) {
            int bh = band_height(a);
            int y = band_y_for_frame(a, a->frame_no);
            // EGL damage rects are bottom-left origin.
            EGLint rects[8] = {0, a->buf_h - a->prev_band_y - bh, a->buf_w, bh,
                               0, a->buf_h - y - bh,              a->buf_w, bh};
            a->swap_with_damage(a->egl_dpy, a->egl_surf, rects, 2);
            a->prev_band_y = y;
        } else {
            eglSwapBuffers(a->egl_dpy, a->egl_surf);
            a->prev_band_y = band_y_for_frame(a, a->frame_no);
        }
    }
    r->t_commit = now_ns(a);
    a->nrec++;
    a->frame_no++;
}

// ---------------------------------------------------------------- output

static void write_csv(struct app *a, FILE *f) {
    fprintf(f, "# frame-probe v1\n");
    fprintf(f, "# mode=%s\n", a->mode == MODE_EGL ? "egl" : "shm");
    fprintf(f, "# scale_mode=%s\n", a->scale_mode == SCALE_FRACTIONAL ? "fractional"
                                    : a->scale_mode == SCALE_INT      ? "int"
                                                                      : "one");
    fprintf(f, "# int_scale=%d\n", a->int_scale);
    fprintf(f, "# scale120=%u\n", a->scale120);
    fprintf(f, "# logical=%dx%d\n", a->log_w, a->log_h);
    fprintf(f, "# buffer=%dx%d\n", a->buf_w, a->buf_h);
    fprintf(f, "# damage=%s\n", a->damage_mode == DAMAGE_FULL ? "full" : "band");
    fprintf(f, "# alpha=%.3f\n", a->alpha);
    fprintf(f, "# blur=%d\n", a->blur && a->bg_mgr ? 1 : 0);
    fprintf(f, "# floating=%d\n", a->tile ? 0 : 1);
    fprintf(f, "# gpu_passes=%d\n", a->gpu_passes);
    fprintf(f, "# cpu_us=%d\n", a->cpu_us);
    fprintf(f, "# finish=%d\n", a->finish ? 1 : 0);
    fprintf(f, "# warmup_s=%.3f\n", a->warmup_s);
    fprintf(f, "# duration_s=%.3f\n", a->duration_s);
    fprintf(f, "# clock_id=%d\n", a->clock_known ? (int)a->clock_id : -1);
    fprintf(f, "# shm_no_free_buffer=%d\n", a->shm_no_free);
    fprintf(f, "frame,warmup,status,buf_w,buf_h,t_cb_ns,cb_ms,t_start_ns,t_draw_ns,t_commit_ns,"
               "t_presented_ns,t_fb_recv_ns,refresh_ns,seq,flags,vsync,hw_clock,hw_completion,"
               "zero_copy\n");
    static const char *st[] = {"pending", "presented", "discarded", "nofeedback"};
    for (size_t i = 0; i < a->nrec; i++) {
        struct rec *r = &a->recs[i];
        fprintf(f, "%u,%u,%s,%u,%u,%lld,%u,%lld,%lld,%lld,%lld,%lld,%u,%llu,%u,%d,%d,%d,%d\n", r->frame,
                r->warmup, st[r->status], r->buf_w, r->buf_h, (long long)r->t_cb, r->cb_ms,
                (long long)r->t_start, (long long)r->t_draw, (long long)r->t_commit,
                (long long)r->t_presented, (long long)r->t_fb_recv, r->refresh_ns,
                (unsigned long long)r->seq, r->flags,
                !!(r->flags & WP_PRESENTATION_FEEDBACK_KIND_VSYNC),
                !!(r->flags & WP_PRESENTATION_FEEDBACK_KIND_HW_CLOCK),
                !!(r->flags & WP_PRESENTATION_FEEDBACK_KIND_HW_COMPLETION),
                !!(r->flags & WP_PRESENTATION_FEEDBACK_KIND_ZERO_COPY));
    }
}

// ---------------------------------------------------------------- main

static void usage(void) {
    printf(
        "Usage: frame-probe [options]\n"
        "  -d, --duration SEC     run time (default 10)\n"
        "  -w, --warmup SEC       frames in the first SEC are marked warmup (default 1)\n"
        "  -s, --size WxH         logical window size (default 800x500; a tiled window gets\n"
        "                         the size niri configures)\n"
        "  -m, --mode egl|shm     dmabuf via EGL/GLES2 (default) or CPU-filled wl_shm\n"
        "      --scale fractional|int:N|one   buffer scaling (default fractional)\n"
        "      --damage full|band full-surface damage (default) or a moving band only\n"
        "  -g, --gpu-passes N     extra full-window shader passes per frame (EGL GPU load)\n"
        "  -c, --cpu-us N         busy-loop N microseconds per frame (client CPU load)\n"
        "  -a, --alpha A          window opacity 0..1 (default 1 = opaque region set)\n"
        "  -b, --blur             request blur behind the window (ext-background-effect)\n"
        "      --finish           glFinish before swap (t_draw then includes GPU time)\n"
        "      --tile             open as a normal tiled window (default: floating)\n"
        "      --egl-info         print EGL/GL driver and dmabuf modifiers, then run\n"
        "  -o, --out FILE         CSV output (default frame-probe.csv)\n"
        "  -t, --title TEXT       window title (default frame-probe)\n"
        "  -q, --quiet\n");
}

int main(int argc, char **argv) {
    struct app a = {0};
    g_app = &a;
    a.mode = MODE_EGL;
    a.scale_mode = SCALE_FRACTIONAL;
    a.damage_mode = DAMAGE_FULL;
    a.int_scale = 2;
    a.req_w = 800;
    a.req_h = 500;
    a.duration_s = 10;
    a.warmup_s = 1;
    a.alpha = 1.0;
    a.out_path = "frame-probe.csv";
    a.title = "frame-probe";
    a.app_id = "frame-probe";
    a.scale120 = 120;

    static const struct option opts[] = {
        {"duration", required_argument, 0, 'd'}, {"warmup", required_argument, 0, 'w'},
        {"size", required_argument, 0, 's'},     {"mode", required_argument, 0, 'm'},
        {"scale", required_argument, 0, 1},      {"damage", required_argument, 0, 2},
        {"gpu-passes", required_argument, 0, 'g'}, {"cpu-us", required_argument, 0, 'c'},
        {"alpha", required_argument, 0, 'a'},    {"blur", no_argument, 0, 'b'},
        {"finish", no_argument, 0, 3},           {"tile", no_argument, 0, 4},
        {"egl-info", no_argument, 0, 5},         {"out", required_argument, 0, 'o'},
        {"title", required_argument, 0, 't'},    {"quiet", no_argument, 0, 'q'},
        {"help", no_argument, 0, 'h'},           {0, 0, 0, 0}};
    int c;
    while ((c = getopt_long(argc, argv, "d:w:s:m:g:c:a:bo:t:qh", opts, NULL)) != -1) {
        switch (c) {
        case 'd': a.duration_s = atof(optarg); break;
        case 'w': a.warmup_s = atof(optarg); break;
        case 's':
            if (sscanf(optarg, "%dx%d", &a.req_w, &a.req_h) != 2 || a.req_w < 16 || a.req_h < 16)
                die("bad --size, expected WxH");
            break;
        case 'm':
            if (!strcmp(optarg, "egl")) a.mode = MODE_EGL;
            else if (!strcmp(optarg, "shm")) a.mode = MODE_SHM;
            else die("bad --mode (egl|shm)");
            break;
        case 1:
            if (!strcmp(optarg, "fractional")) a.scale_mode = SCALE_FRACTIONAL;
            else if (!strcmp(optarg, "one")) a.scale_mode = SCALE_ONE;
            else if (!strncmp(optarg, "int:", 4)) {
                a.scale_mode = SCALE_INT;
                a.int_scale = atoi(optarg + 4);
                if (a.int_scale < 1 || a.int_scale > 4) die("bad --scale int:N (1..4)");
            } else die("bad --scale (fractional|int:N|one)");
            break;
        case 2:
            if (!strcmp(optarg, "full")) a.damage_mode = DAMAGE_FULL;
            else if (!strcmp(optarg, "band")) a.damage_mode = DAMAGE_BAND;
            else die("bad --damage (full|band)");
            break;
        case 'g': a.gpu_passes = atoi(optarg); break;
        case 'c': a.cpu_us = atoi(optarg); break;
        case 'a':
            a.alpha = atof(optarg);
            if (a.alpha <= 0 || a.alpha > 1) die("bad --alpha (0..1]");
            break;
        case 'b': a.blur = true; break;
        case 3: a.finish = true; break;
        case 4: a.tile = true; break;
        case 5: a.egl_info = true; break;
        case 'o': a.out_path = optarg; break;
        case 't': a.title = optarg; break;
        case 'q': a.quiet = true; break;
        case 'h': usage(); return 0;
        default: usage(); return 2;
        }
    }

    signal(SIGINT, on_signal);
    signal(SIGTERM, on_signal);

    a.display = wl_display_connect(NULL);
    if (!a.display) die("cannot connect to the Wayland display");
    a.registry = wl_display_get_registry(a.display);
    wl_registry_add_listener(a.registry, &reg_listener, &a);
    wl_display_roundtrip(a.display);
    wl_display_roundtrip(a.display); // clock_id, capabilities
    if (!a.compositor || !a.wm_base) die("compositor lacks wl_compositor or xdg_wm_base");
    if (!a.presentation) fprintf(stderr, "frame-probe: WARNING no wp_presentation, no timings\n");
    if (a.mode == MODE_SHM && !a.shm) die("no wl_shm");
    if (a.scale_mode == SCALE_FRACTIONAL && (!a.frac_mgr || !a.viewporter)) {
        fprintf(stderr, "frame-probe: no fractional-scale/viewporter, using --scale one\n");
        a.scale_mode = SCALE_ONE;
    }

    if (a.mode == MODE_EGL) egl_init(&a);

    a.surface = wl_compositor_create_surface(a.compositor);
    if (a.scale_mode == SCALE_FRACTIONAL) {
        a.viewport = wp_viewporter_get_viewport(a.viewporter, a.surface);
        a.frac = wp_fractional_scale_manager_v1_get_fractional_scale(a.frac_mgr, a.surface);
        wp_fractional_scale_v1_add_listener(a.frac, &frac_listener, &a);
    }
    if (a.blur) {
        if (!a.bg_mgr) {
            fprintf(stderr, "frame-probe: compositor has no ext-background-effect, --blur ignored\n");
        } else {
            a.bg_effect = ext_background_effect_manager_v1_get_background_effect(a.bg_mgr, a.surface);
            struct wl_region *r = wl_compositor_create_region(a.compositor);
            wl_region_add(r, 0, 0, INT32_MAX, INT32_MAX);
            ext_background_effect_surface_v1_set_blur_region(a.bg_effect, r);
            wl_region_destroy(r);
        }
    }
    a.xdg_surface = xdg_wm_base_get_xdg_surface(a.wm_base, a.surface);
    xdg_surface_add_listener(a.xdg_surface, &xs_listener, &a);
    a.toplevel = xdg_surface_get_toplevel(a.xdg_surface);
    xdg_toplevel_add_listener(a.toplevel, &tl_listener, &a);
    xdg_toplevel_set_title(a.toplevel, a.title);
    xdg_toplevel_set_app_id(a.toplevel, a.app_id);
    if (!a.tile) {
        // niri opens fixed-height windows as floating (src/window/mod.rs, compute_open_floating).
        xdg_toplevel_set_min_size(a.toplevel, 64, a.req_h);
        xdg_toplevel_set_max_size(a.toplevel, 0, a.req_h);
    }
    a.log_w = a.req_w;
    a.log_h = a.req_h;
    a.size_dirty = true;
    wl_surface_commit(a.surface);

    a.running = true;
    int fd = wl_display_get_fd(a.display);
    a.t_begin = now_ns(&a);
    a.t_end_target = a.t_begin + (int64_t)(a.duration_s * 1e9);

    while (a.running && !g_stop) {
        if (a.configured && a.need_frame) draw_frame(&a);
        while (wl_display_prepare_read(a.display) != 0) wl_display_dispatch_pending(a.display);
        if (wl_display_flush(a.display) < 0 && errno != EAGAIN) {
            wl_display_cancel_read(a.display);
            fprintf(stderr, "frame-probe: display flush failed\n");
            break;
        }
        int64_t left_ms = (a.t_end_target - now_ns(&a)) / 1000000;
        if (left_ms <= 0) {
            wl_display_cancel_read(a.display);
            break;
        }
        struct pollfd p = {.fd = fd, .events = POLLIN};
        int pr = poll(&p, 1, left_ms < 100 ? (int)left_ms : 100);
        if (pr > 0 && (p.revents & POLLIN)) {
            if (wl_display_read_events(a.display) < 0) {
                fprintf(stderr, "frame-probe: connection lost\n");
                break;
            }
        } else {
            wl_display_cancel_read(a.display);
        }
        if (wl_display_dispatch_pending(a.display) < 0) break;
    }

    // Collect outstanding feedback (up to 300 ms), then tear down.
    int64_t until = now_ns(&a) + 300000000LL;
    while (a.feedback_outstanding > 0 && now_ns(&a) < until) {
        wl_display_flush(a.display);
        struct pollfd p = {.fd = fd, .events = POLLIN};
        if (poll(&p, 1, 20) > 0) {
            if (wl_display_dispatch(a.display) < 0) break;
        } else {
            wl_display_dispatch_pending(a.display);
        }
    }

    if (a.mode == MODE_EGL && a.egl_dpy) {
        eglMakeCurrent(a.egl_dpy, EGL_NO_SURFACE, EGL_NO_SURFACE, EGL_NO_CONTEXT);
        if (a.egl_surf) eglDestroySurface(a.egl_dpy, a.egl_surf);
        if (a.egl_win) wl_egl_window_destroy(a.egl_win);
        eglDestroyContext(a.egl_dpy, a.egl_ctx);
        eglTerminate(a.egl_dpy);
    } else {
        shm_destroy_buffers(&a);
    }
    if (a.bg_effect) ext_background_effect_surface_v1_destroy(a.bg_effect);
    if (a.frac) wp_fractional_scale_v1_destroy(a.frac);
    if (a.viewport) wp_viewport_destroy(a.viewport);
    xdg_toplevel_destroy(a.toplevel);
    xdg_surface_destroy(a.xdg_surface);
    wl_surface_destroy(a.surface);
    wl_display_roundtrip(a.display);
    wl_display_disconnect(a.display);

    FILE *f = fopen(a.out_path, "w");
    if (!f) {
        perror(a.out_path);
        return 1;
    }
    write_csv(&a, f);
    fclose(f);
    if (!a.quiet) fprintf(stderr, "frame-probe: %zu frames -> %s\n", a.nrec, a.out_path);
    free(a.recs);
    return 0;
}

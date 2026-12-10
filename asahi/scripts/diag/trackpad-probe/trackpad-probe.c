// trackpad-probe — log every pointer/scroll/gesture event a Wayland client receives, as CSV.
//
// Part of asahi/scripts/diag (Stage G1, trackpad research). No root needed: it is an
// ordinary Wayland client, so it sees exactly what apps see after libinput + niri.
//
// Usage:
//   trackpad-probe [--out FILE] [--duration SEC] [--title TEXT]
//   trackpad-probe --list-globals     print the compositor's globals and exit (no window)
//   trackpad-probe --selftest         bind seat/pointer/relative-pointer/gestures, roundtrip,
//                                     exit 0 if everything needed is present (no window)
//   trackpad-probe --selftest-window  as --selftest, then map the window for ~0.4 s and exit
//
// The window closes on Esc or q (physical keys, layout-independent), on the compositor's
// close request, on SIGINT/SIGTERM, or after --duration seconds. Key codes are never logged.
//
// CSV columns (one row per Wayland event):
//   recv_us   CLOCK_MONOTONIC time the client dispatched the event, in microseconds
//   event     event name (motion, rel, axis, axis_source, axis_stop, axis_v120, axis_dir,
//             frame, button, enter, leave, swipe_begin/update/end, pinch_begin/update/end,
//             hold_begin/end, configure, quit)
//   t         event timestamp from the compositor: ms for wl_pointer/gestures, µs for "rel"
//   a..e      event-specific values, see the table in --help
//
// Lines starting with '#' are metadata (globals, versions, settings).

#define _GNU_SOURCE
#include <errno.h>
#include <getopt.h>
#include <poll.h>
#include <signal.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/utsname.h>
#include <time.h>
#include <unistd.h>

#include <wayland-client.h>

#include "cursor-shape-v1-client-protocol.h"
#include "pointer-gestures-unstable-v1-client-protocol.h"
#include "relative-pointer-unstable-v1-client-protocol.h"
#include "xdg-shell-client-protocol.h"

#define KEY_ESC_CODE 1 // linux/input-event-codes.h KEY_ESC
#define KEY_Q_CODE 16  // KEY_Q

struct probe {
    struct wl_display *display;
    struct wl_registry *registry;
    struct wl_compositor *compositor;
    struct wl_shm *shm;
    struct xdg_wm_base *wm_base;
    struct wl_seat *seat;
    uint32_t seat_version;
    struct wl_pointer *pointer;
    struct wl_keyboard *keyboard;
    struct zwp_relative_pointer_manager_v1 *rel_mgr;
    struct zwp_relative_pointer_v1 *rel;
    struct zwp_pointer_gestures_v1 *gestures;
    uint32_t gestures_version;
    struct zwp_pointer_gesture_swipe_v1 *swipe;
    struct zwp_pointer_gesture_pinch_v1 *pinch;
    struct zwp_pointer_gesture_hold_v1 *hold;
    struct wp_cursor_shape_manager_v1 *cursor_mgr;
    struct wp_cursor_shape_device_v1 *cursor_dev;

    struct wl_surface *surface;
    struct xdg_surface *xdg_surface;
    struct xdg_toplevel *toplevel;
    struct wl_buffer *buffer;
    int buf_w, buf_h;
    int pending_w, pending_h;
    bool configured;

    FILE *out;
    bool list_only;
    uint64_t n_events;
};

static volatile sig_atomic_t quit_flag;
static int exit_code;

static void on_signal(int sig) {
    (void)sig;
    quit_flag = 1;
}

static uint64_t now_us(void) {
    struct timespec ts;
    clock_gettime(CLOCK_MONOTONIC, &ts);
    return (uint64_t)ts.tv_sec * 1000000u + (uint64_t)ts.tv_nsec / 1000u;
}

// One CSV row. Unused value columns are left empty.
static void row(struct probe *p, const char *ev, uint64_t t, int n, const double *v) {
    if (!p->out)
        return;
    fprintf(p->out, "%llu,%s,%llu", (unsigned long long)now_us(), ev, (unsigned long long)t);
    for (int i = 0; i < 5; i++) {
        if (i < n)
            fprintf(p->out, ",%.6f", v[i]);
        else
            fputs(",", p->out);
    }
    fputc('\n', p->out);
    p->n_events++;
}

#define ROW(p, ev, t, ...)                                                                     \
    do {                                                                                       \
        const double vals_[] = {__VA_ARGS__};                                                  \
        row((p), (ev), (t), (int)(sizeof(vals_) / sizeof(vals_[0])), vals_);                  \
    } while (0)

static void row0(struct probe *p, const char *ev, uint64_t t) {
    row(p, ev, t, 0, NULL);
}

// ---------------------------------------------------------------- shm buffer + drawing

static struct wl_buffer *make_buffer(struct probe *p, int w, int h) {
    int stride = w * 4;
    size_t size = (size_t)stride * (size_t)h;
    int fd = memfd_create("trackpad-probe", MFD_CLOEXEC);
    if (fd < 0)
        return NULL;
    if (ftruncate(fd, (off_t)size) < 0) {
        close(fd);
        return NULL;
    }
    uint32_t *px = mmap(NULL, size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, 0);
    if (px == MAP_FAILED) {
        close(fd);
        return NULL;
    }
    // Dark background with a 50 px grid and a 10 px fine grid near the centre, so slow
    // and fast strokes can be judged against something visible.
    for (int y = 0; y < h; y++) {
        for (int x = 0; x < w; x++) {
            uint32_t c = 0xff16161e;
            bool fine = abs(x - w / 2) < 120 && abs(y - h / 2) < 120;
            if (x % 50 == 0 || y % 50 == 0)
                c = 0xff3a3a4a;
            else if (fine && (x % 10 == 0 || y % 10 == 0))
                c = 0xff262633;
            if (abs(x - w / 2) <= 1 || abs(y - h / 2) <= 1)
                c = 0xff7a5af5;
            px[y * w + x] = c;
        }
    }
    munmap(px, size);
    struct wl_shm_pool *pool = wl_shm_create_pool(p->shm, fd, (int32_t)size);
    struct wl_buffer *buf = wl_shm_pool_create_buffer(pool, 0, w, h, stride, WL_SHM_FORMAT_XRGB8888);
    wl_shm_pool_destroy(pool);
    close(fd);
    return buf;
}

static void buffer_release(void *data, struct wl_buffer *buffer) {
    (void)data;
    (void)buffer;
}
static const struct wl_buffer_listener buffer_listener = {.release = buffer_release};

static void redraw(struct probe *p) {
    int w = p->pending_w > 0 ? p->pending_w : 900;
    int h = p->pending_h > 0 ? p->pending_h : 600;
    if (!p->buffer || w != p->buf_w || h != p->buf_h) {
        if (p->buffer)
            wl_buffer_destroy(p->buffer);
        p->buffer = make_buffer(p, w, h);
        if (!p->buffer) {
            fprintf(stderr, "trackpad-probe: cannot allocate a %dx%d shm buffer\n", w, h);
            exit_code = 1;
            quit_flag = 1;
            return;
        }
        wl_buffer_add_listener(p->buffer, &buffer_listener, p);
        p->buf_w = w;
        p->buf_h = h;
    }
    wl_surface_attach(p->surface, p->buffer, 0, 0);
    wl_surface_damage_buffer(p->surface, 0, 0, w, h);
    wl_surface_commit(p->surface);
}

// ---------------------------------------------------------------- xdg-shell

static void wm_ping(void *data, struct xdg_wm_base *wm, uint32_t serial) {
    (void)data;
    xdg_wm_base_pong(wm, serial);
}
static const struct xdg_wm_base_listener wm_listener = {.ping = wm_ping};

static void xdg_surface_configure(void *data, struct xdg_surface *xs, uint32_t serial) {
    struct probe *p = data;
    xdg_surface_ack_configure(xs, serial);
    p->configured = true;
    redraw(p);
    ROW(p, "configure", 0, p->buf_w, p->buf_h);
}
static const struct xdg_surface_listener xdg_surface_listener = {.configure = xdg_surface_configure};

static void toplevel_configure(void *data, struct xdg_toplevel *t, int32_t w, int32_t h,
                               struct wl_array *states) {
    (void)t;
    (void)states;
    struct probe *p = data;
    p->pending_w = w;
    p->pending_h = h;
}
static void toplevel_close(void *data, struct xdg_toplevel *t) {
    (void)data;
    (void)t;
    quit_flag = 1;
}
static void toplevel_bounds(void *data, struct xdg_toplevel *t, int32_t w, int32_t h) {
    (void)data, (void)t, (void)w, (void)h;
}
static void toplevel_caps(void *data, struct xdg_toplevel *t, struct wl_array *caps) {
    (void)data, (void)t, (void)caps;
}
static const struct xdg_toplevel_listener toplevel_listener = {
    .configure = toplevel_configure,
    .close = toplevel_close,
    .configure_bounds = toplevel_bounds,
    .wm_capabilities = toplevel_caps,
};

// ---------------------------------------------------------------- wl_pointer

static void ptr_enter(void *data, struct wl_pointer *ptr, uint32_t serial, struct wl_surface *s,
                      wl_fixed_t x, wl_fixed_t y) {
    (void)ptr;
    (void)s;
    struct probe *p = data;
    if (p->cursor_dev)
        wp_cursor_shape_device_v1_set_shape(p->cursor_dev, serial,
                                            WP_CURSOR_SHAPE_DEVICE_V1_SHAPE_CROSSHAIR);
    ROW(p, "enter", 0, wl_fixed_to_double(x), wl_fixed_to_double(y));
}
static void ptr_leave(void *data, struct wl_pointer *ptr, uint32_t serial, struct wl_surface *s) {
    (void)ptr, (void)serial, (void)s;
    row0(data, "leave", 0);
}
static void ptr_motion(void *data, struct wl_pointer *ptr, uint32_t time, wl_fixed_t x, wl_fixed_t y) {
    (void)ptr;
    ROW((struct probe *)data, "motion", time, wl_fixed_to_double(x), wl_fixed_to_double(y));
}
static void ptr_button(void *data, struct wl_pointer *ptr, uint32_t serial, uint32_t time,
                       uint32_t button, uint32_t state) {
    (void)ptr, (void)serial;
    ROW((struct probe *)data, "button", time, button, state);
}
static void ptr_axis(void *data, struct wl_pointer *ptr, uint32_t time, uint32_t axis, wl_fixed_t v) {
    (void)ptr;
    ROW((struct probe *)data, "axis", time, axis, wl_fixed_to_double(v));
}
static void ptr_frame(void *data, struct wl_pointer *ptr) {
    (void)ptr;
    row0(data, "frame", 0);
}
static void ptr_axis_source(void *data, struct wl_pointer *ptr, uint32_t src) {
    (void)ptr;
    ROW((struct probe *)data, "axis_source", 0, src);
}
static void ptr_axis_stop(void *data, struct wl_pointer *ptr, uint32_t time, uint32_t axis) {
    (void)ptr;
    ROW((struct probe *)data, "axis_stop", time, axis);
}
static void ptr_axis_discrete(void *data, struct wl_pointer *ptr, uint32_t axis, int32_t d) {
    (void)ptr;
    ROW((struct probe *)data, "axis_discrete", 0, axis, d);
}
static void ptr_axis_value120(void *data, struct wl_pointer *ptr, uint32_t axis, int32_t v) {
    (void)ptr;
    ROW((struct probe *)data, "axis_v120", 0, axis, v);
}
static void ptr_axis_dir(void *data, struct wl_pointer *ptr, uint32_t axis, uint32_t dir) {
    (void)ptr;
    ROW((struct probe *)data, "axis_dir", 0, axis, dir);
}
static void ptr_warp(void *data, struct wl_pointer *ptr, wl_fixed_t x, wl_fixed_t y) {
    (void)ptr;
    ROW((struct probe *)data, "warp", 0, wl_fixed_to_double(x), wl_fixed_to_double(y));
}
static const struct wl_pointer_listener pointer_listener = {
    .enter = ptr_enter,
    .leave = ptr_leave,
    .motion = ptr_motion,
    .button = ptr_button,
    .axis = ptr_axis,
    .frame = ptr_frame,
    .axis_source = ptr_axis_source,
    .axis_stop = ptr_axis_stop,
    .axis_discrete = ptr_axis_discrete,
    .axis_value120 = ptr_axis_value120,
    .axis_relative_direction = ptr_axis_dir,
    .warp = ptr_warp,
};

// ---------------------------------------------------------------- relative pointer

static void rel_motion(void *data, struct zwp_relative_pointer_v1 *r, uint32_t hi, uint32_t lo,
                       wl_fixed_t dx, wl_fixed_t dy, wl_fixed_t dxu, wl_fixed_t dyu) {
    (void)r;
    uint64_t utime = ((uint64_t)hi << 32) | lo;
    ROW((struct probe *)data, "rel", utime, wl_fixed_to_double(dx), wl_fixed_to_double(dy),
        wl_fixed_to_double(dxu), wl_fixed_to_double(dyu));
}
static const struct zwp_relative_pointer_v1_listener rel_listener = {.relative_motion = rel_motion};

// ---------------------------------------------------------------- gestures

static void sw_begin(void *data, struct zwp_pointer_gesture_swipe_v1 *g, uint32_t serial,
                     uint32_t time, struct wl_surface *s, uint32_t fingers) {
    (void)g, (void)serial, (void)s;
    ROW((struct probe *)data, "swipe_begin", time, fingers);
}
static void sw_update(void *data, struct zwp_pointer_gesture_swipe_v1 *g, uint32_t time,
                      wl_fixed_t dx, wl_fixed_t dy) {
    (void)g;
    ROW((struct probe *)data, "swipe_update", time, wl_fixed_to_double(dx), wl_fixed_to_double(dy));
}
static void sw_end(void *data, struct zwp_pointer_gesture_swipe_v1 *g, uint32_t serial,
                   uint32_t time, int32_t cancelled) {
    (void)g, (void)serial;
    ROW((struct probe *)data, "swipe_end", time, cancelled);
}
static const struct zwp_pointer_gesture_swipe_v1_listener swipe_listener = {
    .begin = sw_begin, .update = sw_update, .end = sw_end};

static void pi_begin(void *data, struct zwp_pointer_gesture_pinch_v1 *g, uint32_t serial,
                     uint32_t time, struct wl_surface *s, uint32_t fingers) {
    (void)g, (void)serial, (void)s;
    ROW((struct probe *)data, "pinch_begin", time, fingers);
}
static void pi_update(void *data, struct zwp_pointer_gesture_pinch_v1 *g, uint32_t time,
                      wl_fixed_t dx, wl_fixed_t dy, wl_fixed_t scale, wl_fixed_t rot) {
    (void)g;
    ROW((struct probe *)data, "pinch_update", time, wl_fixed_to_double(dx), wl_fixed_to_double(dy),
        wl_fixed_to_double(scale), wl_fixed_to_double(rot));
}
static void pi_end(void *data, struct zwp_pointer_gesture_pinch_v1 *g, uint32_t serial,
                   uint32_t time, int32_t cancelled) {
    (void)g, (void)serial;
    ROW((struct probe *)data, "pinch_end", time, cancelled);
}
static const struct zwp_pointer_gesture_pinch_v1_listener pinch_listener = {
    .begin = pi_begin, .update = pi_update, .end = pi_end};

static void ho_begin(void *data, struct zwp_pointer_gesture_hold_v1 *g, uint32_t serial,
                     uint32_t time, struct wl_surface *s, uint32_t fingers) {
    (void)g, (void)serial, (void)s;
    ROW((struct probe *)data, "hold_begin", time, fingers);
}
static void ho_end(void *data, struct zwp_pointer_gesture_hold_v1 *g, uint32_t serial,
                   uint32_t time, int32_t cancelled) {
    (void)g, (void)serial;
    ROW((struct probe *)data, "hold_end", time, cancelled);
}
static const struct zwp_pointer_gesture_hold_v1_listener hold_listener = {.begin = ho_begin,
                                                                           .end = ho_end};

// ---------------------------------------------------------------- keyboard (quit keys only)

static void kb_keymap(void *data, struct wl_keyboard *kb, uint32_t fmt, int32_t fd, uint32_t size) {
    (void)data, (void)kb, (void)fmt, (void)size;
    close(fd);
}
static void kb_enter(void *data, struct wl_keyboard *kb, uint32_t serial, struct wl_surface *s,
                     struct wl_array *keys) {
    (void)data, (void)kb, (void)serial, (void)s, (void)keys;
}
static void kb_leave(void *data, struct wl_keyboard *kb, uint32_t serial, struct wl_surface *s) {
    (void)data, (void)kb, (void)serial, (void)s;
}
static void kb_key(void *data, struct wl_keyboard *kb, uint32_t serial, uint32_t time,
                   uint32_t key, uint32_t state) {
    (void)kb, (void)serial;
    // Key codes are deliberately not logged (privacy); only the quit keys are acted upon.
    if (state == WL_KEYBOARD_KEY_STATE_PRESSED && (key == KEY_ESC_CODE || key == KEY_Q_CODE)) {
        row0(data, "quit", time);
        quit_flag = 1;
    }
}
static void kb_mods(void *data, struct wl_keyboard *kb, uint32_t serial, uint32_t d, uint32_t l,
                    uint32_t lk, uint32_t g) {
    (void)data, (void)kb, (void)serial, (void)d, (void)l, (void)lk, (void)g;
}
static void kb_repeat(void *data, struct wl_keyboard *kb, int32_t rate, int32_t delay) {
    (void)data, (void)kb, (void)rate, (void)delay;
}
static const struct wl_keyboard_listener keyboard_listener = {
    .keymap = kb_keymap,
    .enter = kb_enter,
    .leave = kb_leave,
    .key = kb_key,
    .modifiers = kb_mods,
    .repeat_info = kb_repeat,
};

// ---------------------------------------------------------------- seat + registry

static void seat_caps(void *data, struct wl_seat *seat, uint32_t caps) {
    struct probe *p = data;
    if ((caps & WL_SEAT_CAPABILITY_POINTER) && !p->pointer) {
        p->pointer = wl_seat_get_pointer(seat);
        wl_pointer_add_listener(p->pointer, &pointer_listener, p);
    }
    if ((caps & WL_SEAT_CAPABILITY_KEYBOARD) && !p->keyboard) {
        p->keyboard = wl_seat_get_keyboard(seat);
        wl_keyboard_add_listener(p->keyboard, &keyboard_listener, p);
    }
}
static void seat_name(void *data, struct wl_seat *seat, const char *name) {
    (void)seat;
    struct probe *p = data;
    if (p->out)
        fprintf(p->out, "# seat_name=%s\n", name);
}
static const struct wl_seat_listener seat_listener = {.capabilities = seat_caps, .name = seat_name};

static uint32_t umin(uint32_t a, uint32_t b) {
    return a < b ? a : b;
}

static void reg_global(void *data, struct wl_registry *reg, uint32_t name, const char *iface,
                       uint32_t version) {
    struct probe *p = data;
    if (p->list_only) {
        printf("%-45s v%u\n", iface, version);
    } else if (p->out) {
        fprintf(p->out, "# global %s v%u\n", iface, version);
    }
    if (!strcmp(iface, wl_compositor_interface.name)) {
        p->compositor = wl_registry_bind(reg, name, &wl_compositor_interface, umin(version, 4));
    } else if (!strcmp(iface, wl_shm_interface.name)) {
        p->shm = wl_registry_bind(reg, name, &wl_shm_interface, 1);
    } else if (!strcmp(iface, xdg_wm_base_interface.name)) {
        p->wm_base = wl_registry_bind(reg, name, &xdg_wm_base_interface, umin(version, 5));
        xdg_wm_base_add_listener(p->wm_base, &wm_listener, p);
    } else if (!strcmp(iface, wl_seat_interface.name) && !p->seat) {
        // v9 = axis_relative_direction; newer events (warp, v11) are not needed.
        p->seat_version = umin(version, 9);
        p->seat = wl_registry_bind(reg, name, &wl_seat_interface, p->seat_version);
        wl_seat_add_listener(p->seat, &seat_listener, p);
    } else if (!strcmp(iface, zwp_relative_pointer_manager_v1_interface.name)) {
        p->rel_mgr = wl_registry_bind(reg, name, &zwp_relative_pointer_manager_v1_interface, 1);
    } else if (!strcmp(iface, zwp_pointer_gestures_v1_interface.name)) {
        p->gestures_version = umin(version, 3);
        p->gestures = wl_registry_bind(reg, name, &zwp_pointer_gestures_v1_interface,
                                       p->gestures_version);
    } else if (!strcmp(iface, wp_cursor_shape_manager_v1_interface.name)) {
        p->cursor_mgr = wl_registry_bind(reg, name, &wp_cursor_shape_manager_v1_interface, 1);
    }
}
static void reg_remove(void *data, struct wl_registry *reg, uint32_t name) {
    (void)data, (void)reg, (void)name;
}
static const struct wl_registry_listener registry_listener = {.global = reg_global,
                                                               .global_remove = reg_remove};

// ---------------------------------------------------------------- main

static void usage(FILE *f) {
    fputs("usage: trackpad-probe [--out FILE] [--duration SEC] [--title TEXT]\n"
          "       trackpad-probe --list-globals | --selftest | --selftest-window\n"
          "\n"
          "Opens a window and logs every pointer event it receives as CSV. Close with Esc or q.\n"
          "Default output: $XDG_STATE_HOME/trackpad-probe/probe-YYYYmmdd-HHMMSS.csv\n"
          "(~/.local/state/... when XDG_STATE_HOME is unset). Analyse with analyze.py.\n"
          "\n"
          "event          t        a            b         c           d\n"
          "motion         ms       x            y\n"
          "rel            us       dx (accel)   dy        dx_unaccel  dy_unaccel\n"
          "axis           ms       axis 0=v 1=h value\n"
          "axis_source    -        source 0=wheel 1=finger 2=continuous 3=wheel_tilt\n"
          "axis_stop      ms       axis\n"
          "axis_v120      -        axis         value120\n"
          "axis_dir       -        axis         0=identical 1=inverted (natural scroll)\n"
          "button         ms       button       state\n"
          "swipe_begin    ms       fingers\n"
          "swipe_update   ms       dx           dy\n"
          "swipe_end      ms       cancelled\n"
          "pinch_update   ms       dx           dy        scale       rotation\n"
          "hold_begin/end ms       fingers/cancelled\n",
          f);
}

static char *default_out_path(void) {
    const char *state = getenv("XDG_STATE_HOME");
    const char *home = getenv("HOME");
    char dir[4096];
    if (state && *state)
        snprintf(dir, sizeof dir, "%s/trackpad-probe", state);
    else if (home && *home)
        snprintf(dir, sizeof dir, "%s/.local/state/trackpad-probe", home);
    else
        snprintf(dir, sizeof dir, ".");
    // mkdir -p for the last two components is enough for ~/.local/state/trackpad-probe.
    char parent[4096];
    snprintf(parent, sizeof parent, "%s", dir);
    char *slash = strrchr(parent, '/');
    if (slash) {
        *slash = '\0';
        mkdir(parent, 0700);
    }
    mkdir(dir, 0700);
    time_t t = time(NULL);
    struct tm tm;
    localtime_r(&t, &tm);
    char stamp[32];
    strftime(stamp, sizeof stamp, "%Y%m%d-%H%M%S", &tm);
    char *path = NULL;
    if (asprintf(&path, "%s/probe-%s.csv", dir, stamp) < 0)
        return NULL;
    return path;
}

int main(int argc, char **argv) {
    struct probe p = {0};
    const char *out_path = NULL;
    const char *title = "trackpad-probe (Esc/q to quit)";
    double duration = 0;
    bool selftest = false, selftest_window = false;

    static const struct option opts[] = {
        {"out", required_argument, 0, 'o'},      {"duration", required_argument, 0, 'd'},
        {"title", required_argument, 0, 't'},    {"list-globals", no_argument, 0, 'l'},
        {"selftest", no_argument, 0, 's'},       {"selftest-window", no_argument, 0, 'w'},
        {"help", no_argument, 0, 'h'},           {0, 0, 0, 0},
    };
    int c;
    while ((c = getopt_long(argc, argv, "o:d:t:lswh", opts, NULL)) != -1) {
        switch (c) {
        case 'o': out_path = optarg; break;
        case 'd': duration = strtod(optarg, NULL); break;
        case 't': title = optarg; break;
        case 'l': p.list_only = true; break;
        case 's': selftest = true; break;
        case 'w': selftest = selftest_window = true; break;
        case 'h': usage(stdout); return 0;
        default: usage(stderr); return 2;
        }
    }

    struct sigaction sa = {0};
    sa.sa_handler = on_signal;
    sigaction(SIGINT, &sa, NULL);
    sigaction(SIGTERM, &sa, NULL);
    sigaction(SIGHUP, &sa, NULL);

    p.display = wl_display_connect(NULL);
    if (!p.display) {
        fprintf(stderr, "trackpad-probe: cannot connect to the Wayland display "
                        "(WAYLAND_DISPLAY unset?)\n");
        return 1;
    }

    char *alloc_path = NULL;
    if (!p.list_only && !selftest) {
        if (!out_path)
            out_path = alloc_path = default_out_path();
        if (!out_path || !(p.out = fopen(out_path, "w"))) {
            fprintf(stderr, "trackpad-probe: cannot open output %s: %s\n",
                    out_path ? out_path : "(null)", strerror(errno));
            return 1;
        }
        setvbuf(p.out, NULL, _IOFBF, 1 << 16);
        struct utsname u;
        uname(&u);
        time_t t = time(NULL);
        fprintf(p.out, "# trackpad-probe v1\n# started_unix=%lld\n# kernel=%s\n",
                (long long)t, u.release);
        fputs("recv_us,event,t,a,b,c,d,e\n", p.out);
    }

    p.registry = wl_display_get_registry(p.display);
    wl_registry_add_listener(p.registry, &registry_listener, &p);
    wl_display_roundtrip(p.display); // globals
    if (p.list_only) {
        wl_display_disconnect(p.display);
        return 0;
    }
    wl_display_roundtrip(p.display); // seat capabilities -> pointer/keyboard

    bool ok = true;
    const struct {
        const char *what;
        const void *ptr;
    } need[] = {
        {"wl_compositor", p.compositor}, {"wl_shm", p.shm},       {"xdg_wm_base", p.wm_base},
        {"wl_seat", p.seat},             {"wl_pointer", p.pointer},
        {"zwp_relative_pointer_manager_v1", p.rel_mgr},
        {"zwp_pointer_gestures_v1", p.gestures},
    };
    for (size_t i = 0; i < sizeof need / sizeof need[0]; i++) {
        if (!need[i].ptr) {
            fprintf(stderr, "trackpad-probe: missing %s\n", need[i].what);
            ok = false;
        }
    }
    if (!ok) {
        wl_display_disconnect(p.display);
        return 1;
    }

    p.rel = zwp_relative_pointer_manager_v1_get_relative_pointer(p.rel_mgr, p.pointer);
    zwp_relative_pointer_v1_add_listener(p.rel, &rel_listener, &p);
    p.swipe = zwp_pointer_gestures_v1_get_swipe_gesture(p.gestures, p.pointer);
    zwp_pointer_gesture_swipe_v1_add_listener(p.swipe, &swipe_listener, &p);
    p.pinch = zwp_pointer_gestures_v1_get_pinch_gesture(p.gestures, p.pointer);
    zwp_pointer_gesture_pinch_v1_add_listener(p.pinch, &pinch_listener, &p);
    if (p.gestures_version >= ZWP_POINTER_GESTURES_V1_GET_HOLD_GESTURE_SINCE_VERSION) {
        p.hold = zwp_pointer_gestures_v1_get_hold_gesture(p.gestures, p.pointer);
        zwp_pointer_gesture_hold_v1_add_listener(p.hold, &hold_listener, &p);
    }
    if (p.cursor_mgr)
        p.cursor_dev = wp_cursor_shape_manager_v1_get_pointer(p.cursor_mgr, p.pointer);

    if (p.out)
        fprintf(p.out, "# wl_seat_bound=v%u pointer_gestures_bound=v%u cursor_shape=%s\n",
                p.seat_version, p.gestures_version, p.cursor_mgr ? "yes" : "no");

    if (selftest) {
        if (wl_display_roundtrip(p.display) < 0) {
            fprintf(stderr, "trackpad-probe: protocol error during selftest\n");
            return 1;
        }
        printf("selftest: wl_seat v%u, zwp_relative_pointer_manager_v1 ok, "
               "zwp_pointer_gestures_v1 v%u (swipe, pinch%s), cursor-shape %s\n",
               p.seat_version, p.gestures_version, p.hold ? ", hold" : "",
               p.cursor_mgr ? "yes" : "no");
        if (!selftest_window) {
            wl_display_disconnect(p.display);
            return 0;
        }
        duration = 0.4;
    }

    p.surface = wl_compositor_create_surface(p.compositor);
    p.xdg_surface = xdg_wm_base_get_xdg_surface(p.wm_base, p.surface);
    xdg_surface_add_listener(p.xdg_surface, &xdg_surface_listener, &p);
    p.toplevel = xdg_surface_get_toplevel(p.xdg_surface);
    xdg_toplevel_add_listener(p.toplevel, &toplevel_listener, &p);
    xdg_toplevel_set_title(p.toplevel, title);
    xdg_toplevel_set_app_id(p.toplevel, "trackpad-probe");
    wl_surface_commit(p.surface);

    if (!selftest)
        fprintf(stderr, "trackpad-probe: logging to %s — Esc or q closes the window\n", out_path);

    uint64_t start = now_us();
    uint64_t last_flush = start;
    int fd = wl_display_get_fd(p.display);
    while (!quit_flag) {
        while (wl_display_prepare_read(p.display) != 0)
            wl_display_dispatch_pending(p.display);
        if (wl_display_flush(p.display) < 0 && errno != EAGAIN) {
            wl_display_cancel_read(p.display);
            break;
        }
        int timeout = 200;
        if (duration > 0) {
            double left_ms = duration * 1000.0 - (double)(now_us() - start) / 1000.0;
            if (left_ms <= 0) {
                wl_display_cancel_read(p.display);
                break;
            }
            if (left_ms < timeout)
                timeout = (int)left_ms + 1;
        }
        struct pollfd pfd = {.fd = fd, .events = POLLIN};
        int r = poll(&pfd, 1, timeout);
        if (r > 0 && (pfd.revents & POLLIN)) {
            if (wl_display_read_events(p.display) < 0)
                break;
        } else {
            wl_display_cancel_read(p.display);
            if (r < 0 && errno != EINTR)
                break;
            if (pfd.revents & (POLLERR | POLLHUP))
                break;
        }
        if (wl_display_dispatch_pending(p.display) < 0)
            break;
        if (p.out && now_us() - last_flush > 1000000) {
            fflush(p.out);
            last_flush = now_us();
        }
    }

    int err = wl_display_get_error(p.display);
    if (err) {
        fprintf(stderr, "trackpad-probe: Wayland connection error %d\n", err);
        exit_code = 1;
    }
    if (selftest_window && !err)
        printf("selftest-window: configured=%s size=%dx%d events=%llu\n",
               p.configured ? "yes" : "no", p.buf_w, p.buf_h, (unsigned long long)p.n_events);
    if (selftest_window && !p.configured)
        exit_code = 1;

    if (p.out) {
        fprintf(p.out, "# stopped_after_s=%.3f events=%llu\n", (double)(now_us() - start) / 1e6,
                (unsigned long long)p.n_events);
        fclose(p.out);
        if (!selftest)
            fprintf(stderr, "trackpad-probe: %llu events written to %s\n",
                    (unsigned long long)p.n_events, out_path);
    }
    free(alloc_path);

    // Orderly teardown so the compositor unmaps the window at once.
    if (p.hold)
        zwp_pointer_gesture_hold_v1_destroy(p.hold);
    if (p.pinch)
        zwp_pointer_gesture_pinch_v1_destroy(p.pinch);
    if (p.swipe)
        zwp_pointer_gesture_swipe_v1_destroy(p.swipe);
    if (p.rel)
        zwp_relative_pointer_v1_destroy(p.rel);
    if (p.cursor_dev)
        wp_cursor_shape_device_v1_destroy(p.cursor_dev);
    if (p.toplevel)
        xdg_toplevel_destroy(p.toplevel);
    if (p.xdg_surface)
        xdg_surface_destroy(p.xdg_surface);
    if (p.surface)
        wl_surface_destroy(p.surface);
    if (p.buffer)
        wl_buffer_destroy(p.buffer);
    if (!err)
        wl_display_roundtrip(p.display);
    wl_display_disconnect(p.display);
    return exit_code;
}

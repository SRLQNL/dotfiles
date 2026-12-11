#!/usr/bin/env python3
"""Center floating windows that open fresh. Fix tiling windows with wrong size/position.

Only windows that are floating when they first appear are centred (dialogs, pavucontrol, Happ...):
niri places them before the app settles its size, so they end up off-centre. Windows that become
floating later are placed by whoever floated them (Mod+F: toggle-large.sh centres at the final size),
and Firefox picture-in-picture keeps the corner given by its window rule (Stage H, QA-22).
"""

import fcntl
import heapq
import json
import os
import subprocess
import sys
import threading
import time

QUIET_DELAY_SECONDS = 0.15

handled = set()
first_floating = {}  # window id -> was it floating in its first event?
pending = {}
pending_heap = []
pending_cv = threading.Condition()

# Floating windows that keep the position from their niri window rule (rules.kdl).
KEEP_POSITION = {
    ("firefox", "Picture-in-Picture"),
}

# Tiling windows that need to be maximized and scrolled into view on open.
FORCE_MAXIMIZE = {
    ("org.telegram.desktop", "Просмотр медиа"),
}


def take_lock():
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "/tmp")
    lock_path = os.path.join(
        runtime_dir, f"niri-float-center-daemon-{os.getuid()}.lock"
    )
    lock_file = open(lock_path, "w")
    try:
        fcntl.flock(lock_file, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit(0)
    return lock_file


def run(args):
    subprocess.run(
        ["niri", "msg", "action"] + args,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        check=False,
    )


def actions_for_window(win):
    win_id = str(win["id"])
    is_floating = win.get("is_floating", False)
    app_id = win.get("app_id", "")
    title = win.get("title", "")

    if not is_floating and (app_id, title) in FORCE_MAXIMIZE:
        return (
            ["focus-window", "--id", win_id],
            ["set-column-width", "100%"],
            ["reset-window-height"],
            ["center-column"],
        )

    if is_floating:
        if not first_floating.get(win["id"], False) or (app_id, title) in KEEP_POSITION:
            return None
        return (["center-window", "--id", win_id],)

    return None


def schedule(win_id, actions):
    deadline = time.monotonic() + QUIET_DELAY_SECONDS
    with pending_cv:
        if win_id in handled:
            return
        pending[win_id] = (deadline, actions)
        heapq.heappush(pending_heap, (deadline, win_id))
        pending_cv.notify()


def cancel(win_id):
    with pending_cv:
        pending.pop(win_id, None)
        handled.discard(win_id)
        pending_cv.notify()


def action_worker():
    while True:
        with pending_cv:
            while not pending_heap:
                pending_cv.wait()

            deadline, win_id = pending_heap[0]
            delay = deadline - time.monotonic()
            if delay > 0:
                pending_cv.wait(delay)
                continue

            heapq.heappop(pending_heap)
            current = pending.get(win_id)
            if current is None or current[0] != deadline:
                continue

            _, actions = pending.pop(win_id)
            handled.add(win_id)

        for action in actions:
            run(action)


# Keep the descriptor alive so the flock remains held.
lock_file = take_lock()
threading.Thread(target=action_worker, daemon=True).start()

while True:
    proc = subprocess.Popen(
        ["niri", "msg", "--json", "event-stream"],
        stdout=subprocess.PIPE,
        text=True,
    )

    for line in proc.stdout:
        line = line.strip()
        if not line:
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            continue

        if "WindowsChanged" in event:
            # Initial state burst (daemon start, niri config reload): these windows are not new.
            for w in event["WindowsChanged"]["windows"]:
                first_floating.setdefault(w["id"], False)
            continue

        if "WindowOpenedOrChanged" in event:
            win = event["WindowOpenedOrChanged"]["window"]
            win_id = win["id"]
            first_floating.setdefault(win_id, bool(win.get("is_floating", False)))
            with pending_cv:
                already_handled = win_id in handled
            if already_handled:
                continue

            actions = actions_for_window(win)
            if actions:
                schedule(win_id, actions)
            else:
                cancel(win_id)

        elif "WindowClosed" in event:
            win_id = event["WindowClosed"].get("id")
            if win_id:
                cancel(win_id)
                first_floating.pop(win_id, None)

    proc.wait()
    # niri event-stream ended (config reload or compositor restart);
    # clear stale window state and reconnect after a brief pause.
    with pending_cv:
        handled.clear()
        pending.clear()
        first_floating.clear()
        pending_cv.notify_all()
    time.sleep(1)

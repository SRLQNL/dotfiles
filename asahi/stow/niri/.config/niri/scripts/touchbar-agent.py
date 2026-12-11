#!/usr/bin/env python3
"""touchbar-agent — keeps the "live" Touch Bar in step with the session (Stage I).

The Touch Bar daemon (tiny-dfr-nocturne, a system service running as nobody) draws the bar and
sends key codes. It cannot see the Wayland session, so this user agent tells it over
/run/tiny-dfr-nocturne/socket (group wheel, 0660):

  layer <name>                 app layer for the focused niri window (LAYERS below)
  set playing 0|1              the player media.sh would act on is playing (▶/⏸ icon)
  set artist|title <text>      that player's track (the "now playing" widget)
  set volume 0..100|-          default sink level, set muted 0|1
  set mic-muted 0|1            default source muted
  set dnd 0|1                  swaync Do Not Disturb

and receives "slider volume|brightness N" when a slider moves. It then runs osd.sh
(volume set N / screen set N), which changes the level and shows the swaync popup, also under
Do Not Disturb (D40). Slider events are coalesced: one osd.sh at a time, always the newest value.

Only event streams, no polling: niri msg event-stream, playerctl --follow, pactl subscribe,
swaync-client --subscribe. Each is optional; if a tool is missing that part of the bar stays
static. Track titles are never logged.

Test hooks (env): TOUCHBAR_SOCKET, TOUCHBAR_OSD, TOUCHBAR_MEDIA; MEDIA_ONLY passes through to
media.sh. Runs as touchbar-agent.service (stow package `session`).
"""

import asyncio
import fcntl
import json
import os
import re
import shutil
import signal
import sys
import unicodedata

HOME = os.path.expanduser("~")
SCRIPTS = os.path.join(HOME, ".config/niri/scripts")
SOCKET = os.environ.get("TOUCHBAR_SOCKET", "/run/tiny-dfr-nocturne/socket")
OSD = os.environ.get("TOUCHBAR_OSD", os.path.join(SCRIPTS, "osd.sh"))
MEDIA = os.environ.get("TOUCHBAR_MEDIA", os.path.join(SCRIPTS, "media.sh"))

# app_id (regex, whole match) -> layer name in /etc/tiny-dfr-nocturne/config.toml [AppLayers].
# Anything else, and an empty workspace, gets the full "default" layer.
LAYERS = [
    (r"firefox|firefox-esr|librewolf|org\.mozilla\.firefox|chromium|google-chrome", "browser"),
    (r"foot|footclient|kitty|Alacritty|com\.mitchellh\.ghostty|org\.gnome\.Console", "terminal"),
    (r"org\.telegram\.desktop|telegramdesktop", "telegram"),
    (r"thunar|Thunar|org\.xfce\.thunar", "files"),
    (r"code|Code|code-oss|code-url-handler|com\.microsoft\.VSCode|visual-studio-code", "code"),
    (r"libreoffice-writer", "writer"),
    (r"libreoffice-calc", "calc"),
    (r"libreoffice-impress", "impress"),
    (r"mpv", "mpv"),
    (r"spotifast|spotify|Spotify", "spotify"),
]
LAYER_RES = [(re.compile(rx), name) for rx, name in LAYERS]

MAX_CHARS = 200  # the daemon's limit for a text value
MAX_BYTES = 480  # and a whole line must stay under 512 bytes


def log(msg):
    print(f"touchbar-agent: {msg}", file=sys.stderr, flush=True)


def layer_for(app_id):
    for rx, name in LAYER_RES:
        if rx.fullmatch(app_id or ""):
            return name
    return "default"


def clean(text):
    """One printable line the daemon accepts: control characters become spaces, runs of white
    space collapse, cut to MAX_CHARS characters and MAX_BYTES bytes (on a character boundary)."""
    text = "".join(" " if unicodedata.category(ch) == "Cc" else ch for ch in text)
    text = " ".join(text.split())[:MAX_CHARS]
    while len(text.encode()) > MAX_BYTES:
        text = text[:-1]
    return text


class Agent:
    def __init__(self):
        self.values = {}          # key -> value string, as last sent
        self.app_layer = "default"
        self.valid = {"default"}  # from the daemon's "layers" line
        self.writer = None
        self.windows = {}         # niri window id -> app_id
        self.focused = None
        self.timers = {}
        self.pending = {}         # slider kind -> newest value
        self.slider_wake = {"volume": asyncio.Event(), "brightness": asyncio.Event()}

    # ---- to the daemon ----
    def send(self, line):
        if self.writer is None:
            return
        try:
            self.writer.write(line.encode() + b"\n")
        except (ConnectionError, RuntimeError):
            self.writer = None

    def set(self, key, value):
        value = str(value)
        if self.values.get(key) == value:
            return
        self.values[key] = value
        self.send(f"set {key} {value}")

    def layer(self):
        return self.app_layer if self.app_layer in self.valid else "default"

    def update_layer(self):
        app_id = self.windows.get(self.focused, "") if self.focused is not None else ""
        new = layer_for(app_id)
        if new != self.app_layer:
            self.app_layer = new
            self.send(f"layer {self.layer()}")

    def snapshot(self):
        self.send(f"layer {self.layer()}")
        for key, value in self.values.items():
            self.send(f"set {key} {value}")

    def debounce(self, name, delay, coro_fn):
        t = self.timers.get(name)
        if t and not t.done():
            t.cancel()

        async def later():
            await asyncio.sleep(delay)
            await coro_fn()

        self.timers[name] = asyncio.ensure_future(later())

    # ---- niri ----
    def on_niri(self, line):
        try:
            ev = json.loads(line)
        except ValueError:
            return
        if "WindowsChanged" in ev:
            wins = ev["WindowsChanged"].get("windows", [])
            self.windows = {w["id"]: w.get("app_id") or "" for w in wins}
            self.focused = next((w["id"] for w in wins if w.get("is_focused")), None)
        elif "WindowOpenedOrChanged" in ev:
            w = ev["WindowOpenedOrChanged"].get("window", {})
            if "id" in w:
                self.windows[w["id"]] = w.get("app_id") or ""
                if w.get("is_focused"):
                    self.focused = w["id"]
        elif "WindowClosed" in ev:
            wid = ev["WindowClosed"].get("id")
            self.windows.pop(wid, None)
            if self.focused == wid:
                self.focused = None
        elif "WindowFocusChanged" in ev:
            self.focused = ev["WindowFocusChanged"].get("id")
        else:
            return
        self.update_layer()

    # ---- players (media.sh decides which one) ----
    async def refresh_media(self):
        out = await capture([MEDIA, "now"])
        fields = (out.rstrip("\n").split("\x1f") + ["", "", "", ""])[:4] if out else ["", "", "", ""]
        _inst, status, title, artist = fields
        self.set("playing", 1 if status == "Playing" else 0)
        self.set("title", clean(title))
        self.set("artist", clean(artist))

    def on_player(self, _line):
        self.debounce("media", 0.15, self.refresh_media)

    # ---- audio ----
    async def refresh_audio(self):
        sink = await capture(["wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@"])
        m = re.search(r"Volume:\s*([0-9.]+)", sink or "")
        if m:
            self.set("volume", min(100, round(float(m.group(1)) * 100)))
            self.set("muted", 1 if "[MUTED]" in sink else 0)
        else:
            self.set("volume", "-")
        source = await capture(["wpctl", "get-volume", "@DEFAULT_AUDIO_SOURCE@"])
        if source:
            self.set("mic-muted", 1 if "[MUTED]" in source else 0)

    def on_pactl(self, line):
        if " on sink #" in line or " on source #" in line or " on server" in line:
            self.debounce("audio", 0.1, self.refresh_audio)

    # ---- Do Not Disturb ----
    def on_swaync(self, line):
        try:
            self.set("dnd", 1 if json.loads(line).get("dnd") else 0)
        except (ValueError, AttributeError):
            pass

    # ---- sliders -> osd.sh ----
    def on_daemon(self, line):
        parts = line.split()
        if parts[:1] == ["layers"]:
            # on connect, and again after the daemon reloaded its config: the app's layer may
            # exist only now, so say it again
            valid = set(parts[1:]) | {"default"}
            if self.writer is not None and valid != self.valid:
                log(f"daemon reloaded its config ({len(valid) - 1} app layers)")
            self.valid = valid
            self.send(f"layer {self.layer()}")
        elif len(parts) == 3 and parts[0] == "slider" and parts[1] in self.slider_wake:
            if parts[2].isdigit() and int(parts[2]) <= 100:
                self.pending[parts[1]] = int(parts[2])
                self.slider_wake[parts[1]].set()

    async def osd_worker(self, kind):
        verb = "volume" if kind == "volume" else "screen"
        wake = self.slider_wake[kind]
        while True:
            await wake.wait()
            wake.clear()
            value = self.pending.get(kind)
            if value is None:
                continue
            await capture([OSD, verb, "set", str(value)])
            if kind == "volume":
                self.debounce("audio", 0.05, self.refresh_audio)

    # ---- the daemon connection ----
    async def daemon_loop(self):
        delay = 1
        while True:
            try:
                reader, writer = await asyncio.open_unix_connection(SOCKET)
            except OSError:
                await asyncio.sleep(delay)
                delay = min(delay * 2, 30)
                continue
            delay = 1
            try:
                hello = await asyncio.wait_for(reader.readline(), 2)
                self.on_daemon(hello.decode(errors="replace").strip())
            except asyncio.TimeoutError:
                pass
            self.writer = writer
            self.snapshot()
            log(f"connected ({len(self.valid) - 1} app layers)")
            errors = 0
            while True:
                try:
                    raw = await reader.readline()
                except (ConnectionError, ValueError):
                    break
                if not raw:
                    break
                line = raw.decode(errors="replace").strip()
                if line.startswith("err "):
                    errors += 1
                    if errors <= 5:
                        log(f"daemon refused a line: {line[4:60]}")
                else:
                    self.on_daemon(line)
            self.writer = None
            writer.close()
            log("daemon connection closed; reconnecting")
            await asyncio.sleep(1)


async def capture(argv):
    """Run a command, return its stdout ('' on any failure). Never raises."""
    try:
        proc = await asyncio.create_subprocess_exec(
            *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL)
        out, _ = await asyncio.wait_for(proc.communicate(), 5)
        return out.decode(errors="replace") if proc.returncode == 0 else ""
    except (OSError, asyncio.TimeoutError):
        try:
            proc.kill()
        except Exception:
            pass
        return ""


async def follow(argv, handler, name):
    """Feed each output line of a long-running command to handler; restart it if it exits."""
    if shutil.which(argv[0]) is None:
        log(f"{argv[0]} not found: {name} stays static")
        return
    while True:
        try:
            proc = await asyncio.create_subprocess_exec(
                *argv, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL, limit=1 << 22)
            while True:
                raw = await proc.stdout.readline()
                if not raw:
                    break
                try:
                    handler(raw.decode(errors="replace").rstrip("\n"))
                except Exception as e:  # a bad line must not stop the stream
                    log(f"{name}: {type(e).__name__}")
            await proc.wait()
        except (OSError, ValueError) as e:
            log(f"{name}: {type(e).__name__}")
        await asyncio.sleep(2)


def take_lock():
    path = os.path.join(os.environ.get("XDG_RUNTIME_DIR", "/tmp"), f"touchbar-agent-{os.getuid()}.lock")
    f = open(path, "w")
    try:
        fcntl.flock(f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        log("already running")
        sys.exit(0)
    return f


async def main():
    agent = Agent()
    loop = asyncio.get_running_loop()
    stop = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)
    tasks = [
        follow(["niri", "msg", "--json", "event-stream"], agent.on_niri, "app layers"),
        follow(["playerctl", "-a", "-i", "playerctld", "--follow", "metadata", "-f",
                "{{playerInstance}} {{status}} {{xesam:title}} {{xesam:artist}}"],
               agent.on_player, "now playing"),
        follow(["pactl", "subscribe"], agent.on_pactl, "volume"),
        follow(["swaync-client", "--subscribe"], agent.on_swaync, "Do Not Disturb"),
        agent.daemon_loop(),
        agent.osd_worker("volume"),
        agent.osd_worker("brightness"),
    ]
    running = [asyncio.ensure_future(t) for t in tasks]
    await agent.refresh_audio()
    await agent.refresh_media()
    await stop.wait()
    for t in running:
        t.cancel()


if __name__ == "__main__":
    _lock = take_lock()
    asyncio.run(main())

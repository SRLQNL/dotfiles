# AGENTS.md — rules for AI agents working on `asahi/`

This tree is the **owner's personal desktop** on a MacBook Pro 13" M1 (J293, Touch Bar),
Arch Linux ARM + Asahi ALARM, systemd, niri 26.04. It lives on branch `main` of the dotfiles repo (`main` was fast-forwarded to `asahi-niri` after
`asahi-v1.0.0`; `asahi-niri` stays as the Stage A–H working branch).
The old Void/runit/NVIDIA setup outside `asahi/` is history/reference only — **never run** `install.sh`,
`bootstrap.sh` or `scripts/install-*.sh` on this machine.

## Ground rules
1. **The owner's preferences come first.** Read `docs/PREFERENCES.md` before changing behaviour
   (hotkeys, apps, window logic) and `docs/DECISIONS.md` before undoing a past choice. Do not swap tools
   for ones you like better. Visual changes go through `theme/nocturne.toml` + templates, never as
   one-off hex values.
2. **No secrets in git.** Never read, print or commit Happ configs, `~/.config/gh/hosts.yml`, `~/.npmrc`,
   `~/.claude*`, SSH keys, NetworkManager connection files, browser profiles, Telegram data, VS Code
   secrets. Never print the clipboard history (`cliphist list`) or full process command lines
   (`pgrep -a`, `ps args`): they leak secrets; use `pgrep -x`, `ps -o pid,comm`.
   `scripts/git-hooks/secret-scan` runs as pre-commit (staged diff) and pre-push; `scripts/check` runs it
   on the whole tree. Never commit public IPs, SSIDs, MACs, UUIDs, hostnames or the owner's e-mail.
   `docs/research/`, `docs/stage-g/raw/` and `docs/stage-h/raw/` are local-only (gitignored): raw agent
   reports, input recordings, screenshots of the owner's windows.
3. **Never push.** The pre-push hook refuses without an interactive terminal; only the owner pushes.
   Never rewrite `main` or any published history.
4. **Hardware safety (Asahi):**
   - Never touch speakersafetyd, asahi-audio, alsa-ucm-conf-asahi or pipewire/wireplumber **device or DSP**
     configs. Never spawn pipewire/wireplumber manually and never stop or restart them (or niri) from a
     session. The only PipeWire file we ship is the clock drop-in of the `audio` package
     (`60-fixed-quantum.conf`, quantum 2048, owner's decision D34). It sets nothing but
     `default.clock.quantum`/`min-quantum`; keep it that way.
   - Never write `/sys/class/backlight/228600000.dsi.0` (Touch Bar OLED). Always use
     `brightnessctl -d apple-panel-bl` or `-d kbd_backlight`.
   - Never touch the bootloader, ESP, partitions, kernel or macOS. No x86_64 packages, no `pacman -Sy`
     without `-u`, no NOPASSWD sudo rules.
   - Keep tiny-dfr's OLED protections on. Never run the tiny-dfr binary by hand. Change its config only
     through the validated `scripts/system-apply` step (`tiny-dfr` for the packaged daemon,
     `touchbar` for the fork that runs now, D57). Validate every button, because one bad entry makes
     tiny-dfr 0.3.7 drop the whole file, OLED protections included.
5. **Validate before you save:** `niri validate` for KDL, `fuzzel --check-config`, `bash -n`/shellcheck
   for scripts, `python3 -m json.tool` (or a JSONC-aware check) for waybar, `scripts/render-theme --check`.
6. **Don't edit generated files.** Files listed in `theme/GENERATED.txt` come from
   `theme/templates/**.tmpl`; edit the template, then run `scripts/render-theme`.
7. **Never stop swayidle.** It is the only thing that locks before sleep. A stopped swayidle meant
   22 unlocked suspends in Stage G, and `scripts/check --live` now FAILs on it. If a test must not be
   interrupted by the idle lock, schedule it when the owner is away or keep it short. Do not disable the
   lock.
8. **Live tests** that the owner can see or hear, or that load the machine (notifications, sound,
   screenshots, opening apps, CPU/GPU load) take the shared lock:
   `flock docs/stage-h/raw/.live.lock -c '<test>'`. Keep each run under 3 minutes.
   - **Never touch the owner's media.** Check `wpctl status` and `playerctl -a status` first. Never send
     play/pause/next to the owner's players, never change the sink volume while their stream exists, and
     never raise the volume above 40 %. Use your own test players, addressed by exact bus name
     (`MEDIA_ONLY` in `media.sh`).
   - Restore whatever you changed: DND, keyboard layout, workspace, volume.
   - Never kill the owner's fuzzel or menus. The menu helper's `pkill -x fuzzel` does that, so test with
     stubs.
9. **Root changes** are prepared in `system/` + a `scripts/system-apply` step. For Stage I the owner
   authorizes the agent to use sudo to install Rust and run `scripts/system-apply touchbar`. The owner
   runs other root steps. Keep credentials local to the machine.

## Layout
```
asahi/
  AGENTS.md              this file
  README.md              pointer; the overview and quick start (Russian) are the repo root README.md
  theme/nocturne.toml    design tokens (colours, fonts, radii, popup_alpha)  ← single source of truth
  theme/templates/       <stow-pkg>/<path>.tmpl → rendered into stow/<stow-pkg>/<path>
                         (_system/ → system/greetd/)
  stow/<pkg>/            user-level config packages, applied with GNU stow --no-folding to $HOME
  system/                reference copies of root files; installed only by scripts/system-apply (root)
  packages/              desktop.txt (repo), aur.txt (fonts, cursor + owner-app binaries), vendor.txt (Happ), removed.txt
  scripts/               apply (stow), render-theme, system-apply, check (QA), measure.sh, gen-wallpaper,
                         make-icon-theme, gsettings-apply, make-fastfetch-logo, tests/, git-hooks/secret-scan,
                         diag/ (Stage G probes: trackpad-probe, frame-probe, perf-probe, sched-ab.sh; no root)
  docs/                  README links them all: ARCHITECTURE, INSTALL, ROLLBACK, KEYBINDINGS, TOUCHBAR, TRACKPAD,
                         AUDIO, MPRIS, UI, APPS, PACKAGES, PREFERENCES, DECISIONS, LIMITATIONS (+ known issues),
                         TROUBLESHOOTING, MAINTENANCE, TESTING, CHANGELOG, RELEASE-NOTES;
                         stage-g/, stage-h/ (stage reports; their raw/ is local only), research/ (local only)
```

## Stow packages (one owner each; a package may share a target directory with another
package thanks to `--no-folding`, but never the same file)
| package | target files |
|---|---|
| niri | `~/.config/niri/*.kdl` (theme.kdl generated), `~/.config/niri/trackpad-profiles/*.kdl`, `~/.config/niri/scripts/{toggle-large.sh,float-center-daemon.py,lock.sh,set_wallpaper.sh,load_wallpaper.sh,net-control.sh,osd.sh,media.sh,tp-profile}`. `~/.config/niri/trackpad.kdl` is a local symlink owned by `tp-profile`, not a stow file |
| menus | `~/.config/niri/scripts/{fuzzel-menu.sh,power-menu.sh,clip-thumb}` (power-menu.sh generated) |
| waybar, swaync, fuzzel, foot | their `~/.config/<app>/` |
| audio | `~/.config/pipewire/pipewire.conf.d/60-fixed-quantum.conf` — clock only (quantum = min-quantum = 2048, D34). Never add device, DSP, routing or WirePlumber files here |
| session | `~/.config/systemd/user/*` (incl. `niri.service.d/50-uclamp.conf`), `~/.config/environment.d/*`, `~/.config/xdg-desktop-portal/*`, `~/.config/autostart/*` overrides |
| shell | `~/.zshrc`, `~/.zprofile`, `~/.profile`, `~/.bashrc`, `~/.hushlogin`, `~/.config/starship.toml` |
| cli | `~/.config/{fastfetch,btop,mpv,bat}/` |
| look | `~/.config/{gtk-3.0,gtk-4.0,fontconfig}/`, `~/.gtkrc-2.0`, `~/.icons/default`. (`~/.local/share/icons/Papirus-Dark-Violet` is generated by `scripts/make-icon-theme`, not stowed) |
| lock | `~/.config/hypr/hyprlock.conf` |
| apps | `~/.config/{mimeapps.list,user-dirs.*}`, `~/.config/Thunar/uca.xml`, `~/.local/bin/{thunar-*,telegram-compat}`, `~/.local/share/applications/*` overrides (incl. `org.telegram.desktop.desktop`), `~/.local/share/dbus-1/services/org.telegram.desktop.service` |

Not stowed (local, documented in `docs/APPS.md`): `~/.local/lib/telegram-compat/` (two symlinks the
Telegram wrapper creates itself), `~/.vscode/argv.json` (`password-store` key; the file also holds a
crash-reporter id), Spotifast's own settings.

## How to apply / check
- `scripts/apply --dry-run` then `scripts/apply` (moves conflicting files to `~/.local/state/asahi-dotfiles/backup-<ts>/`).
- `scripts/apply --unstow <pkg>` removes a package's links.
- `scripts/check` runs the QA suite (no root, read-only); `scripts/check --live` also inspects the running session.
- System files: `sudo scripts/system-apply <step>` — read it first; each step is idempotent, backs up to
  `/var/backups/asahi-dotfiles/<ts>/` and validates. Steps: `tiny-dfr`, `touchbar` / `touchbar-off` (fork with the stock layout, D57;
  needs a build in `~/Projects/tiny-dfr-nocturne`; the fork source never goes into this repo), `zram` (new size after reboot),
  `faillock` (5 tries / 60 s), `network`, `bluetooth`, `keyring`, `sysctl`, `happ-perms`, `backgrounds`,
  `trackpad` (hwdb + guard), `trackpad-guard` (boot service that re-applies the trackpad fuzz if udev timed
  out), `trackpad-replug` (re-announces the trackpad to the running niri, verified, retried), `greeter`,
  `greetd-enable` (next boot only), `greetd-disable`, `safe`.
- Volume, brightness, keyboard light and mic go through `~/.config/niri/scripts/osd.sh`: it does the change,
  then shows a swaync level popup that also appears under DND. Play/pause/next/previous/stop/seek go
  through `~/.config/niri/scripts/media.sh`, which picks the player (`docs/MPRIS.md`). Keep every
  `brightnessctl` call pinned to `apple-panel-bl` or `kbd_backlight`; `scripts/check` fails otherwise.
- All fuzzel menus (launcher, clipboard, power, network, wallpaper) go through `fuzzel-menu.sh`: one at a
  time, the same key closes, another menu key switches, the swaync panel closes first. The power menu asks
  before Shutdown/Reboot/Logout.
- Live session: never restart niri from inside it (it would kill the terminal you run in); niri reloads its
  config on save. Restart only waybar/swaync with `systemctl --user restart <unit>` (or `swaync-client -R -rs`).

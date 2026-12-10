# AGENTS.md — rules for AI agents working on `asahi/`

This tree is the **personal desktop of the owner (user `srl`)** on a MacBook Pro 13" M1 (J293, Touch Bar),
Arch Linux ARM + Asahi ALARM, systemd, niri 26.04. It lives on branch `asahi-niri` of the dotfiles repo.
The old Void/runit/NVIDIA setup outside `asahi/` is history/reference only — **never run** `install.sh`,
`bootstrap.sh` or `scripts/install-*.sh` on this machine.

## Ground rules
1. **The owner's preferences come first.** Read `docs/PREFERENCES.md` before changing behaviour
   (hotkeys, apps, window logic). Do not swap tools for ones you like better. Visual changes go
   through `theme/nocturne.toml` + templates, never as one-off hex values.
2. **No secrets in git.** Never read, print or commit Happ configs, `~/.config/gh/hosts.yml`, `~/.npmrc`,
   `~/.claude*`, SSH keys, NetworkManager connection files. `scripts/git-hooks/secret-scan` runs as
   pre-commit (staged diff) and pre-push; `scripts/check` runs it on the whole tree. Never commit
   public IPs, SSIDs, MACs or the owner's e-mail. `docs/research/` and `docs/stage-g/raw/` are
   local-only (gitignored): raw agent reports, input recordings, screenshots of the owner's windows.
3. **Never push.** The pre-push hook refuses without an interactive terminal; only the owner pushes. Never rewrite `main`.
4. **Hardware safety (Asahi):** never touch speakersafetyd, asahi-audio, alsa-ucm-conf-asahi or
   pipewire/wireplumber device configs; never spawn pipewire/wireplumber manually; never write
   `/sys/class/backlight/228600000.dsi.0` (Touch Bar OLED — always use `brightnessctl -d apple-panel-bl`);
   never touch the bootloader, ESP, partitions, kernel or macOS; no x86_64 packages; no `pacman -Sy`
   without `-u`; no NOPASSWD sudo rules; keep tiny-dfr's OLED protections on. Never run the tiny-dfr
   binary by hand; change its config only through `sudo scripts/system-apply tiny-dfr` (it validates
   every button: one bad entry makes tiny-dfr 0.3.7 drop the whole file, OLED protections included).
5. **Validate before you save:** `niri validate` for KDL, `fuzzel --check-config`, `bash -n`/shellcheck
   for scripts, `python3 -m json.tool` (or a JSONC-aware check) for waybar, `scripts/render-theme --check`.
6. **Don't edit generated files.** Files listed in `theme/GENERATED.txt` come from
   `theme/templates/**.tmpl`; edit the template, then run `scripts/render-theme`.

## Layout
```
asahi/
  AGENTS.md              this file
  README.md              overview, quick start (Russian)
  theme/nocturne.toml    design tokens (colours, fonts, radii)  ← single source of truth
  theme/templates/       <stow-pkg>/<path>.tmpl → rendered into stow/<stow-pkg>/<path>
  stow/<pkg>/            user-level config packages, applied with GNU stow --no-folding to $HOME
  system/                reference copies of /etc files; installed only by scripts/system-apply (root)
  packages/              desktop.txt (repo), aur.txt, vendor.txt (Happ), removed.txt
  scripts/               apply (stow), render-theme, system-apply, check (QA), measure.sh, gen-wallpaper,
                         make-icon-theme, gsettings-apply, make-fastfetch-logo, tests/, git-hooks/secret-scan,
                         diag/ (Stage G probes: trackpad-probe, frame-probe, perf-probe, sched-ab.sh; no root)
  docs/                  ARCHITECTURE, PREFERENCES, KEYBINDINGS, PACKAGES, DECISIONS, INSTALL,
                         ROLLBACK, TESTING, LIMITATIONS, CHANGELOG, research/ (Stage A reports, local only),
                         stage-g/ (trackpad, performance, Touch Bar, bug registry; stage-g/raw/ local only)
```

## Stow packages (one owner each; a package may share a target directory with another
package thanks to `--no-folding`, but never the same file)
| package | target files |
|---|---|
| niri | `~/.config/niri/*.kdl` (theme.kdl generated), `~/.config/niri/trackpad-profiles/*.kdl`, `~/.config/niri/scripts/{toggle-large.sh,float-center-daemon.py,lock.sh,set_wallpaper.sh,load_wallpaper.sh,net-control.sh,osd.sh,tp-profile}`. `~/.config/niri/trackpad.kdl` is a local symlink owned by `tp-profile`, not a stow file |
| menus | `~/.config/niri/scripts/{fuzzel-menu.sh,power-menu.sh,clip-thumb}` |
| waybar, swaync, fuzzel, foot | their `~/.config/<app>/` |
| session | `~/.config/systemd/user/*` (incl. `niri.service.d/50-uclamp.conf`), `~/.config/environment.d/*`, `~/.config/xdg-desktop-portal/*`, `~/.config/autostart/*` overrides |
| shell | `~/.zshrc`, `~/.zprofile`, `~/.bashrc`, `~/.hushlogin`, `~/.config/starship.toml` |
| cli | `~/.config/{fastfetch,btop,mpv,bat}/` |
| look | `~/.config/{gtk-3.0,gtk-4.0,fontconfig}/`, `~/.gtkrc-2.0`, `~/.icons/default`, `~/.local/share/icons/Papirus-Dark-Violet` |
| lock | `~/.config/hypr/hyprlock.conf` |
| apps | `~/.config/{mimeapps.list,user-dirs.*}`, `~/.config/Thunar/uca.xml`, `~/.local/bin/thunar-*`, `~/.local/share/applications/*` overrides |

## How to apply / check
- `scripts/apply --dry-run` then `scripts/apply` (moves conflicting files to `~/.local/state/asahi-dotfiles/backup-<ts>/`).
- `scripts/apply --unstow <pkg>` removes a package's links.
- `scripts/check` runs the QA suite (no root, read-only); `scripts/check --live` also inspects the running session.
- System files: `sudo scripts/system-apply <step>` — read it first; each step is idempotent, backs up to
  `/var/backups/asahi-dotfiles/<ts>/` and validates. `greetd-enable` only enables for the next boot.
  `trackpad` installs the libinput fuzz hwdb (in effect after a reboot or re-login; `trackpad-replug`
  should do it without re-login but has never been run).
- Media, brightness and keyboard-light binds go through `~/.config/niri/scripts/osd.sh` (does the change,
  then shows a swaync level popup). Keep every `brightnessctl` call pinned to `apple-panel-bl` or
  `kbd_backlight`; `scripts/check` fails otherwise.
- Live session: never restart niri from inside it (it would kill the terminal you run in); niri reloads its
  config on save. Restart user units with `systemctl --user restart <unit>`.

# Архитектура среды

MacBook Pro 13″ M1 2020 (J293), Arch Linux ARM + Asahi ALARM, BTRFS (`@`, `@home`), двойная загрузка с macOS.
Ядро `linux-asahi`, niri 26.04, Wayland. Xwayland — через встроенный в niri xwayland-satellite.

## Слои

```
 m1n1 → u-boot → GRUB → linux-asahi                       (не трогаются)
 ─────────────────────────────────────────────────────────────────────────────
 systemd (system)
   NetworkManager (+wpa_supplicant) · systemd-resolved · bluetooth · happd (VPN, TUN happ-xray)
   speakersafetyd + asahi-audio (защита динамиков, не трогаются) · tiny-dfr (Touch Bar)
   zram0 (zram-generator) · greetd → niri (greeter) → ReGreet
 ─────────────────────────────────────────────────────────────────────────────
 systemd --user  (окружение: ~/.config/environment.d/50-desktop.conf)
   pipewire · pipewire-pulse · wireplumber · gnome-keyring (socket) · ssh-agent (socket)
   niri.service  ── BindsTo ── graphical-session.target
                                 ├─ waybar.service          панель (пакетный юнит)
                                 ├─ swaync.service          уведомления (пакетный, D-Bus)
                                 ├─ nm-applet.service       трей сети (после waybar)
                                 ├─ polkit-gnome.service    агент аутентификации
                                 ├─ cliphist.service        история буфера (50)
                                 ├─ wl-clip-persist.service буфер живёт после закрытия источника
                                 ├─ awww.service → awww-restore.service   обои
                                 ├─ float-center.service    центрирование плавающих окон
                                 └─ swayidle.service        5 мин → lock, 5.5 мин → экран off, сон → lock
   по требованию (D-Bus): xdg-desktop-portal(-gnome,-gtk) · Thunar · tumbler · gvfs
   по требованию (niri): xwayland-satellite (DISPLAY) · fuzzel · hyprlock · скрипты
```

## Компоненты: один на каждую роль

| Роль | Компонент | Конфиг (пакет stow) |
|---|---|---|
| Композитор | niri 26.04; главный поток на P-ядрах (uclamp, D29) | `niri/.config/niri/{config,hardware,theme,binds,rules}.kdl`; `session/.config/systemd/user/niri.service.d/50-uclamp.conf` |
| Трекпад | libinput 1.32 + hwdb fuzz 1 (D27), профили (D28) | `system/udev/hwdb.d/61-asahi-trackpad.hwdb`; `niri/.config/niri/trackpad-profiles/*.kdl` + `scripts/tp-profile` (активный — симлинк `~/.config/niri/trackpad.kdl`, не в git) |
| Индикатор уровня (OSD) | swaync + `osd.sh` | `niri/.config/niri/scripts/osd.sh`; `notification-visibility` в `swaync/config.json` |
| Панель | waybar 0.16 | `waybar/.config/waybar/{config.jsonc,style.css}` |
| Лаунчер, меню, буфер | fuzzel 1.15 + скрипты | `fuzzel/…/fuzzel.ini`, `menus/…/scripts/{fuzzel-menu,power-menu}.sh`, `clip-thumb` (миниатюры 256 px) |
| Уведомления | swaync 0.12 (mako удалён) | `swaync/.config/swaync/{config.json,style.css}` |
| Терминал | foot 1.28 | `foot/.config/foot/foot.ini` |
| Шелл | zsh + Oh-My-Zsh (`git`) + starship + zoxide | `shell/{.zshrc,.zprofile,.bashrc}`, `shell/.config/starship.toml` |
| CLI | fastfetch, btop, bat, eza, mpv | `cli/.config/…` |
| Файлы | Thunar (+archive, volman, tumbler, gvfs) | `apps/.config/Thunar/uca.xml`, `apps/.local/bin/thunar-*` |
| Буфер | cliphist + wl-clip-persist | юниты `session` |
| Скриншоты | встроенные в niri (Mod+S…) | `config.kdl: screenshot-path` |
| Запись экрана | wf-recorder (программное кодирование) | — |
| Блокировка | hyprlock 0.9 (через swayidle и `lock.sh`) | `lock/.config/hypr/hyprlock.conf` |
| Экран входа | greetd + ReGreet в минимальном niri | `system/greetd/*` → `/etc/greetd/` |
| Питание и сон | logind (крышка, кнопка питания) + swayidle | юнит `swayidle` |
| Звук | PipeWire + WirePlumber + asahi-audio, `wpctl`, pavucontrol | не менялся |
| Сеть и VPN | NetworkManager + nm-applet, Happ (`happd`) | `scripts/net-control.sh` (Mod+Shift+N) |
| Bluetooth | bluez + blueman-manager (апплет в трее не нужен) | autostart blueman скрыт |
| Polkit | polkit-gnome | юнит `polkit-gnome` |
| Секреты | gnome-keyring (PAM: login, greetd), ssh-agent.socket | `/etc/pam.d/*` |
| Порталы | gnome (screencast, screenshot) + gtk (файлы, доступ) | `session/.config/xdg-desktop-portal/niri-portals.conf` |
| GTK | adw-gtk3-dark + `gtk.css` с цветами Nocturne, libadwaita через `:root`-переменные | `look/.config/gtk-{3,4}.0/` |
| Qt | только Happ: нативный Wayland через `.desktop` | `apps/.local/share/applications/Happ.desktop` |
| Шрифты | Geist / Geist Mono, Symbols Nerd Font, Noto (эмодзи, CJK) | `look/.config/fontconfig/fonts.conf` |
| Иконки и курсор | Papirus-Dark-Violet (своя тема поверх Papirus), phinger-cursors-light 24 | `scripts/make-icon-theme`, `look/.icons/default` |
| Touch Bar | tiny-dfr 0.3.7, медиа-слой с группами (D30) | `system/tiny-dfr/config.toml` → `/etc/tiny-dfr/` (проверка каждой кнопки в `system-apply`) |
| Офис | LibreOffice (fresh, GTK3), проверка орфографии RU/EN | — |
| Обои | awww + выбор в fuzzel, состояние в `~/.local/state/niri/` (`current-wallpaper` — ссылка для hyprlock) | `scripts/{set,load}_wallpaper.sh` |
| Swap | zram (zstd, ½ ОЗУ) | `system/systemd/zram-generator.conf` |
| Локаль | `LANG=en_US.UTF-8`, раскладки us/ru, английские XDG-папки | `apps/.config/user-dirs.*` |

## Структура репозитория

```
asahi/
  AGENTS.md            правила для ИИ-агентов и таблица владения пакетами
  theme/nocturne.toml  токены дизайна (единственный источник цветов, шрифтов, радиусов)
  theme/templates/     *.tmpl → stow/<пакет>/… и system/… (scripts/render-theme)
  stow/<пакет>/        зеркало $HOME; scripts/apply делает симлинки (stow --no-folding)
  system/              файлы для /etc; ставит scripts/system-apply (root, с бэкапом)
  packages/            списки пакетов (repo, AUR, vendor, удалённые)
  scripts/             apply · check · system-apply · render-theme · gen-wallpaper ·
                       make-icon-theme · gsettings-apply · make-fastfetch-logo · measure.sh ·
                       tests/ · git-hooks/secret-scan (pre-commit + pre-push) ·
                       diag/ (trackpad-probe, frame-probe, perf-probe, sched-ab.sh — замеры этапа G)
  docs/                эта документация; stage-g/ — выводы этапа G;
                       research/ и stage-g/raw/ (сырые отчёты) — только локально, не в git
```

## Потоки

**Тема.**
1. Правка `theme/nocturne.toml` или шаблона.
2. `scripts/render-theme`.
3. Приложения подхватывают изменения сами: niri и waybar следят за файлами; swaync — через `swaync-client -rs`; foot и fuzzel — при следующем запуске.

**Блокировка.** Mod+L, таймаут, сон и крышка ведут в одну точку:
```
loginctl lock-session / before-sleep → swayidle → lock.sh → hyprlock (ext-session-lock)
```

**Раскладка.** Globe/Fn → niri `switch-layout next` → waybar `niri/language` показывает EN/RU.

**Яркость, громкость, подсветка, микрофон.** Клавиши Touch Bar → niri → `osd.sh` → `brightnessctl -d apple-panel-bl` (logind `SetBrightness`) / `wpctl` → всплывающее окно swaync с уровнем. Затем:
- tiny-dfr подстраивает яркость Touch Bar под экран;
- waybar `backlight` и `pulseaudio` показывают уровень.

**Трекпад.** `tp-profile` (или Mod+Alt+T) → симлинк `~/.config/niri/trackpad.kdl` → niri перечитывает конфиг сам.

**Буфер обмена.**
```
wl-paste --watch → cliphist store (50)
Mod+V → fuzzel-menu.sh clipboard (превью из ~/.cache/cliphist/thumbnails)
```
Также `wl-clip-persist` хранит содержимое после закрытия источника.

## Производительность и батарея

- Демоны лёгкие, без опроса по таймерам. Часы обновляются раз в минуту, cava убрана.
- Blur в режиме xray: размытые обои считаются один раз.
- Не используются: tlp, auto-cpufreq, смена governor. На Asahi это вредно, cpufreq по умолчанию правильный.
- Единственная подсказка планировщику — uclamp.min 512 на главном потоке niri (D29): отзывчивость под прерывистой нагрузкой, ≈ +0,2 Вт в простое. Замеры — `docs/stage-g/PERFORMANCE.md`.
- До и после замеряет `scripts/measure.sh`. Результаты — в `docs/TESTING.md`.

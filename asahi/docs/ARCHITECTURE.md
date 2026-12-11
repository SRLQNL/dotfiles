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
   zram0 (zram-generator, = ОЗУ ≤ 8 ГБ) · asahi-trackpad-fuzz (до greetd) · greetd → niri (greeter) → ReGreet
   PAM: faillock 5 попыток / 60 с · gnome-keyring (login, greetd)
 ─────────────────────────────────────────────────────────────────────────────
 systemd --user  (окружение: ~/.config/environment.d/50-desktop.conf)
   pipewire (квант 2048) · pipewire-pulse · wireplumber · gnome-keyring (socket) · ssh-agent (socket)
   niri.service  ── BindsTo ── graphical-session.target
                                 ├─ waybar.service          панель (пакетный юнит)
                                 ├─ swaync.service          уведомления (пакетный, D-Bus)
                                 ├─ nm-applet.service       трей сети (после waybar)
                                 ├─ polkit-gnome.service    агент аутентификации
                                 ├─ cliphist.service        история буфера (50)
                                 ├─ wl-clip-persist.service буфер живёт после закрытия источника
                                 ├─ awww.service → awww-restore.service   обои
                                 ├─ float-center.service    центрирование плавающих окон
                                 ├─ upower-activate.service UPower сразу при входе
                                 └─ swayidle.service        5 мин → lock, 5.5 мин → экран off, сон → lock
   по требованию (D-Bus): xdg-desktop-portal(-gnome,-gtk) · Thunar · tumbler · gvfs · Telegram (через обёртку)
   по требованию (niri): xwayland-satellite (DISPLAY) · fuzzel · hyprlock · скрипты
```

## Компоненты: один на каждую роль

| Роль | Компонент | Конфиг (пакет stow) |
|---|---|---|
| Композитор | niri 26.04; главный поток на P-ядрах (uclamp, D29) | `niri/.config/niri/{config,hardware,theme,binds,rules}.kdl`; `session/.config/systemd/user/niri.service.d/50-uclamp.conf` |
| Трекпад | libinput 1.32 + hwdb fuzz 1 (D27), профили (D28) | `system/udev/hwdb.d/61-asahi-trackpad.hwdb`; `niri/.config/niri/trackpad-profiles/*.kdl` + `scripts/tp-profile` (активный — симлинк `~/.config/niri/trackpad.kdl`, не в git) |
| Трекпад при загрузке | `asahi-trackpad-fuzz.service` повторяет событие udev, если fuzz не применился (D47) | `system/systemd/system/asahi-trackpad-fuzz.service`, `system/libexec/asahi-trackpad-fuzz` |
| Индикатор уровня (OSD) | swaync + `osd.sh`, виден и при DND (D40) | `niri/.config/niri/scripts/osd.sh`; `notification-visibility` в `swaync/config.json` |
| Медиаклавиши | `media.sh`: выбор плеера, перемотка ±10 с (D38, `MPRIS.md`) | `niri/.config/niri/scripts/media.sh`; плееры MPRIS (+ `mpv-mpris`) |
| Панель | waybar 0.16 | `waybar/.config/waybar/{config.jsonc,style.css}` |
| Лаунчер, меню, буфер | fuzzel 1.15 (`keyboard-focus=on-demand`) + одно семейство меню: лаунчер, буфер, питание (с подтверждением, D36), сеть, обои | `fuzzel/…/fuzzel.ini`, `menus/…/scripts/{fuzzel-menu,power-menu}.sh`, `clip-thumb` (миниатюры 256 px) |
| Уведомления | swaync 0.12 (mako удалён); центр уведомлений — непрозрачная панель, клик мимо закрывает (D35) | `swaync/.config/swaync/{config.json,style.css}` |
| Терминал | foot 1.28 | `foot/.config/foot/foot.ini` |
| Шелл | zsh + Oh-My-Zsh (`git`) + starship + zoxide | `shell/{.zshrc,.zprofile,.profile,.bashrc}`, `shell/.config/starship.toml` |
| CLI | fastfetch, btop, bat, eza, mpv | `cli/.config/…` |
| Файлы | Thunar (+archive, volman, tumbler, gvfs) | `apps/.config/Thunar/uca.xml`, `apps/.local/bin/thunar-*` |
| Буфер | cliphist + wl-clip-persist | юниты `session` |
| Скриншоты | встроенные в niri (Mod+S…) | `config.kdl: screenshot-path` |
| Запись экрана | wf-recorder (программное кодирование) | — |
| Блокировка | hyprlock 0.9 (через swayidle и `lock.sh`) | `lock/.config/hypr/hyprlock.conf` |
| Экран входа | greetd + ReGreet в минимальном niri | `system/greetd/*` → `/etc/greetd/` |
| Питание и сон | logind (крышка, кнопка питания) + swayidle | юнит `swayidle` |
| Звук | PipeWire + WirePlumber + asahi-audio, `wpctl`, pavucontrol. Наше — только фиксированный квант 2048 (D34, `AUDIO.md`) | `audio/.config/pipewire/pipewire.conf.d/60-fixed-quantum.conf` |
| Сеть и VPN | NetworkManager + nm-applet, Happ (`happd`) | `scripts/net-control.sh` (Mod+Shift+N) |
| Bluetooth | bluez + blueman-manager (апплет в трее не нужен) | autostart blueman скрыт |
| Polkit | polkit-gnome | юнит `polkit-gnome` |
| Секреты | gnome-keyring (PAM: login, greetd), ssh-agent.socket; VS Code пишет туда же (D45) | `/etc/pam.d/*` |
| Защита входа | faillock: 5 попыток, пауза 60 с (D42) | `system/security/faillock.conf` |
| Порталы | gnome (screencast, screenshot) + gtk (файлы, доступ) | `session/.config/xdg-desktop-portal/niri-portals.conf` |
| GTK | adw-gtk3-dark + `gtk.css` с цветами Nocturne, libadwaita через `:root`-переменные | `look/.config/gtk-{3,4}.0/` |
| Qt | только Happ: нативный Wayland через `.desktop` | `apps/.local/share/applications/Happ.desktop` |
| Шрифты | Geist / Geist Mono, Symbols Nerd Font, Noto (эмодзи, CJK) | `look/.config/fontconfig/fonts.conf` |
| Иконки и курсор | Papirus-Dark-Violet (своя тема поверх Papirus), phinger-cursors-light 24 | `scripts/make-icon-theme`, `look/.icons/default` |
| Всплывающие окна | Подсказки waybar, GTK 3 и GTK 4 — один стиль; фон 0,99 против чёрных углов (D41, `UI.md`) | токен `popup_alpha` |
| Touch Bar | личный форк tiny-dfr-nocturne (служба `tiny-dfr` через drop-in) + агент `touchbar-agent`: слои по приложениям, «Сейчас играет», ползунки (D50–D55, `TOUCHBAR.md`) | `system/touchbar/` → `/etc/tiny-dfr-nocturne/`, drop-in; агент в stow `niri` и `session`; пакетный конфиг `system/tiny-dfr/` остаётся для отката |
| Офис | LibreOffice (fresh, GTK3), проверка орфографии RU/EN | — |
| Приложения владельца | Telegram (прокладка libjxl, D44), VS Code, Spotifast + Soloist (`APPS.md`) | `apps/.local/bin/telegram-compat`, переопределения `.desktop` и D-Bus |
| Обои | awww + выбор в fuzzel, состояние в `~/.local/state/niri/` (`current-wallpaper` — ссылка для hyprlock) | `scripts/{set,load}_wallpaper.sh` |
| Swap | zram (zstd, = ОЗУ, не больше 8 ГБ; D43) | `system/systemd/zram-generator.conf` |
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
  docs/                эта документация (оглавление — README); stage-g/, stage-h/ — выводы этапов;
                       research/, stage-g/raw/, stage-h/raw/ (сырые отчёты) — только локально, не в git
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

**Раскладка.** Caps Lock (xkb `grp:caps_toggle`; Shift+Caps — Caps Lock) → waybar `niri/language` показывает EN/RU. `lock.sh` перед блокировкой ставит EN, после разблокировки возвращает прежнюю.

**Меню.** Клавиша или клик → `fuzzel-menu.sh <режим>`: если открыто то же меню — закрыть; если другое — закрыть его и открыть нужное; перед открытием закрыть центр уведомлений. Клик мимо закрывает меню (D37).

**Медиа.** ⏯ ⏮ ⏭ −10 +10 → niri → `media.sh` → выбор плеера по правилу (играющий → поставленный на паузу этой клавишей → последний с названием) → `busctl` точно по имени шины. Подробно — `MPRIS.md`.

**Touch Bar.** `touchbar-agent` слушает niri (фокус), MPRIS (`media.sh now`), `pactl subscribe`, swaync (DND) → сокет
`/run/tiny-dfr-nocturne/socket` → демон выбирает слой и рисует трек и значки. Кнопки шлют коды клавиш → бинды niri;
ползунок → строка `slider` → агент → `osd.sh volume|screen set N`.

**Яркость, громкость, подсветка, микрофон.** Клавиши Touch Bar → niri → `osd.sh` → `brightnessctl -d apple-panel-bl` (logind `SetBrightness`) / `wpctl` → всплывающее окно swaync с уровнем. Затем:
- яркость Touch Bar от экрана не зависит (160 при работе с полосой, 64 при печати; этап I);
- waybar `backlight` и `pulseaudio` показывают уровень.

**Трекпад.** `tp-profile` → симлинк `~/.config/niri/trackpad.kdl` → niri перечитывает конфиг сам. При загрузке: udev + hwdb → `LIBINPUT_FUZZ_35/36`; если udev не успел, `asahi-trackpad-fuzz.service` повторяет событие (`TRACKPAD.md`).

**Звук.** Приложение → PipeWire (граф с квантом 2048) → filter-chain asahi-audio (DSP, защита динамиков, не трогается) → speakersafetyd → динамики (`AUDIO.md`).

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

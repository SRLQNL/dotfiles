# Журнал изменений

Все даты — 2026-12. Ветка `asahi-niri`; `main` не изменялась.

## 2026-12-08 — Миграция на MacBook Pro M1 (Asahi ALARM)

### Этап A — исследование (без изменений)
- Шесть отчётов в `docs/research/`:
  - профиль dotfiles по всей истории (196 коммитов);
  - железо Asahi;
  - архитектура niri 26.04;
  - визуальные концепции (r/unixporn, GitHub, rice-репозитории niri);
  - базовая производительность;
  - безопасность и надёжность.
- Базовый замер `scripts/measure.sh` → `~/.local/state/niri-migration/baseline-stage-a/`.

### Этап B — проектирование
Решения, которые принял владелец:
- концепция Nocturne;
- раскладка только на Globe/Fn, медиа-слой Touch Bar по умолчанию;
- Firefox; ReGreet; hyprlock;
- убраны cava и секунды в часах;
- удалены пользователь `alarm` и дампы Happ, выключен sshd.

### Этап C — страховка
- Снимки BTRFS только для чтения: `@snapshots/@-20261208-073212-pre-niri` и `@home-…`.
- Архив конфигов в `~/.local/state/niri-migration/backup-20261208-073206/`.
- Ветка `asahi-niri`, git-хуки:
  - `pre-commit` — скан секретов и публичных IP;
  - `pre-push` — блокировка пуша.
- `.gitignore`: шаблоны секретов (Happ, gh, ключи, VPN-конфиги, профиль Firefox).

### Этап D — реализация

**Система (root, с бэкапом в `/var/backups/asahi-dotfiles/`):**
- Установлены пакеты (`packages/desktop.txt`), из AUR — Geist, Geist Mono, phinger-cursors. Удалён mako, замаскирован индексатор localsearch.
- Touch Bar (`/etc/tiny-dfr/config.toml`): медиа-слой по умолчанию, сдвиг пикселей, без контуров, адаптивная яркость с потолком 112.
- zram 3.7 ГБ (zstd).
- systemd-networkd выключен; сеть ведёт только NetworkManager.
- Bluetooth включён.
- PAM: gnome-keyring разблокируется при входе (login, greetd).

**Пользователь (stow, бэкап конфликтов в `~/.local/state/asahi-dotfiles/`):**
- niri: модульный конфиг `config` / `hardware` / `theme` / `binds` / `rules` / `local`. Все хоткеи перенесены. Под Mac:
  - яркость экрана и подсветка клавиатуры;
  - Search на Touch Bar открывает лаунчер;
  - скриншоты на Mod+S / Shift / Ctrl.
- Тема Nocturne из одного файла токенов: `render-theme` генерирует конфиги niri, waybar, swaync, fuzzel, foot, GTK 3/4, fontconfig, hyprlock, ReGreet, starship, btop, mpv.
- Демоны — systemd user units: waybar, swaync, nm-applet, polkit-gnome, cliphist, wl-clip-persist, awww, float-center, swayidle. `environment.d` — единое окружение.
- Шелл: zsh + Oh-My-Zsh (git clone с фиксированным коммитом, без install.sh) + starship + zoxide + fastfetch. ssh-agent работает через systemd-сокет.
- Приложения: mimeapps (Vivaldi заменён на Firefox), английские XDG-папки, Happ нативно в Wayland, действия Thunar.
- Скрипты:
  - `toggle-large.sh` — исправлен выход по `set -e` для изначально плавающих окон;
  - меню сети переписано под Happ;
  - обои хранят состояние в `~/.local/state/niri/`;
  - `lock.sh` переведён на hyprlock.
- Инструменты: `scripts/apply`, `scripts/check`, `scripts/system-apply`.

<!-- этапы E и F дописываются ниже -->

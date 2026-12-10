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

### Этап E — независимый аудит
Три агента только на чтение: QA, безопасность, железо и производительность. Итоги и что осталось за владельцем — `TESTING.md`; решения — `DECISIONS.md` D21–D25.

- **Безопасность и git:**
  - отчёты этапа A убраны из коммита до любого push и больше не попадают в git;
  - хуки `pre-commit`/`pre-push` заменены одним `secret-scan`: больше форматов секретов, e-mail, IPv6, MAC; значения не печатаются; pre-push проверяет все коммиты и требует подтверждения в терминале;
  - `scripts/check` использует тот же сканер;
  - «Open as Root» в Thunar через gvfs `admin://` вместо root-GUI;
  - `system-apply`: входные файлы копируются в root-каталог, симлинки отвергаются, бэкап обязателен, запись атомарная;
  - `.gitignore`: свой `Happ.desktop` больше не игнорируется; добавлены `.env`, `.git-credentials`, ключи и т. п.
- **Блокировка:** hyprlock запускается отдельным юнитом, поэтому swayidle не «замерзает» на время блокировки; проверка запуска перед сном; снова блокировка после пробуждения; на экране блокировки — текущие обои; Mod+L работает и на экране блокировки.
- **Предпочтения, вернувшиеся из Void:** sysctl-hardening (новый шаг `system-apply sysctl`); недавние файлы выключены и в GSettings; подтверждение выхода из сессии в меню питания.
- **Исправления:** Mod+F не распознавал полноэкранный режим при масштабе 1.75; `render-theme` больше не пишет файлы при ошибке; `render-theme` и `gsettings-apply` отвергают неизвестные ключи; `gen-wallpaper` пишет в `~/wallpapers` по умолчанию; `~/.profile` для PATH при входе через greetd; действия Thunar по полному пути.
- **Ресурсы:** lavapipe скрыт (swaync −47 МБ RSS); подсветка клавиатуры гаснет вместе с экраном; waybar опрашивает яркость раз в минуту; миниатюры буфера 256 px; nm-applet ждёт трей waybar; настройки swap под zram.
- **Документация:** INSTALL (воспроизводимая сборка AUR, хуки, sysctl, логотип fastfetch), ROLLBACK (безопасный откат niri, `update-m1n1`, Fn на Touch Bar, переезд репозитория, зависшая блокировка), LIMITATIONS, KEYBINDINGS, PREFERENCES, новый TESTING.

### Этап F — полировка
- Замер «после» и сравнение с этапом A — `TESTING.md`.
- По выбору владельца применён `system-apply sysctl` (бэкап `/var/backups/asahi-dotfiles/20261208-173520`). Сеть, VPN, GitHub, Firefox, звук после этого работают.
- Оболочка входа — zsh (`chsh`), действует после перелогина.
- По выбору владельца включён экран входа greetd + ReGreet (со следующей загрузки; текстовый вход остаётся на tty2).
- По выбору владельца `/opt/happ` передан root (`system-apply happ-perms`, прежние права сохранены в `/var/backups/asahi-dotfiles/20261208-173840/opt/happ-perms.txt`). Пустой каталог данных `bin/core/routing` оставлен пользователю. VPN работает без перезапуска.

## 2026-12-09 — Этап G: трекпад, отзывчивость, Touch Bar, интерфейс

Подробно — `docs/stage-g/` (README, TRACKPAD, PERFORMANCE, TOUCHBAR, BUGS, SOURCES); решения D27–D33.

- **Трекпад.**
  - hwdb `61-asahi-trackpad.hwdb` (fuzz 1) убрал мёртвую зону libinput 0,25 мм. Новые шаги `system-apply trackpad` и `trackpad-replug`.
  - Профили `trackpad-profiles/*.kdl`, переключатель `tp-profile`, Mod+Alt+T. Выбран `precise`, он же стоит по умолчанию в `hardware.kdl`.
  - foot: прокрутка ×2,5.
- **Отзывчивость.**
  - `niri.service.d/50-uclamp.conf`: главный поток niri на P-ядрах.
  - Инструменты замеров в `scripts/diag/`: trackpad-probe, frame-probe, perf-probe, `sched-ab.sh`.
- **Touch Bar и медиа.**
  - Медиа-слой сгруппирован как в macOS. `system-apply` и `check` проверяют каждую кнопку.
  - `osd.sh`: индикатор уровня через swaync, без записи в историю.
  - Громкость ±5 %, бинд `XF86AudioPause`.
  - Исправлены кнопки яркости экрана: `"-n" "1"` → `--min-value=26`, в том числе колесо над waybar.
- **Интерфейс** (реестр — `stage-g/BUGS.md`):
  - waybar:
    - порядок трея через `tray.orders`;
    - цифра в «таблетке» по центру;
    - уведомления о низком заряде;
    - значок выключенного микрофона;
    - ▶ на паузе;
    - календарь с понедельника;
    - hover у батареи и трея;
  - `upower-activate.service` поднимает UPower при входе;
  - swaync: непрозрачные карточки, ровные отступы, читаемые кнопки в свёрнутой группе;
  - 14 служебных пунктов скрыто из лаунчера;
  - Firefox и прокси `playerctld` скрыты из медиа-виджета swaync, как Firefox уже был скрыт в waybar;
  - скриншоты без автоповтора;
  - Happ просит у Qt Wayland через `-platform`.
- **Система:** задан часовой пояс владельца (был UTC). По просьбе владельца установлены LibreOffice (fresh, RU), словари RU/EN, метрически совместимые шрифты; добавлен libinput-tools.
- **`scripts/check`:**
  - профили трекпада, hwdb, drop-in uclamp;
  - строгая проверка tiny-dfr;
  - `brightnessctl` закреплён за устройством во всех местах, включая `osd.sh` и waybar;
  - live: fuzz трекпада, активный профиль, uclamp niri, `upower-activate`.
- **Документация:**
  - исправлены D4, D10, D14, D25, TESTING («nm-applet первый», «яркость работает» — оба были неверны);
  - обновлены LIMITATIONS, ROLLBACK, KEYBINDINGS, ARCHITECTURE, PACKAGES, AGENTS.md;
  - сырые отчёты этапа G — только локально (`docs/stage-g/raw/`).
- **После ревью:**
  - drop-in uclamp ставит reset-on-fork через `chrt -R`: у `uclampset -R` ядро флаг игнорирует, и подсказку наследовали все приложения; унаследованные значения сброшены;
  - валидатор tiny-dfr строже;
  - `tp-profile` проверяет копию конфига до подмены ссылки;
  - правка меню питания QA-28 откатана до решения по QA-08;
  - pre-push хук: подтверждение в терминале никогда не срабатывало (`open("/dev/tty", "r+")`), исправлено.

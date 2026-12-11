# Пакеты и службы

Машиночитаемые списки лежат в `packages/`:

| Файл | Что в нём |
|---|---|
| `desktop.txt` | Пакеты из репозиториев, включая раздел «owner apps» (приложения владельца: их можно пропустить). Установка: `grep -vE '^\s*(#\|$)' packages/desktop.txt \| sed 's/\s*#.*//' \| sudo pacman -S --needed -` |
| `aur.txt` | Пакеты из AUR. Собираются через `makepkg` после чтения PKGBUILD; помощника AUR нет. Шрифты и курсор — `arch=any`; VS Code и Spotifast — бинарные пакеты, задокументированное исключение |
| `vendor.txt` | Happ: ставится и обновляется поставщиком |
| `removed.txt` | Что удалено или замаскировано и почему |

До этих списков нужна база: `sudo`, `git` и `asahi-desktop-meta` (звуковой стек Asahi, pavucontrol,
pacman-contrib) — `INSTALL.md`, шаг 1. Все пакеты — aarch64 или `any`: ни одного x86_64-пакета нет.

## Добавлено в ходе миграции (кратко)

| Назначение | Пакеты |
|---|---|
| Сессия | xdg-desktop-portal-gnome, xdg-desktop-portal-gtk, polkit-gnome, gnome-keyring, greetd, greetd-regreet, zram-generator, xdg-user-dirs, xdg-utils |
| Оболочка рабочего стола | waybar, swaync, fuzzel, awww, swayidle, hyprlock, cliphist, wl-clipboard, wl-clip-persist, brightnessctl, playerctl, mpv-mpris, wtype, network-manager-applet, blueman |
| Скрипты | gawk, jq, python, python-gobject (GdkPixbuf для миниатюр буфера и логотипа fastfetch) |
| Приложения | foot, thunar (+archive-plugin, volman, gvfs, tumbler, ffmpegthumbnailer), file-roller, gnome-text-editor, loupe, mpv, firefox, wf-recorder |
| Терминал | zsh, starship, eza, bat, zoxide, fastfetch, btop, fd, ripgrep, stow |
| Внешний вид | adw-gtk-theme, papirus-icon-theme, ttf-nerd-fonts-symbols(-mono), noto-fonts(-cjk,-emoji), Geist / Geist Mono (AUR), phinger-cursors (AUR) |
| Asahi | rtkit (PipeWire получает приоритет realtime), wireless-regdb, xcb-util-cursor (плагин Qt xcb: запасной путь Happ, xwayland-satellite) |
| Этап G | libreoffice-fresh, libreoffice-fresh-ru, hunspell-ru, hunspell-en_us (по просьбе владельца); ttf-liberation, ttf-carlito, ttf-caladea (метрически совместимы с Arial/Times, Calibri, Cambria: документы Office не «разъезжаются»); libinput-tools (диагностика трекпада) |
| Этап H | mpv-mpris (mpv управляется медиаклавишами и виден в waybar/swaync), wtype (синтетический ввод для скриптов) |
| Приложения владельца | telegram-desktop (репозиторий; запускается через прокладку libjxl, D44), visual-studio-code-bin (AUR, бинарный), spotifast-bin (AUR, бинарный). Подробно — `APPS.md` |

**Удалено:** mako — конфликтовал со swaync за `org.freedesktop.Notifications`. Временные podman и distrobox
(эксперимент владельца 2026-12-09) удалены вместе с зависимостями.

**Есть, но не выбраны владельцем** (пришли с базой или зависимостями, скрыты из лаунчера): alacritty (первый
терминал до миграции), nautilus (нужен xdg-desktop-portal-gnome), vim (нужен ex-vi-compat). Индексатор
localsearch замаскирован.

## Службы

### Системные

| Служба | Состояние | Примечание |
|---|---|---|
| NetworkManager, wpa_supplicant | включены | единственный менеджер сети |
| systemd-resolved, systemd-timesyncd | включены | DNS и время, не трогались |
| systemd-networkd (+socket, wait-online, network-generator) | **выключены** | не управлял ни одним интерфейсом, но мог бы конфликтовать с NM на USB-Ethernet |
| bluetooth | **включён** | раньше был выключен, и BT не работал |
| tiny-dfr | запускается udev (static) | настройки в `/etc/tiny-dfr/config.toml` |
| speakersafetyd | запускается udev | **не трогать**. Падает при первом пробуждении после загрузки и перезапускается (KI-03) |
| happd | включён | VPN, управляется Happ |
| zram (systemd-zram-setup@zram0) | **новое** | размер ОЗУ, не больше 8 ГБ (сейчас 7,4 ГБ), zstd (D43) |
| asahi-trackpad-fuzz | **новое, включено** | при загрузке, до greetd, проверяет fuzz трекпада и повторяет событие udev (D47) |
| greetd | включён (`system-apply greetd-enable`) | экран входа |
| sshd | **выключен** | порт 22 закрыт по решению владельца |
| paccache.timer | **включён** (этап H, одобрено владельцем) | раз в неделю `paccache -r`: в кэше pacman остаются 3 последние версии каждого пакета |
| btrfs-scrub | выключен | по желанию, см. `MAINTENANCE.md` |
| systemd-oomd | выключен | осознанно (D43) |

Не служба, но системная настройка: `/etc/security/faillock.conf` — 5 попыток, пауза 60 с (D42).

### Пользовательские (`systemctl --user`)

| Юнит | Источник | Роль |
|---|---|---|
| pipewire, pipewire-pulse, wireplumber | пакеты | звук; квант 2048 задаёт пакет stow `audio` (D34) |
| gnome-keyring-daemon.socket, ssh-agent.socket | пакеты | секреты, SSH-агент |
| waybar.service, swaync.service | пакеты | панель, уведомления |
| nm-applet, polkit-gnome, cliphist, wl-clip-persist, awww, awww-restore, float-center, swayidle | `stow/session` | см. ARCHITECTURE. **swayidle не останавливать**: это единственная блокировка перед сном |
| niri.service (drop-in `50-uclamp.conf`) | `stow/session` | главный поток niri на P-ядрах (D29) |
| upower-activate.service | `stow/session` | запускает UPower при входе: политика низкого заряда активна сразу, без root (этап G) |
| org.telegram.desktop (D-Bus) | `stow/apps` | активация Telegram через обёртку (ссылки `tg://`) |
| localsearch-3 (+control, writeback) | **замаскированы** | индексатор GNOME без потребителя |

## Обновление системы

Коротко (подробно — `MAINTENANCE.md`):

```bash
# сначала снимок (docs/INSTALL.md §0), затем:
sudo pacman -Syu
~/Projects/dotfiles/asahi/scripts/check --live
```

- `pacman -Sy <pkg>` не используется: так получается частичное обновление.
- Обновление `linux-asahi`, `m1n1` или `uboot-asahi` штатно перезаписывает `/boot/efi/m1n1/boot.bin`. Это путь обновления Asahi, а ESP не входит в снимки BTRFS.
- AUR-пакеты (шрифты, VS Code, Spotifast) обновляются вручную: `git pull` в их каталоге и `makepkg -sic`.

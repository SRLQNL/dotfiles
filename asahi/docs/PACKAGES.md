# Пакеты и службы

Машиночитаемые списки лежат в `packages/`:

| Файл | Что в нём |
|---|---|
| `desktop.txt` | Пакеты из репозиториев. Установка: `grep -vE '^\s*(#\|$)' packages/desktop.txt \| sed 's/\s*#.*//' \| sudo pacman -S --needed -` |
| `aur.txt` | Пакеты из AUR. Собираются через `makepkg` после чтения PKGBUILD; помощника AUR нет |
| `vendor.txt` | Happ: ставится и обновляется поставщиком |
| `removed.txt` | Что удалено или замаскировано и почему |

Все пакеты проверены для aarch64: ни одного x86_64-пакета нет. Шрифты и курсоры из AUR собраны как `arch=any`.

## Добавлено в ходе миграции (кратко)

| Назначение | Пакеты |
|---|---|
| Сессия | xdg-desktop-portal-gnome, xdg-desktop-portal-gtk, polkit-gnome, gnome-keyring, greetd, greetd-regreet, zram-generator |
| Оболочка рабочего стола | waybar, swaync, fuzzel, awww, swayidle, hyprlock, cliphist, wl-clipboard, wl-clip-persist, brightnessctl, playerctl, network-manager-applet, blueman |
| Приложения | foot, thunar (+archive-plugin, volman, gvfs, tumbler, ffmpegthumbnailer), file-roller, gnome-text-editor, loupe, mpv, wf-recorder |
| Терминал | zsh, starship, eza, bat, zoxide, fastfetch, btop, fd, ripgrep, stow |
| Внешний вид | adw-gtk-theme, papirus-icon-theme, ttf-nerd-fonts-symbols(-mono), noto-fonts(-cjk,-emoji), Geist / Geist Mono (AUR), phinger-cursors (AUR) |
| Asahi | rtkit (PipeWire получает приоритет realtime), wireless-regdb |
| Этап G | libreoffice-fresh, libreoffice-fresh-ru, hunspell-ru, hunspell-en_us (по просьбе владельца); ttf-liberation, ttf-carlito, ttf-caladea (метрически совместимы с Arial/Times, Calibri, Cambria: документы Office не «разъезжаются»); libinput-tools (диагностика трекпада) |

**Удалено:** mako — конфликтовал со swaync за `org.freedesktop.Notifications`.

## Службы

### Системные

| Служба | Состояние | Примечание |
|---|---|---|
| NetworkManager, wpa_supplicant | включены | единственный менеджер сети |
| systemd-resolved | включён | DNS, не трогался |
| systemd-networkd (+socket, wait-online, network-generator) | **выключены** | не управлял ни одним интерфейсом, но мог бы конфликтовать с NM на USB-Ethernet |
| bluetooth | **включён** | раньше был выключен, и BT не работал |
| tiny-dfr | включён | настройки в `/etc/tiny-dfr/config.toml` |
| speakersafetyd | включён | **не трогать** |
| happd | включён | VPN, управляется Happ |
| zram (systemd-zram-setup@zram0) | **новое** | 3.7 ГБ, zstd |
| greetd | включается отдельно (`system-apply greetd-enable`) | экран входа |
| sshd | **выключен** | порт 22 закрыт по решению владельца |

### Пользовательские (`systemctl --user`)

| Юнит | Источник | Роль |
|---|---|---|
| pipewire, pipewire-pulse, wireplumber | пакеты | звук |
| gnome-keyring-daemon.socket, ssh-agent.socket | пакеты | секреты, SSH-агент |
| waybar.service, swaync.service | пакеты | панель, уведомления |
| nm-applet, polkit-gnome, cliphist, wl-clip-persist, awww, awww-restore, float-center, swayidle | `stow/session` | см. ARCHITECTURE |
| niri.service (drop-in `50-uclamp.conf`) | `stow/session` | главный поток niri на P-ядрах (D29) |
| upower-activate.service | `stow/session` | запускает UPower при входе: политика низкого заряда активна сразу, без root (этап G) |
| localsearch-3 (+control, writeback) | **замаскированы** | индексатор GNOME без потребителя |

## Обновление системы

```bash
# сначала снимок (docs/INSTALL.md §0), затем:
sudo pacman -Syu
```

- `pacman -Sy <pkg>` не используется: так получается частичное обновление.
- Обновление `linux-asahi`, `m1n1` или `uboot-asahi` штатно перезаписывает `/boot/efi/m1n1/boot.bin`. Это путь обновления Asahi, а ESP не входит в снимки BTRFS.
- После обновления: `~/Projects/dotfiles/asahi/scripts/check --live`.

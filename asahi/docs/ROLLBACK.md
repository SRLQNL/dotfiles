# Восстановление и откат

Сначала простое, потом радикальное. Начинайте с уровня 1.

## Что сохранено перед изменениями

| Что | Где |
|---|---|
| Снимки BTRFS (только чтение), сделаны до начала работ | `@snapshots/@-20261208-073212-pre-niri` и `@snapshots/@home-20261208-073212-pre-niri` в корне ФС (subvolid=5) |
| Архив конфигов пользователя и выбранных файлов `/etc` | `~/.local/state/niri-migration/backup-20261208-073206/` |
| Файлы, которые заменил `scripts/apply` | `~/.local/state/asahi-dotfiles/backup-<время>/` (те же относительные пути) |
| Файлы `/etc`, которые заменил `scripts/system-apply` | `/var/backups/asahi-dotfiles/<время>/etc/...`. Если `system-apply` запускался несколько раз, исходные файлы — в **самом раннем** каталоге; файл `<путь>.absent` означает, что до изменений файла не было. Этап H: `20261211-014909` (faillock, zram, hwdb трекпада), `20261211-090821` (tiny-dfr этапа G, защита трекпада — `.absent`) |
| Файлы Telegram до этапа H (старые libjxl 0.12, прежняя обёртка и `.desktop`), `~/.vscode/argv.json` до правки | `~/.local/state/asahi-dotfiles/backup-20261211-014438-telegram/` |
| Файлы, убранные при уборке этапа H (`docs/stage-h/CLEANUP.md`) | `~/.local/state/asahi-dotfiles/backup-*-cleanup/` |
| Конфиг niri до миграции (тот, что работал) | `~/.local/state/asahi-dotfiles/backup-20261208-115338/.config/niri/config.kdl`. |
| Ветка git | этапы A–H — в `asahi-niri`; `main` перемотана на неё после `asahi-v1.0.0`. Состояние до миграции — коммит `24b904a` (старый `main`) |

## Уровень 1. Отдельная часть конфигурации

Конфиги пользователя — симлинки (stow). Пакет можно отвязать и вернуть старые файлы:

```bash
cd ~/Projects/dotfiles/asahi
scripts/apply --unstow waybar                 # снять симлинки пакета
cp -a ~/.local/state/asahi-dotfiles/backup-<время>/.config/... ~/.config/...   # если был старый файл
```

**niri.**
- Если сломанный конфиг уже сохранён, niri продолжает работать со старым и показывает ошибку.
- Проверка: `niri validate`.
- Откатить свою правку: `git -C ~/Projects/dotfiles checkout -- asahi/stow/niri` — niri перечитает конфиг сам.
- Полный возврат к конфигу до миграции (крайний случай):
  ```bash
  systemctl --user disable --now swayidle    # он вызывает lock.sh из пакета niri
  scripts/apply --unstow niri
  cp ~/.local/state/asahi-dotfiles/backup-20261208-115338/.config/niri/config.kdl ~/.config/niri/config.kdl
  systemctl --user disable --now waybar      # старый конфиг сам запускает waybar (spawn-at-startup)
  ```
  Без первой строки пропадёт автоблокировка и блокировка перед сном: `swayidle` молча не найдёт `lock.sh`.

**Сервисы сессии:**
```bash
systemctl --user disable --now <unit>
```
Например: `waybar.service`, `swayidle.service`.

**Блокировка зависла / hyprlock упал.** niri остаётся заблокированным (так устроен протокол ext-session-lock), поэтому рабочий стол не откроется. Нажмите **Mod+L**: этот бинд разрешён на экране блокировки и запустит новый hyprlock. Если не помогло — tty2 (уровень 2), там `journalctl --user -u hyprlock`, затем `WAYLAND_DISPLAY=wayland-1 hyprlock &` и вернитесь на tty1 (Ctrl+Alt+Fn+F1).

**Ядро: sysctl-hardening и core-файлы:**
```bash
sudo rm /etc/sysctl.d/99-hardening.conf /etc/sysctl.d/99-zram.conf \
        /etc/systemd/coredump.conf.d/50-no-storage.conf
sudo reboot                                    # значения ядра вернутся к стандартным
```

**Vulkan без lavapipe.** Убрать строку `VK_LOADER_DRIVERS_DISABLE` из `stow/session/.config/environment.d/50-desktop.conf` и перезайти.

**Права `/opt/happ`** (вернуть владельцем своего пользователя, как было до D26):
```bash
sudo chown -R "$USER": /opt/happ && sudo chmod 777 /opt/happ/bin/core/routing
```
Точные прежние права: `/var/backups/asahi-dotfiles/20261208-173840/opt/happ-perms.txt`.

**Touch Bar, этап I (форк tiny-dfr-nocturne).** Вернуть пакетный tiny-dfr с раскладкой этапа H одной командой
(удаляет drop-in, перезапускает службу, проверяет; файлы форка остаются и вернутся `system-apply touchbar`):
```bash
sudo scripts/system-apply touchbar-off
# вручную: sudo rm /etc/systemd/system/tiny-dfr.service.d/50-nocturne.conf && sudo systemctl daemon-reload && sudo systemctl restart tiny-dfr
```
Агент сам не запустится без форка (`ConditionPathExists`); выключить совсем: `systemctl --user disable --now touchbar-agent`.
Прежнюю версию форка: `/var/backups/asahi-dotfiles/<время>/usr/local/...` и `etc/tiny-dfr-nocturne/` от нужного
запуска `system-apply touchbar`; при неудачной установке шаг возвращает их сам. Полностью удалить форк:
`touchbar-off`, затем `sudo rm -r /usr/local/bin/tiny-dfr-nocturne /usr/local/share/tiny-dfr-nocturne /etc/tiny-dfr-nocturne`.

**Touch Bar пакета (этап H и раньше).** Удалить файл, и останутся заводские настройки:
```bash
sudo rm /etc/tiny-dfr/config.toml && sudo systemctl restart tiny-dfr
```
Только раскладку кнопок этапа G: вернуть прежний файл из `/var/backups/asahi-dotfiles/20261209-081328/etc/tiny-dfr/config.toml` (или `git log -- asahi/system/tiny-dfr/config.toml`) в репозиторий и выполнить `sudo scripts/system-apply tiny-dfr`.

**Этап G: трекпад.**
- Профиль как до этапа G: `~/.config/niri/scripts/tp-profile set baseline`. Без профиля (значения `hardware.kdl`): `tp-profile off`.
- Мёртвая зона libinput обратно (hwdb):
  ```bash
  sudo rm /etc/udev/hwdb.d/61-asahi-trackpad.hwdb && sudo systemd-hwdb update
  sudo reboot      # проверенный путь; без перезагрузки — sudo scripts/system-apply trackpad-replug (запущен 2026-12-11, свойства udev обновились) или перелогин
  ```

**Этап G: niri на P-ядрах.** `rm ~/.config/systemd/user/niri.service.d/50-uclamp.conf` (в репозитории — `stow/session/.config/systemd/user/niri.service.d/`), `systemctl --user daemon-reload`; действует со следующего входа. Сразу: `uclampset -m 0 -p "$(systemctl --user show -p MainPID --value niri.service)"` (`pidof niri` не подходит: под этим именем есть и `niri msg`).

**Этап G: запуск UPower при входе.** `systemctl --user disable --now upower-activate.service`. upowerd тогда стартует по первому запросу D-Bus, как раньше.

**Этап G: индикатор громкости и яркости.** Бинды вызывают `~/.config/niri/scripts/osd.sh`. Чтобы вернуть прямые команды, откатить `binds.kdl` и `hardware.kdl`: `git log -p -- asahi/stow/niri/.config/niri/binds.kdl`. Если swaync не запущен, `osd.sh` всё равно выполняет действие, просто без всплывающего окна.

**Этап H.** Каждый пункт откатывается отдельно. Пользовательские — `git checkout <коммит до этапа H>
-- <файл>` (коммит этапа G: `5b59287`), затем `scripts/render-theme`, если файл генерируется.

| Что | Откат |
|---|---|
| Квант PipeWire 2048 (D34) | `scripts/apply --unstow audio`, затем перелогин (или сразу: `pw-metadata -n settings 0 clock.min-quantum 32; pw-metadata -n settings 0 clock.quantum 1024`). Перезапускать PipeWire вручную не нужно |
| Центр уведомлений: клик мимо закрывает, без стекла (D35) | `layer-shell-cover-screen: false` в `stow/swaync/.config/swaync/config.json`, правило размытия `swaync-control-center` из git в `theme/templates/niri/.config/niri/theme.kdl.tmpl`, `scripts/render-theme`, `swaync-client -R -rs` |
| Подтверждение в меню питания, семейство меню (D36) | Вернуть из git `theme/templates/menus/.config/niri/scripts/power-menu.sh.tmpl` и `stow/menus/.config/niri/scripts/fuzzel-menu.sh` (а также `net-control.sh`, `set_wallpaper.sh`), `scripts/render-theme` |
| Клик мимо fuzzel (D37) | `keyboard-focus=exclusive` в `theme/templates/fuzzel/.config/fuzzel/fuzzel.ini.tmpl`, `scripts/render-theme` |
| Медиаклавиши через `media.sh` (D38) | Вернуть в `binds.kdl` строки `playerctl play-pause` и т. д. из git (`git log -p -- asahi/stow/niri/.config/niri/binds.kdl`) |
| Touch Bar 17 кнопок (D39) | `git checkout 5b59287 -- asahi/system/tiny-dfr/config.toml && sudo scripts/system-apply tiny-dfr` (или файл из `/var/backups/asahi-dotfiles/20261211-090821/`). При панике tiny-dfr шаг сам вернёт прежний файл |
| Живая Touch Bar (D50–D56) | `sudo scripts/system-apply touchbar-off` — пакетный tiny-dfr с конфигом этапа H. Скрипты: `osd.sh` (`volume/screen set`), `media.sh now` и бинд `XF86Launch5` можно оставить — без агента их никто не вызывает |
| Раскладка на Caps Lock (D55) | Вернуть из git `stow/niri/.config/niri/hardware.kdl` и `theme/templates/_system/greetd/niri-greeter.kdl.tmpl` (бинд `XF86Fn`), `scripts/render-theme`, `sudo scripts/system-apply greeter` |
| Трекпад без касания и primary (D56) | Вернуть `tap` в `touchpad { }` в `hardware.kdl`, `trackpad-profiles/*.kdl` и `theme/templates/_system/greetd/niri-greeter.kdl.tmpl` (`scripts/render-theme`, `sudo scripts/system-apply greeter`); удалить блок `clipboard { disable-primary }` из `config.kdl` |
| Хоткей профиля трекпада | Вернуть строку `Mod+Alt+T … tp-profile next` в `hardware.kdl` из git |
| Индикатор при DND (D40) | Убрать `-h boolean:SWAYNC_BYPASS_DND:true` из `osd.sh` и `net-control.sh` |
| `popup_alpha` (D41) | `popup_alpha = "1.0"` в `theme/nocturne.toml`, `scripts/render-theme`, `systemctl --user restart waybar` (вернутся чёрные углы) |
| faillock 5 / 60 с (D42) | `sudo cp /var/backups/asahi-dotfiles/20261211-014909/etc/security/faillock.conf /etc/security/` |
| zram = ОЗУ (D43) | `sudo cp /var/backups/asahi-dotfiles/20261211-014909/etc/systemd/zram-generator.conf /etc/systemd/`, перезагрузка |
| Telegram-прокладка (D44) | Удалить из `stow/apps` обёртку `.local/bin/telegram-compat`, `.local/share/applications/org.telegram.desktop.desktop`, `.local/share/dbus-1/services/org.telegram.desktop.service`, затем `scripts/apply` и `busctl --user call org.freedesktop.DBus /org/freedesktop/DBus org.freedesktop.DBus ReloadConfig`. Без прокладки Telegram 7.4.1-2 не запустится |
| VS Code в gnome-keyring (D45) | Убрать `"password-store"` из `~/.vscode/argv.json` (прежний файл — в `backup-20261211-014438-telegram/`) |
| Трекпад: сужённый hwdb и защита при загрузке (D47) | `sudo systemctl disable asahi-trackpad-fuzz.service && sudo rm /etc/systemd/system/asahi-trackpad-fuzz.service /usr/local/libexec/asahi-trackpad-fuzz`; hwdb — из `20261211-014909/etc/udev/hwdb.d/`, затем `sudo systemd-hwdb update` |
| Типы файлов (`mimeapps.list`: .sh → Text Editor, AVIF/HEIC/JXL → Loupe, tg:// → Telegram, spotify: → Spotifast) | `git checkout 5b59287 -- asahi/stow/apps/.config/mimeapps.list` |

**zram:**
```bash
sudo rm /etc/systemd/zram-generator.conf && sudo systemctl stop dev-zram0.swap
```

**systemd-networkd** (если нужен обратно):
```bash
sudo systemctl enable --now systemd-networkd.service systemd-networkd.socket
```

**PAM gnome-keyring.** Вернуть файлы из `/var/backups/asahi-dotfiles/<время>/etc/pam.d/`. Строки `optional`, поэтому вход они не ломают.

**Экран входа (greetd) → текстовый вход на tty1:**
```bash
sudo ~/Projects/dotfiles/asahi/scripts/system-apply greetd-disable
```
Или `sudo systemctl disable greetd`, затем перезагрузка.

## Уровень 2. Графика не стартует

1. Нажмите **Ctrl+Alt+F2**. На MacBook F-клавиши живут на Touch Bar: зажмите **Fn** (на Touch Bar появятся F1–F12) и нажмите Ctrl+Alt+F2. Touch Bar работает и без графики (tiny-dfr — системная служба). Откроется текстовая консоль tty2, это работает и при включённом greetd. Запасной вариант на случай отказа Touch Bar — USB-клавиатура.
2. Войдите и откатите проблемную часть, как в уровне 1.
3. niri можно запустить вручную: `niri-session`.

Логи:
```bash
journalctl --user -b -u niri       # сессия
journalctl -b -u greetd             # экран входа
cat /var/log/regreet/log            # ReGreet
```

## Уровень 3. Загрузка без графики

Это разовое изменение, оно не сохраняется и загрузчик не меняет.

1. В меню GRUB нажмите `e`.
2. В строку `linux` допишите `systemd.unit=multi-user.target`.
3. Загрузитесь клавишами **Ctrl+X**. F10 требует Touch Bar, поэтому не подходит.

Система загрузится в текстовую консоль без greetd и niri.

## Уровень 4. Вернуть отдельные файлы из снимка BTRFS

`<rootdev>` — раздел с корнем BTRFS: `findmnt -no SOURCE / | sed 's/\[.*//'` (у этой машины `/dev/nvme0n1p5`, на другой разметке номер другой). Имена снимков ниже — этой машины; свои смотрите через `ls`.

```bash
sudo mkdir -p /mnt/btrfs-top && sudo mount -o subvolid=5 <rootdev> /mnt/btrfs-top
ls /mnt/btrfs-top/@snapshots/
# файл пользователя:
cp -a /mnt/btrfs-top/@snapshots/@home-20261208-073212-pre-niri/$USER/.config/<путь> ~/.config/<путь>
# системный файл:
sudo cp -a /mnt/btrfs-top/@snapshots/@-20261208-073212-pre-niri/etc/<файл> /etc/<файл>
sudo umount /mnt/btrfs-top
```

## Уровень 5. Полный откат подтома (последнее средство)

**Внимание.** Всё, что изменилось после снимка, пропадёт: файлы, пакеты, настройки.
- Сначала сохраните нужное и выполните `pacman -Q > ~/pacman-now.txt`.
- Загрузитесь как в уровне 3 и войдите под root. Подтом @home не должен быть смонтирован.

```bash
mount -o subvolid=5 <rootdev> /mnt/btrfs-top && cd /mnt/btrfs-top
mv @home @home-broken-$(date +%F)
btrfs subvolume snapshot @snapshots/@home-20261208-073212-pre-niri @home
# для системы (/boot внутри @, ядро вернётся вместе с ним):
#   mv @ @-broken-$(date +%F) && btrfs subvolume snapshot @snapshots/@-20261208-073212-pre-niri @
reboot
```

Подтомы монтируются по имени (`subvol=@`, `/@/boot`), поэтому загрузчик менять не нужно.

Если после снимка обновлялось ядро (`linux-asahi`), после отката `@` выполните `sudo update-m1n1`. Хук пакета копирует device tree ядра в m1n1 на ESP, а ESP в снимок не входит: без этого m1n1 будет грузить device tree от более нового ядра.

Когда всё заработает, удалите `*-broken-*`: `btrfs subvolume delete`.

ESP (`nvme0n1p4`, m1n1/u-boot) в снимки не входит. Этот проект её не трогал.

## Репозиторий переехал или удалён

Все конфиги в `$HOME` — симлинки в `~/Projects/dotfiles/asahi/stow/`. Если каталог переместить или удалить, симлинки повиснут. Перестанут работать waybar, swaync, хоткеи из новых файлов и, главное, автоблокировка (`swayidle` → `lock.sh`).
- Проверка: `scripts/check --live` (раздел «links») покажет неполные пакеты.
- Починка: верните каталог на место или запустите `scripts/apply` из нового места — stow перепривяжет всё к новому пути.
- Ссылки включения юнитов (`~/.config/systemd/user/*.wants/`) systemd записал с абсолютным путём в старый каталог. `scripts/apply` (пакет `session`) удаляет только повисшие из них и включает юниты заново; `scripts/check --live` предупреждает, если такие ссылки остались. **Не используйте `systemctl --user reenable`** для наших юнитов: его половина disable удаляет саму stow-ссылку на unit-файл (systemd считает её «прилинкованным» юнитом), и включение затем падает с «Unit … does not exist» — проверено на этапе H.

## Восстановить старую среду на Void

Старая система — файлы вне `asahi/` (`desktop/`, `home/`, `apps/`) и коммит `24b904a` (прежний `main`). Она для Void/runit/NVIDIA и на этот Mac не переносится. Держите её как историю.

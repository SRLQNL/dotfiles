# Восстановление и откат

Сначала простое, потом радикальное. Начинайте с уровня 1.

## Что сохранено перед изменениями

| Что | Где |
|---|---|
| Снимки BTRFS (только чтение), сделаны до начала работ | `@snapshots/@-20261208-073212-pre-niri` и `@snapshots/@home-20261208-073212-pre-niri` в корне ФС (subvolid=5) |
| Архив конфигов пользователя и выбранных файлов `/etc` | `~/.local/state/niri-migration/backup-20261208-073206/` |
| Файлы, которые заменил `scripts/apply` | `~/.local/state/asahi-dotfiles/backup-<время>/` (те же относительные пути) |
| Файлы `/etc`, которые заменил `scripts/system-apply` | `/var/backups/asahi-dotfiles/<время>/etc/...` |
| Старый конфиг niri | `~/.config/niri/config.kdl.bak` и бэкап apply |
| Ветка git | вся работа в `asahi-niri`; `main` не тронута |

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
- Быстрый возврат к конфигу до миграции:
  ```bash
  scripts/apply --unstow niri && cp ~/.config/niri/config.kdl.bak ~/.config/niri/config.kdl
  ```

**Сервисы сессии:**
```bash
systemctl --user disable --now <unit>
```
Например: `waybar.service`, `swayidle.service`.

**Touch Bar.** Удалить файл, и останутся заводские настройки:
```bash
sudo rm /etc/tiny-dfr/config.toml && sudo systemctl restart tiny-dfr
```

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

1. Нажмите **Ctrl+Alt+F2**. Откроется текстовая консоль tty2, это работает и при включённом greetd.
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

```bash
sudo mkdir -p /mnt/btrfs-top && sudo mount -o subvolid=5 /dev/nvme0n1p5 /mnt/btrfs-top
ls /mnt/btrfs-top/@snapshots/
# файл пользователя:
cp -a /mnt/btrfs-top/@snapshots/@home-20261208-073212-pre-niri/srl/.config/<путь> ~/.config/<путь>
# системный файл:
sudo cp -a /mnt/btrfs-top/@snapshots/@-20261208-073212-pre-niri/etc/<файл> /etc/<файл>
sudo umount /mnt/btrfs-top
```

## Уровень 5. Полный откат подтома (последнее средство)

**Внимание.** Всё, что изменилось после снимка, пропадёт: файлы, пакеты, настройки.
- Сначала сохраните нужное и выполните `pacman -Q > ~/pacman-now.txt`.
- Загрузитесь как в уровне 3 и войдите под root. Подтом @home не должен быть смонтирован.

```bash
mount -o subvolid=5 /dev/nvme0n1p5 /mnt/btrfs-top && cd /mnt/btrfs-top
mv @home @home-broken-$(date +%F)
btrfs subvolume snapshot @snapshots/@home-20261208-073212-pre-niri @home
# для системы (/boot внутри @, ядро вернётся вместе с ним):
#   mv @ @-broken-$(date +%F) && btrfs subvolume snapshot @snapshots/@-20261208-073212-pre-niri @
reboot
```

Подтомы монтируются по имени (`subvol=@`, `/@/boot`), поэтому загрузчик менять не нужно.

Когда всё заработает, удалите `*-broken-*`: `btrfs subvolume delete`.

ESP (`nvme0n1p4`, m1n1/u-boot) в снимки не входит. Этот проект её не трогал.

## Восстановить старую среду на Void

Старая система — ветка `main` (`desktop/`, `home/`, `apps/`). Она для Void/runit/NVIDIA и на этот Mac не переносится. Держите её как историю.

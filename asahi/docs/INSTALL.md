# Установка с нуля (воспроизводимо)

Исходное состояние: Asahi ALARM на MacBook Pro M1, пользователь создан, есть сеть.
Каждый шаг можно повторять безопасно.

## 0. Снимок перед началом (рекомендуется)

```bash
sudo mkdir -p /mnt/btrfs-top && sudo mount -o subvolid=5 /dev/nvme0n1p5 /mnt/btrfs-top
[ -d /mnt/btrfs-top/@snapshots ] || sudo btrfs subvolume create /mnt/btrfs-top/@snapshots
TS=$(date +%Y%m%d-%H%M%S)
sudo btrfs subvolume snapshot -r /mnt/btrfs-top/@     /mnt/btrfs-top/@snapshots/@-$TS-pre-dotfiles
sudo btrfs subvolume snapshot -r /mnt/btrfs-top/@home /mnt/btrfs-top/@snapshots/@home-$TS-pre-dotfiles
sudo umount /mnt/btrfs-top
```

## 1. Репозиторий

```bash
mkdir -p ~/Projects && cd ~/Projects
git clone https://github.com/<owner>/dotfiles.git && cd dotfiles
git switch asahi-niri
cp asahi/scripts/git-hooks/pre-commit asahi/scripts/git-hooks/pre-push .git/hooks/
```

## 2. Пакеты

```bash
cd ~/Projects/dotfiles/asahi
grep -vE '^\s*(#|$)' packages/desktop.txt | sed 's/\s*#.*//' | sudo pacman -S --needed -
```

Пакеты из AUR. Помощник AUR не используется. Перед сборкой прочитайте `PKGBUILD`:

```bash
for p in otf-geist otf-geist-mono phinger-cursors; do
  git clone https://aur.archlinux.org/$p.git /tmp/$p && (cd /tmp/$p && less PKGBUILD && makepkg -si)
done
```

Happ ставится из канала поставщика. Его настройки здесь не трогаются.

Не используйте `pacman -Sy <pkg>`. Обновление только целиком: `sudo pacman -Syu`, и перед ним снимок.

## 3. Конфиги пользователя

```bash
git clone --depth 1 https://github.com/ohmyzsh/ohmyzsh.git ~/.oh-my-zsh   # без install.sh
scripts/apply --dry-run          # покажет, что будет связано и какие файлы уйдут в бэкап
scripts/apply                    # рендер темы, бэкап конфликтов, stow, включение user-юнитов
scripts/make-icon-theme          # ~/.local/share/icons/Papirus-Dark-Violet
scripts/gen-wallpaper            # ~/wallpapers/nocturne.png и nocturne-blur.png
scripts/gsettings-apply          # тема GTK, иконки, курсор, шрифты в dconf
chsh -s /usr/bin/zsh
```

## 4. Системные части (root, каждая с бэкапом в `/var/backups/asahi-dotfiles/`)

```bash
sudo scripts/system-apply safe   # tiny-dfr, zram, только NetworkManager, bluetooth,
                                 # PAM gnome-keyring, обои для greeter, файлы greetd
sudo scripts/system-apply greetd-enable   # экран входа со следующей загрузки
```

`greetd-enable` никогда не запускает greetd в текущей сессии. Запуск остановил бы `getty@tty1` и убил бы вход. После перезагрузки появится ReGreet. Текстовый вход остаётся на **Ctrl+Alt+F2**.

## 5. Первый вход

Выйдите из сессии и войдите снова (или перезагрузитесь). `graphical-session.target` запустит все юниты.

Проверка:

```bash
~/Projects/dotfiles/asahi/scripts/check --live
```

Ожидается: «all checks passed». Предупреждения допустимы, если они объяснены.

### Ручной переход внутри уже запущенной сессии (без перелогина)

```bash
pkill -x waybar; pkill -x mako                 # то, что было запущено не через systemd
systemctl --user start waybar swaync nm-applet polkit-gnome cliphist wl-clip-persist \
    awww awww-restore float-center swayidle
systemctl --user restart xdg-desktop-portal
```

Перелогин всё равно нужен: он подхватывает `environment.d` и PAM keyring и убирает зависшие процессы niri.

## 6. Что настраивается вручную

- **Firefox.** Сам следует GTK и тёмной теме. Аппаратное декодирование не включается: его нет. Плавная прокрутка и тачпад работают из коробки.
- **Wi-Fi и VPN.** Через nm-applet и Happ. Ключи и подписки в репозиторий не попадают никогда.
- **Лимит заряда 80 %** (по желанию): `echo 80 | sudo tee /sys/class/power_supply/macsmc-battery/charge_control_end_threshold`.

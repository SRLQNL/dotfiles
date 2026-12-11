# Установка с нуля (воспроизводимо)

Исходное состояние: MacBook Pro 13″ M1 (J293) с Asahi ALARM, поставленным установщиком Asahi; пользователь
создан, есть сеть. Каждый шаг можно повторять безопасно.

> **Не проверено целиком.** Эта среда собиралась на одной машине по шагам, но полностью с чистой установки
> её никто не повторял. Если шаг не сработал, сверьтесь с `TROUBLESHOOTING.md` и сообщите. На других
> моделях Mac — см. «Совместимость» в README.

Ниже `<rootdev>` — раздел BTRFS с корнем. У этой машины это `/dev/nvme0n1p5`, но номер зависит от
разметки диска. Узнать его: `findmnt -no SOURCE / | sed 's/\[.*//'`.

## 0. Снимок перед началом (рекомендуется)

```bash
ROOTDEV=$(findmnt -no SOURCE / | sed 's/\[.*//')
sudo mkdir -p /mnt/btrfs-top && sudo mount -o subvolid=5 "$ROOTDEV" /mnt/btrfs-top
[ -d /mnt/btrfs-top/@snapshots ] || sudo btrfs subvolume create /mnt/btrfs-top/@snapshots
TS=$(date +%Y%m%d-%H%M%S)
sudo btrfs subvolume snapshot -r /mnt/btrfs-top/@     /mnt/btrfs-top/@snapshots/@-$TS-pre-dotfiles
sudo btrfs subvolume snapshot -r /mnt/btrfs-top/@home /mnt/btrfs-top/@snapshots/@home-$TS-pre-dotfiles
sudo umount /mnt/btrfs-top
```

(Если `sudo` ещё нет — сначала шаг 1, снимок сделайте от root без `sudo`.)

## 1. Базовая система (root)

Минимальный образ ALARM не содержит ни sudo, ни git, ни звукового стека Asahi. На этой машине их ставили
вручную. Войдите как root (tty) и выполните:

```bash
pacman -Syu                                         # только полное обновление, никогда -Sy <pkg>
pacman -S --needed sudo git asahi-desktop-meta      # asahi-desktop-meta: speakersafetyd, asahi-audio,
                                                    # pipewire, wireplumber, pavucontrol, pacman-contrib
usermod -aG wheel <пользователь>
EDITOR=nano visudo                                  # раскомментировать: %wheel ALL=(ALL:ALL) ALL
timedatectl set-timezone <Регион/Город>             # например Europe/Moscow; установщик ставит UTC
localectl status                                    # LANG должен быть en_US.UTF-8 (иначе: localectl set-locale LANG=en_US.UTF-8)
```

Правило NOPASSWD не добавляйте: sudo всегда с паролем. Дальше — от своего пользователя.

## 2. Репозиторий

```bash
mkdir -p ~/Projects && cd ~/Projects
git clone https://github.com/SRLQNL/dotfiles.git && cd dotfiles
git switch asahi-niri
install -m755 asahi/scripts/git-hooks/secret-scan .git/hooks/pre-commit
install -m755 asahi/scripts/git-hooks/secret-scan .git/hooks/pre-push
```

Хук `secret-scan` работает в двух ролях:
- **pre-commit** — проверяет добавленные строки на токены, VPN-ссылки, ключи, e-mail, публичные IP и MAC;
- **pre-push** — проверяет то же во всех отправляемых коммитах и спрашивает подтверждение в терминале. Без терминала (агенты, скрипты) push запрещён.

Значения находок никогда не печатаются.

Путь `~/Projects/dotfiles` важен: конфиги в `$HOME` будут симлинками в него (`ROLLBACK.md`, «Репозиторий переехал»).

## 3. Пакеты

```bash
cd ~/Projects/dotfiles/asahi
grep -vE '^\s*(#|$)' packages/desktop.txt | sed 's/\s*#.*//' | sudo pacman -S --needed -
```

`desktop.txt` включает и приложения владельца (Telegram, раздел «owner apps»). Для своей установки уберите
ненужные строки перед запуском.

**AUR.** Помощник AUR не используется. Перед сборкой прочитайте `PKGBUILD`; `makepkg -c` убирает рабочие
каталоги после сборки:

```bash
mkdir -p ~/.cache/aur
for p in otf-geist otf-geist-mono phinger-cursors; do
  d=~/.cache/aur/$p
  if [ -d "$d" ]; then git -C "$d" pull --ff-only; else git clone https://aur.archlinux.org/$p.git "$d"; fi
  (cd "$d" && less PKGBUILD && makepkg -sic --needed)
done
```

Приложения владельца из AUR — бинарные пакеты, исключение из правила «только arch=any» (`packages/aur.txt`):
`visual-studio-code-bin` (VS Code) и `spotifast-bin` (Spotify). Собираются тем же циклом; что настроить
после установки — `APPS.md`.

**Happ (VPN).** Ставится из канала поставщика: скачайте arm64-пакет `.pkg.tar.zst` с сайта Happ и
выполните `sudo pacman -U <файл>`. Его настройки здесь не трогаются. После установки и после каждого
обновления — `sudo scripts/system-apply happ-perms` (шаг 5).

Не используйте `pacman -Sy <pkg>`. Обновление только целиком: `sudo pacman -Syu`, и перед ним снимок.

## 4. Конфиги пользователя

Порядок важен: обои нужны шагу `backgrounds` в разделе 5.

```bash
git clone https://github.com/ohmyzsh/ohmyzsh.git ~/.oh-my-zsh   # без install.sh
git -C ~/.oh-my-zsh checkout f79c2db                             # проверенный коммит; автообновление выключено в .zshrc
scripts/apply --dry-run          # покажет, что будет связано и какие файлы уйдут в бэкап
scripts/apply                    # рендер темы, бэкап конфликтов, stow, включение user-юнитов
scripts/make-icon-theme          # ~/.local/share/icons/Papirus-Dark-Violet
scripts/gen-wallpaper            # ~/wallpapers/nocturne.png и nocturne-blur.png (каталог по умолчанию)
scripts/gsettings-apply          # тема GTK, иконки, курсор, шрифты, «без недавних файлов» в dconf
scripts/make-fastfetch-logo      # только если сменился шрифт/размер foot или масштаб экрана
chsh -s /usr/bin/zsh
```

`scripts/apply` ставит и пакет `audio` — фиксированный квант PipeWire 2048 (D34). Он вступает в силу при
следующем запуске PipeWire, то есть после перелогина.

## 5. Системные части (root, каждая с бэкапом в `/var/backups/asahi-dotfiles/`)

```bash
sudo scripts/system-apply safe   # tiny-dfr, zram, только NetworkManager, bluetooth,
                                 # PAM gnome-keyring, обои для greeter, файлы greetd
sudo scripts/system-apply sysctl # hardening ядра из Void + настройка swap под zram, без core-файлов
sudo scripts/system-apply faillock        # 5 неверных паролей → пауза 60 с (стандарт: 3 → 10 мин), D42
sudo scripts/system-apply trackpad        # libinput без мёртвой зоны 0,25 мм (D27) + защита при загрузке (D47)
sudo scripts/system-apply happ-perms      # /opt/happ → root (после установки или обновления Happ)
sudo scripts/system-apply greetd-enable   # экран входа со следующей загрузки
```

- `greetd-enable` никогда не запускает greetd в текущей сессии: это остановило бы `getty@tty1` и убило бы
  вход. После перезагрузки появится ReGreet. Текстовый вход остаётся на **Ctrl+Alt+F2**.
- Новый размер zram (размер ОЗУ, не больше 8 ГБ; D43) действует после перезагрузки.
- `tiny-dfr` и `trackpad` написаны под J293 (Touch Bar, трекпад 05ac:0341). На другой модели пропустите их
  (README, «Совместимость»).

## 6. Первый вход

Перезагрузитесь (нужно для greetd, zram и hwdb трекпада). `graphical-session.target` запустит все юниты.

Проверка:

```bash
~/Projects/dotfiles/asahi/scripts/check --live
```

Ожидается: «all checks passed». Допустимые предупреждения: не установлен shellcheck; speakersafetyd
упал при первом пробуждении (`LIMITATIONS.md`, KI-03).

### Ручной переход внутри уже запущенной сессии (без перелогина)

```bash
pkill -x waybar; pkill -x mako                 # то, что было запущено не через systemd
systemctl --user start waybar swaync nm-applet polkit-gnome cliphist wl-clip-persist \
    awww awww-restore float-center swayidle upower-activate
systemctl --user restart xdg-desktop-portal
```

Перелогин всё равно нужен: он подхватывает `environment.d`, PAM keyring, квант PipeWire и убирает зависшие
процессы niri.

После смены шрифта, его размера в foot или масштаба экрана перерисуйте логотип fastfetch: sixel рисуется в пикселях устройства. Узнать размер ячейки: `printf '\e[16t'` в foot (ответ `ESC[6;<h>;<w>t`), затем `scripts/make-fastfetch-logo --cell <w>x<h>` и число колонок из вывода — в `logo.width` в `stow/cli/.config/fastfetch/config.jsonc`.

## 7. Что настраивается вручную

- **Firefox.** Сам следует GTK и тёмной теме. Аппаратного декодирования нет. Прокрутка трекпадом: по
  желанию `about:config` → `apz.gtk.pangesture.pixel_delta_mode_multiplier` 40 → 20.
- **Wi-Fi и VPN.** Через nm-applet и Happ. Ключи и подписки в репозиторий не попадают никогда.
- **VS Code, Telegram, Spotifast.** Разовые шаги — в `APPS.md` (хранилище паролей VS Code, сопряжение
  Spotify Soloist).
- **Лимит заряда 80 %** (по желанию): `echo 80 | sudo tee /sys/class/power_supply/macsmc-battery/charge_control_end_threshold`.

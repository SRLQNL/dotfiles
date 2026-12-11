# Этап H — отчёт об очистке

Аудит провёл агент выпуска (H1), лидер перемерил 2026-12-11. Занято 14 ГиБ из 157 ГиБ (9 %), так что
очистка — ради порядка, а не места. Без согласия владельца ничего не удаляется (правило ТЗ). Личные файлы,
профили браузера, история, проекты, документы и секреты владельца вне рамок и не просматривались.

## Предлагается удалить (нужно «да» владельца)

| № | Что | Объём | Почему безопасно | Как |
|---|---|---|---|---|
| CL-01 | Остатки сборки VS Code: `~/builds/visual-studio-code-bin/{src,pkg,code_*.deb}` | 1,45 ГиБ | Пакет установлен; PKGBUILD и собранный `.pkg.tar.xz` (переустановка офлайн) остаются | `rm -rf` (пользователь) |
| CL-02 | Кэш npm `~/.npm/_cacache` | 169 МиБ | Кэш, скачается заново при следующей установке | `npm cache clean --force` |
| CL-03 | Кэш pip `~/.cache/pip` | 81 МиБ | Кэш | `pip cache purge` |
| CL-04 | Кэш pacman для неустановленных пакетов (цепочка podman/distrobox, mako, …), 18 файлов | 32 МиБ | Пакеты не установлены; `paccache -ruk0` не трогает установленное | `sudo paccache -ruk0` |
| CL-06 | Прерванные загрузки pacman `/var/cache/pacman/pkg/download-*` (12-07/12-08) | мало | Остатки оборванных транзакций | `sudo rm -rf` |
| CL-07 | Следы удалённого эксперимента podman/distrobox/Gazebo: `~/.config/containers`, `~/.local/share/containers`, `~/.cache/distrobox`, `~/.local/share/icons/distrobox`, `~/.cache/Gazebo`, `~/.sdformat` | 1 МиБ | Пакеты удалены `-Rns` 12-09; каталоги пустые или кэш | `rm -rf` (пользователь) |
| CL-08 | Исходники, которые агент этапа G положил в `~`: `keyd-*.c`, `swayosd-readme.md` | 52 КиБ | Копии для исследования, нигде не используются | `rm` (пользователь) |
| CL-09 | `~/.config/niri/config.kdl.bak` | 28 КиБ | Стоковый пример niri, не конфиг владельца (так сказано в ROLLBACK) | `rm` (пользователь) |
| CL-16 | AppImage Spotifast `~/Applications/spotifast-*.AppImage` и самодельный `spotifast.desktop` | 22 МиБ | Только после установки и проверки пакета `spotifast-bin`. Настройки и состояние Soloist в `~/.local/state/spotifast` общие и остаются | `rm` (пользователь), `.desktop` — с резервной копией |
| CL-10/11 | Рабочие файлы этапов G/H: каталоги `build/` диагностики, распакованные бинарники и аудиозаписи в `docs/stage-h/raw/*/` | ≈ 0,7 ГиБ | Артефакты агентов, в `.gitignore`; отчёты `.md` и мелкие доказательства остаются | при выпуске (лидер) |

Итого около 2,4 ГиБ.

## Предлагается включить

- `paccache.timer` (pacman-contrib уже установлен): раз в неделю `paccache -r`, хранит 3 последние версии
  каждого пакета. Одна команда `sudo systemctl enable --now paccache.timer`.

## Выполнено (2026-12-11, с согласия владельца)

- Root (одна команда владельца): установлен `spotifast-bin`, `paccache -ruk0` (−32 МиБ), удалены прерванные
  загрузки pacman, включён `paccache.timer`.
- Пользователь (лидер): CL-01, CL-02, CL-03, CL-07, CL-08, CL-09 и самодельный `spotifast.desktop` —
  освобождено 1 225 МиБ на диске (btrfs zstd, поэтому меньше логического объёма). Мелкие файлы и конфиги
  сначала скопированы в `~/.local/state/asahi-dotfiles/backup-<время>-cleanup/`.
- После приёмки: AppImage Spotifast удалён (пакет `/usr/bin/spotifast` работает с Soloist) — 22 МиБ; из
  `docs/stage-h/raw/` удалены аудиозаписи (362 МиБ) и распакованный AppImage (51 МиБ), из `scripts/diag/`
  — каталоги `build/` (0,7 МиБ). Отчёты, скриншоты, логи и собранные пакеты остались (`raw/`: 718 → 307 МиБ).

## Оставить (решено)

| Что | Почему |
|---|---|
| alacritty (и скрывающий его ярлык) | Запасной терминал, если сломается foot; 8 МиБ |
| wev | Отладка клавиш и указателя, рядом с libinput-tools |
| tk | Поставлен владельцем (Python tkinter) |
| nautilus, localsearch/tinysparql, vim | Зависимости xdg-desktop-portal-gnome / gtk / ex-vi-compat; скрыты из лаунчера |
| Прослойка Telegram (`~/.local/lib/telegram-compat`, обёртка, D-Bus override) | Нужна, пока ALARM не пересоберёт telegram-desktop под libjxl 0.13 |
| Резервные копии и замеры (`~/.local/state/asahi-dotfiles`, `~/.local/state/niri-migration`, `/var/backups/asahi-dotfiles`) | Откат и эталоны TESTING |
| Собранные AUR-пакеты (`~/.local/state/niri-migration/aur-pkgs`, `.pkg.tar.xz` VS Code и Spotifast) | Переустановка офлайн |
| Журналы, кэши шейдеров и шрифтов, `~/.local/share/flatpak/db` | Обычное состояние системы (порталы хранят базу во flatpak/db) |
| Осиротевшие пакеты | `pacman -Qdtq` пуст — делать нечего |

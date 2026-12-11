# Обслуживание

Что делать регулярно и после обновлений. Каждая проверка заканчивается одной командой:

```bash
~/Projects/dotfiles/asahi/scripts/check --live
```

Ожидается «all checks passed». Предупреждение о падении speakersafetyd после первого пробуждения — известная
проблема (KI-03), остальные предупреждения разбирайте по `TROUBLESHOOTING.md`.

## Обновление системы

1. Снимок `@` и `@home` (`INSTALL.md`, §0). ESP в снимки не входит.
2. `sudo pacman -Syu`. Только полное обновление: никогда `pacman -Sy <pkg>`.
3. Если обновились ядро, niri, PipeWire или Mesa — перезагрузка (или хотя бы перелогин).
4. `scripts/check --live`.

Кэш pacman чистит `paccache.timer` (включён): раз в неделю, хранит 3 последние версии каждого пакета. Старые
снимки BTRFS удаляйте сами: `sudo btrfs subvolume delete /mnt/btrfs-top/@snapshots/<имя>` (раздел смонтирован
как в `INSTALL.md`, §0).

## Пакеты AUR

Помощника AUR нет. Каталоги сборки — `~/.cache/aur/<пакет>` (или там, где пакет собирался в первый раз).

```bash
cd ~/.cache/aur/<пакет>
git pull --ff-only
git log -p ORIG_HEAD.. -- PKGBUILD     # что изменилось (источник, sha256)
makepkg -sic                           # -c убирает src/ и pkg/ после сборки
```

Новые версии: `git -C ~/.cache/aur/<пакет> fetch && git -C ~/.cache/aur/<пакет> log HEAD..origin --oneline`
или страница пакета на aur.archlinux.org.

| Пакет | Когда пересобирать | Заметки |
|---|---|---|
| `visual-studio-code-bin` | при каждой новой версии VS Code (раз в месяц) | Бинарный пакет Microsoft. На 2026-12-11 в AUR уже 1.150, установлена 1.149. Настройки и `~/.vscode/argv.json` переживают обновление |
| `spotifast-bin` | при новой версии Spotifast | PKGBUILD автора, архив закреплён по sha256. Настройки и сборка Soloist общие, переживают обновление. Soloist Spotifast обновляет сам (сборка живёт 90 дней) |
| `otf-geist`, `otf-geist-mono`, `phinger-cursors` | редко | `arch=any`. После шрифтов — `fc-cache -f`; если менялись метрики, перерисовать логотип fastfetch (`INSTALL.md`, §6) |

## После обновления libjxl (Telegram)

Telegram из ALARM (7.4.1-2) запускается через прокладку, которая выдаёт libjxl 0.13 за 0.12 (D44, `APPS.md`).

1. **ALARM пересобрал Telegram.** `grep -c libjxl.so.0.12 /usr/bin/Telegram` печатает `0` → прокладка не нужна.
   Удалите `stow/apps/.local/bin/telegram-compat`, `stow/apps/.local/share/applications/org.telegram.desktop.desktop`,
   `stow/apps/.local/share/dbus-1/services/org.telegram.desktop.service`, затем `scripts/apply` и
   `rm -r ~/.local/lib/telegram-compat`.
2. **libjxl сменил soname (0.14), а Telegram прежний.** Ссылки обёртки указывают на `/usr/lib/libjxl.so.0.13`,
   которого больше нет, и Telegram не запустится (`telegram-compat` в терминале покажет «cannot open shared
   object file»). Не ставьте старый libjxl из архива: Telegram декодирует картинки от чужих людей, нужна
   исправленная библиотека. Варианты по порядку: дождаться пересборки Telegram в ALARM; проверить, что новая
   версия сохраняет ABI для символов Telegram, и поправить цель ссылок в обёртке (это правка кода, с проверкой
   и записью в DECISIONS); временно — Telegram Web в Firefox.
3. Проверка после любого из путей: Telegram запускается из лаунчера **и** по ссылке `tg://` из Firefox.

## После обновления ядра (`linux-asahi`)

- Пакет сам обновляет загрузчик на ESP. Ничего вручную не трогайте: ни ESP, ни `/boot`.
- Перезагрузка. Затем `scripts/check --live`: tiny-dfr активен, speakersafetyd активен, трекпад с
  `LIBINPUT_FUZZ_35`, zram размером с ОЗУ.
- Если трекпад снова «вязкий» — `TRACKPAD.md`. Если система не загрузилась — откат через снимок (`ROLLBACK.md`,
  уровни 3–5); прежнего ядра рядом нет, пакет хранит одно.

## После обновления niri, swaync, fuzzel, tiny-dfr

| Пакет | Что проверить |
|---|---|
| niri | `niri validate`; Mod+Shift+/ показывает бинды. В релизе с биндами на отпускание (PR #3621) перевести Fn по D32 и проверить по списку из `docs/stage-g/TOUCHBAR.md`. Если появилась custom-кривая трекпада (PR #4769) — можно подобрать профиль ближе к macOS |
| swaync | Центр уведомлений закрывается кликом мимо; Firefox и `playerctld` скрыты в MPRIS-карточке; индикатор громкости виден при DND. Возможно, клик по waybar начнёт закрывать панель (KI-05) |
| fuzzel | `fuzzel --check-config`; Mod+D, Mod+V, меню питания с подтверждением |
| tiny-dfr | `systemctl status tiny-dfr`. В 0.3.8 появится двойное нажатие Fn: добавить `DoublePressSwitchLayers = 0` через репозиторий и `system-apply tiny-dfr`. Валидатор в `system-apply` знает ключи 0.3.7: новый ключ сначала добавить туда |
| speakersafetyd | Ничего не трогать. Если `check --live` перестал предупреждать о падении после пробуждения — убрать KI-03 из `LIMITATIONS.md` |
| hyprlock | Mod+L, ввод пароля, после разблокировки раскладка прежняя |

## Изменения в репозитории

После `git pull` в `~/Projects/dotfiles`:

```bash
cd ~/Projects/dotfiles/asahi
scripts/render-theme --check || scripts/render-theme
scripts/apply --dry-run && scripts/apply
git diff --stat ORIG_HEAD.. -- system/      # если изменилось что-то в system/ — нужный шаг:
sudo scripts/system-apply <шаг>             # прочитать шаг перед запуском; каждый с бэкапом
scripts/check --live
```

Репозиторий должен оставаться в `~/Projects/dotfiles`: на него указывают симлинки в `$HOME` (`ROLLBACK.md`,
«Репозиторий переехал»).

## Раз в несколько месяцев

- `sudo btrfs scrub start -B /` — проверка целостности данных (scrub-таймер не включён).
- `journalctl --disk-usage`. Журнал ограничен systemd сам; hyprlock пишет много строк, пока экран заблокирован
  (KI-22), это безвредно.
- Пересмотреть реестр известных проблем в `LIMITATIONS.md`: у каждой записи есть условие, когда её убрать.

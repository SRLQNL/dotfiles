# asahi — niri на MacBook Pro 13″ M1

Личная рабочая среда владельца на **Arch Linux ARM + Asahi ALARM** с композитором **niri 26.04**.
Это продолжение старых dotfiles (Void + niri + NVIDIA, ветка `main`): та же логика и те же хоткеи, а оформление,
производительность и интеграция с Mac (Touch Bar, трекпад, звук, клавиши) сделаны заново.

<!-- TODO(screenshots): снимки делает ведущий при приёмке; сюда — docs/screenshots/*.png (только без личных
     данных: пустой рабочий стол, тестовые уведомления, никаких окон с перепиской, историей или адресами).
     Нужны:
       1. desktop.png        — рабочий стол с waybar (обои Nocturne, 2 окна foot/Thunar, трей)
       2. notifications.png  — открытый центр уведомлений (2–3 тестовых уведомления, карточка плеера)
       3. power-confirm.png  — меню питания с вопросом «Shut down?» (Cancel выбран)
       4. launcher.png       — лаунчер fuzzel (Mod+D) с набранным запросом
       5. touchbar.jpg       — по желанию: фото Touch Bar с медиа-слоем
     До появления снимков блок ниже — схема, а не снимок. -->

> **Снимки экрана: TODO.** Будут добавлены при приёмке этапа H: рабочий стол с waybar, центр уведомлений,
> подтверждение в меню питания, лаунчер, фото Touch Bar.

```
 ╭──────────────────────────────────────────────────────────────────────────╮
 │ 1 2 3  14:05  ♪ …           foot | ~/Projects     ⋯ EN 󰂯 󰕾 62% 󰃠 40% 󰁹 84% 󰂚 󰐥 │   ← waybar, «плита» со стеклом
 ╰──────────────────────────────────────────────────────────────────────────╯
   окна: радиус 14, зазоры 12, фокус — градиент лаванда→роза, тени только у плавающих
```

**Тема «Nocturne»:**
- глубокий фиолетово-чёрный фон;
- один лавандовый акцент, розовый — для внимания, мятный — для «ок»;
- шрифты Geist и Geist Mono.

## Совместимость

| Машина | Состояние |
|---|---|
| MacBook Pro 13″ M1 2020 (J293, Touch Bar), Asahi ALARM | **Проверено** — единственная машина, на которой это работало |
| Другие Mac на Apple Silicon (Air M1, M2 и новее) | Не проверено. Специфичны для J293: шаг `tiny-dfr` (Touch Bar), шаг `trackpad` (hwdb для трекпада 05ac:0341), масштаб `eDP-1` 1.75 в `hardware.kdl`, устройство подсветки `apple-panel-bl`. Без Touch Bar пропустите `tiny-dfr` и `trackpad`; остальное должно работать, но проверьте `scripts/check --live` |
| Другие дистрибутивы на Asahi (Fedora Asahi Remix) | Не поддерживается: списки пакетов и шаги — под Arch |

## Быстрый старт

Порядок важен. Полная версия с базовой системой, AUR и приложениями — [docs/INSTALL.md](docs/INSTALL.md).

```bash
cd ~/Projects/dotfiles/asahi                 # путь важен: на него указывают симлинки
grep -vE '^\s*(#|$)' packages/desktop.txt | sed 's/\s*#.*//' | sudo pacman -S --needed -   # пакеты (+ AUR, см. INSTALL)
scripts/check                                # проверить репозиторий (только чтение)
scripts/apply --dry-run                      # что изменится в $HOME
scripts/apply                                # применить (с бэкапом конфликтов)
scripts/make-icon-theme && scripts/gen-wallpaper && scripts/gsettings-apply
sudo scripts/system-apply safe sysctl faillock trackpad   # root-части, каждая с бэкапом
sudo scripts/system-apply greetd-enable      # экран входа со следующей загрузки
# перезагрузка, затем:
scripts/check --live
```

Если что-то сломалось — [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md), затем [docs/ROLLBACK.md](docs/ROLLBACK.md).

## Как устроено

- **Конфиги пользователя** — пакеты GNU stow в `stow/<пакет>/`, симлинки в `$HOME` (`scripts/apply`).
- **Внешний вид** — токены `theme/nocturne.toml` → шаблоны → конфиги (`scripts/render-theme`).
- **Системные файлы** — только через `sudo scripts/system-apply <шаг>`: проверка, бэкап, атомарная запись.
- **Проверка** — `scripts/check` (репозиторий) и `scripts/check --live` (живая сессия), только чтение.
- Компоненты: niri · waybar · swaync · fuzzel · foot · hyprlock · greetd/ReGreet · tiny-dfr · PipeWire. Схема — [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Главные клавиши

`Mod` = ⌘ Command. Все — в [docs/KEYBINDINGS.md](docs/KEYBINDINGS.md), подсказка на экране — Mod+Shift+/.

| Клавиши | Действие |
|---|---|
| Mod+Return / Mod+E / Mod+D | Терминал / файлы / лаунчер |
| Mod+V | История буфера обмена |
| Mod+L | Блокировка |
| Mod+F / Mod+Shift+F | Развернуть ↔ плавающее окно / полный экран |
| Mod+стрелки, Mod+Ctrl+стрелки | Фокус / перемещение |
| Mod+1…5, Mod+U/I | Рабочие столы |
| Alt+Tab | Последние окна |
| Mod+S / Mod+Shift+S | Скриншот области / экрана |
| Fn (🌐) | EN ↔ RU |
| Touch Bar | свет · ‹ › · −10 ⏮ ⏯ ⏭ +10 · звук · 🎤 DND 🔍; F1–F12 с Fn |

## Документация

| Файл | О чём |
|---|---|
| [docs/INSTALL.md](docs/INSTALL.md) | Воспроизводимая установка с нуля |
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Компоненты, службы, потоки данных, структура репозитория |
| [docs/KEYBINDINGS.md](docs/KEYBINDINGS.md) | Все горячие клавиши и кнопки Touch Bar |
| [docs/TOUCHBAR.md](docs/TOUCHBAR.md) | Touch Bar: раскладка, как менять, ограничения |
| [docs/TRACKPAD.md](docs/TRACKPAD.md) | Трекпад: fuzz, профили, защита при загрузке, диагностика |
| [docs/AUDIO.md](docs/AUDIO.md) | Звук: фиксированный квант, что трогать нельзя |
| [docs/MPRIS.md](docs/MPRIS.md) | Медиаклавиши и выбор плеера |
| [docs/UI.md](docs/UI.md) | Тема Nocturne, токены, всплывающие окна и подсказки |
| [docs/APPS.md](docs/APPS.md) | Приложения по умолчанию; Telegram, VS Code, Spotify |
| [docs/PACKAGES.md](docs/PACKAGES.md) | Пакеты и службы |
| [docs/PREFERENCES.md](docs/PREFERENCES.md) | Профиль предпочтений владельца |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Ключевые решения и их причины (D1–D48) |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | Ограничения Apple Silicon и Asahi; реестр известных проблем |
| [docs/TROUBLESHOOTING.md](docs/TROUBLESHOOTING.md) | Симптом → причина → что делать |
| [docs/MAINTENANCE.md](docs/MAINTENANCE.md) | Обновления, пересборка AUR, после libjxl и ядра |
| [docs/ROLLBACK.md](docs/ROLLBACK.md) | Восстановление и откат по уровням |
| [docs/TESTING.md](docs/TESTING.md) | Как проверять, результаты по этапам |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | История изменений и версии |
| [docs/RELEASE-NOTES.md](docs/RELEASE-NOTES.md) | Черновик примечаний к `asahi-v1.0.0` |
| [docs/stage-h/](docs/stage-h/REGISTRY.md) | Этап H: [реестр проблем](docs/stage-h/REGISTRY.md), [производительность](docs/stage-h/PERFORMANCE.md), [уборка](docs/stage-h/CLEANUP.md) |
| [docs/stage-g/](docs/stage-g/README.md) | Этап G (история): трекпад, отзывчивость, Touch Bar, реестр интерфейсных багов |
| [AGENTS.md](AGENTS.md) | Правила для ИИ-агентов, которые правят этот каталог |
| `docs/research/`, `docs/*/raw/` | Исследования и сырые отчёты. Только на этой машине: в git не попадают, потому что подробно описывают её |

## Ограничения

Нет внешних мониторов, Touch ID, аппаратного видео и гибернации (Asahi). Touch Bar — только два слоя без
контекстных кнопок. Telegram работает через прокладку libjxl, Spotify требует Premium. Полный список с
обходами — [docs/LIMITATIONS.md](docs/LIMITATIONS.md).

## Как менять

- **Цвета, шрифты, радиусы.** Правьте `theme/nocturne.toml`, затем запустите `scripts/render-theme` ([docs/UI.md](docs/UI.md)).
- **Хоткеи.** `stow/niri/.config/niri/binds.kdl`. niri подхватит изменения сам; проверка — `niri validate`.
- **Touch Bar.** `system/tiny-dfr/config.toml`, затем `sudo scripts/system-apply tiny-dfr` ([docs/TOUCHBAR.md](docs/TOUCHBAR.md)).
- **Новый конфиг приложения.** Создайте пакет `stow/<имя>/` и запустите `scripts/apply <имя>`.
- **После любых правок:** `scripts/check`.

Пуш в GitHub делает только владелец. Хук `pre-push` (`scripts/git-hooks/secret-scan`) проверяет отправляемые
коммиты на секреты и просит ввести `push` в терминале; без терминала (агенты, скрипты) пуш запрещён.

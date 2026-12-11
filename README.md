# dotfiles — niri на MacBook Pro 13″ M1

Личная рабочая среда владельца на **Arch Linux ARM + Asahi ALARM** с композитором **niri 26.04**.
Это продолжение прежних dotfiles (Void + niri + NVIDIA): та же логика и те же хоткеи, а оформление,
производительность и интеграция с Mac (Touch Bar, трекпад, звук, клавиши) сделаны заново.

Всё, что относится к этой среде, лежит в каталоге [`asahi/`](asahi/); пути в командах ниже — относительно него.
Прежняя среда на Void (файлы вне `asahi/`) описана в [README.void.md](README.void.md) и хранится как история.

![Рабочий стол: waybar и центр уведомлений](asahi/docs/screenshots/desktop.png)

<p>
  <img src="asahi/docs/screenshots/launcher.png" width="49%" alt="Лаунчер fuzzel (Mod+D)">
  <img src="asahi/docs/screenshots/power-confirm.png" width="33%" alt="Меню питания спрашивает подтверждение">
</p>

Сверху — waybar и центр уведомлений (колокольчик), ниже — лаунчер (Mod+D) и подтверждение в меню питания
(«Cancel» выбран заранее). Обои Nocturne генерирует `scripts/gen-wallpaper`; название трека на снимке размыто.
Окна: радиус 14, зазоры 12, фокус — градиент лаванда→роза, тени только у плавающих.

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

Порядок важен. Полная версия с базовой системой, AUR и приложениями — [docs/INSTALL.md](asahi/docs/INSTALL.md).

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

Если что-то сломалось — [docs/TROUBLESHOOTING.md](asahi/docs/TROUBLESHOOTING.md), затем [docs/ROLLBACK.md](asahi/docs/ROLLBACK.md).

## Как устроено

- **Конфиги пользователя** — пакеты GNU stow в `stow/<пакет>/`, симлинки в `$HOME` (`scripts/apply`).
- **Внешний вид** — токены `theme/nocturne.toml` → шаблоны → конфиги (`scripts/render-theme`).
- **Системные файлы** — только через `sudo scripts/system-apply <шаг>`: проверка, бэкап, атомарная запись.
- **Проверка** — `scripts/check` (репозиторий) и `scripts/check --live` (живая сессия), только чтение.
- Компоненты: niri · waybar · swaync · fuzzel · foot · hyprlock · greetd/ReGreet · tiny-dfr · PipeWire. Схема — [docs/ARCHITECTURE.md](asahi/docs/ARCHITECTURE.md).

## Главные клавиши

`Mod` = ⌘ Command. Все — в [docs/KEYBINDINGS.md](asahi/docs/KEYBINDINGS.md), подсказка на экране — Mod+Shift+/.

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
| Caps Lock | EN ↔ RU (Shift+Caps — Caps Lock) |
| Touch Bar | свой слой у браузера, терминала, Telegram, Thunar, VS Code, LibreOffice, mpv, Spotifast; справа «Сейчас играет» · ‹ · ☀ · 🔊 · ⏯ с ползунками; остальным — 10 кнопок (экран, медиа, звук, микрофон и DND); F1–F12 с Fn |

## Документация

| Файл | О чём |
|---|---|
| [docs/INSTALL.md](asahi/docs/INSTALL.md) | Воспроизводимая установка с нуля |
| [docs/ARCHITECTURE.md](asahi/docs/ARCHITECTURE.md) | Компоненты, службы, потоки данных, структура репозитория |
| [docs/KEYBINDINGS.md](asahi/docs/KEYBINDINGS.md) | Все горячие клавиши и кнопки Touch Bar |
| [docs/TOUCHBAR.md](asahi/docs/TOUCHBAR.md) | Touch Bar: раскладка, как менять, ограничения |
| [docs/TRACKPAD.md](asahi/docs/TRACKPAD.md) | Трекпад: fuzz, профили, защита при загрузке, диагностика |
| [docs/AUDIO.md](asahi/docs/AUDIO.md) | Звук: фиксированный квант, что трогать нельзя |
| [docs/MPRIS.md](asahi/docs/MPRIS.md) | Медиаклавиши и выбор плеера |
| [docs/UI.md](asahi/docs/UI.md) | Тема Nocturne, токены, всплывающие окна и подсказки |
| [docs/APPS.md](asahi/docs/APPS.md) | Приложения по умолчанию; Telegram, VS Code, Spotify |
| [docs/PACKAGES.md](asahi/docs/PACKAGES.md) | Пакеты и службы |
| [docs/PREFERENCES.md](asahi/docs/PREFERENCES.md) | Профиль предпочтений владельца |
| [docs/DECISIONS.md](asahi/docs/DECISIONS.md) | Ключевые решения и их причины (D1–D49) |
| [docs/LIMITATIONS.md](asahi/docs/LIMITATIONS.md) | Ограничения Apple Silicon и Asahi; реестр известных проблем |
| [docs/TROUBLESHOOTING.md](asahi/docs/TROUBLESHOOTING.md) | Симптом → причина → что делать |
| [docs/MAINTENANCE.md](asahi/docs/MAINTENANCE.md) | Обновления, пересборка AUR, после libjxl и ядра |
| [docs/ROLLBACK.md](asahi/docs/ROLLBACK.md) | Восстановление и откат по уровням |
| [docs/TESTING.md](asahi/docs/TESTING.md) | Как проверять, результаты по этапам |
| [docs/CHANGELOG.md](asahi/docs/CHANGELOG.md) | История изменений и версии |
| [docs/RELEASE-NOTES.md](asahi/docs/RELEASE-NOTES.md) | Примечания к выпуску `asahi-v1.0.0` |
| [docs/stage-h/](asahi/docs/stage-h/REGISTRY.md) | Этап H: [реестр проблем](asahi/docs/stage-h/REGISTRY.md), [производительность](asahi/docs/stage-h/PERFORMANCE.md), [уборка](asahi/docs/stage-h/CLEANUP.md) |
| [docs/stage-g/](asahi/docs/stage-g/README.md) | Этап G (история): трекпад, отзывчивость, Touch Bar, реестр интерфейсных багов |
| [AGENTS.md](asahi/AGENTS.md) | Правила для ИИ-агентов, которые правят этот каталог |
| `docs/research/`, `docs/*/raw/` | Исследования и сырые отчёты. Только на этой машине: в git не попадают, потому что подробно описывают её |

## Ограничения

Нет внешних мониторов, Touch ID, аппаратного видео и гибернации (Asahi). Touch Bar держится на личном
форке tiny-dfr: после обновлений его надо пересобирать самому. Telegram работает через прокладку libjxl, Spotify требует Premium. Полный список с
обходами — [docs/LIMITATIONS.md](asahi/docs/LIMITATIONS.md).

## Как менять

- **Цвета, шрифты, радиусы.** Правьте `theme/nocturne.toml`, затем запустите `scripts/render-theme` ([docs/UI.md](asahi/docs/UI.md)).
- **Хоткеи.** `stow/niri/.config/niri/binds.kdl`. niri подхватит изменения сам; проверка — `niri validate`.
- **Touch Bar.** `system/touchbar/config.toml`, затем `sudo scripts/system-apply touchbar` ([docs/TOUCHBAR.md](asahi/docs/TOUCHBAR.md)).
- **Новый конфиг приложения.** Создайте пакет `stow/<имя>/` и запустите `scripts/apply <имя>`.
- **После любых правок:** `scripts/check`.

Пуш в GitHub делает только владелец. Хук `pre-push` (`scripts/git-hooks/secret-scan`) проверяет отправляемые
коммиты на секреты и просит ввести `push` в терминале; без терминала (агенты, скрипты) пуш запрещён.

# asahi — niri на MacBook Pro 13″ M1

Личная рабочая среда владельца на **Arch Linux ARM + Asahi ALARM** с композитором **niri 26.04**.
Это продолжение старых dotfiles (Void + niri + NVIDIA, ветка `main`): та же логика и те же хоткеи, а оформление, производительность и интеграция с Mac сделаны заново.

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

## Быстрый старт

```bash
cd ~/Projects/dotfiles/asahi
scripts/check                 # проверить репозиторий (только чтение)
scripts/apply --dry-run       # что изменится в $HOME
scripts/apply                 # применить (с бэкапом конфликтов)
sudo scripts/system-apply safe
```

Подробности — в [docs/INSTALL.md](docs/INSTALL.md). Если что-то сломалось — [docs/ROLLBACK.md](docs/ROLLBACK.md).

## Документация

| Файл | О чём |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Компоненты, службы, потоки данных, структура репозитория |
| [docs/PREFERENCES.md](docs/PREFERENCES.md) | Профиль предпочтений по старым dotfiles: что подтверждено, что выведено, что неизвестно |
| [docs/KEYBINDINGS.md](docs/KEYBINDINGS.md) | Все горячие клавиши |
| [docs/PACKAGES.md](docs/PACKAGES.md) | Пакеты и службы |
| [docs/DECISIONS.md](docs/DECISIONS.md) | Ключевые решения и их причины |
| [docs/INSTALL.md](docs/INSTALL.md) | Воспроизводимая установка |
| [docs/ROLLBACK.md](docs/ROLLBACK.md) | Восстановление и откат по уровням |
| [docs/TESTING.md](docs/TESTING.md) | Результаты проверок и замеры до и после |
| [docs/LIMITATIONS.md](docs/LIMITATIONS.md) | Ограничения Apple Silicon и Asahi |
| [docs/CHANGELOG.md](docs/CHANGELOG.md) | История изменений |
| [docs/stage-g/](docs/stage-g/README.md) | Этап G: трекпад, отзывчивость, Touch Bar, реестр интерфейсных багов |
| [AGENTS.md](AGENTS.md) | Правила для ИИ-агентов, которые правят этот каталог |
| `docs/research/` | Отчёты исследования (этап A, на английском). Только на этой машине: в git не попадают, потому что подробно описывают её |

## Как менять

- **Цвета, шрифты, радиусы.** Правьте `theme/nocturne.toml`, затем запустите `scripts/render-theme`.
- **Хоткеи.** `stow/niri/.config/niri/binds.kdl`. niri подхватит изменения сам; проверка — `niri validate`.
- **Новый конфиг приложения.** Создайте пакет `stow/<имя>/` и запустите `scripts/apply <имя>`.
- **После любых правок:** `scripts/check`.

Пуш в GitHub делает только владелец. Хук `pre-push` (`scripts/git-hooks/secret-scan`) проверяет отправляемые коммиты на секреты и просит ввести `push` в терминале; без терминала (агенты, скрипты) пуш запрещён.

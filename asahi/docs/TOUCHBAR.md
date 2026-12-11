# Touch Bar

С этапа I Touch Bar «живая»: у каждого приложения свой слой, справа — панель управления с треком,
яркостью и громкостью, значки показывают состояние. Рисует её **tiny-dfr-nocturne** — личный форк tiny-dfr 0.3.8
(приватный репозиторий, исходники в `~/Projects/tiny-dfr-nocturne`, в этот репозиторий не попадают). Форк
запускается как та же служба `tiny-dfr.service` через drop-in. Пакет tiny-dfr 0.3.7 из ALARM остаётся
установленным, его конфиг `/etc/tiny-dfr/config.toml` (этап H) не меняется: откат — одна команда (ниже).
Решения: D50–D55. Исследование этапа G — `docs/stage-g/TOUCHBAR.md`.

## Как это устроено

```
 niri (фокус окна) ─┐                                         ┌─ ползунок → osd.sh volume|screen set N
 MPRIS (media.sh) ──┤  touchbar-agent.py ⇄ /run/tiny-dfr-nocturne/socket ⇄ tiny-dfr-nocturne ── OLED, касания
 pactl subscribe ───┤  (пользователь,     (root:wheel 0660,             (служба, работает как nobody
 swaync DND ────────┘   touchbar-agent     строки ≤ 512 байт)           с группами input и video)
                        .service)                                        кнопки → коды клавиш → бинды niri
```

- **Демон** рисует слои и отправляет коды клавиш, как tiny-dfr. Слой и показываемое состояние ему сообщает
  агент. Ошибка во входных данных — ответ `err …`, демон работает дальше. Битый конфиг при старте → встроенные
  настройки (защита OLED включена); при перечитывании → остаётся последний рабочий конфиг вместе с настройками OLED.
- **Агент** (`~/.config/niri/scripts/touchbar-agent.py`, stow `niri`; юнит `touchbar-agent.service`, stow
  `session`) слушает только потоки событий: `niri msg event-stream`, `playerctl --follow`, `pactl subscribe`,
  `swaync-client --subscribe`. Опроса нет. Названия треков в журнал не пишет.
- **Действия кнопок** — те же бинды niri, что у клавиатуры: громкость, яркость, подсветка и микрофон через
  `osd.sh` (D40), медиа через `media.sh` (D38). Ползунки вызывают `osd.sh volume set N` / `osd.sh screen set N`:
  уровень меняется, всплывает индикатор, в том числе при DND.

## Слои

Все слои приложений одной ширины. Справа всегда одна и та же **панель управления**:

| Сейчас играет | ‹ | ☀ | 🔊 | ▶/⏸ |
|---|---|---|---|---|
| «Трек — исполнитель» плеера, которого выбирает `media.sh`. Длинное название обрезается «…» (статичная подпись, без бегущей строки). Касание — ⏯ этого плеера | открывает полную системную панель; «×» или смена приложения закрывают её | касание или протяжка — ползунок яркости экрана | касание или протяжка — ползунок громкости 0–100 %; значок показывает уровень и mute | ⏯; значок ▶ или ⏸ по состоянию плеера |

**Ползунок** занимает всю полосу: «×», значок, ползунок, процент. Касание по дорожке ставит уровень, протяжка
меняет плавно. Протяжка прямо от кнопки ☀/🔊 меняет уровень без отрыва пальца. Панель закрывается через 4 с
после последнего касания. Ползунок громкости снимает mute (как в macOS). Значок 🔊 на панели ползунка — mute.

| Приложение (app_id) | Слой | Кнопки слева направо → что отправляют |
|---|---|---|
| Firefox (`firefox`) | `browser` | ← → (Alt+←/→) · ⟳ (F5) · «Search or address» (Ctrl+L) · ＋ вкладка (Ctrl+T) · − + масштаб (Ctrl+−/=) |
| foot (`foot`), в том числе Claude Code | `terminal` | ^C (Ctrl+C) · ⇤ (Shift+Tab — режим Claude Code) · ↑ ↓ · ⇥ (Tab) · история (Ctrl+R) · копировать / вставить (Ctrl+Shift+C/V) |
| Telegram (`org.telegram.desktop`) | `telegram` | ↑ ↓ чат (Alt+↑/↓) · поиск (Ctrl+F) · Избранное (Ctrl+0) · контакты (Ctrl+J) · прочитано (Ctrl+R) · ⇈ ⇊ папка (Ctrl+Shift+↑/↓) · архив (Ctrl+9) |
| Thunar (`thunar`) | `files` | ← → (Alt+←/→) · вверх (Alt+↑) · домой (Alt+Home) · поиск (Ctrl+F) · новая папка (Ctrl+Shift+N) · скрытые (Ctrl+H) · значки / список (Ctrl+1/2) |
| VS Code (`code`, `com.microsoft.VSCode`) | `code` | боковая панель (Ctrl+B) · файл (Ctrl+P) · команды (Ctrl+Shift+P) · поиск (Ctrl+Shift+F) · git (Ctrl+Shift+G) · отладка (Ctrl+Shift+D) · терминал (Ctrl+\`) · комментарий (Ctrl+/) |
| LibreOffice Writer | `writer` | отменить / повторить (Ctrl+Z/Y) · B I U · влево / по центру / вправо (Ctrl+L/E/R) · список (Shift+F12) |
| LibreOffice Calc | `calc` | как Writer, вместо списка — мастер функций (Ctrl+F2) |
| LibreOffice Impress | `impress` | отменить / повторить · B I U · показ с начала (F5) / с текущего слайда (Shift+F5) |
| mpv (`mpv`) | `mpv` | −5 с / ⏯ / +5 с (←, Space, →) · −60 / +60 с (↓ ↑) · во весь экран (F14 → niri `fullscreen-window`) |
| Spotifast (`spotifast`) | `spotify` | ⏮ ⏯ ⏭ · −10 / +10 с · ползунок громкости |
| Остальные (Happ, Nautilus…) и пустой стол | `default` | 10 кнопок (ниже) |

**Слой по умолчанию** (он же — полная панель за «‹», с «×» слева). 10 кнопок в 4 группах с широкими промежутками.
Владелец убрал из слоя этапа H «назад / вперёд», подсветку клавиатуры, перемотку ±10 с и лупу (лаунчер):

| Группа | Кнопки | Код | Что делает |
|---|---|---|---|
| Экран | ☀ малое / ☀ большое | BrightnessDown / Up | `osd.sh screen` ±10 % |
| Медиа | ⏮ ▶/⏸ ⏭ | PreviousSong, PlayPause, NextSong | `media.sh` |
| Звук | 🔇 🔉 🔊 | Mute / VolumeDown / VolumeUp | `osd.sh volume` ±5 % |
| Состояние | 🎤 / 🎤̸ | MicMute | значок: микрофон включён / выключен |
| | 🔔 / 🔕 | DoNotDisturb | значок: уведомления / «Не беспокоить» |

Подсветка клавиатуры, перемотка и лаунчер остались на клавиатуре и в биндах niri; перемотка ±10 с — в слоях mpv
и Spotifast.

С **Fn** — F1–F12 в любом слое. Раскладку Fn больше не переключает (с этапа I это Caps Lock, D55);
`DoublePressSwitchLayers = 0`.
Физический Esc у J293 есть, на полосе его нет.

Буквенные сочетания (Ctrl+F, Ctrl+B…) приходят в приложение так же, как с клавиатуры: при русской раскладке
сработают там, где они работают и с клавиатуры (Firefox, GTK, VS Code, Telegram). Поэтому у mpv только
клавиши, не зависящие от раскладки.

## Шрифт и значки

- Текст рисует Pango: **Geist Medium**, запасные — Noto Sans, затем Noto Sans CJK JP, затем любой шрифт
  fontconfig. Кириллица есть в самом Geist; иероглифы и редкие символы берутся из запасных.
- Значки — **Material Symbols Rounded** 48 px, вес 600 (Apache-2.0, NOTICE в `/usr/local/share/tiny-dfr-nocturne/`),
  белые. Лежат в форке (`share/tiny-dfr-nocturne/icons/`), ставятся в `/usr/local/share/tiny-dfr-nocturne/icons/`.

## Защита OLED и простой

| Состояние | Яркость (0–255) | Когда |
|---|---|---|
| Работа с полосой | **160** (`ActiveBrightness`) | 30 с после касания или нажатия Fn |
| Только печать | **64** (`TypingBrightness`) | полосу не трогали 30 с, но клавиатура или трекпад её держат; смена окна яркость не поднимает |
| Простой | 1 | 30 с без любого ввода |
| Выключена | 0 | 60 с без ввода или крышка закрыта; пока погашена, форк ничего не рисует |

Яркость не зависит от экрана (`AdaptiveBrightness = false`; в этапе H шла за экраном с потолком 112, полоса
казалась тусклой). Против выгорания также: сдвиг всей картинки (±11 px по горизонтали, ±2 px по вертикали, один
пиксель примерно за 14 с), нет контуров кнопок, нет бегущей строки. Обновления трека, значков и громкости
**не будят** полосу, не поднимают яркость и не сбрасывают отсчёт простоя. Валидатор не пропустит
`ActiveBrightness` выше 200, `TypingBrightness` выше 96 или выше `ActiveBrightness`, выключенный сдвиг пикселей и контуры.

Самый опасный для OLED режим — часы печати со статичной картинкой. Поэтому полоса держит 64 (четверть максимума),
пока ты её не трогаешь, и 160 только 30 с после касания. Абсолютной гарантии от выгорания у OLED нет; macOS, по словам
авторов tiny-dfr, даже не сдвигает картинку.

## Файлы

| Что | Где (репозиторий → система) |
|---|---|
| Раскладка и настройки | `system/touchbar/config.toml` → `/etc/tiny-dfr-nocturne/config.toml` |
| Drop-in службы | `system/touchbar/tiny-dfr.service.d/50-nocturne.conf` → `/etc/systemd/system/tiny-dfr.service.d/` |
| Демон | `~/Projects/tiny-dfr-nocturne/target/release/tiny-dfr` → `/usr/local/bin/tiny-dfr-nocturne` |
| Значки, LICENSE, NOTICE | форк `share/tiny-dfr-nocturne/` → `/usr/local/share/tiny-dfr-nocturne/` |
| Агент | `stow/niri/.config/niri/scripts/touchbar-agent.py`, `stow/session/.config/systemd/user/touchbar-agent.service` |
| Сокет | `/run/tiny-dfr-nocturne/socket` (RuntimeDirectory, root:wheel 0660) |
| Бинд F14 | `binds.kdl`: `XF86Launch5 { fullscreen-window; }` |
| Конфиг пакета (не используется, пока стоит форк) | `system/tiny-dfr/config.toml` → `/etc/tiny-dfr/config.toml` |

## Как изменить

1. **Кнопки и слои** — `system/touchbar/config.toml`. Поля форка: `IconOn` + `State` (`playing`, `mic-muted`,
   `dnd`, `muted`), `Widget` (`now-playing`, `volume`, `brightness`, `volume-slider`, `brightness-slider`,
   `volume-icon`, `expand`, `close`), `Icon` + `Text` вместе. Коды клавиш — имена `input_linux::Key`
   (`LeftCtrl`, `T`, `Num0`, `Slash`, `Grave`, `F14`). Новый слой приложения: таблица в `[AppLayers]` и строка
   в `LAYERS` агента. Держите ширину слоя 40 единиц (21 под приложение + 19 под панель управления).
2. `scripts/check` проверяет файл тем же валидатором, что и шаг установки.
3. `sudo scripts/system-apply touchbar`: проверка каждой кнопки, бэкап, установка, перезапуск службы, проверка
   (работает форк, сокет root:wheel 0660, есть uinput-устройство, нет паники, конфиг принят, нет цикла
   перечитывания). При любом сбое шаг сам возвращает прежнее состояние. Только конфиг меняется и без
   перезапуска: демон перечитывает файл сам.
4. Новой клавише нужен бинд в `binds.kdl`, если её не обрабатывает само приложение.

**Обновить демон:** `cd ~/Projects/tiny-dfr-nocturne && cargo test --release && cargo build --release`, затем
`sudo scripts/system-apply touchbar`. Превью всех слоёв в PNG (2008×60) без железа:
`TDFR_TEST_CONFIG=~/Projects/dotfiles/asahi/system/touchbar/config.toml cargo test --release -- --ignored render_previews`
→ `target/preview/`.

**Запрещено** (`AGENTS.md`): запускать бинарник руками, писать в подсветку `/sys/class/backlight/228600000.dsi.0`,
выключать защиту OLED (валидатор не пропустит `EnablePixelShift = false`).

## Проверка

```bash
systemctl status tiny-dfr --no-pager             # Drop-In 50-nocturne.conf, Main PID … (tiny-dfr-noctur)
journalctl -b -u tiny-dfr --no-pager | tail      # «ipc: listening», без panic и «using the built-in defaults»
stat -c '%U:%G %a' /run/tiny-dfr-nocturne/socket # root:wheel 660
systemctl --user status touchbar-agent --no-pager
journalctl --user -u touchbar-agent | tail -3    # «connected (10 app layers)»
scripts/check --live                             # раздел «hardware safety»
```

Касания, ползунки, читаемость и Fn на самой полосе проверяет владелец (`TESTING.md`).

## Откат

Вернуть пакетный tiny-dfr с конфигом этапа H (файлы форка остаются на месте):

```bash
sudo scripts/system-apply touchbar-off
# или вручную:
sudo rm /etc/systemd/system/tiny-dfr.service.d/50-nocturne.conf
sudo systemctl daemon-reload && sudo systemctl restart tiny-dfr
```

Агент без форка не запускается (`ConditionPathExists`). Полностью убрать форк: после отката удалить
`/usr/local/bin/tiny-dfr-nocturne`, `/usr/local/share/tiny-dfr-nocturne/`, `/etc/tiny-dfr-nocturne/` и
`systemctl --user disable touchbar-agent`. Подробнее — `ROLLBACK.md`.

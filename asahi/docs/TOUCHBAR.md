# Touch Bar

**Стандартные кнопки tiny-dfr**, разложенные симметрично от ⏯, все рабочие, защита OLED усилена. С 2026-12-12 слоёв по приложениям,
«Сейчас играет», ползунков и агента нет: владелец полосой не пользуется (D57). Исследование этапа G —
`docs/stage-g/TOUCHBAR.md`; «живая» версия этапа I осталась в git (`a277a40`, «Вернуть живую Touch Bar» ниже).

## Раскладка

10 кнопок слева направо. ⏯ стоит ровно в середине полосы (1004 из 2008 px), остальное зеркально: микрофон напротив
лупы, пара яркости напротив тройки громкости. По краям — пустое место, чтобы не задеть кнопку рядом с Esc и Touch ID.
Подсветку клавиатуры владелец убрал.

| Группа | Код | Что делает (бинд niri) |
|---|---|---|
| 🎤 | MicMute | `osd.sh mic mute` |
| ☀− / ☀+ | BrightnessDown / Up | `osd.sh screen` — яркость экрана ±10 % |
| ⏪ ⏯ ⏩ | PreviousSong, PlayPause, NextSong | `media.sh` (выбор плеера — `MPRIS.md`) |
| 🔇 🔉 🔊 | Mute, VolumeDown, VolumeUp | `osd.sh volume` ±5 % |
| 🔍 | Search | лаунчер (`fuzzel-menu.sh launcher`) |

С зажатым **Fn** — F1–F12. Раскладку Fn не переключает (D55). Чтобы наоборот, F1–F12 были сразу, а медиа по Fn:
`MediaLayerDefault = false`.

## Защита OLED

| Состояние | Яркость (0–255) | Когда |
|---|---|---|
| Работа с полосой | 160 (`ActiveBrightness`) | 30 с после касания или нажатия Fn |
| Только печать | 64 (`TypingBrightness`) | полосу не трогали 30 с, но клавиатура или трекпад её держат |
| Простой | 1 | 30 с без любого ввода |
| Выключена | 0 | 60 с без ввода или крышка закрыта; пока погашена, ничего не рисуется |

Плюс сдвиг всей картинки (±11 px по горизонтали, ±2 px по вертикали), нет контуров кнопок, яркость не зависит от
экрана. Валидатор не пропустит `ActiveBrightness` выше 200, `TypingBrightness` выше 96, выключенный сдвиг и контуры.
Битый конфиг защиту не снимает: при старте берутся встроенные настройки, при перечитывании остаётся рабочий конфиг.

## Почему форк

`TypingBrightness` и «не рисовать, пока погашена» есть только в личном форке **tiny-dfr-nocturne** (0.3.8, приватный
репозиторий, `~/Projects/tiny-dfr-nocturne`). Он работает как та же служба `tiny-dfr.service` через drop-in, как nobody
с группами input и video. Управляющий сокет форка выключен: в drop-in нет `RuntimeDirectory`, поэтому в журнале
строка `ipc: disabled` — это норма. Пакет tiny-dfr 0.3.7 остаётся установленным для отката.

Цена: обновления ALARM форк не трогают. Если после обновления библиотек (cairo, pango, librsvg, libinput) служба не
стартует — пересобрать (ниже) или `sudo scripts/system-apply touchbar-off`.

| Что | Где (репозиторий → система) |
|---|---|
| Настройки | `system/touchbar/config.toml` → `/etc/tiny-dfr-nocturne/config.toml` |
| Drop-in | `system/touchbar/tiny-dfr.service.d/50-nocturne.conf` → `/etc/systemd/system/tiny-dfr.service.d/` |
| Демон | `~/Projects/tiny-dfr-nocturne/target/release/tiny-dfr` → `/usr/local/bin/tiny-dfr-nocturne` |
| Стандартные значки, LICENSE, NOTICE | форк `share/tiny-dfr/` → `/usr/local/share/tiny-dfr-nocturne/` |
| Конфиг пакета (для отката) | `system/tiny-dfr/config.toml` → `/etc/tiny-dfr/config.toml` |

## Как изменить

`system/touchbar/config.toml`, затем `sudo scripts/system-apply touchbar`: проверка, бэкап, перезапуск, контроль
(работает форк, есть uinput, нет паники, конфиг принят) и автооткат при сбое. Кнопки — массив
`MediaLayerKeys`: слева и справа от ⏯ должно быть поровну единиц `Stretch`, иначе она уедет от середины. Новой клавише
нужен бинд в niri.

Пересобрать демон: `cd ~/Projects/tiny-dfr-nocturne && cargo test --release && cargo build --release`, затем тот же шаг.

**Запрещено** (`AGENTS.md`): запускать бинарник руками, писать в `/sys/class/backlight/228600000.dsi.0`, выключать
защиту OLED.

## Проверка

```bash
systemctl status tiny-dfr --no-pager          # Drop-In 50-nocturne.conf, active
journalctl -b -u tiny-dfr --no-pager | tail   # без panicked и «using the built-in defaults»
scripts/check --live                          # раздел «hardware safety»
```

## Откат

- **Пакетный tiny-dfr** с раскладкой этапа H (17 кнопок, без `TypingBrightness`): `sudo scripts/system-apply touchbar-off`.
- **Вернуть живую Touch Bar** (этап I): взять из `a277a40` `asahi/system/touchbar/`, `asahi/scripts/{system-apply,check,apply}`,
  `asahi/stow/niri/.config/niri/scripts/{touchbar-agent.py,media.sh,osd.sh}`,
  `asahi/stow/session/.config/systemd/user/touchbar-agent.service` и бинд `XF86Launch5` в `binds.kdl`, затем
  `scripts/apply`, `sudo scripts/system-apply touchbar`, `systemctl --user start touchbar-agent`.

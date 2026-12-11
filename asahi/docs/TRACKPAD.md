# Трекпад

Трекпад MacBook Pro 13″ M1 (SPI, «Apple SPI Trackpad», 05ac:0341) работает через libinput 1.32 и niri 26.04.
Здесь описано, как он настроен и что делать, если он ведёт себя странно. Разбор с замерами и кривыми ускорения
лежит в `docs/stage-g/TRACKPAD.md` (история этапа G).

## Что настроено

| Слой | Что | Где | Решение |
|---|---|---|---|
| udev / hwdb | fuzz 1 вместо стандартного: libinput не включает мёртвую зону 0,25 мм через ~50 мс после касания | `system/udev/hwdb.d/61-asahi-trackpad.hwdb` → `/etc/udev/hwdb.d/` | D27 |
| Загрузка | `asahi-trackpad-fuzz.service` до greetd проверяет, что fuzz применился, и повторяет событие udev до 5 раз | `system/systemd/system/asahi-trackpad-fuzz.service`, `system/libexec/asahi-trackpad-fuzz` | D47 |
| niri | **без касания-клика** (клик только нажатием, этап I), dwt (игнор во время набора), natural-scroll, clickfinger (нажатие 2 пальцами — правый клик, 3 — средний) | `stow/niri/.config/niri/hardware.kdl` и профили | этап B, D56 |
| niri | **без primary selection**: выделение не попадает во второй буфер, средний клик (нажатие 3 пальцами) ничего не вставляет; Ctrl+C/V и история буфера работают | `clipboard { disable-primary }` в `config.kdl` | D56 |
| niri | Жесты 3 пальцами (колонки, столы) и 4 пальцами вверх (обзор) встроены в niri 26.04 и конфигом не отключаются. Горячие углы выключены | — | D56 |
| Профиль | `accel-profile`, `accel-speed`, `scroll-factor` | `trackpad-profiles/*.kdl`, активный — симлинк `~/.config/niri/trackpad.kdl` | D28 |
| foot | прокрутка ×2,5 (у foot нет инерции) | `rules.kdl` | D28 |

Правило hwdb совпадает только с устройством, у которого есть абсолютные оси (`-e0,1,3,*`): у клавиатуры тот же
05ac:0341, и раньше udev ругался на неё при каждой загрузке.

## Профили

| Профиль | Ускорение | Скорость | Прокрутка | Для чего |
|---|---|---|---|---|
| `0-baseline` | adaptive | 0,0 | 1,0 | Как до этапа G (стандарт libinput) |
| `1-mac` | adaptive | −0,2 | 0,5 | Ближе к macOS по прокрутке |
| `2-precise` | adaptive | −0,3 | 0,4 | **Выбран владельцем**: медленное точное наведение |
| `3-fast` | adaptive | −0,1 | 0,6 | Быстрее курсор |
| `9-flat` | flat | −0,5 | 1,0 | Без ускорения (для опытов, в цикл `tp-profile next` не входит) |

```bash
~/.config/niri/scripts/tp-profile list          # * — активный
~/.config/niri/scripts/tp-profile set precise   # номер можно не писать
~/.config/niri/scripts/tp-profile next          # по кругу: baseline → mac → precise → fast (хоткея нет с этапа I)
~/.config/niri/scripts/tp-profile off           # без профиля: действуют значения hardware.kdl (те же, что precise)
```

niri подхватывает смену за ~0,5 с, перелогин не нужен. Скрипт сначала проверяет конфиг через `niri validate` и
только потом переставляет ссылку. Свой профиль: скопируйте любой файл в `trackpad-profiles/`, поменяйте числа,
`tp-profile set <имя>`. Профиль заменяет весь блок `touchpad`, поэтому в нём повторяются все флаги.

Жесты niri: 3 пальца — прокрутка колонок и столов, 4 пальца вверх — обзор. Чувствительность жестов в niri
26.04 не настраивается (KI-16).

## Проверка

```bash
# 1. fuzz в базе udev (должно быть LIBINPUT_FUZZ_35=1 и LIBINPUT_FUZZ_36=1)
for d in /sys/class/input/event*; do
  [ "$(cat $d/device/name)" = "Apple SPI Trackpad" ] && udevadm info -q property /dev/input/${d##*/} | grep LIBINPUT_FUZZ
done
# 2. что сделала защита при загрузке
journalctl -b -u asahi-trackpad-fuzz --no-pager
# 3. всё сразу
~/Projects/dotfiles/asahi/scripts/check --live
```

## Если трекпад «вязкий» или «съедает» медленные движения

Скорее всего, при загрузке udev не успел открыть трекпад (KI-04), а защита не помогла.

1. Проверьте пункт 1 выше. Если `LIBINPUT_FUZZ_*` нет — `sudo scripts/system-apply trackpad-replug`. Шаг
   повторяет событие udev, проверяет результат и переподключает трекпад к работающему niri. libinput читает
   свойства только при подключении устройства, поэтому само событие `change` уже открытый трекпад не
   исправит — нужен `trackpad-replug` или перелогин.
2. Если `LIBINPUT_FUZZ_*` есть, а ощущение то же — дело в профиле: `tp-profile set baseline` и сравните.
3. Если нет и `EVDEV_ABS_35` — файла hwdb нет: `sudo scripts/system-apply trackpad`.

Инструменты замеров этапа G (без root): `scripts/diag/trackpad-probe` (запись событий, расчёт потерь).

## Откат

`ROLLBACK.md`, разделы «Трекпад» и «Этап H».

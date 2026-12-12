# Если что-то не так

Сначала одна команда: она проверяет конфиги, ссылки, службы и живую сессию и подсказывает исправление.

```bash
~/Projects/dotfiles/asahi/scripts/check --live
```

Не перезапускайте niri изнутри сессии: он закроет все окна, включая терминал. Перезапускать можно waybar и
swaync (`systemctl --user restart waybar`, `swaync-client -R -rs`). Если графика не стартует вовсе —
`ROLLBACK.md`, уровни 2–3.

## Ввод

| Симптом | Причина | Что делать |
|---|---|---|
| Трекпад «вязкий», медленные движения теряются | При загрузке не применился fuzz (KI-04) | `TRACKPAD.md`, «Если трекпад вязкий»: `sudo scripts/system-apply trackpad-replug` |
| Курсор слишком быстрый или медленный | Профиль | `~/.config/niri/scripts/tp-profile set <имя>` (`TRACKPAD.md`) |
| Раскладка переключилась сама | Нажат Caps Lock | Ещё раз Caps Lock; Caps Lock для заглавных — Shift+Caps (D55) |
| На экране блокировки пароль не подходит | Раскладка RU | `lock.sh` ставит EN при блокировке; проверьте индикатор, Caps Lock переключает |
| После нескольких ошибок пароль не принимается | faillock: после 5 ошибок пауза 60 с | Подождать минуту (D42). Не перезагружаться |
| Клавиша Touch Bar ничего не делает | Нет бинда или tiny-dfr не работает | `systemctl status tiny-dfr`; `TOUCHBAR.md` |
| Touch Bar чёрный | Затемнение (30 с) и выключение (60 с) без касаний — так задумано | Коснуться. Если не просыпается — `journalctl -b -u tiny-dfr` |

## Экран, окна, меню

| Симптом | Причина | Что делать |
|---|---|---|
| Меню (лаунчер, буфер, питание) не открывается | Открыто другое меню или fuzzel упал (KI-17) | Нажать клавишу ещё раз. Та же клавиша закрывает, другая переключает |
| Центр уведомлений не закрывается кликом по waybar | Апстрим swaync (KI-05) | Колокольчик, Esc, клик по окну или любое меню |
| Набранный текст «уходит» в swaync | Старая настройка до этапа H | `grep cover-screen ~/.config/swaync/config.json` должно быть `true`; `scripts/apply` |
| Чёрные углы у подсказок или меню | Приложение объявило углы непрозрачными | `UI.md`: `niri msg action debug-toggle-opaque-regions`; в наших темах `popup_alpha < 1` |
| Нет индикатора громкости или яркости | swaync не запущен | `systemctl --user status swaync`. Индикатор показывается и при DND |
| Не приходят уведомления | Включён «Не беспокоить» | Колокольчик в waybar перечёркнут — DND (правый клик по колокольчику) |
| Пропала панель waybar | Упала | `systemctl --user restart waybar` |
| Экран не блокируется, машина засыпает без пароля | Остановлен swayidle | `systemctl --user start swayidle`; `check --live` считает это ошибкой |
| После переезда репозитория ничего не работает | Ссылки указывают на старый путь | `ROLLBACK.md`, «Репозиторий переехал» |

## Звук и медиа

| Симптом | Причина | Что делать |
|---|---|---|
| «Хрип», щелчки при звуках уведомлений | Квант PipeWire снова плавает | `pw-metadata -n settings 0 \| grep clock.` → 2048; если нет — `scripts/apply`, перелогин (`AUDIO.md`) |
| Звук после паузы намного тише, потом резко громко | KI-01 (двойная громкость) | Нажать клавишу громкости один раз во время воспроизведения |
| Нет звука вообще | — | `wpctl status`: выбраны ли встроенные динамики (звёздочка у приёмника); `systemctl status speakersafetyd`. Конфиги устройств **не трогать** |
| ⏯ управляет не тем плеером | Правило выбора | `~/.config/niri/scripts/media.sh which` (`MPRIS.md`) |
| mpv не реагирует на медиаклавиши | Нет `mpv-mpris` | `pacman -Q mpv-mpris` |

## Приложения

| Симптом | Причина | Что делать |
|---|---|---|
| Telegram не запускается | Прокладка libjxl или новая версия libjxl | `~/.local/bin/telegram-compat` в терминале покажет ошибку; `MAINTENANCE.md`, «После обновления libjxl» |
| Ссылка `tg://` из Firefox ничего не открывает | Активация D-Bus идёт мимо обёртки | `ls ~/.local/share/dbus-1/services/org.telegram.desktop.service`; `scripts/apply`, перелогин |
| VS Code каждый раз просит войти в GitHub | Нет хранилища паролей | `"password-store": "gnome-libsecret"` в `~/.vscode/argv.json` (`APPS.md`) |
| Spotifast: «Spotify refused an audio key» | Spotify не выдаёт ключи librespot (KI-08) | Spotify Soloist (`APPS.md`) |
| Happ: окно в X11, странный трей | Проприетарный Qt-клиент (KI-18) | VPN работает независимо от окна; `APPS.md`, «Happ» |

## Система

| Симптом | Причина | Что делать |
|---|---|---|
| Всё тормозит, своп заполнен | Мало памяти | `swapon --show` (zram ≈ 7,4 ГБ); закрыть тяжёлые вкладки. systemd-oomd не включён (D43) |
| Батарея быстро садится во сне | Норма s2idle — 0,7–1,4 %/ч | Если больше — `journalctl -b -g 'PM: suspend'`, что будило |
| `check --live`: «speakersafetyd panicked» | KI-03 | Ничего не делать |
| `check --live`: «swayidle inactive» | Агент или процесс остановил swayidle | `systemctl --user start swayidle` |

## Логи

```bash
journalctl --user -b -u niri            # композитор
journalctl --user -b -u waybar -u swaync
journalctl --user -b -u hyprlock        # блокировка (много строк «resource is still pending» — KI-22, безвредно)
journalctl -b -u tiny-dfr -u speakersafetyd -u asahi-trackpad-fuzz
journalctl -b -u greetd                 # экран входа
```

Сырые журналы и снимки экрана в git не кладутся: в них бывают личные данные (`AGENTS.md`).

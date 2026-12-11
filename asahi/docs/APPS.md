# Приложения

Что установлено, что открывает файлы по умолчанию и почему. Пакеты — `PACKAGES.md`; решения — `DECISIONS.md`;
предпочтения владельца — `PREFERENCES.md`.

## Матрица

| Роль | Приложение | Откуда | По умолчанию для | Почему |
|---|---|---|---|---|
| Терминал | foot | репозиторий | Mod+Return | Нативный Wayland, дробный масштаб, sixel, лёгкий |
| Файлы | Thunar (+ архивы, тома, миниатюры) | репозиторий | папки, Mod+E | Привычка владельца (Void) |
| Браузер | Firefox | репозиторий | http(s), HTML, PDF | Vivaldi под aarch64 нет |
| Видео и аудио | mpv (+ `mpv-mpris`) | репозиторий | все видео и аудио (45 типов) | Владелец; `mpv-mpris` — медиаклавиши и waybar |
| Картинки | Loupe | репозиторий | изображения, включая AVIF, HEIC, JXL | GTK 4, дробный масштаб |
| Текст | GNOME Text Editor | репозиторий | текст, исходники, `.sh` (скрипт открывается для чтения, а не запускается) | Простой GTK 4 редактор |
| Архивы | File Roller | репозиторий | архивы | Работает с Thunar |
| Офис | LibreOffice (fresh), орфография RU/EN | репозиторий | документы Office и ODF (регистрирует сам) | Просьба владельца (этап G) |
| Лаунчер, меню | fuzzel | репозиторий | Mod+D, 🔍 | `ARCHITECTURE.md` |
| Мессенджер | Telegram Desktop | репозиторий + прокладка | `tg://`, `ton://` | Владелец; см. ниже |
| Редактор кода | VS Code | AUR `visual-studio-code-bin` (бинарный) | — | Владелец; см. ниже |
| Музыка | Spotifast + Spotify Soloist | AUR `spotifast-bin` (бинарный) | `spotify:` | Официального Spotify под aarch64 нет; см. ниже |
| VPN | Happ | поставщик (`vendor.txt`) | свои ссылки | Владелец; конфиги в репозиторий не попадают |
| Запасной терминал | Alacritty | репозиторий | — | Если сломается foot; скрыт из лаунчера |

Скрыты из лаунчера (переопределения в `stow/apps/.local/share/applications/`): Alacritty, Nautilus, vim,
`foot-server`/`footclient` и служебные утилиты ALSA, V4L и GPS, пришедшие зависимостями.

## Telegram

ALARM-сборка `telegram-desktop` 7.4.1-2 слинкована с `libjxl.so.0.12`, а в системе libjxl 0.13. Без обхода
Telegram не запускается (D44).

- Обёртка `~/.local/bin/telegram-compat` (пакет stow `apps`) создаёт в `~/.local/lib/telegram-compat/` две
  ссылки `libjxl{,_threads}.so.0.12 → /usr/lib/…so.0.13` и запускает Telegram с ними. Используется системная,
  исправленная библиотека; старая 0.12 не нужна.
- Через обёртку идут и лаунчер (`org.telegram.desktop.desktop`), и активация по D-Bus — ссылки `tg://` из
  Firefox (`~/.local/share/dbus-1/services/org.telegram.desktop.service`).
- По желанию: Settings → Advanced → Experimental → «Enable precise High DPI scaling», чтобы Telegram рисовал
  масштаб 1.75 сам, без размытия (KI-07).

**Когда убрать.** Как только ALARM пересоберёт Telegram: `grep -c libjxl.so.0.12 /usr/bin/Telegram` печатает
`0`. Удалить обёртку, оба переопределения и `~/.local/lib/telegram-compat/`, затем `scripts/apply`.
**Если сломается** после обновления libjxl (новый soname 0.14) — `MAINTENANCE.md`.

## VS Code

- Пакет `visual-studio-code-bin` из AUR (официальная сборка Microsoft для arm64). Бинарный пакет — единственный
  разумный путь, исключение записано в `packages/aur.txt`. Обновление — пересборкой (`MAINTENANCE.md`).
- **Хранилище паролей.** Один раз добавить в `~/.vscode/argv.json` строку
  `"password-store": "gnome-libsecret"` и перезапустить VS Code (D45). Без неё Chromium не узнаёт niri, держит
  токены в памяти, и вход в GitHub или Copilot теряется после каждого перезапуска. Файл не в git: в нём
  идентификатор отчётов о сбоях.
- Wayland включается сам; масштаб дробный, нативный.

## Spotify: Spotifast + Spotify Soloist

Официального клиента Spotify под arm64 Linux нет. Spotifast — графический клиент с MPRIS, треем, Spotify Connect
и очередью (D46).

**Почему нужен Soloist.** Встроенный в Spotifast движок librespot не играет у аккаунтов, созданных после
определённой даты: Spotify отказывает ему в ключах аудио (librespot #1649, «Spotify refused an audio key»).
Сеть и VPN тут ни при чём. Работает **Spotify Soloist** — официальный плеер Spotify под arm64; Spotifast
скачивает и запускает его сам.

Что нужно один раз:
1. Аккаунт **Spotify Premium**: Soloist и все клиенты, кроме веба, бесплатные аккаунты не принимают.
2. В Spotifast: Ctrl+, → **Spotify Soloist → Set up Soloist**. Если спросит ключ: открыть
   developer.spotify.com/dashboard/soloist под тем же аккаунтом, скопировать личный ключ, вставить, затем
   **Download Soloist**. Сборка Soloist живёт 90 дней, потом Spotifast скачивает новую.
3. Разовое сопряжение: в Spotify на компьютере или телефоне **в той же сети** запустить любую песню, открыть
   список устройств и выбрать «Spotifast Soloist (…)». Если устройства не видно — на эту минуту выключить VPN
   (туннель может скрыть обнаружение в локальной сети) или подключить Mac к точке доступа телефона. Локальная
   сеть нужна только для первого сопряжения.
4. В Spotifast: **Start listening**.

Состояние (2026-12-11): установлен `spotifast-bin` 0.18.0, лаунчер и ссылки `spotify:` открывают его
(`/usr/share/applications/spotifast.desktop`). Сопряжение Soloist владелец ещё не делал. Без Premium остаётся
веб-плеер Spotify в Firefox (Widevine есть); он скрыт из waybar и swaync, но медиаклавиши им управляют
(`MPRIS.md`).

## Happ (VPN)

Ставится и обновляется пакетом поставщика (`packages/vendor.txt`), работает как служба `happd` от root. После
каждой установки или обновления — `sudo scripts/system-apply happ-perms` (D26). GUI запускается нативно в Wayland
через переопределённый `Happ.desktop`; если с ним что-то не так, удалите переопределение, и он вернётся на X11.
Меню сети (Mod+Shift+N) показывает статус Happ и публичный IP.
Окно Happ открывается обычной колонкой на всю ширину, не плавающим (правило в `rules.kdl`, 2026-12-11).

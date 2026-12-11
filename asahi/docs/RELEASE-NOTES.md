# asahi-v1.0.0 — примечания к выпуску (2026-12-11)

> Приёмка владельцем пройдена 2026-12-11. Тег `asahi-v1.0.0` стоит на последнем коммите этапа H. После выпуска
> ветка `main` перемотана на `asahi-niri` (fast-forward): прежняя среда на Void осталась в истории и вне `asahi/`.

Рабочий стол на niri для MacBook Pro 13″ M1 (J293, Touch Bar) с Arch Linux ARM + Asahi ALARM. Перенос
предпочтений из старых dotfiles (Void, runit, NVIDIA) и восемь этапов доводки на живой машине.

## После выпуска: этап I — живая Touch Bar (2026-12-11)

Контекстная Touch Bar на личном форке tiny-dfr: свой слой у браузера, терминала (с Claude Code), Telegram, Thunar,
VS Code, LibreOffice, mpv и Spotifast; справа «Сейчас играет», яркость и громкость с ползунками, ⏯ и «‹» с полной
системной панелью; значки ▶/⏸, микрофона и DND живые. Форк ставится `sudo scripts/system-apply touchbar` и снимается
`touchbar-off` (пакетный tiny-dfr и конфиг этапа H не тронуты). Подробно — `TOUCHBAR.md`, решения D50–D56.
Тег (например `asahi-v1.1.0`) ставит владелец.

## Главное

- **niri 26.04** с темой Nocturne из одного файла токенов: waybar, swaync, fuzzel, foot, GTK 3/4, hyprlock,
  ReGreet, starship, btop.
- **Touch Bar как в macOS**: 17 кнопок в 5 группах (свет, назад/вперёд, медиа с перемоткой ±10 с, звук,
  микрофон, DND, поиск), F1–F12 по Fn, защита OLED включена.
- **Трекпад без мёртвой зоны** libinput (fuzz 1 через hwdb, защита при загрузке) и профили ускорения
  с переключением на лету.
- **Чистый звук**: фиксированный квант PipeWire 2048, защита динамиков Asahi не тронута.
- **Аккуратные меню и уведомления**: одно семейство меню fuzzel, подтверждение для Shutdown/Reboot/Logout,
  центр уведомлений закрывается кликом мимо, медиаклавиши управляют правильным плеером.
- **Воспроизводимость и откат**: stow-пакеты, `system-apply` с бэкапом и проверками, `scripts/check --live`
  (145 проверок), снимки BTRFS, пять уровней отката.

## Оборудование и требования

| | |
|---|---|
| Проверено | Только MacBook Pro 13″ M1 2020 (J293), 8 ГБ, Asahi ALARM, ядро `linux-asahi` 7.3 |
| Не проверено | Любые другие Mac. Без Touch Bar пропустите шаги `tiny-dfr` и `trackpad` (README, «Совместимость») |
| Пакеты | niri ≥ 26.04, tiny-dfr 0.3.7, swaync ≥ 0.12 (`SWAYNC_BYPASS_DND`), fuzzel 1.15, waybar 0.16, PipeWire 1.6 |
| Права | sudo с паролем; NOPASSWD не используется |

## Установка

`docs/INSTALL.md`: базовая система (sudo, git, asahi-desktop-meta) → репозиторий → пакеты → `scripts/apply` →
`sudo scripts/system-apply safe sysctl faillock trackpad` → перезагрузка → `scripts/check --live`.

## Обновление с более ранних этапов

```bash
cd ~/Projects/dotfiles && git pull && cd asahi
scripts/render-theme --check || scripts/render-theme
scripts/apply                                         # ставит новый пакет audio
sudo scripts/system-apply faillock zram trackpad tiny-dfr
sudo pacman -S --needed mpv-mpris wtype               # и остальное из desktop.txt
# AUR: spotifast-bin (APPS.md); VS Code: "password-store" в ~/.vscode/argv.json
# перезагрузка (zram, квант PipeWire, защита трекпада), затем:
scripts/check --live
```

## Что изменилось в этапе H

Полный список — `docs/CHANGELOG.md`; решения — D34–D48 в `docs/DECISIONS.md`.

## Известные проблемы

Реестр с обходами — `docs/LIMITATIONS.md` (KI-01 … KI-22). Главное:

- после смены громкости без воспроизведения звук тише до первого нажатия клавиши громкости (апстрим PipeWire);
- speakersafetyd падает при первом пробуждении после загрузки и сам перезапускается (апстрим);
- клик по waybar не закрывает центр уведомлений (апстрим swaync);
- Telegram работает через прокладку libjxl, пока ALARM не пересоберёт его;
- Spotify требует Premium и Spotify Soloist (librespot #1649);
- контекстных кнопок Touch Bar нет (ограничение tiny-dfr);
- внешних мониторов, Touch ID, аппаратного видео и гибернации нет (Asahi).

## Безопасность

Секреты в репозиторий не попадают: `.gitignore`, `secret-scan` в pre-commit и pre-push, скан всего дерева в
`scripts/check`. faillock 5 попыток / 60 с. `/opt/happ` принадлежит root. sshd выключен.

## Благодарности

Asahi Linux, niri, tiny-dfr, swaync, fuzzel, waybar, Spotifast и всем авторам пакетов, на которых это стоит.

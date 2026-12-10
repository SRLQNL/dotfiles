# Источники этапа G

Главный источник — исходный код установленных версий: libinput 1.32.0, niri v26.04, tiny-dfr 0.3.7, mesa
и ядро Asahi 7.3.7. Номера строк приведены в отчётах `raw/` (локально). Ниже — внешние материалы, на которые
опирались выводы.

## Трекпад и libinput

- Документация libinput 1.32: [ускорение указателя](https://wayland.freedesktop.org/libinput/doc/1.32.0/pointer-acceleration.html),
  [дрожание и гистерезис](https://wayland.freedesktop.org/libinput/doc/1.32.0/touchpad-jitter.html),
  [скачки курсора](https://wayland.freedesktop.org/libinput/doc/1.32.0/touchpad-jumping-cursors.html),
  [Lua-плагины](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/doc/user/lua-plugins.rst).
- Код libinput 1.32.0: [evdev-mt-touchpad.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/src/evdev-mt-touchpad.c)
  (детектор дрожания, `tp_init_hysteresis`), [evdev.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/src/evdev.c)
  (fuzz из `LIBINPUT_FUZZ_*`), [libinput-plugin-lua.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/src/libinput-plugin-lua.c),
  [libinput-plugin.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/src/libinput-plugin.c),
  [quirks.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/src/quirks.c),
  [tools/shared.c](https://gitlab.freedesktop.org/libinput/libinput/-/blob/1.32.0/tools/shared.c);
  [история в main](https://gitlab.freedesktop.org/libinput/libinput/-/commits/main/src/evdev-mt-touchpad.c) (исправление `baf5b097`).
- libinput MR [!1533](https://gitlab.freedesktop.org/libinput/libinput/-/merge_requests/1533),
  [!1536](https://gitlab.freedesktop.org/libinput/libinput/-/merge_requests/1536),
  [!1537](https://gitlab.freedesktop.org/libinput/libinput/-/merge_requests/1537),
  [work item 1364](https://gitlab.freedesktop.org/libinput/libinput/-/work_items/1364).
- niri: custom accel [PR #4414](https://github.com/niri-wm/niri/pull/4414) и [PR #4769](https://github.com/niri-wm/niri/pull/4769),
  чувствительность жестов [PR #3771](https://github.com/niri-wm/niri/pull/3771),
  [issue #4154](https://github.com/niri-wm/niri/issues/4154),
  обсуждения [#1917](https://github.com/niri-wm/niri/discussions/1917) и [#4373](https://github.com/niri-wm/niri/discussions/4373).
- Кривая macOS: [IOHIDFamily](https://github.com/apple-oss-distributions/IOHIDFamily),
  реконструкции [iam4x/omarchy-macbookpro-m1-trackpad](https://github.com/iam4x/omarchy-macbookpro-m1-trackpad)
  и [davefano/omarchy-trackpad-plus](https://github.com/davefano/omarchy-trackpad-plus)
  ([инструменты](https://github.com/davefano/omarchy-trackpad-plus/blob/main/tools/macos/README.md));
  [omarchy PR #19647](https://github.com/omacom/omarchy/pull/19647), [omarchy-mac PR #775](https://github.com/omacom/omarchy-mac/pull/775),
  [linux-aurora #31](https://github.com/omacom/linux-aurora/issues/31).
- Трекпад Asahi: [devroom.io: Asahi touchpad](https://www.devroom.io/2024/10/14/asahi-touchpad/),
  [hid-magicmouse.c](https://github.com/AsahiLinux/linux/blob/asahi/drivers/hid/hid-magicmouse.c),
  [отчёт Asahi, ноябрь 2022](https://asahilinux.org/2022/11/november-2022-report/).
- Прокрутка в Firefox: [StaticPrefList.yaml](https://github.com/mozilla-firefox/firefox/blob/main/modules/libpref/init/StaticPrefList.yaml),
  баги [1610477](https://bugzilla.mozilla.org/show_bug.cgi?id=1610477), [1752862](https://bugzilla.mozilla.org/show_bug.cgi?id=1752862),
  [1753033](https://bugzilla.mozilla.org/show_bug.cgi?id=1753033), [1811574](https://bugzilla.mozilla.org/show_bug.cgi?id=1811574),
  [1846180](https://bugzilla.mozilla.org/show_bug.cgi?id=1846180), [1851258](https://bugzilla.mozilla.org/show_bug.cgi?id=1851258),
  [1883286](https://bugzilla.mozilla.org/show_bug.cgi?id=1883286);
  [Manjaro: разная скорость прокрутки в Firefox](https://forum.manjaro.org/t/mouse-and-touchpad-have-very-different-scroll-speed-on-firefox-on-wayland/153842);
  [KDE bug 464868](https://bugs.kde.org/show_bug.cgi?id=464868).

## Графика и отзывчивость

- Asahi: отчёты [6.19](https://asahilinux.org/2026/02/progress-report-6-19/) и [7.1](https://asahilinux.org/2026/06/progress-report-7-1/),
  [AsahiLinux/linux #365](https://github.com/AsahiLinux/linux/issues/365).
- Планировщик ядра: [Energy Aware Scheduling](https://docs.kernel.org/scheduler/sched-energy.html),
  [utilization clamping](https://docs.kernel.org/scheduler/sched-util-clamp.html),
  [kernel/sched](https://github.com/torvalds/linux/tree/master/kernel/sched).
- Как это решают другие композиторы: KWin ([RT-поток](https://blog.martin-graesslin.com/blog/2017/09/kwinwayland-goes-real-time/),
  [realtime.cpp](https://lxr.kde.org/source/plasma/kwin/src/utils/realtime.cpp),
  [коммит 7c8003f](https://commits.kde.org/kwin/7c8003f7f6212ccad7de652943f94d501365d30f),
  [MR 1857](https://invent.kde.org/plasma/kwin/-/merge_requests/1857), [issue 22](https://invent.kde.org/plasma/kwin/-/issues/22));
  mutter ([MR 1620](https://gitlab.gnome.org/GNOME/mutter/-/merge_requests/1620), [MR 2777](https://gitlab.gnome.org/GNOME/mutter/-/merge_requests/2777),
  [MR 3657](https://gitlab.gnome.org/GNOME/mutter/-/merge_requests/3657), [issue 3037](https://gitlab.gnome.org/GNOME/mutter/-/issues/3037),
  [issue 3247](https://gitlab.gnome.org/GNOME/mutter/-/issues/3247)); [gnome-shell #921](https://gitlab.gnome.org/GNOME/gnome-shell/issues/921);
  [RHEL-74422](https://issues.redhat.com/browse/RHEL-74422).
- Наблюдения пользователей: [GNOME Shell framedrops на M1 Air](https://discussion.fedoraproject.org/t/gnome-shell-framedrops-on-m1-air/100686),
  [zram → zswap (Fedora)](https://discussion.fedoraproject.org/t/psa-transitioning-from-zram-swap-to-zswap/138256),
  [Firefox bug 1366358](https://bugzilla.mozilla.org/show_bug.cgi?id=1366358),
  [stutter-daemon](https://docs.rs/crate/stutter-daemon/0.3.2).
- niri: [src/main.rs](https://github.com/niri-wm/niri/blob/main/src/main.rs), [issue #1445](https://github.com/niri-wm/niri/issues/1445),
  [issue #4017](https://github.com/niri-wm/niri/issues/4017), [коммит 53318805](https://github.com/niri-wm/niri/commit/53318805).

## Touch Bar

- [AsahiLinux/tiny-dfr](https://github.com/AsahiLinux/tiny-dfr) (0.3.7, 0.3.8; issues #32 и #33),
  [PKGBUILD asahi-alarm](https://github.com/asahi-alarm/PKGBUILDs/tree/main/tiny-dfr),
  форк с `MinimumBrightness`: [eyezahhhh/tiny-dfr](https://github.com/eyezahhhh/tiny-dfr) (не используется).
- niri: release-бинды — [PR #3621](https://github.com/niri-wm/niri/pull/3621) (в main, не в 26.04).

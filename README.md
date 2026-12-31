# KALI GLASS

![The glass shell and the app on XFCE](docs/screenshot.png)

A Liquid Glass customization suite for Kali Linux: themes, wallpapers, window and effect settings, live system readings, backups and a Roblox FastFlag Studio, in one app. English and Arabic.

## Install

Quickest, once this project is public on GitHub:

```bash
curl -fLO https://raw.githubusercontent.com/aboodzallal8-stack/KALI-GLASS/main/release/KALI_GLASS.deb && sudo apt install -y ./KALI_GLASS.deb
```

From the ZIP: unpack the ZIP, open a terminal in the folder, then pick **one** way.

**A. For your user only, no root**

```bash
chmod +x install.sh run.sh uninstall.sh
./install.sh
```

**B. As a system package**

```bash
sudo apt install ./KALI_GLASS.deb
```

Then open **KALI GLASS** from the applications menu, or run `kali-glass`. To try it without installing, run `./run.sh`.

For real background blur on XFCE, also run `sudo apt install picom`, then turn blur on under **Effects**.

## Uninstall

- Installed with A: `./uninstall.sh` (or `~/.local/opt/kali-glass/uninstall.sh`). Add `--purge` to also delete your themes, settings and backups; it asks first.
- Installed with B: `sudo apt remove kali-glass`

Turn off the **Glass shell** page first, so your XFCE panel goes back to normal (`kali-glass --shell-off` does the same).

Removing the app does not change your desktop back. To do that, first open **Backup**, pick the oldest entry and press **Restore**.

## What each page does

| Page | What it does |
|---|---|
| Dashboard | Processor, memory, graphics card, disk and network, read live |
| Glass shell | Real refracting glass on the desktop: your own XFCE panel split into three floating pieces, a dock, music and weather cards |
| Themes | 12 themes, each also in dark and light. Applies to apps, window frames, panel and wallpaper |
| Theme Studio | Make your own theme with a live preview and a readability check |
| Wallpaper | Paints wallpapers at your screen's size, or sets your own pictures |
| Desktop, Windows, Effects | The settings your desktop really has: icons, fonts, panel, title bars, snapping, workspaces, transparency, shadows, blur |
| Screen | Every resolution and refresh rate the monitor reports, with a 15-second way back. The choice is kept at login |
| Roblox flags | FastFlag Studio, see below |
| Performance | Running programs, power profile, background services, what starts at login |
| Cleaner | Deletes caches, old logs and broken downloads from a fixed list of places |
| Compatibility | What works on this computer, and the command to install what is missing |
| Backup | Save, restore, export and import. A backup is made before every risky change |
| Settings | Language, look, animations, updates |

Keyboard: `Ctrl+K` searches everything, `Ctrl+1` to `Ctrl+9` open pages, `Ctrl+Q` closes.

## Updates

The app looks at `release/version.json` in this repository when it starts and every six hours. A newer version is downloaded to `~/.local/share/kali-glass`, checked against its SHA-256, started once as a test, and used from the next start. No password is needed. `kali-glass --safe` always opens the installed version. To publish an update: raise `__version__`, run `packaging/build.sh`, commit and push.

## What is supported

| | XFCE | GNOME | KDE Plasma |
|---|---|---|---|
| Glass shell | Yes, on X11 | No | No |
| Screen modes | Yes, on X11 | On X11, until logout | On X11, until logout |
| App theme | Yes | GTK 3 apps fully; newer apps take light/dark and accent | Color scheme |
| Window frames | Yes | No, GNOME has no setting for it | Colors only |
| Panel | Yes | Clock and battery only | Colors only |
| Wallpaper | Yes | Yes | Yes |
| Background blur | With picom, on X11 | Only with the Blur my Shell extension | Built in |

How this was tested: XFCE was tested in a real running session (glass shell and its way back, 240 Hz mode and login, full screen, themes, frames, panel, wallpaper, every setting, picom blur and restore). For GNOME and KDE, every setting was written and read back with their own tools (`gsettings`, `kwriteconfig5`), but not on a live desktop; Plasma's color scheme and wallpaper commands were only checked for the right arguments. Development ran on Ubuntu 24.04. It has not yet been run on Kali itself, on a real graphics card, or with a real Sober installation.

## Roblox FastFlag Studio

It edits the `fflags` section of Sober's settings file (`~/.var/app/org.vinegarhq.Sober/config/sober/config.json`) and leaves everything else in that file, comments included, untouched. It can also edit any `ClientAppSettings.json`.

- **Roblox decides which flags work.** Since September 2025 it reads only the flags on its own allowlist. The app ships the 18 known ones, marks all others as ignored, and can fetch the current list from Roblox when you press the button.
- **Apply and start Roblox** closes Roblox, writes the flags and starts it, so it surely starts with them.
- **Take all flags out** removes every flag, whichever tool set it, and the same button brings them back.
- Works with Sober and with Mocktail, the runtime Masterstrap uses (`fflags.json`).
- *Speed and full screen* sets full screen, the frame limit, Sober's graphics mode and NVIDIA's maximum performance.
- Changing flags is at your own risk.

**About the reference project.** [4anti/Roblox-Fastflag-Manager](https://github.com/4anti/Roblox-Fastflag-Manager) (PolyForm Noncommercial 1.0.0) was studied for its features. It is Windows-only and also applies flags by writing into the memory of the running Roblox process. None of its code, data or images are used here. Memory writing, "undetectable" mode and in-game hotkeys were left out on purpose: they get around Roblox's allowlist and can get an account banned.

## Safety

- Runs without root. Only two buttons, *Clean system files* and the background service switches, open the system's own password window. When something needs installing, it shows you the command.
- Works on your user's settings only. Files are replaced in one step, so a crash cannot leave half a file.
- No telemetry. It goes online for updates (can be turned off), the weather of a city you save (open-meteo.com), and the allowlist button.

Files: settings in `~/.config/kali-glass`, themes, presets and backups in `~/.local/share/kali-glass`, log in `~/.local/state/kali-glass`, generated desktop themes in `~/.themes/KaliGlass-*`, wallpapers in `~/Pictures/KaliGlass`.

## If something goes wrong

- **The window does not open:** run `kali-glass` in a terminal. If it names `xcb`, run `sudo apt install libxcb-cursor0`.
- **You cannot move the window:** Settings, turn on *Use the system's title bar*.
- **The desktop looks wrong:** Backup, Restore. By hand on XFCE: `xfconf-query -c xsettings -p /Net/ThemeName -s Kali-Dark` and `xfconf-query -c xfwm4 -p /general/theme -s Kali-Dark`.

## For developers

```
kaliglass/core/   no interface code: desktop backends, themes, theme files, wallpapers, FastFlags, backups, readings
kaliglass/ui/     glass.py is the design system, window.py the shell, pages/ one file per group of pages
kaliglass/assets/ themes, flag presets, flag catalog, Arabic text, font (SIL OFL 1.1), icon
tests/            pytest
```

```bash
pip install pytest
python3 -m pytest                                              # logic and interface, offscreen
KALIGLASS_LIVE=1 python3 -m pytest tests/test_live_xfce.py     # against your running XFCE; it puts everything back
packaging/build.sh                                             # rebuild the .deb and the .zip
```

---

<div dir="rtl">

## بالعربية

**التثبيت:** فك ضغط الملف، افتح الطرفية داخل المجلد، ثم نفّذ `./install.sh` (لحسابك فقط وبدون صلاحيات الجذر)، أو `sudo apt install ./KALI_GLASS.deb`. بعدها افتح KALI GLASS من قائمة التطبيقات.

**اللغة:** يتبع التطبيق لغة النظام، ويمكن تغييرها من الإعدادات.

**الضبابية الحقيقية في XFCE:** نفّذ `sudo apt install picom` ثم فعّلها من صفحة المؤثرات.

**الرجوع:** يحفظ التطبيق نسخة قبل كل تغيير كبير. افتح النسخ الاحتياطي ثم اختر استعادة.

**إعدادات روبلوكس:** يعمل عبر Sober. روبلوكس لا يقبل منذ سبتمبر 2025 إلا الإعدادات الموجودة في قائمته، والتطبيق يوضح لك أيها يُتجاهل.

**الواجهة الزجاجية:** افتح صفحتها وشغّلها. يصير شريطك العلوي زجاجًا، ومعه شريط تطبيقات وبطاقات للموسيقى والطقس. إيقافها يعيد شريطك كما كان.

**التحديث:** يحدّث التطبيق نفسه من GitHub بدون كلمة مرور، ويعمل الإصدار الجديد عند التشغيل التالي.

**الإزالة:** أوقف الواجهة الزجاجية أولًا، ثم نفّذ `./uninstall.sh`، أو `sudo apt remove kali-glass`.

</div>

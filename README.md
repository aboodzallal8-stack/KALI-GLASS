# KALI GLASS

![The glass shell and the app on XFCE](docs/screenshot.png)

A Liquid Glass customization suite for Kali Linux and Linux Mint: themes, wallpapers, window and effect settings, live system readings, backups and a Roblox FastFlag Studio, in one app. English and Arabic.

## Install

The same command on Kali Linux and on Linux Mint 22 or newer. It sees which system it is on and installs what that one needs:

```bash
curl -fsSL https://raw.githubusercontent.com/aboodzallal8-stack/KALI-GLASS/main/get.sh | bash
```

On Linux Mint use this command, not the `.deb`: Mint 22 does not carry the PySide6 packages the `.deb` asks for.

From the ZIP: unpack the ZIP, open a terminal in the folder, then pick **one** way.

**A. For your user only, no root**

```bash
chmod +x install.sh run.sh uninstall.sh
./install.sh
```

**B. As a system package** (Kali)

```bash
sudo apt install ./KALI_GLASS.deb
```

Then open **KALI GLASS** from the applications menu, or run `kali-glass`. To try it without installing, run `./run.sh`.

For real background blur on XFCE, also run `sudo apt install picom`, then turn blur on under **Effects**.

## Uninstall

- Installed with A: `./uninstall.sh` (or `~/.local/opt/kali-glass/uninstall.sh`). Add `--purge` to also delete your themes, settings and backups; it asks first.
- Installed with B: `sudo apt remove kali-glass`

If you use the glass login screen, press *Put the old one back* on its page first.

Turn off the **Glass shell** page first, so your XFCE panel goes back to normal (`kali-glass --shell-off` does the same).

Removing the app does not change your desktop back. To do that, first open **Backup**, pick the oldest entry and press **Restore**.

## What each page does

| Page | What it does |
|---|---|
| Dashboard | Processor, memory, graphics card, disk and network, read live |
| Glass shell | Real refracting glass on the desktop: your own XFCE panel split into floating pieces, an island with the time, song and Roblox ping, a dock with every app one click away that slides out of sight while an app is in front (touch the bottom edge to call it, or switch this off), and cards for music with the words of the song, weather and the computer itself. One switch turns every program you open into glass |
| Login screen | LightDM's GTK login screen in glass with a greeting in Arabic and English. One password prompt; the old settings are kept and one button brings them back |
| Themes | 12 themes, each also in dark and light. Applies to apps, window frames, panel and wallpaper |
| Theme Studio | Make your own theme with a live preview and a readability check |
| Wallpaper | Paints wallpapers at your screen's size, or sets your own pictures |
| Desktop, Windows, Effects | The settings your desktop really has: icons, fonts, panel, title bars, snapping, workspaces, transparency, shadows, blur |
| Screen | Every resolution and refresh rate the monitor reports, with a 15-second way back. The choice is kept at login |
| Roblox | One-click modes, the best-server finder, avatar looks, speed, and the FastFlag Studio. See below |
| Performance | Running programs, power profile, background services, what starts at login |
| Cleaner | Deletes caches, old logs and broken downloads from a fixed list of places |
| Compatibility | What works on this computer, with a button that installs what is missing |
| Backup | Save, restore, export and import. A backup is made before every risky change |
| Settings | Language, look, animations, updates |

Keyboard: `Ctrl+K` searches everything, `Ctrl+1` to `Ctrl+9` open pages, `Ctrl+Q` closes.

## Updates

The app looks at `release/version.json` in this repository when it starts and every hour, on Kali and on Mint alike, so one update reaches both. A newer version is downloaded to `~/.local/share/kali-glass`, checked against its SHA-256, started once as a test, and used from the next start. No password is needed. `kali-glass --safe` always opens the installed version. To publish an update: raise `__version__`, run `packaging/build.sh`, commit and push. Push `release/version.json` last, at least five minutes after the other files, because GitHub hands out old copies for that long.

## What is supported

| | XFCE (Kali, Mint Xfce) | Cinnamon (Mint) | GNOME | KDE Plasma |
|---|---|---|---|---|
| Glass shell | Yes, on X11 | No | No | No |
| Screen modes | Yes, on X11 | On X11, until logout | On X11, until logout | On X11, until logout |
| App theme | Yes | Yes | GTK 3 apps fully; newer apps take light/dark and accent | Color scheme |
| Window frames | Yes | Yes | No, GNOME has no setting for it | Colors only |
| Panel | Yes | Yes, with its menus | Clock and battery only | Colors only |
| Wallpaper | Yes | Yes | Yes | Yes |
| Background blur | With picom, on X11 | No | Only with the Blur my Shell extension | Built in |

How this was tested: XFCE was tested in a real running session (glass shell and its way back, 240 Hz mode and login, full screen, themes, frames, panel, wallpaper, every setting, picom blur and restore). Cinnamon 6.0, the one of Mint 22, was run on a virtual screen: every setting, a dark and a light theme with frames, panel, menu and wallpaper, and the way back. Linux Mint's MATE edition is not supported yet: there only the Roblox pages and the tools work. The glass login screen needs LightDM's GTK greeter, which Mint does not use. For GNOME and KDE, every setting was written and read back with their own tools (`gsettings`, `kwriteconfig5`), but not on a live desktop; Plasma's color scheme and wallpaper commands were only checked for the right arguments. Development ran on Ubuntu 24.04. It has not yet been run on Kali or Linux Mint themselves, on a real graphics card, or with a real Sober installation.

## Roblox

- **Easy:** *Highest FPS*, *Balanced*, *Best looks, full GPU* and *Plain Roblox* set the flags, Sober's graphics mode, GameMode and the frame limit (your monitor's rate) together.
- **Quick panel (Super + Space, with the glass shell on):** search programs, Roblox maps and settings, do sums, change the volume, night colours, quiet time, screenshot, lock. The shortcut is only set when nothing else uses it.
- **Find a map by its name, choose a country, play.** The name goes to Roblox's own search. The list of countries shows how many servers the map has there now and your ping. A country you chose is kept on every map; when it has no server with room, the app says so and takes the nearest one. A server you pick by hand is never swapped.
- **Best server, by itself, on every map:** Roblox's public list says which servers have room, and RoValra, a free public service, says in which city each one stands and its address. The app measures your ping to the nearest cities and joins the best server straight away. A server Roblox chose itself is measured too and left only for one that is at least 15 ms nearer. While you play it looks again every 10 minutes and asks before moving you (or moves by itself, or not at all). When the cities cannot be asked it measures up to four servers one after the other, as before. A server that does not answer ping is judged by its distance. Moves inside one game, private servers and links to friends are left alone. The Earth shows it all; the coastlines are Natural Earth's (public domain). For this, one file, `~/.local/share/applications/org.vinegarhq.Sober.desktop`, stands in front of Sober's own menu entry; the app says so when it adds it, and turning the switch off deletes it. If KALI GLASS is missing, that entry opens Sober as usual. The game link, which holds a one-time sign-in ticket, is passed on and never logged.
- **A server that lets you in:** both ends of Roblox's list and the ten nearest cities are asked. A server that does not keep up its own speed loses its place too, and up to four are tried. An almost full server loses its place, because its last seat is gone before Roblox has opened, and when a server does not let you in within a minute the next best one is tried. RoValra's public service gives the cities; the choice, the ping and the retries are this app's own code. Some maps are switched off at RoValra: there nobody can tell the city before joining, so the app measures after joining. Murder Mystery 2 is left alone: since December 2026 players report that it moves everybody who uses Sober to separate servers ([vinegarhq/sober#2630](https://github.com/vinegarhq/sober/issues/2630)), so choosing a server has no effect there.
- **Frame limit** up to 9999 (no limit), written to Roblox's own settings each time it starts from here.
- **Flags:** a check-up says which flags of a set work, which Roblox ignores and which do not exist, and one button keeps only the working ones. Flags are written for Sober and for Masterstrap's Mocktail together.
- **Check everything** (Roblox, Easy, or `kali-glass --doctor`): asks every web service the app needs, reads back the flags Sober has, tells what opens roblox.com links and which servers were joined, and makes a report to copy. **Test it** opens Roblox with a gray sky, which shows at once whether flags reach Roblox. After each start the app also compares your flags with the ones Sober's own log says it read.
- **Roblox's own settings:** graphics level, mouse speed, volume and more, the ones from the game's menu.
- **Any size at 240 Hz:** on the Screen page. The monitor keeps its best mode and the graphics card stretches the size you pick over it (`xrandr --scale-from`), so games get a lower resolution at the full rate. It comes back at login and is undone by applying a normal mode.
- **The right screen:** with two monitors, a game that opens on the wrong one is moved to the main screen, or the one you choose, whichever launcher opened it. Drag it away afterwards and it stays there.
- **Full screen:** kept while Roblox starts, whichever program opened it, until you press F11.
- **Flags:** written again at every start through the app. Only Roblox's own allowlist has any effect.
- **Looks:** mouse pointers and crosshairs drawn by this app, through Sober's documented `asset_overlay` folder. Roblox says replacing its files is against its terms, so it asks before the first use. Headless and Korblox: Roblox now loads heads from its servers, so a local file may do nothing. *Try your own Korblox file* puts a `rightleg.mesh` you choose and an empty head in place as an experiment, opens Roblox, and then says by itself whether Roblox really read them, with one button back. To tell a dead method from a broken one, it also lays down unchanged copies of a few Roblox files for the length of the try. Maps such as Catalog Avatar Creator let you wear the real ones free while you are there; the page opens them and copies the words to type. The page also shows cheap lookalikes from Roblox's shop, which work in every map and can be seen by everybody.
- **Your own sky:** seven drawn skies or your own picture, packed exactly like Roblox's own sky files (ETC1 in KTX, or DXT1) and placed through Sober's `asset_overlay`. Maps that bring their own sky keep it.
- **What opens Roblox:** Sober, Masterstrap or Mocktail. Masterstrap is found where its installer puts it, through its menu entry or as an unpacked download; when it is missing, a button runs its own installer. The liquid box on the Easy tab takes files: a downloaded `Masterstrap-linux-x64.tar.gz` is put in place, JSON or text becomes flags, and a `.mesh` goes to the Korblox try. Sober's Roblox obeys only the allowlist. Mocktail hands every flag to Roblox at the start. Masterstrap uses its own flag list and describes a live injection of its own; this app does nothing of the kind and only passes it the link. Both go beyond what Roblox supports, so an account can be at risk.
- While Roblox runs, the NVIDIA card and the power profile go to full performance, and go back when you close it.
- Not included, on purpose: ways around Roblox's allowlist (proxies, memory writing). They can get an account banned.

Tested with a stand-in for Sober and for Roblox's server list; not yet with the real ones.

## FastFlag Studio

It edits the `fflags` section of Sober's settings file (`~/.var/app/org.vinegarhq.Sober/config/sober/config.json`) and leaves everything else in that file, comments included, untouched. It can also edit any `ClientAppSettings.json`.

- **Roblox decides which flags work.** Since September 2025 it reads only the flags on its own allowlist. The app ships the 18 known ones, marks all others as ignored, and can fetch the current list from Roblox when you press the button. The same button makes all of Roblox's flags, about 27,000, searchable by name.
- **Some well-known flags are gone.** `FFlagDisablePostFx`, `FIntRenderShadowIntensity`, `DFFlagDebugRenderForceTechnologyVoxel` and `FFlagDebugForceFutureIsBrightPhase2/3` are not among the 15,261 flag names of Roblox of 1 December 2026 (names published in 4anti/Roblox-Fastflag-Manager), so no launcher can make them work. This app does not write into the running game as such tools do.
- **Every flag of Roblox, searchable offline:** 15,258 names, each marked as working in Sober, real but not allowed, or unknown. Names with a wrong beginning or wrong capitals are repaired, and text values from Windows launchers become real ones. **Paste** reads JSON, lists, `Flag = value` lines and share codes; **Share code** makes one line for a friend. A switched-off flag keeps its value, and **Earlier sets** brings back what Roblox used before. Your own presets can take the current set with one button. The idea for these comes from 4anti/Roblox-Fastflag-Manager; the code is this app's own, and where the names come from is in `kaliglass/assets/flag_names.NOTICE.txt`. Its way of making other flags work, writing into the memory of the running game, is not part of this app: it is built for Windows, works against Roblox's anti-cheat and can cost the account.
- **Light and colours (shader):** seven styles and a sharpness slider through [vkBasalt](https://github.com/DadSchoorse/vkBasalt), an open Vulkan layer that Sober supports. The colour tables are computed by this app. If the layer is missing, one button installs it. Sober stands on freedesktop 26.08 now, and Flathub has the layer only up to 25.08, so for 26.08 the app brings its own build: the unchanged vkBasalt source (zlib licence), built by `packaging/vkbasalt/build.sh` and kept in `kaliglass/assets/`. Your own `vkBasalt.conf` is kept and comes back when you switch this off. The Home key toggles it in the game.
- **Flags for one map, joining again after a lost connection, and Discord:** choose a preset for a map under Best server; your own flags return when the game closes. Joining again is off until you turn it on, and works only for a broken connection, not after a kick or being idle. Showing the game in Discord is Sober's own option.
- Features such as these exist in Masterstrap too. Its license forbids copying, so nothing of it is used here: no code, no presets, no pictures.
- **Apply and start Roblox** closes Roblox, writes the flags and starts it, so it surely starts with them.
- **Take all flags out** removes every flag, whichever tool set it, and the same button brings them back.
- Works with Sober and with Mocktail, the runtime Masterstrap uses (`fflags.json`).
- *Speed and full screen* sets full screen, the frame limit, Sober's graphics mode and NVIDIA's maximum performance.
- Changing flags is at your own risk.

**Liquid glass on Roblox's white pages.** On the Looks tab: the home page and the other white pages become coloured glass, through vkBasalt. The layer looks for a page of pure white first, so a game goes out with every pixel as it was. It needs Roblox in its light colours.
The switch is stored with flatpak (`flatpak override --user`), so it works however Sober is opened, and turning it off takes it out again. The app reads vkBasalt's log and says whether Roblox really drew with it.

**Measured ping.** Roblox's game servers (`128.116.x.33`) do not answer a ping, but machine number 3 of the same network does, in the same building, so that one is measured instead of guessing. The networks of each city come from [roblox-server-locations](https://github.com/Maneetbal/roblox-server-locations). Servers rented from Amazon are judged by opening a connection to Amazon's own address in that city. Only cities with neither are still worked out from the route. The Best server tab shows the six nearest cities live.

**Flag market.** Sets other people publish on GitHub, or any GitHub link with flags, are fetched, checked against Roblox's allowlist, and flags that no longer work are replaced by what does the same job where that exists.

**Ping.** Every server address near you is measured side by side, twelve packets each, in about a second. A steady server wins over a jumpy one. For a server that does not answer, the way to it is timed router by router, without root.

**Other launchers that were studied for ideas:** Froststrap (MPL-2.0), FastStrap (all rights reserved), FNStrap and ApplejuiceCLI (GPL-3.0). No code or pictures of theirs are in this app.

**About the reference project.** [4anti/Roblox-Fastflag-Manager](https://github.com/4anti/Roblox-Fastflag-Manager) (PolyForm Noncommercial 1.0.0) was studied for its features. It is Windows-only and also applies flags by writing into the memory of the running Roblox process. None of its code, data or images are used here. Memory writing, "undetectable" mode and in-game hotkeys were left out on purpose: they get around Roblox's allowlist and can get an account banned.

## Safety

- Runs without root. Only three places, *Clean system files*, the background service switches and *Login screen*, ask for your password, in the system's own window or, when nothing on your desktop can show one, through `sudo` in a terminal. The app never sees it. When something needs installing, it shows you the command.
- Works on your user's settings only. Files are replaced in one step, so a crash cannot leave half a file.
- No telemetry. It goes online for updates (can be turned off), the weather of a city you save (open-meteo.com), the allowlist button, Roblox's public server list, rovalra.com (gets the map's number and server numbers), Roblox's search, shop and picture services when you use them, and ipinfo.io (your rough place) when the finder runs, and lrclib.net with the name of the playing song when *Words of the song* is on.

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

**التثبيت على Kali وLinux Mint 22 أو أحدث بأمر واحد:** `curl -fsSL https://raw.githubusercontent.com/aboodzallal8-stack/KALI-GLASS/main/get.sh | bash`

**أو يدويًا:** فك ضغط الملف، افتح الطرفية داخل المجلد، ثم نفّذ `./install.sh` (لحسابك فقط وبدون صلاحيات الجذر)، أو على Kali `sudo apt install ./KALI_GLASS.deb`. بعدها افتح KALI GLASS من قائمة التطبيقات.

**اللغة:** يتبع التطبيق لغة النظام، ويمكن تغييرها من الإعدادات.

**الضبابية الحقيقية في XFCE:** نفّذ `sudo apt install picom` ثم فعّلها من صفحة المؤثرات.

**الرجوع:** يحفظ التطبيق نسخة قبل كل تغيير كبير. افتح النسخ الاحتياطي ثم اختر استعادة.

**إعدادات روبلوكس:** يعمل عبر Sober. روبلوكس لا يقبل منذ سبتمبر 2025 إلا الإعدادات الموجودة في قائمته، والتطبيق يوضح لك أيها يُتجاهل.

**الواجهة الزجاجية:** افتح صفحتها وشغّلها. يصير شريطك العلوي زجاجًا، ومعه شريط تطبيقات وبطاقات للموسيقى والطقس. إيقافها يعيد شريطك كما كان.

**شاشة الدخول:** من صفحتها اضغط «استخدمها على جهازي»، والزر الآخر يعيد القديمة.

**أفضل سيرفر:** من صفحة روبلوكس. يقيس بنقك الحقيقي بعد الدخول، وإذا كان عالياً يجرب غيره ويبقيك في الأفضل.

**التحديث:** يحدّث التطبيق نفسه من GitHub بدون كلمة مرور، ويعمل الإصدار الجديد عند التشغيل التالي.

**الإزالة:** أوقف الواجهة الزجاجية أولًا، ثم نفّذ `./uninstall.sh`، أو `sudo apt remove kali-glass`.

</div>

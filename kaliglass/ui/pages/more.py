"""Glass shell, screen modes and cleaning."""
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import QCheckBox, QDialog, QGridLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from ...core import clean, display, live, login, roblox, shellctl
from ...core.perf import human
from ..glass import line, Combo, Glass, Page, SliderRow, Spin, State, Toggle, button, column, confirm, empty, label, later, row
from ..i18n import lang, t
from .look import screen_size


class ShellPage(Page):
    title, lead = "Glass shell", "Liquid glass on the desktop itself: your top panel, a dock, and cards for music and weather."

    def build(self):
        self.o = shellctl.options()
        top = Glass(gap=10)
        self.on = Toggle(False)
        self.on.clicked.connect(self.switch)
        self.state = State("info", "", wrap=True)
        self.login = Toggle(False)
        self.login.clicked.connect(self.autostart)
        top.add(line(t("Turn on the glass shell"), self.on, t("Open windows, the clock and the load graph leave the panel, because the dock, the island and the computer card show them. Turning this off puts your panel back exactly as it was.")), self.state,
                line(t("Start when I log in"), self.login))
        self.body.addWidget(top)
        parts = Glass(gap=10)
        parts.add(label(t("Parts"), "head"))
        self.parts = {}
        for k, name, about in (("panel", "Glass top panel", "Splits your panel into floating pieces of glass."),
                               ("island", "Glass island", "In the middle of the top edge: time, date, weather, the song, and your Roblox ping. Click it for the quick panel, click the song to pause it, turn the mouse wheel on it for the volume."),
                               ("dock", "Dock", "Your apps along the bottom. Right-click an app to keep or remove it."),
                               ("tuck", "Hide the dock in apps", "It slides away while an app is in front. Touch the bottom edge of the screen with the mouse to bring it back."),
                               ("pad", "All apps", "The first icon of the dock opens every app on one sheet of glass, with a search field."),
                               ("media", "Music card", "Shows what is playing in your browser or music app."),
                               ("lyrics", "Words of the song", "Shows the words in time with the music. The song's name goes to lrclib.net, a free library, to find them."),
                               ("weather", "Clock and weather card", "Appears once you save your city below. Drag the cards anywhere you like."),
                               ("vitals", "Computer card", "Processor, graphics card and memory, with their heat."),
                               ("earth", "Earth card", "The Earth with the Roblox server you are on, or the nearest one, and your ping to it."),
                               ("quick", "Quick panel", "Super + Space: search programs, Roblox maps and settings, do sums, change the volume, night colours, quiet time, lock.")):
            self.parts[k] = w = Toggle(self.o[k])
            w.clicked.connect(lambda on, k=k: self.part(k, on))
            parts.add(line(t(name), w, t(about)))
        self.body.addWidget(parts)
        every = Glass(gap=10)
        self.every = Toggle(self.ctx.settings["glass_all"])
        self.every.clicked.connect(self.everything)
        every.add(line(t("Everything I open is glass"), self.every, t("Every program turns see-through, with blur behind it and round corners. Games, films and pictures stay solid. The amount is under Effects.")))
        self.body.addWidget(every)
        look = Glass(gap=10)
        self.tint = SliderRow(0, 80, self.o["tint"], "%")
        self.tint.settled.connect(lambda v: shellctl.save(tint=v))
        self.frost = SliderRow(0, 4, self.o["frost"])
        self.frost.settled.connect(lambda v: shellctl.save(frost=v))
        look.add(label(t("Glass"), "head"), line(t("Tint"), self.tint, t("0 is perfectly clear.")), line(t("Frost"), self.frost, t("How much the glass blurs what is behind it.")))
        self.body.addWidget(look)
        city = Glass(gap=10)
        self.city = QLineEdit(self.o["city"])
        self.city.setMaxLength(60)
        self.city.setPlaceholderText(t("Your city"))
        self.city.setAccessibleName(t("Your city"))
        self.city.returnPressed.connect(self.find)
        self.find_b = button(t("Save city"), self.find, "check")
        city.add(label(t("Weather"), "head"), label(t("The city name goes to open-meteo.com, a free weather service. Nothing is sent until you save a city."), "sub"), row(self.city, self.find_b))
        self.body.addWidget(city)
        self.body.addStretch(1)

    def entered(self):
        on, why = bool(shellctl.processes()), shellctl.problem(self.ctx.backend)
        self.on.setChecked(on)
        self.on.setEnabled(on or not why)
        self.login.setChecked(shellctl.autostart_file().exists())
        self.login.setEnabled(not why or self.login.isChecked())
        self.state.put("yes" if on else "warn" if why else "info", t("The glass shell is on.") if on else t(why) if why else t("The glass shell is off."))

    def everything(self, on):
        self.every.setEnabled(False)
        self.ctx.glass_all(on, lambda: (self.every.setEnabled(True), self.every.setChecked(self.ctx.settings["glass_all"])))

    def switch(self, on):
        self.ctx.safeguard()
        self.on.setEnabled(False)
        self.state.put("info", t("One moment"))

        def go():
            r = shellctl.start(self.ctx.backend) if on else shellctl.stop()
            if r[0]:
                shellctl.set_autostart(on)
            return r
        later(self, go, self.after)

    def after(self, r, err):
        ok, why = r if r else (False, str(err))
        if not ok:
            self.ctx.toast(t(why), "no")
        self.entered()

    def part(self, k, on):
        if k == "panel":
            self.ctx.safeguard()
        later(self, lambda: shellctl.set_part(k, on), self.after)

    def autostart(self, on):
        self.ctx.attempt(lambda: shellctl.set_autostart(on))
        self.entered()

    def find(self):
        name = self.city.text().strip()
        if not name:
            shellctl.save(city="", lat=0.0, lon=0.0)
            return self.ctx.toast(t("Weather is off"))
        self.find_b.setEnabled(False)

        def done(c, err):
            self.find_b.setEnabled(True)
            if err:
                return self.ctx.toast(t("The city could not be looked up: {}", t(str(err))), "no")
            shellctl.save(**c)
            self.city.setText(c["city"])
            self.ctx.toast(t("Weather for {} is on its card", c["city"]))
        later(self, lambda: live.find_city(name, lang()), done)


class LoginPage(Page):
    title, lead = "Login screen", "The first thing you see when the computer starts, in glass and in both languages."

    def build(self):
        g = Glass(gap=12)
        self.pic = QLabel()
        self.pic.setAlignment(Qt.AlignCenter)
        self.pic.setMinimumHeight(330)
        self.state = State("info", "", wrap=True)
        self.back = button(t("Put the old one back"), lambda: self.go(False), "refresh")
        self.use = button(t("Use on my computer"), lambda: self.go(True), "check", "main")
        g.add(self.pic, self.state, row(None, self.back, self.use))
        self.body.addWidget(g)
        self.body.addWidget(label(t("It uses the theme chosen under Themes. Your password is asked for once, because the login screen belongs to the whole computer. The old settings are kept beside the new ones. You see it the next time you log out or start the computer."), "sub"))
        self.body.addStretch(1)
        self.ctx.themeChanged.connect(self.draw)

    def entered(self):
        why, on = login.problem(), login.installed()
        self.state.put("warn" if why else "yes" if on else "info", t(why) if why else t("The glass login screen is in use.") if on else t("Your own login screen is in use."))
        self.use.setEnabled(not why)
        self.back.setVisible(on)
        self.draw()

    def draw(self):
        if self.isVisible() or self.pic.pixmap().isNull():
            r = self.devicePixelRatioF()
            pm = QPixmap.fromImage(login.preview(self.ctx.theme_raw, 1920, 1080).scaledToHeight(int(330 * r), Qt.SmoothTransformation))
            pm.setDevicePixelRatio(r)
            self.pic.setPixmap(pm)

    def go(self, on):
        self.use.setEnabled(False)
        th, (w, h) = self.ctx.theme_raw, screen_size()

        def done(r, err):
            ok, why = r if r else (False, str(err))
            self.ctx.toast((t("Done. Log out to see it.") if on else t("The old login screen is back")) if ok else t("Nothing was changed: {}", t(why)), "yes" if ok else "no")
            self.entered()
        later(self, (lambda: login.install(th, w, h)) if on else login.remove, done)


class DisplayPage(Page):
    title, lead = "Screen", "The sizes and refresh rates your monitor really offers."
    WAIT = 15
    CABLE = "For 240 Hz use the DisplayPort cable straight to the NVIDIA card, turn on 240 Hz or overclock in the monitor's own menu, then press the refresh button here."
    nvidia = False

    def build(self):
        self.top.addWidget(button("", self.entered, "refresh", "icon", t("Check again")))
        self.list = column(gap=14)
        self.body.addLayout(self.list)
        self.body.addStretch(1)

    def entered(self):
        later(self, lambda: (*display.screens(), bool(roblox.nvidia_driver())), self.fill)

    def fill(self, r, err):
        found, why, self.nvidia = r if r else ([], str(err), False)
        empty(self.list)
        if not found:
            self.list.addWidget(Glass().add(State("warn", t(why), wrap=True)))
        for s in found:
            self.list.addWidget(self.card(s))

    def card(self, s):
        g, cur, fake = Glass(gap=12), s["current"], display.fake_size(s)
        now = t("Running now: {} at {} Hz", f"{(fake or cur)[0]} × {(fake or cur)[1]}", f"{cur[2]:.2f}") if cur else t("This screen is off")
        top = max(m[2] for m in s["modes"])
        title = f"{s['monitor']}  \u200e({s['name']})" if s["monitor"] else s["name"]
        g.add(label(title + ("  " + t("(main screen)") if s["primary"] else ""), "head"), State("yes" if cur else "warn", now),
              label(t("Highest rate your monitor offers on this cable: {} Hz", f"{top:.0f}"), "sub"))
        if s["claims"] > top + 5:
            g.add(State("warn", t("This monitor says it can do {} Hz, but not over this cable or port.", s["claims"]) + " " + t(self.CABLE), wrap=True))
        elif top < 239:
            g.add(State("info", (t("It is connected by HDMI.") + " " if s["name"].startswith("HDMI") else "") + t(self.CABLE), wrap=True))
        sizes = sorted({m[:2] for m in s["modes"]}, key=lambda m: (-m[0] * m[1], -m[0]))
        size, rate = Combo([(z, f"\u200e{z[0]} × {z[1]}") for z in sizes], cur[:2] if cur else sizes[0]), Combo()

        def rates():
            ms = sorted((m for m in s["modes"] if m[:2] == size.currentData()), key=lambda m: -m[2])
            rate.fill([(m, f"\u200e{m[2]:.2f} Hz") for m in ms], cur if cur in ms else ms[0])
        size.currentIndexChanged.connect(lambda *_: rates())
        rates()
        ap = button(t("Apply"), lambda: self.apply(s, rate.currentData()), "check", "main")
        g.add(line(t("Resolution"), size), line(t("Refresh rate"), rate), row(None, ap))
        full = max(s["modes"], key=lambda m: (m[2] > top - 5, m[0] * m[1], m[2]))         # the biggest picture at the highest rate
        any_ = Combo([(z, f"\u200e{z[0]} × {z[1]}") for z in display.SIZES if z != full[:2]], fake or (1280, 960))
        go = button(t("Use it"), lambda: self.apply(s, full, size=any_.currentData()), "check", "main")
        both = QWidget()
        both.setLayout(row(any_, go))
        g.add(line(t("Any size at {} Hz", f"{full[2]:.0f}"), both, t("Your monitor keeps running {} at {} Hz, and the graphics card stretches the size you pick over it. Games see only your size. This is how Windows keeps 240 Hz at every resolution.", f"{full[0]} × {full[1]}", f"{full[2]:.0f}")))
        if self.nvidia:
            g.add(label(t("NVIDIA's driver runs only the rates in this list, because the monitor announces them itself. A rate that is not here cannot be forced."), "sub"))
            return g
        want = Spin(50, 500, 240)
        want.setSuffix(" Hz")
        want.setFixedWidth(100)
        r = row(want, button(t("Try it"), lambda: self.custom(s, size.currentData(), want.value())))
        help_ = t("Asks the driver for a rate the monitor did not list.")
        x = row(column(label(t("Another rate")), label(help_, "sub")), r, gap=16)
        x.setStretch(0, 1)
        want.setAccessibleName(t("Another rate"))
        g.add(x)
        return g

    def apply(self, s, mode, custom=False, size=None):
        fake = display.fake_size(s)
        if not mode or mode == s["current"] and size == fake:
            return self.ctx.toast(t("This mode is already running"), "info")
        painted = display.painter_running()
        ok, why = display.apply(s["name"], mode, size)
        if not ok:
            if custom:
                display.drop_custom(s["name"], mode)
            return self.ctx.toast(t("The screen did not accept this mode: {}", why), "no")
        if self.keep():
            display.keep_fake(s["name"], mode, size) if size else display.forget_fake()
            ok, why = display.remember(s["name"], mode, s["rect"], s["primary"]) if self.ctx.backend.id == "xfce" and not custom else (True, "")
            self.ctx.toast((f"\u200e{size[0]} × {size[1]}  " if size else "") + t("{} Hz is on", f"{mode[2]:.2f}") if ok else t("The mode is on, but XFCE did not save it: {}", why), "yes" if ok else "warn")
        else:
            if s["current"]:
                display.apply(s["name"], s["current"], fake)
            if custom:
                display.drop_custom(s["name"], mode)
            self.ctx.toast(t("The old mode is back"), "info")
        if painted:
            later(self.ctx, display.mend_desktop, lambda *_: None)
        self.entered()

    def keep(self):
        """True only when the user can see the screen and says so in time."""
        d = QDialog(self.window())
        d.setWindowTitle(t("Keep this mode?"))
        v = QVBoxLayout(d)
        v.setContentsMargins(26, 22, 26, 22)
        v.setSpacing(14)
        left = [self.WAIT]
        msg = label("", "sub")
        v.addWidget(label(t("Keep this mode?"), "head"))
        v.addWidget(msg)
        v.addLayout(row(None, button(t("Go back"), d.reject), button(t("Keep"), d.accept, "check", "main")))

        def tick():
            msg.setText(t("If you do nothing, the old mode returns in {} seconds.", left[0]))
            if left[0] <= 0:
                d.reject()
            left[0] -= 1
        tick()
        timer = QTimer(d, interval=1000, timeout=tick)
        timer.start()
        return bool(d.exec())

    def custom(self, s, size, hz):
        near = next((m for m in s["modes"] if m[:2] == size and abs(m[2] - hz) < 1.5), None)
        if near:
            return self.apply(s, near)
        mode, why = display.try_custom(s["name"], *size, hz)
        if not mode:
            return self.ctx.toast(why, "no")
        self.apply(s, mode, custom=True)


class CleanPage(Page):
    title, lead = "Cleaner", "Frees space by deleting only files that programs can make again."

    def build(self):
        self.box = Glass(gap=8)
        self.grid = QGridLayout()
        self.grid.setVerticalSpacing(12)
        self.grid.setHorizontalSpacing(14)
        self.sum = label("", "big")
        self.go = button(t("Clean"), self.sweep, "clean", "main")
        self.box.add(row(column(label(t("Your files"), "head"), self.sum), None, button(t("Check again"), self.entered, "refresh"), self.go), self.grid)
        self.body.addWidget(self.box)
        sysb = Glass(gap=10)
        self.sys_text = label("", "sub")
        self.sys_b = button(t("Clean system files"), self.system, "clean")
        r = row(column(label(t("System files"), "head"), self.sys_text), self.sys_b, gap=16)
        r.setStretch(0, 1)
        sysb.add(r)
        self.body.addWidget(sysb)
        self.body.addStretch(1)
        self.ticks, self.items = {}, []
        self.go.setEnabled(False)

    def entered(self):
        self.sum.setText(t("Checking"))
        later(self, lambda: (clean.scan(), clean.system_size()), self.fill)

    def fill(self, r, err):
        if err:
            return self.sum.setText(str(err))
        self.items, (pk, journal) = r
        was = {k: c.isChecked() for k, c in self.ticks.items()}
        empty(self.grid)
        self.ticks = {}
        for n, i in enumerate(self.items):
            c = QCheckBox()
            c.setAccessibleName(t(i["name"]))
            c.setChecked(was.get(i["id"], i["on"]))
            c.setEnabled(i["size"] > 0)
            c.toggled.connect(self.total)
            self.ticks[i["id"]] = c
            self.grid.addWidget(c, n, 0)
            self.grid.addLayout(column(label(t(i["name"]), "name"), label(t(i["about"]), "sub")), n, 1)
            self.grid.addWidget(label("\u200e" + human(i["size"])), n, 2)
        self.grid.setColumnStretch(1, 1)
        self.sys_text.setText(t("Downloaded packages: {}. System journal: {}. Your password is asked for.", "\u200e" + human(pk), "\u200e" + human(journal)))
        self.total()

    def chosen(self):
        return [i for i in self.items if self.ticks[i["id"]].isChecked() and i["size"]]

    def total(self, *_):
        n = sum(i["size"] for i in self.chosen())
        self.sum.setText("\u200e" + human(n))
        self.go.setEnabled(n > 0)

    def sweep(self):
        pick = self.chosen()
        if not confirm(self, t("Delete these files?"), ", ".join(t(i["name"]) for i in pick) + "\n" + t("This cannot be undone."), t("Clean"), True):
            return
        self.go.setEnabled(False)

        def done(r, err):
            freed, failed = r or (0, 0)
            self.ctx.toast(str(err) if err else t("Freed {}", "\u200e" + human(freed)) + (". " + t("Files in use were left: {}", failed) if failed else ""), "no" if err else "yes")
            self.entered()
        later(self, lambda: clean.sweep([i["id"] for i in pick]), done)

    def system(self):
        self.sys_b.setEnabled(False)

        def done(r, err):
            self.sys_b.setEnabled(True)
            ok, why = r if r else (False, str(err))
            self.ctx.toast(t("System files cleaned") if ok else t("Nothing was changed: {}", why), "yes" if ok else "no")
            self.entered()
        later(self, clean.sweep_system, done)


"""Dashboard, desktop settings pages, effects, performance and compatibility."""
import os
import platform

import PySide6
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import QAbstractItemView, QFontComboBox, QGridLayout, QHeaderView, QTableWidget, QTableWidgetItem, QWidget, QHBoxLayout

from ... import __version__
from ...core import effects, fastflags, perf, roblox, services, shader, util
from ...core.desktop import session_type
from ..glass import (Combo, Glass, Meter, Page, Preview, SliderRow, Spin, State, Toggle, Trace, _Arrow, _QuietWheel, button, column, confirm, empty,
                     label, later, row)
from ..i18n import lang, t


def duration(s):
    d, h, m = int(s // 86400), int(s % 86400 // 3600), int(s % 3600 // 60)
    return t("{}d {}h {}m", d, h, m) if d else t("{}h {}m", h, m)


class DashboardPage(Page):
    title, lead = "Dashboard", "Live readings from this computer."

    def build(self):
        self.info = perf.machine()
        self.sampler, self.busy = None, False
        meters = Glass(gap=14)
        self.m, self.note = {}, {}
        cells = []
        for key, name in (("cpu", "Processor"), ("mem", "Memory"), ("gpu", "Graphics"), ("disk", "Home disk")):
            self.m[key], self.note[key] = Meter(t(name)), label("", "sub")
            c = column(self.m[key], label(t(name), "name"), self.note[key], gap=3)
            for w in (self.m[key], self.note[key]):
                c.setAlignment(w, Qt.AlignHCenter)
            c.itemAt(1).widget().setAlignment(Qt.AlignCenter)
            self.note[key].setAlignment(Qt.AlignHCenter | Qt.AlignTop)
            self.note[key].setMinimumHeight(34)
            self.note[key].setMinimumWidth(130)
            cells.append(c)
        meters.add(row(*cells, gap=10))
        look = Glass()
        self.view = Preview(self.ctx.theme, 120)
        self.look_name = label("", "head")
        look.add(self.view, self.look_name, row(button(t("Change theme"), lambda: self.ctx.window.open("themes"), "themes"),
                                                button(t("Back up now"), self.backup, "backup"), None))
        look.setMinimumWidth(350)
        h = row(meters, look, gap=14)
        h.setStretch(0, 5)
        h.setStretch(1, 2)
        self.stacks.append((h, 960))
        self.body.addLayout(h)
        self.tr, self.now = {}, {}
        traces = []
        for key, name, fmt, top in (("cpu", "Processor", lambda v: f"{v:.0f}%", 100), ("mem", "Memory", lambda v: f"{v:.0f}%", 100),
                                    ("down", "Download", lambda v: perf.human(v, "/s"), None), ("up", "Upload", lambda v: perf.human(v, "/s"), None)):
            self.tr[key], self.now[key] = Trace(fmt, top), label("–", "big")
            traces.append(Glass(pad=14, gap=4).add(row(label(t(name), "name"), None, self.now[key]), self.tr[key]))
            self.tr[key].setAccessibleName(t(name))
        g = QGridLayout()
        g.setSpacing(14)
        for i, w in enumerate(traces):
            g.addWidget(w, i // 2, i % 2)
        self.body.addLayout(g)
        facts = Glass()
        fg = QGridLayout()
        fg.setHorizontalSpacing(26)
        fg.setVerticalSpacing(8)
        self.up = label("")
        i, be = self.info, self.ctx.backend
        items = ((t("Computer"), label(i["host"])), (t("System"), label(i["os"])), (t("Kernel"), label(i["kernel"])),
                 (t("Processor"), label(i["cpu"])), (t("Desktop"), label(f"{t(be.name)}, {session_type()}")), (t("Running for"), self.up))
        for n, (k, w) in enumerate(items):
            fg.addWidget(label(k, "sub"), n // 3 * 2, n % 3)
            fg.addWidget(w, n // 3 * 2 + 1, n % 3)
        facts.add(fg)
        self.body.addWidget(facts)
        self.body.addStretch(1)
        self.timer = QTimer(self, timeout=self.tick)
        self.ctx.themeChanged.connect(self.show_look)
        self.show_look()

    def show_look(self):
        self.view.show_theme(self.ctx.theme)
        self.look_name.setText(self.ctx.theme.label(lang()))

    def entered(self):
        self.timer.start(self.ctx.settings["refresh_ms"])
        self.tick()

    def left(self):
        self.timer.stop()

    def tick(self):
        if self.busy:
            return
        self.busy = True
        if not self.sampler:
            self.sampler = perf.Sampler()
        later(self, self.sampler.sample, self.show_sample)

    def show_sample(self, s, err):
        self.busy = False
        if err:
            return
        gb = lambda b: f"{b / 2**30:.1f}"
        self.m["cpu"].put(s["cpu"])
        self.note["cpu"].setText(t("Threads: {}", s["cores"]) + (f"\n{s['temp']:.0f} °C" if s["temp"] else ""))
        self.m["mem"].put(s["mem"].percent)
        self.note["mem"].setText(t("{} of {} GB", gb(s["mem"].total - s["mem"].available), gb(s["mem"].total)))
        g = s["gpu"]
        self.m["gpu"].put(g["load"] if g else None)
        self.note["gpu"].setText(f"{g['name'].replace('NVIDIA ', '')}" + (f"\n{g['temp']:.0f} °C" if g["temp"] is not None else "") if g else t("No reading from this graphics driver"))
        self.m["disk"].put(s["disk"].percent)
        self.note["disk"].setText(t("{} GB free", gb(s["disk"].free)))
        for k, v in (("cpu", s["cpu"]), ("mem", s["mem"].percent), ("down", s["down"]), ("up", s["up"])):
            self.tr[k].push(v)
            self.now[k].setText("–" if v is None else self.tr[k].fmt(v))
        self.up.setText(duration(s["uptime"]))

    def backup(self):
        self.ctx.backup_now()


class FontPick(_QuietWheel, _Arrow, QFontComboBox):
    pass


class SettingRow(QWidget):
    """One desktop setting. Writes through the backend and falls back to the real value if that fails."""

    def __init__(self, ctx, s):
        super().__init__()
        self.ctx, self.s = ctx, s
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 3, 0, 3)
        words = [label(t(s.label))] + ([label(t(s.help), "sub")] if s.help else [])
        h.addLayout(column(*words), 1)
        name = t(s.label)
        if s.kind == "bool":
            self.w = Toggle(False, name)
            self.w.clicked.connect(lambda on: self.save(on != s.invert))
        elif s.kind == "int":
            self.w = SliderRow(s.lo, s.hi, s.default, s.unit, name=name)
            self.w.settled.connect(self.save)
        elif s.kind == "choice":
            self.w = Combo()
            self.w.setAccessibleName(name)
            self.w.setMinimumWidth(230)
            self.w.activated.connect(lambda *_: self.save(self.w.currentData()))
        else:
            self.w = QWidget()
            f = QHBoxLayout(self.w)
            f.setContentsMargins(0, 0, 0, 0)
            self.fam, self.size = FontPick(), Spin(6, 32, 10)
            self.fam.setEditable(False)
            self.fam.setFixedWidth(200)
            self.size.setFixedWidth(60)
            self.fam.setAccessibleName(name)
            self.size.setAccessibleName(t("Size"))
            f.addWidget(self.fam)
            f.addWidget(self.size)
            self.fam.activated.connect(lambda *_: self.save_font())
            self.size.valueChanged.connect(lambda *_: self.save_font())
        h.addWidget(self.w)
        self.show_value()

    STYLES = {"thin", "light", "regular", "medium", "semi-bold", "semibold", "bold", "extra-bold", "heavy", "black", "italic", "oblique", "condensed"}

    def split_font(self, text):
        words = text.split()
        size = 10
        if words and words[-1].replace(".", "", 1).isdigit():
            size = int(float(words.pop()))
        style = []
        while len(words) > 1 and words[-1].lower() in self.STYLES:
            style.insert(0, words.pop())
        return " ".join(words), style, size

    def save_font(self):
        _, style, _ = self.split_font(self.raw or self.s.default)
        self.save(" ".join([self.fam.currentFont().family(), *style, str(self.size.value())]))

    def show_value(self):
        s, v = self.s, self.ctx.backend.get(self.s.key)
        self.raw = v
        v = s.default if v is None else v
        if s.kind == "bool":
            self.w.setChecked(bool(v) != s.invert)
        elif s.kind == "int":
            self.w.put(s.default if v < s.lo and s.default else v)     # XFCE stores 0 or -1 for "automatic"
        elif s.kind == "choice":
            opts = [(a, t(b)) for a, b in s.options()]
            if v is not None and v not in dict(opts):
                opts.append((v, t("{} (current)", v) if v else t("Default")))
            self.w.fill(opts, v)
        else:
            fam, _, size = self.split_font(v)
            for w in (self.fam, self.size):
                w.blockSignals(True)
            self.fam.setCurrentFont(QFont(fam))
            self.size.setValue(size)
            for w in (self.fam, self.size):
                w.blockSignals(False)

    def save(self, value):
        if value == self.raw:
            return
        self.ctx.safeguard()
        ok, why = self.ctx.backend.set(self.s.key, value)
        if not ok:
            self.ctx.toast(t("{}: not changed. {}", t(self.s.label), t(why)), "no")
        self.show_value()


class SettingsPage(Page):
    """Any section of the backend's settings, grouped in two columns of cards."""
    section = ""

    def build(self):
        self.rows, be = {}, self.ctx.backend
        self.extra()
        groups = {}
        for s in be.settings:
            if s.section == self.section:
                groups.setdefault(s.group, []).append(s)
        for g, items in groups.items():
            card = Glass(gap=4)
            card.add(label(t(g), "head"))
            for s in items:
                self.rows[s.key] = r = SettingRow(self.ctx, s)
                card.add(r)
            self.body.addWidget(card)
        if not groups:
            self.body.addWidget(Glass().add(State("warn", t(be.why_not()), wrap=True)))
        self.body.addStretch(1)

    def extra(self):
        pass

    def entered(self):
        """Show what is really set; another program may have changed it."""
        self.ctx.backend.refresh()
        for r in self.rows.values():
            r.show_value()


class DesktopPage(SettingsPage):
    title, lead, section = "Desktop", "Changes happen right away. The first one of each session is backed up for you.", "desktop"


class WindowsPage(SettingsPage):
    title, lead, section = "Window Manager", "Title bars, focus, snapping and workspaces.", "windows"


class EffectsPage(SettingsPage):
    title, lead, section = "Effects Center", "Transparency, blur, shadows and motion.", "effects"

    def extra(self):
        be = self.ctx.backend
        if be.id == "kde":
            return
        card = Glass(gap=8)
        self.on = Toggle(False, t("Real background blur"))
        self.on.clicked.connect(self.switch)
        head = row(column(label(t("Real background blur"), "head"), label(t("Runs picom, a compositor that blurs whatever is behind see-through windows and rounds their corners."), "sub")), self.on)
        head.setStretch(0, 1)
        self.state = State("info", "", wrap=True)
        self.copy = button(t("Copy install command"), lambda: self.ctx.copy("sudo apt install picom"), "copy")
        card.add(head, self.state, row(self.copy, None))
        self.sl = {}
        vals = effects.clean(self.ctx.settings["picom"])
        for k, name, unit in (("blur", "Blur strength", ""), ("radius", "Round window corners", "px"), ("active", "The window you use", "%"), ("inactive", "Unfocused windows", "%"), ("shadow", "Shadow strength", "%")):
            self.sl[k] = s = SliderRow(*effects.LIMITS[k], vals[k], unit, name=t(name))
            s.settled.connect(lambda *_: self.save())
            r = row(label(t(name)), s)
            r.setStretch(0, 1)
            card.add(r)
        self.auto = Toggle(False, t("Start when I log in"))
        self.auto.clicked.connect(self.autostart)
        r = row(label(t("Start when I log in")), self.auto)
        r.setStretch(0, 1)
        card.add(r)
        self.body.addWidget(card)

    def entered(self):
        super().entered()
        if self.ctx.backend.id != "kde":
            self.show_state()

    def show_state(self):
        why, on = effects.problem(self.ctx.backend), bool(effects.ours())
        self.on.setChecked(on)
        self.on.setEnabled(not why or on)
        self.auto.setChecked(effects.autostart_file().exists())
        self.auto.setEnabled(not why or self.auto.isChecked())
        for s in self.sl.values():
            s.setEnabled(not why)
        self.copy.setVisible(why == "picom is not installed.")
        self.state.put("yes" if on else "warn" if why else "info", t(why) if why else t("Blur is on.") if on else t("Blur is off."))

    def save(self):
        self.ctx.settings.put("picom", {k: s.value() for k, s in self.sl.items()})
        if effects.ours():
            self.run_picom()

    def switch(self, on):
        self.ctx.safeguard()
        if on:
            self.ctx.settings.put("picom", {k: s.value() for k, s in self.sl.items()})
            self.run_picom()
        else:
            self.on.setEnabled(False)
            later(self, lambda: effects.stop(self.ctx.backend), self.after)

    def run_picom(self):
        self.on.setEnabled(False)
        later(self, lambda: effects.start(self.ctx.backend, self.ctx.settings["picom"]), self.after)

    def after(self, r, err):
        ok, why = r if r else (False, str(err))
        if not ok:
            self.ctx.toast(t("Blur: {}", t(why)), "no")
        self.entered()

    def autostart(self, on):
        if on and not effects.config_file().exists():
            effects.write_atomic(effects.config_file(), effects.make_config(self.ctx.settings["picom"]))
        self.ctx.attempt(lambda: effects.set_autostart(on))
        self.show_state()


class PerformancePage(Page):
    title, lead = "Performance Center", "See what is using this computer and choose what starts with it."
    POWER = {"performance": "Performance", "balanced": "Balanced", "power-saver": "Power saver"}

    def build(self):
        self.busy = False
        p = Glass()
        self.power, self.power_state = Combo(), State("info", "", wrap=True)
        self.power.setAccessibleName(t("Power profile"))
        self.power.activated.connect(self.set_power)
        gov = perf.governor()
        r = row(column(label(t("Power profile"), "head"), label(t("Processor governor: {}", gov) if gov else t("This computer does not report a processor governor."), "sub")), self.power)
        r.setStretch(0, 1)
        p.add(r, self.power_state)
        self.body.addWidget(p)
        procs = Glass()
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels([t("Program"), t("Processor"), t("Memory"), "PID"])
        self.table.verticalHeader().hide()
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.setMinimumHeight(330)
        self.table.setAccessibleName(t("Running programs"))
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.Stretch)
        hh.setHighlightSections(False)
        hh.setFixedHeight(32)
        self.table.itemSelectionChanged.connect(self.picked)
        self.end = button(t("Close program"), self.finish, "close")
        self.end.setEnabled(False)
        procs.add(row(label(t("Running programs"), "head"), None, self.end), self.table)
        self.body.addWidget(procs)
        self.svc = Glass(gap=6)
        self.body.addWidget(self.svc)
        self.start = Glass(gap=4)
        self.body.addWidget(self.start)
        self.body.addStretch(1)
        self.timer = QTimer(self, timeout=self.tick)
        self.rows, self.sel = [], None

    def entered(self):
        self.timer.start(max(2000, self.ctx.settings["refresh_ms"]))
        self.tick()
        self.fill_startup()
        later(self, perf.power, self.show_power)
        self.ask_services()

    def left(self):
        self.timer.stop()

    def show_power(self, r, err):
        cur, names, why = r or (None, [], str(err))
        self.power.fill([(n, t(self.POWER.get(n, n))) for n in names], cur)
        self.power.setVisible(bool(names))
        self.power_state.setVisible(not names)
        self.power_state.put("info", t(why))

    def set_power(self, *_):
        ok, why = perf.set_power(self.power.currentData())
        self.ctx.toast(t("Power profile changed") if ok else why, "yes" if ok else "no")
        self.show_power(perf.power(), None)

    def tick(self):
        if not self.busy:
            self.busy = True
            later(self, perf.processes, self.show_procs)

    def show_procs(self, rows, err):
        self.busy = False
        if err:
            return
        keep = self.sel
        self.table.blockSignals(True)
        self.rows = rows
        self.table.setRowCount(len(rows))
        found = False
        for n, r in enumerate(rows):
            for c, text in enumerate((r["name"], f"{r['cpu']:.1f}%", perf.human(r["mem"]), str(r["pid"]))):
                i = QTableWidgetItem("\u200e" + text if c else text)      # keeps "5 MB" in order in Arabic
                if c:
                    i.setTextAlignment(Qt.AlignRight | Qt.AlignVCenter)
                self.table.setItem(n, c, i)
            if keep == (r["pid"], r["started"]):
                self.table.selectRow(n)
                found = True
        if not found:
            self.table.clearSelection()
        self.table.blockSignals(False)
        self.picked()

    def current(self):
        n = self.table.currentRow()
        return self.rows[n] if self.table.selectedItems() and 0 <= n < len(self.rows) else None

    def picked(self):
        r = self.current()
        self.sel = (r["pid"], r["started"]) if r else None
        self.end.setEnabled(bool(r and r["mine"] and r["pid"] != os.getpid()))

    def finish(self):
        r = self.current()
        if r and confirm(self, t("Close {}?", r["name"]), t("The program is asked to close. Work you have not saved in it may be lost."), t("Close program"), True):
            ok, why = perf.end_process(r["pid"], r["started"])
            self.ctx.toast(t("{} was asked to close", r["name"]) if ok else t(why), "yes" if ok else "no")
            self.tick()

    def ask_services(self):
        later(self, lambda: (services.census(), services.listing()), self.show_services)

    def show_services(self, r, err):
        if err:
            return
        (total, kernel, programs), items = r
        empty(self.svc.box)
        easy = [i for i in items if i["safe"] and (i["active"] or i["enabled"])]
        go = button(t("Turn off what I do not need"), lambda: self.lighten(easy), "rocket", "main")
        go.setEnabled(bool(easy))
        head = row(column(label(t("Background services"), "head"),
                          label(t("Processes now: {}. Of these, {} belong to the Linux kernel: they use almost nothing and cannot be closed. The other {} are programs.", total, kernel, programs), "sub")), go)
        head.setStretch(0, 1)
        self.svc.add(head)
        for i in items:
            tg = Toggle(i["active"], t(i["name"]))
            tg.clicked.connect(lambda on, i=i, tg=tg: self.service([i], on, tg))
            use = f"  \u200e({perf.human(i['mem'])})" if i["active"] and i["mem"] else ""
            r = row(column(label(t(i["name"]) + use), label(t("Without it: {}", t(i["loss"])), "sub")), tg)
            r.setStretch(0, 1)
            self.svc.add(r)
        if not items:
            self.svc.add(label(t("No optional services were found on this computer."), "sub"))

    def lighten(self, items):
        names = "\n".join(f"{t(i['name'])}: {t(i['loss'])}" for i in items)
        if confirm(self, t("Turn these off?"), names + "\n\n" + t("You can turn each one on again here. Your password is asked for."), t("Turn off")):
            self.service(items, False)

    def service(self, items, on, tg=None):
        if tg and not on and not confirm(self, t("Turn off {}?", t(items[0]["name"])), t(items[0]["loss"]), t("Turn off")):
            return tg.setChecked(True)

        def done(r, err):
            ok, why = r if r else (False, str(err))
            self.ctx.toast((t("Turned on") if on else t("Turned off")) if ok else t("Nothing was changed: {}", why), "yes" if ok else "no")
            self.ask_services()
        later(self, lambda: services.switch([i["unit"] for i in items], on), done)

    def fill_startup(self):
        empty(self.start.box)
        self.start.add(label(t("Starts when you log in"), "head"), label(t("Turning one off only affects your account and can be undone here."), "sub"))
        apps = perf.startup_apps(self.ctx.backend.id)
        for a in apps:
            tg = Toggle(a["on"], a["name"])
            tg.clicked.connect(lambda on, a=a: self.startup(a, on))
            r = row(column(*[label(x, role) for x, role in ((a["name"], ""), (a["about"], "sub")) if x]), tg)
            r.setStretch(0, 1)
            self.start.add(r)
        if not apps:
            self.start.add(label(t("Nothing is set to start by itself."), "sub"))

    def startup(self, app, on):
        self.ctx.attempt(lambda: perf.set_startup(app, on))
        self.fill_startup()


class CompatPage(Page):
    title, lead = "Compatibility", "What works on this computer, checked just now."

    def build(self):
        self.all_b = button(t("Install everything missing"), lambda: self.install([i[3] for i in self.items if i[3] and not i[3].startswith("curl")]), "import", "main")
        self.all_b.hide()
        self.top.addWidget(self.all_b)
        self.top.addWidget(button(t("Copy report"), self.report, "copy"))
        self.card = Glass(gap=11)
        self.body.addWidget(self.card)
        self.body.addStretch(1)
        self.items = []

    def entered(self):
        later(self, self.check, self.show_items)

    def check(self):
        be, out = self.ctx.backend, []
        st = session_type()
        out.append((t("Desktop"), "yes" if be.usable else "no", f"{t(be.name)}, {st}" + ("" if be.usable else ". " + t(be.why_not())), ""))
        osid = perf.machine()["id"]
        out.append((t("System"), "yes" if osid in ("kali", "linuxmint") else "partly", perf.machine()["os"] + ("" if osid in ("kali", "linuxmint") else ". " + t("Made for Kali Linux and Linux Mint. Other Debian systems usually work.")), ""))
        out += [(t(f.name), f.state, t(f.why), f.command) for f in be.features()]
        g = perf.Sampler().gpu()
        out.append((t("Graphics readings"), "yes" if g else "no", g["name"] if g else t("Works with NVIDIA (nvidia-smi) and AMD drivers. Neither answered."), ""))
        prof = perf.power()
        out.append((t("Power profiles"), "yes" if prof[1] else "no", t(prof[2]), "" if prof[1] else "sudo apt install power-profiles-daemon"))
        sober = fastflags.SoberTarget().problem()
        missing = "not installed" in sober
        have = lambda p: bool(perf.shutil.which(p))
        if not have("flatpak"):
            out.append(("flatpak", "no", t("Sober comes through flatpak."), "sudo apt install flatpak"))
        out.append((t("Roblox through Sober"), "yes" if not sober else "no" if missing else "partly", t(sober), "flatpak install flathub org.vinegarhq.Sober" if missing else ""))
        if not missing:
            try:
                cmd, why = shader.missing(), ""
            except (OSError, ValueError) as e:
                cmd, why = [], t(str(e))
            out.append((t("Glass and light inside Roblox"), "no" if cmd or why else "yes", why or (t("One free part is missing. Press the button and it is put in place.") if cmd else t("Ready. Switch it on under Roblox, Looks.")), util.shlex.join(cmd)))
            card = roblox.driver_match()
            if card:
                out.append((t("Graphics driver inside Sober"), card[0], t(card[1]), card[2]))
        out.append(("GameMode", "yes" if have("gamemoded") else "no", t("Gives the game more processor time while it runs."), "" if have("gamemoded") else "sudo apt install gamemode"))
        out.append((t("Messages on the desktop"), "yes" if have("notify-send") else "no", t("The server finder talks to you through them."), "" if have("notify-send") else "sudo apt install libnotify-bin"))
        ms = fastflags.Masterstrap().program()
        out.append(("Masterstrap", "yes" if ms else "no", "\u200e" + ms if ms else t("Only needed when you want to open Roblox with it."), "" if ms else fastflags.MASTERSTRAP_GET))
        return out

    def show_items(self, items, err):
        if err:
            return self.ctx.toast(str(err), "no")
        self.items = items
        empty(self.card.box)
        words = {"yes": t("Works"), "partly": t("Partly"), "no": t("Not available")}
        for name, state, why, cmd in items:
            s = State(state, words[state])
            s.setFixedWidth(130)
            texts = [label(name, "name")] + ([label(("\u200f" if lang() == "ar" else "") + why, "sub")] if why else []) + ([label(cmd, "mono", True)] if cmd and "--bundle" not in cmd else [])
            c = column(*texts)
            r = row(s, c, gap=12)
            r.setStretch(1, 1)
            if cmd:
                c.addLayout(row(button(t("Install"), lambda cmd=cmd: self.install([cmd]), "import", "main"), *([] if "--bundle" in cmd else [button(t("Copy command"), lambda cmd=cmd: self.ctx.copy(cmd), "copy")]), None))
            self.card.add(r)
        self.all_b.setVisible(sum(bool(i[3]) and not i[3].startswith("curl") for i in items) > 1)

    def install(self, commands):
        """One after the other; what cannot be installed is named, and the rest goes on."""
        if not confirm(self, t("Install this?"), "\n".join("\u200e" + (c if "--bundle" not in c else t("Glass and light inside Roblox")) for c in commands), t("Install")):
            return
        if commands[0].startswith("curl"):          # another team's installer: in a window where it can be read
            return None if util.in_terminal(commands[0]) else self.ctx.copy(commands[0])
        empty(self.card.box)
        self.all_b.hide()
        self.card.add(State("info", t("Installing. A password window can appear. This can take some minutes."), wrap=True))

        def go():
            bad = []
            for c in sorted(commands, key=lambda c: "apt install flatpak" not in c):          # the others may need it
                ok, why = util.get_part(c)
                if not ok:
                    bad.append(why.strip().splitlines()[-1][:160] if why.strip() else c)
            return bad

        def done(bad, err):
            self.ctx.toast(t("Could not install it: {}", str(err or "; ".join(bad))) if err or bad else t("Installed"), "no" if err or bad else "yes")
            self.entered()
        later(self, go, done)

    def report(self):
        lines = [f"KALI GLASS {__version__}, Python {platform.python_version()}, PySide6 {PySide6.__version__}, Linux {platform.release()}"]
        lines += [f"[{s}] {n}: {w}" for n, s, w, _ in self.items]
        self.ctx.copy("\n".join(lines))

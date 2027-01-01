"""Backup & Restore and the app's own settings."""
import time

from PySide6.QtCore import QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import QCheckBox, QDialog, QFileDialog, QLineEdit, QVBoxLayout

from ... import __version__
from ...core import backup, update
from ...core.util import log_file
from ..glass import (Combo, Glass, Page, SliderRow, State, Toggle, button, column, confirm, empty, label, later, row)
from ..i18n import lang, t


class BackupPage(Page):
    title, lead = "Backup & Restore", "Desktop settings, wallpaper, Roblox flags, your themes and presets. All kept on this computer."

    def build(self):
        self.note = QLineEdit()
        self.note.setMaxLength(80)
        self.note.setPlaceholderText(t("Note, for example: before trying the red theme"))
        self.note.setAccessibleName(t("Note"))
        self.note.returnPressed.connect(self.make)
        self.body.addWidget(Glass().add(row(self.note, button(t("Back up now"), self.make, "backup", "main"), button(t("Import backup"), self.imp, "import"))))
        self.list = column(gap=10)
        self.body.addLayout(self.list)
        self.body.addStretch(1)
        self.ctx.backupsChanged.connect(self.fill)

    def entered(self):
        self.fill()

    def make(self):
        self.ctx.backup_now(self.note.text().strip())
        self.note.clear()

    def fill(self):
        empty(self.list)
        items = backup.entries()
        if not items:
            self.list.addWidget(Glass().add(label(t("No backups yet. One is made by itself before your first change."), "sub")))
        for b in items:
            when = time.strftime("%Y-%m-%d  %H:%M", time.localtime(b["created"]))
            has = [t("Desktop settings: {}", len(b["settings"]))] if b["settings"] else []
            has += [t("Roblox flags")] if "sober" in b["files"] else []
            has += [t("app settings")] if "app" in b["files"] else []
            r = row(column(label(t(b["reason"]), "name"), label(when + "    " + (t("automatic") if b["auto"] else t("made by you")), "sub"), label(", ".join(has), "sub")),
                    button(t("Restore"), lambda b=b: self.ask(b), "refresh"),
                    button("", lambda b=b: self.export(b), "export", "icon", t("Export this backup")),
                    button("", lambda b=b: self.delete(b), "trash", "icon", t("Delete this backup")))
            r.setStretch(0, 1)
            self.list.addWidget(Glass(pad=14).add(r))

    def ask(self, b):
        d = QDialog(self.window())
        d.setWindowTitle(t("Restore"))
        v = QVBoxLayout(d)
        v.setContentsMargins(24, 20, 24, 20)
        v.setSpacing(12)
        v.addWidget(label(t("What should be restored?"), "head"))
        c = {"desktop": (t("Desktop settings and wallpaper"), bool(b["settings"])), "flags": (t("Roblox flags"), "sober" in b["files"]),
             "app": (t("This app's settings, themes and presets"), "app" in b["files"])}
        for k, (text, has) in c.items():
            c[k] = QCheckBox(text)
            c[k].setChecked(has and k != "app")
            c[k].setEnabled(has)
            v.addWidget(c[k])
        v.addWidget(label(t("Your present setup is backed up first, so you can come back to it."), "sub"))
        v.addLayout(row(None, button(t("Cancel"), d.reject), button(t("Restore"), d.accept, "refresh", "main")))
        if d.exec():
            self.restore(b["id"], **{k: w.isChecked() for k, w in c.items()})

    def restore(self, bid, **what):
        def done(bad, err):
            bad = [str(err)] if err else bad
            self.ctx.after_restore(what.get("app"))
            self.ctx.toast(t("Restored, except: {}", "; ".join(map(t, bad[:3]))) if bad else t("Backup restored"), "warn" if bad else "yes")
        later(self.ctx, lambda: backup.restore(self.ctx.backend, bid, keep=self.ctx.settings["auto_backups"], **what), done)

    def export(self, b):
        f, _ = QFileDialog.getSaveFileName(self, t("Export this backup"), f"kali-glass-backup-{b['id']}.zip", "ZIP (*.zip)")
        if f:
            self.ctx.attempt(lambda: backup.export(b["id"], f), t("Backup exported"))

    def imp(self):
        f, _ = QFileDialog.getOpenFileName(self, t("Import backup"), "", "ZIP (*.zip)")
        if f:
            self.ctx.attempt(lambda: backup.import_zip(f), t("Backup imported"))
            self.fill()

    def delete(self, b):
        if confirm(self, t("Delete this backup?"), t("This cannot be undone."), t("Delete"), True):
            self.ctx.attempt(lambda: backup.delete(b["id"]), t("Backup deleted"))
            self.fill()


class SettingsPage(Page):
    title, lead = "Settings", "How KALI GLASS itself behaves."

    def build(self):
        s = self.ctx.settings

        def line(text, w, help=""):
            r = row(column(label(text), *([label(help, "sub")] if help else [])), w, gap=16)
            r.setStretch(0, 1)
            w.setAccessibleName(text)
            return r
        tongue = Combo([("", t("Same as the system")), ("en", "English"), ("ar", "العربية")], s["language"])
        tongue.activated.connect(lambda *_: self.ctx.set_language(tongue.currentData()))
        theme = Combo([(k, th.label(lang())) for k, th in self.ctx.themes.items()], self.ctx.theme_raw.id)
        theme.activated.connect(lambda *_: self.ctx.use_theme(theme.currentData()))
        self.theme = theme
        mode = Combo([("theme", t("As designed")), ("dark", t("Dark")), ("light", t("Light"))], s["mode"])
        mode.activated.connect(lambda *_: self.ctx.set_mode(mode.currentData()))
        self.mode = mode
        anim = Toggle(s["animations"])
        anim.clicked.connect(self.ctx.set_animations)
        snow = Toggle(s["snow"])
        snow.clicked.connect(lambda on: s.put("snow", on))
        flow = Toggle(s["flowing"])
        flow.clicked.connect(self.ctx.set_moving)
        bar = Toggle(s["system_titlebar"])
        bar.clicked.connect(self.ctx.set_titlebar)
        self.body.addWidget(Glass(gap=12).add(label(t("Look"), "head"), line(t("Language"), tongue), line(t("Theme of this app"), theme), line(t("Light or dark"), mode),
                                              line(t("Animations"), anim), line(t("Winter snow"), snow, t("From 15 December to 15 January, over this window only.")),
                                              line(t("Moving glass"), flow, t("The background flows and the glass bends it. It uses the graphics card and rests when another window is in front. If the window flickers or shows pieces twice, turn this off.")), line(t("Use the system's title bar"), bar, t("Turn this on if you cannot move or resize the window."))))
        ref = SliderRow(500, 10000, s["refresh_ms"], "ms")
        ref.s.setSingleStep(250)
        ref.settled.connect(lambda v: s.put("refresh_ms", v))
        keep = SliderRow(3, 100, s["auto_backups"])
        keep.settled.connect(lambda v: s.put("auto_backups", v))
        self.body.addWidget(Glass(gap=12).add(label(t("Behavior"), "head"), line(t("Refresh live readings every"), ref),
                                              line(t("Automatic backups to keep"), keep, t("Older automatic ones are removed, except the very first. Backups you make yourself always stay."))))
        up = Glass(gap=12)
        auto = Toggle(s["auto_update"])
        auto.clicked.connect(lambda on: s.put("auto_update", on))
        self.up_state = State("info", t("Version {}", __version__), wrap=True)
        self.up_b = button(t("Check now"), self.check_update, "refresh")
        self.up_go = button(t("Restart into the new version"), lambda: self.ctx.restart(), "check", "main")
        self.up_go.setVisible(bool(update.installed()))
        up.add(label(t("Updates"), "head"), line(t("Update by itself"), auto, t("Looks on GitHub when the app starts and every six hours. No password needed.")),
               self.up_state, row(self.up_b, self.up_go, None))
        self.ctx.updateChecked.connect(self.checked)
        self.body.addWidget(up)
        about = Glass()
        about.add(label(f"KALI GLASS {__version__}", "head"),
                  label(t("Independent project, not affiliated with Kali Linux, Apple, Roblox or Sober. No telemetry. The app goes online for updates, the weather of a city you save, song words (lrclib.net), Roblox's own lists, and the server finder: rovalra.com tells the city of a server and ipinfo.io your rough place."), "sub"),
                  row(button(t("Open the log"), lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(str(log_file()))), "folder"), None))
        self.body.addWidget(about)
        self.body.addStretch(1)
        self.ctx.themeChanged.connect(self.follow)

    def check_update(self):
        self.up_b.setEnabled(False)
        self.up_state.put("info", t("Checking"))
        self.ctx.update_now()

    def checked(self, version, err):
        self.up_b.setEnabled(True)
        self.up_go.setVisible(bool(update.installed()))
        self.up_state.put("yes" if version else "warn" if err else "yes",
                          t("Version {} is ready. It opens the next time you start the app.", version) if version else t(err) if err else t("You have the newest version") + f" ({update.have()})")

    def follow(self):
        self.theme.pick(self.ctx.theme_raw.id)
        self.mode.pick(self.ctx.settings["mode"])

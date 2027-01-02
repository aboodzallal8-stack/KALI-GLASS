"""Everything about Roblox: one-click modes, the server finder, avatar looks, speed, and the FastFlag Studio."""
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QPoint, QPropertyAnimation, QRect, QRectF, QRegularExpression, QSize, QStringListModel, Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QFontDatabase, QIcon, QImage, QPainter, QDesktopServices, QPainterPath, QPixmap, QSyntaxHighlighter, QTextCharFormat, QTextFormat
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QFileDialog, QGridLayout, QHeaderView, QLabel, QLineEdit, QListView, QPlainTextEdit,
                               QTableWidget, QTableWidgetItem, QTextEdit, QWidget)

from ...core import backup, checkup, display, fastflags as ff, library, looks, market, net, regions, roblox, servers, shader, shellctl, sky
from ...core.util import slug, write_json
from ..glass import (line, Combo, D, Glass, Page, SliderRow, Spin, State, Swatch, Tabs, Toggle, alpha, button, column, confirm, empty, label, later, row)
from .. import scene
from ..globe import Globe
from ..i18n import lang, t
from ..icons import pixmap
from ..wave import Race, Tank

# one click each: a preset of flags, Sober's own graphics mode, and words
EASY = (("smooth", "2-smooth", "performance", "rocket", "Highest FPS", "No grass and simple lighting, so the frame rate stays high, with sharp textures. Best for fighting games and full servers."),
        ("mid", "5-balanced", "balanced", "dashboard", "Balanced", "Good textures and a steady frame rate."),
        ("full", "3-sharp", "quality", "effects", "Best looks, full GPU", "Full textures, smooth edges and far models. Made for strong cards like yours: {}."),
        ("clean", None, "balanced", "clean", "Plain Roblox", "No flags at all, exactly as Roblox comes."))
CATS = {"quality": "Quality", "lighting": "Lighting", "grass": "Grass", "geometry": "Models", "renderer": "Renderer", "window": "Window", "extra": "Extra, for Mocktail"}


def natural_start(name):
    """What Roblox uses now, or a plain default."""
    now = ff.natural(name, ff.every_flag().get(name, ""))
    return now if type(now) is {"bool": bool, "int": int}.get(ff.kind_of(name), str) else {"bool": True, "int": 0}.get(ff.kind_of(name), "")


def glide(v):
    """A tab slides up into its place; the liquid behind it bends along."""
    v.parentWidget().layout().activate()
    a = QPropertyAnimation(v, b"pos", v, duration=340, easingCurve=QEasingCurve.OutBack)
    a.setStartValue(v.pos() + QPoint(0, 34))
    a.setEndValue(v.pos())
    a.start(QPropertyAnimation.DeleteWhenStopped)


def show(v):
    return "–" if v is None else json.dumps(v, ensure_ascii=False)


def country(code):
    """The country's name, with its flag where a font for it is installed."""
    pic = "".join(chr(0x1F1E6 + ord(c) - 65) for c in code) + " " if any("Emoji" in f for f in QFontDatabase.families()) else ""
    return pic + t(regions.NAMES.get(code, code))


class Picture(QWidget):
    """A picture with round corners that fills the width it gets. `make(w, h)` draws it."""

    def __init__(self, h, make, w=0, name=""):
        super().__init__()
        self.make, self.img = make, None
        self.setFixedSize(w, h) if w else self.setFixedHeight(h)
        self.setAccessibleName(name)

    def again(self):
        self.img = None
        self.update()

    def paintEvent(self, e):
        k = self.devicePixelRatioF()
        size = round(self.width() * k), round(self.height() * k)
        if self.img is None or (self.img.width(), self.img.height()) != size:
            self.img = self.make(*size)
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        path = QPainterPath()
        path.addRoundedRect(QRectF(self.rect()), 14, 14)
        p.setClipPath(path)
        p.drawImage(QRectF(self.rect()), self.img)


def shot(data, size):
    """A square picture from Roblox, or an empty place for it."""
    w = QLabel()
    w.setFixedSize(size, size)
    pm = QPixmap()
    if data and pm.loadFromData(data):
        w.setPixmap(pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    return w


class Paint(QSyntaxHighlighter):
    def __init__(self, doc):
        super().__init__(doc)
        D.changed.connect(self.rehighlight)

    def highlightBlock(self, text):
        def mark(rx, color, group=0, bold=False):
            f = QTextCharFormat()
            f.setForeground(QColor(color))
            if bold:
                f.setFontWeight(600)
            it = QRegularExpression(rx).globalMatch(text)
            while it.hasNext():
                m = it.next()
                self.setFormat(m.capturedStart(group), m.capturedLength(group), f)
        mark(r"[{}\[\],:]", D.sub)
        mark(r"-?\b\d+(\.\d+)?([eE][+-]?\d+)?\b", D.warn)
        mark(r"\b(true|false|null)\b", D.bad, bold=True)
        mark(r'"(\\.|[^"\\])*"', D.ok)
        mark(r'("(\\.|[^"\\])*")\s*:', D.ink, 1)


class Gutter(QWidget):
    def __init__(self, ed):
        super().__init__(ed)
        self.ed = ed

    def paintEvent(self, e):
        self.ed.paint_gutter(self, e)


class Editor(QPlainTextEdit):
    """Plain text editor with line numbers and an error line."""

    def __init__(self):
        super().__init__()
        self.setLayoutDirection(Qt.LeftToRight)      # JSON reads left to right in any language
        self.setLineWrapMode(QPlainTextEdit.NoWrap)
        self.setTabChangesFocus(True)
        self.setAccessibleName(t("Flags as JSON"))
        self.g, self.hl = Gutter(self), Paint(self.document())
        self.setViewportMargins(44, 0, 0, 0)
        self.updateRequest.connect(lambda r, dy: self.g.scroll(0, dy) if dy else self.g.update(0, r.y(), 44, r.height()))
        self.setMinimumHeight(360)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        v = self.viewport().geometry()
        self.g.setGeometry(QRect(v.left() - 44, v.top(), 42, v.height()))

    def paint_gutter(self, w, e):
        p = QPainter(w)
        p.setPen(QColor(D.sub))
        p.setFont(self.font())
        b = self.firstVisibleBlock()
        while b.isValid():
            r = self.blockBoundingGeometry(b).translated(self.contentOffset())
            if r.top() > e.rect().bottom():
                break
            p.drawText(QRect(0, int(r.top()), 36, int(r.height())), Qt.AlignRight | Qt.AlignVCenter, str(b.blockNumber() + 1))
            b = b.next()

    def mark_line(self, n):
        sel = []
        if n:
            s = QTextEdit.ExtraSelection()
            s.format.setBackground(alpha(D.bad, .28))
            s.format.setProperty(QTextFormat.FullWidthSelection, True)
            s.cursor = self.textCursor()
            s.cursor.setPosition(self.document().findBlockByNumber(n - 1).position())
            sel = [s]
        self.setExtraSelections(sel)


class FlagRow(QWidget):
    """A flag with an include switch and an editor that fits its type."""

    def __init__(self, page, name, info=None):
        super().__init__()
        self.page, self.name, self.info = page, name, info or {}
        ar = lang() == "ar"
        kind = ff.kind_of(name)
        self.kind = kind
        title = (info.get("title_ar") if ar else info.get("title")) if info else ""
        about = (info.get("about_ar") if ar else info.get("about")) if info else ""
        head = label(title or name, "name")
        words = [head] + ([label(name, "mono")] if title else []) + ([label(about, "sub")] if about else [])
        if info and not info["linux"]:
            words.append(State("info", t("No effect when Roblox runs in Sober")))
        if name not in page.allowed:
            words.append(State("warn", t("Not found in Roblox of December 2026. It most likely does nothing, in any launcher.") if library.state(name, page.allowed) == "none" else t("Not on Roblox's allowlist: Sober ignores it. Mocktail hands it to Roblox, and Masterstrap adds flags in its own way.") + (" " + t(ff.instead(name)) if ff.instead(name) else ""), wrap=True))
        for w in words:
            if isinstance(w, State):
                w.w.setProperty("role", "sub")
        self.on = Toggle(False, title or name)
        self.on.clicked.connect(self.include)
        if kind == "bool":
            self.v = Combo([(True, t("On")), (False, t("Off"))], True)
            self.v.setMinimumContentsLength(6)
            self.v.activated.connect(lambda *_: self.changed(self.v.currentData()))
        elif kind == "int" and "min" in self.info:
            self.v = SliderRow(info["min"], info["max"], info["start"], width=140, name=title)
            self.v.settled.connect(self.changed)
        else:
            self.v = QLineEdit()
            self.v.setFixedWidth(150)
            self.v.editingFinished.connect(lambda: self.changed(self.typed()))
        if not isinstance(self.v, SliderRow):
            self.v.setAccessibleName(t("Value of {}", title or name))
        gone = None if info else button("", lambda: page.forget(name), "trash", "icon", t("Delete {}", name))
        h = row(column(*words), self.v, *([gone] if gone else []), self.on, gap=14)
        h.setStretch(0, 1)
        h.setContentsMargins(0, 6, 0, 6)
        self.setLayout(h)
        self.put(page.draft)

    def typed(self):
        s = self.v.text().strip()
        return int(s) if self.kind == "int" and re.fullmatch(r"-?\d+", s) else s

    def value(self):
        return self.v.currentData() if self.kind == "bool" else self.v.value() if isinstance(self.v, SliderRow) else self.typed()

    def put(self, draft):
        has = self.name in draft
        self.on.setChecked(has)
        self.v.setEnabled(has)
        v = draft.get(self.name, self.page.ctx.settings["flags_off"].get(self.name, self.info.get("start")))
        if self.kind == "bool":
            self.v.pick(v if isinstance(v, bool) else str(v).lower() == "true")
        elif isinstance(self.v, SliderRow):
            if isinstance(v, bool) or not re.fullmatch(r"-?\d+", str(v)):
                v = self.info["min"]
            self.v.put(int(v))
        elif not self.v.hasFocus():
            self.v.setText("" if v is None else str(v))

    def include(self, on):
        d, off = dict(self.page.draft), dict(self.page.ctx.settings["flags_off"])
        if on:
            d[self.name] = self.value()
            off.pop(self.name, None)
        elif self.name in d:
            off[self.name] = d.pop(self.name)
        self.page.ctx.settings.put("flags_off", off)
        self.page.set_draft(d)

    def changed(self, v):
        if self.name in self.page.draft and self.page.draft[self.name] != v:
            self.page.set_draft({**self.page.draft, self.name: v})


class FlagsPage(Page):
    title, lead = "Roblox", "Pick a mode, press start, play. Everything else is optional."
    EXPERT = (("browse", "All flags"), ("market", "Flag market"), ("presets", "Presets"), ("json", "JSON editor"), ("compare", "Compare"))

    def build(self):
        self.target = ff.target(self.ctx.settings)
        self.allowed, self.allowed_date = ff.allowlist()
        d = self.ctx.settings["flag_draft"]
        try:
            ff.check(d)
        except ValueError:
            d = None
        self.draft, self.saved, self.rows = d, {}, {}
        self.cities, self.me, self.shop_asked, self.layer = [], None, False, []
        # target bar
        bar = Glass(gap=10)
        self.pick = Combo([("sober", t("Sober (Roblox on Linux)")), ("mocktail", "Mocktail"), ("file", t("A ClientAppSettings.json file"))], self.target.id)
        self.pick.setAccessibleName(t("Apply to"))
        self.pick.setMinimumContentsLength(24)
        self.pick.activated.connect(self.switch_target)
        self.browse = button(t("Choose file"), self.choose_file, "folder")
        self.apply_b = button(t("Apply"), self.apply, "check")
        self.play_b = button(t("Apply and start Roblox"), self.play, "rocket", "main")
        self.away_b = button(t("Take all flags out"), self.shelf, "export")
        self.load_b = button(t("Load current"), self.load_current, "refresh", tip=t("Replace this set with what Roblox uses now"))
        self.state = State("info", "", wrap=True)
        top = row(self.state, self.apply_b, self.play_b)
        top.setStretch(0, 1)
        top.setAlignment(self.state, Qt.AlignVCenter)
        bar.add(top)
        self.body.addWidget(bar)
        self.tabs = Tabs([("easy", t("Easy")), ("servers", t("Best server")), ("play", t("Speed and full screen")), ("looks", t("Looks")), ("browse", t("Flags"))])
        self.tabs.changed.connect(self.open_tab)
        self.body.addWidget(self.tabs)
        self.count = label("", "sub")
        self.count.setWordWrap(False)
        self.more = Tabs([(k, t(v)) for k, v in self.EXPERT])
        self.more.changed.connect(self.open_tab)
        self.check = State("info", "", wrap=True)
        self.only_b = button(t("Turn it into what works"), self.keep_working, "check")
        self.expert = Glass(pad=12, gap=8).add(row(label(t("Apply to"), "name"), self.pick, self.browse, None, self.away_b, self.load_b), row(self.more, None), self.count, row(self.check, self.only_b))
        self.body.addWidget(self.expert)
        self.stack = QWidget()                # only the open tab takes room
        pile = column(gap=0)
        self.stack.setLayout(pile)
        self.views = {"easy": self.make_easy(), "servers": self.make_servers(), "looks": self.make_looks(), "browse": self.make_browse(), "play": self.make_play(), "json": self.make_json(), "market": self.make_market(), "presets": self.make_presets(), "compare": self.make_compare()}
        pile.setContentsMargins(0, 0, 0, 0)
        for v in self.views.values():
            pile.addWidget(v)
        self.body.addWidget(self.stack, 1)
        if self.draft is None:
            self.draft = {}
            self.read_target()
            self.draft = dict(self.saved)
        else:
            self.read_target()
        self.fill_browse()
        self.fill_presets()
        self.sync()
        self.open_tab("easy")

    # --- target -------------------------------------------------------------
    def entered(self):
        self.read_target()
        self.sync()

    def read_target(self):
        self.problem = self.target.problem()
        self.saved = {}
        if not self.problem:
            try:
                self.saved = self.target.read()
            except (OSError, ValueError) as e:
                self.problem = str(e)

    def switch_target(self, *_):
        self.ctx.settings.put("flag_target", self.pick.currentData())
        if self.pick.currentData() == "mocktail":            # its flags are read by nothing else
            self.opens.pick("mocktail")
            self.ctx.settings.put("runner", "mocktail")
        self.target = ff.target(self.ctx.settings)
        self.read_target()
        self.sync()

    def choose_file(self):
        f, _ = QFileDialog.getSaveFileName(self, t("Choose ClientAppSettings.json"), self.ctx.settings["flag_custom_path"] or "ClientAppSettings.json",
                                           "JSON (*.json)", options=QFileDialog.DontConfirmOverwrite)
        if f:
            self.set_file(f)

    def set_file(self, f):
        self.ctx.settings.put("flag_custom_path", f)
        self.pick.pick("file")
        self.switch_target()

    def load_current(self):
        if self.draft and self.draft != self.saved and not confirm(self, t("Replace your flags?"), t("The set you are building here is replaced by the flags Roblox uses now."), t("Replace")):
            return
        self.set_draft(dict(self.saved))

    def closed(self):
        """Roblox reads flags only while starting and may write its settings on exit, so it has to be closed first."""
        if not self.target.running():
            return True
        if not confirm(self, t("Close Roblox first?"), t("Roblox is open. Flags are read only while it starts, so it must close now. You leave the game you are in."), t("Close Roblox"), True):
            return False
        if self.target.stop():
            return True
        self.ctx.toast(t("Roblox did not close. Close it yourself and try again."), "no")
        return False

    def write(self, fn, good):
        def go():
            if self.target.id == "sober":
                backup.create(self.ctx.backend, "Before applying Roblox flags", auto=True, keep=self.ctx.settings["auto_backups"])
            fn()
        before = self.saved
        ok = self.ctx.attempt(go, good)
        self.read_target()
        if ok and before != self.saved:
            library.remember(before)
        if ok and self.target.id != "file":
            self.ctx.settings.put("flags_on", self.saved)          # written again at every start
        self.sync()
        return ok

    def apply(self):
        n = len(ff.diff(self.saved, self.draft))
        return self.closed() and self.write(lambda: (self.target.write(self.draft), self.also()), t("Applied. Changes: {}. They take effect the next time Roblox starts.", n))

    def also(self):
        """The same flags for Masterstrap's runtime, so it does not matter which of the two opens Roblox."""
        other = {"sober": ff.MocktailTarget, "mocktail": ff.SoberTarget}.get(self.target.id)
        if other and not other().problem():
            other().write(self.draft)

    def play(self):
        """Write the flags, then start Roblox, so it surely starts with them."""
        if not self.closed():
            return
        if ff.diff(self.saved, self.draft) and not self.write(lambda: (self.target.write(self.draft), self.also()), ""):
            return
        self.launch()

    def launch(self, link=""):
        good = t("Roblox is starting with {} flags", len(self.saved))
        if self.target.id != "file":             # a process of its own, so the server finder works on when this window is closed
            opens = ff.runner(self.ctx.settings)
            if opens.problem() or opens.id == "sober" and not shutil.which("flatpak"):
                return self.ctx.toast(t(opens.problem() or "flatpak is not installed, so Roblox cannot be started from here."), "no")
            self.ctx.attempt(lambda: subprocess.Popen([sys.executable, "-m", "kaliglass", "--play", link], cwd=shellctl._root(), start_new_session=True, stdin=subprocess.DEVNULL,
                                                      stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL), good)
        else:
            self.ctx.attempt(self.target.start, good)

    def shelf(self):
        """All flags out for a clean Roblox, or back in, whichever tool set them."""
        if not self.closed():
            return
        if self.saved or not ff.put_away(self.target):
            n = len(self.saved)
            if self.write(lambda: ff.take_out(self.target), t("Flags taken out: {}. The same button brings them back.", n)):
                self.set_draft({})
        elif self.write(lambda: ff.bring_back(self.target), t("Your flags are back")):
            self.set_draft(dict(self.saved))

    # --- the draft ----------------------------------------------------------
    def set_draft(self, d, from_editor=False):
        self.draft = d
        self.ctx.settings.put("flag_draft", d)
        self.sync(from_editor)

    def sync(self, from_editor=False):
        for r in self.rows.values():
            r.put(self.draft)
        if any(k not in self.rows for k in self.draft):
            self.fill_browse()
        if not from_editor:
            self.ed.blockSignals(True)
            self.ed.setPlainText(json.dumps(self.draft, indent=4, ensure_ascii=False))
            self.ed.blockSignals(False)
            self.valid = True
        self.judge()
        self.examine()
        self.fill_compare()
        self.show_easy()
        n = len(ff.diff(self.saved, self.draft))
        self.count.setText(t("Flags in this set: {}", len(self.draft)))
        self.apply_b.setText(" " + (t("Apply changes ({})", n) if n else t("Apply")))
        self.apply_b.setEnabled(bool(n) and not self.problem and self.valid)
        self.play_b.setEnabled(not self.problem and self.valid and self.target.id != "file")
        away = not self.problem and not self.saved and ff.put_away(self.target)
        self.away_b.setText(" " + (t("Bring flags back ({})", len(away)) if away else t("Take all flags out")))
        self.away_b.setEnabled(not self.problem and bool(self.saved or away))
        self.load_b.setEnabled(not self.problem)
        self.browse.setVisible(self.target.id == "file")
        if self.problem:
            self.state.put("warn", t(self.problem))
        elif n:
            self.state.put("info", t("Changes waiting: {}", n) + "\n\u200e" + str(self.target.path))
        else:
            self.state.put("yes", t("Roblox already uses this set") + "\n\u200e" + str(self.target.path))

    # --- easy: one click ----------------------------------------------------
    def make_easy(self):
        w, col = QWidget(), column(gap=12)
        self.opens = Combo([("sober", "Sober"), ("masterstrap", "Masterstrap"), ("mocktail", "Mocktail")], self.ctx.settings["runner"])
        self.opens.activated.connect(self.open_with)
        self.opens_state = State("info", "", wrap=True)
        self.opens_copy = button(t("Copy my flags"), lambda: self.ctx.copy(json.dumps(self.draft, indent=4)), "copy")
        self.opens_get = button(t("Install it"), self.get_runner, "import", "main")
        self.opens_go = button(t("Open Masterstrap"), lambda: self.ctx.attempt(ff.Masterstrap().start, t("Masterstrap is opening")), "rocket")
        self.tank = Tank(t("Put your file here"), t("Masterstrap-linux-x64.tar.gz, flags as JSON or text, or rightleg.mesh. Drop it, or press to choose."))
        self.tank.dropped.connect(self.take_file)
        self.tank.clicked.connect(self.ask_file)
        bring = row(column(label(t("Flags from a link")), label(t("They work in Sober and need no Masterstrap. What Roblox no longer accepts is pointed out."), "sub", True)), button(t("From a link"), lambda: self.open_tab("market"), "import"))
        bring.setStretch(0, 1)
        col.addWidget(Glass(gap=12).add(line(t("Roblox opens with"), self.opens), row(self.opens_state, self.opens_copy, self.opens_go, self.opens_get), self.tank, bring))
        self.easy_b, pair = {}, []
        for key, preset_, _, ico, name, about in EASY:
            g = Glass(gap=8)
            g.add(Picture(132, lambda w, h, f=self.easy_flags(preset_): scene.draw(f, w, h)))
            g.pic, g.text = QLabel(), label("", "sub")
            g.about = about
            self.easy_b[key] = b = button("", lambda k=key: self.easy(k), "check")
            b.card, b.name = g, name
            g.pic.setPixmap(pixmap(ico, D.ink, 30))
            g.add(row(g.pic, label(t(name), "head"), None, gap=10), g.text)
            g.box.addStretch(1)
            g.add(row(None, b))
            pair.append(g)
            if len(pair) == 2:
                both = row(*pair, gap=12)
                both.setStretch(0, 1)
                both.setStretch(1, 1)
                self.stacks.append((both, 720))
                col.addLayout(both)
                pair = []
        self.health = Glass(gap=8)
        col.addWidget(self.health)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def open_with(self, *_):
        self.ctx.settings.put("runner", self.opens.currentData())
        self.show_runner()

    def show_runner(self):
        k = self.ctx.settings["runner"]
        gone = {"sober": ff.SoberTarget, "masterstrap": ff.Masterstrap, "mocktail": ff.MocktailTarget}[k]().problem()
        self.opens_copy.setVisible(k == "masterstrap" and not gone)
        self.opens_get.setVisible(bool(gone) and k == "masterstrap")
        self.opens_go.setVisible(k == "masterstrap" and not gone)
        self.opens_state.put("warn" if gone or k != "sober" else "yes", t(gone) + " " + t("Until then Sober opens it.") if gone and k != "sober" else t(gone) if gone else {
            "sober": t("The safest. Roblox reads 18 flags here and leaves out all others."),
            "masterstrap": t("Uses the flag list inside Masterstrap, so copy your set and paste it there once. By its own description Masterstrap also puts flags into the running game, which would explain why others work with it. Roblox does not allow that and can ban an account for it, so this is your decision. The best server is handed to it as a link."),
            "mocktail": t("Hands Roblox every flag of your set at the start, also those that are not on its allowlist. Roblox does not support that, so it can stop working or cost an account; this is your decision.")}[k])

    def get_runner(self):
        """Its own installer, run right here."""
        if confirm(self, t("Install Masterstrap?"), t("It is another team's program. This runs the command from its own page, in your own folder and without a password.") + "\n\n\u200e" + ff.MASTERSTRAP_GET, t("Install")):
            self.bring_runner(ff.Masterstrap.fetch)

    def bring_runner(self, how):
        """Install or unpack while the tank shows it, then make it the program that opens Roblox."""
        def done(_, err):
            self.tank.work(False)
            if err:
                return self.ctx.toast(t("Could not install it: {}", t(str(err))[-200:]), "no")
            self.opens.pick("masterstrap")
            self.open_with()
            self.ctx.toast(t("Masterstrap is in place."))
        self.tank.work(True, t("Installing"))
        later(self, how, done)

    def ask_file(self):
        d = Path.home() / "Downloads"
        f, _ = QFileDialog.getOpenFileName(self, t("Put your file here"), str(d if d.is_dir() else Path.home()), "Masterstrap, JSON, mesh (*.tar.gz *.tgz *.json *.txt *.mesh);;All (*)")
        if f:
            self.take_file(f)

    def take_file(self, f):
        """One place for every file: what it is decides what happens with it."""
        low = f.lower()
        if low.endswith((".tar.gz", ".tgz")):
            self.bring_runner(lambda: ff.Masterstrap.unpack(f))
        elif low.endswith(".mesh"):
            self.open_tab("looks")
            self.try_shape(f=f)
        else:
            self.import_file(f)

    def easy_flags(self, preset):
        return next((p["flags"] for p in ff.presets() if p["builtin"] and p["id"] == preset), {})

    def easy(self, key):
        """Flags, Sober's graphics mode and the frame limit together, written at once."""
        if not self.closed():
            return
        _, preset, mode, _, name, _ = next(e for e in EASY if e[0] == key)
        self.set_draft(dict(self.easy_flags(preset)))

        def go():
            self.target.write(self.draft)
            self.also()
            if self.target.id == "sober":
                sober = ff.SoberTarget()
                for k, v in (("graphics_optimization_mode", mode), ("enable_gamemode", True), ("use_opengl", False)):
                    if sober.option(k, type(v)()) != v:
                        sober.set_option(k, v)
            if roblox.own("FramerateCap")[1] == "":
                roblox.set_own("FramerateCap", self.ctx.settings["roblox_fps"])
        self.write(go, t("{} is on. Press the start button and play.", t(name)))
        self.ask_speed()

    def prove(self, on):
        """One flag nobody can miss, to see whether flags reach Roblox at all."""
        d = {k: v for k, v in self.saved.items() if k != "FFlagDebugSkyGray"}
        if self.closed():
            self.set_draft({**d, "FFlagDebugSkyGray": True} if on else d)
            if self.write(lambda: (self.target.write(self.draft), self.also()), "") and on:
                self.launch()
            self.ask_speed()

    def examine_all(self):
        empty(self.report)
        self.report.addWidget(State("info", t("Checking"), wrap=True))

        def done(found, err):
            empty(self.report)
            for ok, name, what in found or [(False, "KALI GLASS", str(err))]:
                self.report.addWidget(State("info" if ok is None else "yes" if ok else "no", f"{t(name)}\n\u200e{what}", wrap=True))
            self.report.addLayout(row(None, button(t("Copy the report"), lambda: self.ctx.copy(checkup.text(found or [])), "copy")))
        later(self, lambda: checkup.look(self.ctx.settings), done)

    SHARP = {"DFFlagTextureQualityOverrideEnabled": True, "DFIntTextureQualityOverride": 3, "FIntDebugForceMSAASamples": 4}

    def sharpen(self):
        if not self.closed():
            return
        level = self.saved.get("DFIntDebugFRMQualityLevelOverride")
        self.set_draft({**self.saved, **self.SHARP, **({"DFIntDebugFRMQualityLevelOverride": 21} if level is not None else {})})

        def go():
            self.target.write(self.draft)
            self.also()
            if self.target.id == "sober":
                ff.SoberTarget().set_option("graphics_optimization_mode", "quality")
        self.write(go, t("The picture is sharp from the next start of Roblox."))
        self.ask_speed()

    def show_easy(self):
        mode = None
        if self.target.id == "sober" and not self.problem:
            try:
                mode = ff.SoberTarget().option("graphics_optimization_mode", "balanced")
            except (OSError, ValueError):
                pass
        self.show_runner()
        for key, preset, m, _, _, _ in EASY:
            b = self.easy_b[key]
            on = not self.problem and self.saved == self.easy_flags(preset) and mode in (None, m)
            b.setText(" " + (t("In use") if on else t("Use this mode")))
            b.setEnabled(not self.problem and not on)

    # --- best server --------------------------------------------------------
    def make_servers(self):
        s, w = self.ctx.settings, QWidget()
        self.auto = Toggle(s["finder"])
        self.auto.clicked.connect(self.automatic)
        friend = Toggle(not s["finder_every"])
        friend.clicked.connect(lambda on: s.put("finder_every", not on))
        want = Combo([(0, t("Learn it by itself"))] + [(n, f"\u200e{n} ms") for n in (40, 60, 80, 100, 120, 150)], s["finder_ping"])
        want.activated.connect(lambda *_: s.put("finder_ping", want.currentData()))
        watch = Combo([("ask", t("Ask me")), ("move", t("Move me by itself")), ("off", t("Do nothing"))], s["finder_watch"])
        watch.activated.connect(lambda *_: s.put("finder_watch", watch.currentData()))
        few = Combo([(False, t("Lowest ping")), (True, t("Fewest players"))], s["finder_few"])
        few.activated.connect(lambda *_: s.put("finder_few", few.currentData()))
        a = Glass(gap=10)
        back = Toggle(s["rejoin"])
        back.clicked.connect(lambda on: s.put("rejoin", on))
        idle = Toggle(s["idle_warning"])
        idle.clicked.connect(lambda on: s.put("idle_warning", on))
        self.auto_state = State("info", "", wrap=True)
        a.add(line(t("Best server on every map, by itself"), self.auto, t("Open Roblox any way you like and pick a map. KALI GLASS finds out in which city each server is, measures your ping to it, and puts you in the nearest one that has room.")),
              self.auto_state,
              line(t("I am joining friends now"), friend, t("Leaves the servers you pick inside Roblox alone. Links to private servers and friends are never changed.")),
              line(t("A nearer server appears while I play"), watch, t("Looked for every 10 minutes. Moving starts the map again, so you lose what the map does not save.")),
              line(t("Join again when the connection drops"), back, t("Opens the same server again, up to 3 times in 10 minutes. Not after a kick, after being idle, or when you leave.")),
              line(t("Warn me before Roblox closes the game for being idle"), idle, t("A message after 17 and 19 minutes without mouse or keyboard in Roblox. A gamepad is not seen.")),
              line(t("Happy with a ping of"), want), line(t("Try first"), few))
        self.recent, self.link_ = Glass(gap=8), Glass(gap=10)
        self.link_.hide()
        self.offers, self.earth, self.where = [], Globe(330), label("", "head", True)
        self.earth.picked.connect(self.pick_city)
        self.about = label("", "sub", True)
        b = Glass(gap=10)
        self.game = QLineEdit()
        self.game.setPlaceholderText(t("Type the map's name, or paste its link"))
        self.game.setAccessibleName(t("Type the map's name, or paste its link"))
        self.wait = QTimer(self, singleShot=True, interval=450, timeout=self.hunt)
        self.game.textEdited.connect(lambda *_: self.wait.start())
        self.game.returnPressed.connect(self.hunt)
        self.hits, self.chosen, self.place, self.map = column(gap=6), row(gap=12), 0, ""
        self.land = Combo([("", t("Nearest to me"))], "")
        self.land.setAccessibleName(t("Country"))
        self.land.setMinimumContentsLength(24)
        self.land.activated.connect(self.pick_land)
        self.own_set = Combo([("", t("My flags"))], "")
        self.own_set.setAccessibleName(t("Flags for this map"))
        self.own_set.setMinimumContentsLength(18)
        self.own_set.activated.connect(self.set_for_map)
        self.own_row = QWidget()
        r = row(label(t("Flags for this map")), self.own_set, None)
        r.setContentsMargins(0, 0, 0, 0)
        self.own_row.setLayout(r)
        self.own_row.hide()
        self.join_b = button(t("Play"), self.join_best, "rocket", "main")
        self.join_b.setEnabled(False)
        self.found = column(gap=6)
        self.found.setAlignment(Qt.AlignTop)
        side = column(self.where, self.about, self.game, self.hits, self.chosen, row(label(t("Country")), self.land, self.join_b, None), self.own_row, self.found, gap=10)
        side.addStretch(1)
        both = row(self.earth, side, gap=18)
        both.setStretch(1, 1)
        self.stacks.append((both, 880))
        self.race, self.race_box, self.racing = Race(), Glass(gap=8), False
        self.race_box.add(label(t("Live ping"), "head"), self.race, label(t("Measured every two seconds at Roblox's own machines in each city, not guessed. The fuller the tube, the nearer the city."), "sub", True))
        self.race_box.hide()
        self.race_t = QTimer(self, interval=2000, timeout=self.run_race)
        self.race_t.start()
        b.add(both, label(t("Green is under 60 ms, orange under 120, red above. Grey cities have no server now. Click a city to choose its country. The cities come from RoValra, a free public service: it gets the map's number and server numbers, nothing about you."), "sub", True))
        col = column(b, self.race_box, a, self.recent, self.link_, gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def run_race(self):
        """Only while the tab is open in the window in front, and never two at a time."""
        if self.racing or not self.views["servers"].isVisible() or not self.window().isActiveWindow():
            return
        self.racing = True

        def done(found, err):
            self.racing = False
            self.race_box.setVisible(bool(found))
            if found:
                self.race.put(found)
        later(self, regions.live, done)

    def automatic(self, on):
        self.ctx.settings.put("finder", on)
        self.ctx.attempt(lambda: servers.set_always(on), t("Saved"))
        self.show_auto()

    def show_auto(self):
        on, everywhere = self.ctx.settings["finder"], servers.always()
        self.auto.setChecked(on)
        self.auto_state.put("yes" if on and everywhere else "warn" if on else "info",
                            t("On, wherever you open Roblox: the menu, the dock or the website.") if on and everywhere else
                            t("On only for the start button above, because Sober's menu entry was not found.") if on else t("Off. Roblox chooses the server."))
        other = servers.opener() if on and everywhere else ""
        if other and other != servers.entry().name:
            self.auto_state.put("warn", t("On for the menu and the dock. Links on the website open with {} instead.", other.removesuffix(".desktop")))
        empty(self.recent.box)
        games = servers.lately()[:6]
        self.recent.setVisible(bool(games))
        self.recent.add(label(t("Played lately"), "head"))
        for g in games:
            long = g.get("spent", 0) // 60
            ms = "   ".join(w for w in (t("Your ping: {} ms", g["ping"]) if g.get("ping") else "", "" if not long else t("Played {} min", long) if long < 120 else t("Played {} hours", long // 60)) if w)
            r = row(column(label(str(g["name"]), "name"), *([label(ms, "sub")] if ms else [])), button(t("Play"), lambda g=g: self.closed() and self.launch(servers.link(g["root"])), "rocket"))
            r.setStretch(0, 1)
            self.recent.add(r)

    # name -> map -> country -> play
    def hunt(self):
        """Look for the map while its name is typed."""
        text = self.game.text().strip()
        self.wait.stop()
        empty(self.hits)
        if len(text) < 2:
            return
        self.hits.addWidget(State("info", t("Searching"), wrap=True))
        try:
            place = servers.place_of(text)
        except ValueError:
            place = 0

        def go():
            found = [{**g, "place": place or g["root"], "players": None, "by": ""} for g in [servers.game(place)]] if place else servers.search(text)
            return found, servers.pictures([g["id"] for g in found])

        def done(r, err):
            if text != self.game.text().strip():
                return                                   # typed on meanwhile
            empty(self.hits)
            found, pics = r or ([], {})
            if place and found:
                return self.choose(found[0], pics.get(found[0]["id"]))
            if not found:
                return self.hits.addWidget(State("warn", t("The search did not answer. Check your connection.") if err else t("No map with this name."), wrap=True))
            for g in found[:8]:
                what = label(g["name"], "name")
                what.setWordWrap(True)
                h = row(shot(pics.get(g["id"]), 52), column(what, label(t("{} are playing", f"{g['players']:,}") + (f"  \u200e{g['by']}" if g["by"] else ""), "sub")), button(t("Choose"), lambda g=g, d=pics.get(g["id"]): self.choose(g, d), "check"), gap=12)
                h.setStretch(1, 1)
                self.hits.addLayout(h)
        later(self, go, done)

    def choose(self, g, pic=None):
        self.place, self.map = g["place"], g["name"]
        empty(self.hits)
        empty(self.chosen)
        self.game.clear()
        name = label(g["name"], "head", True)
        self.chosen.addWidget(shot(pic, 64))
        self.chosen.addWidget(name, 1)
        self.join_b.setEnabled(True)
        ar = lang() == "ar"
        self.own_set.fill([("", t("My flags"))] + [(p["id"], p["name_ar"] if ar and p["name_ar"] else p["name"]) for p in ff.presets()], self.ctx.settings["map_flags"].get(str(self.place), ""))
        self.own_row.show()
        if g["place"] in servers.APART:
            self.offers = []
            empty(self.found)
            return self.found.addWidget(State("warn", t(servers.APART_WHY), wrap=True))
        self.look_up()

    def set_for_map(self, *_):
        m = {k: v for k, v in self.ctx.settings["map_flags"].items() if k != str(self.place)}
        pid = self.own_set.currentData()
        self.ctx.settings.put("map_flags", {**m, str(self.place): pid} if pid else m)
        self.ctx.toast(t("Saved. Used when you open this map from here or from its page on roblox.com."))

    def pick_land(self, *_):
        self.ctx.settings.put("finder_country", self.land.currentData() or "")
        self.look_up() if self.place and self.place not in servers.APART else self.turn()

    def pick_city(self, city):
        c = next((c for c in self.cities if c["city"] == city), None)
        if c and c["n"] == 0:
            return self.ctx.toast(t("Roblox has no server of this map in {} now.", city) if self.place else t("Roblox runs almost no servers in {}.", city), "warn")
        if c:
            self.land.pick(c["country"])
            self.pick_land()

    def show_lands(self):
        items = [("", t("Nearest to me"))]
        for code, ms, n in regions.lands(self.cities):
            items.append((code, country(code) + (f"   \u200e{ms} ms" if ms is not None and n != 0 else "") + ("   " + (t("no server now") if n == 0 else t("{} servers", f"{n:,}")) if n is not None else "")))
        self.land.fill(items, self.ctx.settings["finder_country"])

    def join_best(self):
        if self.place and self.closed():
            self.launch(servers.link(self.place))

    def ask_map(self):
        """The cities, your own place and the server you are on now."""
        def done(r, err):
            if err:
                return
            (self.cities, self.me), now = r
            self.show_lands()
            self.turn(now)
        later(self, lambda: (regions.table(self.place), servers.playing()), done)
        later(self, net.look, self.show_net)

    def turn(self, now=None):
        best = self.offers[0] if self.offers else None
        at = {c["city"]: c["at"] for c in self.cities}
        land = self.ctx.settings["finder_country"]
        near = next((c for c in self.cities if c["n"] != 0 and c["ms"] is not None and (not land or c["country"] == land)), None)
        to = None
        if best:
            self.where.setText(t("Best server: {}, {} ms", best["city"], best["ms"]))
            self.about.setText(t("Measured from your computer just now.") if best["measured"] else t("Worked out from the route and the distance, because this server does not answer a ping."))
            to = at.get(best["city"])
        elif now:
            self.where.setText(t("You are playing {} in {}", now["name"] or "Roblox", now["city"] or "–"))
            self.about.setText(t("Your ping: {} ms", now["ms"]) if now["ms"] is not None else "")
            to = tuple(now["at"])
        elif near:
            self.where.setText(t("Nearest server city: {}, {} ms", near["city"], near["ms"]))
            self.about.setText(t("Measured from your computer earlier.") if near["measured"] else t("Judged by distance. It is measured when you choose a map."))
            to = near["at"]
        elif land and self.cities:
            self.where.setText(t("No server in {} right now", country(land)))
            self.about.setText(t("Choose another country, or the nearest one."))
        self.earth.show_marks(self.cities, self.me, to)

    def show_net(self, n, err):
        empty(self.link_.box)
        self.link_.setVisible(bool(n))
        if not n:
            return
        self.link_.add(label(t("The part of your ping made at home"), "head"))
        ms = n["router"]
        far = ms is not None and ms > 6
        self.link_.add(State("info" if ms is None else "warn" if far else "yes", (t("From your computer to the router: {} ms.", ms) if ms is not None else t("Your router does not answer a ping.")) + " " +
                             (t("You are on Wi-Fi. A cable lowers your ping and stops the jumps.") if n["wifi"] else t("You are on a cable, which is the best way.")), wrap=True))
        if n["city"]:
            self.link_.add(State("info", t("The internet sees you in {}. If you are somewhere else, a VPN is on: every server is then measured from there, and your ping is higher.", n["city"]), wrap=True))
        if n["busy"] > 5:
            self.link_.add(State("warn", t("Something is using {} Mbit/s right now. Downloads and videos raise your ping while you play.", n["busy"]), wrap=True))
        if n["saving"] is not None:
            save = Toggle(not n["saving"])
            save.clicked.connect(lambda on: later(self, lambda: net.set_saving(n["card"], not on), lambda r, e: (self.ctx.toast(t("Saved") if r and r[0] else t(str(e or r[1])), "yes" if r and r[0] else "no"), later(self, net.look, self.show_net))))
            self.link_.add(line(t("Keep Wi-Fi awake"), save, t("Turns off Wi-Fi power saving, which makes the ping jump. The connection drops for a moment.")))

    def look_up(self):
        """The servers of the chosen map, in the chosen country."""
        place, few, land = self.place, self.ctx.settings["finder_few"], self.ctx.settings["finder_country"]
        empty(self.found)
        self.found.addWidget(State("info", t("Measuring your ping to the servers of this map"), wrap=True))

        def done(r, err):
            if place != self.place or land != self.ctx.settings["finder_country"]:
                return                                   # something else was chosen meanwhile
            self.offers, (self.cities, self.me), known = r if r else ([], (self.cities, self.me), None)
            self.show_lands()
            self.turn()
            if self.offers:
                return self.list_offers()
            if known:                                    # the cities of this map are known, and there is none here
                empty(self.found)
                near = next((c for c in self.cities if c["n"]), None)
                return self.found.addWidget(State("warn", t("This map has no server with room in {} now.", country(land) if land else t("your area")) + (" " + t("The nearest is {} with about {} ms.", near["city"], near["ms"]) if near and near["ms"] is not None else ""), wrap=True))
            later(self, lambda: servers.rank(servers.public(place, few), servers.seen(), few), lambda found, e: self.list_plain(place, found, e))
        later(self, lambda: (regions.offers(place, few, land), regions.table(place), regions.counts(place)), done)

    def list_offers(self):
        empty(self.found)
        for s in self.offers[:8]:
            n = t("Players: {} of {}", s["playing"], s["maxPlayers"]) if s["playing"] is not None else t("Players: not known")
            if s["measured"]:
                n += "  " + (t("Loses packets") if s["lost"] > 1 else t("Ping jumps by {} ms", s["jumps"]) if s["jumps"] > 8 else t("Steady"))
            if s.get("fps"):
                n += "  " + (t("Server speed: full") if s["fps"] >= 58 else t("Server speed: {} of 60", round(s["fps"])))
            if s["age"] is not None:
                n += "  " + (t("Open for {} min", s["age"]) if s["age"] < 120 else t("Open for {} hours", s["age"] // 60))
            r = row(column(label(f"{s['city']}  \u200e{'' if s['measured'] else '~'}{s['ms']} ms", "name"), label(n, "sub")), button(t("Join"), lambda j=s["id"]: self.closed() and self.launch(servers.link(self.place, j))), gap=14)
            r.setStretch(0, 1)
            self.found.addLayout(r)

    def list_plain(self, place, found, err):
        empty(self.found)
        if err or not found:
            return self.found.addWidget(State("warn", t(str(err)) if err else t("No public server has room right now."), wrap=True))
        for s in found[:6]:
            self.found.addLayout(row(label(t("Players: {} of {}", s["playing"], s["maxPlayers"])), label(t("Average ping of its players: {} ms", s.get("ping") or "–"), "sub"), button(t("Join"), lambda j=s["id"]: self.closed() and self.launch(servers.link(place, j))), gap=14))
        if regions.trouble.get(place):
            return self.found.addWidget(State("warn", t("RoValra did not answer, so the cities are not known: {}", regions.trouble[place]), wrap=True))
        self.found.addWidget(label(t("RoValra does not follow this map, so nobody can tell the city before joining. After joining, the app measures your server and tries up to {} until your country or a good ping comes.", servers.TRIES), "sub", True))

    # --- looks --------------------------------------------------------------
    def make_looks(self):
        w, card = QWidget(), Glass(gap=12)
        self.color = Swatch(self.ctx.settings["pointer_color"], t("Colour"))
        self.color.picked.connect(self.recolor)
        self.look_t, pics = {}, QGridLayout()
        pics.setSpacing(10)
        for k in ("", *looks.STYLES):
            b = button(t(looks.STYLES[k]) if k else t("Roblox's own"), lambda k=k: self.look(k), kind="tab")
            b.setCheckable(True)
            b.setIconSize(QSize(56, 56))
            b.setMinimumHeight(76)
            self.look_t[k] = b
            pics.addWidget(b, (len(self.look_t) - 1) // 3, (len(self.look_t) - 1) % 3)
        card.add(row(label(t("Mouse pointer and crosshair"), "head"), None, label(t("Colour")), self.color), pics,
                 label(t("Sober's own guide describes this way. Only you see it. Games that draw their own pointer keep theirs."), "sub"),
                 State("warn", t("Roblox says replacing its files is against its terms, so this is your own choice and risk."), wrap=True))
        light, self.light_t, self.light_g, sh = Glass(gap=12), {}, QGridLayout(), self.ctx.settings["shader"]
        self.light_g.setSpacing(12)
        for i, k in enumerate(("", *shader.STYLES)):
            name = t(shader.STYLES[k]) if k else t("Roblox's own")
            pic = Picture(84, lambda w, h, k=k: self.lit(k, w, h), name=name)
            b = button(name, lambda k=k: self.shine(style=k), kind="tab")
            b.setCheckable(True)
            b.pic = pic
            self.light_t[k] = b
            self.light_g.addLayout(column(pic, b, gap=6), i // 4, i % 4)
        self.strong = SliderRow(10, 100, sh["strength"], "%", name=t("Strength"))
        self.strong.settled.connect(lambda n: self.shine(strength=n))
        self.sharp = SliderRow(0, 100, sh["sharp"], "%", name=t("Sharpness"))
        self.sharp.settled.connect(lambda n: self.shine(sharp=n))
        self.light_s, self.light_b = State("info", "", wrap=True), button(t("Install the shader layer"), self.add_layer, "import", "main")
        self.light_b.hide()
        self.glass_t = Toggle(bool(sh.get("glass")))
        self.glass_t.clicked.connect(lambda on: self.shine(glass=on))
        light.add(label(t("Liquid glass and light"), "head"), line(t("Liquid glass"), self.glass_t, t("Only Roblox's white pages turn into glass. A game stays exactly as it is. For this, Roblox has to be in its light colours, not dark.")), self.light_g, line(t("Strength"), self.strong), line(t("Sharpness"), self.sharp, t("Makes edges and textures crisper.")),
                  row(self.light_s, self.light_b), label(t("The Home key turns it on and off while you play. It changes only the finished picture on your screen, through vkBasalt, which Sober supports. Roblox has not said whether it minds, so it is your choice."), "sub", True))
        light.hide()
        self.light = light
        heaven, self.sky_t, grid = Glass(gap=12), {}, QGridLayout()
        grid.setSpacing(12)
        for i, k in enumerate(("", *sky.SKIES)):
            name = t(sky.SKIES[k][0]) if k else t("Roblox's own")
            pic = Picture(96, (lambda w, h, k=k: sky.preview(k, w, h, self.ctx.settings["sky_picture"])) if k else lambda w, h: scene.draw({"FIntDebugForceMSAASamples": 4, "FIntFRMMaxGrassDistance": 0}, w, h), name=name)
            b = button(name, lambda k=k: self.heaven(k), kind="tab")
            b.setCheckable(True)
            b.pic = pic
            self.sky_t[k] = b
            grid.addLayout(column(pic, b, gap=6), i // 3, i % 3)
        self.sky_busy = State("info", "", wrap=True)
        heaven.add(row(label(t("Your own sky"), "head"), None, button(t("Choose a picture"), self.own_sky, "folder")), grid, self.sky_busy,
                   label(t("Shown in maps that do not bring a sky of their own, from the next start of Roblox. Only you see it."), "sub", True))
        self.shop = Glass(gap=10)
        self.fill_shop(None, None)
        own, self.shape_s = Glass(gap=10), State("info", "", wrap=True)
        self.shape_b = button(t("Take it out"), self.drop_shape, "trash")
        self.shape_u = button(t("Copy command"), lambda: self.ctx.copy("flatpak update org.vinegarhq.Sober"), "copy")
        self.watch_shape = QTimer(self, interval=4000, timeout=self.show_shape)
        own.add(label(t("Try your own Korblox file"), "head"),
                label(t("Finds your rightleg.mesh in Downloads, puts it and an empty head in front of Roblox's files and opens Roblox. Wear the plain blocky body and join an R6 map. Only you would see it. Roblox now loads heads from its servers, so it may change nothing."), "sub", True),
                row(button(t("Put it on and open Roblox"), self.try_shape, "play", "main"), button(t("Another file"), lambda: self.try_shape(True), "import"), self.shape_b, None), self.shape_s, self.shape_u)
        free = Glass(gap=10)
        free.add(label(t("The real Headless and Korblox, free, inside these maps"), "head"),
                 label(t("These maps let you wear shop items while you play there. It costs nothing, needs no VPN and no files, and is no risk for your account. Outside the map your own look comes back."), "sub", True))
        for name, about, place, texts in self.WEAR:
            h = row(column(label(name, "name"), label(t(about), "sub", True)), *[button("\u200e" + c, lambda c=c: self.ctx.copy(c), "copy") for c in texts],
                    button(t("Play"), lambda place=place, word=texts[0]: self.wear(place, word), "play", "main"), gap=10)
            h.setStretch(0, 1)
            free.add(h)
        free.add(label(t("The same two numbers work in Berry Avenue: Avatar, Menu, Equipped, Import ID."), "sub", True))
        free.add(line(t("In a map of your own"), button(t("Copy the script"), lambda: self.ctx.copy(self.DRESS), "copy"), t("Open your map in Roblox Studio, add a Script under ServerScriptService and paste it. Every player there wears both, and everybody sees it.")))
        col = column(light, heaven, card, free, self.shop, own, gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        self.show_looks()
        return w

    # --- light and colours ---
    def lit(self, style, w, h):
        """The sample picture as the style shows it, worked out small because every dot is computed."""
        img = scene.draw({"FIntDebugForceMSAASamples": 4}, 200, max(1, round(200 * h / w))).convertToFormat(QImage.Format_RGB888)
        if style:
            sh, seen = self.ctx.settings["shader"]["strength"], {}
            for y in range(img.height()):
                for x in range(img.width()):
                    c = img.pixel(x, y) & 0xFCFCFC
                    if c not in seen:
                        seen[c] = QColor.fromRgbF(*shader.shown(style, sh, ((c >> 16) / 252, (c >> 8 & 255) / 252, (c & 255) / 252))).rgb()
                    img.setPixel(x, y, seen[c])
        return img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)

    def shine(self, **new):
        sh = {**self.ctx.settings["shader"], **new}
        self.ctx.settings.put("shader", sh)
        if "strength" in new:
            for b in self.light_t.values():
                b.pic.again()
        self.ctx.attempt(lambda: shader.put(**sh), t("Saved. It takes effect the next time Roblox starts."))
        self.ask_layer()
        if self.layer and any(v for k, v in new.items() if k != "strength"):
            self.add_layer()                     # without the layer a switch would only look as if it did something

    def show_light(self):
        sh = self.ctx.settings["shader"]
        for k, b in self.light_t.items():
            b.setChecked(k == (sh["style"] if shader.on() else ""))
        self.glass_t.setChecked(bool(sh.get("glass")) and shader.on())
        self.strong.setEnabled(bool(sh["style"] or sh.get("glass")))

    def ask_layer(self):
        self.show_light()
        self.light.setVisible(not ff.SoberTarget().problem())

        def done(got, err):
            cmd, why, at = got or ([], "", 0)
            self.layer = cmd
            self.light_b.setVisible(bool(cmd))
            self.light_b.setEnabled(True)
            if err or cmd or why:
                return self.light_s.put("warn", t(str(err or why)))
            self.light_s.put("yes", t("Roblox drew with it on {}.", time.strftime("%d/%m %H:%M", time.localtime(at))) if at else t("Ready. Close Roblox and start it again to see it.") if shader.on() else t("Ready. It needs Vulkan, which Sober uses by itself."))
        later(self, lambda: (shader.missing(), shader.trouble(), shader.drew()), done)

    def add_layer(self):
        if "--bundle" in self.layer or confirm(self, t("Install the shader layer?"), " ".join(self.layer), t("Install")):          # the one that comes with the app needs no question
            self.light_b.setEnabled(False)
            self.light_s.put("info", t("Installing"))
            later(self, lambda: shader.install(self.layer), lambda _, err: (self.ctx.toast(t("Could not install it: {}", str(err)[-200:]), "no") if err else None, self.ask_layer()))

    # --- a sky of your own ---
    def own_sky(self):
        f, _ = QFileDialog.getOpenFileName(self, t("Choose a picture"), "", t("Pictures") + " (*.png *.jpg *.jpeg *.webp *.bmp)")
        if f:
            self.ctx.settings.put("sky_picture", f)
            self.sky_t["own"].pic.again()
            self.heaven("own")

    def heaven(self, k):
        self.show_sky()
        if k == "own" and not self.ctx.settings["sky_picture"]:
            return self.own_sky()
        if k and not sky.now() and not self.sure():
            return
        self.sky_busy.show()
        self.sky_busy.put("info", t("Drawing the sky"))
        later(self, lambda: sky.put(k, self.ctx.settings["sky_picture"]), lambda _, err: (self.ctx.toast(t(str(err)) if err else t("Saved. It takes effect the next time Roblox starts."), "no" if err else "yes"), self.show_sky()))

    def show_sky(self):
        self.sky_busy.hide()
        for k, b in self.sky_t.items():
            b.setChecked(k == sky.now().get("sky", ""))

    def sure(self):
        return confirm(self, t("Use this look?"), t("It changes files Roblox shows, only on this computer. Roblox says that is against its terms. You can undo it here at any time."), t("Use it"))

    # --- headless and korblox lookalikes from the shop ---
    WEAR = (("Catalog Avatar Creator", "Press Enter or / in the map, paste a word into the chat and send it. Send it again to take it off.", 7041939546, ("/headless", "/korblox")),
            ("Brookhaven", "Open the avatar editor there, find Roblox Catalog ID and paste a number: the first is Headless, the second Korblox.", 4924922222, ("134082579", "139607718")))
    WANT = {"headless": (("headless head", "headless", "invisible head"), lambda i: i.get("itemType") == "Bundle" and i.get("bundleType") in (1, 4) or i.get("assetType") == 8 and re.search(r"\bheadless head\b", str(i.get("name")), re.I) and "for headless" not in str(i.get("name")).lower()),
            "korblox": (("korblox right leg", "korblox leg", "skeleton right leg"), lambda i: i.get("assetType") in (30, 31) or re.search(r"\b(leg|korblox)\b" if i.get("itemType") == "Bundle" else r"\bleg\b", str(i.get("name")), re.I) and "for korblox" not in str(i.get("name")).lower())}

    DRESS = """-- Headless and Korblox for everyone in your own map (a Script in ServerScriptService)
local Players = game:GetService("Players")

local function watch(player)
    local function dress(character)
        local humanoid = character:WaitForChild("Humanoid")
        local look = humanoid:GetAppliedDescription()
        look.Head = 134082579
        look.RightLeg = 139607718
        humanoid:ApplyDescription(look)
    end
    player.CharacterAppearanceLoaded:Connect(dress)
    if player:HasAppearanceLoaded() and player.Character then
        dress(player.Character)
    end
end

Players.PlayerAdded:Connect(watch)
for _, player in Players:GetPlayers() do
    watch(player)
end
"""

    def wear(self, place, word):
        if self.closed():
            self.ctx.copy(word)                    # ready to paste in the map
            self.launch(servers.link(place))

    def ask_shop(self):
        def go():
            out = {}
            for k, (words, keep) in self.WANT.items():
                rows_ = servers.shop_all(words, keep)
                pics = {**servers.pictures([i["id"] for i in rows_ if not i["bundle"]], "assets?assetIds"), **servers.pictures([i["id"] for i in rows_ if i["bundle"]], "bundles/thumbnails?bundleIds")}
                out[k] = [(i, pics.get(i["id"])) for i in rows_]
            return out
        later(self, go, self.fill_shop)

    def fill_shop(self, found, err):
        empty(self.shop.box)
        self.shop.add(label(t("Headless and Korblox"), "head"),
                      label(t("The real ones are Robux bundles. These are cheap lookalikes from Roblox's own shop. You buy one once, everybody sees it in every map, and it is no risk for your account."), "sub", True))
        if err:
            self.shop.add(State("warn", t("The shop did not answer. Try again later."), wrap=True))
        for k, items in (found or {}).items():
            self.shop.add(label(k.capitalize(), "name"))
            if not items:
                self.shop.add(label(t("Nothing found right now."), "sub"))
            for i, pic in items:
                h = row(shot(pic, 60), column(label(i["name"], "name", True), label(t("{} Robux", i["price"]) if i["price"] else t("Free"), "sub")),
                        button(t("Open in the shop"), lambda i=i: QDesktopServices.openUrl(QUrl(f"https://www.roblox.com/{'bundles' if i['bundle'] else 'catalog'}/{i['id']}/x")), "export"), gap=12)
                h.setStretch(1, 1)
                self.shop.add(h)

    def try_shape(self, ask=False, f=None):
        """All in one press: find the file, put it in place, open Roblox, then watch what it does with it."""
        f = f or (None if ask else looks.find_mesh())
        if not f:
            d = Path.home() / "Downloads"
            f, _ = QFileDialog.getOpenFileName(self, t("Choose rightleg.mesh"), str(d if d.is_dir() else Path.home()), "Roblox mesh (*.mesh)")
        if f and (looks.shape() or self.sure()) and self.closed() and self.ctx.attempt(lambda: looks.put_shape(f)):
            self.launch()
        self.show_shape()

    def drop_shape(self):
        self.ctx.attempt(looks.clear_shape, t("Saved. It takes effect the next time Roblox starts."))
        self.show_looks()

    def show_looks(self):
        self.show_sky()
        self.show_shape()
        for k, b in self.look_t.items():
            b.setChecked(k == looks.now())
            if k:
                b.setIcon(QIcon(QPixmap.fromImage(looks.draw(k, self.color.color, 112, 112))))

    def show_shape(self):
        on = looks.shape()
        self.shape_b.setEnabled(bool(on))
        seen = looks.shape_seen()
        self.shape_u.setVisible(seen == "dead")
        said = {"both": ("yes", t("Roblox opened your leg and the empty head. If you still see no change, the map uses R15 bodies: try an R6 map.")),
                "leg": ("warn", t("Roblox opened your leg, but not the head: that one comes from its servers. Look at your leg on an R6 map.")),
                "head": ("warn", t("Roblox opened the empty head, but not your leg.")),
                "none": ("no", t("Roblox joined a map and read other replaced files, but never the body ones. Replacing works on your computer. If this was an R6 map and you wear the plain blocky body, Roblox no longer uses these files and none can work: use the free maps above.")),
                "dead": ("no", t("Roblox read no replaced file at all, so replacing does not reach it here. Update Sober with the command below, then press the button again.")),
                "blind": ("info", t("This disk does not note which files are read, so only your eyes can tell. Look at yourself on an R6 map."))}
        self.shape_s.put(*(said.get(seen) or ("yes", t("In place: {} files. Join an R6 map in Roblox and stay half a minute with this window open: the answer comes by itself.", len(on)))) if on else ("info", t("Not in use.")))
        if self.watch_shape.isActive() and seen:          # the answer came while the game was open
            servers.say(said[seen][1])
        self.watch_shape.start() if on and not seen else self.watch_shape.stop()

    def recolor(self, c):
        self.ctx.settings.put("pointer_color", c)
        self.look(looks.now()) if looks.now() else self.show_looks()

    def look(self, k):
        if not k or looks.now() or self.sure():
            self.ctx.attempt(lambda: looks.put(k, self.color.color), t("Saved. It takes effect the next time Roblox starts."))
        self.show_looks()

    # --- what each flag really does -----------------------------------------
    def examine(self):
        d = ff.doctor(self.draft)
        dead = len(self.draft) - len(d["works"])
        self.only_b.setVisible(bool(dead))
        if not self.draft:
            return self.check.put("info", t("This set is empty."))
        words = [t("Working: {}", len(d["works"]))] + [t(s, len(d[k])) for k, s in (("ignored", "Only through Mocktail or Masterstrap: {}"), ("elsewhere", "Not for Linux: {}"), ("unreal", "Not in Roblox: {}")) if d[k]]
        self.check.put("warn" if dead else "yes", ".  ".join(words) + "")

    def keep_working(self):
        works, extra, fps, left = library.convert(self.draft)
        if fps:
            self.ctx.settings.put("roblox_fps", fps)
        self.set_draft({**extra, **works})
        self.ctx.toast(t("Works: {}   Replaced: {}   Left out: {}", len(works), len(extra) + bool(fps), len(left)))

    # --- speed and full screen ----------------------------------------------
    OWN = (("PerformanceStatsVisible", "Show FPS and ping in the game", "Roblox's own small display at the top of the game.", 0, ""),
           ("SavedQualityLevel", "Graphics level in the menu", "0 lets Roblox choose. The flag Graphics level wins over this one.", 10, ""),
           ("MouseSensitivity", "Mouse speed", "100% is Roblox's normal.", 400, "%"),
           ("MasterVolume", "Volume", "Of everything in the game.", 100, "%"),
           ("PreferredTransparency", "Clear menus", "How see-through Roblox's own panels are.", 100, "%"),
           ("ReducedMotion", "Less motion", "Calmer menus and effects.", 0, ""),
           ("PlayerNamesEnabled", "Player names", "Names above the heads of players.", 0, ""),
           ("CameraYInverted", "Upside-down camera", "Moves the camera the other way up and down.", 0, ""))
    MODES = (("performance", "Performance"), ("balanced", "Balanced"), ("quality", "Quality"))

    def make_play(self):
        s, w = self.ctx.settings, QWidget()
        full = Glass(gap=10)
        auto = Toggle(s["roblox_fullscreen"])
        auto.clicked.connect(lambda on: s.put("roblox_fullscreen", on))
        now = button(t("Switch now"), self.fullscreen, "expand")
        names = [x["name"] for x in display.screens()[0] if x["rect"]]
        where = Combo([("main", t("The main screen")), *((n, n) for n in names), ("", t("Leave it where it opens"))], s["game_screen"] if s["game_screen"] in ("main", "", *names) else "main")
        where.setAccessibleName(t("Screen for the game"))
        where.activated.connect(lambda *_: s.put("game_screen", where.currentData()))
        full.add(label(t("Full screen"), "head"), line(t("Open Roblox in full screen"), auto, t("Whichever way Roblox opens, also from Masterstrap, while the glass shell is on. It stays full screen until you press F11.")),
                 line(t("Screen for the game"), where, t("With two monitors, a game that opens on the wrong one is moved over by itself, whichever launcher opened it. Works while the glass shell is on, or when the game is started from here.")),
                 line(t("Full screen while playing"), now, t("Inside Roblox you can also press F11. The switch in Roblox's own menu does nothing on Linux.")))
        self.speed, self.mine = Glass(gap=10), Glass(gap=10)
        col = column(full, self.speed, self.mine, gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def fullscreen(self):
        try:
            on = roblox.toggle_fullscreen()
        except (OSError, ValueError) as e:
            return self.ctx.toast(t(str(e)), "warn")
        self.ctx.toast(t("Roblox fills the screen") if on else t("Roblox is back in a window"))

    def ask_speed(self):
        later(self, lambda: (roblox.full_power(), roblox.driver_match(), roblox.cards(), roblox.nvidia_forced(), roblox.own("FramerateCap")[1], {k: roblox.own(k)[0] for k, *_ in self.OWN}), self.fill_speed)

    def fill_speed(self, r, err):
        if err:
            return
        (power, driver, cards, forced, cap_why, own), s = r, self.ctx.settings
        for b in self.easy_b.values():
            b.card.text.setText(t(b.card.about, (cards or [t("your graphics card")])[0].split("[")[-1].split("]")[0]))
        empty(self.health.box)
        self.health.add(line(t("Is the picture blurry or jagged?"), button(t("Sharpen it"), self.sharpen, "effects"), t("Full textures, smooth edges and Sober's quality mode, on top of the flags you have.")))
        self.health.add(label(t("Why games can lag"), "head"))
        if driver and driver[2]:
            self.health.add(State("no", t(driver[1]), wrap=True), row(label(driver[2], "mono"), button(t("Copy command"), lambda: self.ctx.copy(driver[2]), "copy")))
        elif driver:
            self.health.add(State("yes", t(driver[1]), wrap=True))
        self.health.add(State("info", t("Play in full screen. The glass shell rests by itself while a game is in front."), wrap=True),
                        State("info", t("No flag can lower your ping. The nearest server does, and the Best server tab finds it."), wrap=True))
        gray = self.saved.get("FFlagDebugSkyGray") is True
        self.health.add(line(t("Does Roblox read my flags?"), button(t("Take the test out") if gray else t("Test it"), lambda: self.prove(not gray), "flags"),
                             t("Opens Roblox with a gray sky. Join any map: a gray sky means your flags are read. Then take the test out here.")),
                        line(t("Something does not work?"), button(t("Check everything"), self.examine_all, "compat"), t("Asks every service the app needs, and looks at Sober, your flags and the last servers. Nothing is changed or sent.")))
        self.report = column(gap=6)
        self.health.box.addLayout(self.report)
        empty(self.speed.box)
        self.speed.add(label(t("Graphics card"), "head"))
        if driver:
            self.speed.add(State(driver[0], t(driver[1]), wrap=True))
            if driver[2]:
                self.speed.add(row(label(driver[2], "mono"), button(t("Copy command"), lambda: self.ctx.copy(driver[2]), "copy")))
        pw = Toggle(s["roblox_power"])
        pw.clicked.connect(lambda on: s.put("roblox_power", on))
        pw.setEnabled(power is not None)
        self.speed.add(line(t("Full NVIDIA power while playing"), pw, t("The card stops saving power when Roblox starts from here. It resets when you restart the computer.") if power is not None else
                            t("Needs nvidia-settings and an NVIDIA card with NVIDIA's own driver.")))
        if len(cards) > 1 or forced:
            f = Toggle(forced)
            f.clicked.connect(self.force)
            self.speed.add(line(t("Always use the NVIDIA card"), f, t("For computers with two graphics chips. Cards found: {}", ", ".join(cards) or "–")))
        cap = Spin(30, 9999, s["roblox_fps"])
        cap.setFixedWidth(110)
        cap.setSuffix(" FPS")
        cap.valueChanged.connect(lambda n: s.put("roblox_fps", n))
        both = QWidget()
        both.setLayout(row(*[button(str(n), lambda n=n: cap.setValue(n), kind="tab") for n in (60, 144, 240, 9999)], cap))
        self.speed.add(line(t("Most frames per second"), both, t("9999 means no limit. It is set each time Roblox starts from here.") + ("" if not cap_why else " " + t(cap_why))))
        cap.setAccessibleName(t("Most frames per second"))
        empty(self.mine.box)
        self.mine.add(label(t("Roblox's own settings"), "head"), label(t("The ones Roblox keeps in its menu. These always work."), "sub"))
        self.mine.setVisible(any(own[k] is not None for k, *_ in self.OWN))
        for key, name, about, top, unit in self.OWN:
            v = own[key]
            if v is None:
                continue
            if isinstance(v, bool):
                e = Toggle(v)
                e.clicked.connect(lambda on, key=key: self.own(key, on))
            else:
                k = 1 if key == "SavedQualityLevel" else 100
                e = SliderRow(0 if k == 1 or top == 100 else 1, top, round(v * k), unit)
                e.settled.connect(lambda n, key=key, k=k: self.own(key, n if k == 1 else n / k))
            self.mine.add(line(t(name), e, t(about)))
        sober = ff.SoberTarget()
        if sober.problem():
            return
        try:
            m = Combo([(k, t(v)) for k, v in self.MODES], sober.option("graphics_optimization_mode", "balanced"))
            m.activated.connect(lambda *_: self.sober("graphics_optimization_mode", m.currentData()))
            self.speed.add(line(t("Sober graphics mode"), m, t("Performance gives the most frames. Quality looks best.")))
            for key, default, name, about in (("enable_gamemode", True, "GameMode", "Gives the game more processor time while it runs."),
                                              ("server_location_indicator_enabled", False, "Show where the server is", "Sober tells the server's country when you join."),
                                              ("discord_rpc_enabled", False, "Show the game in Discord", "Your friends see what you play. Sober does this itself."),
                                              ("enable_hidpi", False, "Sharper picture on 4K screens", "Leave it off on a normal screen."),
                                              ("use_opengl", False, "OpenGL instead of Vulkan", "Only for crashes or a black screen. Vulkan is faster on NVIDIA.")):
                tg = Toggle(sober.option(key, default))
                tg.clicked.connect(lambda on, key=key: self.sober(key, on))
                self.speed.add(line(t(name), tg, t(about)))
        except (OSError, ValueError) as e:
            self.speed.add(State("warn", t(str(e)), wrap=True))

    def sober(self, key, value):
        if self.idle():
            self.ctx.attempt(lambda: ff.SoberTarget().set_option(key, value), t("Saved. It takes effect the next time Roblox starts."))
        self.ask_speed()

    def idle(self):
        """Roblox keeps its settings in memory and writes them when it closes."""
        if ff.SoberTarget().running():
            self.ctx.toast(t("Close Roblox first, then change this"), "warn")
            return False
        return True

    def own(self, name, value):
        if self.idle():
            self.ctx.attempt(lambda: roblox.set_own(name, value), t("Saved. It takes effect the next time Roblox starts."))
        self.ask_speed()

    def force(self, on):
        ok, why = roblox.force_nvidia(on)
        self.ctx.toast(t("Saved. It takes effect the next time Roblox starts.") if ok else why, "yes" if ok else "no")
        self.ask_speed()

    # --- browse -------------------------------------------------------------
    def make_browse(self):
        w, self.find = QWidget(), QLineEdit()
        self.find.setPlaceholderText(t("Search flags by name or what they do"))
        self.find.setAccessibleName(t("Search flags"))
        self.find.setClearButtonEnabled(True)
        self.find.textChanged.connect(lambda *_: self.filter())
        self.cat = Tabs([("", t("All"))] + [(k, t(v)) for k, v in CATS.items()])
        self.cat.changed.connect(self.filter)
        self.cat_now = ""
        self.list = Glass(gap=2)
        self.new = QLineEdit()
        self.new.setPlaceholderText(t("A word such as shadow, texture or fps"))
        self.new.setAccessibleName(t("Name of the flag to add"))
        self.new.setClearButtonEnabled(True)
        self.new.returnPressed.connect(self.add_flag)
        self.new.textChanged.connect(lambda *_: self.fill_names())
        self.names, self.all = QStringListModel(self), QListView()
        self.all.setModel(self.names)
        self.all.setUniformItemSizes(True)
        self.all.setLayoutDirection(Qt.LeftToRight)
        self.all.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.all.setMinimumHeight(230)
        self.all.setAccessibleName(t("Every flag of Roblox"))
        self.all.selectionModel().currentChanged.connect(lambda *_: self.tell_name())
        self.all.doubleClicked.connect(lambda *_: self.add_flag())
        self.many, self.told = label("", "sub"), State("info", "", wrap=True)
        self.live = label("", "sub")
        col = column(self.find, self.cat, self.list,
                     Glass(gap=8).add(label(t("Every flag of Roblox"), "name"), self.many, row(self.new, button(t("Add"), self.add_flag, "plus")), self.all, self.told),
                     Glass(gap=8).add(row(column(label(t("Roblox's allowlist"), "name"), self.live), button(t("Get the latest list"), self.refresh_live, "refresh"))), gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def fill_browse(self):
        self.live.setText(t("Since September 2025 Roblox reads only the flags on its own list. Showing the list from {}.", self.allowed_date or ff.catalog()["checked"]))
        self.fill_names()
        empty(self.list.box)
        known = {f["name"]: f for f in ff.catalog()["flags"]}
        self.rows = {}
        extra = sorted((set(self.draft) | set(self.ctx.settings["flags_off"]) | (self.allowed if self.allowed_date else set())) - set(known))
        for n in [k for k in self.draft if k in extra] + [k for k in extra if k not in self.draft] + list(known):
            self.rows[n] = r = FlagRow(self, n, known.get(n))
            self.list.add(r)
        self.nothing = label(t("No flag matches. Try a shorter word."), "sub")
        self.list.add(self.nothing)
        self.filter()

    def filter(self, cat=None):
        self.cat_now = self.cat_now if cat is None else cat
        words, hits = self.find.text().lower().split(), 0
        for n, r in self.rows.items():
            i = r.info
            hay = " ".join([n, *(str(i.get(k, "")) for k in ("title", "title_ar", "about", "about_ar"))]).lower()
            ok = all(x in hay for x in words) and (not self.cat_now or i.get("category") == self.cat_now)
            r.setVisible(ok)
            hits += ok
        self.nothing.setVisible(not hits)

    def fill_names(self):
        found, n = library.search(self.new.text())
        self.names.setStringList(found)
        self.many.setText(t("Found: {} of {}", f"{n:,}", f"{len(library.index()[0]):,}"))
        self.told.hide()

    def picked(self):
        """The marked name, or the one typed, put right."""
        at = self.all.currentIndex()
        return at.data() if at.isValid() else library.right_name(self.new.text())

    def tell_name(self):
        n = self.picked()
        self.told.show()
        if n[:1] == "?":
            return self.told.put("info", t("This flag exists, but its type is not known yet. Press Get the latest list below."))
        now = ff.every_flag().get(n)
        self.told.put(*{"works": ("yes", t("Works in Sober.")), "other": ("warn", t("Real, but not on Roblox's allowlist: Sober ignores it."))}.get(
            library.state(n, self.allowed), ("no", t("Not found in Roblox of December 2026. It most likely does nothing, in any launcher."))))
        if now:
            self.told.put(self.told.kind, self.told.w.text() + "\n" + t("Roblox uses now: {}", now))

    def forget(self, name):
        self.ctx.settings.put("flags_off", {k: v for k, v in self.ctx.settings["flags_off"].items() if k != name})
        self.set_draft({k: v for k, v in self.draft.items() if k != name})
        self.fill_browse()

    def add_flag(self):
        n = self.picked()
        if n[:1] == "?":
            return self.tell_name()
        if not ff.FLAG_NAME.fullmatch(n):
            return self.ctx.toast(t("Flag names start with FFlag, FInt, FString, DFFlag, DFInt or DFString"), "warn")
        start = natural_start(n)
        self.new.clear()
        if n not in self.draft:
            self.set_draft({**self.draft, n: start})
        self.reveal(self.rows[n].on)

    def refresh_live(self):
        def done(found, err):
            if err:
                return self.ctx.toast(t("Could not get the list: {}", t(str(err))), "no")
            self.allowed, self.allowed_date = ff.allowlist()
            self.fill_browse()
            self.sync()
            self.ctx.toast(t("Flags Roblox allows right now: {}", len(found)))
        later(self, ff.fetch_allowlist, done)

    # --- JSON ---------------------------------------------------------------
    def make_json(self):
        card = Glass()
        self.ed, self.valid = Editor(), True
        self.verdict = State("yes", "", wrap=True)
        self._late = QTimer(self, singleShot=True, interval=300, timeout=self.typed)
        self.ed.textChanged.connect(self._late.start)
        card.add(row(button(t("Tidy up"), self.tidy, "check"), button(t("Import"), self.imp, "import"), button(t("Export"), self.export, "export"),
                     button(t("Paste"), self.paste, "plus"), button(t("Copy"), lambda: self.ctx.copy(self.ed.toPlainText()), "copy"),
                     button(t("Share code"), lambda: self.ctx.copy(library.share(self.draft)), "export", tip=t("One line to send to a friend. They press Paste.")), None),
                 row(None, button(t("Remove all"), self.clear, "trash")), self.ed, self.verdict)
        return card

    def typed(self):
        try:
            d = ff.parse(self.ed.toPlainText() or "{}")
            ff.check(d)
        except ValueError as e:
            self.valid = False
            m = re.match(r"Line (\d+)", str(e))
            self.ed.mark_line(int(m[1]) if m else 0)
            self.verdict.put("no", str(e))
            self.apply_b.setEnabled(False)
            return
        self.valid = True
        self.set_draft(d, from_editor=True)

    def judge(self):
        self.ed.mark_line(0)
        w = ff.check(self.draft)
        if w:
            more = "\n" + t("and {} more", len(w) - 6) if len(w) > 6 else ""
            self.verdict.put("warn", "\n".join(f"{k}: {t(v)}" for k, v in w[:6]) + more)
        else:
            self.verdict.put("yes", t("Valid. Roblox accepts every flag in this set."))

    def tidy(self):
        self._late.stop()
        self.typed()
        if self.valid:
            self.set_draft(library.mend(self.draft)[0])

    def clear(self):
        if self.draft and confirm(self, t("Remove all flags from this set?"), t("Roblox keeps its current flags until you press Apply."), t("Remove all"), True):
            self.set_draft({})

    def imp(self):
        f, _ = QFileDialog.getOpenFileName(self, t("Import flags"), "", "JSON (*.json);;All (*)")
        if f:
            self.import_file(f)

    def import_file(self, f):
        def go():
            if Path(f).stat().st_size > ff.MAX_FILE:
                raise ValueError("The file is too large")
            if Path(f).stat().st_size > ff.MAX_FILE:
                raise ValueError(t("The file is too large"))
            self.take(library.read_text(Path(f).read_text("utf-8-sig")), Path(f).name)
        self.ctx.attempt(go)

    def paste(self):
        self.ctx.attempt(lambda: self.take(library.read_text(QApplication.clipboard().text()), t("the clipboard")))

    def take(self, flags, source):
        """Add flags from elsewhere to this set, with their names and values put right."""
        flags, moved = library.mend(flags)
        new = sum(k not in self.draft for k in flags)
        changed = sum(k in self.draft and self.draft[k] != v for k, v in flags.items())
        self.set_draft({**self.draft, **flags})
        self.ctx.toast(t("From {}: new {}, changed {}, names repaired {}.", source, new, changed, len(moved)))

    def export(self):
        f, _ = QFileDialog.getSaveFileName(self, t("Export flags"), "ClientAppSettings.json", "JSON (*.json)")
        if f:
            self.ctx.attempt(lambda: write_json(f, self.draft), t("Flags exported"))

    # --- sets from GitHub ---------------------------------------------------
    def make_market(self):
        self.gh = QLineEdit()
        self.gh.setMaxLength(300)
        self.gh.setLayoutDirection(Qt.LeftToRight)
        self.gh.setPlaceholderText(t("Link to any GitHub page with flags"))
        self.gh.setAccessibleName(t("Link to any GitHub page with flags"))
        self.gh.returnPressed.connect(self.open_gh)
        self.market_s = State("info", "", wrap=True)
        self.goods = column(gap=8)
        card = Glass(gap=10).add(label(t("Flag market"), "head"), label(t("Sets other people publish on GitHub, fetched now. Each one is checked against the flags Roblox accepts today, and what no longer works is replaced by what does the same job, where there is such a thing."), "sub"),
                                 row(self.gh, button(t("Open link"), self.open_gh, "import"), button(t("From a file"), self.imp, "folder")), self.market_s)
        card.box.addLayout(self.goods)
        return card

    def open_gh(self):
        if self.gh.text().strip():
            self.ask_market(lambda link=self.gh.text(): market.open_link(link))

    def ask_market(self, ask):
        self.market_s.put("info", t("Searching"))

        def done(found, err):
            if err:
                return self.market_s.put("no", t(str(err)))
            empty(self.goods)
            self.market_s.put("yes", t("Sets found: {}", len(found)))
            for s in found:
                what = t("Works: {}   Replaced: {}   Left out: {}", s["works"], s["extra"], len(s["left"]))
                use = button(t("Use"), lambda s=s: self.use_goods(s), "check", tip=t("Use {}", t(s["name"])))
                add = button(t("Add"), lambda s=s: self.use_goods(s, True), "plus", tip=t("Add {} to the set you have", t(s["name"])))
                for b in (use, add):
                    b.setEnabled(bool(s["works"] + s["extra"]))
                r = row(column(label(f"{t(s['name'])}  \u2066{s['repo']}\u2069"), label(what, "sub")), add, use)
                r.setStretch(0, 1)
                self.goods.addLayout(r)
        later(self, ask, done)

    def use_goods(self, s, add=False):
        """Only flags Roblox accepts go into the set, and the frame limit goes where Roblox reads it."""
        self.set_draft({**(self.draft if add else {}), **s["flags"]})
        if s["fps"]:
            self.ctx.settings.put("roblox_fps", s["fps"])
        self.ctx.toast(t("{} is ready with {} flags. Press the start button.", t(s["name"]), len(self.draft)))

    # --- presets ------------------------------------------------------------
    def make_presets(self):
        w = QWidget()
        self.save_as = QLineEdit()
        self.save_as.setMaxLength(60)
        self.save_as.setPlaceholderText(t("Name for the current set"))
        self.save_as.setAccessibleName(t("Name for the current set"))
        self.save_as.returnPressed.connect(self.save_preset)
        self.pbox = column(gap=12)
        self.past = Glass(gap=8)
        col = column(row(self.save_as, button(t("Save as preset"), self.save_preset, "plus")), self.pbox, self.past, gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def fill_past(self):
        empty(self.past.box)
        rows = library.earlier()[:8]
        self.past.setVisible(bool(rows))
        self.past.add(label(t("Earlier sets"), "head"), label(t("What Roblox used before each change."), "sub"))
        for r in rows:
            when = time.strftime("%d/%m  %H:%M", time.localtime(r["time"]))
            names = ", ".join(library.bare(n) for n in list(r["flags"])[:3])
            self.past.add(line(when + "   " + t("Flags: {}", len(r["flags"])), button(t("Use this set"), lambda f=r["flags"], n=when: self.use({"flags": f}, n)), "\u200e" + names))

    def fill_presets(self):
        empty(self.pbox)
        for p in ff.presets():
            name = p["name_ar"] if lang() == "ar" and p["name_ar"] else p["name"]
            words = column(label(name, "head"), *([label(t(p["note"]), "sub")] if p["note"] else []), label(t("Flags: {}", len(p["flags"])), "sub"))
            r = row(Picture(84, lambda w, h, f=p["flags"]: scene.draw(f, w, h), 160, name), words, button(t("Use this set"), lambda p=p, n=name: self.use(p, n), kind="main"),
                    button(t("Add to mine"), lambda p=p, n=name: self.use(p, n, True)),
                    button("", lambda p=p: self.export_preset(p), "export", "icon", t("Export {}", name)))
            if not p["builtin"]:
                r.addWidget(button("", lambda p=p, n=name: self.update_preset(p, n), "refresh", "icon", t("Replace {} with the current set", name)))
                r.addWidget(button("", lambda p=p, n=name: self.delete_preset(p, n), "trash", "icon", t("Delete {}", name)))
            r.setStretch(1, 1)
            self.pbox.addWidget(Glass(pad=14).add(r))
        self.with_.fill([("", t("What Roblox uses now"))] + [(p["id"], p["name_ar"] if lang() == "ar" and p["name_ar"] else p["name"]) for p in ff.presets()], "")

    def use(self, p, name, merge=False):
        if merge:
            return self.take(p["flags"], name)
        self.set_draft(dict(p["flags"]))
        self.ctx.toast(t("{} is loaded. Press Apply to send it to Roblox.", name))

    def save_preset(self):
        name = self.save_as.text().strip()
        if not name or not self.draft:
            return self.ctx.toast(t("Give the preset a name") if self.draft else t("This set is empty. Turn on some flags first."), "warn")
        if self.ctx.attempt(lambda: ff.save_preset(name, self.draft), t("Preset saved")):
            self.save_as.clear()
            self.fill_presets()

    def export_preset(self, p):
        f, _ = QFileDialog.getSaveFileName(self, t("Export preset"), f"{slug(p['name'])}.json", "JSON (*.json)")
        if f:
            self.ctx.attempt(lambda: write_json(f, {"name": p["name"], "note": p["note"], "flags": p["flags"]}), t("Preset exported"))

    def update_preset(self, p, name):
        if not self.draft:
            return self.ctx.toast(t("This set is empty. Turn on some flags first."), "warn")
        if confirm(self, t("Replace {} with the current set", name), t("Its old flags are lost."), t("Replace"), True):
            if self.ctx.attempt(lambda: ff.update_preset(p["id"], self.draft), t("Preset saved")):
                self.fill_presets()

    def delete_preset(self, p, name):
        if confirm(self, t("Delete {}?", name), t("The preset file is removed. This cannot be undone."), t("Delete"), True):
            ff.delete_preset(p["id"])
            self.fill_presets()

    # --- compare ------------------------------------------------------------
    def make_compare(self):
        card = Glass()
        self.with_ = Combo([("", t("What Roblox uses now"))], "")
        self.with_.setMinimumContentsLength(24)
        self.with_.setAccessibleName(t("Compare this set with"))
        self.with_.activated.connect(lambda *_: self.fill_compare())
        self.same = State("yes", "")
        self.tab = QTableWidget(0, 3)
        self.tab.verticalHeader().hide()
        self.tab.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.tab.setSelectionMode(QAbstractItemView.NoSelection)
        self.tab.setAlternatingRowColors(True)
        self.tab.setMinimumHeight(320)
        self.tab.setAccessibleName(t("Differences"))
        self.tab.horizontalHeader().setSectionResizeMode(0, QHeaderView.Stretch)
        self.tab.horizontalHeader().setFixedHeight(32)
        self.tab.setColumnWidth(1, 170)
        self.tab.setColumnWidth(2, 170)
        card.add(row(label(t("Compare this set with")), self.with_, None), self.same, self.tab)
        card.box.addStretch(1)
        return card

    def fill_compare(self):
        pid = self.with_.currentData()
        other = next((p["flags"] for p in ff.presets() if p["id"] == pid), {}) if pid else self.saved
        rows = ff.diff(other, self.draft)
        self.tab.setHorizontalHeaderLabels([t("Flag"), self.with_.currentText() or t("What Roblox uses now"), t("This set")])
        self.tab.setRowCount(len(rows))
        self.tab.setVisible(bool(rows))
        self.same.put("info" if rows else "yes", t("Differences: {}", len(rows)) if rows else t("No differences"))
        for n, r in enumerate(rows):
            for c, v in enumerate((r[0], show(r[1]), show(r[2]))):
                self.tab.setItem(n, c, QTableWidgetItem(v))

    def open_tab(self, k):
        for name, v in self.views.items():
            v.setVisible(name == k)
        if D.animations and self.isVisible():
            QTimer.singleShot(0, lambda v=self.views[k]: glide(v))
        expert = k in dict(self.EXPERT)
        self.expert.setVisible(expert)
        self.tabs.pick("browse" if expert else k)
        self.more.pick(k)
        if k == "presets":
            self.fill_past()
        if k == "servers":
            self.show_auto()
            self.ask_map()
        if k == "looks":
            self.show_looks()
            self.ask_layer()
        if k == "market" and not self.goods.count():
            self.ask_market(market.shelf)
        if k == "looks" and not self.shop_asked:
            self.shop_asked = True
            self.ask_shop()
        if k in ("play", "easy"):
            self.ask_speed()

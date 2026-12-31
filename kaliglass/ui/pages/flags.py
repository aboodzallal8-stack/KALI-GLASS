"""Roblox FastFlag Studio: browse, edit as JSON, presets, compare, apply."""
import json
import re
from pathlib import Path

from PySide6.QtCore import QRect, QRegularExpression, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QSyntaxHighlighter, QTextCharFormat, QTextFormat
from PySide6.QtWidgets import (QAbstractItemView, QFileDialog, QHeaderView, QLineEdit, QPlainTextEdit, QSizePolicy, QStackedWidget,
                               QTableWidget, QTableWidgetItem, QTextEdit, QWidget)

from ...core import backup, fastflags as ff, roblox
from ...core.util import slug, write_json
from ..glass import (Combo, D, Glass, Page, SliderRow, State, Tabs, Toggle, alpha, button, column, confirm, empty, label, later, row)
from ..i18n import lang, t
from .more import line

CATS = {"quality": "Quality", "lighting": "Lighting", "grass": "Grass", "geometry": "Models", "renderer": "Renderer", "window": "Window"}


def show(v):
    return "–" if v is None else json.dumps(v, ensure_ascii=False)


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
            words.append(State("warn", t("Not on Roblox's allowlist, so Roblox ignores it.")))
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
        h = row(column(*words), self.v, self.on, gap=14)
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
        v = draft.get(self.name, self.info.get("start"))
        if self.kind == "bool":
            self.v.pick(v if isinstance(v, bool) else str(v).lower() == "true")
        elif isinstance(self.v, SliderRow):
            if isinstance(v, bool) or not re.fullmatch(r"-?\d+", str(v)):
                v = self.info["min"]
            self.v.put(int(v))
        elif not self.v.hasFocus():
            self.v.setText("" if v is None else str(v))

    def include(self, on):
        d = dict(self.page.draft)
        if on:
            d[self.name] = self.value()
        else:
            d.pop(self.name, None)
        self.page.set_draft(d)

    def changed(self, v):
        if self.name in self.page.draft and self.page.draft[self.name] != v:
            self.page.set_draft({**self.page.draft, self.name: v})


class FlagsPage(Page):
    title, lead = "Roblox FastFlag Studio", "Build a set of flags, check it, then apply it to Roblox."

    def build(self):
        self.target = ff.target(self.ctx.settings)
        self.allowed, self.allowed_date = ff.allowlist()
        d = self.ctx.settings["flag_draft"]
        try:
            ff.check(d)
        except ValueError:
            d = None
        self.draft, self.saved, self.rows = d, {}, {}
        # target bar
        bar = Glass(gap=10)
        self.pick = Combo([("sober", t("Sober (Roblox on Linux)")), ("mocktail", t("Mocktail (used by Masterstrap)")), ("file", t("A ClientAppSettings.json file"))], self.target.id)
        self.pick.setAccessibleName(t("Apply to"))
        self.pick.setMinimumContentsLength(24)
        self.pick.activated.connect(self.switch_target)
        self.browse = button(t("Choose file"), self.choose_file, "folder")
        self.apply_b = button(t("Apply"), self.apply, "check")
        self.play_b = button(t("Apply and start Roblox"), self.play, "rocket", "main")
        self.away_b = button(t("Take all flags out"), self.shelf, "export")
        self.load_b = button(t("Load current"), self.load_current, "refresh", tip=t("Replace this set with what Roblox uses now"))
        self.state = State("info", "", wrap=True)
        bar.add(row(label(t("Apply to"), "name"), self.pick, self.browse, None, self.away_b, self.load_b), self.state, row(None, self.apply_b, self.play_b))
        self.body.addWidget(bar)
        self.tabs = Tabs([("browse", t("Browse")), ("play", t("Speed and full screen")), ("json", t("JSON editor")), ("presets", t("Presets")), ("compare", t("Compare"))])
        self.tabs.changed.connect(self.open_tab)
        self.count = label("", "sub")
        self.count.setWordWrap(False)
        self.body.addLayout(row(self.tabs, self.count))
        self.stack = QStackedWidget()
        self.views = {"browse": self.make_browse(), "play": self.make_play(), "json": self.make_json(), "presets": self.make_presets(), "compare": self.make_compare()}
        for v in self.views.values():
            self.stack.addWidget(v)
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
        self.open_tab("browse")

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
        ok = self.ctx.attempt(go, good)
        self.read_target()
        self.sync()
        return ok

    def apply(self):
        n = len(ff.diff(self.saved, self.draft))
        return self.closed() and self.write(lambda: self.target.write(self.draft), t("Applied. Changes: {}. They take effect the next time Roblox starts.", n))

    def play(self):
        """Write the flags, then start Roblox, so it surely starts with them."""
        if not self.closed():
            return
        if ff.diff(self.saved, self.draft) and not self.write(lambda: self.target.write(self.draft), ""):
            return
        if self.ctx.settings["roblox_power"] and roblox.full_power() is False:
            roblox.set_full_power(True)
        if self.ctx.attempt(self.target.start, t("Roblox is starting with {} flags", len(self.draft))) and self.ctx.settings["roblox_fullscreen"]:
            later(self.ctx, roblox.fullscreen_when_open, lambda *_: None)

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
        self.fill_compare()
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

    # --- speed and full screen ----------------------------------------------
    MODES = (("performance", "Performance"), ("balanced", "Balanced"), ("quality", "Quality"))

    def make_play(self):
        s, w = self.ctx.settings, QWidget()
        full = Glass(gap=10)
        auto = Toggle(s["roblox_fullscreen"])
        auto.clicked.connect(lambda on: s.put("roblox_fullscreen", on))
        now = button(t("Switch now"), self.fullscreen, "expand")
        full.add(label(t("Full screen"), "head"), line(t("Open Roblox in full screen"), auto, t("Works for the start button above.")),
                 line(t("Full screen while playing"), now, t("Inside Roblox you can also press F11. The switch in Roblox's own menu does nothing on Linux.")))
        self.speed = Glass(gap=10)
        col = column(full, self.speed, gap=12)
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
        later(self, lambda: (roblox.full_power(), roblox.driver_match(), roblox.cards(), roblox.nvidia_forced(), roblox.frame_cap()), self.fill_speed)

    def fill_speed(self, r, err):
        if err:
            return
        (power, driver, cards, forced, (cap, cap_why)), s = r, self.ctx.settings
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
        if not cap_why:
            c = Combo([(-1, t("Roblox's default"))] + [(n, f"{n} FPS") for n in sorted({60, 120, 144, 165, 240, cap} - {-1})], cap)
            c.activated.connect(lambda *_: self.cap(c.currentData()))
            self.speed.add(line(t("Most frames per second"), c, t("The same setting as in the game's menu. Match it to your monitor's Hz.")))
        else:
            self.speed.add(line(t("Most frames per second"), label("–"), t(cap_why)))
        sober = ff.SoberTarget()
        if sober.problem():
            return
        try:
            m = Combo([(k, t(v)) for k, v in self.MODES], sober.option("graphics_optimization_mode", "balanced"))
            m.activated.connect(lambda *_: self.sober("graphics_optimization_mode", m.currentData()))
            self.speed.add(line(t("Sober graphics mode"), m, t("Performance gives the most frames. Quality looks best.")))
            for key, default, name, about in (("enable_gamemode", True, "GameMode", "Gives the game more processor time while it runs."),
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

    def cap(self, n):
        if self.idle():
            self.ctx.attempt(lambda: roblox.set_frame_cap(n), t("Saved. It takes effect the next time Roblox starts."))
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
        self.new.setPlaceholderText("FFlagExample")
        self.new.setAccessibleName(t("Name of the flag to add"))
        self.new.returnPressed.connect(self.add_flag)
        self.live = label("", "sub")
        col = column(self.find, self.cat, self.list,
                     Glass(gap=8).add(label(t("Add a flag by name"), "name"), row(self.new, button(t("Add"), self.add_flag, "plus"))),
                     Glass(gap=8).add(row(column(label(t("Roblox's allowlist"), "name"), self.live), button(t("Get the latest list"), self.refresh_live, "refresh"))), gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def fill_browse(self):
        self.live.setText(t("Since September 2025 Roblox reads only the flags on its own list. Showing the list from {}.", self.allowed_date or ff.catalog()["checked"]))
        empty(self.list.box)
        known = {f["name"]: f for f in ff.catalog()["flags"]}
        self.rows = {}
        extra = sorted((set(self.draft) | (self.allowed if self.allowed_date else set())) - set(known))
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

    def add_flag(self):
        n = self.new.text().strip()
        if not ff.FLAG_NAME.fullmatch(n):
            return self.ctx.toast(t("Flag names start with FFlag, FInt, FString, DFFlag, DFInt or DFString"), "warn")
        start = {"bool": True, "int": 0}.get(ff.kind_of(n), "")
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
                     button(t("Copy"), lambda: self.ctx.copy(self.ed.toPlainText()), "copy"), None, button(t("Remove all"), self.clear, "trash")), self.ed, self.verdict)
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
            self.sync()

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
            p = ff.parse_preset(ff.parse(Path(f).read_text("utf-8")), Path(f).stem)
            self.set_draft({**self.draft, **p["flags"]})
        self.ctx.attempt(go, t("Flags added from {}", Path(f).name))

    def export(self):
        f, _ = QFileDialog.getSaveFileName(self, t("Export flags"), "ClientAppSettings.json", "JSON (*.json)")
        if f:
            self.ctx.attempt(lambda: write_json(f, self.draft), t("Flags exported"))

    # --- presets ------------------------------------------------------------
    def make_presets(self):
        w = QWidget()
        self.save_as = QLineEdit()
        self.save_as.setMaxLength(60)
        self.save_as.setPlaceholderText(t("Name for the current set"))
        self.save_as.setAccessibleName(t("Name for the current set"))
        self.save_as.returnPressed.connect(self.save_preset)
        self.pbox = column(gap=12)
        col = column(row(self.save_as, button(t("Save as preset"), self.save_preset, "plus")), self.pbox, gap=12)
        col.addStretch(1)
        col.setContentsMargins(0, 0, 0, 0)
        w.setLayout(col)
        return w

    def fill_presets(self):
        empty(self.pbox)
        for p in ff.presets():
            name = p["name_ar"] if lang() == "ar" and p["name_ar"] else p["name"]
            words = column(label(name, "head"), *([label(t(p["note"]), "sub")] if p["note"] else []), label(t("Flags: {}", len(p["flags"])), "sub"))
            r = row(words, button(t("Use this set"), lambda p=p, n=name: self.use(p, n), kind="main"),
                    button(t("Add to mine"), lambda p=p, n=name: self.use(p, n, True)),
                    button("", lambda p=p: self.export_preset(p), "export", "icon", t("Export {}", name)))
            if not p["builtin"]:
                r.addWidget(button("", lambda p=p, n=name: self.delete_preset(p, n), "trash", "icon", t("Delete {}", name)))
            r.setStretch(0, 1)
            self.pbox.addWidget(Glass(pad=14).add(r))
        self.with_.fill([("", t("What Roblox uses now"))] + [(p["id"], p["name_ar"] if lang() == "ar" and p["name_ar"] else p["name"]) for p in ff.presets()], "")

    def use(self, p, name, merge=False):
        self.set_draft({**(self.draft if merge else {}), **p["flags"]})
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
        for name, v in self.views.items():      # the stack is as tall as the open tab, not as the tallest one
            v.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Preferred if name == k else QSizePolicy.Ignored)
        self.stack.setCurrentWidget(self.views[k])
        if k == "play":
            self.ask_speed()

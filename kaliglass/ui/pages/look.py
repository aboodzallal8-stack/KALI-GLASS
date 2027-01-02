"""Themes, Theme Studio and Wallpaper Studio."""
import dataclasses
import json
import random
from pathlib import Path

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QGuiApplication, QImageReader, QPainter, QPainterPath, QPixmap
from PySide6.QtWidgets import QCheckBox, QFileDialog, QGridLayout, QLabel, QLineEdit, QSizePolicy

from ...core import display, themes, wallpaper
from ...core.themes import Theme
from ...core.util import slug, write_json
from ..glass import (line, Combo, Glass, Page, Preview, SliderRow, State, Swatch, Tabs, Toggle, button, column, confirm, empty, label, later, row)
from ..i18n import lang, t

STYLE_NAMES = {"ribbons": "Ribbons", "mesh": "Drops", "aurora": "Aurora", "dunes": "Dunes", "rings": "Ripples"}


def screens():
    return [s.name() for s in QGuiApplication.screens()]


def screen_size():
    """Largest screen in real pixels."""
    sizes = [(int(s.size().width() * s.devicePixelRatio()), int(s.size().height() * s.devicePixelRatio())) for s in QGuiApplication.screens()]
    return max(sizes, key=lambda s: s[0] * s[1])


class ThemeCard(Glass):
    def __init__(self, th, page):
        super().__init__(pad=10, gap=8)
        self.th, self.page = th, page
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(th.label(lang()))
        self.dot = State("info", th.label(lang()))
        self.dot.w.setProperty("role", "name")
        self.view = Preview(page.ctx.look(th), 112)
        self.add(self.view, self.dot)

    def mark(self, chosen, active):
        self.dot.put("yes" if active else "info", self.th.label(lang()))
        self.dot.i.setVisible(active)
        self.strength = 1.35 if chosen else 1.0
        self.update()

    def mousePressEvent(self, e):
        self.page.choose(self.th)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.page.choose(self.th)
        else:
            super().keyPressEvent(e)

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.strength = 1.35
        self.update()

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        self.page.mark()


class ThemesPage(Page):
    title, lead = "Themes", "Pick a look, then apply it to this app or to the whole desktop."

    def build(self):
        self.chosen = self.ctx.theme_raw
        self.panel = Glass(pad=16)
        self.big = Preview(self.ctx.look(self.chosen), 210)
        self.name = label("", "head")
        self.mode = Tabs([("theme", t("As designed")), ("dark", t("Dark")), ("light", t("Light"))], self.ctx.settings["mode"])
        self.mode.changed.connect(self.ctx.set_mode)
        be = self.ctx.backend
        self.parts = {}
        opts = column(label(t("Apply to the desktop"), "name"), gap=8)
        for key, text in (("widgets", "Applications"), ("frames", "Window frames"), ("panel", "Panel"), ("wallpaper", "Wallpaper")):
            if key in be.parts or key == "wallpaper" and be.usable:
                self.parts[key] = c = QCheckBox(t(text))
                c.setChecked(True)
                opts.addWidget(c)
        if not be.usable:
            opts.addWidget(State("warn", t(be.why_not()), wrap=True))
        self.apply = button(t("Apply to desktop"), self.apply_desktop, "desktop", "main")
        self.apply.setEnabled(be.usable)
        side = column(self.name, self.mode, opts, gap=12)
        side.addStretch(1)
        side.addLayout(row(self.apply, button(t("Use in this app"), self.use), None))
        side.addLayout(row(button(t("Edit a copy"), self.edit, "edit"), button("", self.export, "export", "icon", t("Export this theme")),
                           self._del(), None))
        h = row(self.big, side, gap=20)
        h.setStretch(0, 5)
        h.setStretch(1, 4)
        self.stacks.append((h, 800))
        self.panel.add(h)
        self.body.addWidget(self.panel)
        self.body.addLayout(row(label(t("All themes"), "head"), None, button(t("Import theme"), self.imp, "import")))
        self.grid = QGridLayout()
        self.grid.setSpacing(14)
        self.body.addLayout(self.grid)
        self.body.addStretch(1)
        self.cards, self.cols = {}, 0
        self.ctx.themesChanged.connect(self.fill)
        self.ctx.themeChanged.connect(self.fill)
        self.fill()

    def _del(self):
        self.rm = button("", self.delete, "trash", "icon", t("Delete this theme"))
        return self.rm

    def fill(self):
        self.chosen = self.ctx.themes.get(self.chosen.id, self.ctx.theme_raw)
        empty(self.grid)
        self.cards = {i: ThemeCard(th, self) for i, th in self.ctx.themes.items()}
        self.cols = 0
        self.flow()
        self.choose(self.chosen)

    def flow(self):
        cols = max(2, min(5, self.width() // 235))
        if cols != self.cols:
            for c in range(self.cols):
                self.grid.setColumnStretch(c, 0)
            self.cols = cols
            for n, c in enumerate(self.cards.values()):
                self.grid.addWidget(c, n // cols, n % cols)
            for c in range(cols):
                self.grid.setColumnStretch(c, 1)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "cards"):
            self.flow()

    def choose(self, th):
        self.chosen = th
        self.big.show_theme(self.ctx.look(th))
        self.name.setText(th.label(lang()))
        self.rm.setVisible(not th.builtin)
        self.mode.pick(self.ctx.settings["mode"])
        self.mark()

    def mark(self):
        for i, c in self.cards.items():
            c.mark(i == self.chosen.id, i == self.ctx.theme_raw.id)

    def use(self):
        self.ctx.use_theme(self.chosen.id)
        self.ctx.toast(t("{} is now this app's look", self.chosen.label(lang())))

    def apply_desktop(self):
        self.ctx.apply_to_desktop(self.ctx.look(self.chosen), [k for k, c in self.parts.items() if c.isChecked()], self.apply)

    def edit(self):
        self.ctx.window.open("studio").begin(self.chosen)

    def export(self):
        f, _ = QFileDialog.getSaveFileName(self, t("Export this theme"), f"{slug(self.chosen.name)}.json", "JSON (*.json)")
        if f:
            self.ctx.attempt(lambda: write_json(f, self.chosen.to_dict()), t("Theme exported"))

    def imp(self):
        f, _ = QFileDialog.getOpenFileName(self, t("Import theme"), "", "JSON (*.json)")
        if f:
            self.import_file(f)

    def import_file(self, f):
        def go():
            if Path(f).stat().st_size > 100_000:
                raise ValueError("The file is too large to be a theme")
            th = Theme.from_dict(json.loads(Path(f).read_text("utf-8")))
            th.id = themes.unique_id(th.name)
            self.chosen = themes.save_user(th)
            self.ctx.reload_themes()
        self.ctx.attempt(go, t("Theme imported"))

    def delete(self):
        if confirm(self, t("Delete {}?", self.chosen.label(lang())), t("The theme file is removed. This cannot be undone."), t("Delete"), True):
            themes.delete_user(self.chosen.id)
            self.ctx.reload_themes()
            self.ctx.toast(t("Theme deleted"))


class StudioPage(Page):
    title, lead = "Theme Studio", "Mix your own glass. The preview follows every change."

    def build(self):
        self.draft = dataclasses.replace(self.ctx.theme_raw, builtin=False)
        self.edit_id = None
        left, right = Glass(gap=12), Glass(gap=12)
        self.name = QLineEdit()
        self.name.setMaxLength(60)
        self.name.setAccessibleName(t("Name"))
        self.name.textEdited.connect(lambda s: self.put(name=s, name_ar=""))
        self.mode = Tabs([("dark", t("Dark")), ("light", t("Light"))])
        self.mode.changed.connect(self.flip)
        self.sw = {}
        g = QGridLayout()
        g.setHorizontalSpacing(12)
        g.setVerticalSpacing(10)

        def line(n, text, *w):
            g.addWidget(label(text), n, 0)
            g.addLayout(row(*w, None), n, 1)
        for key, text in (("accent", "Accent"), ("accent2", "Second accent"), ("tint", "Glass color")):
            self.sw[key] = s = Swatch("#000000", t(text))
            s.picked.connect(lambda c, k=key: self.put(**{k: c}))
        self.back = [Swatch("#000000", t("Backdrop color {}", i + 1)) for i in range(4)]
        for i, s in enumerate(self.back):
            s.picked.connect(lambda c, i=i: self.put(backdrop=self.draft.backdrop[:i] + [c] + self.draft.backdrop[i + 1:]))
        self.opacity = SliderRow(40, 95, 60, "%", name=t("Glass thickness"))
        self.opacity.moved.connect(lambda v: self.put(opacity=v))
        self.radius = SliderRow(0, 32, 18, "px", name=t("Corner roundness"))
        self.radius.moved.connect(lambda v: self.put(radius=v))
        self.style = Combo([(k, t(v)) for k, v in STYLE_NAMES.items()])
        self.style.setAccessibleName(t("Backdrop shape"))
        self.style.activated.connect(lambda *_: self.put(wallpaper=self.style.currentData()))
        line(0, t("Name"), self.name)
        line(1, t("Mode"), self.mode)
        line(2, t("Accent"), self.sw["accent"])
        line(3, t("Second accent"), self.sw["accent2"])
        line(4, t("Glass color"), self.sw["tint"])
        line(5, t("Backdrop"), *self.back)
        line(6, t("Backdrop shape"), self.style, button("", lambda: self.put(seed=random.randrange(10000)), "shuffle", "icon", t("Another arrangement")))
        line(7, t("Glass thickness"), self.opacity)
        line(8, t("Corner roundness"), self.radius)
        g.setColumnStretch(1, 1)
        left.add(g)
        left.box.addStretch(1)
        self.view = Preview(self.draft, 270)
        self.read = State("yes", "", wrap=True)
        right.add(self.view, self.read)
        right.box.addStretch(1)
        self.save_b = button(t("Save theme"), self.save, "check", "main")
        right.add(row(self.save_b, button(t("Try in this app"), self.try_on), button(t("Random colors"), self.surprise, "shuffle"), None))
        h = row(left, right, gap=14)
        self.stacks.append((h, 860))
        self.body.addLayout(h)
        self.body.addStretch(1)
        self.show_draft()

    def begin(self, th):
        """Start from a theme: the user's own is edited in place, a built-in one is copied."""
        self.edit_id = None if th.builtin else th.id
        self.draft = dataclasses.replace(th, builtin=False)
        if th.builtin:
            self.draft.name, self.draft.name_ar = t("My {}", th.label(lang())), ""
        self.show_draft()

    def put(self, **kw):
        self.draft = dataclasses.replace(self.draft, **kw)
        self.show_draft()

    def flip(self, mode):
        self.draft = dataclasses.replace(themes.in_mode(self.draft, mode), id=self.draft.id)
        self.show_draft()

    def show_draft(self):
        d = self.draft
        if self.name.text() != d.name:
            self.name.setText(d.name)
        self.mode.pick(d.mode)
        for k, s in self.sw.items():
            s.put(getattr(d, k))
        for s, c in zip(self.back, d.backdrop):
            s.put(c)
        self.opacity.put(d.opacity)
        self.radius.put(d.radius)
        self.style.pick(d.wallpaper)
        self.view.show_theme(d)
        c = themes.contrast(d.text, d.surface)
        self.read.put("yes" if c >= 4.5 else "warn", t("Text is easy to read ({}:1)", f"{c:.1f}") if c >= 4.5 else
                      t("Text is hard to read ({}:1). Move the glass color away from the text color.", f"{c:.1f}"))
        self.save_b.setEnabled(bool(d.name.strip()))

    def surprise(self):
        h, dark = random.random(), self.draft.dark
        hsl = lambda dh, s, l: QColor.fromHslF((h + dh) % 1, s, l).name()
        d2 = random.choice((.08, .14, .45, .55))
        if dark:
            self.put(accent=hsl(d2, .80, .72), accent2=hsl(.5 + d2 / 2, .85, .70), tint=hsl(0, .40, .10),
                     backdrop=[hsl(0, .55, .06), hsl(.02, .55, .20), hsl(d2, .55, .42), hsl(d2, .65, .70)], seed=random.randrange(10000))
        else:
            self.put(accent=hsl(d2, .65, .38), accent2=hsl(.5, .60, .40), tint=hsl(0, .40, .98),
                     backdrop=[hsl(0, .50, .94), hsl(.02, .50, .82), hsl(d2, .50, .78), hsl(0, .50, .98)], seed=random.randrange(10000))

    def save(self):
        def go():
            d = dataclasses.replace(self.draft, name=self.draft.name.strip())
            d.id = self.edit_id or themes.unique_id(d.name)
            Theme.from_dict(d.to_dict())
            self.draft = themes.save_user(d)
            self.edit_id = self.draft.id
            self.ctx.reload_themes()
            self.ctx.use_theme(self.edit_id)
        self.ctx.attempt(go, t("Theme saved. You will find it under Themes."))

    def try_on(self):
        self.ctx.show_look(self.draft)


class WallpaperPage(Page):
    title, lead = "Wallpaper Studio", "Paint a wallpaper from your theme at your screen's full size, or use your own picture."

    def build(self):
        self.style, self.seed, self.file = self.ctx.theme.wallpaper, self.ctx.theme.seed, None
        be = self.ctx.backend
        self.view = QLabel()
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumHeight(300)
        self.view.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        main = Glass(pad=14, gap=12)
        self.tabs = Tabs([(k, t(v)) for k, v in STYLE_NAMES.items()], self.style)
        self.tabs.changed.connect(self.pick_style)
        self.fit = Combo([("zoom", t("Fill the screen")), ("fit", t("Fit inside")), ("stretch", t("Stretch")), ("center", t("Center")), ("tile", t("Tile"))], "zoom")
        self.fit.setAccessibleName(t("Picture position"))
        self.fit.setEnabled(be.id in ("xfce", "gnome", "cinnamon"))
        self.go = button(t("Set as wallpaper"), self.apply, "wallpaper", "main")
        self.go.setEnabled(be.usable)
        self.size = label("", "sub")
        main.add(self.view, row(self.tabs, button(t("Shuffle"), self.shuffle, "shuffle")),
                 row(self.fit, self.go, button(t("Save picture"), self.save, "export"), None, self.size))
        self.stay = Toggle(bool(self.ctx.settings["wallpaper_on"]))
        self.stay.clicked.connect(self.keep)
        self.stay.setEnabled(be.id == "xfce")
        main.add(line(t("Bring it back after every start"), self.stay, t("XFCE can forget the picture when a monitor gets another name. This puts it on again at login.")))
        if not be.usable:
            main.add(State("warn", t(be.why_not()), wrap=True))
        self.body.addWidget(main)
        self.body.addLayout(row(label(t("Your pictures"), "head"), None, button(t("Add pictures"), self.pick_files, "plus")))
        self.shelf = QGridLayout()
        self.shelf.setSpacing(12)
        self.body.addLayout(self.shelf)
        self.none = label(t("Pictures you add here stay where they are on your disk."), "sub")
        self.body.addWidget(self.none)
        self.body.addStretch(1)
        self.ctx.themeChanged.connect(self.draw)
        self.fill()

    def keep(self, on):
        path = self.ctx.backend.current_wallpaper("")[0] if on else ""
        self.ctx.settings.put("wallpaper_on", [path, self.fit.currentData()] if path else None)
        self.ctx.attempt(display.at_login, t("Saved"))
        self.stay.setChecked(bool(path))

    def entered(self):
        self.stay.setChecked(bool(self.ctx.settings["wallpaper_on"]))
        self.draw()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        if hasattr(self, "none") and self.isVisible():
            self.draw()

    def pick_style(self, s):
        self.style, self.file = s, None
        self.draw()

    def shuffle(self):
        self.seed, self.file = random.randrange(10000), None
        self.draw()

    def draw(self):
        r, h = self.devicePixelRatioF(), 300
        w = min(self.view.width(), int(h * 16 / 9))
        if w < 50:
            return
        if self.file:
            pm = self.thumb(self.file, int(w * r), int(h * r)) or QPixmap()
            self.size.setText(Path(self.file).name)
        else:
            pm = QPixmap.fromImage(wallpaper.render(self.ctx.theme, w * r, h * r, self.style, self.seed))
            self.size.setText("{} × {}".format(*screen_size()))
        pm.setDevicePixelRatio(r)
        out = QPixmap(pm.size())
        out.setDevicePixelRatio(r)
        out.fill(Qt.transparent)
        p, path = QPainter(out), QPainterPath()
        p.setRenderHint(QPainter.Antialiasing)
        path.addRoundedRect(QRectF(0, 0, pm.width() / r, pm.height() / r), 14, 14)
        p.setClipPath(path)
        p.drawPixmap(0, 0, pm)
        p.end()
        self.view.setPixmap(out)

    @staticmethod
    def thumb(path, w, h):
        rd = QImageReader(str(path))
        rd.setAutoTransform(True)
        s = rd.size()
        if s.isValid():
            rd.setScaledSize(s.scaled(QSize(w, h), Qt.KeepAspectRatio))
        img = rd.read()
        return None if img.isNull() else QPixmap.fromImage(img)

    def fill(self):
        empty(self.shelf)
        have = [f for f in self.ctx.settings["wallpapers"] if isinstance(f, str) and Path(f).is_file()]
        self.none.setVisible(not have)
        for n, f in enumerate(have):
            pm = self.thumb(f, 300, 180)
            b = button("", lambda f=f: self.use_file(f), tip=Path(f).name)
            if pm:
                b.setIcon(pm)
            b.setIconSize(QSize(150, 90))
            b.setFixedSize(172, 106)
            cell = column(b, row(label(Path(f).name[:18], "sub"), button("", lambda f=f: self.forget(f), "close", "icon", t("Remove from this list"))))
            self.shelf.addLayout(cell, n // 5, n % 5, Qt.AlignLeft)
        self.shelf.setColumnStretch(5, 1)

    def pick_files(self):
        fs, _ = QFileDialog.getOpenFileNames(self, t("Add pictures"), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.svg)")
        self.add_files(fs)

    def add_files(self, fs):
        good = [f for f in fs if QImageReader(f).canRead()]
        if len(good) < len(fs):
            self.ctx.toast(t("Some files are not pictures this app can read"), "warn")
        if good:
            self.ctx.settings.put("wallpapers", list(dict.fromkeys(self.ctx.settings["wallpapers"] + good)))
            self.fill()
            self.use_file(good[0])

    def use_file(self, f):
        self.file = f
        self.draw()

    def forget(self, f):
        self.ctx.settings.put("wallpapers", [x for x in self.ctx.settings["wallpapers"] if x != f])
        self.file = None if self.file == f else self.file
        self.fill()
        self.draw()

    def _make(self):
        if self.file:
            return Path(self.file)
        return wallpaper.export(self.ctx.theme, *screen_size(), self.style, self.seed)

    def save(self):
        def done(path, err):
            self.ctx.toast(str(err) if err else t("Saved to {}", path), "no" if err else "yes")
        later(self, self._make, done)

    def apply(self):
        self.ctx.set_wallpaper(self._make, self.fit.currentData(), self.go)

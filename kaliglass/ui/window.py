"""Main window, navigation, search, and the context every page talks to."""
import os
import time

from PySide6.QtCore import Property, QEasingCurve, QObject, QPoint, QPropertyAnimation, QRect, QRectF, QStringListModel, Qt, QTimer, Signal
from PySide6.QtGui import QKeySequence, QLinearGradient, QPainter, QPen, QShortcut
from PySide6.QtWidgets import (QApplication, QCompleter, QFrame, QHBoxLayout, QLineEdit, QMainWindow, QScrollArea, QStackedWidget, QVBoxLayout)

from ..core import backup, desktop, display, effects, fastflags, shellctl, themes, update, wallpaper
from ..core.settings import Settings
from ..core.util import log
from . import i18n
from .glass import D, Backdrop, Glass, Toast, alpha, button, label, later, row
from .i18n import lang, t
from .pages.flags import FlagsPage
from .pages.keep import BackupPage, SettingsPage
from .pages.more import CleanPage, DisplayPage, LoginPage, ShellPage
from .pages.look import StudioPage, ThemesPage, WallpaperPage, screen_size, screens
from .pages.system import CompatPage, DashboardPage, DesktopPage, EffectsPage, PerformancePage, WindowsPage
from .snow import Snow

PAGES = [("dashboard", "Dashboard", DashboardPage), None,
         ("shell", "Glass shell", ShellPage), ("login", "Login screen", LoginPage), ("themes", "Themes", ThemesPage), ("studio", "Theme Studio", StudioPage), ("wallpaper", "Wallpaper", WallpaperPage), None,
         ("desktop", "Desktop", DesktopPage), ("windows", "Windows", WindowsPage), ("effects", "Effects", EffectsPage), ("display", "Screen", DisplayPage), None,
         ("flags", "Roblox", FlagsPage), ("performance", "Performance", PerformancePage), ("clean", "Cleaner", CleanPage), ("compat", "Compatibility", CompatPage), None,
         ("backup", "Backup", BackupPage), ("settings", "Settings", SettingsPage)]


class Context(QObject):
    themeChanged = Signal()
    themesChanged = Signal()
    backupsChanged = Signal()
    updateChecked = Signal(str, str)

    def __init__(self):
        super().__init__()
        self.settings = Settings()
        self.backend = desktop.detect()
        self.window = None
        self._safe = False
        self.themes = themes.load_all()
        i18n.set_language(self.settings["language"])
        D.animations = self.settings["animations"]
        self.theme_raw = self.themes.get(self.settings["theme"]) or self.themes["abyss"]
        self.theme = self.look(self.theme_raw)
        D.load(self.theme)

    # --- look of the app ----------------------------------------------------
    def look(self, th):
        return themes.in_mode(th, self.settings["mode"])

    def show_look(self, th):
        self.theme = th
        D.set(th)
        self.themeChanged.emit()

    def use_theme(self, tid):
        self.theme_raw = self.themes[tid]
        self.settings.put("theme", tid)
        self.show_look(self.look(self.theme_raw))

    def set_mode(self, mode):
        self.settings.put("mode", mode)
        self.show_look(self.look(self.theme_raw))

    def reload_themes(self):
        self.themes = themes.load_all()
        if self.theme_raw.id not in self.themes:
            self.use_theme("abyss")
        self.theme_raw = self.themes[self.theme_raw.id]
        self.themesChanged.emit()

    def set_animations(self, on):
        self.settings.put("animations", on)
        D.animations = on

    def set_language(self, code, page="settings"):
        self.settings.put("language", code)
        self.rebuild(page)

    def set_moving(self, on):
        self.settings.put("flowing", on)
        self.rebuild("settings")

    def set_titlebar(self, on):
        self.settings.put("system_titlebar", on)
        self.rebuild("settings")

    def rebuild(self, page):
        """A new window is the one sure way to switch every text and the reading direction."""
        i18n.set_language(self.settings["language"])
        old, geo = self.window, self.window.geometry()
        QApplication.setLayoutDirection(Qt.RightToLeft if lang() == "ar" else Qt.LeftToRight)
        self.window = Window(self)
        self.window.setGeometry(geo)
        self.window.show()
        self.window.open(page)
        old.close()
        old.deleteLater()

    def glass_all(self, on, then):
        """Every program see-through, blurred and rounded, or back to what the Effects page had before."""
        self.safeguard()
        if on:
            self.settings.put("picom_before", dict(self.settings["picom"]) if effects.ours() else {"off": 1})
            self.settings.put("picom", dict(effects.GLASS))
        else:
            self.settings.put("picom", {k: v for k, v in self.settings["picom_before"].items() if k in effects.LIMITS})
        self.settings.put("glass_all", on)
        stop = not on and "off" in self.settings["picom_before"]

        def go():
            r = effects.stop(self.backend) if stop else effects.start(self.backend, self.settings["picom"])
            if r[0]:
                effects.set_autostart(not stop)
            return r

        def done(r, err):
            ok, why = r if r else (False, str(err))
            if not ok:
                self.settings.put("glass_all", not on)
                self.toast(t(why) + ("  sudo apt install picom" if why == "picom is not installed." else ""), "no")
            elif on:
                self.toast(t("Everything you open is glass now. Games and films stay solid."))
            then()
        later(self, go, done)

    # --- actions ------------------------------------------------------------
    def toast(self, text, kind="yes"):
        self.window.toast.show_text(text, kind)

    def copy(self, text):
        QApplication.clipboard().setText(text)
        self.toast(t("Copied"))

    def attempt(self, fn, good=""):
        """Run an action; say what went wrong in the app instead of crashing."""
        try:
            fn()
        except (OSError, ValueError) as e:
            log.warning("action failed: %s", e)
            self.toast(t(str(e)), "no")
            return False
        if good:
            self.toast(good)
        return True

    def safeguard(self):
        """Back up once per run, before the first change to the desktop."""
        if not self._safe:
            self._safe = True
            self.attempt(lambda: backup.create(self.backend, "Before the first change of this session", auto=True, keep=self.settings["auto_backups"]))
            self.backupsChanged.emit()

    def backup_now(self, note=""):
        if self.attempt(lambda: backup.create(self.backend, note or "Manual backup"), t("Backup made")):
            self.backupsChanged.emit()

    def update_now(self, quiet=False, now=False):
        """Fetch a newer version if there is one. Right after opening the app goes on as that version by itself; later it waits for the next start."""
        began = time.time()

        def done(v, err):
            self.updateChecked.emit(v or "", str(err) if err else "")
            if v and now and time.time() - began < 40 and not QApplication.activeModalWidget():
                self.toast(t("Updated to {}. Opening it.", v))
                QTimer.singleShot(900, lambda: self.restart(self.window.key))
            elif v:
                self.toast(t("Version {} is ready. It opens the next time you start the app.", v))
            elif not quiet:
                self.toast(t(str(err)) if err else t("You have the newest version"), "no" if err else "yes")
        later(self, update.auto, done)

    def restart(self, page="settings"):
        """Start again; the newest copy takes over by itself."""
        import subprocess
        subprocess.Popen(shellctl.command("--page", page), cwd=shellctl._root(), start_new_session=True,
                         stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        log.info("restarting")
        QApplication.quit()

    def after_restore(self, app):
        self.backend.refresh()
        keep = self.settings["wallpaper_on"]
        if keep and self.backend.id == "xfce" and self.backend.current_wallpaper("")[0] != keep[0]:
            self.settings.put("wallpaper_on", None)          # the restored picture is the wish now
        if app:
            self.settings.reload()
            self.themes = themes.load_all()
            self.theme_raw = self.themes.get(self.settings["theme"]) or self.themes["abyss"]
            self.show_look(self.look(self.theme_raw))
            self.rebuild("backup")
        self.backupsChanged.emit()

    def put_wallpaper(self, path, mode, names):
        """On the desktop now, and written down so it is there again after the next login."""
        ok, why = self.backend.set_wallpaper(str(path), mode, names)
        if ok:
            self.settings.put("wallpaper_on", [str(path), mode])
            display.at_login()
        return ok, why

    def set_wallpaper(self, make, mode, btn=None):
        names = screens()

        def go():
            path = make()
            backup.create(self.backend, "Before changing the wallpaper", auto=True, keep=self.settings["auto_backups"])
            return self.put_wallpaper(wallpaper.at_home(path), mode, names)

        def done(r, err):
            if btn:
                btn.setEnabled(True)
            ok, why = r if r else (False, str(err))
            self.backupsChanged.emit()
            shellctl.poke()
            self.toast(t("Wallpaper changed") if ok else t(why), "yes" if ok else "no")
        if btn:
            btn.setEnabled(False)
        later(self, go, done)

    def apply_to_desktop(self, th, parts, btn=None):
        if not parts:
            return self.toast(t("Choose at least one part to change"), "warn")
        names, size = screens(), screen_size()

        def go():
            backup.create(self.backend, "Before applying a theme", auto=True, keep=self.settings["auto_backups"])
            bad = self.backend.apply_theme(th, parts) if set(parts) - {"wallpaper"} else []
            if "wallpaper" in parts:
                ok, why = self.put_wallpaper(wallpaper.export(th, *size, th.wallpaper, th.seed), "zoom", names)
                bad += [] if ok else [why]
            return bad

        def done(bad, err):
            if btn:
                btn.setEnabled(True)
            bad = [str(err)] if err else bad
            self.backupsChanged.emit()
            shellctl.poke()
            if bad:
                self.toast(t("Applied, except: {}", "; ".join(map(t, bad[:3]))), "warn")
            else:
                self.toast(t("{} is on your desktop. Backup has the way back.", th.label(lang())))
        if btn:
            btn.setEnabled(False)
        later(self, go, done)


class Nav(Glass):
    """Sidebar. The selected item sits under a lens that glides from place to place."""

    def __init__(self, win):
        super().__init__(pad=8, gap=0)
        self.setMaximumWidth(206)
        self._lens = QRect()
        self._anim = QPropertyAnimation(self, b"lens", self, duration=320, easingCurve=QEasingCurve.OutBack)
        self.b = {}
        for e in PAGES:
            if e is None:
                self.box.addSpacing(6)
                continue
            key, name, _ = e
            b = button(t(name), lambda k=key: win.open(k), {"shell": "dock"}.get(key, key), "nav")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.b[key] = b
            self.add(b)
        self.box.addStretch(1)

    def _get(self):
        return self._lens

    def _set(self, r):
        self._lens = r
        self.update()
    lens = Property(QRect, _get, _set)

    def select(self, key):
        b = self.b[key]
        b.setChecked(True)
        if self.window().focusWidget() in self.b.values():
            b.setFocus()
        self._anim.stop()
        if D.ms(1) and self.isVisible() and self._lens.isValid():
            self._anim.setStartValue(self._lens)
            self._anim.setEndValue(b.geometry())
            self._anim.start()
        else:
            self._set(b.geometry())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.box.activate()
        for b in self.b.values():
            if b.isChecked():
                self._anim.stop()
                self._set(b.geometry())

    def paintEvent(self, e):
        super().paintEvent(e)
        if self._lens.isValid():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            r, rad = QRectF(self._lens).adjusted(1, 1, -1, -1), max(6, D.radius * .6)
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            g.setColorAt(0, alpha(D.accent, .42))
            g.setColorAt(1, alpha(D.accent, .20))
            p.setBrush(g)
            edge = QLinearGradient(r.topLeft(), r.bottomRight())
            edge.setColorAt(0, alpha("#ffffff", .75))
            edge.setColorAt(.5, alpha("#ffffff", .10))
            edge.setColorAt(1, alpha("#ffffff", .45))
            p.setPen(QPen(edge, 1.2))
            p.drawRoundedRect(r, rad, rad)


class Search(QLineEdit):
    """Finds pages, desktop settings, themes and flags."""

    def __init__(self, win):
        super().__init__()
        self.win, self.map = win, {}
        self.setPlaceholderText(t("Search everything (Ctrl+K)"))
        self.setAccessibleName(t("Search everything (Ctrl+K)"))
        self.setFixedWidth(330)
        self.setClearButtonEnabled(True)
        self.comp = QCompleter(self)
        self.comp.setCaseSensitivity(Qt.CaseInsensitive)
        self.comp.setFilterMode(Qt.MatchContains)
        self.comp.setMaxVisibleItems(9)
        self.setCompleter(self.comp)
        self.comp.activated[str].connect(self.go)
        self.returnPressed.connect(self.first)
        self.index()

    def index(self):
        c, m = self.win.ctx, {}
        for e in filter(None, PAGES):
            m[t(e[1])] = lambda k=e[0]: self.win.open(k)
        for s in c.backend.settings:
            m[f"{t(s.label)}  ({t(s.group)})"] = lambda s=s: self.setting(s)
        for th in c.themes.values():
            m[t("Theme: {}", th.label(lang()))] = lambda th=th: self.win.open("themes").choose(th)
        for f in fastflags.catalog()["flags"]:
            m[f"{f['title_ar'] if lang() == 'ar' else f['title']}  ({f['name']})"] = lambda n=f["name"]: self.flag(n)
        self.map = m
        self.comp.setModel(QStringListModel(list(m), self))

    def focusInEvent(self, e):
        super().focusInEvent(e)
        self.index()

    def setting(self, s):
        page = self.win.open(s.section)
        page.reveal(page.rows[s.key])

    def flag(self, n):
        page = self.win.open("flags")
        page.tabs.pick("browse")
        page.open_tab("browse")
        page.find.setText(n)

    def go(self, text):
        fn = self.map.get(text)
        if fn:
            fn()
            # the completer writes its text after this signal, so clear on the next turn
            QTimer.singleShot(0, self.clear)

    def first(self):
        if self.text() in self.map:
            self.go(self.text())
        elif self.comp.completionCount() and self.text():
            self.comp.setCurrentRow(0)
            self.go(self.comp.currentCompletion())


class Edges:
    """Resizes and moves the frameless window from its background."""
    EDGE = 7

    def _edges(self, pos):
        e, r, m = Qt.Edges(), self.rect(), self.EDGE
        if self.window().isMaximized() or not self.window().frameless:
            return e
        e |= Qt.LeftEdge if pos.x() < m else Qt.RightEdge if pos.x() > r.width() - m else Qt.Edges()
        e |= Qt.TopEdge if pos.y() < m else Qt.BottomEdge if pos.y() > r.height() - m else Qt.Edges()
        return e

    def mouseMoveEvent(self, ev):
        e = self._edges(ev.position())
        diag = {Qt.LeftEdge | Qt.TopEdge: Qt.SizeFDiagCursor, Qt.RightEdge | Qt.BottomEdge: Qt.SizeFDiagCursor,
                Qt.RightEdge | Qt.TopEdge: Qt.SizeBDiagCursor, Qt.LeftEdge | Qt.BottomEdge: Qt.SizeBDiagCursor}
        self.setCursor(diag.get(e) or (Qt.SizeHorCursor if e & (Qt.LeftEdge | Qt.RightEdge) else Qt.SizeVerCursor if e else Qt.ArrowCursor))

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            e = self._edges(ev.position())
            h = self.window().windowHandle()
            if e:
                h.startSystemResize(e)
            elif self.window().frameless and ev.position().y() < 62:
                h.startSystemMove()

    def mouseDoubleClickEvent(self, ev):
        if self.window().frameless and ev.position().y() < 62:
            self.window().zoom()


class Root(Edges, Backdrop):
    pass


def liquid_root():
    """The moving background, or None when this computer should use the still one."""
    try:
        from .liquid import Liquid, real_card
    except ImportError as e:              # Debian ships Qt's OpenGL parts as separate packages
        log.info("still glass: %s", e)
        return None
    if not (os.environ.get("KALIGLASS_GL") or real_card()):
        return None

    class LiquidRoot(Edges, Liquid):
        pass
    return LiquidRoot()


def rise(page):
    """The cards of a page come up one after another, like drops surfacing."""
    page.widget().layout().activate()
    cards = [g for g in page.findChildren(Glass) if g.isVisible() and g.mapTo(page, QPoint(0, 0)).y() < page.height()]
    for n, g in enumerate(sorted(cards, key=lambda g: g.mapTo(page, QPoint(0, 0)).y())[:9]):
        a = QPropertyAnimation(g, b"pos", g, duration=340 + 70 * n, easingCurve=QEasingCurve.OutBack)
        a.setStartValue(g.pos() + QPoint(0, 54 + 16 * n))
        a.setEndValue(g.pos())
        lay = g.parentWidget().layout()
        a.finished.connect(lambda lay=lay: (lay.invalidate(), lay.activate()))      # the page may have changed its layout meanwhile
        a.start(QPropertyAnimation.DeleteWhenStopped)


class Window(QMainWindow):
    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        ctx.window = self
        self.frameless = not ctx.settings["system_titlebar"]
        self.setWindowTitle("KALI GLASS")
        # see-through corners need a compositor; without one they would be black
        self.rounded = self.frameless and desktop.compositor_running()
        if self.frameless:
            self.setWindowFlag(Qt.FramelessWindowHint)
        if self.rounded:
            self.setAttribute(Qt.WA_TranslucentBackground)
        self.setMinimumSize(980, 620)
        self.resize(*ctx.settings["window"])
        self.root = None
        if ctx.settings["flowing"] and QApplication.platformName() == "xcb":
            ctx.settings.put("flowing", False)          # stays off if the graphics driver takes the app down here
            self.root = liquid_root()
            if self.root:
                QTimer.singleShot(2500, self, self.proven)
            else:
                ctx.settings.put("flowing", True)
        self.root = self.root or Root()
        self.root.corner = 18 if self.rounded else 0
        self.setCentralWidget(self.root)
        self.nav, self.stack = Nav(self), QStackedWidget()
        self.search = Search(self)
        self.pages, self.now = {}, None
        self.mode_b = button("", self.flip_mode, "moon", "icon", t("Switch between light and dark"))
        self.lang_b = button("English" if lang() == "ar" else "العربية", lambda: self.ctx.set_language("en" if lang() == "ar" else "ar", self.key), kind="tab", tip="العربية / English")
        mark = label("KALI GLASS", "head")
        head = row(mark, None, self.search, None, self.lang_b, self.mode_b, gap=4)
        head.setContentsMargins(8, 0, 0, 0)
        if self.frameless:
            for ico, fn, tip in (("min", self.showMinimized, t("Minimize")), ("max", self.zoom, t("Maximize")), ("close", self.close, t("Close"))):
                head.addWidget(button("", fn, ico, "icon", tip))
        side = QScrollArea()
        side.setWidgetResizable(True)
        side.setFrameShape(QFrame.NoFrame)
        side.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        side.setWidget(self.nav)
        side.setFixedWidth(208)
        side.viewport().setAutoFillBackground(False)
        body = QHBoxLayout()
        body.setSpacing(12)
        body.addWidget(side)
        body.addWidget(self.stack, 1)
        v = QVBoxLayout(self.root)
        v.setContentsMargins(14, 10, 8, 12)
        v.setSpacing(10)
        v.addLayout(head)
        v.addLayout(body, 1)
        self.snow = Snow(self.root, lambda: ctx.settings["snow"])
        self.toast = Toast(self.root)
        for seq in ("Ctrl+K", "Ctrl+F"):
            QShortcut(QKeySequence(seq), self, activated=self.search.setFocus)
        QShortcut(QKeySequence("Ctrl+Q"), self, activated=self.close)
        order = [e[0] for e in PAGES if e]
        for n, key in enumerate(order[:9], 1):
            QShortcut(QKeySequence(f"Ctrl+{n}"), self, activated=lambda k=key: self.open(k))
        self.open("dashboard")
        self.nav.b["dashboard"].setFocus()

    def proven(self):
        """The moving glass drew a picture, so keep it; otherwise go back to the still one."""
        if self.root.good:
            self.ctx.settings.put("flowing", True)
        elif self.isVisible():
            log.warning("moving glass did not draw, using the still one")
            self.ctx.rebuild("dashboard")

    def open(self, key):
        """Show a page, building it the first time it is needed."""
        if key not in self.pages:
            cls = next(e[2] for e in PAGES if e and e[0] == key)
            self.pages[key] = cls(self.ctx)
            self.stack.addWidget(self.pages[key])
        page, self.key = self.pages[key], key
        if self.now is not page:
            if self.now:
                self.now.left()
            self.now = page
            self.stack.setCurrentWidget(page)
            self.nav.select(key)
            page.entered()
            if D.ms(1) and self.isVisible():
                rise(page)
        return page

    def flip_mode(self):
        self.ctx.set_mode("light" if D.dark else "dark")

    def zoom(self):
        self.showNormal() if self.isMaximized() else self.showMaximized()
        self.root.corner = 0 if self.isMaximized() or not self.rounded else 18

    def closeEvent(self, e):
        if self.now:
            self.now.left()
        if not self.isMaximized():
            self.ctx.settings.put("window", [self.width(), self.height()])
        super().closeEvent(e)

"""The glass shell: glass under the XFCE panel, a dock, a music card and a weather card. Runs as its own small process."""
import fcntl
import math
import os
import signal
import socket
import time

from PySide6.QtCore import (QEasingCurve, QFileSystemWatcher, QPoint, QPointF, QPropertyAnimation, QRect, QRectF, QSocketNotifier, Qt, QTimer, Property)
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QIcon, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QRadialGradient, QRegion
from PySide6.QtWidgets import QApplication, QMenu, QWidget

from ..core import apps, desktop, effects, lens, live, panel, perf, regions, roblox, servers, shellctl, themes, update
from ..core.settings import Settings
from ..core.util import config_dir, config_home, data_home, log
from ..core.x11 import DOCK, X
from . import globe
from .glass import FONT, D, later, load_fonts
from .i18n import lang, set_language, t
from .icons import pixmap


PAD_KEY = "#all-apps"


class Pane(QWidget):
    """A glass window that lives on the desktop."""
    PAD = 18          # room for the shadow

    def __init__(self, shell, radius, below=True, clickable=True):
        flags = Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | (Qt.WindowStaysOnBottomHint if below else Qt.Widget)
        if not clickable:
            flags |= Qt.WindowTransparentForInput
        super().__init__(None, flags)
        self.shell, self.radius, self._pane, self._key, self.ink = shell, radius, None, None, QColor("white")
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_X11NetWmWindowTypeDock)
        self.setAttribute(Qt.WA_ShowWithoutActivating)

    def showEvent(self, e):
        """With some graphics drivers picom keeps the empty first picture of a new window. A new size makes it look again."""
        super().showEvent(e)
        QTimer.singleShot(500, self, lambda: self.resize(self.width(), self.height() + 1))
        QTimer.singleShot(650, self, lambda: self.resize(self.width(), self.height() - 1))

    def glass(self, p, rect, flat=False):
        """Paint glass for a local rect. The costly part is kept until place, wallpaper or options change."""
        there = QRect(self.shell.local(self.mapToGlobal(rect.topLeft())), rect.size())
        o = self.shell.opt
        key = (there.getRect(), self.shell.stamp, o["tint"], o["frost"], flat)
        if self._pane is None:
            self._pane = {}
        slot = rect.getRect()
        if self._pane.get(slot, (None,))[0] != key:
            self._pane = {k: v for k, v in self._pane.items() if len(self._pane) < 8}
            img = lens.pane(self.shell.wall, there, self.radius, self.shell.theme.tint, o["tint"] / 100, o["frost"], self.shell.theme.dark, flat)
            self._pane[slot] = key, img
            tiny = img.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
            self.ink = QColor("#10161d") if tiny.lightnessF() > .62 else QColor("white")
        lens.shadow(p, rect, self.radius)
        p.drawImage(rect.topLeft(), self._pane[slot][1])

    def font_(self, px, weight=QFont.Normal):
        f = QFont(FONT)
        f.setPixelSize(px)
        f.setWeight(weight)
        return f

    def write(self, p, rect, text, px, weight=QFont.Normal, align=Qt.AlignLeft | Qt.AlignVCenter, dim=1.0):
        p.setFont(self.font_(px, weight))
        text = p.fontMetrics().elidedText(text, Qt.ElideRight, int(rect.width()))
        back = QColor("black" if self.ink.lightnessF() > .5 else "white")
        back.setAlphaF(.35)
        p.setPen(back)
        p.drawText(rect.translated(0, 1), align, text)
        c = QColor(self.ink)
        c.setAlphaF(dim)
        p.setPen(c)
        p.drawText(rect, align, text)


class PanelGlass(Pane):
    """A pill under each group of the XFCE panel."""

    def __init__(self, shell):
        super().__init__(shell, 19, clickable=False)
        self.pills = []
        self.setWindowTitle("KALI GLASS panel")

    def sync(self, rects):
        """rects: panel windows in screen pixels."""
        g = self.shell.geo
        self.setGeometry(g.x(), g.y(), g.width(), panel.HEIGHT + 24)
        out = []
        for x, y, w, h in rects:
            x -= g.x()
            a = 6 if x < 30 else x - 14
            b = g.width() - 6 if x + w > g.width() - 30 else x + w + 14
            r = QRect(a, panel.TOP, b - a, panel.HEIGHT - panel.TOP)
            out.append(out.pop() | r if out and out[-1].right() + 6 > r.left() else r)          # groups that touch share one pill
        if out != self.pills:
            self.pills = out
            self.update()
        self.setVisible(bool(out))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        for r in self.pills:
            self.glass(p, r)


class Dock(Pane):
    ICON, GAP, ROOM = 46, 12, 84

    def __init__(self, shell):
        super().__init__(shell, 22, below=False)
        self.items, self.mouse, self._grow, self.bounce = [], None, 0.0, {}
        self._away, self.busy, self.held = 0.0, False, False          # slid out of sight, an app is in front, kept by the mouse or a menu
        self._slide = QPropertyAnimation(self, b"away", self, duration=190, easingCurve=QEasingCurve.OutCubic)
        self._touch = QTimer(self, interval=110, singleShot=True, timeout=self.peek)          # so that passing over the edge does not call it
        self._leave = QTimer(self, interval=450, singleShot=True, timeout=self.let_go)
        self.setMouseTracking(True)
        self.setWindowTitle("KALI GLASS dock")
        self._anim = QPropertyAnimation(self, b"grow", self, duration=160, easingCurve=QEasingCurve.OutCubic)
        self._tick = QTimer(self, interval=16, timeout=self.update)
        self.icons = {}

    def _get(self):
        return self._grow

    def _set(self, v):
        self._grow = v
        self.update()
    grow = Property(float, _get, _set)

    def _get_away(self):
        return self._away

    def _set_away(self, v):
        self._away = v
        self._mask()
        self.update()
    away = Property(float, _get_away, _set_away)

    def settle(self):
        """Out of sight while an app is in front, back on the empty desktop or when the mouse asks for it."""
        to = 1.0 if self.busy and not self.held else 0.0
        if (self._slide.endValue() if self._slide.state() == QPropertyAnimation.Running else self._away) != to:
            self._slide.stop()
            self._slide.setEndValue(to)
            self._slide.start()

    def peek(self):
        self.held = not self.shell.gaming
        self.settle()

    def let_go(self):
        self.held = False
        self.settle()

    @property
    def bar(self):
        return QRect(self.PAD + 16, self.ROOM, self.width() - 2 * (self.PAD + 16), self.height() - self.ROOM)

    def sync(self, windows):
        known, st = self.shell.apps, self.shell.state
        items = [{"app": None, "wins": [], "key": PAD_KEY}] if self.shell.opt["pad"] else []
        items += [{"app": known[i], "wins": [], "key": i} for i in st["pins"] if i in known]
        for w in windows:
            a = apps.match(w["cls"], known)
            key = a["id"] if a else (w["cls"] or [w["title"]])[-1]
            it = next((i for i in items if i["key"] == key), None)
            if not it:
                it = {"app": a, "wins": [], "key": key}
                items.append(it)
            it["wins"].append(w)
        self.items = items
        n, g = max(1, len(items)), self.shell.geo
        w = n * self.ICON + (n + 1) * self.GAP + 2 * (self.PAD + 16)
        h = self.ROOM + self.ICON + 24
        self.setGeometry(g.x() + (g.width() - w) // 2, g.bottom() + 1 - h, w, h)
        if not self.isVisible():
            self.show()
        self.busy = self.shell.opt["tuck"] and any(w["active"] and not w["hidden"] and self.near(w) for w in windows)
        self.settle()
        self.reserve()
        self._mask()
        self.update()

    def near(self, w):
        r = self.shell.x.rect(w["id"])
        return bool(r) and self.shell.geo.intersects(QRect(*r))          # an app on another monitor is not in the way

    def reserve(self):
        self.shell.x.reserve_bottom(int(self.winId()), self.x(), self.width(), 0 if self.shell.opt["tuck"] else self.ICON + 24)

    def _mask(self):
        """While idle, the empty space above the dock lets clicks through. Out of sight, only a thin line at the edge feels the mouse."""
        if self._away >= 1:
            return self.setMask(QRegion(0, self.height() - 2, self.width(), 2))
        self.clearMask() if self.mouse is not None else self.setMask(QRegion(0, self.ROOM - 18, self.width(), self.height()))

    def spots(self):
        """(item, center x, scale) with the row spreading around the pointer."""
        base, step = self.PAD + 16 + self.GAP + self.ICON / 2, self.ICON + self.GAP
        raw = []
        for i, it in enumerate(self.items):
            cx = base + i * step
            near = max(0.0, 1 - abs((self.mouse if self.mouse is not None else cx) - cx) / 120)
            raw.append([it, cx, 1 + .52 * self._grow * math.sin(near * math.pi / 2) ** 2])
        extra = sum(s - 1 for _, _, s in raw) * self.ICON
        shift = -extra / 2
        for r in raw:
            grown = (r[2] - 1) * self.ICON
            r[1] += shift + grown / 2
            shift += grown
        return raw

    def hit(self, x):
        for it, cx, s in self.spots():
            if abs(x - cx) <= (self.ICON * s + self.GAP) / 2:
                return it
        return None

    def picture(self, it, size):
        key = (it["key"], size)
        if key not in self.icons:
            pm, a = QPixmap(), it["app"]
            if it["key"] == PAD_KEY:
                pm = self.grid(size)
            if a and a["icon"]:
                n = apps.icon_name(a)
                pm = (QIcon(n) if n.startswith("/") else QIcon.fromTheme(n)).pixmap(size, size)
            if pm.isNull() and it["wins"]:
                img = self.shell.window_icon(it["wins"][0]["id"])
                pm = QPixmap.fromImage(img.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)) if img else pm
            self.icons[key] = pm if not pm.isNull() else pixmap("windows", self.ink.name(), size, 1)
        return self.icons[key]

    def grid(self, size):
        """Nine small tiles on glass."""
        pm = QPixmap(size, size)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.Antialiasing)
        g = QLinearGradient(0, 0, size, size)
        g.setColorAt(0, QColor(self.shell.theme.accent))
        g.setColorAt(1, QColor(self.shell.theme.accent2))
        p.setPen(QPen(QColor(255, 255, 255, 120), size / 48))
        p.setBrush(g)
        p.drawRoundedRect(QRectF(0, 0, size, size).adjusted(size * .06, size * .06, -size * .06, -size * .06), size * .22, size * .22)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("white"))
        for n in range(9):
            p.drawRoundedRect(QRectF(size * (.24 + .19 * (n % 3)), size * (.24 + .19 * (n // 3)), size * .14, size * .14), size * .04, size * .04)
        p.end()
        return pm

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self._away >= 1:
            return
        p.translate(0, self._away * (self.height() - self.ROOM + self.PAD))
        r = self.bar
        self.glass(p, r, flat=True)
        self.flares(p, r)
        hot = self.hit(self.mouse) if self.mouse is not None else None
        now = time.monotonic()
        for it, cx, s in self.spots():
            size = self.ICON * s
            t0 = self.bounce.get(it["key"])
            hop = 0
            if t0 is not None:
                k = (now - t0) / 1.6
                if k >= 1:
                    del self.bounce[it["key"]]
                else:
                    hop = abs(math.sin(k * math.pi * 3)) * 22 * (1 - k)
            box = QRectF(cx - size / 2, self.height() - 14 - size - hop, size, size)
            p.drawPixmap(box, self.picture(it, 96), QRectF(self.picture(it, 96).rect()))
            if it["wins"]:
                c = QColor(self.ink)
                on = any(w["active"] for w in it["wins"])
                c.setAlphaF(1 if on else .6)
                p.setPen(Qt.NoPen)
                p.setBrush(c)
                p.drawRoundedRect(QRectF(cx - (8 if on else 2.5), self.height() - 8, 16 if on else 5, 4), 2, 2)
            if it is hot and self._grow > .5:
                self.tag(p, cx, box.top() - 10, t("All apps") if it["key"] == PAD_KEY else it["app"]["name"] if it["app"] else it["wins"][0]["title"] or it["key"])
        if not self.bounce:
            self._tick.stop()

    def flares(self, p, r):
        """Where the dock meets the screen edge it widens, like a drop on glass."""
        f = 15
        c = QColor(self.shell.theme.tint)
        for side in (-1, 1):
            x = r.left() if side < 0 else r.right() + 1
            path = QPainterPath(QPointF(x, self.height() - f))
            path.quadTo(x, self.height(), x + side * f, self.height())
            path.lineTo(x, self.height())
            path.closeSubpath()
            p.save()
            p.setClipPath(path)
            at = self.shell.local(self.mapToGlobal(QPoint(0, 0)))
            p.drawImage(QRect(int(x - f), self.height() - f, 2 * f, f), self.shell.wall, QRect(at.x() + int(x - f) - side * 20, at.y() + self.height() - f - 12, 2 * f, f))
            c.setAlphaF(self.shell.opt["tint"] / 100)
            p.fillPath(path, c)
            p.fillPath(path, QColor(255, 255, 255, 26))
            p.restore()

    def tag(self, p, cx, bottom, text):
        f = self.font_(12, QFont.Medium)
        p.setFont(f)
        w = min(p.fontMetrics().horizontalAdvance(text) + 22, self.width() - 8)
        x = max(4, min(self.width() - w - 4, cx - w / 2))
        r = QRectF(x, max(2, bottom - 24), w, 24)
        p.setPen(QPen(QColor(255, 255, 255, 70), 1))
        p.setBrush(QColor(16, 20, 28, 215))
        p.drawRoundedRect(r, 12, 12)
        p.setPen(QColor("white"))
        p.drawText(r, Qt.AlignCenter, p.fontMetrics().elidedText(text, Qt.ElideRight, int(w - 14)))

    def _ease(self, to):
        self._anim.stop()
        self._anim.setEndValue(to)
        self._anim.start()

    def enterEvent(self, e):
        self._leave.stop()
        if self._away:
            self._touch.start()
        else:
            self.held = True

    def mouseMoveEvent(self, e):
        if self._away:
            return
        first = self.mouse is None
        self.mouse = e.position().x()
        if first:
            self._mask()
            self._ease(1.0)
        self.update()

    def leaveEvent(self, e):
        self._touch.stop()
        self._leave.start()
        self._ease(0.0)
        self.mouse = None
        QTimer.singleShot(180, lambda: self.mouse is None and self._mask())

    def mouseReleaseEvent(self, e):
        it = self.hit(e.position().x())
        if not it or self._away or e.position().y() < self.ROOM - 40:
            return
        if it["key"] == PAD_KEY:
            return self.shell.open_pad()
        if e.button() == Qt.RightButton:
            return self.menu(it, e.globalPosition().toPoint())
        if e.button() == Qt.MiddleButton or not it["wins"]:
            return self.open(it)
        wins = it["wins"]
        cur = next((i for i, w in enumerate(wins) if w["active"]), None)
        if cur is None:
            self.shell.x.activate(wins[0]["id"])
        elif len(wins) == 1:
            self.shell.x.minimize(wins[0]["id"])
        else:
            self.shell.x.activate(wins[(cur + 1) % len(wins)]["id"])

    def open(self, it):
        if it["app"]:
            self.bounce[it["key"]] = time.monotonic()
            self._tick.start()
            apps.launch(it["app"])

    def menu(self, it, at):
        m = QMenu()
        a = it["app"]
        if a:
            m.addAction(t("Open a new window"), lambda: self.open(it))
            pins = self.shell.state["pins"]
            if a["id"] in pins:
                m.addAction(t("Remove from the dock"), lambda: self.shell.pin(a["id"], False))
            else:
                m.addAction(t("Keep in the dock"), lambda: self.shell.pin(a["id"], True))
        if it["wins"]:
            m.addAction(t("Close"), lambda: [self.shell.x.shut(w["id"]) for w in it["wins"]])
        QTimer.singleShot(0, self._leave.stop)          # opening the menu counts as leaving the dock
        m.aboutToShow.connect(lambda: QTimer.singleShot(200, self._leave.stop))
        m.exec(QPoint(at.x() - m.sizeHint().width() // 2, self.y() + self.ROOM - m.sizeHint().height() - 12))
        if not self.underMouse():
            self._leave.start()


class Card(Pane):
    """A card the user can drag around the desktop."""
    name, size_ = "", (0, 0)

    def __init__(self, shell):
        super().__init__(shell, 26)
        self.resize(self.size_[0] + 2 * self.PAD, self.size_[1] + 2 * self.PAD)
        self.setWindowTitle(f"KALI GLASS {self.name}")
        self.grab_ = None

    @property
    def box(self):
        return self.rect().adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)

    def place(self, default):
        g, pos = self.shell.geo, self.shell.state["pos"].get(self.name)
        if not (isinstance(pos, list) and len(pos) == 2 and all(isinstance(v, int) for v in pos)):
            pos = default
        x = max(-self.PAD, min(g.width() - self.width() + self.PAD, pos[0]))
        y = max(-self.PAD, min(g.height() - self.height() + self.PAD, pos[1]))
        self.move(g.x() + x, g.y() + y)

    def mousePressEvent(self, e):
        self.grab_ = e.globalPosition().toPoint() - self.pos() if e.button() == Qt.LeftButton and not self.pressed(e.position()) else None

    def pressed(self, at):
        """True when a button on the card took the click."""
        return False

    def mouseMoveEvent(self, e):
        if self.grab_ is not None:
            self.move(e.globalPosition().toPoint() - self.grab_)
            self.update()

    def mouseReleaseEvent(self, e):
        if self.grab_ is not None:
            self.grab_ = None
            g = self.shell.geo
            self.shell.remember(pos={**self.shell.state["pos"], self.name: [self.x() - g.x(), self.y() - g.y()]})


class Music(Card):
    name, size_ = "music", (380, 116)
    WORDS = 104                 # extra height while there are words to show

    def __init__(self, shell):
        super().__init__(shell)
        self.track, self.busy, self.art, self.art_url, self.seen = None, False, None, "", 0.0
        self.glow, self.song, self.lines, self.at, self._roll = None, None, [], -1, 0.0
        self.timer = QTimer(self, interval=2000, timeout=self.ask)
        self.timer.start()
        self.turn = 0.0
        self.spin = QTimer(self, interval=50, timeout=self.spun)
        self._scroll = QPropertyAnimation(self, b"roll", self, duration=340, easingCurve=QEasingCurve.OutCubic)
        self.ask()

    def _get(self):
        return self._roll

    def _set(self, v):
        self._roll = v
        self.update()
    roll = Property(float, _get, _set)

    @property
    def cover(self):
        b = self.box
        return QRectF(b.left() + 13, b.top() + 14, 88, 88)

    def pos(self):
        tr = self.track
        now = tr["pos"] + (time.monotonic() - self.seen if tr["playing"] else 0)
        return min(tr["length"], now) if tr["length"] else now

    def spun(self):
        if D.animations:
            self.turn = (self.turn + 1.5) % 360
            self.update(self.cover.toAlignedRect())
        if self.lines and self.track:
            now = self.pos() + .15
            at = sum(1 for sec, _ in self.lines if sec <= now) - 1
            if at != self.at:
                forward, self.at = at == self.at + 1, at
                self._scroll.stop()
                if forward and D.animations:
                    self._scroll.setStartValue(1.0)
                    self._scroll.setEndValue(0.0)
                    self._scroll.start()
                else:
                    self._set(0.0)

    def ask(self):
        if not self.busy and not self.shell.gaming:
            self.busy = True
            later(self, live.now_playing, self.got)

    def got(self, tr, err):
        self.busy, self.track, self.seen = False, tr, time.monotonic()
        self.timer.setInterval(2000 if tr else 6000)
        if tr and (tr["art"] != self.art_url or not self.art):        # browsers can name the picture before they have saved it
            self.art_url, self.art, self.glow = tr["art"], None, None
            if tr["art"].startswith("file://"):              # pictures on the web are not fetched
                from urllib.parse import unquote
                img = QImage(unquote(tr["art"][7:]))
                if not img.isNull():
                    self.art = QPixmap.fromImage(img.scaled(168, 168, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation))
                    h, sat, v, _ = img.scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0).getHsvF()
                    self.glow = QColor.fromHsvF(max(0.0, h), min(1.0, sat * 1.5), max(.55, v))
        song = (tr["title"], tr["artist"], round(tr["length"])) if tr and self.shell.opt["lyrics"] else None
        if song != self.song:
            self.song = song
            self.words([])
            if song:
                later(self, lambda: live.lyrics(*song), lambda lines, err: self.words(lines or []) if song == self.song else None)
        self.setVisible(bool(tr))
        self.spin.start() if tr and tr["playing"] and (D.animations or self.lines) and not self.shell.gaming else self.spin.stop()
        self.update()

    def words(self, lines):
        self.lines, self.at = lines, -1
        self.resize(self.width(), self.size_[1] + (self.WORDS if lines else 0) + 2 * self.PAD)
        self.update()

    def knobs(self):
        b = self.box
        return {a: QRectF(b.left() + 112 + i * 40, b.top() + 78, 30, 28) for i, a in enumerate(("Previous", "PlayPause", "Next"))}

    def pressed(self, at):
        for action, r in self.knobs().items():
            if r.adjusted(-4, -4, 4, 4).contains(at) and self.track:
                who = self.track["player"]
                later(self, lambda: live.control(who, action), lambda *_: self.ask())
                return True
        return False

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        b, tr = self.box, self.track
        self.glass(p, b)
        if not tr:
            return
        if self.glow:                    # the picture's own colour shines through the glass
            shine = QRadialGradient(self.cover.center(), b.width() * .95)
            for at, a in ((0, 120), (.5, 52), (1, 0)):
                shine.setColorAt(at, QColor(self.glow.red(), self.glow.green(), self.glow.blue(), a))
            pane = QPainterPath()
            pane.addRoundedRect(QRectF(b).adjusted(1, 1, -1, -1), self.radius, self.radius)
            p.fillPath(pane, shine)
        cover = self.cover               # the picture is a record that turns while music plays
        path, hole = QPainterPath(), QPainterPath()
        path.addEllipse(cover)
        hole.addEllipse(cover.center(), 7, 7)
        path -= hole
        p.save()
        p.translate(cover.center())
        p.rotate(self.turn)
        p.translate(-cover.center())
        p.setClipPath(path)
        if self.art:
            s = self.art.size()
            p.drawPixmap(cover, self.art, QRectF((s.width() - 168) / 2, (s.height() - 168) / 2, 168, 168))
        else:
            g = QLinearGradient(cover.topLeft(), cover.bottomRight())
            g.setColorAt(0, QColor(self.shell.theme.accent))
            g.setColorAt(1, QColor(self.shell.theme.accent2))
            p.fillPath(path, g)
            p.drawPixmap(QRectF(cover.center().x() - 12, cover.top() + 6, 24, 24), pixmap("music", "#ffffff", 24), QRectF(0, 0, 48, 48))
        p.setBrush(Qt.NoBrush)
        for r in (30, 37):               # grooves
            p.setPen(QPen(QColor(255, 255, 255, 34), 1))
            p.drawEllipse(cover.center(), r, r)
        p.setPen(QPen(QColor(255, 255, 255, 110), 1.4))
        p.drawPath(path)
        p.restore()
        x, w = b.left() + 112, b.width() - 128
        self.write(p, QRectF(x, b.top() + 13, w, 22), tr["title"], 14, QFont.DemiBold)
        self.write(p, QRectF(x, b.top() + 34, w, 18), tr["artist"], 12, dim=.8)
        if tr["length"]:
            pos = self.pos()
            line = QRectF(x, b.top() + 61, w, 4)
            c = QColor(self.ink)
            c.setAlphaF(.28)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(line, 2, 2)
            done = max(4, line.width() * pos / tr["length"])
            p.setBrush(self.ink)
            p.drawRoundedRect(QRectF(line.x(), line.y(), done, 4), 2, 2)
            p.drawEllipse(QPointF(line.x() + done, line.center().y()), 5, 5)
            clock = lambda s: f"{int(s) // 60}:{int(s) % 60:02d}"
            self.write(p, QRectF(x + 124, b.top() + 78, w - 124, 28), f"{clock(pos)} / {clock(tr['length'])}", 11, align=Qt.AlignRight | Qt.AlignVCenter, dim=.8)
        for action, r in self.knobs().items():
            c = QColor(self.ink)
            c.setAlphaF(.30 if action == "PlayPause" else .14)
            p.setPen(Qt.NoPen)
            p.setBrush(c)
            p.drawRoundedRect(r, 14, 14)
            name = {"Previous": "prev", "Next": "next"}.get(action, "pause" if tr["playing"] else "play")
            p.drawPixmap(QRectF(r.center().x() - 9, r.center().y() - 9, 18, 18), pixmap(name, self.ink.name(), 18), QRectF(0, 0, 36, 36))
        if self.lines:
            self.sing(p, QRectF(b.left() + 18, b.top() + 116, b.width() - 36, self.WORDS - 14))

    def sing(self, p, area):
        """The line being sung in the middle; the row above and below roll up as the song goes on."""
        p.save()
        p.setClipRect(area)
        step = area.height() / 3
        for k in range(-2, 3):
            i = self.at + k
            if not 0 <= i < len(self.lines):
                continue
            y = area.top() + step * (1 + k + self._roll)
            near = max(0.0, 1 - abs(k + self._roll))
            text, px = self.lines[i][1] or "♪", 13 + round(4 * near)
            f = self.font_(px, QFont.DemiBold if near > .5 else QFont.Normal)
            while px > 11 and QFontMetricsF(f).horizontalAdvance(text) > area.width():
                px -= 1
                f.setPixelSize(px)
            self.write(p, QRectF(area.x(), y, area.width(), step), text, px, f.weight(), Qt.AlignCenter, .42 + .58 * near)
        p.restore()


class Weather(Card):
    name, size_ = "weather", (380, 206)
    WORDS = {"sun": "Clear", "moon": "Clear", "cloud": "Cloudy", "fog": "Fog", "rain": "Rain", "snow": "Snow", "storm": "Thunderstorm"}

    def __init__(self, shell):
        super().__init__(shell)
        self.data, self.failed, self.where = None, False, None
        self.timer = QTimer(self, interval=30 * 60 * 1000, timeout=self.ask)
        self.minute = QTimer(self, interval=20_000, timeout=self.update)
        self.timer.start()
        self.minute.start()

    def ask(self):
        o = self.shell.opt
        self.where = (o["lat"], o["lon"])
        if o["city"]:
            later(self, lambda: live.weather(*self.where), self.got)

    def got(self, d, err):
        self.data, self.failed = d or self.data, bool(err)
        self.timer.setInterval(2 * 60 * 1000 if err else 30 * 60 * 1000)
        self.setVisible(bool(self.shell.opt["city"] and self.data))
        self.update()

    def paintEvent(self, e):
        from PySide6.QtCore import QDate, QLocale
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        b, d = self.box, self.data
        self.glass(p, b)
        loc = QLocale(QLocale.Arabic if lang() == "ar" else QLocale.English)
        day = QDate.currentDate()
        right = Qt.AlignRight | Qt.AlignVCenter
        self.write(p, QRectF(b.right() - 206, b.top() + 14, 190, 30), time.strftime("%H:%M"), 26, QFont.Light, right)
        self.write(p, QRectF(b.right() - 206, b.top() + 46, 190, 18), loc.toString(day, "dddd، d MMMM" if lang() == "ar" else "dddd, d MMMM"), 12, align=right, dim=.85)
        if not d:
            return
        p.drawPixmap(QRectF(b.left() + 16, b.top() + 12, 58, 58), pixmap(d["icon"], self.ink.name(), 58), QRectF(0, 0, 116, 116))
        self.write(p, QRectF(b.left() + 18, b.top() + 78, 130, 58), f"{d['temp']}°", 50, QFont.Light)
        self.write(p, QRectF(b.left() + 18, b.top() + 138, 130, 20), t(self.WORDS[d["icon"]]), 13, QFont.Medium)
        self.write(p, QRectF(b.left() + 18, b.top() + 160, 130, 20), self.shell.opt["city"], 12, dim=.85)
        w = 44
        for i, (hour, icon, temp) in enumerate(d["hours"]):
            x = b.right() - 14 - w * (len(d["hours"]) - i)
            mid = Qt.AlignCenter
            self.write(p, QRectF(x, b.top() + 92, w, 18), hour, 11, align=mid, dim=.8)
            p.drawPixmap(QRectF(x + w / 2 - 12, b.top() + 114, 24, 24), pixmap(icon, self.ink.name(), 24), QRectF(0, 0, 48, 48))
            self.write(p, QRectF(x, b.top() + 142, w, 18), f"{temp}°", 12, QFont.Medium, mid)


class Vitals(Card):
    """Processor, graphics card and memory as three rings, plus their heat."""
    name, size_ = "vitals", (380, 116)

    def __init__(self, shell):
        super().__init__(shell)
        self.sampler, self.now, self.busy = perf.Sampler(), None, False
        self.timer = QTimer(self, interval=3000, timeout=self.ask)
        self.timer.start()
        self.ask()

    def ask(self):
        if not self.busy and not self.shell.gaming:
            self.busy = True
            later(self, self.sampler.sample, self.got)

    def got(self, s, err):
        self.busy, self.now = False, s
        self.setVisible(bool(s))
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b, s = self.box, self.now
        self.glass(p, b)
        if not s:
            return
        g = s["gpu"] or {}
        rings = [("CPU", s["cpu"], s["temp"]), ("GPU", g.get("load"), g.get("temp")), ("RAM", s["mem"].percent, None)]
        step = b.width() / 3
        for i, (name, v, heat) in enumerate(rings):
            r = QRectF(b.left() + step * i + 16, b.top() + 30, 56, 56)
            c = QColor(self.ink)
            c.setAlphaF(.22)
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(c, 5, Qt.SolidLine, Qt.RoundCap))
            p.drawEllipse(r)
            if v:
                p.setPen(QPen(QColor(D.bad if v >= 90 else self.ink), 5, Qt.SolidLine, Qt.RoundCap))
                p.drawArc(r, 90 * 16, int(-57.6 * v))
            self.write(p, r, "–" if v is None else f"{v:.0f}", 16, QFont.Medium, Qt.AlignCenter)
            self.write(p, QRectF(r.right() + 9, r.top() + (8 if heat else 19), 46, 20), name, 13, QFont.Medium)
            if heat:
                self.write(p, QRectF(r.right() + 9, r.top() + 28, 46, 18), f"{heat:.0f}°", 12, dim=.8)


class Earth(Card):
    """The Earth with the server you play on, or the nearest server city. Reads only what the server finder wrote down."""
    name, size_ = "earth", (380, 176)

    def __init__(self, shell):
        super().__init__(shell)
        self.now, self.near, self.key = None, None, 0
        self.timer = QTimer(self, interval=5000, timeout=self.ask)
        self.timer.start()
        self.ask()

    def ask(self):
        known = {k: v["ms"] for k, v in regions.known().items() if v["ms"] is not None}
        near = min(known, key=known.get, default=None)
        at = next((c for c in regions.shipped() if c["city"] == near), None)
        new = servers.playing(), at and {**at, "ms": known[near]}, (self.shell.opt["lat"], self.shell.opt["lon"])
        if new != self.key:
            self.key, (self.now, self.near, _) = new, new
            self.setVisible(bool(self.now or self.near))
            self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        b, s = self.box, self.now or self.near
        self.glass(p, b)
        if not s:
            return
        o = self.shell.opt
        me, at = (o["lat"], o["lon"]) if o["city"] else None, tuple(s["at"])
        globe.paint(p, QRectF(b.left() + 8, b.top() + 8, 160, 160), at[0] * .7, at[1], [{**s, "at": at}], me, at, .35, names=0)
        x, w = b.left() + 182, b.width() - 198
        self.write(p, QRectF(x, b.top() + 26, w, 20), (self.now["name"] or "Roblox") if self.now else t("Nearest Roblox servers"), 13, QFont.Medium)
        self.write(p, QRectF(x, b.top() + 50, w, 30), s["city"], 20, QFont.Medium)
        if s["ms"] is not None:
            self.write(p, QRectF(x, b.top() + 88, w, 50), f"\u200e{s['ms']} ms", 38, QFont.Light)


class Shell:
    """Owns the panes and tells them when windows, wallpaper, options or the screen change."""

    def __init__(self, app):
        self.app, self.x, self.split = app, X(), False
        self.backend = desktop.detect()
        self.stamp, self.wall_key, self.wall = 0, None, QImage(8, 8, QImage.Format_RGB32)
        self.panel = self.dock = self.music = self.weather = self.vitals = self.earth = self.quick = self.island = self.pad = None
        self.games, self.key = set(), None
        self.held, self.bare = None, 0
        self.gaming = False           # a full-screen window is in front, so nothing here needs to work
        self.load()
        self.apps = apps.installed()
        if not self.state["seeded"]:
            self.remember(pins=apps.default_pins(self.apps), seeded=True)
        self._soon = QTimer(interval=90, singleShot=True, timeout=self.sync)
        self._look = QTimer(interval=400, singleShot=True, timeout=self.reload)
        self.watch = QFileSystemWatcher()
        for d in (config_dir(), config_home() / "xfce4/xfconf/xfce-perchannel-xml", *[f for f in apps.folders() if f.is_dir()]):
            if d.is_dir():
                self.watch.addPath(str(d))
        self.watch.directoryChanged.connect(lambda *_: self._look.start())
        self.pulse = QTimer(interval=1500, timeout=lambda: (self.sync_panel(), self.watch_glass()))        # panel groups grow and shrink without telling the root window
        self.note = QSocketNotifier(self.x.watch_root(), QSocketNotifier.Read)
        self.note.activated.connect(self._event)
        self.pulse.start()
        for s in app.screens():
            s.geometryChanged.connect(lambda *_: self._look.start())
        app.screenAdded.connect(lambda *_: self._look.start())
        app.screenRemoved.connect(lambda *_: self._look.start())
        self.reload()

    def _event(self, *_):
        if self.x.drain():
            self._soon.start()

    def load(self):
        self.opt, self.state, s = shellctl.options(), shellctl.state(), Settings()
        everything = themes.load_all()
        self.theme = themes.in_mode(everything.get(s["theme"]) or everything["abyss"], s["mode"])
        set_language(s["language"])
        D.load(self.theme)

    def open_quick(self):
        from .quick import Quick
        if self.opt["quick"]:
            self.quick = self.quick or Quick(self)
            self.quick.toggle()

    def open_pad(self):
        from .launchpad import Launchpad
        self.pad = self.pad or Launchpad(self)
        self.pad.toggle()

    def remember(self, **kw):
        shellctl.save_state(**kw)
        self.state = shellctl.state()

    def pin(self, app, on):
        pins = [p for p in self.state["pins"] if p != app]
        self.remember(pins=pins + [app] if on else pins)
        self.sync()

    def local(self, at):
        return at - self.geo.topLeft()

    def reload(self):
        """Look at everything again; repaint only what changed."""
        self.load()
        self.apps = apps.installed()
        screen = self.app.primaryScreen()
        self.geo = screen.geometry()
        if self.backend.id == "xfce":
            self.backend.refresh()
            path, style = self.backend.current_wallpaper(screen.name())
            name = self.backend.get("xsettings:/Net/IconThemeName")
            if name and QIcon.themeName() != name:
                QIcon.setThemeName(name)
                if self.dock:
                    self.dock.icons.clear()
        else:
            path, style = "", 5
        try:
            mtime = os.stat(path).st_mtime if path else 0
        except OSError:
            mtime = 0
        key = (path, style, mtime, self.geo.getRect())
        if key != self.wall_key:
            self.wall_key = key
            self.wall = lens.wallpaper_image(path, self.geo.width(), self.geo.height(), style)
            self.stamp += 1
        o, self.split = self.opt, panel.is_split()          # asked only here, because every answer costs a process
        if o["panel"] and self.split:
            strip = self.wall.copy(0, 0, self.wall.width(), panel.HEIGHT).scaled(1, 1, Qt.IgnoreAspectRatio, Qt.SmoothTransformation).pixelColor(0, 0)
            ink = "#101820" if strip.lightnessF() > .62 else "#ffffff"
            if ink != panel.current_ink():
                panel.write_css(ink)
                panel.restart_panel()
        self.panel = self._have(self.panel, o["panel"], PanelGlass)
        from .island import Island
        self.island = self._have(self.island, o["panel"] and o["island"] and self.split, Island)
        self.dock = self._have(self.dock, o["dock"], Dock)
        self.music = self._have(self.music, o["media"], Music)
        self.weather = self._have(self.weather, o["weather"], Weather)
        self.vitals = self._have(self.vitals, o["vitals"], Vitals)
        self.earth = self._have(self.earth, o["earth"], Earth)
        if o["quick"] != self.key and self.backend.id == "xfce":
            self.key = o["quick"]
            shellctl.set_key(self.key)
        y = 62
        for card, there in ((self.weather, bool(o["city"])), (self.vitals, True), (self.earth, bool(self.earth and self.earth.isVisible())), (self.music, True)):
            if card:
                card.place([self.geo.width() - card.width() - 12, y])
                y += card.height() - 16 if there else 0
        if self.weather:
            if not o["city"]:
                self.weather.hide()
            if self.weather.where != (o["lat"], o["lon"]):
                self.weather.data = None
                self.weather.ask()
        self.sync()
        for v in (self.panel, self.dock, self.music, self.weather, self.vitals, self.earth, self.island):
            if v:
                v.update()

    def _have(self, pane, wanted, cls):
        if wanted and not pane:
            return cls(self)
        if pane and not wanted:
            pane.close()
            pane.deleteLater()
            return None
        return pane

    def sync(self):
        everything = self.x.windows()
        gaming = any(w["fullscreen"] and w["active"] for w in everything)
        if gaming != self.gaming:
            self.gaming = gaming
            self.pulse.stop() if gaming else self.pulse.start()
            if gaming and self.music:
                self.music.spin.stop()
        self.hold(everything)
        self.fill_screen(everything)
        if self.dock:
            self.dock.sync([w for w in everything if w["type"].endswith(("NORMAL", "DIALOG")) and not w["skip"]])
        self.sync_panel(everything)

    def fill_screen(self, everything):
        """Full screen for a Roblox window that just appeared, whichever program opened it."""
        now = {w["id"] for w in everything if roblox.is_game(w)}
        if now - self.games:
            later(self.app, roblox.fullscreen_when_open, lambda *_: None)          # does nothing when both of its settings are off
        self.games = now

    def renew(self):
        """Fetch a newer version and go on as it, so nothing has to be downloaded by hand. Never during a game."""
        def done(v, err):
            if update.installed() and not self.gaming:
                log.info("the glass shell goes on as %s", update.have())
                self.x.close()
                update.hand_over(["--shell"])
        if Settings()["auto_update"] and not self.gaming:
            later(self.app, update.auto, done)

    def hold(self, everything):
        """With two monitors, a full-screen game would drop behind the panel whenever something on the other one is clicked. Keep it in front."""
        def here(w):
            r = self.x.rect(w["id"])
            return bool(r) and self.geo.contains(QPoint(r[0] + r[2] // 2, r[1] + r[3] // 2))
        game = next((w["id"] for w in everything if w["fullscreen"] and not w["hidden"] and here(w)), None)
        front = next((w for w in everything if w["active"]), None)
        want = game if game and front and front["id"] != game and front["type"] != DOCK and not here(front) else None
        if want != self.held:
            for win, on in ((self.held, False), (want, True)):
                if win:
                    self.x.above(win, on)
            self.held = want

    def watch_glass(self):
        """See-through windows turn black when nothing blends them. Put XFCE's own compositing back if the blending program is gone."""
        self.bare = 0 if self.x.composited() else self.bare + 1
        if self.bare == 3 and self.backend.id == "xfce" and not effects.ours():
            log.warning("no compositor is running, turning XFCE's on")
            effects.blend(self.backend)

    def sync_panel(self, everything=None):
        if not self.panel:
            return
        g, found = self.geo, []
        for w in everything or self.x.windows():
            if w["type"] == DOCK and "xfce4-panel" in [c.lower() for c in w["cls"]]:
                r = self.x.rect(w["id"])
                if r and r[1] - g.y() < 4 and r[3] <= panel.HEIGHT + 4 and r[2] > 8 and g.contains(QPoint(r[0], r[1] + 2)):
                    found.append(r)
        self.panel.sync(sorted(found) if self.split else [])
        if self.island:
            self.island.look()

    def window_icon(self, win):
        """The largest icon a window carries itself."""
        data, i, best = self.x.prop(win, "_NET_WM_ICON") or [], 0, None
        while i + 2 < len(data):
            w, h = data[i], data[i + 1]
            if not 0 < w <= 512 or not 0 < h <= 512 or i + 2 + w * h > len(data):
                break
            if best is None or w > best[0]:
                best = w, h, i + 2
            i += 2 + w * h
        if not best:
            return None
        w, h, at = best
        raw = b"".join((v & 0xFFFFFFFF).to_bytes(4, "little") for v in data[at:at + w * h])
        return QImage(raw, w, h, w * 4, QImage.Format_ARGB32).copy()


def main():
    lock = open(config_dir() / "shell.lock", "w") if config_dir().is_dir() or not config_dir().mkdir(parents=True, exist_ok=True) else None
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return 0                                  # already running
    os.environ["QT_ENABLE_HIGHDPI_SCALING"] = "0"           # everything here is measured in real screen pixels
    os.environ["QT_QPA_PLATFORM"] = "xcb"
    for _ in range(16):                           # at login the window manager may still be starting
        if desktop.compositor_running():
            break
        time.sleep(.5)
    else:
        if not effects.blend(desktop.detect())[0] or not desktop.compositor_running():
            log.error("glass shell: no compositor")
            return 1
    effects.refresh(desktop.detect(), Settings()["picom"])
    app = QApplication(["kali-glass-shell"])
    app.setDesktopFileName("kali-glass-shell")
    app.setQuitOnLastWindowClosed(False)
    app.setStyle("Fusion")
    load_fonts()
    QIcon.setFallbackThemeName("hicolor")
    QIcon.setFallbackSearchPaths([*QIcon.fallbackSearchPaths(), "/usr/share/pixmaps"])
    QIcon.setThemeSearchPaths([*QIcon.themeSearchPaths(), "/var/lib/flatpak/exports/share/icons", str(data_home() / "flatpak/exports/share/icons")])
    shell = Shell(app)
    app.setStyleSheet(D.qss())
    ear, mouth = socket.socketpair()              # a signal writes its number here, which wakes Qt at once
    mouth.setblocking(False)
    signal.set_wakeup_fd(mouth.fileno())
    for n in (signal.SIGTERM, signal.SIGUSR1):
        signal.signal(n, lambda *_: None)
    wake = QSocketNotifier(ear.fileno(), QSocketNotifier.Read)
    wake.activated.connect(lambda *_: [app.quit() if n == signal.SIGTERM else shell.open_quick() for n in ear.recv(64) if n in (signal.SIGTERM, signal.SIGUSR1)])
    if shell.state["night"]:
        shell.remember(night=False)               # the colours went back at logout
    if shell.opt["panel"] and not (shell.split and panel.hidden() == shellctl.hidden(shell.opt)):
        panel.split(hide=shellctl.hidden(shell.opt))
        QTimer.singleShot(1500, shell.reload)
    QTimer.singleShot(60_000, shell.renew)
    again = QTimer(interval=3600 * 1000, timeout=shell.renew)
    again.start()
    log.info("glass shell started")
    return app.exec()

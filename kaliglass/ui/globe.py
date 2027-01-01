"""The Earth, drawn from real coastlines, with Roblox's server cities on it."""
import functools
import json
import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPolygonF, QRadialGradient
from PySide6.QtWidgets import QWidget

from ..core.util import ASSETS
from .glass import FONT, D
from .i18n import t


def ball(lat, lon):
    a, b = math.radians(lat), math.radians(lon)
    return math.cos(a) * math.sin(b), math.sin(a), math.cos(a) * math.cos(b)


@functools.lru_cache(1)
def land():
    """Coastlines as points on a ball of radius 1. Natural Earth, public domain."""
    d = json.loads((ASSETS / "land.json").read_text("utf-8"))
    return [([ball(r[i + 1], r[i]) for i in range(0, len(r), 2)], lake) for lake in (False, True) for r in d["lakes" if lake else "rings"]]


class View:
    """Looks at one spot of the Earth: ball points -> (x, y, how much they face us)."""

    def __init__(self, lat, lon):
        a, b = math.radians(lat), math.radians(lon)
        self.sa, self.ca, self.sb, self.cb = math.sin(a), math.cos(a), math.sin(b), math.cos(b)

    def __call__(self, p):
        x, y, z = p
        u, w = x * self.cb - z * self.sb, x * self.sb + z * self.cb
        return u, w * self.sa - y * self.ca, w * self.ca + y * self.sa          # y grows downwards, as on the screen


RIM = QPainterPath()
RIM.addEllipse(QPointF(), 1, 1)


def outline(view, ring):
    """One coast as seen from here. What lies behind the horizon slides along the rim, so the shape stays closed. None when all of it is behind."""
    sa, ca, sb, cb = view.sa, view.ca, view.sb, view.cb
    out, seen, behind, was, total = [], False, False, None, 0.0
    for x, y, z in (*ring, ring[0]):
        w = x * sb + z * cb
        u, v, d = x * cb - z * sb, w * sa - y * ca, w * ca + y * sa
        now = math.atan2(v, u)
        turn = 0.0 if was is None else (now - was + math.pi) % math.tau - math.pi
        total += turn
        if d >= 0:
            out.append(QPointF(u, v))
            seen, behind = True, False
        else:
            if behind:
                n = int(abs(turn) / .12) + 1
                out += [QPointF(math.cos(was + turn * k / n), math.sin(was + turn * k / n)) for k in range(1, n)]
            out.append(QPointF(math.cos(now), math.sin(now)))
            behind = True
        was = now
    if not seen:
        return None
    path = QPainterPath()
    path.addPolygon(QPolygonF(out))
    path.closeSubpath()
    path.setFillRule(Qt.WindingFill)
    return RIM.subtracted(path) if total > 3 else path     # this land holds the point right behind the Earth: the inside is on the other side


def tone(ms):
    return D.sub if ms is None else D.ok if ms < 60 else D.warn if ms < 120 else D.bad


def paint(p, box, lat, lon, marks=(), me=None, to=None, beat=0.0, names=3):
    """marks: [{city, at, ms}] nearest first. me and to are (lat, lon); a light travels between them. Returns {city: spot} of what can be seen."""
    c, r = box.center(), min(box.width(), box.height()) / 2 - 10
    p.save()
    p.setRenderHint(QPainter.Antialiasing)
    p.translate(c)
    halo = QRadialGradient(0, 0, r + 10)
    for at, a in ((r / (r + 10) - .02, 0), (r / (r + 10), 120), (1, 0)):
        halo.setColorAt(at, QColor(120, 190, 255, a))
    p.setPen(Qt.NoPen)
    p.setBrush(halo)
    p.drawEllipse(QPointF(), r + 10, r + 10)
    sea = QRadialGradient(-r * .35, -r * .45, r * 1.6)
    for at, col in ((0, "#3f8fd6"), (.45, "#17508f"), (1, "#071b38")):
        sea.setColorAt(at, QColor(col))
    p.setBrush(sea)
    p.drawEllipse(QPointF(), r, r)
    view = View(lat, lon)
    p.save()
    p.scale(r, r)
    soil = QRadialGradient(-.35, -.45, 1.6)
    for at, col in ((0, "#a8e08a"), (.5, "#4f9a5c"), (1, "#173f35")):
        soil.setColorAt(at, QColor(col))
    p.setPen(QPen(QColor(220, 255, 225, 90), .006))
    for ring, lake in land():
        if shape := outline(view, ring):
            p.setBrush(QColor("#17508f") if lake else soil)
            p.drawPath(shape)
    p.restore()
    shine = QLinearGradient(-r, -r, r * .6, r * .8)          # glass over it: light above, shade below
    for at, a in ((0, 90), (.35, 12), (.6, 0)):
        shine.setColorAt(at, QColor(255, 255, 255, a))
    shine.setColorAt(1, QColor(0, 0, 0, 110))
    p.setPen(QPen(QColor(255, 255, 255, 110), 1.2))
    p.setBrush(shine)
    p.drawEllipse(QPointF(), r, r)

    if me and to and me != to:
        a, b = ball(*me), ball(*to)
        ang = math.acos(max(-1, min(1, sum(x * y for x, y in zip(a, b))))) or 1e-6
        way = []
        for k in range(41):
            f = k / 40
            i, j = math.sin((1 - f) * ang) / math.sin(ang), math.sin(f * ang) / math.sin(ang)
            up = 1 + .22 * math.sin(math.pi * f) * min(1, ang)
            x, y, d = view([(u * i + v * j) * up for u, v in zip(a, b)])
            way.append((QPointF(x * r, y * r), d > 0 or math.hypot(x, y) > 1))
        path, on = QPainterPath(), False
        for pt, ok in way:
            path.lineTo(pt) if on and ok else path.moveTo(pt)
            on = ok
        p.setBrush(Qt.NoBrush)
        for wide, a in ((6, 50), (2, 230)):
            p.setPen(QPen(QColor(255, 255, 255, a), wide, Qt.SolidLine, Qt.RoundCap))
            p.drawPath(path)
        pt, ok = way[int(beat * 40) % 41]
        if ok:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor("white"))
            p.drawEllipse(pt, 4, 4)

    spots, taken, home = {}, [], view(ball(*me)) if me else (0, 0, -1)
    here = QRectF(home[0] * r - 7, home[1] * r - 7, 14, 14) if home[2] > 0 else QRectF()          # names keep clear of your own place
    font = QFont(FONT)
    font.setPixelSize(12)
    font.setWeight(QFont.Medium)
    p.setFont(font)
    for m in sorted(marks, key=lambda m: to is None or tuple(m["at"]) != tuple(to)):          # the chosen city gets its name first
        x, y, d = view(ball(*m["at"]))
        if d < .05:
            continue
        pt, col, target = QPointF(x * r, y * r), QColor(tone(m.get("ms")) if m.get("n") != 0 else "#8b97a5"), to is not None and tuple(m["at"]) == tuple(to)
        spots[m["city"]] = pt + c
        if target:
            ring_ = QColor(col)
            ring_.setAlphaF(1 - beat)
            p.setPen(QPen(ring_, 2))
            p.setBrush(Qt.NoBrush)
            p.drawEllipse(pt, 5 + 13 * beat, 5 + 13 * beat)
        p.setPen(QPen(QColor(255, 255, 255, 230), 1.2))
        p.setBrush(col)
        size = 5.5 if target else 4 if m.get("n") != 0 else 2.5
        p.drawEllipse(pt, size, size)
        if names and (len(taken) < names and m.get("n") != 0 or target):
            words = m["city"] + (f"  \u200e{m['ms']} ms" if m.get("ms") is not None else "")
            tag = QRectF(p.fontMetrics().boundingRect(words)).adjusted(-7, -3, 7, 3)
            for side in (1, -1) if x < .35 else (-1, 1):
                tag.moveCenter(pt + QPointF(side * (tag.width() / 2 + 10), -4))
                if free := box.translated(-c).contains(tag) and not any(tag.intersects(o) for o in [here, *taken]):
                    break
            if free:
                taken.append(tag)
                p.setPen(Qt.NoPen)
                p.setBrush(QColor(6, 16, 32, 175))
                p.drawRoundedRect(tag, 9, 9)
                p.setPen(QColor("white"))
                p.drawText(tag, Qt.AlignCenter, words)
    if home[2] > 0:
        p.setPen(QPen(QColor("#10161d"), 1.5))
        p.setBrush(QColor("white"))
        p.drawEllipse(QPointF(home[0] * r, home[1] * r), 4.5, 4.5)
    p.restore()
    return spots


class Globe(QWidget):
    """Turns by itself, can be dragged, and tells which city was clicked."""
    picked = Signal(str)

    def __init__(self, size=300):
        super().__init__()
        self.setMinimumSize(size, size)
        self.setAccessibleName(t("Earth with Roblox's server cities"))
        self.setCursor(Qt.OpenHandCursor)
        self.lat, self.lon, self.beat, self.marks, self.me, self.to = 20.0, 20.0, 0.0, [], None, None
        self.goal, self.held, self.spots = None, None, {}
        self.clock = QTimer(self, interval=45, timeout=self.step)
        D.changed.connect(self.update)

    def show_marks(self, marks, me=None, to=None):
        self.marks, self.me, self.to = marks, me, to
        if aim := to or me:
            a, b = ball(*aim), ball(*(me or aim))
            x, y, z = (u + v for u, v in zip(a, b))              # look at the middle of the way
            self.goal = math.degrees(math.atan2(y, math.hypot(x, z))) * .8, math.degrees(math.atan2(x, z))
        self.update()

    def showEvent(self, e):
        super().showEvent(e)
        if D.ms(1):
            self.clock.start()

    def hideEvent(self, e):
        self.clock.stop()
        super().hideEvent(e)

    def step(self):
        if self.window().isMinimized() or not self.window().isActiveWindow():      # nobody looks, or a game is in front
            return
        self.beat = (self.beat + .024) % 1
        if self.held is None:
            if self.goal:
                turn = (self.goal[1] - self.lon + 180) % 360 - 180
                self.lat += (self.goal[0] - self.lat) * .08
                self.lon += turn * .08
            else:
                self.lon += .18
        self.update()

    def paintEvent(self, e):
        self.spots = paint(QPainter(self), QRectF(self.rect()), self.lat, self.lon, self.marks, self.me, self.to, self.beat)

    def mousePressEvent(self, e):
        self.held = e.position(), False
        self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, e):
        if self.held:
            d = e.position() - self.held[0]
            if self.held[1] or d.manhattanLength() > 4:
                k = 120 / min(self.width(), self.height())
                self.lon, self.lat = self.lon - d.x() * k, max(-75, min(75, self.lat + d.y() * k))
                self.held, self.goal = (e.position(), True), None
                self.update()

    def mouseReleaseEvent(self, e):
        self.setCursor(Qt.OpenHandCursor)
        if self.held and not self.held[1]:
            near = min(self.spots.items(), key=lambda s: (s[1] - e.position()).manhattanLength(), default=None)
            if near and (near[1] - e.position()).manhattanLength() < 24:
                self.picked.emit(near[0])
        self.held = None

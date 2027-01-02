"""Two moving pieces of glass for the Roblox page: a tank of liquid that takes files, and the live ping of the nearest cities."""
import math
import time

from PySide6.QtCore import QPointF, QRectF, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QFont, QLinearGradient, QPainter, QPainterPath, QPen
from PySide6.QtWidgets import QAbstractButton, QSizePolicy, QWidget

from .glass import D, alpha
from .i18n import t
from .icons import pixmap


class _Alive:
    """Redraws while it can be seen in the window in front, and rests otherwise."""

    def live_on(self, step):
        self.began = time.monotonic()
        self.beat = QTimer(self, interval=33, timeout=lambda: self.isVisible() and self.window().isActiveWindow() and D.animations and (step(), self.update()))
        self.beat.start()

    def now(self):
        return time.monotonic() - self.began if D.animations else 0


class Tank(_Alive, QAbstractButton):
    """A tank of liquid. Drop a file on it, or press it to choose one. The liquid rises while a file hovers and swings while it works."""
    dropped = Signal(str)

    def __init__(self, title, about):
        super().__init__()
        self.title, self.about, self.level, self.over, self.busy = title, about, .30, False, False
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(title)
        self.setAccessibleDescription(about)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.live_on(self.step)

    def sizeHint(self):
        return QSize(420, 118)

    def work(self, on, title=""):
        self.busy = on
        self.title = title or self.accessibleName()
        self.setEnabled(not on)
        self.update()

    def step(self):
        want = .55 + .25 * math.sin(self.now() * 2.2) if self.busy else .78 if self.over else .42 if self.underMouse() else .30
        self.level += (want - self.level) * .10

    # --- files --------------------------------------------------------------
    @staticmethod
    def file_in(e):
        return next((u.toLocalFile() for u in e.mimeData().urls() if u.isLocalFile()), "")

    def dragEnterEvent(self, e):
        if self.file_in(e) and self.isEnabled():
            self.over = True
            e.acceptProposedAction()

    def dragLeaveEvent(self, e):
        self.over = False

    def dropEvent(self, e):
        self.over = False
        e.acceptProposedAction()
        self.dropped.emit(self.file_in(e))

    # --- drawing ------------------------------------------------------------
    def paintEvent(self, e):
        p, r, now = QPainter(self), QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), self.now()
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        shape = QPainterPath()
        shape.addRoundedRect(r, D.radius, D.radius)
        p.fillPath(shape, alpha(D.line, .05))
        p.save()
        p.setClipPath(shape)
        high = 4 + 5 * self.level
        for n, (speed, long, a) in enumerate(((1.1, 190, .20), (-1.5, 140, .26), (2.0, 230, .34))):
            path, x = QPainterPath(QPointF(r.left(), r.bottom())), r.left()
            top = r.bottom() - r.height() * self.level + n * 4
            while x <= r.right() + 6:
                path.lineTo(x, top + high * math.sin(x / long * 6.283 + now * speed + n * 2))
                x += 6
            path.lineTo(r.right(), r.bottom())
            fill = QLinearGradient(0, top - 8, 0, r.bottom())
            fill.setColorAt(0, alpha("#ffffff", a))
            fill.setColorAt(.14, alpha(D.accent, a))
            fill.setColorAt(1, alpha(D.accent, a * .55))
            p.fillPath(path, fill)
        p.setPen(Qt.NoPen)
        for n in range(9):                       # bubbles, each on its own way up
            k = (now * (.10 + .03 * (n % 4)) * (3 if self.busy else 1) + n * .37) % 1
            size, x = 2 + n % 4, r.left() + r.width() * ((n * .618) % 1) + 7 * math.sin(now * 1.4 + n)
            y = r.bottom() - r.height() * self.level * k
            p.setBrush(alpha("#ffffff", .30 * math.sin(k * math.pi)))
            p.drawEllipse(QPointF(x, y), size, size)
        sweep = r.left() - 120 + (now * 130) % (r.width() * 2.4)          # a reflection that passes now and then
        shine = QLinearGradient(sweep, r.top(), sweep + 110, r.top() + 46)
        for at, a in ((0, 0), (.5, .17), (1, 0)):
            shine.setColorAt(at, alpha("#ffffff", a))
        p.fillRect(r, shine)
        p.restore()
        pen = QPen(alpha(D.ink if self.over or self.hasFocus() else D.line, .9 if self.over or self.hasFocus() else .38), 1.6)
        pen.setDashPattern([7, 5])
        pen.setDashOffset(-now * 9)
        p.setPen(pen)
        p.setBrush(Qt.NoBrush)
        p.drawRoundedRect(r, D.radius, D.radius)
        pic, lift = pixmap("import", D.text, 26), 3 * math.sin(now * 2.4)
        p.drawPixmap(QPointF(r.center().x() - 13, r.top() + 14 - lift - (5 if self.over else 0)), pic)
        f = QFont(self.font())
        f.setPixelSize(15)
        f.setWeight(QFont.DemiBold)
        p.setFont(f)
        p.setPen(alpha(D.text, 1))
        p.drawText(QRectF(r.left() + 14, r.top() + 46, r.width() - 28, 24), Qt.AlignCenter, self.title)
        f.setPixelSize(12)
        f.setWeight(QFont.Normal)
        p.setFont(f)
        p.setPen(alpha(D.text, .82))
        p.drawText(QRectF(r.left() + 14, r.top() + 70, r.width() - 28, 38), Qt.AlignHCenter | Qt.AlignTop | Qt.TextWordWrap, self.about)


class Race(_Alive, QWidget):
    """The nearest cities as tubes of liquid: the fuller, the nearer. The numbers glide to each new measurement."""
    ROW = 34

    def __init__(self):
        super().__init__()
        self.rows = {}                       # {city: [ms shown, ms measured, place shown, place]}
        self.live_on(self.step)

    def put(self, found):
        """[(city, ms)], nearest first."""
        self.rows = {c: [self.rows.get(c, [ms])[0], ms, self.rows[c][2] if c in self.rows else len(found), n] for n, (c, ms) in enumerate(found)}
        if not D.animations:
            self.step(1)
        self.setFixedHeight(self.ROW * len(found))
        self.setAccessibleName(", ".join(f"{t(c)} {ms} ms" for c, ms in found))
        self.update()

    def step(self, k=.14):
        for r in self.rows.values():
            r[0] += (r[1] - r[0]) * k
            r[2] += (r[3] - r[2]) * k

    def paintEvent(self, e):
        p, now, back, w = QPainter(self), self.now(), self.layoutDirection() == Qt.RightToLeft, self.width()
        p.setRenderHints(QPainter.Antialiasing)
        side = lambda x, wide: w - x - wide if back else x
        f = QFont(self.font())
        f.setPixelSize(13)
        for city, (ms, _, at, place) in self.rows.items():
            y = at * self.ROW
            hue = D.ok if ms < 60 else D.warn if ms < 120 else D.bad
            f.setWeight(QFont.DemiBold if place == 0 else QFont.Normal)
            p.setFont(f)
            p.setPen(alpha(D.text, 1))
            p.drawText(QRectF(side(0, 130), y, 130, self.ROW), Qt.AlignVCenter | (Qt.AlignRight if back else Qt.AlignLeft) | Qt.AlignAbsolute, p.fontMetrics().elidedText(city, Qt.ElideRight, 126))
            p.setPen(alpha(hue, 1))
            p.drawText(QRectF(side(w - 62, 62), y, 62, self.ROW), Qt.AlignVCenter | (Qt.AlignLeft if back else Qt.AlignRight) | Qt.AlignAbsolute, f"\u200e{round(ms)} ms")
            wide = max(40.0, w - 130 - 74)
            tube = QRectF(side(136, wide), y + self.ROW / 2 - 7, wide, 14)
            glass = QPainterPath()
            glass.addRoundedRect(tube, 7, 7)
            p.fillPath(glass, alpha(D.line, .09))
            p.save()
            p.setClipPath(glass)
            full = wide * max(.06, min(1, 1 - ms / 260))
            path, n = QPainterPath(QPointF(tube.left() - 2, tube.bottom() + 2)), 0
            while n <= 16:                      # the surface at the open end swings
                yy = tube.bottom() - 14 * n / 16
                path.lineTo(tube.left() + full + 3 * math.sin(now * 4 + n * .5 + place), yy)
                n += 1
            path.lineTo(tube.left() - 2, tube.top() - 2)
            path.closeSubpath()
            if back:
                p.translate(2 * tube.center().x(), 0)
                p.scale(-1, 1)
            p.fillPath(path, alpha(hue, .75))
            glint = tube.left() + (now * (260 - min(ms, 220)) * .9 + place * 60) % (full + 60) - 30          # faster where the way is shorter
            g = QLinearGradient(glint, 0, glint + 46, 0)
            for s, a in ((0, 0), (.5, .55), (1, 0)):
                g.setColorAt(s, alpha("#ffffff", a))
            p.fillPath(path, g)
            p.fillRect(QRectF(tube.left(), tube.top() + 2, tube.width(), 3), alpha("#ffffff", .20))
            p.restore()
            p.setPen(QPen(alpha("#ffffff" if D.dark else D.line, .28), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(tube, 7, 7)

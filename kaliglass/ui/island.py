"""The glass island in the middle of the top edge: time, date, weather, the ping of the Roblox server you are on, and the song that plays."""
import time

from PySide6.QtCore import Property, QDate, QEasingCurve, QLocale, QPointF, QPropertyAnimation, QRect, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QPainter, QPainterPath, QRegion

from ..core import live, panel, quick, servers
from .glass import D, later
from .i18n import lang
from .icons import pixmap
from .shell import Pane

GAP, EDGE, TALL = 18, 20, panel.HEIGHT - panel.TOP
ORDER = ("date", "weather", "time", "ping", "music", "vol")
FIRST = ("vol", "time", "ping", "music", "weather", "date")          # what stays when there is little room


def fit(widths, room):
    """The parts that fit beside each other, in the order they are shown."""
    used, out = 2 * EDGE - GAP, []
    for k in FIRST:
        if k in widths and used + widths[k] + GAP <= room:
            out.append(k)
            used += widths[k] + GAP
    return [k for k in ORDER if k in out], used


class Island(Pane):
    def __init__(self, shell):
        super().__init__(shell, TALL // 2, below=False)
        self.setWindowTitle("KALI GLASS island")
        self.parts, self.said, self._wide, self.mid = [], {}, 0.0, 0
        self.vol, self.turns, self.busy = None, 0, False
        self.grow = QPropertyAnimation(self, b"wide", self, duration=260, easingCurve=QEasingCurve.OutBack)
        self.beat = QTimer(self, interval=110, timeout=self.update)
        self.tick = QTimer(self, interval=1000, timeout=self.look)
        self.tick.start()
        self.fade = QTimer(self, interval=1400, singleShot=True, timeout=self.calm)

    def _get(self):
        return self._wide

    def _set(self, v):
        self._wide = v
        self.setMask(QRegion(self.pill().adjusted(-self.PAD, -panel.TOP, self.PAD, self.PAD)))          # clicks beside the pill reach what is below
        self.update()
    wide = Property(float, _get, _set)

    def pill(self):
        return QRect(round(self.mid - self._wide / 2), panel.TOP, round(self._wide), TALL)

    # --- what there is to say ------------------------------------------------
    def words(self):
        s, out = self.shell, {"time": time.strftime("%H:%M")}
        day = QDate.currentDate()
        out["date"] = QLocale(QLocale.Arabic if lang() == "ar" else QLocale.English).toString(day, "ddd d MMM")
        if s.weather and s.weather.data and s.opt["city"]:
            out["weather"] = f"{s.weather.data['temp']}°"
        on = servers.playing()
        if on and on["ms"] is not None:
            out["ping"] = f"{on['ms']} ms"
        if s.music and s.music.track:
            out["music"] = s.music.track["title"]
        return {"vol": f"{self.vol}%", "time": out["time"]} if self.vol is not None else out

    def width_of(self, k, text):
        w = QFontMetricsF(self.style_of(k)).horizontalAdvance(text)
        return round({"weather": 22 + w, "ping": 14 + w, "music": 32 + min(w, 150) + 22, "vol": 128 + w}.get(k, w)) + 1

    def style_of(self, k):
        return self.font_(15 if k == "time" else 13, {"time": QFont.DemiBold, "date": QFont.Normal}.get(k, QFont.Medium))

    def look(self):
        """Ask again what to show, and grow or shrink to it between the two panel groups."""
        s = self.shell
        pills = s.panel.pills if s.panel else []
        if s.gaming or not pills:
            return self.setVisible(False) if not pills else None
        g, half = s.geo, s.geo.width() // 2
        left = max((r.right() + 1 for r in pills if r.center().x() < half), default=0) + 10
        right = min((r.left() for r in pills if r.center().x() >= half), default=g.width()) - 10
        self.said = self.words()
        parts, wide = fit({k: self.width_of(k, v) for k, v in self.said.items()}, right - left)
        if not parts:
            return self.hide()
        self.setGeometry(g.x(), g.y(), g.width(), panel.HEIGHT + 24)
        mid = min(max(half, left + wide / 2), right - wide / 2)
        if (parts, wide, mid) != (self.parts, self.grow.endValue(), self.mid):
            self.parts, self.mid = parts, mid
            self.grow.stop()
            self.grow.setEndValue(float(wide))
            if D.animations and self._wide:
                self.grow.start()
            else:
                self._set(float(wide))
        tr = s.music.track if s.music else None
        self.beat.start() if "music" in parts and tr and tr["playing"] and D.animations else self.beat.stop()
        self.show()
        self.update()

    # --- drawing -------------------------------------------------------------
    def spots(self):
        """[(part, rect)]"""
        x, out = self.mid - self.grow.endValue() / 2 + EDGE if self.parts else 0, []
        for k in self.parts:
            w = self.width_of(k, self.said.get(k, ""))
            out.append((k, QRectF(x, panel.TOP, w, TALL)))
            x += w + GAP
        return out

    def paintEvent(self, e):
        if not self.parts:
            return
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.glass(p, self.pill())
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(self.pill()), self.radius, self.radius)
        p.setClipPath(clip)
        for k, r in self.spots():
            text, mid = self.said.get(k, ""), r.center().y()
            weight = self.style_of(k).weight()
            px = self.style_of(k).pixelSize()
            p.setPen(Qt.NoPen)
            if k == "weather":
                p.drawPixmap(QRectF(r.x(), mid - 9, 18, 18), pixmap(self.shell.weather.data["icon"], self.ink.name(), 18), QRectF(0, 0, 36, 36))
                r.adjust(22, 0, 0, 0)
            elif k == "ping":
                n = int(text.split()[0])
                p.setBrush(QColor("#4fd18b" if n < 60 else "#f0a43a" if n < 120 else "#f2617a"))
                p.drawEllipse(QPointF(r.x() + 4, mid), 4, 4)
                r.adjust(14, 0, 0, 0)
            elif k == "music":
                self.song(p, r)
                r = QRectF(r.x() + 32, r.y(), r.width() - 54, r.height())
            elif k == "vol":
                bar = QRectF(r.x(), mid - 3, 118, 6)
                back = QColor(self.ink)
                back.setAlphaF(.28)
                p.setBrush(back)
                p.drawRoundedRect(bar, 3, 3)
                p.setBrush(self.ink)
                p.drawRoundedRect(QRectF(bar.x(), bar.y(), max(6, bar.width() * self.vol / 100), 6), 3, 3)
                r.adjust(128, 0, 0, 0)
            self.write(p, r.adjusted(0, 0, 2, 0), text, px, weight, dim=.82 if k == "date" else 1.0)

    def song(self, p, r):
        """The cover as a small disc before the name, and four bars behind it that move while it plays."""
        m, mid = self.shell.music, r.center().y()
        disc, path = QRectF(r.x(), mid - 12, 24, 24), QPainterPath()
        path.addEllipse(disc)
        if m.art:
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            p.drawPixmap(disc, m.art, QRectF(m.art.rect()))
            p.restore()
        else:
            p.fillPath(path, QColor(self.shell.theme.accent))
        now = time.monotonic()
        p.setBrush(m.glow.lighter(130) if m.glow else self.ink)
        for i in range(4):
            tall = 4 + 11 * abs(((now * (1.3 + .37 * i) + i * .3) % 2) - 1) if m.track["playing"] and D.animations else 4
            p.drawRoundedRect(QRectF(r.right() - 16 + i * 4.4, mid - tall / 2, 2.6, tall), 1.3, 1.3)

    # --- touching it ---------------------------------------------------------
    def mouseReleaseEvent(self, e):
        at = next((k for k, r in self.spots() if r.adjusted(-GAP / 2, 0, GAP / 2, 0).contains(e.position())), None)
        tr = self.shell.music.track if self.shell.music else None
        if at == "music" and tr:
            later(self, lambda: live.control(tr["player"], "PlayPause"), lambda *_: self.shell.music and self.shell.music.ask())
        else:
            self.shell.open_quick()

    def wheelEvent(self, e):
        self.turns += 1 if e.angleDelta().y() > 0 else -1
        self.louder()

    def louder(self):
        if self.busy or not self.turns:
            return
        self.busy, step, self.turns = True, 5 * self.turns, 0

        def go():
            now = quick.volume()
            if now is not None:
                quick.set_volume(now + step)
                return max(0, min(100, now + step))

        def done(n, err):
            self.busy = False
            if n is not None:
                self.vol = n
                self.fade.start()
                self.look()
            self.louder()
        later(self, go, done)

    def calm(self):
        self.vol = None
        self.look()

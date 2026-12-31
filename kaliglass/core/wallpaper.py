"""Wallpapers painted from a theme's four backdrop colours. Safe to call off the GUI thread (QImage only)."""
import math
import random
import shutil

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QRadialGradient

from .themes import mix
from .util import home, slug


def _c(h, a=1.0):
    c = QColor(h)
    c.setAlphaF(max(0.0, min(1.0, a)))
    return c


def _wave(rnd, w, y, amp, freq, phase, steps=90):
    a2, f2, p2 = amp * rnd.uniform(.25, .5), freq * rnd.uniform(1.7, 2.6), rnd.uniform(0, 6.28)
    return [QPointF(w * i / steps, y + amp * math.sin(phase + freq * i / steps) + a2 * math.sin(p2 + f2 * i / steps))
            for i in range(steps + 1)]


def _curve(path, pts, start=True):
    path.moveTo(pts[0]) if start else path.lineTo(pts[0])
    for a, b in zip(pts[1:], pts[2:]):
        path.quadTo(a, (a + b) / 2)
    path.lineTo(pts[-1])


def _ribbons(p, w, h, c, r):
    n = 9
    for i in range(n):
        t = i / (n - 1)
        y = h * (.18 + .72 * t) + r.uniform(-.05, .05) * h
        freq, phase = r.uniform(2.6, 5.2), r.uniform(0, 6.28)
        top = _wave(r, w, y, h * r.uniform(.07, .16), freq, phase)
        bot = _wave(r, w, y + h * r.uniform(.10, .24), h * r.uniform(.07, .16), freq, phase + r.uniform(.3, 1.1))
        path = QPainterPath()
        _curve(path, top)
        _curve(path, bot[::-1], start=False)
        path.closeSubpath()
        col = c[1 + i % 3]
        g = QLinearGradient(w * r.uniform(-.1, .3), 0, w * r.uniform(.7, 1.1), h)
        g.setColorAt(0, _c(col, .02))
        g.setColorAt(r.uniform(.35, .65), _c(col, .46))
        g.setColorAt(1, _c(c[1], .05))
        p.fillPath(path, g)
        edge = QPainterPath()
        _curve(edge, top)
        lg = QLinearGradient(0, 0, w, 0)
        lg.setColorAt(0, _c(c[3], 0))
        lg.setColorAt(r.uniform(.3, .7), _c(c[3], .7))
        lg.setColorAt(1, _c(c[3], 0))
        p.setPen(QPen(lg, max(1.0, h / 700)))
        p.drawPath(edge)
        p.setPen(Qt.NoPen)


def _blob(p, x, y, rad, col, a):
    g = QRadialGradient(x, y, rad)
    for s, k in ((0, 1), (.35, .72), (.7, .22), (1, 0)):
        g.setColorAt(s, _c(col, a * k))
    p.fillRect(QRectF(x - rad, y - rad, 2 * rad, 2 * rad), g)


def _mesh(p, w, h, c, r):
    for i in range(11):
        _blob(p, w * r.uniform(-.05, 1.05), h * r.uniform(-.1, 1.1), max(w, h) * r.uniform(.22, .5), c[1 + i % 3], .75)
    for _ in range(5):   # glass beads catching the light
        rad = h * r.uniform(.04, .15)
        x, y = w * r.uniform(.08, .92), h * r.uniform(.12, .88)
        g = QRadialGradient(x, y, rad, x - rad * .35, y - rad * .45)
        g.setColorAt(0, _c("#ffffff", .55))
        g.setColorAt(.4, _c(c[3], .16))
        g.setColorAt(.86, _c(c[2], .10))
        g.setColorAt(1, _c("#ffffff", .45))
        p.setBrush(g)
        p.drawEllipse(QPointF(x, y), rad, rad)
    p.setBrush(Qt.NoBrush)


def _aurora(p, w, h, c, r):
    p.setRenderHint(QPainter.Antialiasing, False)   # whole-pixel columns, otherwise seams show
    for band in range(3):
        base, freq, ph = h * r.uniform(.45, .8), r.uniform(3, 6), r.uniform(0, 6.28)
        col, n = c[3 if band == 1 else 2], min(w, 640)
        for i in range(n):
            t = i / n
            y = base + h * .12 * math.sin(ph + freq * t) + h * .05 * math.sin(ph * 2 + freq * 2.7 * t)
            tall = h * (.38 + .22 * math.sin(ph + 9 * t) + .10 * math.sin(31 * t + ph))
            a = .30 + .16 * math.sin(17 * t + ph) + .10 * math.sin(53 * t)
            g = QLinearGradient(0, y - tall, 0, y + h * .04)
            g.setColorAt(0, _c(col, 0))
            g.setColorAt(.75, _c(col, a))
            g.setColorAt(.95, _c(mix(col, "#ffffff", .4), a * .9))
            g.setColorAt(1, _c(col, 0))
            x = w * i // n
            p.fillRect(QRectF(x, int(y - tall), w * (i + 1) // n - x, int(tall + h * .04)), g)


def _dunes(p, w, h, c, r):
    _blob(p, w * r.uniform(.2, .8), h * .32, h * .55, c[3], .9)
    n = 7
    for i in range(n):
        t = i / (n - 1)
        pts = _wave(r, w, h * (.42 + .52 * t), h * r.uniform(.04, .10), r.uniform(2.4, 6), r.uniform(0, 6.28))
        path = QPainterPath()
        _curve(path, pts)
        path.lineTo(w, h)
        path.lineTo(0, h)
        path.closeSubpath()
        crest = mix(c[3], c[2], min(1, t * 1.5)) if t < .5 else mix(c[2], c[1], (t - .5) * 1.6)
        g = QLinearGradient(0, h * (.36 + .52 * t), 0, h * (.72 + .5 * t))
        g.setColorAt(0, _c(crest))
        g.setColorAt(1, _c(mix(crest, c[0], .7)))
        p.fillPath(path, g)


def _rings(p, w, h, c, r):
    for _ in range(3):
        _blob(p, w * r.random(), h * r.random(), max(w, h) * .55, c[1], .85)
    for k in range(3):
        cx, cy = w * r.uniform(.1, .9), h * r.uniform(.1, .95)
        step, n = h * r.uniform(.045, .07), 17
        for i in range(n, 0, -1):
            a = (1 - i / (n + 1)) ** 1.3
            rad = step * i * (1 + i * .02)
            g = QRadialGradient(cx, cy, rad)
            g.setColorAt(max(0, 1 - step / rad), _c(c[2], 0))
            g.setColorAt(.97, _c(c[2 + k % 2], .40 * a))
            g.setColorAt(1, _c(c[3], .75 * a))
            p.setBrush(g)
            p.drawEllipse(QPointF(cx, cy), rad, rad * .82)
    p.setBrush(Qt.NoBrush)


PAINTERS = {"ribbons": _ribbons, "mesh": _mesh, "aurora": _aurora, "dunes": _dunes, "rings": _rings}


def render(theme, w, h, style=None, seed=None) -> QImage:
    c, w, h = theme.backdrop, max(8, int(w)), max(8, int(h))
    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    g = QLinearGradient(0, 0, w * .35, h)
    g.setColorAt(0, QColor(mix(c[0], c[1], .35)))
    g.setColorAt(.55, QColor(mix(c[0], c[1], .7)))
    g.setColorAt(1, QColor(c[0]))
    p.fillRect(0, 0, w, h, g)
    PAINTERS[style or theme.wallpaper](p, w, h, c, random.Random(theme.seed if seed is None else seed))
    p.end()
    return img


def pictures_dir():
    from PySide6.QtCore import QStandardPaths
    base = QStandardPaths.writableLocation(QStandardPaths.PicturesLocation)
    return (home() / "Pictures" if not base or base == str(home()) else type(home())(base)) / "KaliGlass"


def at_home(path):
    """A picture on another drive is not there yet at login, so a copy in the home folder is used instead."""
    path = type(home())(path).resolve()
    if home().resolve() in path.parents:
        return path
    copy = pictures_dir() / f"copy-{path.name}"
    copy.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(path, copy)
    return copy


def export(theme, w, h, style, seed):
    """Render to ~/Pictures/KaliGlass and return the file path."""
    path = pictures_dir() / f"{slug(theme.id)}-{style}-{seed}-{w}x{h}.png"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not render(theme, w, h, style, seed).save(str(path)):
        raise OSError(f"Could not write {path}")
    return path

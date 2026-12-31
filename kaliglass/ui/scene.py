"""A small blocky landscape that shows what a set of Roblox flags changes. Drawn here; it is a picture to explain, not a screenshot."""
import random

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QLinearGradient, QPainter, QPolygonF


def features(flags):
    """What a set changes, in words the picture can show."""
    f = flags.get
    level = f("DFIntDebugFRMQualityLevelOverride") or 0
    tex = f("DFIntTextureQualityOverride", 3) if f("DFFlagTextureQualityOverrideEnabled") else 2
    return {"gray": bool(f("FFlagDebugSkyGray")), "tex": int(tex), "smooth": int(f("FIntDebugForceMSAASamples", 1) or 1) > 1,
            "shadow": not f("DFFlagDebugPauseVoxelizer") and not 0 < level < 4 and f("FIntRenderShadowIntensity", 1) != 0,
            "grass": int(f("FIntFRMMaxGrassDistance", 290) or 0), "far": level == 0 or level > 7,
            "glow": not f("FFlagDisablePostFx") and not 0 < level < 4}


def draw(flags, w, h, seed=3):
    s, r = features(flags), random.Random(seed)
    # without smooth edges it is painted small and enlarged, so the steps can be seen
    k = 1 if s["smooth"] else .34
    img = QImage(max(8, round(w * k)), max(8, round(h * k)), QImage.Format_RGB32)
    p = QPainter(img)
    p.setRenderHint(QPainter.Antialiasing, s["smooth"])
    p.scale(img.width() / 320, img.height() / 150)
    p.setPen(Qt.NoPen)
    sky = QLinearGradient(0, 0, 0, 100)
    for at, c in ((0, "#8d959c" if s["gray"] else "#2f7fd8"), (1, "#a9afb4" if s["gray"] else "#cbe8ff")):
        sky.setColorAt(at, QColor(c))
    p.fillRect(QRectF(0, 0, 320, 150), sky)
    if not s["gray"]:
        if s["glow"]:
            for rad, a in ((34, 40), (24, 70)):
                p.setBrush(QColor(255, 240, 190, a))
                p.drawEllipse(QPointF(262, 26), rad, rad)
        p.setBrush(QColor("#fff3c4"))
        p.drawEllipse(QPointF(262, 26), 12, 12)
        p.setBrush(QColor(255, 255, 255, 215))
        for x, y, z in ((60, 26, 1), (150, 17, .8)):
            for dx, dy, q in ((0, 0, 11), (12, -4, 13), (26, 0, 10)):
                p.drawEllipse(QPointF(x + dx * z, y + dy * z), q * z, q * .62 * z)
    if s["far"]:
        p.setBrush(QColor("#7fa8a0" if not s["gray"] else "#8f9c98"))
        p.drawPolygon(QPolygonF([QPointF(*q) for q in ((0, 92), (40, 62), (78, 84), (120, 54), (170, 88), (222, 60), (268, 86), (320, 66), (320, 100), (0, 100))]))
    p.fillRect(QRectF(0, 92, 320, 58), QColor("#5fae55"))

    def box(x, y, bw, bh, d, front, planks=True, ground=True):
        """A block with a top and a side, its shadow and its texture."""
        c = QColor(front)
        if s["shadow"] and ground:
            p.setBrush(QColor(0, 25, 15, 95))
            p.drawPolygon(QPolygonF([QPointF(x, y + bh), QPointF(x + bw, y + bh), QPointF(x + bw - 34, y + bh + 13), QPointF(x - 34, y + bh + 13)]))
        p.fillRect(QRectF(x, y, bw, bh), c)
        p.setBrush(c.lighter(125))
        p.drawPolygon(QPolygonF([QPointF(x, y), QPointF(x + d, y - d * .6), QPointF(x + bw + d, y - d * .6), QPointF(x + bw, y)]))
        p.setBrush(c.darker(140))
        p.drawPolygon(QPolygonF([QPointF(x + bw, y), QPointF(x + bw + d, y - d * .6), QPointF(x + bw + d, y + bh - d * .6), QPointF(x + bw, y + bh)]))
        if planks and s["tex"] > 0:
            line = QColor(c.darker(135))
            line.setAlpha(80 + 50 * s["tex"])
            step = 7
            for i in range(1, int(bh // step) + 1):
                if i * step < bh:
                    p.fillRect(QRectF(x, y + i * step, bw, .9), line)
                if s["tex"] > 1:
                    p.fillRect(QRectF(x + r.uniform(.2, .8) * bw, y + (i - 1) * step, .9, min(step, bh - (i - 1) * step)), line)
                if s["tex"] > 2:
                    for _ in range(int(bw // 8)):
                        g = QColor(c.lighter(118) if r.random() < .5 else c.darker(118))
                        p.fillRect(QRectF(x + r.uniform(0, bw - 7), y + (i - 1) * step + r.uniform(1.5, 5), r.uniform(3, 7), .6), g)
    box(34, 62, 58, 46, 18, "#c96a35")
    box(222, 74, 44, 32, 14, "#b9bec4")
    box(142, 50, 9, 58, 5, "#7a4d2c", False)                       # tree
    box(124, 28, 42, 26, 13, "#3f8f3d", False, False)
    # a player
    if s["shadow"]:
        p.setBrush(QColor(0, 25, 15, 95))
        p.drawPolygon(QPolygonF([QPointF(188, 124), QPointF(204, 124), QPointF(178, 133), QPointF(162, 133)]))
    for x, y, bw, bh, c in ((188, 112, 7, 13, "#27468c"), (197, 112, 7, 13, "#27468c"), (188, 97, 16, 15, "#1f9fe0"), (181, 97, 6, 14, "#f2c94c"), (205, 97, 6, 14, "#f2c94c"), (191, 87, 10, 9, "#f2c94c")):
        p.fillRect(QRectF(x, y, bw, bh), QColor(c))
    reach = min(1, s["grass"] / 290)
    for _ in range(int(230 * reach)):
        x, y = r.uniform(0, 320), 150 - 54 * reach * r.random() ** 1.3
        t = 2.5 + 7 * (y - 92) / 58
        p.setBrush(QColor(r.choice(("#74c964", "#4c9a45", "#8ad977"))))
        p.drawPolygon(QPolygonF([QPointF(x - 1, y), QPointF(x + 1, y), QPointF(x + r.uniform(-2, 2), y - t)]))
    p.end()
    return img if img.width() == w and img.height() == h else img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.FastTransformation)

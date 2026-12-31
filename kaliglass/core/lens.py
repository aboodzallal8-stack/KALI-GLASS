"""Liquid glass for things that sit on the desktop: the wallpaper behind the pane, bent at the rim like thick glass."""
import math
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QImage, QImageReader, QLinearGradient, QPainter, QPainterPath, QPen


def wallpaper_image(path, w, h, style=5):
    """The desktop picture exactly as XFCE lays it out on a screen of w x h."""
    out = QImage(w, h, QImage.Format_RGB32)
    out.fill(QColor("#101820"))
    rd = QImageReader(str(path)) if path and Path(path).is_file() else None
    if rd is None:
        return out
    rd.setAutoTransform(True)
    size = rd.size()
    mode = {4: Qt.KeepAspectRatio, 3: Qt.IgnoreAspectRatio}.get(style, Qt.KeepAspectRatioByExpanding)
    if size.isValid() and style not in (1, 2):
        rd.setScaledSize(size.scaled(w, h, mode))
    img = rd.read()
    if img.isNull():
        return out
    p = QPainter(out)
    if style == 2:
        for x in range(0, w, img.width()):
            for y in range(0, h, img.height()):
                p.drawImage(x, y, img)
    else:
        p.drawImage((w - img.width()) // 2, (h - img.height()) // 2, img)
    p.end()
    return out


def soften(img, amount):
    """amount 0 = clear, larger = more frosted."""
    for _ in range(amount):
        w, h = img.width(), img.height()
        img = img.scaled(max(1, w // 2), max(1, h // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(
            w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
        img = img.scaled(max(1, w // 4), max(1, h // 4), Qt.IgnoreAspectRatio, Qt.SmoothTransformation).scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation) if amount > 2 else img
    return img


def pane(wall, rect, radius, tint, strength, frost=1, dark=True, flat_bottom=False):
    """Glass for `rect` (screen pixels) as a transparent image. flat_bottom: the pane grows out of the lower screen edge."""
    w, h = rect.width(), rect.height()
    r = min(radius, w // 2, h // 2 if not flat_bottom else h)
    rim = max(4, min(18, r if r > 6 else 6, h // 3))
    far = int(rim * 1.7) + 1

    # a copy of the wallpaper with enough margin to bend into
    big = QImage(w + 2 * far, h + 2 * far, QImage.Format_RGB32)
    p = QPainter(big)
    src = QRect(rect.x() - far, rect.y() - far, big.width(), big.height())
    p.fillRect(big.rect(), QColor(wall.pixel(max(0, min(wall.width() - 1, rect.center().x())), max(0, min(wall.height() - 1, rect.center().y())))))
    p.drawImage(big.rect(), wall, src)
    p.end()
    sharp, big = big, soften(big, frost)

    out = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    out.fill(Qt.transparent)
    p = QPainter(out)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.drawImage(0, 0, big, far, far, w, h)

    # straight edges, one row or column at a time: near the rim the picture folds back on itself
    def depth(d):
        return d + int(1.65 * rim * (1 - d / rim) ** 2)
    for d in range(rim):
        s = depth(d)
        p.drawImage(QRect(r, d, w - 2 * r, 1), sharp, QRect(far + r, far + s, w - 2 * r, 1))
        if not flat_bottom:
            p.drawImage(QRect(r, h - 1 - d, w - 2 * r, 1), sharp, QRect(far + r, far + h - 1 - s, w - 2 * r, 1))
        tall = h - r if flat_bottom else h - 2 * r
        if tall > 0:
            p.drawImage(QRect(d, r, 1, tall), sharp, QRect(far + s, far + r, 1, tall))
            p.drawImage(QRect(w - 1 - d, r, 1, tall), sharp, QRect(far + w - 1 - s, far + r, 1, tall))
    p.end()

    # round corners, pixel by pixel along the true normal
    if r:
        dst, orig = memoryview(out.bits()).cast("B").cast("I"), memoryview(sharp.constBits()).cast("B").cast("I")
        dw, sw = out.bytesPerLine() // 4, sharp.bytesPerLine() // 4
        corners = [(r, r, 0, 0), (w - r - 1, r, w - r, 0)] + ([] if flat_bottom else [(r, h - r - 1, 0, h - r), (w - r - 1, h - r - 1, w - r, h - r)])
        for cx, cy, x0, y0 in corners:
            for y in range(y0, y0 + r):
                for x in range(x0, x0 + r):
                    dx, dy = x - cx, y - cy
                    dist = math.hypot(dx, dy)
                    d = r - dist
                    if -1.5 < d < rim and dist:
                        k = dist - (depth(max(0, d)) - d)
                        sx, sy = int(cx + dx / dist * k) + far, int(cy + dy / dist * k) + far
                        dst[y * dw + x] = orig[sy * sw + sx] | 0xFF000000

    p = QPainter(out)
    p.setRenderHint(QPainter.Antialiasing)
    c = QColor(tint)
    c.setAlphaF(strength)
    p.fillRect(out.rect(), c)
    box = QRectF(0, 0, w, h + r + 4 if flat_bottom else h)
    # light: a bright line where the rim faces the light, a soft glow inside, a darker far side
    glow = QLinearGradient(0, 0, 0, h)
    glow.setColorAt(0, QColor(255, 255, 255, 46 if dark else 90))
    glow.setColorAt(min(.9, 14 / h), QColor(255, 255, 255, 10))
    glow.setColorAt(1, QColor(255, 255, 255, 22))
    p.fillRect(out.rect(), glow)
    for inset, a, b, width in ((.6, 215, 90, 1.2), (2.0, 70, 26, 1.6), (4.2, 26, 10, 2.6)):
        g = QLinearGradient(0, 0, min(w, 4 * h), h)
        g.setColorAt(0, QColor(255, 255, 255, a))
        g.setColorAt(.35, QColor(255, 255, 255, b))
        g.setColorAt(.65, QColor(255, 255, 255, b // 2))
        g.setColorAt(1, QColor(255, 255, 255, int(a * .8)))
        p.setPen(QPen(g, width))
        p.drawRoundedRect(box.adjusted(inset, inset, -inset, -inset), max(0, r - inset), max(0, r - inset))
    # cut the smooth outline
    shape = QPainterPath()
    shape.addRoundedRect(box, r, r)
    p.setCompositionMode(QPainter.CompositionMode_DestinationIn)
    p.setPen(Qt.NoPen)
    whole = QImage(w, h, QImage.Format_ARGB32_Premultiplied)
    whole.fill(Qt.transparent)
    q = QPainter(whole)
    q.setRenderHint(QPainter.Antialiasing)
    q.fillPath(shape, QColor("white"))
    q.end()
    p.drawImage(0, 0, whole)
    p.end()
    return out


def shadow(p, rect, radius, size=16, alpha=70):
    """Soft shadow, painted before the pane."""
    p.setPen(Qt.NoPen)
    for i in range(size, 0, -2):
        p.setBrush(QColor(0, 0, 0, max(1, int(alpha * (1 - i / size) ** 2 / 3))))
        p.drawRoundedRect(QRectF(rect).adjusted(-i, -i + 4, i, i + 4), radius + i, radius + i)

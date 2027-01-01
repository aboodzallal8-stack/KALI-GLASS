"""The design system: one set of tokens, the glass material, and every shared widget."""
import time

from PySide6.QtCore import (Property, QEasingCurve, QObject, QPoint, QPointF, QPropertyAnimation, QRectF, QRunnable, QSize, Qt,
                            QThreadPool, QTimer, Signal)
from PySide6.QtGui import (QColor, QFontDatabase, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap)
from PySide6.QtWidgets import (QAbstractButton, QApplication, QBoxLayout, QColorDialog, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QMessageBox, QPushButton, QScrollArea, QSizePolicy, QSlider, QSpinBox, QToolTip, QVBoxLayout, QWidget)

from ..core import wallpaper
from ..core.themes import Theme, mix, readable
from ..core.util import ASSETS, log
from .i18n import t
from .icons import icon, pixmap

FONT = "Readex Pro"
MONO = "'JetBrains Mono','Fira Code','DejaVu Sans Mono','Noto Sans Mono',monospace"


def alpha(h, a):
    c = QColor(h)
    c.setAlphaF(a)
    return c


def css(h, a):
    c = QColor(h)
    return f"rgba({c.red()},{c.green()},{c.blue()},{int(a * 255)})"


class Design(QObject):
    """Tokens every widget reads while painting, so a theme change reaches the whole app at once."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.animations = True
        self.load(Theme())

    def load(self, th):
        self.theme, self.dark = th, th.dark
        self.text, self.sub, self.accent, self.on_accent = th.text, th.sub, th.accent, th.on_accent
        self.ink = readable(th.accent, th.surface)             # accent used as text or thin line
        self.line = "#ffffff" if th.dark else "#0c1a28"
        self.ok, self.warn, self.bad = (readable(c, th.surface) for c in ("#3fb27f", "#e0a030", "#e8596a"))
        self.radius = th.radius
        self.surface = th.surface

    def set(self, th):
        self.load(th)
        QApplication.instance().setStyleSheet(self.qss())
        self.changed.emit()

    def ms(self, n):
        return n if self.animations else 0

    def qss(self):
        L, r = self.line, max(6, self.radius // 2)
        field, hover = css(L, .08 if self.dark else .06), css(self.accent, .20)
        pop = mix(self.surface, "#ffffff", .05 if self.dark else .5)
        return f"""
* {{ font-family: '{FONT}'; font-size: 13px; color: {self.text}; outline: none; }}
QWidget#root, QScrollArea, QScrollArea > QWidget > QWidget, QStackedWidget {{ background: transparent; border: none; }}
QLabel {{ background: transparent; }}
QLabel[role="title"] {{ font-size: 30px; font-weight: 300; }}
QLabel[role="lead"], QLabel[role="sub"] {{ color: {self.sub}; }}
QLabel[role="lead"] {{ font-size: 14px; }}
QLabel[role="sub"] {{ font-size: 12px; }}
QLabel[role="head"] {{ font-size: 16px; font-weight: 500; }}
QLabel[role="big"] {{ font-size: 24px; font-weight: 300; }}
QLabel[role="name"] {{ font-weight: 500; }}
QLabel[role="mono"] {{ font-family: {MONO}; font-size: 11px; color: {self.sub}; }}
QPushButton {{ background: {field}; border: 1px solid {css(L, .12)}; border-radius: {r}px; padding: 7px 14px; font-weight: 500; }}
QPushButton:hover {{ background: {hover}; }}
QPushButton:pressed {{ background: {css(self.accent, .34)}; }}
QPushButton:focus, QToolButton:focus {{ border: 1px solid {self.ink}; }}
QPushButton:disabled {{ color: {css(self.text, .45)}; background: {css(L, .04)}; }}
QPushButton[kind="main"] {{ background: {self.accent}; color: {self.on_accent}; border-color: {css('#ffffff', .35)}; }}
QPushButton[kind="main"]:hover {{ background: {mix(self.accent, '#ffffff', .18)}; }}
QPushButton[kind="main"]:focus {{ border: 2px solid {self.text}; padding: 6px 13px; }}
QPushButton[kind="main"]:disabled {{ background: {css(self.accent, .30)}; color: {css(self.text, .60)}; }}
QPushButton[kind="tab"] {{ background: transparent; border-color: transparent; color: {self.sub}; }}
QPushButton[kind="tab"]:hover {{ background: {hover}; }}
QPushButton[kind="tab"]:checked {{ background: {css(self.accent, .26)}; color: {self.text}; border-color: {css(self.accent, .5)}; }}
QPushButton[kind="tab"]:focus {{ border-color: {self.ink}; }}
QPushButton[kind="nav"] {{ background: transparent; border: 1px solid transparent; text-align: left; padding: 8px 12px; border-radius: {r}px; font-weight: 400; }}
QPushButton[kind="nav"]:checked {{ font-weight: 500; }}
QPushButton[kind="nav"]:focus {{ border-color: {css(self.ink, .8)}; }}
QPushButton[kind="icon"] {{ background: transparent; border-color: transparent; padding: 6px; }}
QPushButton[kind="icon"]:hover {{ background: {hover}; }}
QPushButton[kind="icon"]:focus {{ border-color: {self.ink}; }}
QLineEdit, QSpinBox, QComboBox, QPlainTextEdit {{ background: {field}; border: 1px solid {css(L, .14)}; border-radius: {r}px; padding: 6px 10px;
  selection-background-color: {self.accent}; selection-color: {self.on_accent}; }}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus, QPlainTextEdit:focus {{ border: 1px solid {self.ink}; }}
QPlainTextEdit {{ font-family: {MONO}; font-size: 13px; }}
QSpinBox::up-button, QSpinBox::down-button {{ width: 0; border: none; }}
QComboBox::drop-down {{ border: none; width: 22px; }}
QComboBox::down-arrow {{ image: none; width: 0; }}
QComboBox QAbstractItemView, QListView, QMenu {{ background: {pop}; border: 1px solid {css(L, .18)}; border-radius: 8px; padding: 4px;
  selection-background-color: {self.accent}; selection-color: {self.on_accent}; }}
QAbstractItemView::item {{ min-height: 26px; padding: 2px 6px; }}
QSlider::groove:horizontal {{ height: 4px; border-radius: 2px; background: {css(L, .18)}; }}
QSlider::sub-page:horizontal {{ background: {self.accent}; border-radius: 2px; }}
QSlider::handle:horizontal {{ width: 16px; height: 16px; margin: -7px 0; border-radius: 8px; background: #ffffff; border: 1px solid {css('#0c1a28', .35)}; }}
QSlider::handle:horizontal:focus {{ border: 3px solid {self.ink}; }}
QCheckBox {{ spacing: 8px; background: transparent; }}
QCheckBox::indicator {{ width: 16px; height: 16px; border-radius: 5px; border: 1px solid {css(self.text, .55)}; background: {field}; }}
QCheckBox::indicator:checked {{ background: {self.accent}; border-color: {self.accent}; image: url("{check_png(self.on_accent)}"); }}
QCheckBox::indicator:focus {{ border: 2px solid {self.ink}; }}
QTableWidget {{ background: transparent; border: none; gridline-color: transparent; alternate-background-color: {css(L, .04)};
  selection-background-color: {css(self.accent, .30)}; selection-color: {self.text}; }}
QHeaderView {{ background: transparent; border: none; }}
QHeaderView::section {{ background: transparent; border: none; color: {self.sub}; padding: 4px 6px; font-size: 12px; }}
QTableCornerButton::section {{ background: transparent; border: none; }}
QScrollBar:vertical {{ width: 9px; background: transparent; margin: 2px; }}
QScrollBar:horizontal {{ height: 9px; background: transparent; margin: 2px; }}
QScrollBar::handle {{ background: {css(self.text, .28)}; border-radius: 3px; min-height: 34px; min-width: 34px; }}
QScrollBar::handle:hover {{ background: {css(self.accent, .8)}; }}
QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; border: none; width: 0; height: 0; }}
QToolTip {{ background: {pop}; color: {self.text}; border: 1px solid {css(L, .2)}; padding: 5px 7px; }}
QMessageBox, QDialog, QInputDialog, QFileDialog, QColorDialog {{ background: {self.surface}; }}
"""


_checks = {}


def check_png(color):
    """Qt style sheets take check marks only as files."""
    if color not in _checks:
        from ..core.util import data_dir
        f = data_dir() / f"check-{color[1:]}.png"
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            pixmap("check", color, 16, 1).save(str(f))
        except OSError as e:
            log.warning("no check mark image: %s", e)
        _checks[color] = f.as_posix()
    return _checks[color]


D = Design()


def load_fonts():
    for f in sorted((ASSETS / "fonts").glob("*.ttf")):
        if QFontDatabase.addApplicationFont(str(f)) < 0:
            log.warning("font not loaded: %s", f)


# ------------------------------------------------------------- background work
class _Job(QObject):
    done = Signal(object, object)

    def __init__(self, owner, then):
        super().__init__(owner)
        self.then = then
        self.done.connect(self.deliver, Qt.QueuedConnection)   # a real slot, so it runs on this object's thread

    def deliver(self, out, err):
        self.deleteLater()
        self.then(out, err)


def later(owner, fn, then):
    """Run fn off the GUI thread, then then(result, error) on it, unless owner is gone by then."""
    job = _Job(owner, then)

    class R(QRunnable):
        def run(self):
            try:
                out = fn(), None
            except Exception as e:     # reported to the caller, which shows it
                log.exception("background job failed")
                out = None, e
            try:
                job.done.emit(*out)
            except RuntimeError:
                pass                   # the page was closed meanwhile
    QThreadPool.globalInstance().start(R())


# ------------------------------------------------------------- the material
def blur(img: QImage) -> QImage:
    """Wide, cheap blur: shrink in halves, grow back in doubles."""
    w, h, steps = img.width(), img.height(), []
    while min(img.width(), img.height()) > 14:
        steps.append(img.size())
        img = img.scaled(max(1, img.width() // 2), max(1, img.height() // 2), Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    for s in reversed(steps):
        img = img.scaled(s, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)
    return img.scaled(w, h, Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


class Backdrop(QWidget):
    """The picture behind all glass. Holds a sharp and a blurred copy the glass samples from."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.setMouseTracking(True)
        self.sharp = self.soft = None
        self.old, self._mix, self.corner = None, 1.0, 0
        self._late = QTimer(self, singleShot=True, interval=140, timeout=self.rebuild)
        self._fade = QPropertyAnimation(self, b"mix", self, duration=380, easingCurve=QEasingCurve.InOutQuad)
        D.changed.connect(self._theme)

    def _get(self):
        return self._mix

    def _set(self, v):
        self._mix = v
        self.update()
    mix = Property(float, _get, _set)

    def _theme(self):
        self.old = self.sharp
        self.rebuild()
        if self.isVisible() and D.ms(1):
            self._fade.stop()
            self._fade.setStartValue(0.0)
            self._fade.setEndValue(1.0)
            self._fade.start()
        else:
            self._mix = 1.0

    def rebuild(self):
        r = self.devicePixelRatioF()
        img = wallpaper.render(D.theme, max(64, self.width() * r), max(64, self.height() * r))
        self.sharp, self.soft = QPixmap.fromImage(img), QPixmap.fromImage(blur(img))
        self.update()

    def resizeEvent(self, e):
        self.rebuild() if self.sharp is None else self._late.start()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        if self.corner:
            path = QPainterPath()
            path.addRoundedRect(QRectF(self.rect()), self.corner, self.corner)
            p.setClipPath(path)
        if self.sharp:
            full = QRectF(self.rect())
            if self._mix < 1 and self.old:
                p.drawPixmap(full, self.old, QRectF(self.old.rect()))
                p.setOpacity(self._mix)
            p.drawPixmap(full, self.sharp, QRectF(self.sharp.rect()))


def paint_glass(w, p, rect, radius, strength=1.0):
    """Blurred backdrop + tint + a refracting rim that bends the sharp picture, as thick glass does."""
    root = w.window().findChild(QWidget, "root") if w.window() else None
    if getattr(root, "live", False):
        return                    # liquid.py draws it on the graphics card
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    rect = QRectF(rect)
    outer = QPainterPath()
    outer.addRoundedRect(rect, radius, radius)
    tint = alpha(D.theme.tint, min(1.0, D.theme.opacity / 100 * strength))
    if isinstance(root, Backdrop) and root.soft:
        o = QPointF(w.mapTo(root, QPoint(0, 0)))
        kx, ky = root.soft.width() / max(1, root.width()), root.soft.height() / max(1, root.height())

        def src(r):
            return QRectF((r.x() + o.x()) * kx, (r.y() + o.y()) * ky, r.width() * kx, r.height() * ky)
        p.save()
        p.setClipPath(outer)
        p.drawPixmap(rect, root.soft, src(rect))
        p.fillPath(outer, tint)
        rim = min(7.0, rect.height() / 5)
        inner = QPainterPath()
        inner.addRoundedRect(rect.adjusted(rim, rim, -rim, -rim), max(0, radius - rim), max(0, radius - rim))
        p.setClipPath(outer.subtracted(inner))
        p.setOpacity(.42 if D.dark else .55)
        bend = 26
        p.drawPixmap(rect, root.sharp, src(rect.adjusted(-bend, -bend, bend, bend)))
        p.restore()
    else:
        p.fillPath(outer, QColor(D.surface))
    sheen = QLinearGradient(rect.topLeft(), rect.bottomLeft())
    sheen.setColorAt(0, alpha("#ffffff", .10 if D.dark else .38))
    sheen.setColorAt(min(1, 60 / max(60.0, rect.height())), alpha("#ffffff", 0))
    p.fillPath(outer, sheen)
    edge = QLinearGradient(rect.topLeft(), rect.bottomRight())
    hi = .50 if D.dark else .95
    for s, a in ((0, hi), (.28, .10), (.7, .06), (1, hi * .6)):
        edge.setColorAt(s, alpha("#ffffff", a))
    p.setPen(QPen(edge, 1.2))
    p.setBrush(Qt.NoBrush)
    p.drawRoundedRect(rect.adjusted(.6, .6, -.6, -.6), radius, radius)
    if not D.dark:
        p.setPen(QPen(alpha("#0c1a28", .10), 1))
        p.drawRoundedRect(rect.adjusted(.2, .2, -.2, -.2), radius, radius)


class Glass(QFrame):
    """A pane of glass with a vertical layout."""

    def __init__(self, parent=None, pad=18, gap=10, strength=1.0):
        super().__init__(parent)
        self.strength = strength
        self.box = QVBoxLayout(self)
        self.box.setContentsMargins(pad, pad, pad, pad)
        self.box.setSpacing(gap)
        D.changed.connect(self.update)

    def paintEvent(self, e):
        p = QPainter(self)
        paint_glass(self, p, self.rect(), D.radius, self.strength)

    def add(self, *items):
        for i in items:
            self.box.addLayout(i) if hasattr(i, "addWidget") and not isinstance(i, QWidget) else self.box.addWidget(i)
        return self


# ------------------------------------------------------------- small pieces
def label(text="", role="", wrap=False):
    w = QLabel(text)
    w.setTextFormat(Qt.PlainText)
    if role:
        w.setProperty("role", role)
    if wrap or role in ("sub", "lead"):
        w.setWordWrap(True)
    if QApplication.layoutDirection() == Qt.RightToLeft:      # Latin text would otherwise jump to the left edge
        w.setAlignment(Qt.AlignRight | Qt.AlignAbsolute | Qt.AlignVCenter)
    return w


class _Tint(QObject):
    """Keeps a button's icon in the theme's colour. A child of the button, so it goes away with it."""

    def __init__(self, widget, name, main):
        super().__init__(widget)
        self.w, self.name, self.main = widget, name, main
        self.paint()
        D.changed.connect(self.paint)

    def paint(self):
        self.w.setIcon(icon(self.name, D.on_accent if self.main else D.text, 18))


def button(text, fn=None, ico="", kind="", tip=""):
    b = QPushButton(f" {text}" if ico and text else text)      # the space keeps icon and text apart
    b.setAccessibleName(text)
    if kind:
        b.setProperty("kind", kind)
    if ico:
        b.setIconSize(QSize(18, 18))
        _Tint(b, ico, kind == "main")
    if tip:
        b.setToolTip(tip)
        b.setAccessibleName(tip)
    b.setCursor(Qt.PointingHandCursor)
    b.setAutoDefault(False)
    if fn:
        b.clicked.connect(lambda *_: fn())
    return b


def row(*items, gap=8):
    h = QHBoxLayout()
    h.setSpacing(gap)
    for i in items:
        if i is None:
            h.addStretch(1)
        elif isinstance(i, QWidget):
            h.addWidget(i)
        else:
            h.addLayout(i)
    return h


def column(*items, gap=2):
    v = QVBoxLayout()
    v.setSpacing(gap)
    for i in items:
        v.addWidget(i) if isinstance(i, QWidget) else v.addLayout(i)
    return v


def line(text, w, help="", gap=16):
    r = row(column(label(text), *([label(help, "sub")] if help else [])), w, gap=gap)
    r.setStretch(0, 1)
    w.setAccessibleName(text)
    return r


def empty(layout):
    while layout.count():
        i = layout.takeAt(0)
        if i.widget():
            i.widget().hide()
            i.widget().deleteLater()
        elif i.layout():
            empty(i.layout())


def confirm(parent, title, text, yes, danger=False):
    m = QMessageBox(parent)
    m.setWindowTitle(title)
    m.setText(title)
    m.setInformativeText(text)
    y = m.addButton(yes, QMessageBox.AcceptRole)
    y.setProperty("kind", "main")
    n = m.addButton(t("Cancel"), QMessageBox.RejectRole)
    m.setDefaultButton(n if danger else y)
    m.setEscapeButton(n)
    m.exec()
    return m.clickedButton() is y


class _QuietWheel:
    """Scrolling a page must never change a setting the pointer happens to cross."""

    def wheelEvent(self, e):
        e.ignore()


class Slider(_QuietWheel, QSlider):
    def __init__(self, lo, hi, v=0):
        super().__init__(Qt.Horizontal)
        self.setLayoutDirection(Qt.LeftToRight)          # Qt fills the wrong side of a mirrored slider
        self.setRange(lo, hi)
        self.setValue(v)
        self.setMinimumHeight(24)


class Spin(_QuietWheel, QSpinBox):
    def __init__(self, lo, hi, v=0):
        super().__init__()
        self.setRange(lo, hi)
        self.setValue(v)
        self.setAlignment(Qt.AlignCenter)
        self.setKeyboardTracking(False)


class _Arrow:
    """Draws a drop-down arrow in the theme's colour."""

    def paintEvent(self, e):
        super().paintEvent(e)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(QPen(QColor(D.sub), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x = 15 if self.layoutDirection() == Qt.RightToLeft else self.width() - 15
        y = self.height() / 2
        p.drawPolyline([QPointF(x - 4, y - 2), QPointF(x, y + 2), QPointF(x + 4, y - 2)])


class Combo(_QuietWheel, _Arrow, QComboBox):
    """Drop-down holding (value, label) pairs."""

    def __init__(self, options=(), value=None):
        super().__init__()
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(14)
        self.setMaxVisibleItems(14)
        self.fill(options, value)

    def fill(self, options, value=None):
        self.blockSignals(True)
        self.clear()
        for v, name in options:
            self.addItem(name, v)
        self.pick(value)
        self.blockSignals(False)

    def pick(self, value):
        self.setCurrentIndex(next((i for i in range(self.count()) if self.itemData(i) == value), -1))


class Toggle(QAbstractButton):
    def __init__(self, on=False, name=""):
        super().__init__()
        self.setCheckable(True)
        self.setChecked(on)
        self.setAccessibleName(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(46, 26)
        self._pos = float(on)
        self._anim = QPropertyAnimation(self, b"pos_", self, easingCurve=QEasingCurve.OutCubic)
        self.toggled.connect(self._move)
        D.changed.connect(self.update)

    def _get(self):
        return self._pos

    def _set(self, v):
        self._pos = v
        self.update()
    pos_ = Property(float, _get, _set)

    def _move(self, on):
        self._anim.stop()
        if not self.isVisible() or not D.ms(1):
            return self._set(float(on))
        self._anim.setDuration(170)
        self._anim.setEndValue(float(on))
        self._anim.start()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        if not self.isEnabled():
            p.setOpacity(.45)
        r = QRectF(1.5, 1.5, 43, 23)
        p.setPen(QPen(QColor(D.ink) if self.hasFocus() else alpha(D.line, .22), 2 if self.hasFocus() else 1))
        p.setBrush(alpha(D.line, .16))
        p.drawRoundedRect(r, 11.5, 11.5)
        p.setPen(Qt.NoPen)
        p.setBrush(alpha(D.accent, self._pos))
        p.drawRoundedRect(r.adjusted(1, 1, -1, -1), 10.5, 10.5)
        k = 1 - self._pos if self.layoutDirection() == Qt.RightToLeft else self._pos
        squeeze = 4 * (1 - abs(2 * self._pos - 1))      # the drop stretches while it travels
        p.setBrush(QColor("#ffffff"))
        p.setPen(QPen(alpha("#0c1a28", .25), .8))
        p.drawRoundedRect(QRectF(4 + 20 * k - squeeze / 2, 4, 18 + squeeze, 18), 9, 9)


class SliderRow(QWidget):
    """Slider with an exact number box. `settled` fires once the user stops moving it."""
    moved = Signal(int)
    settled = Signal(int)

    def __init__(self, lo, hi, v, unit="", width=170, name=""):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        self.s, self.n = Slider(lo, hi, v), Spin(lo, hi, v)
        self.s.setFixedWidth(width)
        self.n.setFixedWidth(74)
        self.n.setSuffix(f" {unit}" if unit else "")
        for w in (self.s, self.n):
            w.setAccessibleName(name)
            h.addWidget(w)
        self._late = QTimer(self, singleShot=True, interval=260, timeout=lambda: self.settled.emit(self.value()))
        self.s.valueChanged.connect(self._from)
        self.n.valueChanged.connect(self.s.setValue)

    def _from(self, v):
        self.n.blockSignals(True)
        self.n.setValue(v)
        self.n.blockSignals(False)
        self.moved.emit(v)
        self._late.start()

    def setAccessibleName(self, name):
        for w in (self.s, self.n):
            w.setAccessibleName(name)

    def value(self):
        return self.s.value()

    def put(self, v):
        """Show a value without announcing it."""
        for w in (self.s, self.n):
            w.blockSignals(True)
            w.setValue(v)
            w.blockSignals(False)


class Swatch(QPushButton):
    picked = Signal(str)

    def __init__(self, color, name):
        super().__init__()
        self.color, self.name = color, name
        self.setFixedSize(46, 34)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.clicked.connect(self.ask)

    def put(self, c):
        self.color = c
        self.update()

    def ask(self):
        c = QColorDialog.getColor(QColor(self.color), self.window(), self.name, QColorDialog.DontUseNativeDialog)
        if c.isValid():
            self.put(c.name())
            self.picked.emit(c.name())

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(QColor(self.color))
        p.setPen(QPen(QColor(D.ink) if self.hasFocus() else alpha(D.line, .35), 2 if self.hasFocus() else 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(1.5, 1.5, -1.5, -1.5), 9, 9)


class Preview(QWidget):
    """A small desktop drawn with a theme: wallpaper, panel and two windows."""

    def __init__(self, theme, height=130):
        super().__init__()
        self.theme, self._pm, self._key = theme, None, None
        self.setMinimumSize(150, height)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

    def show_theme(self, th):
        self.theme = th
        self.update()

    def paintEvent(self, e):
        th, r = self.theme, self.devicePixelRatioF()
        key = (repr(th), self.width(), self.height(), r)
        if key != self._key:
            self._key, self._pm = key, self._draw(th, r)
        QPainter(self).drawPixmap(0, 0, self._pm)

    def _draw(self, th, ratio):
        w, h = self.width(), self.height()
        wall = wallpaper.render(th, w * ratio, h * ratio)
        soft = blur(wall)
        pm = QPixmap(int(w * ratio), int(h * ratio))
        pm.setDevicePixelRatio(ratio)
        pm.fill(Qt.transparent)
        p = QPainter(pm)
        p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 12, 12)
        p.setClipPath(clip)
        p.drawImage(QRectF(0, 0, w, h), wall)
        k = h / 130

        def pane(rect, rad):
            path = QPainterPath()
            path.addRoundedRect(rect, rad, rad)
            p.save()
            p.setClipPath(path, Qt.IntersectClip)
            p.drawImage(rect, soft, QRectF(rect.x() * ratio, rect.y() * ratio, rect.width() * ratio, rect.height() * ratio))
            p.fillRect(rect, alpha(th.tint, th.opacity / 100))
            p.restore()
            p.setPen(QPen(alpha("#ffffff", .45 if th.dark else .9), 1))
            p.setBrush(Qt.NoBrush)
            p.drawRoundedRect(rect.adjusted(.5, .5, -.5, -.5), rad, rad)
            p.setPen(Qt.NoPen)

        def bar(x, y, bw, bh, col, a=1.0):
            p.setPen(Qt.NoPen)
            p.setBrush(alpha(col, a))
            p.drawRoundedRect(QRectF(x, y, bw, bh), bh / 2, bh / 2)
        rad = th.radius * .55 * min(k, 1.5)
        pane(QRectF(0, 0, w, 11 * k), 0)
        bar(6 * k, 3.5 * k, 16 * k, 4 * k, th.accent)
        bar(w - 30 * k, 3.5 * k, 22 * k, 4 * k, th.text, .8)
        back = QRectF(w * .46, h * .20, w * .46, h * .50)
        pane(back, rad)
        for i in range(3):
            bar(back.x() + 12 * k, back.y() + (16 + 11 * i) * k, back.width() * (.55 - .12 * i), 4 * k, th.sub, .6)
        a = QRectF(w * .09, h * .30, w * .56, h * .56)
        pane(a, rad)
        for i, c in enumerate(("#e8596a", th.accent2, th.accent)):
            p.setBrush(QColor(c))
            p.drawEllipse(QPointF(a.x() + (12 + 9 * i) * k, a.y() + 11 * k), 3 * k, 3 * k)
        bar(a.x() + 12 * k, a.y() + 24 * k, a.width() * .5, 5 * k, th.text)
        bar(a.x() + 12 * k, a.y() + 35 * k, a.width() * .72, 4 * k, th.sub, .75)
        bar(a.x() + 12 * k, a.bottom() - 18 * k, 34 * k, 10 * k, th.accent)
        bar(a.x() + 50 * k, a.bottom() - 18 * k, 26 * k, 10 * k, th.text, .22)
        p.end()
        return pm


class Meter(QWidget):
    """Ring with the value in the middle. None shows a dash, never a made-up number."""

    def __init__(self, name):
        super().__init__()
        self.name, self.target, self._v, self.text = name, None, 0.0, "–"
        self.setFixedSize(104, 104)
        self._anim = QPropertyAnimation(self, b"level", self, easingCurve=QEasingCurve.OutCubic)
        D.changed.connect(self.update)

    def _get(self):
        return self._v

    def _set(self, v):
        self._v = v
        self.update()
    level = Property(float, _get, _set)

    def put(self, v):
        self.target, self.text = v, "–" if v is None else f"{v:.0f}%"
        self.setAccessibleName(f"{self.name}: {self.text}")
        self._anim.stop()
        if D.ms(1) and self.isVisible():
            self._anim.setDuration(500)
            self._anim.setEndValue(float(v or 0))
            self._anim.start()
        else:
            self._set(float(v or 0))

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(8, 8, 88, 88)
        p.setPen(QPen(alpha(D.line, .14), 8, Qt.SolidLine, Qt.RoundCap))
        p.drawArc(r, 225 * 16, -270 * 16)
        if self._v > .5:
            p.setPen(QPen(QColor(D.bad if self._v >= 90 else D.accent), 8, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(r, 225 * 16, int(-270 * 16 * min(1, self._v / 100)))
        f = self.font()
        f.setPixelSize(22)
        f.setWeight(f.Weight.Light)
        p.setFont(f)
        p.setPen(QColor(D.text))
        p.drawText(r, Qt.AlignCenter, self.text)


class Trace(QWidget):
    """One measure over the last minutes, with a crosshair readout."""

    def __init__(self, fmt, top=None):
        super().__init__()
        self.fmt, self.top, self.data, self.at = fmt, top, [], None
        self.setMouseTracking(True)
        self.setMinimumHeight(72)
        D.changed.connect(self.update)

    def push(self, v):
        if v is not None:
            self.data = (self.data + [(time.time(), v)])[-90:]
            self.update()

    def _pts(self):
        w, h = self.width() - 12, self.height() - 14
        top = self.top or max([v for _, v in self.data] + [1024]) * 1.15
        n = 89
        off = n + 1 - len(self.data)
        return [QPointF(6 + w * (i + off) / n, 7 + h * (1 - min(1, v / top))) for i, (_, v) in enumerate(self.data)]

    def mouseMoveEvent(self, e):
        self.at = e.position().x()
        pts = self._pts()
        if pts:
            i = min(range(len(pts)), key=lambda k: abs(pts[k].x() - self.at))
            ts, v = self.data[i]
            QToolTip.showText(e.globalPosition().toPoint(), f"{self.fmt(v)}  {time.strftime('%H:%M:%S', time.localtime(ts))}", self)
        self.update()

    def leaveEvent(self, e):
        self.at = None
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        base = self.height() - 7
        p.setPen(QPen(alpha(D.line, .14), 1))
        p.drawLine(QPointF(6, base), QPointF(self.width() - 6, base))
        pts = self._pts()
        if len(pts) < 2:
            return
        line = QPainterPath(pts[0])
        for q in pts[1:]:
            line.lineTo(q)
        area = QPainterPath(line)
        area.lineTo(pts[-1].x(), base)
        area.lineTo(pts[0].x(), base)
        g = QLinearGradient(0, 0, 0, base)
        g.setColorAt(0, alpha(D.accent, .34))
        g.setColorAt(1, alpha(D.accent, .02))
        p.fillPath(area, g)
        p.setPen(QPen(QColor(D.ink), 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPath(line)
        if self.at is not None:
            q = min(pts, key=lambda k: abs(k.x() - self.at))
            p.setPen(QPen(alpha(D.line, .4), 1))
            p.drawLine(QPointF(q.x(), 4), QPointF(q.x(), base))
            p.setPen(QPen(QColor(D.surface), 2))
            p.setBrush(QColor(D.ink))
            p.drawEllipse(q, 5, 5)


class State(QWidget):
    """Status as icon plus words, never colour alone."""
    KINDS = {"yes": ("check", "ok"), "partly": ("info", "warn"), "no": ("close", "bad"), "warn": ("warn", "warn"), "info": ("info", "sub")}

    def __init__(self, kind="info", text="", wrap=False):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(7)
        self.i, self.w = QLabel(), label(wrap=wrap)
        self.i.setFixedSize(18, 18)
        h.addWidget(self.i, 0, Qt.AlignTop if wrap else Qt.AlignVCenter)
        h.addWidget(self.w, 1)
        self.kind = kind
        self.put(kind, text)
        D.changed.connect(self._paint)

    def put(self, kind, text):
        self.kind = kind
        self.w.setText(text)
        self._paint()

    def _paint(self):
        name, col = self.KINDS[self.kind]
        self.i.setPixmap(pixmap(name, getattr(D, col), 18))


class Toast(QFrame):
    def __init__(self, parent):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(16, 11, 18, 11)
        self.body = State("info", "")
        h.addWidget(self.body)
        self.hide()
        self._timer = QTimer(self, singleShot=True, timeout=self.hide)
        self._anim = QPropertyAnimation(self, b"pos", self, easingCurve=QEasingCurve.OutBack)

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setBrush(alpha(mix(D.surface, "#ffffff", .06 if D.dark else .6), .97))
        p.setPen(QPen(alpha("#ffffff" if D.dark else "#0c1a28", .35 if D.dark else .18), 1))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(.5, .5, -.5, -.5), 16, 16)

    def mousePressEvent(self, e):
        self.hide()

    def show_text(self, text, kind="yes"):
        lab, frame = self.body.w, 62                 # margins, icon and gap beside the text
        lab.setWordWrap(True)
        lab.ensurePolished()
        self.body.put(kind, text)
        room = max(120, min(620, self.parent().width() - 80) - frame)
        need = lab.fontMetrics().boundingRect(0, 0, room, 9999, Qt.TextWordWrap | Qt.TextWrapAnywhere, text)
        self.setFixedSize(min(room, need.width() + 4) + frame, need.height() + 26)
        self.setAccessibleName(text)
        end = QPoint((self.parent().width() - self.width()) // 2, self.parent().height() - self.height() - 26)
        self.move(end)
        self.show()
        self.raise_()
        if D.ms(1):
            self._anim.stop()
            self._anim.setDuration(300)
            self._anim.setStartValue(end + QPoint(0, 36))
            self._anim.setEndValue(end)
            self._anim.start()
        self._timer.start(9000 if kind in ("no", "warn") else 3800)


class Tabs(QWidget):
    """A row of exclusive buttons."""
    changed = Signal(object)

    def __init__(self, options, value=None):
        super().__init__()
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(4)
        self.b = {}
        for v, name in options:
            b = button(name, lambda v=v: self.changed.emit(v), kind="tab")
            b.setCheckable(True)
            b.setAutoExclusive(True)
            self.b[v] = b
            h.addWidget(b)
        h.addStretch(1)
        self.pick(value if value is not None else options[0][0])

    def pick(self, v):
        if v in self.b:
            self.b[v].setChecked(True)


class Page(QScrollArea):
    """Scrolling page with a title. Subclasses fill self.body."""
    title = lead = ""

    def __init__(self, ctx):
        super().__init__()
        self.ctx = ctx
        self.stacks = []            # (layout, width under which its parts go below each other)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        self.body = QVBoxLayout(inner)
        self.body.setContentsMargins(8, 4, 14, 18)
        self.body.setSpacing(14)
        self.setWidget(inner)
        self.top = row(column(label(t(self.title), "title"), label(t(self.lead), "lead"), gap=2))
        self.top.setStretch(0, 1)
        self.body.addLayout(self.top)
        self.build()

    def build(self):
        pass

    def entered(self):
        """The page became visible."""

    def left(self):
        """The page was hidden."""

    def resizeEvent(self, e):
        for lay, width in self.stacks:
            lay.setDirection(QBoxLayout.TopToBottom if self.width() < width else QBoxLayout.LeftToRight)
        super().resizeEvent(e)

    def reveal(self, w):
        self.ensureWidgetVisible(w, 0, 120)
        w.setFocus()

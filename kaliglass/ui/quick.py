"""The quick panel: Super + Space opens a glass search field with sound, night colours, quiet time, a picture of the screen and the lock."""
import subprocess

from PySide6.QtCore import QEvent, QPropertyAnimation, QRect, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPen
from PySide6.QtWidgets import QApplication, QLineEdit, QListWidget, QListWidgetItem, QSlider, QVBoxLayout

from ..core import apps, quick, servers, shellctl
from .glass import button, label, later, row
from .i18n import lang, t
from .icons import pixmap
from .shell import Pane


def spawn(*cmd):
    subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)


class Quick(Pane):
    SIZE = 740, 480

    def __init__(self, shell):
        super().__init__(shell, 28)
        self.setWindowFlags(Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.setAttribute(Qt.WA_X11NetWmWindowTypeDock, False)
        self.setAttribute(Qt.WA_ShowWithoutActivating, False)
        self.setWindowTitle("KALI GLASS quick")
        self.setLayoutDirection(Qt.RightToLeft if lang() == "ar" else Qt.LeftToRight)
        self.setFixedSize(self.SIZE[0] + 2 * self.PAD, self.SIZE[1] + 2 * self.PAD)
        self.find = QLineEdit()
        self.find.setPlaceholderText(t("Search programs, maps and settings, or type a sum"))
        self.find.setAccessibleName(self.find.placeholderText())
        self.find.setMinimumHeight(46)
        self.find.textChanged.connect(self.fill)
        self.find.installEventFilter(self)
        self.list = QListWidget()
        self.list.setIconSize(QSize(30, 30))
        self.list.setFocusPolicy(Qt.NoFocus)
        self.setStyleSheet("""QListWidget { background: transparent; border: none; color: white; }
            QListWidget::item { border-radius: 13px; padding-left: 8px; padding-right: 8px; color: white; }
            QListWidget::item:hover { background: rgba(255,255,255,.08); }
            QListWidget::item:selected { background: rgba(255,255,255,.18); color: white; }
            QLineEdit { background: rgba(255,255,255,.10); border: 1px solid rgba(255,255,255,.28); border-radius: 23px; padding: 0 18px; color: white; font-size: 16px; }
            QLabel, QPushButton { color: white; }""")
        self.list.itemClicked.connect(self.go)
        self.vol = QSlider(Qt.Horizontal, minimum=0, maximum=100)
        self.vol.setAccessibleName(t("Volume"))
        self.vol.sliderMoved.connect(lambda n: later(self, lambda: quick.set_volume(n), lambda *_: None))
        self.sound = row(label(t("Volume")), self.vol, gap=12)
        self.quiet = button(t("Quiet"), self.toggle_quiet, "music", "tab")
        self.night = button(t("Night colours"), self.toggle_night, "moon", "tab")
        for b in (self.quiet, self.night):
            b.setCheckable(True)
        tools = row(self.quiet, self.night, button(t("Picture of the screen"), lambda: self.away("xfce4-screenshooter", "-r"), "wallpaper", "tab"), button(t("Lock"), lambda: self.away("xflock4"), "login", "tab"),
                    button(t("Leave"), lambda: self.away("xfce4-session-logout"), "export", "tab"), None, gap=6)
        col = QVBoxLayout(self)
        col.setContentsMargins(self.PAD + 20, self.PAD + 20, self.PAD + 20, self.PAD + 16)
        col.setSpacing(10)
        col.addWidget(self.find)
        col.addWidget(self.list, 1)
        col.addLayout(self.sound)
        col.addLayout(tools)
        self.anim = QPropertyAnimation(self, b"windowOpacity", self, duration=140)

    def paintEvent(self, e):
        p, box = QPainter(self), QRect(self.PAD, self.PAD, *self.SIZE)
        p.setRenderHint(QPainter.Antialiasing)
        self.glass(p, box)
        p.setPen(QPen(QColor(255, 255, 255, 60), 1))
        p.setBrush(QColor(12, 18, 28, 175))               # calm behind the words
        p.drawRoundedRect(QRectF(box).adjusted(1, 1, -1, -1), self.radius - 1, self.radius - 1)

    def toggle(self):
        if self.isVisible():
            return self.hide()
        g = self.shell.geo
        self.move(g.x() + (g.width() - self.width()) // 2, g.y() + int(g.height() * .17))
        self.find.clear()
        self.fill("")
        self.night.setChecked(bool(self.shell.state.get("night")))
        later(self, lambda: (quick.volume(), quick.quiet()), self.know)
        self.setWindowOpacity(0)
        self.show()
        self.raise_()
        self.activateWindow()
        self.find.setFocus()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()
        QTimer.singleShot(60, self, lambda: self.shell.x.activate(int(self.winId())))        # some window managers keep a new window in the back

    def know(self, r, err):
        vol, quiet = r or (None, False)
        for i in range(self.sound.count()):
            self.sound.itemAt(i).widget().setVisible(vol is not None)
        self.vol.setValue(vol or 0)
        self.quiet.setChecked(quiet)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and self.isVisible() and not self.isActiveWindow():
            QTimer.singleShot(150, self, lambda: self.isActiveWindow() or self.hide())

    def toggle_quiet(self):
        later(self, lambda on=self.quiet.isChecked(): quick.set_quiet(on), lambda *_: None)

    def toggle_night(self):
        on = self.night.isChecked()
        self.shell.remember(night=on)
        later(self, lambda: quick.night(on), lambda *_: None)

    def away(self, *cmd):
        self.hide()
        QTimer.singleShot(250, self, lambda: spawn(*cmd))

    def found(self, text):
        """[(name, small text, icon, what it does)]"""
        low, out = text.lower().strip(), []
        if (n := quick.total(text)) is not None:
            out.append((f"\u200e= {n}", t("Copy"), QIcon(pixmap("copy", "#ffffff", 30)), lambda: QApplication.clipboard().setText(n)))
        hits = [a for a in self.shell.apps.values() if a["shown"] and low in f"{a['name']} {a['id']}".lower()]
        pins = self.shell.state["pins"]
        for a in sorted(hits, key=lambda a: (not a["name"].lower().startswith(low), a["id"] not in pins, a["name"].lower()))[:7]:
            n = apps.icon_name(a)
            out.append((a["name"], "", QIcon(n) if n.startswith("/") else QIcon.fromTheme(n), lambda a=a: apps.launch(a)))
        for g in servers.lately():
            if low and low in g["name"].lower():
                out.append((g["name"], t("Roblox map"), QIcon(pixmap("flags", "#ffffff", 30)), lambda g=g: spawn(*shellctl.command("--play", servers.link(g["root"])))))
        if low:
            from .window import PAGES
            for key, name, *_ in filter(None, PAGES):
                if low in name.lower() or low in t(name):
                    out.append((t(name), "KALI GLASS", QIcon(pixmap(key if key != "shell" else "dock", "#ffffff", 30)), lambda key=key: spawn(*shellctl.command("--page", key))))
        return out[:9]

    def fill(self, text):
        self.list.clear()
        for name, small, icon, fn in self.found(text):
            i = QListWidgetItem(icon, name + (f"   ·   {small}" if small else ""))
            i.setData(Qt.UserRole, fn)
            i.setSizeHint(QSize(0, 42))
            self.list.addItem(i)
        self.list.setCurrentRow(0)

    def go(self, item=None):
        item = item or self.list.currentItem()
        if item:
            self.hide()
            item.data(Qt.UserRole)()

    def eventFilter(self, w, e):
        if e.type() == QEvent.KeyPress:
            if e.key() == Qt.Key_Escape:
                self.hide()
            elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.go()
            elif e.key() in (Qt.Key_Down, Qt.Key_Up):
                n = self.list.count()
                self.list.setCurrentRow((self.list.currentRow() + (1 if e.key() == Qt.Key_Down else -1)) % n if n else -1)
            else:
                return False
            return True
        return False

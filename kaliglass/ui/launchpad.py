"""Every app on one sheet of glass over the whole screen. Opened from the first icon of the dock."""
from PySide6.QtCore import QEvent, QPropertyAnimation, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QFrame, QLineEdit, QListView, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ..core import apps, lens
from .glass import FONT
from .i18n import lang, t
from .icons import pixmap

CELL = QSize(148, 138)


class Launchpad(QWidget):
    def __init__(self, shell):
        super().__init__(None, Qt.FramelessWindowHint | Qt.Tool | Qt.WindowStaysOnTopHint)
        self.shell, self.back, self.stamp = shell, None, None
        self.setWindowTitle("KALI GLASS apps")
        self.setLayoutDirection(Qt.RightToLeft if lang() == "ar" else Qt.LeftToRight)
        self.find = QLineEdit()
        self.find.setPlaceholderText(t("Search apps"))
        self.find.setAccessibleName(t("Search apps"))
        self.find.setFixedSize(420, 46)
        self.find.textChanged.connect(self.fill)
        self.find.installEventFilter(self)
        self.list = QListWidget()
        self.list.setViewMode(QListView.IconMode)
        self.list.setMovement(QListView.Static)
        self.list.setResizeMode(QListView.Adjust)
        self.list.setIconSize(QSize(72, 72))
        self.list.setGridSize(CELL)
        self.list.setWordWrap(True)
        self.list.setUniformItemSizes(True)
        self.list.setFrameShape(QFrame.NoFrame)
        self.list.setVerticalScrollMode(QListView.ScrollPerPixel)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list.setFocusPolicy(Qt.NoFocus)
        self.list.setAccessibleName(t("All apps"))
        self.list.itemClicked.connect(self.go)
        self.list.viewport().installEventFilter(self)
        self.setStyleSheet(f"""QWidget {{ font-family: "{FONT}"; color: white; }}
            QListWidget {{ background: transparent; border: none; font-size: 13px; }}
            QListWidget::item {{ border-radius: 20px; padding: 10px 4px 4px 4px; color: white; background: transparent; }}
            QListWidget::item:hover {{ background: rgba(255,255,255,.12); }}
            QListWidget::item:selected {{ background: rgba(255,255,255,.20); color: white; }}
            QLineEdit {{ background: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.34); border-radius: 23px; padding: 0 20px; font-size: 16px; }}
            QScrollBar:vertical {{ background: transparent; width: 8px; }} QScrollBar::handle:vertical {{ background: rgba(255,255,255,.35); border-radius: 4px; min-height: 40px; }}
            QScrollBar::add-line, QScrollBar::sub-line, QScrollBar::add-page, QScrollBar::sub-page {{ background: none; height: 0; }}""")
        self.col = QVBoxLayout(self)
        self.col.setSpacing(34)
        self.col.addWidget(self.find, 0, Qt.AlignHCenter)
        self.col.addWidget(self.list, 1)
        self.anim = QPropertyAnimation(self, b"windowOpacity", self, duration=170)

    def toggle(self):
        if self.isVisible():
            return self.hide()
        g = self.shell.geo
        if self.stamp != self.shell.stamp:
            self.stamp, self.back = self.shell.stamp, lens.soften(self.shell.wall, 4)
        across = max(3, min(8, (g.width() - 120) // CELL.width()))
        side = (g.width() - across * CELL.width() - 26) // 2
        self.col.setContentsMargins(side, max(40, g.height() // 12), side, 40)
        self.find.clear()
        self.fill("")
        self.setGeometry(g)
        self.setWindowOpacity(0)
        self.showFullScreen()
        self.activateWindow()
        self.find.setFocus()
        self.anim.setStartValue(0.0)
        self.anim.setEndValue(1.0)
        self.anim.start()
        QTimer.singleShot(60, self, lambda: self.shell.x.activate(int(self.winId())))

    def fill(self, text):
        low = text.lower().strip()
        self.list.clear()
        for a in sorted((a for a in self.shell.apps.values() if a["shown"] and low in f"{a['name']} {a['id']}".lower()), key=lambda a: (not a["name"].lower().startswith(low), a["name"].lower())):
            n = apps.icon_name(a)
            icon = QIcon(n) if n.startswith("/") else QIcon.fromTheme(n)
            pm = QPixmap(self.list.iconSize())          # the same size for all, so that the names stand in one line
            pm.fill(Qt.transparent)
            p = QPainter(pm)
            (icon if not icon.isNull() else QIcon(pixmap("windows", "#ffffff", 72))).paint(p, pm.rect())
            p.end()
            icon = QIcon(pm)
            icon.addPixmap(pm, QIcon.Selected)          # or Qt tints the chosen one
            i = QListWidgetItem(icon, a["name"])
            i.setTextAlignment(Qt.AlignHCenter | Qt.AlignTop)
            i.setToolTip(a["name"])
            i.setData(Qt.UserRole, a["id"])
            self.list.addItem(i)
        if low:
            self.list.setCurrentRow(0)

    def go(self, item=None):
        item = item or self.list.currentItem()
        if item:
            self.hide()
            apps.launch(self.shell.apps[item.data(Qt.UserRole)])

    def paintEvent(self, e):
        p = QPainter(self)
        if self.back:
            p.drawImage(self.rect(), self.back)
        p.fillRect(self.rect(), QColor(10, 15, 24, 120))

    def mousePressEvent(self, e):
        self.hide()

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() == QEvent.ActivationChange and self.isVisible() and not self.isActiveWindow():
            QTimer.singleShot(150, self, lambda: self.isActiveWindow() or self.hide())

    def eventFilter(self, w, e):
        if w is self.list.viewport():
            if e.type() == QEvent.MouseButtonPress and not self.list.itemAt(e.position().toPoint()):
                self.hide()
            return False
        if e.type() == QEvent.KeyPress:
            n, now = self.list.count(), self.list.currentRow()
            step = {Qt.Key_Down: max(1, self.list.viewport().width() // CELL.width()), Qt.Key_Up: -max(1, self.list.viewport().width() // CELL.width()), Qt.Key_Tab: 1}.get(e.key())
            if e.key() == Qt.Key_Escape:
                self.hide()
            elif e.key() in (Qt.Key_Return, Qt.Key_Enter):
                self.go()
            elif step and n:
                self.list.setCurrentRow(0 if now < 0 else max(0, min(n - 1, now + step)))
            else:
                return False
            return True
        return False

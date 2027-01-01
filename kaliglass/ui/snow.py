"""Snow over the app's window from 15 December to 15 January. It never takes a click."""
import datetime
import math
import random

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import QColor, QPainter
from PySide6.QtWidgets import QWidget

from .glass import D

FLAKES = 70


def in_season(day=None):
    day = day or datetime.date.today()
    return (day.month, day.day) >= (12, 15) or (day.month, day.day) <= (1, 15)


class Snow(QWidget):
    def __init__(self, parent, wanted):
        """wanted() says whether the user has it switched on."""
        super().__init__(parent)
        self.wanted = wanted
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        r = random.Random(7)
        self.flakes = [[r.random(), r.random(), 1.2 + r.random() * 2.2, r.random() * math.tau] for _ in range(FLAKES)]
        self.timer = QTimer(self, interval=50, timeout=self.fall)
        self.timer.start()

    def fall(self):
        on = in_season() and self.wanted()
        self.setVisible(on)
        if not on or not self.window().isActiveWindow() or not D.animations:
            return
        self.setGeometry(self.parentWidget().rect())
        self.raise_()          # pages built later would cover it
        for f in self.flakes:
            f[1] = (f[1] + f[2] * .0011) % 1
            f[3] += .04
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(255, 255, 255, 150) if D.dark else QColor(110, 150, 200, 140))
        for x, y, size, phase in self.flakes:
            p.drawEllipse(QPointF(x * self.width() + math.sin(phase) * 12, y * self.height()), size, size)

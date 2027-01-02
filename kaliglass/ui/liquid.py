"""The moving version of the app's background, drawn on the graphics card: a slow liquid picture and real lenses over it.

Glass widgets only say where they are; the shader bends the picture inside them, lights the rim that faces the pointer, and sends a
ripple from every click. It rests whenever the window is not in front. Without a graphics card the still version in glass.py is used."""
import time

from PySide6.QtCore import QPoint, QRect, QTimer, Qt
from PySide6.QtGui import QColor, QCursor, QImage, QVector2D, QVector3D, QVector4D
from PySide6.QtOpenGL import QOpenGLBuffer, QOpenGLShader, QOpenGLShaderProgram, QOpenGLTexture
from PySide6.QtOpenGLWidgets import QOpenGLWidget
from PySide6.QtWidgets import QApplication, QScrollArea

from ..core import wallpaper
from ..core.util import log
from .glass import D, Glass, blur

MOST = 24
VERT = """
attribute vec2 spot; varying vec2 at; uniform vec2 size;
void main() { at = vec2(spot.x + 1.0, 1.0 - spot.y) * .5 * size; gl_Position = vec4(spot, 0.0, 1.0); }
"""
FRAG = """
varying vec2 at;
uniform sampler2D sharp, soft;
uniform vec2 size, mouse;
uniform float time, radius, corner, dark, body;
uniform vec3 tint, accent;
uniform vec4 pane[%d], cut[%d], drop[4];
uniform int count;

float box(vec2 p, vec4 r, float rad) {
    vec2 h = r.zw * .5, q = abs(p - r.xy - h) - h + min(rad, min(h.x, h.y));
    return length(max(q, 0.0)) + min(max(q.x, q.y), 0.0) - min(rad, min(h.x, h.y));
}
vec2 flow(vec2 p) {
    vec2 u = p / size.y * 3.0; float t = time * .22;
    vec2 f = vec2(sin(u.y * 1.7 + t) + .5 * sin(u.x * 2.3 - t * 1.3 + 1.0), cos(u.x * 1.5 - t * .9) + .5 * sin(u.y * 2.9 + t * 1.1)) * size.y * .020;
    for (int i = 0; i < 4; i++) {
        vec2 away = p - drop[i].xy; float d = length(away), age = drop[i].z;
        float w = (d - age * 620.0) / 44.0;
        f += away / max(d, 1.0) * sin(w * 1.8) * exp(-w * w) * exp(-age * 2.4) * 30.0 * drop[i].w;
    }
    return f;
}
void main() {
    vec2 move = flow(at);
    vec3 c = texture2D(sharp, (at + move) / size).rgb;
    float d = 1e5, shade = 0.0; int hit = -1; vec4 r = vec4(0.0);
    for (int i = 0; i < %d; i++) {
        if (i >= count) break;
        float e = box(at, pane[i], radius), s = box(at - vec2(0.0, 7.0), pane[i], radius);
        bool seen = at.y >= cut[i].x && at.y <= cut[i].y;
        if (seen) shade = max(shade, exp(-max(s, 0.0) / 13.0));
        if (seen && e < .5) { hit = i; d = e; r = pane[i]; }
    }
    c *= 1.0 - shade * (dark > .5 ? .34 : .14);
    if (hit >= 0) {
        float over = clamp(1.0 - box(mouse, r, radius) / 30.0, 0.0, 1.0), rim = min(24.0 + 6.0 * over, r.w * .32), k = clamp(1.0 + d / rim, 0.0, 1.0), bend = k * k * (50.0 + 12.0 * over);
        vec2 n = vec2(box(at + vec2(1.0, 0.0), r, radius) - box(at - vec2(1.0, 0.0), r, radius), box(at + vec2(0.0, 1.0), r, radius) - box(at - vec2(0.0, 1.0), r, radius));
        n /= max(length(n), .001);
        vec3 bent = vec3(texture2D(sharp, (at + move - n * bend * 1.16) / size).r, texture2D(sharp, (at + move - n * bend) / size).g, texture2D(sharp, (at + move - n * bend * .84) / size).b);
        vec3 g = mix(texture2D(soft, (at + move) / size).rgb, tint, body);
        g = mix(g, bent, k * k * .62);
        vec2 to = mouse - at; float far = length(to);
        g += accent * exp(-far * far / 52000.0) * (dark > .5 ? .13 : .07);
        g += vec3(1.0) * (dark > .5 ? .07 : .22) * exp(-(at.y - r.y) / 24.0);
        float line = 1.0 - smoothstep(.1, 1.2, abs(d + .8));
        float lit = .16 + .60 * pow(max(dot(n, normalize(vec2(-.6, -.8))), 0.0), 2.0) + .20 * pow(max(dot(n, normalize(vec2(.6, .8))), 0.0), 3.0);
        lit += 1.1 * max(dot(n, to / max(far, 1.0)) + .35, 0.0) * exp(-far / 230.0);
        vec2 from = at - r.xy - r.zw * .5;
        float turn = atan(from.y / r.w, from.x / r.z), run = mod(turn - time * .7 + r.y * .004, 6.2832) - 3.1416;          // one light walks round every pane, each at its own moment
        lit += .85 * exp(-run * run * 9.0);
        g = mix(g, vec3(1.0), clamp(line * lit, 0.0, 1.0));
        vec3 film = .5 + .5 * cos(turn * 2.0 + time * .35 + vec3(0.0, 2.1, 4.2) + k * 3.0);          // the thin colours of a soap film, at the edge only
        g += film * k * k * (1.0 - k) * (dark > .5 ? .34 : .20);
        float wave = (at.x * .8 + at.y) / size.y - mod(time * .16, 3.4) + .6;          // a slow reflection over all panes together
        g += vec3(1.0) * exp(-wave * wave * 90.0) * (dark > .5 ? .055 : .12);
        g += vec3(1.0) * k * k * k * .10;
        c = mix(c, g, clamp(.5 - d, 0.0, 1.0));
    }
    float a = corner > 0.0 ? clamp(.5 - box(at, vec4(0.0, 0.0, size), corner), 0.0, 1.0) : 1.0;
    gl_FragColor = vec4(c * a, a);
}
""" % (MOST, MOST, MOST)


class Liquid(QOpenGLWidget):
    live = True

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("root")
        self.setMouseTracking(True)
        self.corner, self.drops, self.down, self.began, self.good = 0, [], False, time.monotonic(), False
        self.prog = self.vbo = None
        self.tex, self.stale = [], True
        self._late = QTimer(self, singleShot=True, interval=140, timeout=self.rebuild)
        self._tick = QTimer(self, interval=16, timeout=self.tick)
        self._tick.setTimerType(Qt.PreciseTimer)
        self._tick.start()
        D.changed.connect(self.rebuild)

    def rebuild(self):
        self.stale = True
        self.update()

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._late.start()

    def tick(self):
        """Move only while the user is looking at this window."""
        busy = self.isVisible() and self.window().isActiveWindow() and D.animations
        self._tick.setInterval(16 if busy else 250)
        if not busy:
            return
        press = bool(QApplication.mouseButtons() & Qt.LeftButton)
        if press and not self.down:
            at = self.mapFromGlobal(QCursor.pos())
            if self.rect().contains(at):
                self.splash(at.x(), at.y())
        self.down = press
        self.update()

    def splash(self, x, y):
        self.drops = [*self.drops[-3:], (x, y, time.monotonic())]

    def panes(self):
        """[(x, y, w, h, top edge it shows from, bottom edge it shows to)]"""
        out = []
        for g in self.findChildren(Glass):
            if not g.isVisible():
                continue
            o, top, low = g.mapTo(self, QPoint(0, 0)), 0, self.height()
            up = g.parentWidget()
            while up and up is not self:
                if isinstance(up.parentWidget(), QScrollArea):
                    v = QRect(up.mapTo(self, QPoint(0, 0)), up.size())
                    top, low = max(top, v.top()), min(low, v.bottom() + 1)
                up = up.parentWidget()
            if o.y() < low and o.y() + g.height() > top:
                out.append((o.x(), o.y(), g.width(), g.height(), top, low))
        return out[:MOST]

    # --- drawing ------------------------------------------------------------
    def initializeGL(self):
        self.prog = QOpenGLShaderProgram(self)
        ok = self.prog.addShaderFromSourceCode(QOpenGLShader.Vertex, VERT) and self.prog.addShaderFromSourceCode(QOpenGLShader.Fragment, FRAG)
        self.prog.bindAttributeLocation("spot", 0)
        if not ok or not self.prog.link():
            log.error("liquid glass shader: %s", self.prog.log())
            self.prog = None
            return
        import struct
        self.vbo = QOpenGLBuffer(QOpenGLBuffer.VertexBuffer)
        self.vbo.create()
        self.vbo.bind()
        raw = struct.pack("8f", -1, -1, 1, -1, -1, 1, 1, 1)
        self.vbo.allocate(raw, len(raw))
        self.vbo.release()
        self.stale = True

    def load(self):
        r = self.devicePixelRatioF()
        img = wallpaper.render(D.theme, max(64, self.width() * r), max(64, self.height() * r))
        for x in self.tex:
            x.destroy()
        self.tex = []
        for i in (img, blur(img)):
            x = QOpenGLTexture(i.convertToFormat(QImage.Format_RGBA8888))
            x.setMinMagFilters(QOpenGLTexture.LinearMipMapLinear, QOpenGLTexture.Linear)
            x.setWrapMode(QOpenGLTexture.MirroredRepeat)
            self.tex.append(x)
        self.stale = False

    def paintGL(self):
        f = self.context().functions()
        f.glClearColor(0, 0, 0, 0)
        f.glClear(0x4000)
        if not self.prog:
            return
        if self.stale:
            self.load()
        p, now, v3 = self.prog, time.monotonic(), lambda h: QVector3D(*QColor(h).getRgbF()[:3])
        f.glDisable(0x0BE2)
        p.bind()
        at = self.mapFromGlobal(QCursor.pos())
        for unit, (name, x) in enumerate(zip(("sharp", "soft"), self.tex)):
            x.bind(unit)
            p.setUniformValue1i(p.uniformLocation(name), unit)
        p.setUniformValue(p.uniformLocation("size"), QVector2D(self.width(), self.height()))
        p.setUniformValue(p.uniformLocation("mouse"), QVector2D(at.x(), at.y()))
        for name, v in (("time", (now - self.began) % 3600 if D.animations else 0), ("radius", D.radius), ("corner", self.corner), ("dark", D.dark), ("body", D.theme.opacity / 100 * .82)):
            p.setUniformValue1f(p.uniformLocation(name), float(v))
        p.setUniformValue(p.uniformLocation("tint"), v3(D.theme.tint))
        p.setUniformValue(p.uniformLocation("accent"), v3(D.accent))
        panes = self.panes()
        p.setUniformValue1i(p.uniformLocation("count"), len(panes))
        for i, (x, y, w, h, top, low) in enumerate(panes):
            p.setUniformValue(p.uniformLocation(f"pane[{i}]"), QVector4D(x, y, w, h))
            p.setUniformValue(p.uniformLocation(f"cut[{i}]"), QVector4D(top, low, 0, 0))
        for i in range(4):
            d = self.drops[i] if i < len(self.drops) else None
            p.setUniformValue(p.uniformLocation(f"drop[{i}]"), QVector4D(d[0], d[1], now - d[2], 1) if d and now - d[2] < 3 else QVector4D(0, 0, 9, 0))
        self.vbo.bind()
        p.enableAttributeArray(0)
        p.setAttributeBuffer(0, 0x1406, 0, 2)
        f.glDrawArrays(5, 0, 4)
        p.disableAttributeArray(0)
        self.vbo.release()
        p.release()
        self.good = True


def real_card():
    """False when OpenGL is missing or only imitated by the processor, where moving glass would be slow."""
    from PySide6.QtGui import QOffscreenSurface, QOpenGLContext
    c, s = QOpenGLContext(), QOffscreenSurface()
    s.create()
    if not c.create() or not c.makeCurrent(s):
        return False
    try:
        name = c.functions().glGetString(0x1F01) or ""
        name = name if isinstance(name, str) else bytes(name).decode("ascii", "replace")
        log.info("graphics: %s", name)
        return bool(name) and not any(w in name.lower() for w in ("llvmpipe", "softpipe", "software", "swrast"))
    finally:
        c.doneCurrent()

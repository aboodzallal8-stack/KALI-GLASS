"""The few X11 calls the glass shell needs: list windows, act on them, reserve screen space. ctypes only, no extra package."""
import ctypes
from ctypes import (CDLL, POINTER, Structure, Union, byref, c_char_p, c_int, c_long, c_ubyte, c_uint, c_ulong, c_void_p, cast, create_string_buffer)

NORMAL, DOCK = "_NET_WM_WINDOW_TYPE_NORMAL", "_NET_WM_WINDOW_TYPE_DOCK"


class _ClientMessage(Structure):
    _fields_ = [("type", c_int), ("serial", c_ulong), ("send_event", c_int), ("display", c_void_p), ("window", c_ulong),
                ("message_type", c_ulong), ("format", c_int), ("data", c_long * 5)]


class _Event(Union):
    _fields_ = [("type", c_int), ("client", _ClientMessage), ("pad", c_long * 24)]


_HANDLER = ctypes.CFUNCTYPE(c_int, c_void_p, c_void_p)


@_HANDLER
def _ignore(display, error):
    return 0      # windows vanish at any moment; a BadWindow must not end the program


class X:
    def __init__(self):
        x = self.x = CDLL("libX11.so.6")
        for name, res, args in (
                ("XOpenDisplay", c_void_p, [c_char_p]), ("XDefaultRootWindow", c_ulong, [c_void_p]), ("XInternAtom", c_ulong, [c_void_p, c_char_p, c_int]),
                ("XGetWindowProperty", c_int, [c_void_p, c_ulong, c_ulong, c_long, c_long, c_int, c_ulong, POINTER(c_ulong), POINTER(c_int), POINTER(c_ulong), POINTER(c_ulong), POINTER(c_void_p)]),
                ("XChangeProperty", c_int, [c_void_p, c_ulong, c_ulong, c_ulong, c_int, c_int, c_void_p, c_int]), ("XFree", c_int, [c_void_p]),
                ("XSendEvent", c_int, [c_void_p, c_ulong, c_int, c_long, c_void_p]), ("XFlush", c_int, [c_void_p]), ("XSync", c_int, [c_void_p, c_int]),
                ("XIconifyWindow", c_int, [c_void_p, c_ulong, c_int]), ("XSelectInput", c_int, [c_void_p, c_ulong, c_long]),
                ("XConnectionNumber", c_int, [c_void_p]), ("XPending", c_int, [c_void_p]), ("XNextEvent", c_int, [c_void_p, c_void_p]),
                ("XGetGeometry", c_int, [c_void_p, c_ulong, POINTER(c_ulong)] + [POINTER(c_int)] * 2 + [POINTER(c_uint)] * 4),
                ("XTranslateCoordinates", c_int, [c_void_p, c_ulong, c_ulong, c_int, c_int, POINTER(c_int), POINTER(c_int), POINTER(c_ulong)]),
                ("XGetSelectionOwner", c_ulong, [c_void_p, c_ulong]), ("XKeysymToKeycode", c_ubyte, [c_void_p, c_ulong]), ("XQueryKeymap", c_int, [c_void_p, c_void_p]), ("XCloseDisplay", c_int, [c_void_p])):
            f = getattr(x, name)
            f.restype, f.argtypes = res, args
        x.XSetErrorHandler.argtypes = [_HANDLER]
        self.d = x.XOpenDisplay(None)
        if not self.d:
            raise OSError("no X display")
        x.XSetErrorHandler(_ignore)
        self.root = x.XDefaultRootWindow(self.d)
        self._atoms = {}

    def close(self):
        self.x.XCloseDisplay(self.d)

    def atom(self, name):
        if name not in self._atoms:
            self._atoms[name] = self.x.XInternAtom(self.d, name.encode(), 0)
        return self._atoms[name]

    # --- reading ------------------------------------------------------------
    def prop(self, win, name):
        """A property as a list of numbers (32-bit format) or bytes (8-bit format); None when absent."""
        kind, fmt, n, left, data = c_ulong(), c_int(), c_ulong(), c_ulong(), c_void_p()
        if self.x.XGetWindowProperty(self.d, win, self.atom(name), 0, 65536, 0, 0, byref(kind), byref(fmt), byref(n), byref(left), byref(data)) or not data:
            return None
        if fmt.value == 32:
            out = list(cast(data, POINTER(c_ulong))[:n.value])
        else:
            out = bytes(cast(data, POINTER(c_ubyte))[:n.value]) if fmt.value == 8 else None
        self.x.XFree(data)
        return out

    def rect(self, win):
        root, x, y, w, h, b, depth = c_ulong(), c_int(), c_int(), c_uint(), c_uint(), c_uint(), c_uint()
        if not self.x.XGetGeometry(self.d, win, byref(root), byref(x), byref(y), byref(w), byref(h), byref(b), byref(depth)):
            return None
        rx, ry, child = c_int(), c_int(), c_ulong()
        self.x.XTranslateCoordinates(self.d, win, self.root, 0, 0, byref(rx), byref(ry), byref(child))
        return rx.value, ry.value, w.value, h.value

    def windows(self):
        """Every managed window: id, type, class, title, desktop, pid, state flags."""
        names = {self.atom(a): a for a in ("_NET_WM_STATE_HIDDEN", "_NET_WM_STATE_SKIP_TASKBAR", "_NET_WM_STATE_FULLSCREEN", "_NET_WM_STATE_MAXIMIZED_VERT")}
        types = {self.atom(a): a for a in (NORMAL, DOCK, "_NET_WM_WINDOW_TYPE_DIALOG", "_NET_WM_WINDOW_TYPE_DESKTOP")}
        active = (self.prop(self.root, "_NET_ACTIVE_WINDOW") or [0])[0]
        out = []
        for w in self.prop(self.root, "_NET_CLIENT_LIST") or []:
            cls = (self.prop(w, "WM_CLASS") or b"").decode("utf-8", "replace").strip("\0").split("\0")
            state = {names[a] for a in self.prop(w, "_NET_WM_STATE") or [] if a in names}
            kind = next((types[a] for a in self.prop(w, "_NET_WM_WINDOW_TYPE") or [] if a in types), NORMAL)
            title = self.prop(w, "_NET_WM_NAME") or self.prop(w, "WM_NAME") or b""
            out.append({"id": w, "type": kind, "cls": [c for c in cls if c], "title": title.decode("utf-8", "replace") if isinstance(title, bytes) else "",
                        "pid": (self.prop(w, "_NET_WM_PID") or [0])[0], "active": w == active, "hidden": "_NET_WM_STATE_HIDDEN" in state,
                        "skip": "_NET_WM_STATE_SKIP_TASKBAR" in state, "fullscreen": "_NET_WM_STATE_FULLSCREEN" in state, "maximized": "_NET_WM_STATE_MAXIMIZED_VERT" in state})
        return out

    def idle(self):
        """Seconds since the mouse or the keyboard was last used. OSError without the screen saver library."""
        s = CDLL("libXss.so.1")
        s.XScreenSaverQueryInfo.argtypes = [c_void_p, c_ulong, c_void_p]
        info = (c_ulong * 8)()          # XScreenSaverInfo: window, state and kind (two ints), since, idle, mask
        if not s.XScreenSaverQueryInfo(self.d, self.root, info):
            raise OSError(95, "XScreenSaver")
        return info[3] / 1000

    def pressed(self, keysym):
        """True while this key is held down."""
        held, k = create_string_buffer(32), self.x.XKeysymToKeycode(self.d, keysym)
        self.x.XQueryKeymap(self.d, held)
        return bool(k and held.raw[k >> 3] >> (k & 7) & 1)

    # --- acting -------------------------------------------------------------
    def _tell(self, win, kind, *data):
        e = _Event()
        e.client = _ClientMessage(33, 0, 1, self.d, win, self.atom(kind), 32, (c_long * 5)(*(list(data) + [0] * 5)[:5]))
        self.x.XSendEvent(self.d, self.root, 0, (1 << 19) | (1 << 20), byref(e))
        self.x.XSync(self.d, 0)

    def activate(self, win):
        self._tell(win, "_NET_ACTIVE_WINDOW", 2, 0, 0)

    def minimize(self, win):
        self.x.XIconifyWindow(self.d, win, 0)
        self.x.XFlush(self.d)

    def shut(self, win):
        self._tell(win, "_NET_CLOSE_WINDOW", 0, 2)

    def fullscreen(self, win, on=True):
        self._tell(win, "_NET_WM_STATE", int(on), self.atom("_NET_WM_STATE_FULLSCREEN"), 0, 2)

    def move(self, win, x, y):
        """Put a window on another spot. A full-screen or maximized one has to let go first, or it stays on its screen."""
        self.fullscreen(win, False)
        self._tell(win, "_NET_WM_STATE", 0, self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ"), 2)
        self._tell(win, "_NET_MOVERESIZE_WINDOW", 1 | 1 << 8 | 1 << 9 | 2 << 12, x, y)

    def maximize(self, win):
        self._tell(win, "_NET_WM_STATE", 1, self.atom("_NET_WM_STATE_MAXIMIZED_VERT"), self.atom("_NET_WM_STATE_MAXIMIZED_HORZ"), 2)

    def above(self, win, on=True):
        self._tell(win, "_NET_WM_STATE", int(on), self.atom("_NET_WM_STATE_ABOVE"), 0, 2)

    def composited(self):
        return bool(self.x.XGetSelectionOwner(self.d, self.atom("_NET_WM_CM_S0")))

    def set_numbers(self, win, name, values, kind="CARDINAL"):
        arr = (c_ulong * len(values))(*values)
        self.x.XChangeProperty(self.d, win, self.atom(name), self.atom(kind), 32, 0, arr, len(values))
        self.x.XSync(self.d, 0)

    def reserve_bottom(self, win, x, width, height):
        """Maximized windows stop above this many pixels."""
        self.set_numbers(win, "_NET_WM_STRUT_PARTIAL", [0, 0, 0, height, 0, 0, 0, 0, 0, 0, x, x + width - 1])

    # --- events -------------------------------------------------------------
    def watch_root(self):
        """Get told about window list, focus and workspace changes. Returns the socket to wait on."""
        self.x.XSelectInput(self.d, self.root, 1 << 22)     # PropertyChangeMask
        self.x.XFlush(self.d)
        return self.x.XConnectionNumber(self.d)

    def drain(self):
        n, buf = 0, create_string_buffer(192)
        while self.x.XPending(self.d):
            self.x.XNextEvent(self.d, buf)
            n += 1
        return n

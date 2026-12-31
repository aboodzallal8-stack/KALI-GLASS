"""The login screen (LightDM's GTK greeter) in glass. Files are prepared as the user; one fixed root command installs them."""
import getpass
import re
import shutil
from pathlib import Path

from PySide6.QtCore import QRect, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter, QPainterPath

from . import lens, wallpaper
from .themes import readable
from .util import data_dir, log, run, write_atomic

T = lambda s: s
CONF = Path("/etc/lightdm/lightdm-gtk-greeter.conf")
KEPT = Path("/etc/lightdm/lightdm-gtk-greeter.conf.before-kali-glass")
THEME = Path("/usr/share/themes/KALI-GLASS-Login")
PANE = 526, 250            # login window
TOP = .60                  # its middle, as a share of the screen height

INSTALL = """set -e
d="$1"
[ -e "$3" ] || cp -a "$2" "$3"
rm -rf "$4"
install -d -m755 "$4/gtk-3.0"
install -m644 "$d/index.theme" "$4/index.theme"
install -m644 "$d/gtk.css" "$d/pane.png" "$4/gtk-3.0/"
install -m644 "$d/login.png" "$d/face.png" "$4/"
cat "$d/greeter.conf" > "$2"
"""
REMOVE = """set -e
if [ -e "$2" ]; then cat "$2" > "$1"; rm -f "$2"; fi
rm -rf "$3"
"""


def problem():
    if not CONF.is_file() or not shutil.which("lightdm-gtk-greeter") and not Path("/usr/sbin/lightdm-gtk-greeter").exists():
        return T("This works with LightDM and its GTK login screen, Kali's default. It was not found here.")
    return "" if shutil.which("pkexec") else T("pkexec is not installed.")


def installed():
    return KEPT.exists() and THEME.is_dir()


def with_values(text, values):
    """Set keys in the [greeter] section and leave every other line alone."""
    lines = text.splitlines()
    start = next((i for i, n in enumerate(lines) if n.strip() == "[greeter]"), None)
    if start is None:
        lines += ["[greeter]"]
        start = len(lines) - 1
    end = next((i for i in range(start + 1, len(lines)) if lines[i].lstrip().startswith("[")), len(lines))
    body = [n for n in lines[start + 1:end] if (at := re.match(r"\s*([\w-]+)\s*=", n)) is None or at[1] not in values]
    return "\n".join(lines[:start + 1] + [f"{k} = {v}" for k, v in values.items()] + body + lines[end:]) + "\n"


def css(th):
    ink = "#ffffff"
    accent, on = th.accent, readable("#ffffff", th.accent)
    return f"""@import url("resource:///org/gtk/libgtk/theme/Adwaita/gtk-contained-dark.css");
* {{ font-family: "Readex Pro", "Noto Sans Arabic", "Cantarell", sans-serif; outline: none; }}
window, #screen_overlay {{ background-color: transparent; color: {ink}; }}
#panel_window, #panel_window menubar, #panel_window menubar > menuitem {{ background: transparent; border: none; box-shadow: none; color: {ink}; text-shadow: 0 1px 3px rgba(0,0,0,.6); }}
#panel_window menubar {{ padding: 12px 18px; }}
#panel_window menubar > menuitem {{ padding: 6px 12px; border-radius: 16px; }}
#panel_window menubar > menuitem:hover {{ background-color: rgba(255,255,255,.18); }}
#panel_window #clock_menuitem, #panel_window #clock_menuitem label {{ font-size: 15px; font-weight: 500; color: {ink}; }}
menu {{ background-color: rgba(22,28,38,.96); border: 1px solid rgba(255,255,255,.22); border-radius: 12px; padding: 6px; color: {ink}; }}
menu menuitem {{ padding: 7px 14px; border-radius: 8px; }}
menu menuitem:hover {{ background-color: {accent}; color: {on}; }}
#login_window {{
  background-color: transparent; background-image: url("pane.png"); background-size: 100% 100%; background-repeat: no-repeat;
  border: none; border-radius: 34px; box-shadow: none; color: {ink};
}}
#content_frame, #content_frame > border, #buttonbox_frame, #buttonbox_frame > border {{ background: transparent; border: none; box-shadow: none; }}
#content_frame {{ padding: 14px 22px 0 22px; }}
#buttonbox_frame {{ padding: 6px 22px 6px 22px; }}
#user_image_border, #user_image_border > border {{ background: transparent; border: none; box-shadow: none; }}
#user_image {{ color: {ink}; padding: 4px; }}
#user_combobox button, #user_combobox button:hover, #user_combobox button:active {{ background: transparent; border: none; box-shadow: none; color: {ink}; font-size: 19px; font-weight: 500; }}
#user_combobox arrow {{ color: {ink}; }}
entry {{
  min-height: 44px; min-width: 290px; padding: 0 18px; border-radius: 22px; font-size: 15px; color: {ink}; caret-color: {ink};
  background-color: rgba(255,255,255,.13); background-image: none; border: 1px solid rgba(255,255,255,.34); box-shadow: inset 0 1px 0 rgba(255,255,255,.22);
}}
entry:focus {{ background-color: rgba(255,255,255,.20); border-color: {accent}; box-shadow: 0 0 0 3px alpha({accent}, .35); }}
entry selection {{ background-color: {accent}; color: {on}; }}
#login_window button.text-button, #power_window button.text-button {{
  min-height: 38px; padding: 0 22px; border-radius: 20px; font-size: 14px; font-weight: 500; color: {ink}; text-shadow: none;
  background-image: none; background-color: rgba(255,255,255,.14); border: 1px solid rgba(255,255,255,.30); box-shadow: none; transition: 160ms ease-out;
}}
#login_window button.text-button:hover, #power_window button.text-button:hover {{ background-color: rgba(255,255,255,.26); }}
#login_window #login_button {{ min-width: 120px; }}
#login_window #login_button, #power_window #power_ok_button {{ background-color: {accent}; color: {on}; border-color: rgba(255,255,255,.45); }}
#login_window #login_button:hover, #power_window #power_ok_button:hover {{ background-color: shade({accent}, 1.15); }}
#login_window button:focus, #power_window button:focus {{ box-shadow: 0 0 0 3px rgba(255,255,255,.35); }}
#greeter_infobar, #greeter_infobar > revealer > box {{ background: transparent; border: none; color: #ffd7dc; font-weight: 500; }}
#power_window {{ background-color: rgba(22,28,38,.94); border: 1px solid rgba(255,255,255,.25); border-radius: 26px; color: {ink}; }}
"""


def pictures(th, w, h):
    """(background with a greeting in both languages, the pane cut for the login window's place, a face, that place)."""
    wall = wallpaper.render(th, w, h, th.wallpaper, th.seed)
    box = QRect((w - PANE[0]) // 2, int(h * TOP) - PANE[1] // 2, *PANE)
    glass = lens.pane(wall, box, 34, th.tint if th.dark else "#101820", .22 if th.dark else .42, 1, True)
    p = QPainter(wall)
    p.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    y = box.top() - int(h * .27)
    for text, px, weight, dy, a in (("KALI GLASS", 26, QFont.Medium, 0, .85), ("أهلاً بك   Welcome", max(40, h // 17), QFont.Light, 46, 1.0)):
        f = QFont("Readex Pro")
        f.setPixelSize(px)
        f.setWeight(weight)
        p.setFont(f)
        r = QRectF(0, y + dy, w, px * 1.7)
        p.setPen(QColor(0, 0, 0, 110))
        p.drawText(r.translated(0, 2), Qt.AlignCenter, text)
        c = QColor("white")
        c.setAlphaF(a)
        p.setPen(c)
        p.drawText(r, Qt.AlignCenter, text)
    p.end()
    face = QImage(112, 112, QImage.Format_ARGB32_Premultiplied)          # for accounts without a picture of their own
    face.fill(Qt.transparent)
    p = QPainter(face)
    p.setRenderHint(QPainter.Antialiasing)
    g = QLinearGradient(0, 0, 112, 112)
    g.setColorAt(0, QColor(th.accent))
    g.setColorAt(1, QColor(th.accent2))
    round_ = QPainterPath()
    round_.addEllipse(2, 2, 108, 108)
    p.setClipPath(round_)
    p.fillPath(round_, g)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(255, 255, 255, 235))
    p.drawEllipse(38, 26, 36, 36)
    p.drawEllipse(20, 70, 72, 72)
    p.end()
    return wall, glass, face, box


def preview(th, w, h):
    """What the login screen will look like."""
    wall, glass, face, box = pictures(th, w, h)
    p = QPainter(wall)
    p.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
    p.drawImage(box.topLeft(), glass)
    p.drawImage(QRect(box.x() + 50, box.y() + 66, 80, 80), face)
    p.setPen(QColor("white"))
    f = QFont("Readex Pro")
    f.setPixelSize(19)
    p.setFont(f)
    p.drawText(box.x() + 162, box.y() + 84, getpass.getuser())
    p.setPen(QColor(255, 255, 255, 90))
    p.setBrush(QColor(255, 255, 255, 40))
    p.drawRoundedRect(QRectF(box.x() + 152, box.y() + 115, 328, 46), 23, 23)
    p.setBrush(QColor(th.accent))
    p.drawRoundedRect(QRectF(box.x() + 314, box.y() + 180, 166, 40), 20, 20)
    p.end()
    return wall


def prepare(th, w, h, conf=None):
    d = data_dir() / "login"
    d.mkdir(parents=True, exist_ok=True)
    for name, img in zip(("login.png", "pane.png", "face.png"), pictures(th, w, h)):
        if not img.save(str(d / name)):
            raise OSError(T("The pictures could not be saved."))
    write_atomic(d / "gtk.css", css(th))
    write_atomic(d / "index.theme", "[Desktop Entry]\nType=X-GNOME-Metatheme\nName=KALI-GLASS-Login\n\n[X-GNOME-Metatheme]\nGtkTheme=KALI-GLASS-Login\n")
    base = KEPT if KEPT.exists() else CONF
    write_atomic(d / "greeter.conf", with_values((conf if conf is not None else base.read_text("utf-8", "replace")), {
        "theme-name": THEME.name, "background": THEME / "login.png", "user-background": "false", "position": f"50%,center {TOP:.0%},center",
        "clock-format": "%A  %d %B   %H:%M", "indicators": "~host;~spacer;~clock;~spacer;~layout;~language;~session;~a11y;~power",
        "default-user-image": THEME / "face.png", "round-user-image": "true", "xft-antialias": "true", "xft-hintstyle": "slight"}))
    return d


def install(th, w, h):
    d = prepare(th, w, h)
    ok, why = run("pkexec", "sh", "-c", INSTALL, "kali-glass-login", str(d), str(CONF), str(KEPT), str(THEME), timeout=180)
    log.info("login screen: %s", why or "installed")
    return ok, why


def remove():
    return run("pkexec", "sh", "-c", REMOVE, "kali-glass-login", str(CONF), str(KEPT), str(THEME), timeout=180)

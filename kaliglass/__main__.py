import argparse
import os
import signal
import sys
from pathlib import Path

from . import __version__


def play(url):
    """Also used by the menu entry and by links on the website, so Roblox must open even when something here fails."""
    from .core import servers
    from .core.settings import Settings
    from .core.util import log, setup_logging
    from .ui.i18n import set_language, t
    setup_logging()
    s = Settings()
    set_language(s["language"])
    run = servers.Session(s, t)
    try:
        run.play(url)
    except Exception:
        log.exception("playing")
        return 0 if hasattr(run, "began") else 1          # 1 lets the start script open Sober itself
    return 0


def main():
    ap = argparse.ArgumentParser(prog="kali-glass", description="Liquid Glass desktop customization for Kali Linux and Linux Mint")
    ap.add_argument("--version", action="version", version=f"KALI GLASS {__version__}")
    ap.add_argument("--page", help="open on this page, for example: themes, flags, backup")
    ap.add_argument("--check", action="store_true", help="build every page without showing a window, then exit")
    ap.add_argument("--safe", action="store_true", help="use the version that was installed, not one fetched by the updater")
    ap.add_argument("--shell", action="store_true", help="run the glass panel, dock and desktop cards")
    ap.add_argument("--shell-off", action="store_true", help="stop the glass shell and put the XFCE panel back")
    ap.add_argument("--quick", action="store_true", help="open the glass shell's search and quick controls")
    ap.add_argument("--screen", action="store_true", help="bring back the screen size and wallpaper chosen in the app, as at login")
    ap.add_argument("--doctor", action="store_true", help="check what the Roblox part needs and print a report; changes and sends nothing")
    ap.add_argument("--play", nargs="?", const="", metavar="LINK", help="open Roblox with your settings and look for a good server")
    a = ap.parse_args()
    if a.quick:
        from .core import shellctl
        return 0 if shellctl.quick() else 1
    if not os.environ.pop("KALIGLASS_COPY", None) and not a.safe:      # popped, so programs started from here do not inherit it
        from .core import update
        update.hand_over(sys.argv[1:])         # does not come back when a newer copy exists
    if a.play is not None:
        return play(a.play)
    if a.doctor:
        from .core import checkup
        from .core.settings import Settings
        print(checkup.text(checkup.look(Settings())))
        return 0
    if a.screen:
        from .core import desktop, display
        from .core.util import log, setup_logging
        setup_logging()
        if display._kept().exists():
            ok, why = display.bring_back()
            ok or log.warning("screen size: %s", why)
        be = desktop.detect()
        if be.id == "xfce":
            display.bring_back_wallpaper(be)
        return 0
    if a.shell_off:
        from .core import shellctl
        shellctl.set_autostart(False)
        ok, why = shellctl.stop()
        print("The panel is back as it was." if ok else why)
        return 0 if ok else 1
    if a.shell:
        from .core.util import setup_logging
        from .ui import shell
        setup_logging()
        return shell.main()
    if a.check:
        os.environ["QT_QPA_PLATFORM"] = "offscreen"
    elif not (os.environ.get("DISPLAY") or os.environ.get("WAYLAND_DISPLAY")):
        sys.exit("KALI GLASS needs a graphical session. Start it from your desktop, not from a text console.")
    elif os.geteuid() == 0:
        print("Running as root: changes apply to root's desktop, not to your own user's.", file=sys.stderr)
    from .core.util import ASSETS, log, setup_logging
    setup_logging()
    try:
        from PySide6.QtCore import Qt, QTimer
        from PySide6.QtGui import QIcon, QSurfaceFormat
        from PySide6.QtWidgets import QApplication
    except ImportError as e:
        sys.exit(f"PySide6 is missing or broken ({e}). Run install.sh again, or: sudo apt install python3-pyside6.qtwidgets python3-pyside6.qtsvg")
    from .core import desktop, display, effects, looks, servers, shader, shellctl, wallpaper
    from .ui.glass import D, later, load_fonts
    from .ui.i18n import lang, t
    from .ui.window import PAGES, Context, Window

    fmt = QSurfaceFormat.defaultFormat()
    fmt.setAlphaBufferSize(8)              # see-through window corners with the moving glass
    QSurfaceFormat.setDefaultFormat(fmt)
    app = QApplication(["kali-glass"])     # also becomes the window class that the menu entry matches
    app.setApplicationName("kali-glass")
    app.setApplicationDisplayName("KALI GLASS")
    app.setDesktopFileName("kali-glass")
    app.setWindowIcon(QIcon(str(ASSETS / "kali-glass.svg")))
    app.setStyle("Fusion")
    load_fonts()

    def crash(kind, value, tb):
        log.error("unexpected error", exc_info=(kind, value, tb))
        if ctx and ctx.window:
            ctx.toast(f"{kind.__name__}: {value}", "no")
    ctx = None
    sys.excepthook = crash
    ctx = Context()
    app.setLayoutDirection(Qt.RightToLeft if lang() == "ar" else Qt.LeftToRight)
    app.setStyleSheet(D.qss())
    win = Window(ctx)
    keys = [e[0] for e in PAGES if e]
    if a.check:
        for k in keys:
            win.open(k)
        print(f"KALI GLASS {__version__}: {len(keys)} pages built, desktop: {ctx.backend.name}")
        return 0
    if a.page in keys:
        win.open(a.page)
    win.show()
    def catch_up():
        """Bring what earlier versions left running or installed up to this version."""
        effects.refresh(ctx.backend, ctx.settings["picom"])
        shellctl.renew(ctx.backend)
        looks.retire()
        if shader.on():
            shader.put(**ctx.settings["shader"])
        keep = ctx.settings["wallpaper_on"]
        if keep is None and ctx.backend.id == "xfce":          # set with an earlier version, which did not write it down
            path, style = ctx.backend.current_wallpaper("")
            if Path(path).parent == wallpaper.pictures_dir():
                ctx.settings.put("wallpaper_on", [path, next((m for m, (n, _) in desktop.WALL_MODES.items() if n == style), "zoom")])
        display.at_login()
        if servers.always():
            servers.set_always(True)
        elif ctx.settings["finder"] and not ctx.settings["finder_taken"]:
            return servers.take_over()

    def caught_up(taken, err):
        if taken:
            ctx.settings.put("finder_taken", True)
            ctx.toast(t("Roblox now opens through KALI GLASS, which finds the best server on every map. Turn it off under Roblox, Best server."))
    later(ctx, catch_up, caught_up)
    if ctx.settings["auto_update"]:
        QTimer.singleShot(1500, lambda: ctx.update_now(quiet=True, now=True))
        again = QTimer(interval=3600 * 1000, timeout=lambda: ctx.update_now(quiet=True))
        again.start()
    log.info("KALI GLASS %s started", __version__)
    signal.signal(signal.SIGINT, lambda *_: app.quit())
    tick = QTimer(timeout=lambda: None)   # lets Python notice Ctrl+C
    tick.start(500)
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())

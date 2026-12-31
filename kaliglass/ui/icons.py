"""Line icons drawn on a 24-unit grid."""
from functools import lru_cache

from PySide6.QtCore import QByteArray, QRectF, Qt
from PySide6.QtGui import QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

I = {
    "dashboard": '<path d="M4 17a8.5 8.5 0 1 1 16 0"/><path d="M12 15l4-5"/><circle cx="12" cy="15.5" r="1.4"/>',
    "themes": '<path d="M9.5 3.5C6.6 7 4.5 9.7 4.5 12.5a5 5 0 0 0 10 0c0-2.800-2.100-5.500-5-9z"/><path d="M16.500 10.500c1.900 2.300 3 4 3 5.700a3.300 3.300 0 0 1-5.700 2.200"/>',
    "studio": '<path d="M5 4v7M5 15v5M12 4v3M12 11v9M19 4v9M19 17v3"/><circle cx="5" cy="13" r="2"/><circle cx="12" cy="9" r="2"/><circle cx="19" cy="15" r="2"/>',
    "wallpaper": '<rect x="3.500" y="5" width="17" height="14" rx="3"/><path d="M4 16l4.500-4.500 4 4 2.500-2.500 5 5"/><circle cx="15.500" cy="9.300" r="1.300"/>',
    "desktop": '<rect x="3" y="4" width="18" height="12.500" rx="2.500"/><path d="M9 20.500h6M12 16.500v4"/>',
    "windows": '<rect x="3.500" y="3.500" width="12" height="11" rx="2.500"/><path d="M19 9v8.500a2.500 2.500 0 0 1-2.500 2.500H9M3.500 7.500h12"/>',
    "effects": '<circle cx="10" cy="12" r="6.500"/><path d="M14 6.200a6.500 6.500 0 1 1 0 11.600M7.500 9.500a3.500 3.500 0 0 1 2.500-1.500"/>',
    "performance": '<path d="M3 12.500h4l2.500-7 4.500 13 2.500-6H21"/>',
    "compat": '<path d="M12 3l7.500 3v5.500c0 4.500-3 7.800-7.500 9.500-4.500-1.700-7.500-5-7.500-9.500V6z"/><path d="M8.500 12l2.500 2.500 4.500-5"/>',
    "flags": '<path d="M6 21V4M6 5c4-2.500 7 2.200 12 0v8.500c-5 2.200-8-2.500-12 0"/>',
    "backup": '<path d="M4 12a8 8 0 1 0 2.600-5.900L4 8.500"/><path d="M4 4v4.500h4.500M12 7.500V12l3 2"/>',
    "settings": '<circle cx="12" cy="12" r="3.200"/><path d="M12 3v2.600M12 18.400V21M3 12h2.600M18.400 12H21M5.600 5.600l1.900 1.900M16.500 16.500l1.900 1.900M5.600 18.400l1.900-1.900M16.500 7.500l1.900-1.900"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 3v1.500M12 19.500V21M3 12h1.500M19.500 12H21M5.600 5.600l1 1M17.400 17.400l1 1M5.600 18.400l1-1M17.400 6.600l1-1"/>',
    "moon": '<path d="M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z"/>',
    "login": '<circle cx="12" cy="8" r="3.500"/><path d="M5 20c.8-4 3.500-6 7-6s6.200 2 7 6"/>',
    "search": '<circle cx="10.500" cy="10.500" r="6"/><path d="M15 15l5 5"/>',
    "close": '<path d="M7 7l10 10M17 7L7 17"/>', "min": '<path d="M6 12h12"/>', "max": '<rect x="6.500" y="6.500" width="11" height="11" rx="2.500"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>', "check": '<path d="M5 12.500l4.500 4.500L19 7.500"/>',
    "trash": '<path d="M5 7h14M9.500 7V4.500h5V7M7 7l.8 12.500h8.400L17 7M10.500 10.500v5.500M13.500 10.500v5.500"/>',
    "export": '<path d="M12 15V4M8 8l4-4 4 4M5 14v4.500A1.500 1.500 0 0 0 6.500 20h11a1.500 1.500 0 0 0 1.500-1.500V14"/>',
    "import": '<path d="M12 4v11M8 11l4 4 4-4M5 14v4.500A1.500 1.500 0 0 0 6.500 20h11a1.500 1.500 0 0 0 1.500-1.500V14"/>',
    "copy": '<rect x="8.500" y="8.500" width="11" height="11" rx="2.500"/><path d="M15.500 5.500a1 1 0 0 0-1-1h-8a2 2 0 0 0-2 2v8a1 1 0 0 0 1 1"/>',
    "warn": '<path d="M12 4l9 15.500H3z"/><path d="M12 10v4.500M12 17v.2"/>', "info": '<circle cx="12" cy="12" r="8.500"/><path d="M12 11v5M12 8v.2"/>',
    "refresh": '<path d="M19.500 12A7.500 7.500 0 1 1 17 6.400L19.500 8.500M19.500 4v4.500H15"/>',
    "edit": '<path d="M5 19l1-4L16 5l3 3L9 18z"/>', "shuffle": '<path d="M4 7h3.500l9 10H20M4 17h3.500l2.500-2.800M14 9.800L16.500 7H20M17.500 4.500L20 7l-2.500 2.500M17.500 14.500L20 17l-2.500 2.500"/>',
    "cloud": '<path d="M7 18.500a4 4 0 0 1-.4-8 5.500 5.500 0 0 1 10.600-1.200A4.600 4.600 0 0 1 17 18.500z"/>',
    "rain": '<path d="M7 14.500a4 4 0 0 1-.4-8A5.500 5.500 0 0 1 17.200 5.300 4.600 4.600 0 0 1 17 14.500z"/><path d="M8.500 17.500l-1 2.500M12.500 17.500l-1 2.500M16.500 17.500l-1 2.500"/>',
    "snow": '<path d="M7 14.500a4 4 0 0 1-.4-8A5.500 5.500 0 0 1 17.200 5.300 4.600 4.600 0 0 1 17 14.500z"/><path d="M8 18v.1M12 17.500v.1M16 18v.1M10 20.800v.1M14 20.800v.1"/>',
    "storm": '<path d="M7 14.500a4 4 0 0 1-.4-8A5.500 5.500 0 0 1 17.200 5.300 4.600 4.600 0 0 1 17 14.500"/><path d="M12.500 11.500l-2.500 4.500h4l-2.500 4.500"/>',
    "fog": '<path d="M7.500 12.500a4 4 0 0 1 .1-7A5.500 5.500 0 0 1 17.200 6a4 4 0 0 1 .8 6.500M4 16h12M8 19.500h12"/>',
    "music": '<path d="M9 17.500V6l10-2v11.500"/><circle cx="6.800" cy="17.500" r="2.300"/><circle cx="16.800" cy="15.500" r="2.300"/>',
    "play": '<path d="M8 5.500l10.500 6.500L8 18.500z"/>', "pause": '<path d="M8.500 6v12M15.500 6v12"/>', "prev": '<path d="M18 6l-8.500 6L18 18zM6 6v12"/>', "next": '<path d="M6 6l8.500 6L6 18zM18 6v12"/>',
    "dock": '<rect x="3" y="4" width="18" height="16" rx="3"/><rect x="6.500" y="13.500" width="11" height="4" rx="2"/>',
    "display": '<rect x="3" y="4.500" width="18" height="12" rx="2.500"/><path d="M8 20h8M7.500 12.500l3-3.500 2.500 2.500 3.500-4"/>',
    "clean": '<path d="M14 4l-3.500 8M7 11.500l9 4M6.500 12.500C6 16 5 18 3.500 19.500c4 1.500 8 1.500 10.500 0 .8-1.300 1.300-2.500 1.500-4"/>',
    "rocket": '<path d="M13.500 14.500L9.500 10.500C11.500 6 15 4 20 4c0 5-2 8.500-6.500 10.500zM9.500 10.500H6L4 13.500l3.500.5M13.500 14.500V18l-3 2-.5-3.500M6.500 16.500L4 20l3.500-2.500"/>',
    "expand": '<path d="M9 4H4v5M15 4h5v5M9 20H4v-5M15 20h5v-5"/>',
    "folder": '<path d="M3.500 7a2 2 0 0 1 2-2H10l2 2.500h6.500a2 2 0 0 1 2 2V17a2 2 0 0 1-2 2h-13a2 2 0 0 1-2-2z"/>',
}


@lru_cache(maxsize=600)
def pixmap(name, color, size=20, ratio=2.0):
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.7" '
           f'stroke-linecap="round" stroke-linejoin="round">{I[name]}</svg>')
    pm = QPixmap(int(size * ratio), int(size * ratio))
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, size * ratio, size * ratio))
    p.end()
    pm.setDevicePixelRatio(ratio)
    return pm


def icon(name, color, size=20):
    return QIcon(pixmap(name, color, size))

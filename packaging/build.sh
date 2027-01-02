#!/bin/bash
# Builds dist/KALI_GLASS.deb and dist/KALI_GLASS.zip
set -euo pipefail
cd "$(dirname "$(readlink -f "$0")")/.."
version="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' kaliglass/__init__.py)"
rm -rf dist
mkdir -p dist
tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
chmod 755 "$tmp"

# --- .deb
d="$tmp/deb"
mkdir -p "$d/DEBIAN" "$d/usr/bin" "$d/usr/share/kali-glass" "$d/usr/share/applications" "$d/usr/share/icons/hicolor/scalable/apps" "$d/usr/share/doc/kali-glass"
cp -r kaliglass "$d/usr/share/kali-glass/"
find "$d" -name __pycache__ -type d -prune -exec rm -rf {} +
cat > "$d/usr/bin/kali-glass" <<'EOF'
#!/bin/sh
cd /usr/share/kali-glass && exec /usr/bin/python3 -B -m kaliglass "$@"
EOF
cp packaging/kali-glass.desktop "$d/usr/share/applications/"
cp kaliglass/assets/kali-glass.svg "$d/usr/share/icons/hicolor/scalable/apps/"
cp README.md "$d/usr/share/doc/kali-glass/"
cat > "$d/usr/share/doc/kali-glass/copyright" <<'EOF'
KALI GLASS is an independent project, not affiliated with Kali Linux, Apple, Roblox or Sober.
The bundled Readex Pro font is under the SIL Open Font License 1.1:
see /usr/share/kali-glass/kaliglass/assets/fonts/OFL.txt
EOF
find "$d" -type d -exec chmod 755 {} +
find "$d" -type f -exec chmod 644 {} +
chmod 755 "$d/usr/bin/kali-glass"
cat > "$d/DEBIAN/control" <<EOF
Package: kali-glass
Version: $version
Architecture: all
Maintainer: KALI GLASS <kali-glass@localhost>
Section: x11
Priority: optional
Installed-Size: $(du -sk "$d/usr" | cut -f1)
Depends: python3 (>= 3.11), python3-pyside6.qtcore, python3-pyside6.qtgui, python3-pyside6.qtwidgets, python3-pyside6.qtsvg, python3-psutil, libxcb-cursor0, libx11-6, libglib2.0-bin, x11-xserver-utils
Recommends: picom, python3-pyside6.qtopengl, python3-pyside6.qtopenglwidgets, libnotify-bin, iputils-ping, pkexec
Description: Liquid Glass desktop customization suite
 Glass panel and dock, themes, wallpapers, window and screen settings, blur,
 live readings, a cleaner, backups and a Roblox FastFlag editor in one app.
 Works with XFCE, Cinnamon, GNOME and KDE Plasma.
EOF
dpkg-deb --root-owner-group --build "$d" dist/KALI_GLASS.deb >/dev/null

# --- what the app's own updater downloads
rm -rf release
mkdir -p release
python3 - "$version" <<'EOF'
import hashlib, json, os, sys, zipfile
with zipfile.ZipFile("release/kali-glass-app.zip", "w", zipfile.ZIP_DEFLATED) as z:
    for folder, dirs, files in sorted(os.walk("kaliglass")):
        if "__pycache__" not in folder:
            for f in sorted(files):
                z.write(os.path.join(folder, f))
raw = open("release/kali-glass-app.zip", "rb").read()
name = f"kali-glass-app-{sys.argv[1]}.zip"
open("release/" + name, "wb").write(raw)          # kali-glass-app.zip stays for versions up to 1.3.0
json.dump({"version": sys.argv[1], "file": name, "sha256": hashlib.sha256(raw).hexdigest()}, open("release/version.json", "w"), indent=1)
EOF
cp dist/KALI_GLASS.deb release/

# --- .zip with the whole project and the .deb inside
z="$tmp/KALI_GLASS"
mkdir "$z"
cp -r kaliglass tests packaging README.md requirements.txt install.sh run.sh uninstall.sh "$z/"
cp dist/KALI_GLASS.deb "$z/"
find "$z" \( -name __pycache__ -o -name .pytest_cache \) -type d -prune -exec rm -rf {} +
chmod 755 "$z"/*.sh "$z"/packaging/build.sh
(cd "$tmp" && python3 - "$OLDPWD/dist/KALI_GLASS.zip" <<'EOF'
import os, sys, zipfile
with zipfile.ZipFile(sys.argv[1], "w", zipfile.ZIP_DEFLATED) as z:      # zipfile keeps the executable bits
    for folder, _, files in sorted(os.walk("KALI_GLASS")):
        for f in sorted(files):
            z.write(os.path.join(folder, f))
EOF
)
ls -l dist

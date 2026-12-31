#!/bin/bash
# Installs KALI GLASS for the current user. Needs no root and changes nothing outside your home folder.
set -euo pipefail
here="$(dirname "$(readlink -f "$0")")"
app="$HOME/.local/opt/kali-glass"
bin="$HOME/.local/bin"
share="${XDG_DATA_HOME:-$HOME/.local/share}"
say() { printf '\033[1;36m%s\033[0m\n' "$*"; }
die() { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }

if [ "$(id -u)" = 0 ] && [ "${KALIGLASS_ALLOW_ROOT:-}" != 1 ]; then
    die "Run this as your normal user, not with sudo. (Really using a root desktop? KALIGLASS_ALLOW_ROOT=1 ./install.sh)"
fi
command -v python3 >/dev/null || die "Python 3 is missing: sudo apt install python3"
python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' || die "Python 3.11 or newer is needed."

say "Copying the app to $app"
mkdir -p "$app" "$bin" "$share/applications" "$share/icons/hicolor/scalable/apps"
rm -rf "$app/kaliglass"
cp -r "$here/kaliglass" "$app/kaliglass"
find "$app/kaliglass" -name __pycache__ -type d -prune -exec rm -rf {} +
cp "$here/uninstall.sh" "$app/uninstall.sh"

if [ -z "${KALIGLASS_FORCE_VENV:-}" ] && /usr/bin/python3 -c 'import PySide6.QtWidgets, PySide6.QtSvg, psutil' 2>/dev/null; then
    say "Using the system's PySide6"
    py=/usr/bin/python3
else
    say "Downloading PySide6 into a private folder (about 100 MB, once)"
    [ -x "$app/venv/bin/python" ] || python3 -m venv "$app/venv" || die "Python cannot make a private folder. Run: sudo apt install python3-venv   and then ./install.sh again."
    "$app/venv/bin/python" -m pip install --quiet --disable-pip-version-check -r "$here/requirements.txt" || die "The download failed. Check your internet connection and run ./install.sh again."
    py="$app/venv/bin/python"
fi

cat > "$bin/kali-glass" <<EOF
#!/bin/sh
cd "$app" && exec "$py" -m kaliglass "\$@"
EOF
chmod 755 "$bin/kali-glass" "$app/uninstall.sh"
cp "$here/kaliglass/assets/kali-glass.svg" "$share/icons/hicolor/scalable/apps/kali-glass.svg"
sed "s|^Exec=.*|Exec=\"$bin/kali-glass\"|" "$here/packaging/kali-glass.desktop" > "$share/applications/kali-glass.desktop"
command -v update-desktop-database >/dev/null && update-desktop-database "$share/applications" 2>/dev/null || true

say "Checking that it starts"
if ! out="$("$bin/kali-glass" --check 2>&1)"; then
    echo "$out" >&2
    die "KALI GLASS is copied but does not start. If a library is named above, try: sudo apt install libxcb-cursor0 libegl1 libxkbcommon-x11-0"
fi
echo "$out" | tail -1
libs="$(PATH="$PATH:/usr/sbin:/sbin" ldconfig -p 2>/dev/null || true)"
if [ -n "$libs" ] && [[ "$libs" != *libxcb-cursor.so.0* ]]; then
    say "One library is missing for X11 windows. Run: sudo apt install libxcb-cursor0"
fi
say "Done. Open KALI GLASS from your applications menu, or run: kali-glass"
case ":$PATH:" in *":$bin:"*) ;; *) echo "(The command works after you log in again, because $bin is not in PATH yet.)" ;; esac

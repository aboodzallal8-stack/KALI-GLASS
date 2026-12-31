#!/bin/sh
# Start KALI GLASS from this folder, without installing it.
set -e
cd "$(dirname "$(readlink -f "$0")")"
for py in "$HOME/.local/opt/kali-glass/venv/bin/python" ./.venv/bin/python /usr/bin/python3 python3; do
    if "$py" -c 'import PySide6.QtWidgets, PySide6.QtSvg, psutil' 2>/dev/null; then
        exec "$py" -m kaliglass "$@"
    fi
done
echo "PySide6 or psutil is missing. Run ./install.sh first." >&2
exit 1

#!/bin/bash
# Removes KALI GLASS from this user account. Your themes, backups and settings stay unless you add --purge.
set -euo pipefail
share="${XDG_DATA_HOME:-$HOME/.local/share}"
conf="${XDG_CONFIG_HOME:-$HOME/.config}"
if command -v xfconf-query >/dev/null && xfconf-query -c xsettings -p /Net/ThemeName 2>/dev/null | grep -q '^KaliGlass-'; then
    echo "Note: your desktop still uses a KALI GLASS theme. It keeps working, because it lives in ~/.themes."
    echo "To go back first: open the app, Backup, Restore."
fi
if [ -x "$HOME/.local/bin/kali-glass" ] && [ -e "$share/kali-glass/panel-before-glass.json" ]; then
    "$HOME/.local/bin/kali-glass" --shell-off || true
fi
rm -f "$conf/autostart/kali-glass-shell.desktop" "$conf/autostart/kali-glass-screen.desktop"
if command -v xfconf-query >/dev/null && xfconf-query -c xfce4-keyboard-shortcuts -p '/commands/custom/<Super>space' 2>/dev/null | grep -q -- '--quick$'; then
    xfconf-query -c xfce4-keyboard-shortcuts -p '/commands/custom/<Super>space' -r
fi
if grep -qs "X-KaliGlass=true" "$share/applications/org.vinegarhq.Sober.desktop"; then
    rm -f "$share/applications/org.vinegarhq.Sober.desktop"      # Sober's own menu entry shows again
fi
if [ -e "$conf/autostart/kali-glass-picom.desktop" ]; then
    rm -f "$conf/autostart/kali-glass-picom.desktop"
    echo "Blur no longer starts at login."
fi
rm -rf "$HOME/.local/opt/kali-glass"
rm -f "$HOME/.local/bin/kali-glass" "$share/applications/kali-glass.desktop" "$share/icons/hicolor/scalable/apps/kali-glass.svg"
if [ "${1:-}" = --purge ]; then
    printf 'Also delete your saved themes, presets, settings and ALL backups? Type yes: '
    read -r answer || answer=
    if [ "$answer" = yes ]; then
        rm -rf "$share/kali-glass" "$conf/kali-glass"
        echo "Deleted."
    else
        echo "Kept."
    fi
else
    echo "Kept: $share/kali-glass (themes, presets, backups) and $conf/kali-glass (settings)."
fi
echo "KALI GLASS is removed."

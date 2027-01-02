#!/bin/bash
# One command for Kali Linux and Linux Mint: sees which system this is, adds what it lacks and installs KALI GLASS for your user.
#   curl -fsSL https://raw.githubusercontent.com/aboodzallal8-stack/KALI-GLASS/main/get.sh | bash
set -euo pipefail
main() {
    say() { printf '\033[1;36m%s\033[0m\n' "$*"; }
    die() { printf '\033[1;31m%s\033[0m\n' "$*" >&2; exit 1; }
    sudo=sudo
    if [ "$(id -u)" = 0 ]; then
        [ "${KALIGLASS_ALLOW_ROOT:-}" = 1 ] || die "Run this as your normal user, without sudo. | شغّله بدون sudo"
        sudo=
    fi
    . /etc/os-release
    case " ${ID:-} ${ID_LIKE:-} " in
        *" kali "*|*" linuxmint "*|*" debian "*|*" ubuntu "*) ;;
        *) die "This works on Kali Linux, Linux Mint and other Debian systems, not on ${PRETTY_NAME:-this one}." ;;
    esac
    say "System: ${PRETTY_NAME:-$ID}, desktop: ${XDG_CURRENT_DESKTOP:-unknown}"
    if dpkg-query -W -f='${Status}' kali-glass 2>/dev/null | grep -q "ok installed"; then
        say "KALI GLASS is already installed here and updates itself. Just open it. | التطبيق مثبت ويحدّث نفسه"
        return
    fi
    python3 -c 'import sys; sys.exit(sys.version_info < (3, 11))' 2>/dev/null || die "Python 3.11 or newer is needed. On Linux Mint that means version 22 or newer. | يحتاج Linux Mint 22 أو أحدث"

    want=(python3-venv libxcb-cursor0 libegl1 libxkbcommon-x11-0 libglib2.0-bin libnotify-bin iputils-ping x11-xserver-utils)
    # Kali has the interface library in its own repository. Mint 22 does not, so install.sh downloads it there.
    if apt-cache show python3-pyside6.qtwidgets >/dev/null 2>&1; then
        want+=(python3-pyside6.qtcore python3-pyside6.qtgui python3-pyside6.qtwidgets python3-pyside6.qtsvg python3-pyside6.qtopengl python3-pyside6.qtopenglwidgets python3-psutil)
    fi
    case "${XDG_CURRENT_DESKTOP:-}" in *XFCE*) want+=(picom) ;; esac
    need=()
    for p in "${want[@]}"; do
        dpkg-query -W -f='${Status}' "$p" 2>/dev/null | grep -q "ok installed" || need+=("$p")
    done
    if [ ${#need[@]} -gt 0 ]; then
        say "Adding: ${need[*]}"
        $sudo apt-get update -qq || true          # one broken repository must not stop the rest
        $sudo apt-get install -y "${need[@]}" </dev/null || die "apt could not add these packages. Look at its message above."
    fi

    tmp="$(mktemp -d)"
    trap 'rm -rf "$tmp"' EXIT
    say "Downloading KALI GLASS"
    python3 - "${KALIGLASS_SOURCE:-https://github.com/aboodzallal8-stack/KALI-GLASS/archive/refs/heads/main.tar.gz}" "$tmp/app.tar.gz" <<'EOF' || die "The download failed. Check your internet connection and try again."
import shutil, sys, urllib.request
with urllib.request.urlopen(sys.argv[1], timeout=60) as r, open(sys.argv[2], "wb") as f:
    shutil.copyfileobj(r, f)
EOF
    mkdir "$tmp/app"
    tar -xzf "$tmp/app.tar.gz" -C "$tmp/app" --strip-components=1
    bash "$tmp/app/install.sh"
}
main "$@"          # on the last line, so a download that was cut short runs nothing

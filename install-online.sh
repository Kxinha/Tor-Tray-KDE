#!/bin/sh
# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Tor Tray — online installer. Detects the distro and installs the matching
# package from the latest GitHub release; the package pulls in Tor. Unknown
# distros fall back to the AppImage.
#
#   curl -fsSL https://raw.githubusercontent.com/Kxinha/Tor-Tray-KDE/main/install-online.sh | sh
set -eu

BASE="https://github.com/Kxinha/Tor-Tray-KDE/releases/latest/download"
info() { printf '\033[1m==>\033[0m %s\n' "$*"; }
err()  { printf 'error: %s\n' "$*" >&2; exit 1; }

command -v curl >/dev/null 2>&1 || err "curl is required"

fam=""
[ -r /etc/os-release ] && . /etc/os-release
for t in "${ID:-}" ${ID_LIKE:-}; do
    case "$t" in
        fedora|rhel|centos|rocky|almalinux) fam=rpm; break ;;
        debian|ubuntu|linuxmint|pop) fam=deb; break ;;
        arch|manjaro|endeavouros|cachyos) fam=arch; break ;;
    esac
done

tmp="$(mktemp -d)"; trap 'rm -rf "$tmp"' EXIT
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO="sudo"
fetch() { info "downloading $1"; curl -fL "$BASE/$1" -o "$tmp/$1" || err "download failed: $1"; }

case "$fam" in
    rpm)
        fetch tor-tray-kde.rpm
        info "installing with dnf (pulls in Tor)"
        $SUDO dnf install -y "$tmp/tor-tray-kde.rpm" ;;
    deb)
        fetch tor-tray-kde.deb
        info "installing with apt (pulls in Tor)"
        $SUDO apt-get update -qq || true
        $SUDO apt-get install -y "$tmp/tor-tray-kde.deb" \
            || { $SUDO dpkg -i "$tmp/tor-tray-kde.deb"; $SUDO apt-get -f install -y; } ;;
    arch)
        fetch tor-tray-kde.pkg.tar.zst
        info "installing with pacman (pulls in Tor)"
        $SUDO pacman -U --noconfirm "$tmp/tor-tray-kde.pkg.tar.zst" ;;
    *)
        info "unknown distro — using the AppImage"
        fetch Tor-Tray-KDE-x86_64.AppImage
        install -Dm755 "$tmp/Tor-Tray-KDE-x86_64.AppImage" "$HOME/.local/bin/tor-tray.AppImage"
        info "installed to ~/.local/bin/tor-tray.AppImage"
        info "install 'tor' and 'python3-pyside6' with your package manager, then run it"
        exit 0 ;;
esac

info "done. Launch 'Tor Tray' from your menu, or run: tor-tray"

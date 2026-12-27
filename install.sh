#!/usr/bin/env bash
# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Local install without a package manager. Installs to /usr (needs root for the
# helper and the polkit policy). For Fedora, prefer the RPM in dist/.
set -euo pipefail

PREFIX=/usr
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SUDO=""; [ "$(id -u)" -ne 0 ] && SUDO=sudo

$SUDO install -d "$PREFIX/share/tor-tray-kde/tortray"
$SUDO install -m 0644 "$ROOT"/tortray/*.py "$PREFIX/share/tor-tray-kde/tortray/"
$SUDO install -Dm 0755 "$ROOT/packaging/tor-tray"        "$PREFIX/bin/tor-tray"
$SUDO install -Dm 0755 "$ROOT/helper/tor-tray-helper"    "$PREFIX/libexec/tor-tray-helper"
$SUDO install -Dm 0644 "$ROOT/polkit/io.github.gabrielmf1998.tortray.policy" \
    "$PREFIX/share/polkit-1/actions/io.github.gabrielmf1998.tortray.policy"
$SUDO install -Dm 0644 "$ROOT/systemd/tor-tray.service"  "$PREFIX/lib/systemd/user/tor-tray.service"
$SUDO install -Dm 0644 "$ROOT/systemd/tor-tray.desktop"  "$PREFIX/share/applications/tor-tray.desktop"
for size in 48 64 128 256; do
    $SUDO install -Dm 0644 "$ROOT/assets/tor-tray-${size}.png" \
        "$PREFIX/share/icons/hicolor/${size}x${size}/apps/tor-tray.png"
done

$SUDO gtk-update-icon-cache -f "$PREFIX/share/icons/hicolor" 2>/dev/null || true
echo "Installed. Launch 'Tor Tray' from the menu, or run: tor-tray"

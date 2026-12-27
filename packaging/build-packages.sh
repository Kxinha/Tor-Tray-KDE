#!/usr/bin/env bash
# Copyright (C) 2026 Kxinha. This credit must be kept, see the end of LICENSE.
# SPDX-License-Identifier: GPL-3.0-or-later
#
# Builds every package into dist/:  .rpm (Fedora), .deb (Debian/Ubuntu),
# .pkg.tar.zst (Arch) and an .AppImage. Tor is a dependency of each native
# package. The AppImage is a thin, self-integrating launcher (see README).
set -euo pipefail

NAME=tor-tray-kde
BIN=tor-tray
VERSION=1.3.0
RELEASE=1
MAINT="Gabriel Marques Ferrarezi <110578985+gabrielmf1998@users.noreply.github.com>"
URL="https://github.com/Kxinha/Tor-Tray-KDE"
POLICY=io.github.gabrielmf1998.tortray.policy

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

rm -rf "$DIST"; mkdir -p "$DIST"

# Lay the install tree the same way every package does.
stage_tree() {
    local d="$1"
    install -d "$d/usr/share/$NAME/tortray"
    install -m 0644 "$ROOT"/tortray/*.py            "$d/usr/share/$NAME/tortray/"
    install -Dm 0755 "$ROOT/packaging/$BIN"         "$d/usr/bin/$BIN"
    install -Dm 0755 "$ROOT/helper/tor-tray-helper" "$d/usr/libexec/tor-tray-helper"
    install -Dm 0644 "$ROOT/polkit/$POLICY"         "$d/usr/share/polkit-1/actions/$POLICY"
    install -Dm 0644 "$ROOT/systemd/$BIN.service"   "$d/usr/lib/systemd/user/$BIN.service"
    install -Dm 0644 "$ROOT/systemd/$BIN.desktop"   "$d/usr/share/applications/$BIN.desktop"
    for s in 48 64 128 256; do
        install -Dm 0644 "$ROOT/assets/$BIN-${s}.png" \
            "$d/usr/share/icons/hicolor/${s}x${s}/apps/$BIN.png"
    done
    install -Dm 0644 "$ROOT/LICENSE"   "$d/usr/share/licenses/$NAME/LICENSE"
    install -Dm 0644 "$ROOT/README.md" "$d/usr/share/doc/$NAME/README.md"
}

# ── source tarball (for the RPM) ────────────────────────────
say "source tarball"
SRCDIR="$WORK/$NAME-$VERSION"; mkdir -p "$SRCDIR"
cp -r "$ROOT"/{tortray,helper,polkit,systemd,assets,packaging,LICENSE,README.md,install.sh} "$SRCDIR/"
rm -rf "$SRCDIR/tortray/__pycache__" "$SRCDIR/packaging/build-packages.sh" "$SRCDIR/assets/gen_icons.py"
tar -C "$WORK" -czf "$WORK/$NAME-$VERSION.tar.gz" "$NAME-$VERSION"

# ── RPM ─────────────────────────────────────────────────────
if command -v rpmbuild >/dev/null; then
    say "RPM"
    TOP="$WORK/rpm"; mkdir -p "$TOP"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
    cp "$WORK/$NAME-$VERSION.tar.gz" "$TOP/SOURCES/"
    cp "$ROOT/packaging/fedora/$NAME.spec" "$TOP/SPECS/"
    rpmbuild --define "_topdir $TOP" -bb "$TOP/SPECS/$NAME.spec" >"$WORK/rpm.log" 2>&1 \
        || { tail -30 "$WORK/rpm.log"; exit 1; }
    find "$TOP/RPMS" -name '*.rpm' -exec cp {} "$DIST/" \;
fi

# ── DEB ─────────────────────────────────────────────────────
if command -v dpkg-deb >/dev/null; then
    say "DEB"
    DEB="$WORK/deb"; stage_tree "$DEB"
    mkdir -p "$DEB/DEBIAN"
    cat > "$DEB/DEBIAN/control" <<EOF
Package: $NAME
Version: $VERSION-$RELEASE
Architecture: all
Maintainer: $MAINT
Section: net
Priority: optional
Homepage: $URL
Depends: python3, python3-pyside6.qtwidgets, python3-pyside6.qtnetwork, tor, polkitd | policykit-1, curl
Description: System-tray controller for the Tor service on KDE
 A tray-only controller for the Tor service. Change the exit/entry country,
 circuit lifetime, exit/exclude nodes, strict nodes, IPv6 and stream timeout,
 and copy the SOCKS proxy URL. Reads state unprivileged; changes go through a
 small root helper via pkexec. Not affiliated with the Tor Project.
EOF
    dpkg-deb --root-owner-group --build "$DEB" "$DIST/${NAME}_${VERSION}-${RELEASE}_all.deb" >/dev/null
fi

# ── Arch ────────────────────────────────────────────────────
say "Arch package"
PKG="$WORK/pkg"; stage_tree "$PKG"
SIZE=$(du -sb "$PKG" | cut -f1)
cat > "$PKG/.PKGINFO" <<EOF
pkgname = $NAME
pkgbase = $NAME
pkgver = $VERSION-$RELEASE
pkgdesc = System-tray controller for the Tor service on KDE
url = $URL
builddate = $(date +%s)
packager = $MAINT
size = $SIZE
arch = any
license = GPL-3.0-or-later
depend = python
depend = pyside6
depend = tor
depend = polkit
depend = curl
EOF
( cd "$PKG"
  TAROPTS=(--no-xattrs --no-fflags --uid 0 --gid 0 --uname root --gname root)
  LANG=C bsdtar "${TAROPTS[@]}" -czf .MTREE --format=mtree \
      --options='!all,use-set,type,uid,gid,mode,time,size,md5,sha256,link' \
      .PKGINFO usr
  LANG=C bsdtar "${TAROPTS[@]}" -cf - .PKGINFO .MTREE usr |
      zstd -q -c -T0 -18 > "$DIST/$NAME-$VERSION-$RELEASE-any.pkg.tar.zst" )

# ── AppImage (thin, self-integrating) ───────────────────────
say "AppImage"
if AT="$(command -v appimagetool 2>/dev/null)"; then :; else
    AT="$WORK/appimagetool"
    curl -fsSL -o "$AT" \
        https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-x86_64.AppImage \
        && chmod +x "$AT" || AT=""
fi
if [ -n "$AT" ]; then
    APPDIR="$WORK/AppDir"
    install -d "$APPDIR/usr/share/$NAME/tortray"
    install -m 0644 "$ROOT"/tortray/*.py "$APPDIR/usr/share/$NAME/tortray/"
    install -Dm 0755 "$ROOT/helper/tor-tray-helper" "$APPDIR/usr/libexec/tor-tray-helper"
    install -Dm 0644 "$ROOT/polkit/$POLICY" "$APPDIR/usr/share/polkit-1/actions/$POLICY"
    install -Dm 0644 "$ROOT/assets/$BIN-256.png" "$APPDIR/$BIN.png"
    install -Dm 0644 "$ROOT/assets/$BIN-256.png" "$APPDIR/usr/share/icons/hicolor/256x256/apps/$BIN.png"
    cat > "$APPDIR/$BIN.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=Tor Tray
Exec=$BIN
Icon=$BIN
Categories=Network;Utility;
Terminal=false
EOF
    cat > "$APPDIR/AppRun" <<'EOF'
#!/bin/sh
# Tor Tray AppImage launcher. The privileged helper cannot run from inside the
# AppImage mount, so on first run we install it (and the polkit policy) to the
# system via pkexec. Uses the system python3 + PySide6.
HERE="$(dirname "$(readlink -f "$0")")"
POL=io.github.gabrielmf1998.tortray.policy
if [ ! -x /usr/libexec/tor-tray-helper ] || [ ! -f "/usr/share/polkit-1/actions/$POL" ]; then
    tmp="$(mktemp -d)"
    cp "$HERE/usr/libexec/tor-tray-helper" "$tmp/helper"
    cp "$HERE/usr/share/polkit-1/actions/$POL" "$tmp/policy"
    pkexec sh -c "install -Dm755 '$tmp/helper' /usr/libexec/tor-tray-helper &&
                  install -Dm644 '$tmp/policy' /usr/share/polkit-1/actions/$POL" \
        || echo "Tor Tray: one-time integration skipped; service controls will not work." >&2
    rm -rf "$tmp"
fi
if ! python3 -c "import PySide6.QtWidgets" 2>/dev/null; then
    echo "Tor Tray needs python3-pyside6 installed on the system." >&2
    exit 1
fi
export PYTHONPATH="$HERE/usr/share/tor-tray-kde${PYTHONPATH:+:$PYTHONPATH}"
exec python3 -m tortray "$@"
EOF
    chmod +x "$APPDIR/AppRun"
    ARCH=x86_64 "$AT" --appimage-extract-and-run "$APPDIR" \
        "$DIST/Tor-Tray-KDE-x86_64.AppImage" >"$WORK/appimage.log" 2>&1 \
        && say "AppImage built" || { say "AppImage build failed:"; tail -15 "$WORK/appimage.log"; }
else
    say "appimagetool unavailable — skipping AppImage"
fi

# ── checksums ───────────────────────────────────────────────
( cd "$DIST" && sha256sum ./*.rpm ./*.deb ./*.pkg.tar.zst ./*.AppImage > SHA256SUMS 2>/dev/null || true )
# the names install-online.sh asks for never change
( cd "$DIST" && cp "$NAME-$VERSION"-*.rpm "$NAME.rpm" && cp "${NAME}_$VERSION"-*.deb "$NAME.deb" &&
  cp "$NAME-$VERSION"-*.pkg.tar.zst "$NAME.pkg.tar.zst" &&
  rm "$NAME-$VERSION"-* "${NAME}_$VERSION"-* &&
  sha256sum "$NAME".* ./*.AppImage > SHA256SUMS )
say "done. Artifacts in dist/:"
ls -1sh "$DIST"

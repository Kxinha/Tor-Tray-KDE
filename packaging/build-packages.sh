#!/usr/bin/env bash
# Builds the Fedora .rpm into dist/.
set -euo pipefail

NAME=tor-tray-kde
VERSION=1.1.0

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
DIST="$ROOT/dist"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
say() { printf '\033[1m==>\033[0m %s\n' "$*"; }

mkdir -p "$DIST"

say "packing the source tarball"
SRCDIR="$WORK/$NAME-$VERSION"
mkdir -p "$SRCDIR"
cp -r "$ROOT"/{tortray,helper,polkit,systemd,assets,packaging,LICENSE,README.md,install.sh} "$SRCDIR/"
rm -rf "$SRCDIR/tortray/__pycache__" "$SRCDIR/packaging/build-packages.sh" \
       "$SRCDIR/assets/gen_icons.py"
tar -C "$WORK" -czf "$WORK/$NAME-$VERSION.tar.gz" "$NAME-$VERSION"

command -v rpmbuild >/dev/null || { say "rpmbuild missing"; exit 1; }
say "building the RPM"
TOP="$WORK/rpm"
mkdir -p "$TOP"/{BUILD,BUILDROOT,RPMS,SOURCES,SPECS,SRPMS}
cp "$WORK/$NAME-$VERSION.tar.gz" "$TOP/SOURCES/"
cp "$ROOT/packaging/fedora/$NAME.spec" "$TOP/SPECS/"
rpmbuild --define "_topdir $TOP" -bb "$TOP/SPECS/$NAME.spec" >"$WORK/rpm.log" 2>&1 || {
    tail -30 "$WORK/rpm.log"; exit 1; }
find "$TOP/RPMS" -name '*.rpm' -exec cp {} "$DIST/" \;

cd "$DIST"
sha256sum ./*.rpm > SHA256SUMS 2>/dev/null || true
say "done. Artifacts in dist/:"
ls -1sh "$DIST"

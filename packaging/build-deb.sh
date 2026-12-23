#!/usr/bin/env bash
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
APP_ID="io.github.mehdibashirpour.GDriveManager"
PKG_NAME="gdrive-manager"

VERSION="${1:-$(python3 -c "import sys; sys.path.insert(0, '$ROOT_DIR'); from backend import APP_VERSION; print(APP_VERSION)")}"
VERSION="${VERSION#v}"
OUT_DIR="${2:-$ROOT_DIR/dist}"

STAGE_DIR="$(mktemp -d)"
trap 'rm -rf "$STAGE_DIR"' EXIT

PKG_ROOT="$STAGE_DIR/${PKG_NAME}_${VERSION}_all"
mkdir -p \
  "$PKG_ROOT/DEBIAN" \
  "$PKG_ROOT/usr/lib/$PKG_NAME/assets" \
  "$PKG_ROOT/usr/bin" \
  "$PKG_ROOT/usr/share/applications" \
  "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps" \
  "$PKG_ROOT/usr/share/doc/$PKG_NAME"

# Application code & assets
install -m 0755 "$ROOT_DIR/app.py" "$PKG_ROOT/usr/lib/$PKG_NAME/app.py"
install -m 0644 "$ROOT_DIR/backend.py" "$PKG_ROOT/usr/lib/$PKG_NAME/backend.py"
install -m 0644 "$ROOT_DIR/ui.py" "$PKG_ROOT/usr/lib/$PKG_NAME/ui.py"
install -m 0644 "$ROOT_DIR/icon.svg" "$PKG_ROOT/usr/lib/$PKG_NAME/icon.svg"

for size in 48 64 128 256; do
  if [[ -f "$ROOT_DIR/assets/icon-${size}.png" ]]; then
    mkdir -p "$PKG_ROOT/usr/share/icons/hicolor/${size}x${size}/apps"
    install -m 0644 "$ROOT_DIR/assets/icon-${size}.png" "$PKG_ROOT/usr/lib/$PKG_NAME/assets/icon-${size}.png"
    install -m 0644 "$ROOT_DIR/assets/icon-${size}.png" "$PKG_ROOT/usr/share/icons/hicolor/${size}x${size}/apps/${APP_ID}.png"
  fi
done

install -m 0644 "$ROOT_DIR/icon.svg" "$PKG_ROOT/usr/share/icons/hicolor/scalable/apps/${APP_ID}.svg"

# System-wide binary symlink
ln -s "/usr/lib/$PKG_NAME/app.py" "$PKG_ROOT/usr/bin/$PKG_NAME"

# Desktop entry
sed \
  -e "s|@EXEC_PATH@|/usr/bin/$PKG_NAME|g" \
  -e "s|@ICON_NAME@|${APP_ID}|g" \
  "$ROOT_DIR/gdrive-manager.desktop.in" > "$PKG_ROOT/usr/share/applications/${APP_ID}.desktop"
chmod 0644 "$PKG_ROOT/usr/share/applications/${APP_ID}.desktop"

# Copyright / license doc & man page
install -m 0644 "$ROOT_DIR/LICENSE" "$PKG_ROOT/usr/share/doc/$PKG_NAME/copyright"
if [[ -f "$ROOT_DIR/docs/gdrive-manager.1" ]]; then
  mkdir -p "$PKG_ROOT/usr/share/man/man1"
  gzip -9c "$ROOT_DIR/docs/gdrive-manager.1" > "$PKG_ROOT/usr/share/man/man1/gdrive-manager.1.gz"
  chmod 0644 "$PKG_ROOT/usr/share/man/man1/gdrive-manager.1.gz"
fi

INSTALLED_SIZE="$(du -sk "$PKG_ROOT/usr" | awk '{print $1}')"

cat > "$PKG_ROOT/DEBIAN/control" <<EOF
Package: ${PKG_NAME}
Version: ${VERSION}
Section: utils
Priority: optional
Architecture: all
Installed-Size: ${INSTALLED_SIZE}
Maintainer: Mehdi Bashirpour <mehdibashirpour@users.noreply.github.com>
Depends: python3 (>= 3.10), python3-gi, gir1.2-gtk-4.0, gir1.2-adw-1, fuse3
Recommends: rclone
Homepage: https://github.com/mehdibashirpour/gdrive-manager
Description: Native GTK4 & libadwaita Google Drive manager for Ubuntu Files
 Connect and manage multiple Google Drive accounts directly in Ubuntu Files
 (GNOME Files) using rclone and systemd user mounts, built for Ubuntu 24.04
 and Ubuntu 26.04 LTS / GNOME 50+.
EOF

cat > "$PKG_ROOT/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "$1" = "configure" ]; then
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
  fi
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
  fi
fi
exit 0
EOF

cat > "$PKG_ROOT/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -f -t /usr/share/icons/hicolor || true
fi
exit 0
EOF

chmod 0755 "$PKG_ROOT/DEBIAN/postinst" "$PKG_ROOT/DEBIAN/postrm"

mkdir -p "$OUT_DIR"
DEB_PATH="$OUT_DIR/${PKG_NAME}_${VERSION}_all.deb"
dpkg-deb --root-owner-group --build "$PKG_ROOT" "$DEB_PATH"
echo "Built Debian package: $DEB_PATH"

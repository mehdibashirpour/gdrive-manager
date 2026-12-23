#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.mahdibashirpour.GDriveManager"
INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gdrive-manager"
BIN_PATH="$HOME/.local/bin/gdrive-manager"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
ICON_PATH="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor/scalable/apps/${APP_ID}.svg"

echo "==> Uninstalling Google Drive Manager..."
rm -rf "$INSTALL_DIR"
rm -f "$BIN_PATH" "$APPS_DIR/${APP_ID}.desktop" "$APPS_DIR/gdrive-manager.desktop" "$ICON_PATH"

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi

echo "Uninstalled Google Drive Manager."
echo "Note: Your rclone remotes (~/.config/rclone/rclone.conf) and Google Drive mounts were kept untouched."

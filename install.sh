#!/usr/bin/env bash
set -euo pipefail

APP_ID="io.github.mehdibashirpour.GDriveManager"
REPO_TARBALL="https://github.com/mehdibashirpour/gdrive-manager/archive/refs/heads/main.tar.gz"
INSTALL_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/gdrive-manager"
BIN_DIR="$HOME/.local/bin"
APPS_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/applications"
HICOLOR_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/icons/hicolor"

echo "==> Installing Google Drive Manager..."

# Resolve source directory (supports both local git clone and `curl | bash`)
SRC_DIR=""
TMP_DIR=""
SCRIPT_PATH="${BASH_SOURCE[0]:-}"
if [[ -n "$SCRIPT_PATH" && -f "$SCRIPT_PATH" ]]; then
  CANDIDATE_DIR="$(cd "$(dirname "$SCRIPT_PATH")" && pwd)"
  if [[ -f "$CANDIDATE_DIR/app.py" && -f "$CANDIDATE_DIR/backend.py" && -f "$CANDIDATE_DIR/ui.py" ]]; then
    SRC_DIR="$CANDIDATE_DIR"
  fi
fi

if [[ -z "$SRC_DIR" ]]; then
  TMP_DIR="$(mktemp -d)"
  trap 'rm -rf "$TMP_DIR"' EXIT
  echo "    Downloading latest release from GitHub..."
  curl -fsSL "$REPO_TARBALL" -o "$TMP_DIR/repo.tar.gz"
  tar -xzf "$TMP_DIR/repo.tar.gz" -C "$TMP_DIR"
  SRC_DIR="$(find "$TMP_DIR" -maxdepth 1 -type d -name 'gdrive-manager-*' | head -n 1)"
  if [[ -z "$SRC_DIR" || ! -f "$SRC_DIR/app.py" ]]; then
    echo "Error: Failed to unpack Google Drive Manager archive." >&2
    exit 1
  fi
fi

# Check system dependencies
MISSING_APT=()
if ! command -v python3 >/dev/null 2>&1; then
  MISSING_APT+=(python3)
fi
if ! python3 -c "import gi; gi.require_version('Gtk', '4.0'); gi.require_version('Adw', '1'); from gi.repository import Gtk, Adw" >/dev/null 2>&1; then
  MISSING_APT+=(python3-gi gir1.2-gtk-4.0 gir1.2-adw-1)
fi
if ! command -v fusermount3 >/dev/null 2>&1 && ! command -v fusermount >/dev/null 2>&1; then
  MISSING_APT+=(fuse3)
fi

if [[ ${#MISSING_APT[@]} -gt 0 ]]; then
  echo ""
  echo "Warning: Missing system packages: ${MISSING_APT[*]}"
  echo "Install them with:"
  echo "  sudo apt update && sudo apt install -y ${MISSING_APT[*]}"
  echo ""
fi

# Install application files and icons
mkdir -p "$INSTALL_DIR/assets" "$BIN_DIR" "$APPS_DIR" "$HICOLOR_DIR/scalable/apps"
install -m 0755 "$SRC_DIR/app.py" "$INSTALL_DIR/app.py"
install -m 0644 "$SRC_DIR/backend.py" "$INSTALL_DIR/backend.py"
install -m 0644 "$SRC_DIR/ui.py" "$INSTALL_DIR/ui.py"
install -m 0644 "$SRC_DIR/icon.svg" "$INSTALL_DIR/icon.svg"
install -m 0644 "$SRC_DIR/icon.svg" "$HICOLOR_DIR/scalable/apps/${APP_ID}.svg"

for size in 48 64 128 256; do
  if [[ -f "$SRC_DIR/assets/icon-${size}.png" ]]; then
    mkdir -p "$HICOLOR_DIR/${size}x${size}/apps"
    install -m 0644 "$SRC_DIR/assets/icon-${size}.png" "$INSTALL_DIR/assets/icon-${size}.png"
    install -m 0644 "$SRC_DIR/assets/icon-${size}.png" "$HICOLOR_DIR/${size}x${size}/apps/${APP_ID}.png"
  fi
done

# Create CLI symlink
ln -sf "$INSTALL_DIR/app.py" "$BIN_DIR/gdrive-manager"

# Install desktop launcher
sed \
  -e "s|@EXEC_PATH@|$BIN_DIR/gdrive-manager|g" \
  -e "s|@ICON_NAME@|${APP_ID}|g" \
  "$SRC_DIR/gdrive-manager.desktop.in" > "$APPS_DIR/${APP_ID}.desktop"

# Clean up legacy desktop entries and icons if present
rm -f "$APPS_DIR/gdrive-manager.desktop" "$APPS_DIR/io.github.mahdibashirpour.GDriveManager.desktop"
rm -f "$HICOLOR_DIR/scalable/apps/io.github.mahdibashirpour.GDriveManager.svg"
for size in 48 64 128 256; do
  rm -f "$HICOLOR_DIR/${size}x${size}/apps/io.github.mahdibashirpour.GDriveManager.png"
done

if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$APPS_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -f -t "$HICOLOR_DIR" >/dev/null 2>&1 || true
fi

echo ""
echo "Google Drive Manager installed successfully!"
echo "  App launcher : Search 'Google Drive Manager' in Ubuntu Applications"
echo "  Terminal     : $BIN_DIR/gdrive-manager"
if ! command -v rclone >/dev/null 2>&1 && [[ ! -x "$BIN_DIR/rclone" ]]; then
  echo "  Note         : rclone is not installed yet — click 'Install rclone' inside the app."
fi

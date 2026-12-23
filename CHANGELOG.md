# Changelog

All notable changes to **Google Drive Manager** are documented in this file.

The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.1.1] - 2026-12-23

### Fixed
- **Ubuntu Files Sidebar Name Sync**: On Linux, GNOME Files labels FUSE mounts by the mount folder's basename rather than `rclone --volname`. Editing an account's **Display Name** in Account Settings (or adding a new account) now automatically names the mount folder after the Display Name (with collision protection if a non-empty local folder already exists) and cleanly removes the previous empty mount directory.

## [1.1.0] - 2026-12-23

### Added
- **Custom GNOME HIG App Icon** (`icon.svg` + rendered `48px`, `64px`, `128px`, `256px` PNG icons installed to `hicolor` theme and displayed in the Ubuntu dock, empty-state hero, and About dialog).
- **Multi-Tab Navigation** (`Adw.ViewSwitcher` + adaptive narrow-window `Adw.ViewSwitcherBar`) with **Drives**, **Settings**, and **Logs** tabs.
- **Dashboard KPI Summary Strip** showing Active Mounts, aggregated Cloud Storage Used, and Auto-Mount count.
- **Batch Controls & Search**: Quick **Mount All / Unmount All** buttons and `Ctrl+F` live search bar to filter accounts.
- **Elevated Drive Cards**: Status pills, remote badge, one-click **Open** button, quick **Restart** button, **Copy mount path** button, and detailed storage quota progress bar (`used`, `free`, `%`).
- **Global Defaults & Cache Management**: Configure default parent folder, default VFS cache mode/size, and poll interval; view total local VFS cache size and clear all caches in one click.
- **Built-in Live Logs Tab**: Inspect and copy `journalctl --user` mount logs for any connected account.
- **CLI `--version` flag** (`gdrive-manager --version`) and automated GitHub Release workflow.

## [1.0.0] - 2026-12-23

### Added
- Initial release of **Google Drive Manager** for Ubuntu 26.04 LTS / GNOME 50+.
- Native GTK4 & libadwaita UI for connecting and managing multiple Google Drive accounts via `rclone` and `systemd --user` mounts.
- One-click browser OAuth onboarding and automatic mounting into Ubuntu Files.
- Built-in official `rclone` installer/updater with SHA256 checksum verification.
- Per-account Settings dialog (display name, mount folder, auto-mount, VFS cache mode/size, poll interval, logs, clear cache, remove account).
- Portable `install.sh` and `uninstall.sh` scripts and GitHub Actions CI.

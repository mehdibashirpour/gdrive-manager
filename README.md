# Google Drive Manager

[![CI](https://github.com/mahdibashirpour/gdrive-manager/actions/workflows/ci.yml/badge.svg)](https://github.com/mahdibashirpour/gdrive-manager/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

A native **GTK4 & libadwaita** desktop app for connecting and managing multiple **Google Drive** accounts in **Ubuntu Files (GNOME Files)** — built especially for **Ubuntu 26.04 LTS / GNOME 50+** where built-in GNOME Online Accounts Google Drive (`gvfsd-google`) was removed.

---

## Why?

Starting with **GNOME 50 / Ubuntu 26.04 LTS**, native Google Drive integration in GNOME Online Accounts (`gvfsd-google`) was dropped upstream due to unmaintained `libgdata` / `libsoup2` dependencies.

**Google Drive Manager** gives you a clean, native Ubuntu Settings-style interface powered by [`rclone`](https://rclone.org/) and `systemd --user` mounts so your Google Drives show up seamlessly in **Files** with automatic login mounting, local VFS caching, and multi-account support.

---

## Features

- **Native GNOME / Ubuntu look & feel** — built with GTK4 and libadwaita (automatic dark/light theme).
- **Multiple Google Drive accounts** — connect Personal, Work, or Team accounts side-by-side in separate mount folders.
- **One-click browser OAuth** — click **Add Account**, sign in with Google in your browser, and your drive mounts automatically.
- **Built-in `rclone` installer** — if `rclone` isn't installed yet, install or update the latest official release with automatic **SHA256 checksum verification** (no `sudo` required).
- **Auto-mount on login** — manages a clean `systemd --user` service (`rclone-<remote>.service`) per account.
- **Seamless Ubuntu Files integration** — mounted drives automatically appear in the Files sidebar with an eject button (no duplicate bookmarks).
- **Live storage quota bar** — displays used vs. total Google Drive space per account.
- **Per-account settings** — customize display name, mount folder, VFS cache mode (`full`, `writes`, `minimal`, `off`), max cache size, poll interval, restart mount, clear local cache, view `journalctl` logs, or remove an account safely.

---

## Quick Install (Ubuntu 24.04 / 26.04 & GNOME)

Install with a single command (no `sudo` needed on standard Ubuntu Desktop):

```bash
curl -fsSL https://raw.githubusercontent.com/mahdibashirpour/gdrive-manager/main/install.sh | bash
```

Or clone and install locally:

```bash
git clone https://github.com/mahdibashirpour/gdrive-manager.git
cd gdrive-manager
./install.sh
```

Then open **Google Drive Manager** from Ubuntu's **Applications** menu (or run `gdrive-manager` from a terminal).

### Requirements

Pre-installed on standard Ubuntu Desktop (24.04 / 26.04):
- `python3`, `python3-gi`, `gir1.2-gtk-4.0`, `gir1.2-adw-1`
- `fuse3` (`fusermount3`)
- `rclone` — optional before install; can be installed inside the app with one click.

If you are on a minimal install, install prerequisites via:
```bash
sudo apt update && sudo apt install -y python3-gi gir1.2-gtk-4.0 gir1.2-adw-1 fuse3
```

---

## Keyboard Shortcuts

| Shortcut | Action |
|---|---|
| `Ctrl+N` | Add a new Google Drive account |
| `Ctrl+R` | Refresh accounts & storage status |
| `Ctrl+Q` | Quit |

---

## How It Works

1. Accounts are stored standardly in `~/.config/rclone/rclone.conf` (your existing non-Google remotes are never touched).
2. Each Google Drive account gets its own `systemd --user` unit at `~/.config/systemd/user/rclone-<remote>.service`.
3. Drives are mounted with `rclone mount --vfs-cache-mode full` for fast browsing, thumbnails, and editing directly in Ubuntu Files and desktop apps.
4. Removing an account only disconnects it locally—**your cloud files in Google Drive are never deleted**.

---

## Development & Tests

```bash
python3 -m unittest discover -s . -v
```

---

## Uninstall

```bash
curl -fsSL https://raw.githubusercontent.com/mahdibashirpour/gdrive-manager/main/uninstall.sh | bash
```
*(Your `rclone.conf` remotes and Google Drive files remain untouched.)*

---

## License

[MIT](LICENSE)

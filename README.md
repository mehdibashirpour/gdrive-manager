<p align="center">
  <img src="assets/icon-256.png" width="128" height="128" alt="Google Drive Manager Icon"/>
</p>

<h1 align="center">Google Drive Manager</h1>

<p align="center">
  <a href="https://github.com/mehdibashirpour/gdrive-manager/releases/latest"><img src="https://img.shields.io/github/v/release/mehdibashirpour/gdrive-manager?color=2ec27e&label=Release" alt="Latest Release"/></a>
  <a href="https://github.com/mehdibashirpour/gdrive-manager/actions/workflows/ci.yml"><img src="https://github.com/mehdibashirpour/gdrive-manager/actions/workflows/ci.yml/badge.svg" alt="CI"/></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-MIT-blue.svg" alt="License: MIT"/></a>
</p>

A native **GTK4 & libadwaita** desktop app for connecting and managing multiple **Google Drive** accounts in **Ubuntu Files (GNOME Files)** — built especially for **Ubuntu 26.04 LTS / GNOME 50+** where built-in GNOME Online Accounts Google Drive (`gvfsd-google`) was removed.

---

## Why?

Starting with **GNOME 50 / Ubuntu 26.04 LTS**, native Google Drive integration in GNOME Online Accounts (`gvfsd-google`) was dropped upstream due to unmaintained `libgdata` / `libsoup2` dependencies.

**Google Drive Manager** gives you a clean, native Ubuntu Settings-style interface powered by [`rclone`](https://rclone.org/) and `systemd --user` mounts so your Google Drives show up seamlessly in **Files** with automatic login mounting, local VFS caching, and multi-account support.

---

## Features

- **Native GNOME / Ubuntu look & feel** — multi-tab GTK4 & libadwaita interface (**Drives**, **Settings**, **Logs**) with automatic dark/light theming and a custom GNOME HIG app icon.
- **Dashboard overview** — live KPI cards for Active Mounts, Cloud Storage Used, and Auto-Mount status, plus batch Mount All / Unmount All controls and `Ctrl+F` search.
- **Multiple Google Drive accounts** — connect Personal, Work, or Team accounts side-by-side in separate mount folders.
- **One-click browser OAuth** — click **Add Account**, sign in with Google in your browser, and your drive mounts automatically.
- **Built-in `rclone` installer** — if `rclone` isn't installed yet, install or update the latest official release with automatic **SHA256 checksum verification** (no `sudo` required).
- **Auto-mount on login** — manages a clean `systemd --user` service (`rclone-<remote>.service`) per account.
- **Seamless Ubuntu Files integration** — mounted drives automatically appear in the Files sidebar with an eject button (no duplicate bookmarks).
- **Live storage quota bar** — displays used, free, and percentage storage bars per account.
- **Built-in Logs & Cache manager** — inspect `journalctl` service logs directly in the **Logs** tab, view total local VFS cache size, and configure global defaults for new accounts.

---

## Quick Install (Ubuntu 24.04 / 26.04 & Debian)

### Option A: APT Repository (Recommended — automatic updates via `apt upgrade`)

```bash
curl -fsSL https://mehdibashirpour.github.io/gdrive-manager/gdrive-manager.gpg | sudo tee /usr/share/keyrings/gdrive-manager.gpg > /dev/null
echo "deb [signed-by=/usr/share/keyrings/gdrive-manager.gpg] https://mehdibashirpour.github.io/gdrive-manager stable main" | sudo tee /etc/apt/sources.list.d/gdrive-manager.list > /dev/null
sudo apt update
sudo apt install gdrive-manager
```

### Option B: Download `.deb` directly

Download `gdrive-manager_*_all.deb` from [GitHub Releases](https://github.com/mehdibashirpour/gdrive-manager/releases/latest) and run:
```bash
sudo apt install ./gdrive-manager_*_all.deb
```

### Option C: User-level install (no `sudo` required)

```bash
curl -fsSL https://raw.githubusercontent.com/mehdibashirpour/gdrive-manager/main/install.sh | bash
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
| `Ctrl+F` | Search / filter accounts |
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

If installed via APT / `.deb`:
```bash
sudo apt remove gdrive-manager
```

If installed via `install.sh`:
```bash
curl -fsSL https://raw.githubusercontent.com/mehdibashirpour/gdrive-manager/main/uninstall.sh | bash
```
*(Your `rclone.conf` remotes and Google Drive files remain untouched.)*

---

## License

[MIT](LICENSE)

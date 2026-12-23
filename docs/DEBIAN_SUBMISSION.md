# Submitting `gdrive-manager` to Official Debian & Ubuntu Repositories

This repository includes full Debian Policy-compliant source packaging under [`debian/`](../debian/) and a manual page at [`docs/gdrive-manager.1`](gdrive-manager.1) so the package can be submitted to **Debian** and automatically synced into **Ubuntu's `universe` repository**.

> Note: When built via `debian/rules`, the app creates `/usr/lib/gdrive-manager/.distro-managed`, which disables the runtime binary `rclone` downloader and uses the distro's `rclone` package (`Depends: rclone`) in compliance with Debian Policy.

---

## Step 1: File a Debian ITP (Intent To Package) Bug

Send an email to **`submit@bugs.debian.org`** with:

- **Subject:** `ITP: gdrive-manager -- Native GTK4 & libadwaita Google Drive manager for Ubuntu Files`
- **Body:**
```text
Package: wnpp
Severity: wishlist
Owner: Mehdi Bashirpour <YOUR_REAL_EMAIL>

* Package name    : gdrive-manager
  Version         : 1.2.0
  Upstream Contact: Mehdi Bashirpour <YOUR_REAL_EMAIL>
* URL             : https://github.com/mehdibashirpour/gdrive-manager
* License         : MIT (Expat)
  Programming Lang: Python
  Description     : Native GTK4 & libadwaita Google Drive manager for Ubuntu Files

Google Drive Manager is a native GTK4 & libadwaita desktop application for
connecting and managing multiple Google Drive accounts directly in GNOME /
Ubuntu Files using rclone and systemd user mount services.
```

You will receive a bug number (for example `#1234567`). Replace `#XXXXXX` in [`debian/changelog`](../debian/changelog) with your real ITP bug number and update the `Maintainer` email in `debian/control`, `debian/changelog`, and `debian/copyright` to your real email matching your GPG key.

---

## Step 2: Build & Check the Signed Source Package Locally

Install the Debian packaging tools on Ubuntu/Debian:
```bash
sudo apt update
sudo apt install -y build-essential debhelper dh-python devscripts lintian dput-ng
```

Create the upstream orig tarball and build the signed source package:
```bash
git archive --format=tar.gz --prefix=gdrive-manager-1.2.0/ -o ../gdrive-manager_1.2.0.orig.tar.gz v1.2.0
debuild -S -sa
lintian -EviIL +pedantic ../gdrive-manager_1.2.0-1_source.changes
```

Verify a full binary build too:
```bash
debuild -us -uc -b
lintian -EviIL +pedantic ../gdrive-manager_1.2.0-1_amd64.changes
```

---

## Step 3: Upload to Debian Mentors & Request a Sponsor (RFS)

1. Create an account at **https://mentors.debian.net/** and upload your public GPG key.
2. Configure `~/.dput.cf`:
```ini
[mentors]
fqdn = mentors.debian.net
incoming = /upload
method = https
allow_unsigned_uploads = 0
progress_indicator = 2
allowed_distributions = .*
```
3. Upload your signed source package:
```bash
dput mentors ../gdrive-manager_1.2.0-1_source.changes
```
4. Once processed on Mentors, open your package page on `mentors.debian.net`, copy the generated **RFS (Request For Sponsorship)** template, and email it to **`submit@bugs.debian.org`** (with `X-Debbugs-CC: debian-mentors@lists.debian.org`).

---

## Step 4: Review, Acceptance & Ubuntu Sync

1. A **Debian Developer (DD)** will review your RFS on `debian-mentors`, suggest any packaging tweaks, and upload it to Debian's **NEW queue**.
2. Once Debian FTP Masters accept it into Debian `unstable` → `testing`, Ubuntu automatically syncs it into Ubuntu's **`universe`** repository during the next Ubuntu release cycle—making plain `sudo apt install gdrive-manager` work out of the box!

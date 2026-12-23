#!/usr/bin/env bash
set -euo pipefail

# Build a signed APT repository directory suitable for GitHub Pages.
# Usage: build-apt-repo.sh <deb_file> <output_site_dir> <gpg_key_id> [gpg_passphrase]

DEB_FILE="$(realpath "${1:?Missing .deb file path}")"
SITE_DIR="${2:?Missing output site directory}"
GPG_KEY_ID="${3:?Missing GPG key ID}"
GPG_PASSPHRASE="${4:-}"

rm -rf "$SITE_DIR"
mkdir -p "$SITE_DIR"
SITE_DIR="$(cd "$SITE_DIR" && pwd)"

REPO_URL="https://mehdibashirpour.github.io/gdrive-manager"
GITHUB_URL="https://github.com/mehdibashirpour/gdrive-manager"
POOL_DIR="$SITE_DIR/pool/main/g/gdrive-manager"
DIST_DIR="$SITE_DIR/dists/stable"

mkdir -p \
  "$POOL_DIR" \
  "$DIST_DIR/main/binary-all" \
  "$DIST_DIR/main/binary-amd64" \
  "$DIST_DIR/main/binary-arm64"

cp "$DEB_FILE" "$POOL_DIR/"

# Generate Packages indices (include all, amd64, arm64 so apt finds Arch: all seamlessly)
(
  cd "$SITE_DIR"
  dpkg-scanpackages --multiversion pool/ > "$DIST_DIR/main/binary-all/Packages"
  gzip -9c "$DIST_DIR/main/binary-all/Packages" > "$DIST_DIR/main/binary-all/Packages.gz"

  for arch in amd64 arm64; do
    cp "$DIST_DIR/main/binary-all/Packages" "$DIST_DIR/main/binary-${arch}/Packages"
    cp "$DIST_DIR/main/binary-all/Packages.gz" "$DIST_DIR/main/binary-${arch}/Packages.gz"
  done
)

# Generate Release file with MD5Sum, SHA1, SHA256
apt-ftparchive \
  -o APT::FTPArchive::Release::Origin="Google Drive Manager" \
  -o APT::FTPArchive::Release::Label="Google Drive Manager" \
  -o APT::FTPArchive::Release::Suite="stable" \
  -o APT::FTPArchive::Release::Codename="stable" \
  -o APT::FTPArchive::Release::Architectures="all amd64 arm64" \
  -o APT::FTPArchive::Release::Components="main" \
  -o APT::FTPArchive::Release::Description="Official APT repository for Google Drive Manager" \
  release "$DIST_DIR" > "$DIST_DIR/Release"

# Sign Release -> Release.gpg and InRelease
GPG_ARGS=(--batch --yes --pinentry-mode loopback --digest-algo SHA256 -u "$GPG_KEY_ID")
if [[ -n "$GPG_PASSPHRASE" ]]; then
  GPG_ARGS+=(--passphrase "$GPG_PASSPHRASE")
fi

gpg "${GPG_ARGS[@]}" -abs -o "$DIST_DIR/Release.gpg" "$DIST_DIR/Release"
gpg "${GPG_ARGS[@]}" --clearsign -o "$DIST_DIR/InRelease" "$DIST_DIR/Release"

# Export public signing keys (binary .gpg for signed-by= and ASCII .asc)
gpg --export "$GPG_KEY_ID" > "$SITE_DIR/gdrive-manager.gpg"
gpg --armor --export "$GPG_KEY_ID" > "$SITE_DIR/gdrive-manager.asc"

# Disable Jekyll so dot-files or special dirs are served verbatim
touch "$SITE_DIR/.nojekyll"

# Landing page with copy-paste install instructions
cat > "$SITE_DIR/index.html" <<EOF
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Google Drive Manager — APT Repository</title>
  <style>
    :root { color-scheme: dark light; }
    body {
      font-family: system-ui, -apple-system, BlinkMacSystemFont, "Segoe UI", sans-serif;
      max-width: 760px;
      margin: 48px auto;
      padding: 0 20px;
      line-height: 1.6;
    }
    pre {
      background: rgba(127,127,127,0.14);
      padding: 16px;
      border-radius: 10px;
      overflow-x: auto;
      font-size: 14px;
    }
    a { color: #3584e4; }
  </style>
</head>
<body>
  <h1>Google Drive Manager — APT Repository</h1>
  <p>Official signed Debian/Ubuntu APT repository for <a href="${GITHUB_URL}">Google Drive Manager</a>.</p>
  <h2>Install on Ubuntu / Debian</h2>
  <pre><code>curl -fsSL ${REPO_URL}/gdrive-manager.gpg | sudo tee /usr/share/keyrings/gdrive-manager.gpg &gt; /dev/null
echo "deb [signed-by=/usr/share/keyrings/gdrive-manager.gpg] ${REPO_URL} stable main" | sudo tee /etc/apt/sources.list.d/gdrive-manager.list &gt; /dev/null
sudo apt update
sudo apt install gdrive-manager</code></pre>
  <p><a href="${GITHUB_URL}/releases/latest">View latest release on GitHub</a></p>
</body>
</html>
EOF

echo "Built signed APT repository at: $SITE_DIR"
